# RBE001 课程包迁移 macOS 可行性报告

- 评估对象：`/Users/zhj/Documents/Programs`（RBE001 视觉引导机械臂教学包）
- 评估机器：macOS 15.4.1 / arm64（Apple Silicon）
- 评估日期：2026-11-13
- 评估方式：静态代码审读 + 依赖与产物清点（**未执行运行验证**，本机当前无 numpy / opencv / torch / pyserial / PySide6）

---

## 一、结论摘要

**总体可行，且比预期容易。** 核心原因：图形界面那套程序（`ready_source/`）在编写时就已按跨平台设计，macOS 分支是现成的，不是需要新写的。

| 模块                           | 可行性     | 说明                                                                                       |
| ---------------------------- | ------- | ---------------------------------------------------------------------------------------- |
| `ready_source/` 课堂 GUI（源码运行） | **高**   | 已有 `CAP_AVFOUNDATION` 分支、`~/Library/Application Support` 数据目录、`setup_macos.command` 启动脚本 |
| `ready_source/` 打包成 `.app`   | **中**   | 技术可行，但需重写 PyInstaller 配置、处理 Gatekeeper 与公证                                               |
| `code/` 教学命令行程序              | **中高**  | 16 个文件里只有 3 处平台硬编码，改动量小                                                                  |
| YOLOE 模型对比（菜单 15）            | **中高**  | 权重文件跨平台通用，但需在 mac 重新装 torch/ultralytics，并处理 Apple GPU                                    |
| 固件刷写（`firmware/`）            | **中**   | Windows 工具链不可用，需换 avrdude / arduino-cli 并重写操作手册                                          |
| 机械臂实机联调                      | **待实测** | 代码层面无阻碍，取决于 USB 转串口芯片在 mac 上的驱动情况                                                        |
| 模拟 / 离线 / 图解 / 单元测试          | **高**   | 不碰硬件的部分基本是纯 Python，改 1 行即可                                                               |

**工作量估算：完整对标约 5 人日；只求"能在 mac 上跑通教学流程"约 1.5 人日。**

---

## 二、最关键的发现

`ready_source/` 不是 Windows 专用代码。以下 macOS 适配**已经写好并存在于代码中**：

| 位置                                            | 已有实现                                                        | 证据                                                                                                        |
| --------------------------------------------- | ----------------------------------------------------------- | --------------------------------------------------------------------------------------------------------- |
| `xiaoy_robot/vision.py:352-358`               | 相机后端按系统选择，Darwin 返回 `cv2.CAP_AVFOUNDATION`                  | `def camera_backend(): system = platform.system() ... if system == "Darwin": return cv2.CAP_AVFOUNDATION` |
| `xiaoy_robot/config.py:9-25`                  | 数据目录按系统分流，mac 写到 `~/Library/Application Support/XiaoYRobot` | `elif system == "Darwin": root = Path.home() / "Library" / "Application Support"`                         |
| `setup_macos.command` / `start_macos.command` | 用 `python3 -m venv` + `app.py` 启动                           | 两个 zsh 脚本已随包发出                                                                                            |
| `xiaoy_robot/serial_controller.py:39`         | 串口列表里永远带一个 `SIMULATOR` 伪端口                                  | `ports.append(PortInfo("SIMULATOR", "安全模拟器（不发送硬件命令）", "Simulator"))`                                      |
| `xiaoy_robot/vision.py`                       | 有 `synthetic_scene()` 合成画面，无相机也能演示                          | `CameraThread` 在 `simulation=True` 时直接发合成帧                                                                |

这意味着：**这台 Mac 上，`ready_source` 装上依赖大概率就能直接跑起来（含无硬件的模拟模式）**，这是整个迁移的基础，也是最大的有利条件。

---

## 三、硬阻塞清单（按优先级）

### P0 — 启动层：完全不可用

