# macOS 固件刷写方案（替代 XLoader）

---

## 一、结论

**XLoader 没有 macOS 版本**（作者只发布 Windows 程序，官网 xloader.cc 也只有 .exe）。但它底层就是 avrdude，所以 mac 上换一个壳即可，**不需要原厂的任何东西**。

本机已装好：

| 组件 | 版本 | 位置 |
|---|---|---|
| arduino-cli | 1.6.0 | `environment/tools/arduino-cli`（随包，34 MB） |
| avrdude | 8.0-arduino.1 | `~/Library/Arduino15/packages/arduino/tools/avrdude/8.0.0-arduino1/bin/avrdude` |
| arduino:avr 内核 | 1.8.8 | 同上目录树 |

四点五小时前这条链路上唯一没验证的是真实硬件——因为没插机械臂。

---

## 二、固件包现状

`firmware/package1/hex/` 下 4 个 `.hex`，**没有 `.ino` 源码**：

| 文件 | 对应版本 | 大小 |
|---|---|---|
| `robotArm_v3.0.0.xipan.ino.hex` | 吸盘版（当前 GUI 标题显示的就是 MKS 吸盘版） | 106 KB |
| `robotArm_v3.0.0.xipan.nops2.ino.mega.hex` | 吸盘版，nops2 变体（疑似关闭省电，未确认） | 78 KB |
| `robotArm_v3.0.0.jiazhua.ino.mega.hex` | **夹爪版**（换夹爪必须刷这个） | 106 KB |
| `robotArm_v3.0.0.rail.ino.mega.hex` | 滑轨版 | 102 KB |

**换末端类型必须连同固件一起换。** `M13/M14`（吸盘）和 `M3/M5`（夹爪）是固件层面实现的指令，吸盘固件里没有夹爪指令的处理逻辑；虽然串口本身能识别 `M3` 这类命令，但吸盘固件并没有实现夹爪的动作逻辑，发过去要么无效果、要么报 `COMMAND NOT RECOGNIZED`（这一点已用 `M115` 验证过固件会对未知指令返回该错误）。

没有 `.ino` 意味着**只能烧、不能改**。要改固件逻辑必须向原厂要源码。

---

## 三、刷写步骤

**最省事的方式：双击 `flash_firmware_macos.command`**（在 Programs 根目录）。它会列出 4 个固件的中文说明、列出当前端口、要求输入 `FLASH` 确认后才执行，失败时给出常见原因。

下面是不用脚本时的命令行方式。

### 1. 找端口

```
cd /Users/zhj/Documents/Programs
./environment/tools/arduino-cli board list
```

插上机械臂后多出来的那一行就是目标端口。**注意名称能反推芯片类型**：

| 设备名 | 说明 |
|---|---|
| `/dev/cu.usbmodem14101` 之类 | 原生 ATmega16U2（官方 Mega2560），macOS 免驱 |
| `/dev/cu.wchusbserial1420` 之类 | CH340/CH341 转串口，见第四节 |
| `/dev/cu.usbserial-XXXX` | FTDI 或 CP210x 转串口 |

### 2. 烧录

```
./environment/tools/arduino-cli upload \
  -p /dev/cu.usbmodem14101 \
  --fqbn arduino:avr:mega \
  --input-file firmware/package1/hex/robotArm_v3.0.0.xipan.ino.hex
```

`arduino:avr:mega` 默认 CPU 就是 ATmega2560，不用额外参数。看到 `avrdude done. Thank you.` 即成功。

### 3. 备用：直接用 avrdude（不经 arduino-cli）

```
AVR=~/Library/Arduino15/packages/arduino/tools/avrdude/8.0.0-arduino1
$AVR/bin/avrdude -C $AVR/etc/avrdude.conf \
  -p atmega2560 -c wiring -P /dev/cu.usbmodem14101 -b 115200 -D \
  -U flash:w:firmware/package1/hex/robotArm_v3.0.0.xipan.ino.hex:i
```

`-c wiring` 对应 Arduino 的 STK500v2 bootloader；`-b 115200` 是 Mega2560 官方 bootloader 的波特率；`-D` 禁止先擦除整片（加快速度，与 XLoader 行为一致）。

---

## 四、CH341 驱动：已实测，**不需要安装**

2026-11-18 实机接上后的检测结果：

```
USB:  Vendor ID 0x1a86  Product ID 0x7523    → WCH CH340/CH341
端口: /dev/cu.usbserial-140                   → macOS 系统自带驱动已接管
```

**结论：不用装任何驱动。** 系统自带的 CH34x 驱动已经把设备枚举成 `usbserial-140`，这个命名（`usbserial-*` 而不是 `wchusbserial-*`）正是系统内置驱动接管、而非 WCH 第三方驱动在工作的标志。

如果之前按老教程装了第三方 kext，反而会和内置驱动抢同一个设备，导致端口反复掉线。当前系统里没有第三方串口 kext 加载，状态干净。

### 端口命名速查

| 设备名 | 含义 | 需要做什么 |
|---|---|---|
| `/dev/cu.usbserial-140` | 系统内置 CH34x 驱动接管 | **什么都不用做**（本机当前状态） |
| `/dev/cu.wchusbserial1420` | WCH 第三方驱动接管 | 也能用，但没必要装 |
| `/dev/cu.usbmodem14101` | 原生 ATmega16U2（官方 Mega2560） | 免驱 |
| 什么都没有 | 没识别 / 是充电线 | 换线换口，仍无才考虑装驱动 |

### 万一别的机器上真的没端口

下载官方驱动：`https://www.wch.cn/downloads/CH34XSER_MAC_ZIP.html`。Apple Silicon 上优先选 DriverKit 版（`CH34xVCPDriver`），它不需要关闭 SIP；老的 kext 版可能装不上。装完要重启，并在「系统设置 → 隐私与安全性」放行系统扩展。

---

## 五、风险

| 风险 | 说明 | 缓解 |
|---|---|---|
| 烧录中断变砖 | Mega2560 有 bootloader，正常情况可重烧，不是真"砖" | 用带数据线的短线直连，不要经 USB hub |
| 选错 hex | 吸盘版刷成夹爪版，末端指令不对 | 刷之前确认末端类型；刷完用 `tool on / tool off` 空载验证 |
| 串口被占用 | GUI 或 Arduino IDE 的串口监视器开着，avrdude 会拿不到端口 | 先关掉所有占用串口的程序 |
| 供电不足 | 笔记本 USB 口带不动舵机 | 机械臂单独供电，刷写时舵机不要动作 |
| 波特率不匹配 | 非官方 bootloader 可能不是 115200 | 报 `stk500v2_ReceiveMessage(): timeout` 时改 `-b 57600` 试 |

---

## 六、与原流程的对应关系

| XLoader（Windows） | 本方案（macOS） |
|---|---|
| 选 .hex 文件 | `--input-file` 参数 |
| 选 COM3 | `-p /dev/cu.*` |
| Device: Mega(ATMEGA2560) | `--fqbn arduino:avr:mega` |
| Baud rate: 115200 | 由 fqbn 自动决定（avrdude 手写时用 `-b 115200`） |
| Upload 按钮 | `arduino-cli upload` |
| 要求路径无中文 | 无需此限制，但保持无空格更省事 |
