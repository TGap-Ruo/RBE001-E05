"""Dispatch classroom modes; launch.py owns the only numbered menu. / 分发课堂功能，编号菜单只由 launch.py 提供。"""
import argparse  # Command-line mode selection. / 命令行功能选择。
import sys  # Runtime details and exit code. / 运行环境与退出码。
import traceback  # Error evidence for the instructor. / 留给老师的错误信息。
import subprocess  # Return direct launches to the one main menu. / 直接启动时转到唯一主菜单。
from common import ROOT, DATA, tr  # Shared package paths and messages. / 共用路径与提示。


def doctor():
    """Check software imports without opening devices. / 检查软件依赖，不打开设备。"""
    import cv2, numpy, serial  # Confirm the required libraries load. / 确认依赖库可以加载。
    print("Python", sys.version.split()[0], "OpenCV", cv2.__version__, "NumPy", numpy.__version__, "pyserial", serial.__version__)  # Show installed versions. / 显示已安装版本。
    print(tr("基础环境正常；未打开摄像头或串口。", "Base environment OK; no camera or serial port opened."))


def run(mode):
    """Dispatch one named mode to its implementation. / 将功能名称分发给对应实现。"""
    if mode == "doctor":  # Environment check. / 环境检查。
        doctor()  # No devices opened. / 不打开设备。
    elif mode == "demo":  # Illustrated offline mapping. / 图解离线坐标映射。
        from offline_mapping import main  # Load simulation only when requested. / 仅按需加载模拟。
        main()  # Opens a local explanation, not hardware. / 打开本地图解，不连接硬件。
    elif mode == "camera-select":  # Choose the actual camera. / 选择实际相机。
        from camera import choose  # Shared chooser. / 共用选择器。
        choose()  # Save the identified device. / 保存辨认出的设备。
    elif mode in ("camera", "color", "tune", "template"):  # Independent visual experiments. / 独立视觉实验。
        from vision import preview  # No serial functions. / 不包含串口操作。
        preview(mode)  # Open the requested preview. / 打开所需预览。
    elif mode in ("tool", "robot"):  # Existing guarded hardware teaching path. / 已有的受保护实机教学流程。
        from common import settings  # Read current configuration. / 读取当前配置。
        from robot_lesson import setup_tool, session  # Preserve safety checks. / 保留安全检查。
        setup_tool(settings()) if mode == "tool" else session()  # Tool setup or robot session. / 工具设置或机器人会话。
    elif mode == "ports":  # Enumerate, do not connect. / 只枚举，不连接。
        from serial.tools import list_ports  # OS serial-port listing. / 系统串口列表。
        print([(port.device, port.description) for port in list_ports.comports()] or tr("未发现串口。", "No serial ports found."))
    elif mode == "tests":  # Hardware-free regression tests. / 不连接硬件的回归测试。
        import unittest  # Standard Python test runner. / Python 标准测试工具。
        suite = unittest.defaultTestLoader.discover(str(ROOT / "code"), "test_*.py")  # Find tests in the teaching code. / 查找教学代码测试。
        if not unittest.TextTestRunner(verbosity=2).run(suite).wasSuccessful():  # Report failures honestly. / 如实报告失败。
            raise RuntimeError("Tests failed / 测试未通过")
    else:  # Reject obsolete or misspelled modes. / 拒绝已撤下或拼写错误的功能。
        raise ValueError("Use Programs/START.cmd to select a current function. / 请用 Programs/START.cmd 选择现有功能。")


def main():
    """Use one shared launcher and report actionable errors. / 使用唯一启动菜单，报告可处理的错误。"""
    parser = argparse.ArgumentParser()  # Read an optional named mode. / 读取可选功能名。
    parser.add_argument("mode", nargs="?")  # Receive the function selected in START.cmd. / 接收 START.cmd 中选定的功能。
    mode = parser.parse_args().mode  # Selected mode. / 所选功能。
    if mode is None:  # A direct launch returns to the official menu. / 直接启动时进入正式菜单。
        raise SystemExit(subprocess.call([sys.executable, str(ROOT / "launch.py")], cwd=ROOT))
    try:  # Keep errors visible and record detail. / 显示错误并记录详情。
        run(mode)  # Run the chosen function. / 运行所选功能。
    except Exception as error:  # Return failure instead of claiming success. / 失败时不宣称完成。
        (DATA / "last_error.txt").write_text(traceback.format_exc(), encoding="utf-8")  # Preserve diagnostic detail. / 保留诊断信息。
        print(tr("本步骤未完成，请找 TA 或老师：", "This step did not complete; ask the TA or instructor:"), error)
        raise SystemExit(1)  # Non-zero status reaches the launcher. / 将失败状态返回启动器。


if __name__ == "__main__":  # Do not run on import. / 导入时不运行。
    main()  # Start the selected mode. / 启动所选功能。
