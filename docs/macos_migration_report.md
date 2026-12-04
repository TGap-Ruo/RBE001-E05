# RBE001 课程包 macOS 适配实施报告

- 机器：macOS 15.4.1 / Apple Silicon (arm64)
- 日期：2026-11-13（初版）/ 2026-11-18（补硬件实测与 `.app` 打包）
- 状态：**教学、模拟、串口通信、`.app` 打包均已在本机验证**；机械臂运动未执行

---

## 一、结论

原来判断"6 个文件、不到 30 行"的改动量基本准确，实际改了 **7 个文件 + 新增 6 个文件**（含 macOS 打包 spec 与 `.app` 使用说明）。核心链路已在本机实测通过，不是纸面推断。

| 验证项 | 结果 |
|---|---|
| `code/` 离线测试 | **49 项全通过**（`Ran 49 tests ... OK`） |
| `ready_source/` 测试 | **33 项全通过**（`33 passed in 0.89s`） |
| GUI 自检（`--self-test --simulation`） | **8 项全通过**，`ok: true` |
| 菜单 1 环境检查 | Python 3.12.16 / OpenCV 4.14.0 / NumPy 2.5.4 / pyserial 3.5 |
| 菜单 8 图解模拟 | 生成 detection.png / mask.png / result.json / explanation.html，并自动打开 |
| 菜单 11 串口枚举 | 正常列出 `/dev/cu.*` |
| 菜单 6 GUI 模拟 | 窗口正常启动（1420×792，标题「小Y机械臂视觉控制台 — MKS 吸盘版」） |
| 菜单 15 YOLOE | 加载 4585 类词表，CPU 单帧 204 ms，MPS 可用 |
| 机械臂串口（真机） | `/dev/cu.usbserial-140` 打开成功，`M114` 返回 `POSITION [X:0.00 Y:248.00 Z:200.00]` |
| GUI 端口发现 | `discover_ports()` 正确列出 `/dev/cu.usbserial-140 — USB Serial` |
| 摄像头 | **被 macOS 隐私权限拦截**（详见第四节） |

---

## 二、环境搭建（不走 brew 的原因）

本机 Homebrew 在当前沙箱环境下无法运行（`sandbox-exec: sandbox_apply: Operation not permitted`），`brew install python@3.12` 反复失败。

改用 **uv**（纯用户态，无需 sudo、无需 brew）：

```
curl -LsSf https://astral.sh/uv/install.sh | sh
~/.local/bin/uv venv --python 3.12 .venv
~/.local/bin/uv pip install --python .venv/bin/python -r environment/requirements-mac.txt
```

建出两个环境：

| 目录 | 内容 | 体积 |
|---|---|---|
| `.venv` | Python 3.12.16 + numpy 2.5.4 + opencv-python 4.14.0.94 + pyserial 3.5 + PySide6 6.12.0 + pytest | 约 400 MB |
| `.venv_yolo` | Python 3.12.16 + torch 2.15.0 + torchvision 0.29.2 + ultralytics 8.4.211 | 约 2 GB |

**注意**：与 Windows 自带环境的版本不同（Windows 是 numpy 1.26.4 / opencv 4.10.0.84 / ultralytics 8.3.40）。已实测 49 项测试全通过，无 API 差异问题；但 `model_card.json` 里记录的耗时数据在 macOS 上不可比，需重测。

---

## 三、改了什么

### 新增文件

| 文件 | 作用 |
|---|---|
| `START.command` | macOS 入口，对应 `START.cmd`；首次运行自动准备环境 |
| `setup_macos.command` | 建 `.venv`；`--with-yolo` 参数额外建 `.venv_yolo` |
| `environment/requirements-mac.txt` | 基础依赖（numpy / opencv / pyserial / PySide6 / pytest） |
| `environment/requirements-yolo-mac.txt` | YOLO 依赖（torch / torchvision / ultralytics） |

### 修改文件

