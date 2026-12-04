from __future__ import annotations

import re
import time
from collections import deque
from collections.abc import Iterable
from dataclasses import dataclass

from PySide6.QtCore import QObject, QTimer, Signal

from .i18n import translate

try:
    import serial
    import serial.tools.list_ports
except ImportError:  # lets the simulator and test suite run without pyserial
    serial = None


POSITION_RE = re.compile(
    r"CURRENT\s+POSITION.*?X:\s*(-?\d+(?:\.\d+)?)\s+Y:\s*(-?\d+(?:\.\d+)?)"
    r"\s+Z:\s*(-?\d+(?:\.\d+)?)",
    re.IGNORECASE,
)
AXIS_RE = re.compile(r"([XYZEFS])\s*(-?\d+(?:\.\d+)?)", re.IGNORECASE)


@dataclass(frozen=True)
class PortInfo:
    device: str
    label: str
    description: str = ""
    hwid: str = ""


def discover_ports(include_simulator: bool = True) -> list[PortInfo]:
    ports: list[PortInfo] = []
    if include_simulator:
        ports.append(PortInfo("SIMULATOR", "安全模拟器（不发送硬件命令）", "Simulator"))
    if serial is None:
        return ports
    for item in sorted(serial.tools.list_ports.comports(), key=lambda p: p.device):
        description = item.description or "串口设备"
        ports.append(
            PortInfo(
                item.device,
                f"{item.device} — {description}",
                description,
                item.hwid or "",
            )
        )
    return ports


class LineThrottle:
    """Collapse one line that a firmware repeats faster than a human can read.

    夹爪固件在 loop() 里每秒打印约 19 次 autodo；不折叠会把日志面板刷爆，
    也会让老师看不到真正的 ok / ERROR。
    The gripper firmware prints a debug line ~19 times per second; collapsing it
    keeps the real protocol replies visible.
    """

    def __init__(self, window: float = 1.0, limit: int = 64) -> None:
        self._window = window
        self._limit = limit
        self._last: dict[str, tuple[float, int]] = {}

    def feed(self, text: str, now: float) -> str | None:
        """Return what to display, or None when the line is a repeat inside the window."""
        previous = self._last.get(text)
        if previous is not None and now - previous[0] < self._window:
            self._last[text] = (previous[0], previous[1] + 1)
            return None
        hidden = previous[1] if previous is not None else 0
        if len(self._last) >= self._limit:
            self._last.clear()  # 防止无限增长。 / Bounded memory.
        self._last[text] = (now, 0)
        return text if hidden == 0 else f"{text}  ×{hidden + 1}"


