from unittest.mock import patch

import pytest
from PySide6.QtCore import QCoreApplication

from xiaoy_robot.serial_controller import SerialController


class FakePort:
    def __init__(self):
        self.writes = []
        self.rx = b""
        self.closed = False
        self.partial = False

    @property
    def in_waiting(self):
        return len(self.rx)

    def read(self, size):
        data, self.rx = self.rx[:size], self.rx[size:]
        return data

    def write(self, packet):
        self.writes.append(packet)
        return 1 if self.partial else len(packet)

    def close(self):
        self.closed = True


@pytest.fixture
def transport():
    app = QCoreApplication.instance() or QCoreApplication([])
    controller = SerialController()
    controller._connected = True
    port = FakePort()
    controller._serial = port
    yield controller, port, app
    controller.disconnect_device()


def test_burst_is_one_transaction_and_report_gates_motion(transport):
    c, port, _ = transport
    finished = []
    c.program_finished.connect(finished.append)
    assert c.send_program(["G91", "G1 X5 F60", "G90"], tag="jog")
    for _ in range(100):
        assert not c.send_program(["G91", "G1 X5 F60", "G90"])
    with patch("xiaoy_robot.serial_controller.time.monotonic", return_value=100):
        c._poll()
        c._poll()
    assert port.writes == [b"G91\r"]
    with patch("xiaoy_robot.serial_controller.time.monotonic", return_value=100.11):
        c._poll()
    assert port.writes[-1] == b"M114\r"
    # Generic acknowledgements must not release the barrier.
    port.rx = b"ok\r\n"
    with patch("xiaoy_robot.serial_controller.time.monotonic", return_value=101):
        c._poll()
    assert len(port.writes) == 2
    for cycle in range(3):
        port.rx = b"[INFO] CURRENT POSITION: [X:5 Y:205 Z:180 E:0]\r\n"
        with patch(
            "xiaoy_robot.serial_controller.time.monotonic", return_value=102 + cycle
        ):
            c._poll()
        with patch(
            "xiaoy_robot.serial_controller.time.monotonic", return_value=102.2 + cycle
        ):
            c._poll()
    assert port.writes == [
        b"G91\r",
        b"M114\r",
        b"G1 X5 F60\r",
        b"M114\r",
        b"G90\r",
        b"M114\r",
    ]
    assert finished == ["jog"]
    assert not c.busy


def test_timeout_cancels_unsent_motion_and_disconnects(transport):
    c, port, _ = transport
    c.send_program(["M114", "G1 X200 F60"])
    with patch("xiaoy_robot.serial_controller.time.monotonic", return_value=10):
        c._poll()
    with patch("xiaoy_robot.serial_controller.time.monotonic", return_value=200):
        c._poll()
    assert port.writes == [b"M114\r"]
    assert port.closed and not c.busy and not c.is_connected


def test_partial_write_stops_entire_transaction(transport):
    c, port, _ = transport
    port.partial = True
    c.send_program(["G90", "G1 X100 F60"])
    c._poll()
    assert port.writes == [b"G90\r"]
    assert port.closed and not c.busy


def test_reset_drops_simulator_queue():
    app = QCoreApplication.instance() or QCoreApplication([])
    c = SerialController()
    c.connect_device("SIMULATOR")
    c.send_program(["G1 X100 F60"])
    c.firmware_reset()
    c._poll()
    assert c.position == (0, 205, 180)
    assert not c.busy
    c.disconnect_device()
    assert app is not None
