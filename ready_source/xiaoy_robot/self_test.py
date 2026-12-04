"""Opt-in end-to-end check, isolated from real hardware and user configuration."""

from __future__ import annotations

import json
import time
import traceback
from pathlib import Path
from unittest.mock import patch

import cv2
import numpy as np
from PySide6.QtCore import QTimer
from PySide6.QtWidgets import QMessageBox

from .config import AppSettings, CalibrationData, VisionSettings
from .vision import auto_tune_red, detect_circles


def schedule_self_test(window, app, report_path: Path) -> None:
    timer = QTimer(window)
    timer.setInterval(50)
    state = {"phase": "jog", "started": time.monotonic()}
    checks = []
    window.serial.connect_device("SIMULATOR")
    window.camera_combo.setCurrentIndex(window.camera_combo.findData(-1))
    window.toggle_camera()
    window.arm_checkbox.setChecked(True)
    window.jog_distance.setValue(5)
    for _ in range(100):
        window.jog("X", 1)
    errors = []
    # A test error must produce a failing report, not wait inside a modal dialog.
    window.show_error = errors.append

    def finish(error: str | None = None) -> None:
        timer.stop()
        report_path.parent.mkdir(parents=True, exist_ok=True)
        report_path.write_text(
            json.dumps(
                {
                    "ok": error is None,
                    "error": error,
                    "checks": checks,
                    "language": window.language,
                    "window_title": window.windowTitle(),
                    "size": [window.width(), window.height()],
                },
                ensure_ascii=False,
                indent=2,
            ),
            encoding="utf-8",
        )
        window.close()
        app.exit(1 if error else 0)

    def tick() -> None:
        try:
            if errors:
                raise RuntimeError(str(errors))
            if time.monotonic() - state["started"] > 45:
                raise TimeoutError(f"Self-test phase timed out: {state['phase']}")
            if (
                state["phase"] == "stop-pick"
                and window._cycle_is_pick
                and window.serial.busy
            ):
                window.request_stop_after_cycle()
                state["phase"] = "stopped"
            if window.serial.busy:
                return
            if state["phase"] == "jog":
                assert window.serial.position == (5, 205, 180), window.serial.position
                checks.append("100 jog clicks execute exactly one 5 mm step")
                frame = np.full((400, 600, 3), 120, np.uint8)
                cv2.circle(frame, (170, 180), 60, (20, 20, 220), -1)
                cv2.circle(frame, (370, 180), 60, (185, 185, 210), -1)
                profile, count = auto_tune_red(frame, VisionSettings())
                assert count == 2 and len(detect_circles(frame, profile)[0]) == 2
                checks.append("auto-tune recovers bright and pale targets together")
                frame[:] = 120
                cv2.circle(frame, (180, 200), 65, (25, 30, 220), -1)
                cv2.circle(frame, (310, 200), 65, (25, 30, 220), -1)
                assert len(detect_circles(frame, VisionSettings())[0]) == 2
                checks.append("touching circles are detected separately")
                window.stack_x.setValue(23)
                assert window.settings.motion.stack_x == 23
                window._save_settings()
                assert AppSettings.load().motion.stack_x == 23
                checks.append("manual placement edit synchronizes and persists")
                window.set_stack_here()
                assert window.stack_x.value() == 23, (
                    "cached pose was copied prematurely"
                )
                state["phase"] = "stack"
            elif state["phase"] == "stack":
                assert window.stack_x.value() == 5
                assert AppSettings.load().motion.stack_x == 5
                checks.append(
                    "placement waits for a new position response and saves it"
                )
                if window.current_frame is None:
                    return
                window.start_auto_tune()
                state["phase"] = "tune"
            elif state["phase"] == "tune":
                if window.tuning_thread is not None:
                    return
                assert len(window.detect_once()) == 3
                checks.append("asynchronous auto-tune completes and detects 3 circles")
                window.settings.calibration = CalibrationData(
                    valid=True,
                    reference_pixel=[640, 360],
                    reference_robot=[0, 205, 100],
                    pixel_per_robot=[[-2.3, 0], [0, 2.3]],
                    image_size=[1280, 720],
                )
                window.max_blocks.setValue(2)
                window.stack_z.setValue(-105)
                with patch.object(QMessageBox, "warning", return_value=QMessageBox.Yes):
                    window.start_automation()
                assert window._auto_active
                state["phase"] = "auto"
            elif state["phase"] == "auto":
                if window._auto_active:
                    return
                assert window._stack_count == 2, window.auto_status.text()
                assert window.start_auto_button.isEnabled()
                checks.append("two automatic picks complete using position barriers")
                with patch.object(QMessageBox, "warning", return_value=QMessageBox.Yes):
                    window.start_automation()
                state["phase"] = "stop-pick"
            elif state["phase"] == "stopped":
                assert not window._auto_active
                assert window._stack_count == 1
                checks.append(
                    "stop-after-current finishes one pick and cancels the next"
                )
                for index in range(window.tabs.count()):
                    window.tabs.setCurrentIndex(index)
                    app.processEvents()
                    window.grab().save(
                        str(report_path.with_name(f"{report_path.stem}_tab{index}.png"))
                    )
                finish()
        except Exception:  # noqa: BLE001 - report callback failures and exit nonzero
            finish(traceback.format_exc())

    timer.timeout.connect(tick)
    timer.start()