class SerialController(QObject):
    connection_changed = Signal(bool, str)
    received = Signal(str)
    sent = Signal(str)
    position_changed = Signal(float, float, float)
    error = Signal(str)
    busy_changed = Signal(bool)
    program_finished = Signal(str)
    program_failed = Signal(str, str)
    notice = Signal(str)
    SEND_INTERVAL = 0.10
    RESPONSE_TIMEOUT = 180.0
    MAX_PROGRAM_LINES = 64

    def __init__(self, parent: QObject | None = None, language: str = "zh") -> None:
        super().__init__(parent)
        self._language = language
        self._serial = None
        self._simulator = False
        self._connected = False
        self._port = ""
        self._baudrate = 115200
        self._buffer = ""
        self._absolute = True
        self._position = [0.0, 205.0, 180.0]
        self._suction = False
        self._queue: deque[str] = deque()
        self._busy = False
        self._tag = ""
        self._awaiting_position = False
        self._next_send = 0.0
        self._deadline = 0.0
        self._position_valid = False
        self._throttle = LineThrottle()  # 折叠固件的重复调试行。 / Collapse repeated debug lines.
        self._timer = QTimer(self)
        self._timer.setInterval(25)
        self._timer.timeout.connect(self._poll)

    def _t(self, text: str, **values: object) -> str:
        return translate(self._language, text, **values)

    @property
    def is_connected(self) -> bool:
        return self._connected

    @property
    def is_simulator(self) -> bool:
        return self._simulator

    @property
    def position(self) -> tuple[float, float, float]:
        return tuple(self._position)

    @property
    def busy(self) -> bool:
        return self._busy

    @property
    def position_valid(self) -> bool:
        return self._position_valid

    def _clear_program(self) -> str:
        tag = self._tag
        self._queue.clear()
        self._awaiting_position = False
        self._busy = False
        self._tag = ""
        self.busy_changed.emit(False)
        return tag

    def connect_device(self, port: str, baudrate: int = 115200) -> bool:
        self.disconnect_device()
        self._port = port
        self._baudrate = int(baudrate)
        if port == "SIMULATOR":
            self._simulator = True
            self._connected = True
            self._position_valid = True
            self._timer.start()
            self.connection_changed.emit(True, self._t("安全模拟器已连接"))
            online = (
                "[SIM] ROBOT ONLINE — no hardware commands will be sent"
                if self._language == "en"
                else "[SIM] ROBOT ONLINE — 不会发送真实命令"
            )
            self.received.emit(online)
            self.position_changed.emit(*self._position)
            return True
        if serial is None:
            self.error.emit(self._t("缺少 pyserial，无法打开真实串口。"))
            return False
        try:
            self._serial = serial.Serial(
                port, self._baudrate, timeout=0, write_timeout=0.1
            )
            self._serial.reset_input_buffer()
            self._connected = True
            self._simulator = False
            self._timer.start()
            self._next_send = time.monotonic() + 2.0
            self.connection_changed.emit(
                True,
                self._t(
                    "{port} 已连接 @ {baudrate}", port=port, baudrate=self._baudrate
                ),
            )
            return True
        except (OSError, ValueError) as exc:
            self._serial = None
            self.error.emit(self._t("打开串口失败：{error}", error=exc))
            self.connection_changed.emit(False, self._t("连接失败"))
            return False

    def disconnect_device(self) -> None:
        self._timer.stop()
        was_busy = self._busy
        tag = self._clear_program()
        self._position_valid = False
        if self._serial is not None:
            try:
                self._serial.close()
            except OSError:
                self.received.emit("[HOST] 关闭串口时设备已离线")
        was_connected = self._connected
        self._serial = None
        self._connected = False
        self._simulator = False
        self._buffer = ""
        if was_connected:
            self.connection_changed.emit(False, self._t("已断开"))
        if was_busy:
            self.program_failed.emit(tag, self._t("已断开"))

    def send_line(self, command: str) -> bool:
        return self.send_program([command])

    def send_program(self, commands: Iterable[str], tag: str = "manual") -> bool:
        """Accept one bounded transaction; never accumulate repeated button clicks.

        Each command is followed by an M114 barrier. The supplied MKS firmware
        executes M114 only after interpolation has finished. No next command is
        transmitted until that position report arrives; generic 'ok' is ignored.
        """
        if not self._connected:
            self.error.emit(self._t("尚未连接串口或模拟器。"))
            return False
        if self._busy:
            self.notice.emit(self._t("正在执行上一条操作，已忽略重复点击。"))
            return False
        lines = []
        try:
            for command in commands:
                command = command.strip()
                if not command:
                    continue
                if (
                    "\r" in command
                    or "\n" in command
                    or len(command.encode("ascii")) > 60
                ):
                    raise ValueError(
                        "Each command must be one ASCII line, at most 60 bytes"
                    )
                lines.append(command)
                if len(lines) > self.MAX_PROGRAM_LINES:
                    raise ValueError("Program exceeds 64 commands")
        except (ValueError, UnicodeError) as exc:
            self.error.emit(str(exc))
            return False
        if not lines:
            return True
        for command in lines:
            self._queue.append(command)
            if command.upper() != "M114":
                self._queue.append("M114")
        self._tag = tag
        self._busy = True
        self._position_valid = False
        self.busy_changed.emit(True)
        return True

    def request_position(self, tag: str = "position") -> bool:
        return self.send_program(["M114"], tag=tag)

    def _drain(self) -> None:
        if not self._busy:
            return
        now = time.monotonic()
        if self._awaiting_position:
            if now >= self._deadline:
                self.disconnect_device()
                self.error.emit(self._t("等待位置回报超时，已停止发送并断开串口。"))
            return
        if now < self._next_send:
            return
        command = self._queue.popleft()
        self._awaiting_position = command.upper() == "M114"
        self._deadline = now + self.RESPONSE_TIMEOUT
        self._next_send = now + self.SEND_INTERVAL
        try:
            if self._simulator:
                self.sent.emit(command)
                self._simulate(command)
                if self._awaiting_position:
                    self._position_report(self._position)
            else:
                packet = (command + "\r").encode("ascii")
                written = self._serial.write(packet)
                if written != len(packet):
                    raise OSError("Partial serial write; remaining commands cancelled")
                self.sent.emit(command)
        except (OSError, ValueError) as exc:
            self.disconnect_device()
            self.error.emit(self._t("发送失败：{error}", error=exc))

    def _position_report(self, position: Iterable[float]) -> None:
        self._position = list(position)
        self._position_valid = True
        self.position_changed.emit(*self._position)
        if self._awaiting_position:
            self._awaiting_position = False
            if not self._queue:
                tag = self._clear_program()
                self.program_finished.emit(tag)

    def firmware_reset(self) -> bool:
        """Pulse DTR, the normal Arduino Mega/MKS USB reset mechanism."""
        if not self._connected:
            self.error.emit(self._t("未连接，无法重置主控板。"))
            return False
        was_busy = self._busy
        tag = self._clear_program()
        self._position_valid = False
        if was_busy:
            self.program_failed.emit(tag, "Controller reset")
        if self._simulator:
            self._absolute = True
            self._position = [0.0, 205.0, 180.0]
            self._suction = False
            self.received.emit("[SIM] 主控板已重置")
            self.position_changed.emit(*self._position)
            return True
        try:
            self._serial.dtr = False
            time.sleep(0.12)
            self._serial.reset_input_buffer()
            self._serial.dtr = True
            self._next_send = time.monotonic() + 2.0
            time.sleep(0.25)
            self.received.emit("[HOST] 已发送 DTR 主控板复位脉冲")
            return True
        except (OSError, ValueError) as exc:
            self.error.emit(self._t("主控板重置失败：{error}", error=exc))
            return False

    def emergency_release(self) -> None:
        """Clear the firmware queue immediately by resetting the MCU.

        The supplied MKS firmware has no M112 queue interrupt. Its constructors and setup
        set the stepper enables and XIPAN output to safe/off states after reset.
        """
        if not self._connected:
            return
        self.firmware_reset()

    def _poll(self) -> None:
        if not self._connected:
            return
        if self._simulator:
            self._drain()
            return
        if self._serial is None:
            return
        try:
            waiting = self._serial.in_waiting
            if waiting:
                self._buffer += self._serial.read(waiting).decode(
                    "utf-8", errors="replace"
                )
                while "\n" in self._buffer or "\r" in self._buffer:
                    parts = re.split(r"[\r\n]+", self._buffer, maxsplit=1)
                    if len(parts) == 1:
                        break
                    line, self._buffer = parts[0], parts[1]
                    if line.strip():
                        self._handle_line(line.strip())
        except (OSError, ValueError) as exc:
            self.disconnect_device()
            self.error.emit(self._t("读取串口失败：{error}", error=exc))
            return
        self._drain()

    def _handle_line(self, line: str) -> None:
        match = POSITION_RE.search(line)
        if match:
            self.received.emit(line)  # 位置回报优先，绝不折叠。 / Position reports are never throttled.
            self._position_report(float(match.group(i)) for i in (1, 2, 3))
            return
        display = self._throttle.feed(line, time.monotonic())
        if display is not None:
            self.received.emit(display)

    def _simulate(self, command: str) -> None:
        upper = command.upper()
        if upper == "G90":
            self._absolute = True
        elif upper == "G91":
            self._absolute = False
        elif upper == "G28":
            self._position = [0.0, 205.0, 180.0]
            self.received.emit("[SIM] HOMING COMPLETE")
            self.position_changed.emit(*self._position)
        elif upper.startswith(("G0 ", "G1 ")):
            values = {k.upper(): float(v) for k, v in AXIS_RE.findall(upper)}
            for index, axis in enumerate("XYZ"):
                if axis in values:
                    self._position[index] = (
                        values[axis]
                        if self._absolute
                        else self._position[index] + values[axis]
                    )
            self.received.emit(
                "[SIM] CURRENT POSITION: [X:{:.3f} Y:{:.3f} Z:{:.3f} E:0]".format(
                    *self._position
                )
            )
            self.position_changed.emit(*self._position)
        elif upper == "M114":
            self.received.emit(
                "[SIM] CURRENT POSITION: [X:{:.3f} Y:{:.3f} Z:{:.3f} E:0]".format(
                    *self._position
                )
            )
            self.position_changed.emit(*self._position)
        elif upper == "M13":
            self._suction = True
            self.received.emit("[SIM] xipan open / 吸盘开启")
        elif upper == "M14":
            self._suction = False
            self.received.emit("[SIM] xipan close / 吸盘关闭")
        elif upper == "M18":
            self.received.emit("[SIM] 步进电机已释放")