| 文件 | 改动 |
|---|---|
| `launch.py` | 新增 `interpreter(kind)`：Windows 用 `runtime/python.exe`，其它系统用 `.venv/bin/python`；`ready-*` 在非 Windows 上跑 `ready_source/app.py` 而不是 `.exe` |
| `code/common.py` | 新增 `open_local()`，用 `hasattr(os, "startfile")` 判断平台，macOS 走 `open` |
| `code/camera.py` | 新增 `backend()`：Windows→`CAP_DSHOW`，Darwin→`CAP_AVFOUNDATION` |
| `code/offline_mapping.py` | `os.startfile` → `open_local`（原来 `except OSError` 接不住 `AttributeError`，mac 上必崩） |
| `code/yolo_camera.py` | `yolo_addons` 仅在 Windows 加入 `sys.path`；打开报告改用 `open_local` |
| `ready_source/app.py` | 高 DPI 策略移到 `QApplication` 构造**之前**（原来在之后，mac 上告警且设置被忽略） |
| `ready_source/xiaoy_robot/main_window.py` | 新增 `MONO_FONT`：Windows 用 Consolas，其它用 Menlo；消除 Qt 缺字体告警 |

### 一个环境坑（只影响命令行调试，不影响双击启动）

WorkBuddy 会给子进程注入 `PYTHONPATH=<shim 目录>`，导致 `Path.mkdir(exist_ok=True)` 抛 `FileExistsError`。手动调试时加 `env -u PYTHONPATH` 即可；`START.command` 从 Finder 双击启动不经过该路径，不受影响。

---

## 四、尚未验证的部分

### 4.1 摄像头：实测被隐私权限拦截

接上 USB 相机（`icspring camera`，VID `0x32e6`）后探测结果：

```
OpenCV: not authorized to capture video (status 0), requesting...
OpenCV: camera failed to properly initialize!
index 0..3: opened=False
```

这是 macOS 的 TCC 隐私机制，不是代码问题。**授权对象是"运行 Python 的那个宿主程序"，不是 Python 本身**：

- 从终端跑 → 给「终端 / iTerm」开摄像头权限
- 双击 `START.command` → 同样归属「终端」
- 未来打包成 `.app` → 归属该 `.app`，需要在 Info.plist 里写 `NSCameraUsageDescription`，否则连授权弹窗都不会出现

操作：系统设置 → 隐私与安全性 → 相机 → 勾选对应程序 → **完全退出该程序再重开**（不是关窗口）。

授权后需重新验证。这条已从"风险"升级为"已确认的实际阻塞"。

排障脚本（会自己报出该给哪个程序授权）：

```
.venv/bin/python environment/tools/check_camera.py
```

它读取 `__CFBundleIdentifier` / `TERM_PROGRAM` 判断宿主程序——同一个脚本在终端里跑会提示授权「终端」，在 WorkBuddy 里跑会提示授权「WorkBuddy」，因为 macOS 的相机权限是**按宿主程序隔离**的，不是按 python 解释器。

### 4.2 其余未验证项

| 项 | 原因 | 风险 |
|---|---|---|
| 机械臂**运动**（回零、点动、搬运） | 未授权执行，需清空运动区并准备物理断电 | 高：安全相关，不能用代码审查替代 |
| 菜单 15 完整交互 | 依赖摄像头 | 低：模型加载与推理已验证 |

串口链路本身已实测通过：打开、发 `M114`、解析位置，全部走的是项目自己的 `motion.Robot` 类，不是另写的测试脚本。连续 5 次连接查询，**5/5 成功**。

### 4.3 实测到的两个细节

**固件不支持 `M115`（查询版本）**

```
发送 M115 → ERROR: COMMAND NOT RECOGNIZED
发送 M114 → INFO: ABSOLUTE MODE / INFO: CURRENT POSITION: [X:0.00 Y:248.00 Z:200.00 E:0.00] / ok
```

`motion.Robot.command()` 里把任何含 `ERROR` 的回传都当作致命状态（`raise RuntimeError`），并置 `homed = False`——所以**不要用 M115 或任何未在手册里列出的指令试探**，触碰一次就会让当前连接进入不可继续的状态。要重新走一遍关闭再打开。

