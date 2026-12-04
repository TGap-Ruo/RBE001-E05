"""项目路径、双语提示和本地设置。Local project paths, messages and settings."""

from pathlib import Path  # Locate files independently of the current terminal directory. / 文件定位不依赖当前终端目录。
import json  # Read and save named settings. / 读写带名称的设置。

ROOT = Path(__file__).resolve().parent.parent  # Programs is two levels above this file. / 此文件向上两级是 Programs。
DATA = ROOT / "data"  # Keep generated results separate from code. / 生成结果与代码分开存放。
DATA.mkdir(exist_ok=True)  # A new package may not have run before. / 新资料包可能尚未运行过。
LANG = (ROOT / "language.txt").read_text(encoding="utf-8").strip()  # Read the launcher's language choice. / 读取启动器保存的语言选择。


def tr(zh, en):
    """Select one interface language. / 选择一种界面语言。"""
    return zh if LANG == "zh" else en


def shortcut_key(value):
    """Treat uppercase and lowercase shortcuts alike. / 大小写快捷键按同一操作处理。"""
    key = value & 0xFF  # Keep the OpenCV key-code byte. / 保留 OpenCV 按键码低八位。
    return key + 32 if ord("A") <= key <= ord("Z") else key


def read(path):
    """Read UTF-8 JSON, accepting a Windows BOM. / 读取 UTF-8 JSON，兼容 Windows 字节顺序标记。"""
    return json.loads(path.read_text(encoding="utf-8-sig"))


# Replace via temporary JSON so partial writes cannot overwrite good settings.
# 通过临时 JSON 替换，避免未完成的写入覆盖有效配置。
def write(path, value):
    """Save complete JSON without truncating a previous good file on conversion failure. / 完整保存 JSON，转换失败不破坏旧文件。"""
    path.parent.mkdir(parents=True, exist_ok=True)  # Create only the result's containing folders. / 只建立结果所需目录。
    text = json.dumps(value, ensure_ascii=False, indent=2, allow_nan=False)  # Reject invalid numbers before touching the old file. / 写文件前拒绝无效数值。
    temp = path.with_suffix(path.suffix + ".tmp")  # Stage the complete new text. / 暂存完整新内容。
    temp.write_text(text, encoding="utf-8")  # Preserve Chinese characters. / 保留中文字符。
    temp.replace(path)  # Replace only after writing succeeds. / 写入成功后才替换。


# Named parameters live in data; configuration is separate from executable code.
# 命名参数放在 data，配置与可执行代码分开。
def settings():
    """Merge saved choices into safe first-run image defaults. / 将已保存选择合并到首次运行的图像默认值。"""
    path = DATA / "settings.json"  # This file is created by the student's actions. / 此文件由学生操作生成。
    # No camera or physical tool is verified by these defaults. / 默认值不代表相机或实物末端已验证。
    defaults = {
            "camera": None,
            "width": 1280,
            "height": 720,
            "hsv_low": [35, 70, 50],
            "hsv_high": [85, 255, 255],
            "min_area": 500,
            "red_hue_width": 12,
            "red_s_min": 55,
            "use_intrinsics": False,
        }
    defaults.update(read(path) if path.exists() else {})  # Previously saved choices override image defaults. / 已保存选择覆盖图像默认值。
    return defaults


def save_settings(cfg):
    """Save the current teaching-program choices. / 保存当前教学程序的选择。"""
    write(DATA / "settings.json", cfg)


def invalidate_calibration(reason):
    """Retain old measurements but mark them unusable after setup changes. / 保留旧测量值，但在配置改变后标记为不可用。"""
    for name in ("intrinsics.json", "eye_hand.json"):  # Handle both optional intrinsic data and the robot mapping. / 同时处理可选内参数据与机器人映射。
        file = DATA / name  # Each mapping has its own record. / 每种映射有独立记录。
        if file.exists():  # Do not invent a calibration that never happened. / 不凭空建立未做过的标定。
            model = read(file)  # Retain the measurements for diagnosis. / 保留测量值供排查。
            model["valid"] = False  # Block continued use. / 禁止继续使用。
            model["invalid_reason"] = reason  # Explain what changed. / 说明改变了什么。
            write(file, model)  # Save the invalidation. / 保存失效状态。


def open_local(path):
    """Open one local file in the system's default application. / 用系统默认程序打开本地文件。"""
    import os  # Needed to detect the Windows-only launcher. / 用于判断仅 Windows 提供的启动函数。
    import subprocess  # Needed for the command-line opener. / 调用命令行打开程序。

    target = str(path)  # Accept a Path or a string. / 同时接受 Path 与字符串。
    if hasattr(os, "startfile"):  # Windows only; there is no opener command. / 仅 Windows 有此函数。
        os.startfile(target)  # Never needs shell quoting. / 不需要处理命令行引号。
    else:  # macOS uses open, Linux uses xdg-open. / macOS 用 open，Linux 用 xdg-open。
        opener = "open" if os.uname().sysname == "Darwin" else "xdg-open"  # This branch never runs on Windows. / 此分支不会在 Windows 执行。
        subprocess.run([opener, target], check=False)  # A missing viewer must not abort the lesson. / 缺少查看程序不应中断实验。


def save_image(path, frame):
    """Save a PNG to paths that may contain Chinese characters. / 将 PNG 保存到可含中文的路径。"""
    import cv2  # Import only when an image is saved. / 保存图片时才导入。

    path.parent.mkdir(parents=True, exist_ok=True)  # Create the destination folder. / 建立目标目录。
    ok, encoded = cv2.imencode(".png", frame)  # Encode in memory before filesystem access. / 先在内存编码，再访问文件系统。
    if not ok:  # Do not report a saved image after encoding failure. / 编码失败不能声称已保存。
        raise ValueError("PNG encoding failed")
    encoded.tofile(str(path))  # NumPy supports the Unicode file path. / NumPy 支持 Unicode 文件路径。
