#!/bin/zsh
# 为 macOS / Linux 准备与 Windows 自带 runtime 等价的运行环境。
# Prepare the runtime that replaces the bundled Windows python.exe.
set -u
cd "$(dirname "$0")"

note() { print -r -- "$1" }

PY=""
for candidate in python3.12 python3.13 python3.11 python3; do
  if command -v "$candidate" >/dev/null 2>&1; then
    v=$("$candidate" -c 'import sys;print("%d%d"%sys.version_info[:2])' 2>/dev/null)
    case "$v" in
      311|312|313) PY=$(command -v "$candidate"); break ;;
    esac
  fi
done

if [ -n "$PY" ]; then
  note "使用 $PY 创建 .venv / Creating .venv with $PY"
  "$PY" -m venv .venv || exit 1
elif [ -x "$HOME/.local/bin/uv" ]; then
  note "系统 Python 版本不合适，改用 uv 获取 3.12 / Using uv to fetch Python 3.12"
  "$HOME/.local/bin/uv" venv --python 3.12 .venv || exit 1
else
  note "未找到 Python 3.11–3.13。"
  note "请先安装 Python 3.12：https://www.python.org/downloads/macos/"
  note "No Python 3.11–3.13 found. Install Python 3.12 from python.org."
  exit 1
fi

if [ -x "$HOME/.local/bin/uv" ]; then
  "$HOME/.local/bin/uv" pip install --python .venv/bin/python -r environment/requirements-mac.txt || exit 1
else
  .venv/bin/python -m pip install --upgrade pip || exit 1
  .venv/bin/python -m pip install -r environment/requirements-mac.txt || exit 1
fi

note "基础环境完成 / Base environment ready."

# YOLOE 依赖体积较大（torch 约 1–2 GB），仅在明确需要时安装。
# The YOLO dependencies are large; install them only when asked.
if [ "${1:-}" = "--with-yolo" ]; then
  note "正在安装 YOLOE 依赖，请耐心等待 / Installing YOLO dependencies, this takes a while"
  if [ -x "$HOME/.local/bin/uv" ]; then
    "$HOME/.local/bin/uv" venv --python 3.12 .venv_yolo || exit 1
    "$HOME/.local/bin/uv" pip install --python .venv_yolo/bin/python -r environment/requirements-yolo-mac.txt || exit 1
  else
    .venv/bin/python -m venv .venv_yolo || exit 1
    .venv_yolo/bin/python -m pip install -r environment/requirements-yolo-mac.txt || exit 1
  fi
  note "YOLOE 环境完成 / YOLO environment ready."
fi

note "下一步：双击 START.command / Next: double-click START.command"
