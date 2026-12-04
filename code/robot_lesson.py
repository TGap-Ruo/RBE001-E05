"""末端相机实验会话。Explicit manual steps before any automatic pickup."""

import time
import numpy as np
from common import DATA, settings, save_settings, read, write, save_image, tr
from camera import snapshot
from intrinsics import correct, image_space
from vision import click, color_targets, annotate
import eye_hand
from motion import Robot, TOOL_COMMANDS, plan, within


# A new tool requires new verification, taught heights and coordinate mapping.
# 换工具后要重新验证工具动作、示教高度及坐标映射。
def setup_tool(cfg):
    choice = input(
        tr("末端类型：1 吸盘，2 夹爪：", "Tool: 1 suction, 2 gripper: ")
    ).strip()
    if choice not in ("1", "2"):
        raise ValueError("Choose 1 or 2")
    tool = "suction" if choice == "1" else "gripper"
    if tool != cfg.get("tool"):
        if (DATA / "eye_hand.json").exists():
            model = read(DATA / "eye_hand.json")
            model["valid"] = False
            write(DATA / "eye_hand.json", model)
        cfg.update(tool=tool, tool_verified=False, pick_z=None, drop=None)
    cfg.setdefault("limits", None)
    cfg.setdefault("feed", 20)
    save_settings(cfg)
    print(
        tr("指令候选（须空载核实）：", "Candidate commands (verify unloaded):"),
        TOOL_COMMANDS[tool],
    )
    return cfg


def help_text():
    print(
        tr(
            """以下输入只在 robot> 提示符后使用：
status / position : 限位与坐标查询
home : 回零（先检查限位和运动空间）
jog x 1 : X 正向移动 1 mm；也支持 y、z，单次最多 5 mm
tool on / tool off : 空载测试当前末端
tool verify : 确认已实际验证开启/关闭方向
teach pick / teach drop : 保存当前拾取高度/放置 XYZ
limits : 交互填写已检查的工作范围
sample ref / sample x / sample y : 同高度采集同一标记的三点
fit : 计算末端相机映射
observe : 先抬升再回到标定观察位（需要已填写工作范围）
check target : 在观察位点击新的检查目标
check here : 手动对准该目标后记录实际 XY，检查误差
plan : 识别单个色块并仅预览搬运步骤
pick : 预览后输入 RUN 执行一次，完成后返回观察位
quit : 关闭串口回到菜单
""",
            """Use these commands only after robot>:
status / position : limit switches / reported coordinates
home : home after checking switches and clearance
jog x 1 : move +1 mm along X; y/z supported; at most 5 mm each time
tool on / tool off : unloaded test of the selected tool
tool verify : confirm the physical on/off response has been checked
teach pick / teach drop : store pickup Z / placement XYZ
limits : enter physically checked workspace limits
sample ref / sample x / sample y : same-height samples of ONE stationary marker
fit : solve eye-in-hand mapping
observe : lift then return to observation pose (measured limits required)
check target : click a NEW check object from the observation pose
check here : after manually aligning the tool over it, record measured XY
plan : identify one colored target and preview commands only
pick : preview, type RUN, execute once, return to observation pose
quit : disconnect and return to menu
""",
        )
    )


def frame_at_pose(cfg, model, arm):
    eye_hand.require_observation_pose(model, arm.position())
    frame = correct(snapshot(cfg), cfg)
    eye_hand.compatible(
        model,
        cfg["camera"],
        [frame.shape[1], frame.shape[0]],
        image_space(cfg),
        cfg["tool"],
    )
    return frame


# Read at the calibrated pose; never silently execute on one of many targets.
# 在标定观察位读取目标，不在多个目标中偷偷任选一个执行。
def read_target(cfg, model, arm):
    frame = frame_at_pose(cfg, model, arm)
    targets, _ = color_targets(frame, cfg)
    if len(targets) != 1:
        raise ValueError("Keep exactly ONE colored target in the camera view")
    t = targets[0]
    return eye_hand.transform(model, t["u"], t["v"]), frame, targets


