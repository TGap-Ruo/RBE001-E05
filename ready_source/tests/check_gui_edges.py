"""Fresh-position failure paths using a fake transport; no hardware is opened."""

import os
import sys
from pathlib import Path
from unittest.mock import patch

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))
os.environ["XIAOY_DATA_DIR"] = str(ROOT / "tmp" / "gui_edge_settings")

from PySide6.QtWidgets import QApplication
from test_transport import FakePort

from xiaoy_robot.config import AppSettings
from xiaoy_robot.main_window import MainWindow

app = QApplication([])
w = MainWindow(force_simulation=True, language="en")
errors = []
w.serial.error.disconnect(w.show_error)
w.serial.error.connect(errors.append)
c = w.serial
c._connected = True
port = FakePort()
c._serial = port
w.stack_x.setValue(40)
w.stack_y.setValue(222)
w.stack_z.setValue(-99)
w._save_settings()
assert AppSettings.load().motion.stack_x == 40
w.set_stack_here()
assert w.stack_x.value() == 40
assert not w.set_stack_here_button.isEnabled()
c._poll()
port.rx = b"[INFO] CURRENT POSITION: [X:81.50 Y:233.25"
c._poll()
assert w.stack_x.value() == 40
port.rx = b" Z:-101.50 E:0]\r\n"
c._poll()
assert (w.stack_x.value(), w.stack_y.value(), w.stack_z.value()) == (
    81.5,
    233.25,
    -101.5,
)
assert AppSettings.load().motion.stack_x == 81.5
assert w.set_stack_here_button.isEnabled()

# Out-of-range reports must not silently clamp and save a different location.
w.set_stack_here()
c._next_send = 0
c._poll()
port.rx = b"CURRENT POSITION: [X:999 Y:233 Z:-101]\r\n"
c._poll()
assert w.stack_x.value() == 81.5
assert "unchanged" in w.stack_status.text()

# Timeout must leave previous placement intact and return UI to an idle state.
w.set_stack_here()
c._next_send = 0
c._poll()
with patch(
    "xiaoy_robot.serial_controller.time.monotonic", return_value=c._deadline + 1
):
    c._poll()
assert w.stack_x.value() == 81.5
assert not c.is_connected and not c.busy
assert "unchanged" in w.stack_status.text()
assert errors and "timed out" in errors[-1]
w.close()
print(
    "GUI_EDGE_OK: persisted edits, fragmented fresh report, range rejection, timeout preservation"
)
