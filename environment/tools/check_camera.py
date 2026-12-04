"""检查摄像头权限，并指出需要授权的具体程序。Camera permission check."""

import os
import sys


def host_app():
    """Name the application macOS will ask for camera access. / 判断 macOS 会向哪个程序要授权。"""
    bundles = {
        "com.apple.Terminal": "终端 / Terminal",
        "com.googlecode.iterm2": "iTerm",
        "com.tencent.workbuddy.mac": "WorkBuddy",
        "com.microsoft.VSCode": "Visual Studio Code",
        "dev.warp.Warp-Stable": "Warp",
    }
    frozen = getattr(sys, "frozen", False)  # 打包成 .app 后由应用自己承担。 / A bundled .app answers for itself.
    if frozen:
        return "XiaoYRobot.app"

    bundle = os.environ.get("__CFBundleIdentifier", "")  # 宿主程序的包标识。 / Bundle id of the host application.
    if bundle in bundles:
        return bundles[bundle]

    term = os.environ.get("TERM_PROGRAM", "")  # 终端类程序会设置这个变量。 / Terminal programs set this.
    known = {
        "Apple_Terminal": "终端 / Terminal",
        "iTerm.app": "iTerm",
        "vscode": "Visual Studio Code",
        "WarpTerminal": "Warp",
        "Hyper": "Hyper",
    }
    if term in known:
        return known[term]

    return bundles.get(bundle, bundle or term or "当前运行 python 的程序")


def main():
    try:
        import cv2
    except ImportError:
        print("未安装 opencv-python，请先运行 ./setup_macos.command")
        return 1

    app = host_app()
    print(f"OpenCV {cv2.__version__}")
    print(f"权限归属：{app}\n")

    backend = cv2.CAP_AVFOUNDATION if sys.platform == "darwin" else cv2.CAP_ANY
    found = []
    for index in range(4):
        cap = cv2.VideoCapture(index, backend)
        try:
            if not cap.isOpened():
                continue
            for _ in range(15):
                ok, frame = cap.read()
                if ok and frame is not None:
                    found.append((index, frame.shape[1], frame.shape[0]))
                    break
        finally:
            cap.release()

    if not found:
        print("结论：没有可用的摄像头画面。")
        print()
        print("如果上方出现 'not authorized to capture video'，就是系统权限未授予：")
        print("  1. 打开 系统设置 → 隐私与安全性 → 相机")
        print(f"  2. 在列表中找到「{app}」并打开开关")
        print("  3. 完全退出该程序（⌘Q，不是关窗口），再重新打开")
        print()
        print("列表里找不到它时，先在终端执行一次下面这条命令重置权限，再重跑本脚本触发弹窗：")
        print("  tccutil reset Camera")
        return 1

    print("结论：摄像头可用")
    for index, width, height in found:
        print(f"  编号 {index} → {width}×{height}")
    print()
    print("把这个编号填进 START.command 的菜单 2（选择或切换摄像头）即可。")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