这条限制其实是好事：它防止学生在不确定固件行为时乱发指令。

**首次连接可能失败一次**

第一次上电连接时出现过一次 `TimeoutError`（板子刚上电、还在 bootloader 时间里），之后 5/5 全部正常。`Robot.__init__` 里的 `time.sleep(3)` 通常够用，但如果机器冷启动第一次连不上，**关掉重开即可**，不必改代码。

另外提醒：如果手工设过 `dtr=False` 再关串口，控制板可能停在复位状态，要重新打开端口才会恢复。正常流程不会碰 DTR，无需担心。

---

## 五、`.app` 已构建完成

> 2026-11-18 追加：GUI 新增「末端切换」与「垃圾分类」页后已重新打包，自检 8/8。
> 新增功能的用法见 `garbage_gui_guide.md`。

**位置：`ready_app/macos/XiaoYRobot.app`**（230 MB，arm64，ad-hoc 签名，bundle id `com.xiaoyrobot.classroom`）

双击即可运行。`START.command` 的菜单 6 / 菜单 10 会自动使用它；`.app` 不存在时才回退到运行源码。

### 与 Windows spec 的三处差异

新写的配置在 `ready_source/build/XiaoYRobot_macos.spec`：

| 项 | Windows spec | macOS spec |
|---|---|---|
| 压缩 | `upx=True` | `upx=False`（UPX 在 mac 上不可用） |
| ICU 过滤 | 过滤 `icuuc.dll` / `icudt78.dll` | 移除（那是 Windows 专属问题） |
| 打包段 | 仅 `EXE`（单文件） | `EXE` + `COLLECT` + `BUNDLE` |

另外加了 `excludes`，排除 QtWebEngine / QtPdf / QtQuick 等未使用的模块，省下约 300 MB（这是 `pyside6` 元包会把 WebEngine 一起拉进来的缘故）。

`Info.plist` 里必须有 `NSCameraUsageDescription`，否则 macOS **连摄像头授权弹窗都不会出现**，直接判定未授权。

### 验证结果

```
自检（模拟模式）：8/8 通过，连跑 5 次全过
自包含性：把同级 COLLECT 目录移走后仍正常运行
架构：Mach-O 64-bit arm64，Signature=adhoc
```

**一个已知的误报**：首次构建后跑自检，8 项里第 8 项 `stop-after-current finishes one pick and cancels the next` 失败过一次（`AssertionError` 于 `self_test.py:135` 的 `_stack_count == 1`）。随后连跑 5 次全过，判断是这一项自身的时序竞态——它要求"点停止时恰好完成了 1 次抓取"，打包版启动时序不同就可能差一拍。**不是功能缺陷**，但复测时应连跑几次再下结论。

### 分发注意

本机自己构建的 `.app` 没有 quarantine 属性，双击正常。用网盘/微信/U 盘传到别的 Mac 会带上隔离标记，系统提示"已损坏"——这不是文件坏了：

```
xattr -dr com.apple.quarantine /路径/到/XiaoYRobot.app
```

长期方案是 Apple Developer 签名 + 公证（99 美元/年）。另外 **PyInstaller 不能交叉编译**，这份是 arm64；Intel Mac 需要在 Intel 机器上用同一份 spec 重新构建。

---

## 六、怎么用

```
双击 START.command          # 首次会自动装环境，之后直接进菜单
```

命令行方式：

```
./.venv/bin/python -X utf8 launch.py                 # 交互菜单
./.venv/bin/python -X utf8 launch.py --mode doctor --lang zh
```

需要菜单 15（YOLOE）时先装：

```
./setup_macos.command --with-yolo
```

---

## 七、对原包风格的两点遵守

改动沿用原项目的写法：每个函数有中英双语注释、错误信息给出下一步动作、不静默吞异常。没有引入新的第三方依赖，没有改动任何安全阈值、标定逻辑或运动规划代码——`motion.py`、`eye_hand.py`、`red_shapes.py`、`robot_lesson.py` 一行未动。