# Trace commands individually; preserve homing, limits, calibration and RUN guards.
# 逐条跟踪指令，保留回零、范围、标定及 RUN 确认保护。
def session():
    from serial.tools import list_ports

    cfg = settings()
    if cfg.get("camera") is None:
        raise ValueError(
            tr("先从菜单选择摄像头。", "Choose a camera from the menu first.")
        )
    if cfg.get("tool") not in TOOL_COMMANDS:
        cfg = setup_tool(cfg)
    for p in list_ports.comports():
        print(p.device, p.description)
    port = input(
        tr(
            "输入控制板端口（如 COM3；回车取消）：",
            "Controller port (e.g. COM3; Enter cancels): ",
        )
    ).strip()
    if not port:
        return
    print(
        tr(
            "连接可能复位控制板。只连接正确固件，发生异常运动立即使用现场断电开关。",
            "Connection may reset the controller. Use the correct firmware and keep a physical power cutoff ready.",
        )
    )
    arm = Robot(port)
    pending_check = None
    samples = {}
    geometry = None
    help_text()
    try:
        while True:
            words = input("robot> ").strip().split()
            if not words:
                continue
            cmd = words[0].lower()
            try:
                if cmd == "quit":
                    break
                if cmd == "help":
                    help_text()
                elif cmd == "status":
                    arm.command("M119")
                elif cmd == "position":
                    print(arm.position())
                elif cmd == "home":
                    print(arm.home())
                elif cmd == "jog":
                    if len(words) != 3 or words[1] not in "xyz" or len(words[1]) != 1:
                        raise ValueError("Example: jog x 1")
                    delta = float(words[2])
                    if not np.isfinite(delta) or abs(delta) > 5:
                        raise ValueError("Jog step must be within -5..5 mm")
                    p = list(arm.position())
                    p["xyz".index(words[1])] += delta
                    if cfg.get("limits") is not None and not within(cfg["limits"], p):
                        raise ValueError("Outside measured limits")
                    arm.move(p, cfg.get("feed", 20))
                elif cmd == "tool":
                    if len(words) != 2 or words[1] not in ("on", "off", "verify"):
                        raise ValueError("tool on / off / verify")
                    if words[1] == "verify":
                        answer = input(
                            tr(
                                "确认已空载测试两条指令，且无卡死或反向；输入 VERIFIED：",
                                "Both commands physically tested unloaded, without binding or reversal? Type VERIFIED: ",
                            )
                        )
                        cfg["tool_verified"] = answer == "VERIFIED"
                        save_settings(cfg)
                    else:
                        arm.command(
                            TOOL_COMMANDS[cfg["tool"]][0 if words[1] == "on" else 1]
                        )
                elif cmd == "teach":
                    if not arm.homed:
                        raise ValueError("Home first")
                    p = arm.position()
                    if len(words) != 2:
                        raise ValueError("teach pick / teach drop")
                    if words[1] == "pick":
                        cfg["pick_z"] = p[2]
                    elif words[1] == "drop":
                        cfg["drop"] = list(p)
                    else:
                        raise ValueError("teach pick / teach drop")
                    save_settings(cfg)
                    print("Saved:", p)
                elif cmd == "limits":
                    values = [
                        float(v)
                        for v in input(
                            tr(
                                "输入 xmin xmax ymin ymax zmin zmax（空格分隔）：",
                                "Enter xmin xmax ymin ymax zmin zmax, separated by spaces: ",
                            )
                        ).split()
                    ]
                    if (
                        len(values) != 6
                        or not np.isfinite(values).all()
                        or any(values[i] >= values[i + 1] for i in (0, 2, 4))
                    ):
                        raise ValueError("Invalid limits")
                    cfg["limits"] = values
                    save_settings(cfg)
                elif cmd == "sample":
                    if not arm.homed:
                        raise ValueError("Home first")
                    if len(words) != 2 or words[1] not in ("ref", "x", "y"):
                        raise ValueError("sample ref / x / y")
                    pose = arm.position()
                    frame = correct(snapshot(cfg), cfg)
                    new_geometry = (
                        cfg["camera"],
                        [frame.shape[1], frame.shape[0]],
                        image_space(cfg),
                        cfg["tool"],
                    )
                    if words[1] == "ref":
                        samples = {}
                        geometry = new_geometry
                    if geometry != new_geometry:
                        raise ValueError(
                            "Capture reference first; keep image settings unchanged"
                        )
                    uv = click(frame)
                    samples[words[1]] = [*pose, *uv]
                    write(
                        DATA / "eye_samples.json",
                        {"samples": samples, "geometry": geometry},
                    )
                    print("Saved sample:", words[1], samples[words[1]])
                elif cmd == "fit":
                    if not all(k in samples for k in ("ref", "x", "y")):
                        raise ValueError("Capture ref, x, y in this session first")
                    model = eye_hand.solve(
                        [samples[k] for k in ("ref", "x", "y")], *geometry
                    )
                    write(DATA / "eye_hand.json", model)
                    pending_check = None
                    print(
                        tr(
                            "映射已保存；仍需两个独立检查点。",
                            "Mapping saved; two independent checks still required.",
                        )
                    )
                elif cmd == "observe":
                    model = read(DATA / "eye_hand.json")
                    if not model.get("valid"):
                        raise ValueError("Mapping invalid")
                    from motion import observation_return

                    points = observation_return(
                        arm.position(), model["reference_robot"], cfg.get("limits")
                    )
                    print(
                        tr("返回路径（X/Y/Z，毫米）：", "Return path (X/Y/Z, mm): "),
                        points,
                    )
                    if (
                        input(
                            tr(
                                "确认高处平移、到观察位上方后下降的路径畅通，输入 MOVE：",
                                "Confirm high travel and descent at reference XY are clear. Type MOVE: ",
                            )
                        )
                        == "MOVE"
                    ):
                        for point in points:
                            arm.move(point, cfg["feed"])
                elif cmd == "check":
                    model = read(DATA / "eye_hand.json")
                    if len(words) != 2:
                        raise ValueError("check target / check here")
                    if words[1] == "target":
                        if not arm.homed:
                            raise ValueError("Home first")
                        uv = click(frame_at_pose(cfg, model, arm))
                        pending_check = (uv, model)
                        print("Predicted XY:", eye_hand.transform(model, *uv))
                        print(
                            tr(
                                "手动微移，使末端中心对准同一目标，再输入 check here。",
                                "Jog manually to align the tool center over that same target, then enter check here.",
                            )
                        )
                    elif words[1] == "here":
                        if pending_check is None:
                            raise ValueError(
                                "Run check target at the observation pose first"
                            )
                        uv, captured_model = pending_check
                        if captured_model != model:
                            raise ValueError("Mapping changed; restart check")
                        pose = arm.position()
                        error = eye_hand.check(model, *uv, *pose[:2])
                        write(DATA / "eye_hand.json", model)
                        pending_check = None
                        print(
                            "Error (mm):",
                            round(error, 3),
                            "Validated:",
                            model["validated"],
                        )
                    else:
                        raise ValueError("check target / check here")
                elif cmd in ("plan", "pick"):
                    model = read(DATA / "eye_hand.json")
                    if not arm.homed or not model.get("validated"):
                        raise ValueError(
                            "Home and complete two independent checks first"
                        )
                    target, frame, targets = read_target(cfg, model, arm)
                    steps = plan(cfg, model, target, arm.position())
                    save_image(DATA / "pick_preview.png", annotate(frame, targets))
                    for action, value in steps:
                        print(action, value)
                    if cmd == "plan":
                        continue
                    if (
                        input(
                            tr(
                                "确认路径与夹持空间；输入 RUN 执行一次：",
                                "Confirm path and tool clearance. Type RUN to execute once: ",
                            )
                        )
                        != "RUN"
                    ):
                        continue
                    fresh, _, _ = read_target(cfg, model, arm)
                    if np.linalg.norm(np.array(fresh) - target) > 2:
                        raise ValueError("Target moved; repeat plan")
                    for action, value in steps:
                        if action == "move":
                            arm.move(value, cfg["feed"])
                        else:
                            arm.command(value)
                            time.sleep(1)
                    print(
                        tr(
                            "本次动作结束，已返回观察位；请实际确认物体是否放到位。",
                            "Cycle ended at observation pose; visually confirm actual placement.",
                        )
                    )
                else:
                    help_text()
            except (ValueError, KeyError, FileNotFoundError, IndexError) as error:
                print(tr("当前步骤未继续：", "Step not continued:"), error)
            except (RuntimeError, TimeoutError, OSError) as error:
                print(tr("停止本次串口会话：", "Stopping serial session:"), error)
                break
    finally:
        arm.close()
