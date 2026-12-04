"""逐条串口命令与末端搬运规划。No command queue or hardware access at import time."""

import math
import re
import time
import serial

POSITION = re.compile(
    r"CURRENT\s+POSITION.*?X:\s*(-?\d+(?:\.\d+)?)\s+Y:\s*(-?\d+(?:\.\d+)?)\s+Z:\s*(-?\d+(?:\.\d+)?)",
    re.I,
)
TOOL_COMMANDS = {"suction": ("M13", "M14"), "gripper": ("M3", "M5")}


class Robot:
    """One serial session; explicit homing; a position report ends each transaction."""

    def __init__(self, port):
        self.port = serial.Serial(port, 115200, timeout=0.2, write_timeout=1)
        self.homed = False
        time.sleep(3)  # Opening a Mega2560 serial port can reset the controller.
        self.port.reset_input_buffer()

    def close(self):
        self.port.close()

    def _write(self, packet):
        if self.port.write(packet) != len(packet):
            self.homed = False
            raise RuntimeError(
                "Partial serial write; stop the session without retransmitting"
            )
        self.port.flush()

    # Send one CR-terminated ASCII command; never blindly retry after a timeout.
    # 每次只发一条以 CR 结尾的 ASCII 指令；超时不能盲目重发。
    def command(self, text, timeout=180):
        if "\r" in text or "\n" in text or len(text.encode("ascii")) > 60:
            raise ValueError("Use one ASCII command of at most 60 bytes")
        self._write((text + "\r").encode("ascii"))
        if text != "M114":
            time.sleep(0.1)
            self._write(b"M114\r")
        # Wait for a fresh position report; a generic ok alone does not prove completion.
        # 等待新的位置回报，普通 ok 本身不能证明运动完成。
        # Generic ok is deliberately ignored, matching the supplied 1.1 controller.
        # M114 follows the command and is interpreted after interpolation completes.
        deadline = time.monotonic() + timeout
        lines = []
        while time.monotonic() < deadline:
            line = self.port.readline().decode("utf-8", errors="replace").strip()
            if not line:
                continue
            print("<", line)
            lines.append(line)
            if (
                "ERROR" in line.upper()
                or "NOT RECOGNIZED" in line.upper()
                or "ROBOT ONLINE" in line.upper()
            ):
                self.homed = False
                raise RuntimeError(
                    "Firmware error or reset; stop and reconnect after checking the machine"
                )
            match = POSITION.search(line)
            if match:
                return tuple(float(v) for v in match.groups()), lines
        self.homed = False
        raise TimeoutError("No position response. No further commands will be sent.")

    def position(self):
        return self.command("M114")[0]

    def home(self):
        self.homed = False
        pose, lines = self.command("G28")
        if not any("HOMING COMPLETE" in line.upper() for line in lines):
            raise RuntimeError(
                "No HOMING COMPLETE response; do not assume the arm is homed"
            )
        self.homed = True
        return pose

    # Require homing and finite XYZ; reported position is not encoder measurement.
    # 要求回零及有限 XYZ；主板计算坐标不是编码器实测。
    def move(self, point, feed=20):
        if not self.homed:
            raise ValueError("Home the controller in this connection before moving")
        if (
            len(point) != 3
            or not all(math.isfinite(v) for v in point)
            or not 0 < feed <= 60
        ):
            raise ValueError("Finite XYZ and a speed in (0,60] are required")
        self.command("G90")
        x, y, z = point
        pose, _ = self.command(f"G1 X{x:.3f} Y{y:.3f} Z{z:.3f} F{feed:.3f}")
        if max(abs(a - b) for a, b in zip(pose, point)) > 1:
            raise RuntimeError(
                "Reported position differs from target; stop the session"
            )


def within(limits, p):
    return len(p) == 3 and all(
        math.isfinite(v) and limits[2 * i] <= v <= limits[2 * i + 1]
        for i, v in enumerate(p)
    )


def observation_return(start, reference, limits):
    """Plan only: rise if needed, translate without lowering, then descend at reference XY.

    返回观察位时先取两端较高的 Z，避免从更高位置先下降再横移。
    范围检查只覆盖端点；现场仍须检查整条路径及相机的空间。
    """
    if limits is None or len(limits) != 6:
        raise ValueError("Set measured limits enclosing the return path first")
    if (
        len(start) != 3
        or len(reference) != 3
        or not all(math.isfinite(v) for v in (*start, *reference, *limits))
    ):
        raise ValueError("Finite XYZ and workspace limits are required")
    if any(limits[i] >= limits[i + 1] for i in (0, 2, 4)):
        raise ValueError("Invalid workspace limits")
    z = max(start[2], reference[2])
    points = [
        tuple(start),
        (start[0], start[1], z),
        (reference[0], reference[1], z),
        tuple(reference),
    ]
    if not all(within(limits, p) for p in points):
        raise ValueError("Set measured limits enclosing the return path first")
    return points[1:]


def validate(cfg, model):
    for name in ("tool", "tool_verified", "pick_z", "drop", "limits", "feed"):
        if cfg.get(name) is None:
            raise ValueError("Missing measured setting: " + name)
    if cfg["tool"] not in TOOL_COMMANDS or cfg["tool_verified"] is not True:
        raise ValueError("Verify the tool commands on the actual fitted tool first")
    if len(cfg["drop"]) != 3 or len(cfg["limits"]) != 6:
        raise ValueError(
            "Drop requires XYZ; limits require xmin,xmax,ymin,ymax,zmin,zmax"
        )
    values = [cfg["pick_z"], *cfg["drop"], *cfg["limits"], cfg["feed"]]
    if not all(isinstance(v, (float, int)) and math.isfinite(v) for v in values):
        raise ValueError("All measured parameters must be finite numbers")
    if (
        any(cfg["limits"][i] >= cfg["limits"][i + 1] for i in (0, 2, 4))
        or not 0 < cfg["feed"] <= 60
    ):
        raise ValueError("Invalid limits or feed")
    if model["reference_robot"][2] <= max(cfg["pick_z"], cfg["drop"][2]):
        raise ValueError("Observation height must be above pickup and placement height")


# Build a plan without execution; endpoint bounds are not collision detection.
# 只生成计划不执行；端点范围检查不是完整碰撞检测。
def plan(cfg, model, target, start):
    """Keep the fourth axis fixed; lift, pick, place, then return to the observation pose."""
    validate(cfg, model)
    start = tuple(map(float, start))
    target = tuple(map(float, target))
    on, off = TOOL_COMMANDS[cfg["tool"]]
    rx, ry, z = model["reference_robot"]
    x, y = target
    dx, dy, dz = cfg["drop"]
    moves = [
        tuple(start),
        (start[0], start[1], z),
        (x, y, z),
        (x, y, cfg["pick_z"]),
        (dx, dy, z),
        (dx, dy, dz),
        (rx, ry, z),
    ]
    if not all(within(cfg["limits"], p) for p in moves):
        raise ValueError("Planned endpoint exceeds measured limits")
    # A rectangular limit is NOT a collision model. Check every straight path physically.
    return [
        ("move", moves[1]),
        ("tool", off),
        ("move", moves[2]),
        ("move", moves[3]),
        ("tool", on),
        ("move", moves[2]),
        ("move", moves[4]),
        ("move", moves[5]),
        ("tool", off),
        ("move", moves[4]),
        ("move", moves[6]),
    ]