| 项     | 位置                   | 问题                                                 | 改法                                   | 工作量   |
| ----- | -------------------- | -------------------------------------------------- | ------------------------------------ | ----- |
| 启动入口  | `START.cmd`          | Windows 批处理                                        | 新增 `START.command`（zsh，`chmod +x`）   | 0.2 天 |
| 解释器路径 | `launch.py:38,39,40` | 硬编码 `runtime/python.exe`、`runtime_yolo/python.exe` | 改为按平台取 `sys.executable` 或 venv 路径    | 0.2 天 |
| 课堂程序  | `launch.py:36`       | 直接调 `ready_app/XiaoYRobot_Portable.exe`            | mac 分支改为 `python app.py`，或指向新 `.app` | 0.1 天 |

`launch.py` 结构很干净（模式表 + 一次 `subprocess.run`），改动集中在这三处，不会牵连业务逻辑。

### P1 — `code/` 教学命令行：3 处硬化

| 项      | 位置                                                           | 问题                                                                       | 严重性          |
| ------ | ------------------------------------------------------------ | ------------------------------------------------------------------------ | ------------ |
| 相机后端写死 | `camera.py:13` `cv2.VideoCapture(int(index), cv2.CAP_DSHOW)` | DirectShow 是 Windows 专有；mac 上返回未打开，**菜单 2/3/4/5/13/14 全部失效**             | 阻断           |
| 打开浏览器  | `offline_mapping.py:45` `os.startfile(...)`                  | mac 无 `os.startfile`，抛 `AttributeError`；外层只 `except OSError`，**接不住，直接崩** | 阻断（菜单 8）     |
| 打开浏览器  | `yolo_camera.py:117` `os.startfile(...)`                     | 同上                                                                       | 阻断（菜单 15 收尾） |
| 依赖目录   | `yolo_camera.py:17` `sys.path.insert(0, ROOT/'yolo_addons')` | 该目录含 Windows 二进制 `_polars_runtime.pyd`，mac 上导入会失败                        | 阻断（菜单 15）    |
| 提示文案   | `robot_lesson.py:119` 提示"如 COM3"                             | 功能不受影响（任意字符串都接受），但会误导学生去找 COM 口                                          | 体验           |

改法都很轻：相机后端套一层 `platform.system()` 判断（可直接复用 GUI 里那段 `camera_backend()`）；`os.startfile` 换成 `subprocess.run(["open", path])`；`yolo_addons` 在 mac 上跳过。

### P2 — 打包成 `.app`

`ready_source/build/*.spec` 是 Windows 调过的：

- `upx=True` — UPX 在 mac 上不可用，需关闭
- `a.binaries` 里的 ICU 过滤是 Windows 专属注释与逻辑，mac 上应移除
- 没有 `BUNDLE()` 段 — mac 要出 `.app` 必须加，含 `Info.plist`、图标、bundle id
- `argv_emulation=False` — mac 上如果希望拖文件到图标上打开，需要设为 `True`

PyInstaller **不能交叉编译**：mac 的包必须在 mac 上构建，Windows 那份 `.exe` 保留不受影响。

### P3 — Gatekeeper（容易被忽略但会卡住学生）

未签名的 `.app` 从网盘/U 盘拷到学生机器上会被隔离，双击提示"已损坏，无法打开"。三条出路：

1. 学生手动右键 → 打开（教学成本高，且新版 macOS 有时连这个入口都藏起来）
2. 分发后执行 `xattr -dr com.apple.quarantine XiaoYRobot.app`（需写进说明）
3. Apple Developer ID 签名 + 公证（99 美元/年，一次性配置后最省事）

另外 Apple Silicon 强制要求至少 ad-hoc 签名（`codesign -s - --deep`），否则二进制可能直接不被执行。

### P4 — YOLOE（菜单 15）

