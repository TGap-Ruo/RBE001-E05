#!/bin/zsh
# macOS / Linux 入口，等价于 Windows 的 START.cmd。
# macOS and Linux entry point; the counterpart of START.cmd.
set -u
cd "$(dirname "$0")"

if [ ! -x .venv/bin/python ]; then
  print -r -- "首次运行，正在准备环境 / First run, preparing the environment"
  ./setup_macos.command || exit 1
fi

.venv/bin/python -X utf8 launch.py "$@"
status=$?
print -r -- ""
print -r -- "程序结束，退出码 $status / Finished with exit code $status"
read -r "?按回车关闭窗口 / Press Enter to close"
exit $status
