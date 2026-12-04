from __future__ import annotations

import argparse
import os
import sys
from pathlib import Path

from PySide6.QtCore import Qt
from PySide6.QtGui import QGuiApplication
from PySide6.QtWidgets import QApplication, QInputDialog

from xiaoy_robot import __version__
from xiaoy_robot.main_window import MainWindow


def main() -> int:
    parser = argparse.ArgumentParser(description="小Y机械臂视觉控制台")
    parser.add_argument(
        "--simulation",
        action="store_true",
        help="优先选择安全模拟器和模拟摄像头",
    )
    parser.add_argument("--version", action="version", version=__version__)
    parser.add_argument(
        "--self-test",
        type=Path,
        help="run isolated simulator checks and write a JSON report",
    )
    parser.add_argument(
        "--language",
        choices=("zh", "en"),
        help="skip the startup language chooser (zh or en)",
    )
    args = parser.parse_args()
    if args.self_test:
        args.self_test = args.self_test.resolve()
        os.environ["XIAOY_DATA_DIR"] = str(
            args.self_test.parent / (args.self_test.stem + "_settings")
        )
        args.simulation = True
        args.language = args.language or "en"

    os.environ.setdefault("QT_AUTO_SCREEN_SCALE_FACTOR", "1")
    # Qt only honours this before the application object exists; macOS warns otherwise.
    # Qt 要求此设置在建应用对象之前完成，否则 macOS 会告警且设置被忽略。
    QGuiApplication.setHighDpiScaleFactorRoundingPolicy(
        Qt.HighDpiScaleFactorRoundingPolicy.PassThrough
    )
    app = QApplication(sys.argv)
    app.setApplicationName("小Y机械臂视觉控制台")
    app.setOrganizationName("XiaoYRobot")
    language = args.language
    if language is None:
        choice, accepted = QInputDialog.getItem(
            None,
            "语言 / Language",
            "请选择界面语言 / Select interface language:",
            ["中文", "English"],
            0,
            False,
        )
        if not accepted:
            return 0
        language = "en" if choice == "English" else "zh"
    window = MainWindow(force_simulation=args.simulation, language=language)
    window.show()
    if args.self_test:
        from xiaoy_robot.self_test import schedule_self_test

        schedule_self_test(window, app, args.self_test)
    return app.exec()


if __name__ == "__main__":
    raise SystemExit(main())