| 项         | 情况                                                                                                                                                            |
| --------- | ------------------------------------------------------------------------------------------------------------------------------------------------------------- |
| 权重文件      | `models/yoloe-26{s,m,l,x}-seg-pf.pt` 共 4 个，`.pt` 是平台无关的，**可直接复用**                                                                                             |
| 运行时       | `runtime_yolo/` 是 Windows embeddable Python，**整目录作废**，需在 mac 重建 venv                                                                                          |
| 依赖        | 需 `pip install torch ultralytics`；arm64 wheel 齐全                                                                                                              |
| 推理设备      | 代码写死 `device='cpu'`（`yolo_camera.py:26`），mac 上能跑但慢；想用 Apple GPU 需改 `mps`，且需逐尺寸重测耗时（**原 `model_card.json` 里的耗时数据在 mac 上不可比**）                                  |
| 版本不一致（隐患） | `yolo_addons/` 里实际是 **ultralytics 8.4.150**，但 `environment/requirements-yolo.txt` 和 `-lock.txt` 都写 **8.3.40**。重建环境时按哪个走会直接影响 YOLOE 的 `-pf`（prompt-free）权重能否加载 |

`model_card.json` 已明确记录"词表数量不等于准确率""更大尺寸也可能标错"，迁移时这份诚实描述应保留，只更新耗时口径。

### P5 — 固件刷写

`firmware/package1/` 只有 `XLoader.exe`、`avrdude.exe`、`libusb0.dll` 和 4 个 `.hex`，**没有 `.ino` 源码**。

- `.hex` 本身与主机系统无关，可以直接用 mac 的 avrdude 烧录：
  ```
  brew install avrdude
  avrdude -c wiring -p atmega2560 -P /dev/cu.usbmodem* -b 115200 -D -U flash:w:robotArm_v3.0.0.xipan.ino.hex:i
  ```
- 或改用 `arduino-cli upload`（更贴近原教学流程）
- **风险**：没有 `.ino` 源码意味着固件只能烧、不能改；且 `xipan.nops2` 只有 `.ino.hex`、其余是 `.ino.mega.hex`，命名不统一，需在文档里逐个对应清楚
- 4 个变体对应：`jiazhua`(夹爪) / `rail`(滑轨) / `xipan`(吸盘) / `xipan.nops2`(吸盘省电)

### P6 — 串口与实机（唯一无法靠读代码定论的部分）

- 代码层无阻碍：`serial.tools.list_ports.comports()` 在 mac 正常工作，端口形如 `/dev/cu.usbmodem14201` 或 `/dev/cu.wchusbserial1420`
- 若机械臂用原生 ATmega16U2（官方 Mega2560），mac 免驱；若用 CH340/CP210x 转串口，macOS 15 一般内置驱动，个别克隆片需装厂商驱动
- `motion.py` 的波特率 115200、`\r` 结尾、`M114` 位置回报逻辑与平台无关，**理论上可原样工作**
- **但**：README 明确写了"实机测试按 Lab_Week_08 顺序"，mac 上从未做过该流程，安全相关的现场验证不能靠代码审查替代

---

## 四、附带的平台差异（不阻断，但会让人困惑）

| 项         | Windows                       | macOS                                       | 处理                               |
| --------- | ----------------------------- | ------------------------------------------- | -------------------------------- |
| 中文路径      | 曾需 `imencode`/`tofile` 绕坑     | 原生 UTF-8，更宽松                                | 现有写法在 mac 上也正确，无需回退              |
| 文件编码      | `PYTHONUTF8=1` 强制             | 默认 UTF-8                                    | 环境变量留着无害                         |
| 相机权限      | 无                             | 首次访问弹 TCC 授权，**由运行它的宿主程序（终端 / .app）承担**     | 文档需说明"允许终端访问摄像头"                 |
| OpenCV 窗口 | `imshow` 稳定                   | 需主线程，CLI 场景 OK；`opencv-python` 非 headless 版 | 装 `opencv-python` 而非 `-headless` |
| 高 DPI     | `QT_AUTO_SCREEN_SCALE_FACTOR` | Retina 缩放逻辑不同                               | 现有 `PassThrough` 策略在 mac 可用      |
| 单位/坐标     | 一致                            | 一致                                          | 无影响                              |

---

## 五、三条实施路线

