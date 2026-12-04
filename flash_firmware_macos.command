#!/bin/zsh
# 在 macOS 上给机械臂主控板刷固件，替代 Windows 的 XLoader。
# Flash the controller firmware on macOS; the replacement for XLoader.
set -u
cd "$(dirname "$0")"

CLI="environment/tools/arduino-cli"
HEXDIR="firmware/package1/hex"

note() { print -r -- "$1" }

if [ ! -x "$CLI" ]; then
  note "缺少 $CLI，请确认 environment/tools 目录完整。"
  exit 1
fi

note "=============================================="
note " 机械臂固件刷写 / Controller firmware upload"
note "=============================================="
note ""
note "刷写会覆盖主控板现有固件。开始前请："
note "  1. 机械臂单独供电，舵机不要动作"
note "  2. 用数据线直连，不要经 USB Hub"
note "  3. 关掉其它占用串口的程序（本程序、Arduino IDE 等）"
note ""

note "步骤 1｜选择固件："
i=1
typeset -a FILES
for f in "$HEXDIR"/*.hex; do
  FILES+=("$f")
  case "$f" in
    *jiazhua*) desc="夹爪版  gripper" ;;
    *rail*)    desc="滑轨版  rail" ;;
    *xipan.nops2*) desc="吸盘版 nops2  xipan (variant)" ;;
    *xipan*)   desc="吸盘版  suction" ;;
    *)         desc="" ;;
  esac
  note "  $i) ${f:t}   $desc"
  i=$((i+1))
done
note "  0) 取消"
printf "选择编号 [0]: "
read -r pick
[ -z "$pick" ] && pick=0
if [ "$pick" = "0" ]; then note "已取消。"; exit 0; fi
if [ "$pick" -lt 1 ] 2>/dev/null || [ "$pick" -gt ${#FILES} ]; then
  note "无效编号。"; exit 1
fi
HEX="${FILES[$pick]}"

note ""
note "步骤 2｜选择端口（当前系统可见）："
"$CLI" board list
note ""
printf "输入端口（如 /dev/cu.usbserial-140，回车取消）: "
read -r PORT
if [ -z "$PORT" ]; then note "已取消。"; exit 0; fi
if [ ! -e "$PORT" ]; then
  note "端口 $PORT 不存在，请先插好 USB 并重试。"
  exit 1
fi

note ""
note "即将执行："
note "  固件：$HEX"
note "  端口：$PORT"
note "  板型：arduino:avr:mega (ATmega2560)"
note ""
printf "确认刷写请输入 FLASH（其它任意输入取消）: "
read -r confirm
if [ "$confirm" != "FLASH" ]; then note "已取消。"; exit 0; fi

note ""
"$CLI" upload -p "$PORT" --fqbn arduino:avr:mega --input-file "$HEX"
status=$?
note ""
if [ $status -eq 0 ]; then
  note "刷写完成。请拔插 USB 或按复位让主控板运行新固件。"
  note "换过末端类型时，务必重新做工具验证与三点标定。"
else
  note "刷写失败（退出码 $status）。常见原因："
  note "  - 端口被占用：关掉本程序 / Arduino IDE 的串口监视器"
  note "  - 波特率不匹配：用 avrdude 手写时改 -b 57600 试"
  note "  - 线是充电线或经了 Hub：换直连数据线"
fi
print -r -- ""
read -r "?按回车关闭窗口 / Press Enter to close"
exit $status