### 路线 A：最小可用（约 1.5 人日）—— 推荐先做

目标：在这台 Mac 上把 15 个菜单项全部点得通，实机以外都能演示。

1. 建 venv：`python3 -m venv .venv && pip install numpy opencv-python pyserial`（PySide6 单独一个 venv）
2. 改 `code/camera.py` 的 `CAP_DSHOW` → 平台分支
3. 改两处 `os.startfile` → `open`
4. 改 `launch.py` 三处解释器路径
5. 新增 `START.command`
6. YOLOE 单独 venv + `pip install torch ultralytics`，`yolo_addons` 在 mac 跳过
7. 跑 `code/test_*.py` 与 `ready_source/tests/*` 确认算法层无回归

交付物：能在 mac 上完整走一遍教学流程，不含 `.app`、不含固件烧录。

### 路线 B：完整对标（约 5 人日）

在 A 之上：

1. 重写 PyInstaller spec（去 UPX、去 ICU 过滤、加 `BUNDLE`），产出 `XiaoYRobot.app`
2. ad-hoc 签名 + 隔离属性说明；若要对学生分发，评估公证
3. 固件刷写改为 avrdude/arduino-cli 流程，重写 `Firmware_Upload_Guide`
4. 文档层：`Environment_Guide.txt`、`README.md` 增加 mac 章节，重算 YOLOE 耗时
5. 统一 ultralytics 版本口径（8.3.40 vs 8.4.150）

### 路线 C：双平台教学包（约 8 人日）

再往上：把平台差异抽成 `platform_layer.py`，两个平台共用一份 `launch.py`；CI 各出一份产物；把"模拟优先、实机需确认"的安全设计在两个平台保持一致。

---

## 六、风险登记

| 风险                       | 等级    | 说明                  | 缓解                                                 |
| ------------------------ | ----- | ------------------- | -------------------------------------------------- |
| 实机从未在 mac 验证             | **高** | 涉及动机械臂，代码审查不能替代现场试跑 | 先在悬空高度、低速、有人按电源的环境做 dry run                        |
| `.app` 未签名被 Gatekeeper 拦 | 中高    | 学生侧"双击没反应"是最高频故障    | 分发说明 + `xattr` 命令，或走公证                             |
| ultralytics 版本口径不一致      | 中     | 影响 `-pf` 权重加载与耗时可比性 | 以 `model_card.json` 记录的 8.4.150 为准，回改 requirements |
| 相机 TCC 权限                | 中     | 终端未授权时静默打不开         | 首次运行引导 + 文档说明                                      |
| Apple GPU 未启用            | 低     | 只是慢，不影响功能           | 明确 `cpu` 口径，或另测 `mps`                              |
| 固件只能烧不能改                 | 低     | 无 `.ino` 源码         | 向原厂索要源码；短期无影响                                      |
| PyInstaller 不能交叉编译       | 低     | mac 包必须在 mac 上出     | 无，接受即可                                             |



---

## 七、验收标准建议

迁移完成的判定，建议不只看"能不能启动"，而按原包的严谨程度对齐：

1. `code/test_*.py` 全绿，且是 mac 上原生跑出来的结果
2. 15 个菜单项逐个走通并截图存档（实机项标注"未验证"）
3. `ready_source` 在**模拟模式**下完成一次完整的识别 → 三点标定 → 预览搬运流程
4. YOLOE 四个尺寸在 mac 上重出耗时中位数，写回 `model_card.json`，并注明平台
5. 实机项单独出一份 mac 版接线与验证清单，**未通过前不得在文档中标记为"支持"**

---

## 八、一句话建议

先走路线 A：改动集中在 6 个文件、不到 30 行代码，就能让这台 Mac 具备完整的**教学与模拟**能力；`.app` 打包和固件刷写属于第二阶段，且它们的风险远低于"在 mac 上直接动机械臂"这件事——后者必须现场验证，不能凭代码推断通过。

---

*本报告基于静态审读。所有"可运行"判断均为代码层结论，未经实际执行验证。*
