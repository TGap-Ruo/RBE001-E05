from __future__ import annotations

import sys
import time
from pathlib import Path

import cv2
import numpy as np
from PySide6.QtCore import Qt, QTimer
from PySide6.QtGui import QImage, QPixmap, QTextCursor
from PySide6.QtWidgets import (
    QApplication,
    QCheckBox,
    QComboBox,
    QDoubleSpinBox,
    QFileDialog,
    QFormLayout,
    QFrame,
    QGridLayout,
    QGroupBox,
    QHBoxLayout,
    QLabel,
    QLineEdit,
    QMainWindow,
    QMessageBox,
    QPlainTextEdit,
    QPushButton,
    QScrollArea,
    QSizePolicy,
    QSpinBox,
    QSplitter,
    QTabWidget,
    QVBoxLayout,
    QWidget,
)

from . import markers
from .automation import make_pick_plan, make_sort_plan
from .autosort import build_candidates, grid_points, place_markers
from .calibration import (
    CalibrationSample,
    pixel_to_robot,
    pixel_to_robot_at,
    solve_calibration,
)
from .config import TOOL_COMMANDS, TOOL_NAMES, AppSettings, user_data_dir
from .garbage import (
    BIN_LABELS,
    OTHER,
    RECYCLABLE,
    classify_with_command,
    judge,
    load_table,
)
from .i18n import translate
from .serial_controller import PortInfo, SerialController, discover_ports
from .vision import (
    AutoTuneThread,
    CameraThread,
    CircleDetection,
    detect_targets,
    discover_cameras,
)

# Pick a monospaced family that exists on this system; Qt warns about missing ones.
# 选一个当前系统实际存在的等宽字体；Qt 会对缺失字体发出告警。
MONO_FONT = "Consolas" if sys.platform == "win32" else "Menlo"

STYLE = """
QMainWindow, QWidget { background: #10161d; color: #e8eef6; font-size: 13px; }
QGroupBox { border: 1px solid #2b3948; border-radius: 8px; margin-top: 12px; padding: 12px 8px 8px; font-weight: 600; }
QGroupBox::title { subcontrol-origin: margin; left: 10px; padding: 0 5px; color: #8dd3ff; }
QPushButton { background: #233143; border: 1px solid #354a60; border-radius: 6px; min-height: 30px; padding: 2px 10px; }
QPushButton:hover { background: #2d4057; }
QPushButton:pressed { background: #172331; }
QPushButton:disabled { color: #6f7c89; background: #17202a; }
QPushButton#primary { background: #126c88; border-color: #1f91b5; font-weight: 700; }
QPushButton#danger { background: #8d2934; border-color: #d64b5d; font-weight: 700; }
QPushButton#safe { background: #23613f; border-color: #3a9b67; }
QLineEdit, QComboBox, QSpinBox, QDoubleSpinBox, QPlainTextEdit { background: #0b1117; border: 1px solid #334354; border-radius: 5px; padding: 5px; selection-background-color: #176f90; }
QTabWidget::pane { border: 1px solid #2b3948; border-radius: 6px; }
QTabBar::tab { background: #17212c; padding: 9px 13px; margin-right: 2px; }
QTabBar::tab:selected { background: #223346; color: #8dd3ff; }
QLabel#camera { background: #05080b; border: 1px solid #314151; border-radius: 9px; color: #758594; }
QLabel#statusGood { background: #173d2b; color: #83e6ae; border-radius: 10px; padding: 3px 9px; }
QLabel#statusBad { background: #3b2024; color: #ff9ea8; border-radius: 10px; padding: 3px 9px; }
QLabel#hint { color: #9aaaba; }
QCheckBox { spacing: 7px; }
QSplitter::handle { background: #263545; }
"""


class CameraLabel(QLabel):
    def __init__(self, language: str) -> None:
        super().__init__(translate(language, "摄像头未开启"))
        self.setObjectName("camera")
        self.setAlignment(Qt.AlignCenter)
        self.setMinimumSize(560, 360)
        self.setSizePolicy(QSizePolicy.Expanding, QSizePolicy.Expanding)
        self._pixmap: QPixmap | None = None

    def set_camera_pixmap(self, pixmap: QPixmap) -> None:
        self._pixmap = pixmap
        self._rescale()

    def resizeEvent(self, event) -> None:
        super().resizeEvent(event)
        self._rescale()

    def _rescale(self) -> None:
        if self._pixmap is None:
            return
        # 按设备像素比缩放：否则在视网膜屏上会被放大再裁切，画面既糊又缺一块。
        # Scale by the device pixel ratio; without this the preview is upscaled and clipped on HiDPI.
        ratio = max(1.0, self.devicePixelRatioF())
        target = self.size() * ratio
        scaled = self._pixmap.scaled(
            target, Qt.KeepAspectRatio, Qt.SmoothTransformation
        )
        scaled.setDevicePixelRatio(ratio)
        self.setPixmap(scaled)


class MainWindow(QMainWindow):
    def __init__(self, force_simulation: bool = False, language: str = "zh") -> None:
        super().__init__()
        self.language = language if language in {"zh", "en"} else "zh"
        self.settings = AppSettings.load()
        if force_simulation:
            self.settings.simulation = True
        self.serial = SerialController(self, language=self.language)
        self.camera_thread: CameraThread | None = None
        self.tuning_thread: AutoTuneThread | None = None
        self.current_frame: np.ndarray | None = None
        self.current_detections: list[CircleDetection] = []
        self._frame_counter = 0
        self._port_items: list[PortInfo] = []
        self._calibration_samples: dict[str, CalibrationSample] = {}
        self._auto_active = False
        self._awaiting_cycle_end = False
        self._stack_count = 0
        self._hardware_arm_confirmed = False
        self._loading_settings = False
        self._auto_generation = 0
        self._cycle_is_pick = False
        self._stop_after_cycle = False
        self._last_decision: dict | None = None  # 最近一次分类判定。 / Most recent waste decision.
        self._flow_active = False  # 全自动流程进行中。 / The automatic run is running.
        self._flow_generation = 0
        self._flow_points: list[tuple[float, float]] = []
        self._flow_index = 0
        self._flow_zones: dict[str, tuple[float, float]] = {}
        self._flow_count = 0
        self._overlay_markers: dict = {}
        self._overlay_items: list = []
        self._save_timer = QTimer(self)
        self._save_timer.setSingleShot(True)
        self._save_timer.setInterval(400)
        self._save_timer.timeout.connect(self._save_settings)
        self._build_ui()
        self._connect_signals()
        self.refresh_ports()
        self.refresh_cameras(probe=False)
        self._load_settings_into_ui()
        self.circularity.setEnabled(self.settings.vision.mode != "red_square")  # Restore mode-specific controls at startup. / 启动时恢复对应形状的控件状态。
        self.setWindowTitle(self._t("小Y机械臂视觉控制台 — MKS 吸盘与夹爪"))
        self.resize(1520 if self.language == "en" else 1420, 900)

    def _t(self, text: str, **values: object) -> str:
        return translate(self.language, text, **values)

    def _build_ui(self) -> None:
        self.setStyleSheet(STYLE)
        root = QWidget()
        self.setCentralWidget(root)
        root_layout = QVBoxLayout(root)
        root_layout.setContentsMargins(12, 12, 12, 12)
        root_layout.setSpacing(8)

        connection = QFrame()
        connection_layout = (
            QVBoxLayout(connection)
            if self.language == "en"
            else QHBoxLayout(connection)
        )
        connection_layout.setContentsMargins(2, 0, 2, 2)
        heading = (
            "XiaoY · Vision Console" if self.language == "en" else "小Y · 视觉控制台"
        )
        subtitle = (
            "MKS / Suction / Eye-in-hand camera"
            if self.language == "en"
            else "MKS / 吸盘 / 眼在手上相机"
        )
        title = QLabel(
            f"<b style='font-size:20px'>{heading}</b><br>"
            f"<span style='color:#8998a7'>{subtitle}</span>"
        )
        self.port_combo = QComboBox()
        self.port_combo.setMinimumWidth(260 if self.language == "en" else 300)
        self.baud_combo = QComboBox()
        self.baud_combo.addItems(["9600", "57600", "115200", "250000"])
        self.refresh_port_button = QPushButton(self._t("刷新串口"))
        self.connect_button = QPushButton(self._t("连接"))
        self.connect_button.setObjectName("primary")
        self.connection_status = QLabel(self._t("未连接"))
        self.connection_status.setObjectName("statusBad")
        connection_controls = (
            QHBoxLayout() if self.language == "en" else connection_layout
        )
        connection_layout.addWidget(title)
        if self.language == "en":
            connection_layout.addLayout(connection_controls)
        else:
            connection_layout.addStretch(1)
        for widget in (
            QLabel(self._t("串口")),
            self.port_combo,
            self.baud_combo,
            self.refresh_port_button,
            self.connect_button,
            self.connection_status,
        ):
            connection_controls.addWidget(widget)
        if self.language == "en":
            connection_controls.addStretch(1)
        root_layout.addWidget(connection)

        splitter = QSplitter(Qt.Horizontal)
        splitter.setChildrenCollapsible(False)
        root_layout.addWidget(splitter, 1)

        camera_panel = QWidget()
        camera_layout = QVBoxLayout(camera_panel)
        camera_layout.setContentsMargins(0, 0, 6, 0)
        camera_tools = QVBoxLayout() if self.language == "en" else QHBoxLayout()
        self.camera_combo = QComboBox()
        self.camera_combo.setMinimumWidth(150)
        self.refresh_camera_button = QPushButton(self._t("发现/刷新"))
        self.camera_toggle_button = QPushButton(self._t("开启摄像头"))
        self.camera_toggle_button.setObjectName("safe")
        self.live_detection = QCheckBox(self._t("实时识别所选物块"))
        self.live_detection.setChecked(True)
        self.snapshot_button = QPushButton(self._t("保存当前画面"))
        if self.language == "en":
            camera_device_row = QHBoxLayout()
            camera_device_row.addWidget(QLabel(self._t("相机")))
            camera_device_row.addWidget(self.camera_combo, 1)
            camera_device_row.addWidget(self.refresh_camera_button)
            camera_device_row.addWidget(self.camera_toggle_button)
            camera_options_row = QHBoxLayout()
            camera_options_row.addWidget(self.live_detection)
            camera_options_row.addStretch(1)
            camera_options_row.addWidget(self.snapshot_button)
            camera_tools.addLayout(camera_device_row)
            camera_tools.addLayout(camera_options_row)
        else:
            camera_tools.addWidget(QLabel(self._t("相机")))
            camera_tools.addWidget(self.camera_combo)
            camera_tools.addWidget(self.refresh_camera_button)
            camera_tools.addWidget(self.camera_toggle_button)
            camera_tools.addWidget(self.live_detection)
            camera_tools.addStretch(1)
            camera_tools.addWidget(self.snapshot_button)
        camera_layout.addLayout(camera_tools)
        self.camera_label = CameraLabel(self.language)
        camera_layout.addWidget(self.camera_label, 1)
        bottom = QHBoxLayout()
        self.detection_status = QLabel(self._t("识别：等待画面"))
        self.detection_status.setObjectName("hint")
        self.camera_status = QLabel(self._t("相机关闭"))
        self.camera_status.setObjectName("statusBad")
        bottom.addWidget(self.detection_status)
        bottom.addStretch(1)
        bottom.addWidget(self.camera_status)
        camera_layout.addLayout(bottom)
        splitter.addWidget(camera_panel)

        self.tabs = QTabWidget()
        self.tabs.setMinimumWidth(620 if self.language == "en" else 520)
        self.tabs.addTab(self._build_manual_tab(), self._t("手动控制"))
        self.tabs.addTab(self._build_vision_tab(), self._t("识别与堆叠"))
        self.tabs.addTab(self._build_sorting_tab(), self._t("垃圾分类"))
        self.tabs.addTab(self._build_calibration_tab(), self._t("视觉标定"))
        self.tabs.addTab(self._build_log_tab(), self._t("日志 / G-code"))
        splitter.addWidget(self.tabs)
        splitter.setSizes([790, 630] if self.language == "en" else [860, 540])

    def _scroll_tab(self, content: QWidget) -> QScrollArea:
        area = QScrollArea()
        area.setWidgetResizable(True)
        area.setFrameShape(QFrame.NoFrame)
        area.setHorizontalScrollBarPolicy(Qt.ScrollBarAlwaysOff)
        area.setWidget(content)
        return area

    def _build_manual_tab(self) -> QWidget:
        content = QWidget()
        layout = QVBoxLayout(content)

        safety = QGroupBox(self._t("运动许可"))
        safety_layout = QVBoxLayout(safety)
        self.arm_checkbox = QCheckBox(self._t("允许运动（已确认周围无障碍物）"))
        self.arm_checkbox.setStyleSheet("color:#ffd784; font-weight:600")
        safety_layout.addWidget(self.arm_checkbox)
        safety_hint = QLabel(self._t("模拟器也保留许可开关，便于按真实流程检查。"))
        safety_hint.setWordWrap(True)
        safety_layout.addWidget(safety_hint)
        self.transport_status = QLabel(
            self._t("串口空闲：每次点击执行一步，执行中不累计点击。")
        )
        self.transport_status.setWordWrap(True)
        safety_layout.addWidget(self.transport_status)
        layout.addWidget(safety)

        pose = QGroupBox(self._t("当前位置（M114）"))
        pose_layout = QHBoxLayout(pose)
        self.pose_label = QLabel("X —   Y —   Z —")
        self.pose_label.setStyleSheet(f"font-size:16px; font-family:{MONO_FONT}")
        self.query_pose_button = QPushButton(self._t("查询位置"))
        pose_layout.addWidget(self.pose_label, 1)
        pose_layout.addWidget(self.query_pose_button)
        layout.addWidget(pose)

        jog = QGroupBox(self._t("点动：每点一次移动一步"))
        jog_layout = QVBoxLayout(jog)
        row = QHBoxLayout()
        self.jog_distance = QDoubleSpinBox()
        self.jog_distance.setRange(0.1, 50.0)
        self.jog_distance.setSuffix(" mm")
        self.jog_distance.setDecimals(1)
        self.jog_speed = QDoubleSpinBox()
        self.jog_speed.setRange(1, 300)
        self.jog_speed.setSuffix(" F")
        row.addWidget(QLabel(self._t("步长")))
        row.addWidget(self.jog_distance)
        row.addWidget(QLabel(self._t("速度")))
        row.addWidget(self.jog_speed)
        row.addStretch(1)
        jog_layout.addLayout(row)
        grid = QGridLayout()
        self.jog_buttons: dict[str, QPushButton] = {}
        specs = [
            ("前进 Y+", "Y", 1, 0, 1),
            ("后退 Y−", "Y", -1, 2, 1),
            ("左移 X−", "X", -1, 1, 0),
            ("右移 X+", "X", 1, 1, 2),
            ("上升 Z+", "Z", 1, 0, 3),
            ("下降 Z−", "Z", -1, 2, 3),
        ]
        for text, axis, direction, row_idx, col_idx in specs:
            button = QPushButton(self._t(text))
            button.setMinimumHeight(44)
            button.clicked.connect(
                lambda _checked=False, a=axis, d=direction: self.jog(a, d)
            )
            self.jog_buttons[text] = button
            grid.addWidget(button, row_idx, col_idx)
        center = QLabel(self._t("X / Y 平面"))
        center.setAlignment(Qt.AlignCenter)
        center.setObjectName("hint")
        grid.addWidget(center, 1, 1)
        jog_layout.addLayout(grid)
        layout.addWidget(jog)

        tool = QGroupBox(self._t("末端工具与系统"))
        tool_layout = QVBoxLayout(tool)
        tool_row = QHBoxLayout()
        self.tool_combo = QComboBox()
        self.tool_combo.addItem(self._t("吸盘"), "suction")
        self.tool_combo.addItem(self._t("夹爪"), "gripper")
        self.tool_verify_button = QPushButton(self._t("空载确认开合方向"))
        tool_row.addWidget(QLabel(self._t("自动流程末端")))
        tool_row.addWidget(self.tool_combo, 1)
        tool_row.addWidget(self.tool_verify_button)
        tool_layout.addLayout(tool_row)
        self.tool_hint = QLabel(
            self._t("手动开合用下面四个按钮，与末端下拉无关；换末端必须同时换固件，切换后需要重新标定。")
        )
        self.tool_hint.setWordWrap(True)
        self.tool_hint.setObjectName("hint")
        tool_layout.addWidget(self.tool_hint)
        tool_grid = QGridLayout()
        # 四个按钮常驻，标签直接写明指令，避免“选错末端发错指令”这类误操作。
        # All four stay visible with the command on the label, so the wrong tool cannot be sent by accident.
        self.suction_on_button = QPushButton(self._t("吸盘开启  M13"))
        self.suction_on_button.setObjectName("safe")
        self.suction_off_button = QPushButton(self._t("吸盘关闭  M14"))
        self.gripper_close_button = QPushButton(self._t("夹爪闭合  M3"))
        self.gripper_close_button.setObjectName("safe")
        self.gripper_open_button = QPushButton(self._t("夹爪张开  M5"))
        self.home_button = QPushButton(self._t("一键归位  G28"))
        self.reset_button = QPushButton(self._t("重置 MKS 主控板"))
        self.init_pose_button = QPushButton(self._t("回到观察位  X0 Y205 Z180"))
        self.emergency_button = QPushButton(self._t("紧急停止（重启并释放）"))
        self.emergency_button.setObjectName("danger")
        for i, widget in enumerate(
            (
                self.suction_on_button,
                self.suction_off_button,
                self.gripper_close_button,
                self.gripper_open_button,
                self.home_button,
                self.reset_button,
                self.init_pose_button,
                self.emergency_button,
            )
        ):
            if self.language == "en":
                tool_grid.addWidget(widget, i, 0)
            else:
                tool_grid.addWidget(widget, i // 2, i % 2)
        tool_layout.addLayout(tool_grid)
        layout.addWidget(tool)
        layout.addStretch(1)
        return self._scroll_tab(content)

    def _build_vision_tab(self) -> QWidget:
        content = QWidget()
        layout = QVBoxLayout(content)
        detector = QGroupBox(self._t("目标小块识别"))
        form = QFormLayout(detector)
        self.vision_mode = QComboBox()
        self.vision_mode.addItem(self._t("红色圆块"), "red_circle")
        self.vision_mode.addItem(self._t("红色正方形"), "red_square")  # Select the target geometry before suction. / 吸取前选择目标形状。
        self.vision_mode.addItem(self._t("任意颜色圆形"), "any_circle")
        self.min_radius = QSpinBox()
        self.min_radius.setRange(3, 300)
        self.max_radius = QSpinBox()
        self.max_radius.setRange(5, 500)
        self.circularity = QDoubleSpinBox()
        self.circularity.setRange(0.3, 0.98)
        self.circularity.setSingleStep(0.02)
        self.circularity.setDecimals(2)
        self.red_saturation = QSpinBox()
        self.red_saturation.setRange(0, 255)
        self.red_saturation.setToolTip(self._t("浅粉色检测不到时降低；背景误检时升高"))
        form.addRow(self._t("目标形状 / 识别模式"), self.vision_mode)
        form.addRow(self._t("最小尺寸（px）"), self.min_radius)
        form.addRow(self._t("最大尺寸（px）"), self.max_radius)
        form.addRow(self._t("圆度阈值（仅圆形）"), self.circularity)
        form.addRow(self._t("红色最低饱和度"), self.red_saturation)
        self.red_hue_center = QSpinBox()
        self.red_hue_center.setRange(-20, 20)
        self.red_hue_width = QSpinBox()
        self.red_hue_width.setRange(5, 25)
        self.red_value = QSpinBox()
        self.red_value.setRange(0, 255)
        form.addRow(self._t("红色色相偏移"), self.red_hue_center)
        form.addRow(self._t("色相容差"), self.red_hue_width)
        form.addRow(self._t("最低亮度"), self.red_value)
        self.auto_tune_button = QPushButton(self._t("按当前画面自动调参"))
        form.addRow(self.auto_tune_button)
        self.tuning_status = QLabel(
            self._t("先选择目标形状，再自动调整红色 HSV。尺寸表示圆半径或正方形半边长（像素）；方形不使用圆度阈值。")
        )
        self.tuning_status.setWordWrap(True)
        form.addRow(self.tuning_status)
        self.detect_once_button = QPushButton(self._t("立即识别当前画面"))
        self.detect_once_button.setObjectName("primary")
        form.addRow(self.detect_once_button)
        layout.addWidget(detector)

        stack = QGroupBox(self._t("堆叠位置与高度"))
        stack_form = QFormLayout(stack)
        self.safe_z = self._coord_spin(-170, 230, 100)
        self.pick_z = self._coord_spin(-170, 230, -105)
        self.stack_x = self._coord_spin(-400, 400, 140)
        self.stack_y = self._coord_spin(20, 500, 205)
        self.stack_z = self._coord_spin(-170, 230, -105)
        self.block_height = self._coord_spin(0.1, 50, 15)
        self.max_blocks = QSpinBox()
        self.max_blocks.setRange(1, 100)
        stack_form.addRow(self._t("安全高度 Z"), self.safe_z)
        stack_form.addRow(self._t("吸取高度 Z"), self.pick_z)
        stack_form.addRow(self._t("堆叠 X"), self.stack_x)
        stack_form.addRow(self._t("堆叠 Y"), self.stack_y)
        stack_form.addRow(self._t("第一块放置 Z"), self.stack_z)
        stack_form.addRow(self._t("每块高度（mm）"), self.block_height)
        stack_form.addRow(self._t("最多吸取"), self.max_blocks)
        self.set_stack_here_button = QPushButton(self._t("使用当前 X/Y/Z 作为堆叠起点"))
        stack_form.addRow(self.set_stack_here_button)
        self.stack_status = QLabel(
            self._t("修改坐标后自动保存；取当前位置时会重新查询机器人。")
        )
        self.stack_status.setWordWrap(True)
        stack_form.addRow(self.stack_status)
        layout.addWidget(stack)

        automation = QGroupBox(self._t("自动逐个吸取"))
        auto_layout = QVBoxLayout(automation)
        note = QLabel(
            self._t(
                "每次只规划一个所选物块：观察位识别 → 安全高度移动 → 吸取 → 放到指定点 → 回观察位重新识别。"
            )
        )
        note.setWordWrap(True)
        note.setObjectName("hint")
        auto_layout.addWidget(note)
        self.auto_status = QLabel(self._t("就绪；需要完成视觉标定"))
        self.auto_status.setWordWrap(True)
        auto_layout.addWidget(self.auto_status)
        buttons = QHBoxLayout()
        self.start_auto_button = QPushButton(self._t("开始自动堆叠"))
        self.start_auto_button.setObjectName("primary")
        self.stop_auto_button = QPushButton(self._t("本块完成后停止"))
        self.stop_auto_button.setObjectName("danger")
        self.stop_auto_button.setEnabled(False)
        buttons.addWidget(self.start_auto_button)
        buttons.addWidget(self.stop_auto_button)
        auto_layout.addLayout(buttons)
        layout.addWidget(automation)
        layout.addStretch(1)
        return self._scroll_tab(content)

    def _build_sorting_tab(self) -> QWidget:
        content = QWidget()
        layout = QVBoxLayout(content)

        full = QGroupBox(self._t("全自动：归位 → 找三区 → 分拣"))
        fform = QFormLayout(full)
        self.search_x_min = self._coord_spin(-400, 400, -120)
        self.search_x_max = self._coord_spin(-400, 400, 120)
        self.search_y_min = self._coord_spin(0, 500, 120)
        self.search_y_max = self._coord_spin(0, 500, 320)
        range_row = QHBoxLayout()
        range_row.addWidget(QLabel("X"))
        range_row.addWidget(self.search_x_min)
        range_row.addWidget(self.search_x_max)
        range_row.addWidget(QLabel("Y"))
        range_row.addWidget(self.search_y_min)
        range_row.addWidget(self.search_y_max)
        fform.addRow(self._t("搜索范围"), range_row)
        self.search_step_spin = self._coord_spin(10, 200, 60)
        self.scan_z_spin = self._coord_spin(-170, 230, 180)
        step_row = QHBoxLayout()
        step_row.addWidget(QLabel(self._t("间距")))
        step_row.addWidget(self.search_step_spin)
        step_row.addWidget(QLabel(self._t("扫描高度 Z")))
        step_row.addWidget(self.scan_z_spin)
        fform.addRow(step_row)
        self.offset_x_spin = self._coord_spin(-40, 40, 0)
        self.offset_y_spin = self._coord_spin(-40, 40, 0)
        offset_row = QHBoxLayout()
        offset_row.addWidget(QLabel("X"))
        offset_row.addWidget(self.offset_x_spin)
        offset_row.addWidget(QLabel("Y"))
        offset_row.addWidget(self.offset_y_spin)
        fform.addRow(self._t("夹爪装配偏差"), offset_row)
        self.max_items_spin = QSpinBox()
        self.max_items_spin.setRange(1, 20)
        fform.addRow(self._t("最多分拣件数"), self.max_items_spin)
        button_row = QHBoxLayout()
        self.full_auto_button = QPushButton(self._t("全自动：归位 → 找三区 → 分拣"))
        self.full_auto_button.setObjectName("primary")
        self.full_auto_stop_button = QPushButton(self._t("停止全自动"))
        self.full_auto_stop_button.setObjectName("danger")
        self.full_auto_stop_button.setEnabled(False)
        button_row.addWidget(self.full_auto_button, 2)
        button_row.addWidget(self.full_auto_stop_button, 1)
        fform.addRow(button_row)
        self.full_auto_status = QLabel(
            self._t("会先 G28 归位，再按网格扫描三张 A4 标记；找齐后弹窗确认才开始搬运。")
        )
        self.full_auto_status.setWordWrap(True)
        fform.addRow(self.full_auto_status)
        layout.addWidget(full)

        zones = QGroupBox(self._t("投放区"))
        form = QFormLayout(zones)
        self.recyclable_x = self._coord_spin(-400, 400, 140)
        self.recyclable_y = self._coord_spin(20, 500, 205)
        self.other_x = self._coord_spin(-400, 400, -140)
        self.other_y = self._coord_spin(20, 500, 205)
        self.sort_place_z = self._coord_spin(-170, 230, -105)
        form.addRow(self._t("蓝色区 X（可回收）"), self.recyclable_x)
        form.addRow(self._t("蓝色区 Y"), self.recyclable_y)
        form.addRow(self._t("黑色区 X（其他垃圾）"), self.other_x)
        form.addRow(self._t("黑色区 Y"), self.other_y)
        form.addRow(self._t("投放高度 Z"), self.sort_place_z)
        self.record_blue_button = QPushButton(self._t("用当前位置记录蓝色区"))
        self.record_black_button = QPushButton(self._t("用当前位置记录黑色区"))
        form.addRow(self.record_blue_button)
        form.addRow(self.record_black_button)
        self.zone_status = QLabel(
            self._t("先把夹爪移到投放点正上方，再点记录。两个区都必须落在实测工作范围内。")
        )
        self.zone_status.setWordWrap(True)
        form.addRow(self.zone_status)
        layout.addWidget(zones)

        recognise = QGroupBox(self._t("识别来源"))
        rform = QFormLayout(recognise)
        self.classifier_edit = QLineEdit()
        self.classifier_edit.setPlaceholderText(
            self._t("留空＝手动指定类别；例：{root}/.venv_yolo/bin/python {root}/code/yoloe_sort.py {image}")
        )
        self.confidence_spin = QDoubleSpinBox()
        self.confidence_spin.setRange(0.10, 0.99)
        self.confidence_spin.setSingleStep(0.05)
        self.confidence_spin.setDecimals(2)
        rform.addRow(self._t("分类命令模板"), self.classifier_edit)
        rform.addRow(self._t("最低置信度"), self.confidence_spin)
        self.classify_button = QPushButton(self._t("识别当前画面"))
        rform.addRow(self.classify_button)
        self.sort_result = QLabel(self._t("尚未识别。手动模式下可直接选择投放区。"))
        self.sort_result.setWordWrap(True)
        rform.addRow(self.sort_result)
        layout.addWidget(recognise)

        run = QGroupBox(self._t("分拣"))
        run_layout = QVBoxLayout(run)
        hint = QLabel(
            self._t(
                "一次只搬一件：观察位识别 → 夹住 → 抬到安全高度 → 移到对应区域 → 松开 → 回安全高度。"
            )
        )
        hint.setWordWrap(True)
        hint.setObjectName("hint")
        run_layout.addWidget(hint)
        row = QHBoxLayout()
        self.sort_blue_button = QPushButton(self._t("放入蓝色区（可回收）"))
        self.sort_blue_button.setObjectName("primary")
        self.sort_black_button = QPushButton(self._t("放入黑色区（其他垃圾）"))
        row.addWidget(self.sort_blue_button)
        row.addWidget(self.sort_black_button)
        run_layout.addLayout(row)
        self.sort_status = QLabel(self._t("就绪；需要完成视觉标定与末端核实"))
        self.sort_status.setWordWrap(True)
        run_layout.addWidget(self.sort_status)
        layout.addWidget(run)
        layout.addStretch(1)
        return self._scroll_tab(content)

    def _build_calibration_tab(self) -> QWidget:
        content = QWidget()
        layout = QVBoxLayout(content)
        if self.language == "en":
            intro_text = (
                "<b>Three-point eye-in-hand calibration</b><br>"
                "A circle or a square can be used. First select its matching mode in Detection &amp; Stacking.<br>"
                "Keep only one marker in view and leave it fixed for all three samples. Do not switch shapes midway. Keep camera height and orientation unchanged while sampling.<br>"
                "1) Jog the suction cup directly over the selected block at pick height.<br>"
                "2) Query position, raise to the safe observation height, keep the block visible, and capture the reference.<br>"
                "3) Move a known distance along X and Y and capture the same block to solve the full 2×2 pixel-to-robot mapping.<br>"
                "The routine never lowers the arm automatically; you confirm every motion."
            )
        else:
            intro_text = (
                "<b>眼在手上三点标定</b><br>"
                "圆形、正方形都可以；先在“识别与堆叠”中选择对应模式。<br>"
                "画面中只保留一个标记，三次采样使用同一个固定不动的物块，不中途切换形状。采样期间保持相机高度和姿态不变。<br>"
                "1) 用手动按钮把吸盘移动到所选物块正上方（吸取高度）。<br>"
                "2) 查询坐标后升到安全观察高度，保证物块仍在画面内并捕获基准。<br>"
                "3) 程序分别沿 X、Y 移动已知距离，捕获同一个物块，求出相机像素到机器人毫米的 2×2 映射。<br>"
                "整个过程不会自动下降；每一步都由你确认后执行。"
            )
        intro = QLabel(intro_text)
        intro.setWordWrap(True)
        intro.setStyleSheet("background:#172531; border-radius:7px; padding:10px")
        layout.addWidget(intro)

        controls = QGroupBox(self._t("步骤"))
        controls_layout = QFormLayout(controls)
        self.cal_step = QDoubleSpinBox()
        self.cal_step.setRange(5, 60)
        self.cal_step.setValue(20)
        self.cal_step.setSuffix(" mm")
        controls_layout.addRow(self._t("标定移动距离"), self.cal_step)
        self.lift_cal_button = QPushButton(self._t("1. 升到安全观察高度并查询位置"))
        self.capture_ref_button = QPushButton(self._t("2. 捕获所选物块基准"))
        self.move_x_button = QPushButton(self._t("3. 从基准移动 X+（然后等稳定）"))
        self.capture_x_button = QPushButton(self._t("4. 捕获 X 样本"))
        self.move_y_button = QPushButton(self._t("5. 回基准并移动 Y+（然后等稳定）"))
        self.capture_y_button = QPushButton(self._t("6. 捕获 Y 样本并计算标定"))
        for button in (
            self.lift_cal_button,
            self.capture_ref_button,
            self.move_x_button,
            self.capture_x_button,
            self.move_y_button,
            self.capture_y_button,
        ):
            controls_layout.addRow(button)
        layout.addWidget(controls)
        self.calibration_status = QLabel(self._t("尚未标定"))
        self.calibration_status.setWordWrap(True)
        self.calibration_status.setStyleSheet(
            f"font-family:{MONO_FONT}; padding:8px"
        )
        layout.addWidget(self.calibration_status)
        self.clear_calibration_button = QPushButton(self._t("清除标定"))
        layout.addWidget(self.clear_calibration_button)
        layout.addStretch(1)
        return self._scroll_tab(content)

    def _build_log_tab(self) -> QWidget:
        content = QWidget()
        layout = QVBoxLayout(content)
        self.log_view = QPlainTextEdit()
        self.log_view.setReadOnly(True)
        self.log_view.setMaximumBlockCount(3000)
        self.log_view.setStyleSheet(f"font-family:{MONO_FONT}; font-size:12px")
        layout.addWidget(self.log_view, 1)
        row = QHBoxLayout()
        self.command_edit = QLineEdit()
        self.command_edit.setPlaceholderText(
            self._t("高级：输入单条 G-code，例如 M114")
        )
        self.send_command_button = QPushButton(self._t("发送"))
        self.clear_log_button = QPushButton(self._t("清空日志"))
        row.addWidget(self.command_edit, 1)
        row.addWidget(self.send_command_button)
        row.addWidget(self.clear_log_button)
        layout.addLayout(row)
        warning = QLabel(
            self._t("高级命令不经过坐标范围检查；仅在理解固件命令后使用。")
        )
        warning.setWordWrap(True)
        warning.setStyleSheet("color:#ffbd75")
        layout.addWidget(warning)
        return content

    @staticmethod
    def _coord_spin(minimum: float, maximum: float, value: float) -> QDoubleSpinBox:
        spin = QDoubleSpinBox()
        spin.setRange(minimum, maximum)
        spin.setDecimals(2)
        spin.setValue(value)
        spin.setSuffix(" mm")
        return spin

    def _connect_signals(self) -> None:
        self.refresh_port_button.clicked.connect(self.refresh_ports)
        self.connect_button.clicked.connect(self.toggle_connection)
        self.refresh_camera_button.clicked.connect(
            lambda: self.refresh_cameras(probe=True)
        )
        self.camera_toggle_button.clicked.connect(self.toggle_camera)
        self.snapshot_button.clicked.connect(self.save_snapshot)
        self.serial.connection_changed.connect(self._on_connection_changed)
        self.serial.received.connect(lambda text: self.append_log("RX", text))
        self.serial.sent.connect(lambda text: self.append_log("TX", text))
        self.serial.error.connect(self.show_error)
        self.serial.position_changed.connect(self._on_position)
        self.serial.program_finished.connect(self._on_program_finished)
        self.serial.program_failed.connect(self._on_program_failed)
        self.serial.busy_changed.connect(self._update_busy_controls)
        self.serial.notice.connect(lambda message: self.append_log("QUEUE", message))
        self.query_pose_button.clicked.connect(lambda: self.serial.request_position())
        # 与新版 Windows 程序一致：四个末端指令都按运动指令处理，必须勾选“允许运动”。
        # Same as the Windows build: all four tool commands go through the motion guard.
        self.suction_on_button.clicked.connect(lambda: self._send_guarded("M13"))
        self.suction_off_button.clicked.connect(lambda: self._send_guarded("M14"))
        self.gripper_close_button.clicked.connect(lambda: self._send_guarded("M3"))
        self.gripper_open_button.clicked.connect(lambda: self._send_guarded("M5"))
        self.tool_combo.currentIndexChanged.connect(self._on_tool_changed)
        self.tool_verify_button.clicked.connect(self.verify_tool)
        self.record_blue_button.clicked.connect(lambda: self.record_zone(RECYCLABLE))
        self.record_black_button.clicked.connect(lambda: self.record_zone(OTHER))
        self.classify_button.clicked.connect(self.classify_current)
        self.sort_blue_button.clicked.connect(lambda: self.sort_into(RECYCLABLE))
        self.sort_black_button.clicked.connect(lambda: self.sort_into(OTHER))
        self.full_auto_button.clicked.connect(self.start_full_auto)
        self.full_auto_stop_button.clicked.connect(self.stop_full_auto)
        self.home_button.clicked.connect(self.home_robot)
        self.reset_button.clicked.connect(self.reset_controller)
        self.init_pose_button.clicked.connect(self.go_observation_pose)
        self.emergency_button.clicked.connect(self.emergency_stop)
        self.detect_once_button.clicked.connect(self.detect_once)
        self.auto_tune_button.clicked.connect(self.start_auto_tune)
        self.set_stack_here_button.clicked.connect(self.set_stack_here)
        self.start_auto_button.clicked.connect(self.start_automation)
        self.stop_auto_button.clicked.connect(self.request_stop_after_cycle)
        self.lift_cal_button.clicked.connect(self.lift_for_calibration)
        self.capture_ref_button.clicked.connect(
            lambda: self.capture_calibration_sample("ref")
        )
        self.move_x_button.clicked.connect(self.move_calibration_x)
        self.capture_x_button.clicked.connect(
            lambda: self.capture_calibration_sample("x")
        )
        self.move_y_button.clicked.connect(self.move_calibration_y)
        self.capture_y_button.clicked.connect(self.capture_y_and_solve)
        self.clear_calibration_button.clicked.connect(self.clear_calibration)
        self.send_command_button.clicked.connect(self.send_custom_command)
        self.command_edit.returnPressed.connect(self.send_custom_command)
        self.clear_log_button.clicked.connect(self.log_view.clear)
        self.vision_mode.currentIndexChanged.connect(self._sync_settings_from_ui)
        self.min_radius.valueChanged.connect(self._sync_settings_from_ui)
        self.max_radius.valueChanged.connect(self._sync_settings_from_ui)
        self.circularity.valueChanged.connect(self._sync_settings_from_ui)
        self.red_saturation.valueChanged.connect(self._sync_settings_from_ui)
        for spin in (self.red_hue_center, self.red_hue_width, self.red_value):
            spin.valueChanged.connect(self._sync_settings_from_ui)
        for spin in (
            self.jog_distance,
            self.jog_speed,
            self.safe_z,
            self.pick_z,
            self.stack_x,
            self.stack_y,
            self.stack_z,
            self.block_height,
            self.max_blocks,
        ):
            spin.valueChanged.connect(self._sync_settings_from_ui)
            spin.editingFinished.connect(self._sync_settings_from_ui)

    def _save_settings(self) -> None:
        try:
            self.settings.save()
        except OSError as exc:
            self.stack_status.setText(self._t("保存失败：{error}", error=exc))
            self.append_log("ERROR", str(exc))
            return
        m = self.settings.motion
        self.stack_status.setText(
            self._t(
                "已保存放置点：X{x:.2f} Y{y:.2f} Z{z:.2f}",
                x=m.stack_x,
                y=m.stack_y,
                z=m.stack_base_z,
            )
        )

    def _load_settings_into_ui(self) -> None:
        self._loading_settings = True
        try:
            vision = self.settings.vision
            motion = self.settings.motion
            self.baud_combo.setCurrentText(str(self.settings.baudrate))
            self.jog_distance.setValue(motion.jog_mm)
            self.jog_speed.setValue(motion.speed)
            index = self.vision_mode.findData(vision.mode)
            self.vision_mode.setCurrentIndex(max(0, index))
            self.min_radius.setValue(vision.min_radius_px)
            self.max_radius.setValue(vision.max_radius_px)
            self.circularity.setValue(vision.circularity)
            self.red_saturation.setValue(vision.red_sat_min)
            self.red_hue_center.setValue(vision.red_hue_center)
            self.red_hue_width.setValue(vision.red_hue_width)
            self.red_value.setValue(vision.red_val_min)
            self.safe_z.setValue(motion.safe_z)
            self.pick_z.setValue(motion.pick_z)
            self.stack_x.setValue(motion.stack_x)
            self.stack_y.setValue(motion.stack_y)
            self.stack_z.setValue(motion.stack_base_z)
            self.block_height.setValue(motion.block_height)
            self.max_blocks.setValue(motion.max_blocks)
            tool_index = self.tool_combo.findData(motion.tool)
            self.tool_combo.setCurrentIndex(max(0, tool_index))
            sorting = self.settings.sorting
            self.recyclable_x.setValue(sorting.recyclable_x)
            self.recyclable_y.setValue(sorting.recyclable_y)
            self.other_x.setValue(sorting.other_x)
            self.other_y.setValue(sorting.other_y)
            self.sort_place_z.setValue(sorting.place_z)
            self.classifier_edit.setText(sorting.classifier_cmd)
            self.confidence_spin.setValue(sorting.min_confidence)
            self.search_x_min.setValue(sorting.search_x_min)
            self.search_x_max.setValue(sorting.search_x_max)
            self.search_y_min.setValue(sorting.search_y_min)
            self.search_y_max.setValue(sorting.search_y_max)
            self.search_step_spin.setValue(sorting.search_step)
            self.scan_z_spin.setValue(sorting.scan_z)
            self.offset_x_spin.setValue(sorting.offset_x)
            self.offset_y_spin.setValue(sorting.offset_y)
            self.max_items_spin.setValue(sorting.max_items)
            self._refresh_tool_labels()
            self._update_calibration_status()
        finally:
            self._loading_settings = False

    def _sync_settings_from_ui(self) -> None:
        if self._loading_settings or not hasattr(self, "vision_mode"):
            return
        self.settings.baudrate = int(self.baud_combo.currentText())
        mode = str(self.vision_mode.currentData())  # Read the chosen geometry. / 读取所选形状。
        if mode != self.settings.vision.mode:  # Never show stale detections from the previous shape. / 不显示上一种形状的旧识别结果。
            self.current_detections = []
            self._frame_counter = 0
            self._calibration_samples.clear()  # Never mix different blocks in an unfinished three-point sample. / 不在未完成的三点采样中混用不同物块。
        self.settings.vision.mode = mode
        self.circularity.setEnabled(mode != "red_square")  # Square checks use fixed geometry criteria. / 正方形使用固定几何标准。
        self.settings.vision.min_radius_px = self.min_radius.value()
        self.settings.vision.max_radius_px = self.max_radius.value()
        self.settings.vision.circularity = self.circularity.value()
        self.settings.vision.red_sat_min = self.red_saturation.value()
        self.settings.vision.red_hue_center = self.red_hue_center.value()
        self.settings.vision.red_hue_width = self.red_hue_width.value()
        self.settings.vision.red_val_min = self.red_value.value()
        self.settings.motion.jog_mm = self.jog_distance.value()
        self.settings.motion.speed = self.jog_speed.value()
        self.settings.motion.safe_z = self.safe_z.value()
        self.settings.motion.pick_z = self.pick_z.value()
        self.settings.motion.stack_x = self.stack_x.value()
        self.settings.motion.stack_y = self.stack_y.value()
        self.settings.motion.stack_base_z = self.stack_z.value()
        self.settings.motion.block_height = self.block_height.value()
        self.settings.motion.max_blocks = self.max_blocks.value()
        self.settings.sorting.recyclable_x = self.recyclable_x.value()
        self.settings.sorting.recyclable_y = self.recyclable_y.value()
        self.settings.sorting.other_x = self.other_x.value()
        self.settings.sorting.other_y = self.other_y.value()
        self.settings.sorting.place_z = self.sort_place_z.value()
        self.settings.sorting.classifier_cmd = self.classifier_edit.text().strip()
        self.settings.sorting.min_confidence = self.confidence_spin.value()
        self.settings.sorting.search_x_min = self.search_x_min.value()
        self.settings.sorting.search_x_max = self.search_x_max.value()
        self.settings.sorting.search_y_min = self.search_y_min.value()
        self.settings.sorting.search_y_max = self.search_y_max.value()
        self.settings.sorting.search_step = self.search_step_spin.value()
        self.settings.sorting.scan_z = self.scan_z_spin.value()
        self.settings.sorting.offset_x = self.offset_x_spin.value()
        self.settings.sorting.offset_y = self.offset_y_spin.value()
        self.settings.sorting.max_items = self.max_items_spin.value()
        self._save_timer.start()

    def refresh_ports(self) -> None:
        selected = self.port_combo.currentData()
        self._port_items = discover_ports(include_simulator=True)
        self.port_combo.clear()
        for item in self._port_items:
            label = (
                self._t("安全模拟器（不发送硬件命令）")
                if item.device == "SIMULATOR"
                else item.label
            )
            self.port_combo.addItem(label, item.device)
        index = self.port_combo.findData(selected)
        if index < 0 and self.settings.simulation:
            index = self.port_combo.findData("SIMULATOR")
        self.port_combo.setCurrentIndex(max(0, index))
        self.append_log(
            "HOST",
            self._t(
                "发现 {count} 个真实串口；模拟器始终可用",
                count=max(0, len(self._port_items) - 1),
            ),
        )

    def refresh_cameras(self, probe: bool = True) -> None:
        if self.camera_thread is not None:
            QMessageBox.information(
                self, self._t("摄像头正在运行"), self._t("请先关闭摄像头再刷新设备。")
            )
            return
        QApplication.setOverrideCursor(Qt.WaitCursor)
        try:
            cameras = discover_cameras() if probe else []
        finally:
            QApplication.restoreOverrideCursor()
        selected = self.camera_combo.currentData()
        self.camera_combo.clear()
        self.camera_combo.addItem(self._t("模拟画面（安全测试）"), -1)
        for index, label in cameras:
            localized_label = f"Camera {index}" if self.language == "en" else label
            self.camera_combo.addItem(localized_label, index)
        if not cameras and not probe:
            # Camera probing can take seconds; provide likely indices immediately.
            for index in range(4):
                self.camera_combo.addItem(
                    self._t("摄像头 {index}（未探测）", index=index), index
                )
        wanted = -1 if self.settings.simulation else self.settings.camera_index
        index = self.camera_combo.findData(selected if selected is not None else wanted)
        self.camera_combo.setCurrentIndex(max(0, index))
        if probe:
            self.append_log(
                "HOST", self._t("发现 {count} 个可读取的摄像头", count=len(cameras))
            )

    def toggle_connection(self) -> None:
        if self.serial.is_connected:
            self.stop_automation()
            self.serial.disconnect_device()
            return
        port = self.port_combo.currentData()
        if port is None:
            self.show_error(self._t("没有可选择的串口。"))
            return
        self.serial.connect_device(str(port), int(self.baud_combo.currentText()))

    def _on_connection_changed(self, connected: bool, message: str) -> None:
        if not connected and self._auto_active:
            self.stop_automation()
        if not connected and self._flow_active:
            self.stop_full_auto()
        self.connect_button.setText(self._t("断开") if connected else self._t("连接"))
        self.connection_status.setText(self._t(message))
        self.connection_status.setObjectName("statusGood" if connected else "statusBad")
        self.connection_status.style().unpolish(self.connection_status)
        self.connection_status.style().polish(self.connection_status)
        self.port_combo.setEnabled(not connected)
        self.baud_combo.setEnabled(not connected)
        self.refresh_port_button.setEnabled(not connected)
        if connected and self.serial.is_simulator:
            self.settings.simulation = True
        elif connected:
            self.settings.simulation = False
            self._hardware_arm_confirmed = False

    def toggle_camera(self) -> None:
        if self.camera_thread is not None:
            self.stop_camera()
            return
        index = int(self.camera_combo.currentData())
        self.camera_thread = CameraThread(
            max(0, index),
            self.settings.camera_width,
            self.settings.camera_height,
            simulation=(index < 0),
            parent=self,
        )
        self.camera_thread.frame_ready.connect(self._on_frame)
        self.camera_thread.camera_error.connect(self._on_camera_error)
        self.camera_thread.finished.connect(self._camera_finished)
        self.camera_thread.start()
        self.camera_toggle_button.setText(self._t("关闭摄像头"))
        self.camera_status.setText(
            self._t("模拟画面")
            if index < 0
            else self._t("摄像头 {index} 运行中", index=index)
        )
        self.camera_status.setObjectName("statusGood")
        self.camera_status.style().unpolish(self.camera_status)
        self.camera_status.style().polish(self.camera_status)
        self.camera_combo.setEnabled(False)
        self.refresh_camera_button.setEnabled(False)
        if index >= 0:
            self.settings.camera_index = index

    def stop_camera(self) -> None:
        thread = self.camera_thread
        self.camera_thread = None
        if thread is not None:
            thread.frame_ready.disconnect(self._on_frame)
            thread.stop()
            thread.deleteLater()
        self.camera_label._pixmap = None
        self.camera_label.clear()
        self.camera_label.setText(self._t("摄像头未开启"))
        self.camera_toggle_button.setText(self._t("开启摄像头"))
        self.camera_status.setText(self._t("相机关闭"))
        self.camera_status.setObjectName("statusBad")
        self.camera_status.style().unpolish(self.camera_status)
        self.camera_status.style().polish(self.camera_status)
        self.camera_combo.setEnabled(True)
        self.refresh_camera_button.setEnabled(True)

    def _camera_finished(self) -> None:
        if self.camera_thread is not None and not self.camera_thread.isRunning():
            self.camera_thread = None

    def _on_camera_error(self, message: str) -> None:
        self.show_error(message)
        QTimer.singleShot(0, self.stop_camera)

    def _on_frame(self, frame: np.ndarray) -> None:
        self.current_frame = frame.copy()
        display = frame
        self._frame_counter += 1
        if self.live_detection.isChecked() and (
            self._frame_counter == 1 or self._frame_counter % 3 == 0
        ):
            try:
                self.current_detections, display, _ = detect_targets(
                    frame, self.settings.vision
                )
                self.detection_status.setText(
                    self._t(
                        "识别：{count} 个所选物块",
                        count=len(self.current_detections),
                    )
                )
            except (cv2.error, ValueError) as exc:
                self.detection_status.setText(self._t("识别错误：{error}", error=exc))
        elif self.live_detection.isChecked() and self.current_detections:
            from .vision import annotate_frame

            display = annotate_frame(frame, self.current_detections)
        if self._overlay_markers:
            display = markers.annotate(display, self._overlay_markers)
        if self._overlay_items:
            display = self._draw_sort_items(display, self._overlay_items)
        rgb = cv2.cvtColor(display, cv2.COLOR_BGR2RGB)
        h, w, channels = rgb.shape
        image = QImage(rgb.data, w, h, channels * w, QImage.Format_RGB888).copy()
        self.camera_label.set_camera_pixmap(QPixmap.fromImage(image))

    def detect_once(self) -> list[CircleDetection]:
        self._sync_settings_from_ui()
        if self.current_frame is None:
            self.show_error(self._t("请先开启摄像头。"))
            return []
        try:
            detections, annotated, _ = detect_targets(
                self.current_frame, self.settings.vision
            )
        except (cv2.error, ValueError) as exc:
            self.show_error(self._t("识别失败：{error}", error=exc))
            return []
        self.current_detections = detections
        self.detection_status.setText(
            self._t("识别：{count} 个所选物块", count=len(detections))
        )
        rgb = cv2.cvtColor(annotated, cv2.COLOR_BGR2RGB)
        h, w, channels = rgb.shape
        qimg = QImage(rgb.data, w, h, channels * w, QImage.Format_RGB888).copy()
        self.camera_label.set_camera_pixmap(QPixmap.fromImage(qimg))
        self.append_log(
            "VISION", self._t("当前画面识别到 {count} 个所选物块", count=len(detections))
        )
        return detections

    def start_auto_tune(self) -> None:
        if self.current_frame is None:
            self.show_error(self._t("请先开启摄像头。"))
            return
        if self.tuning_thread is not None or self._auto_active:
            return
        self._sync_settings_from_ui()
        worker = AutoTuneThread(self.current_frame, self.settings.vision, self)
        self.tuning_thread = worker
        self.auto_tune_button.setEnabled(False)
        self.vision_mode.setEnabled(False)  # Prevent shape changes while analysing a captured frame. / 分析已捕获图像期间禁止更换形状。
        self.start_auto_button.setEnabled(False)
        self.tuning_status.setText(self._t("正在分析颜色和所选形状轮廓…"))
        worker.result_ready.connect(self._apply_auto_tune)
        worker.tuning_error.connect(
            lambda message: self.tuning_status.setText(self._t(message))
        )
        worker.finished.connect(self._tuning_finished)
        worker.start()

    def _apply_auto_tune(self, profile, count: int) -> None:
        # Preserve radius edits made while the image was being analysed.
        self._loading_settings = True
        try:
            self.vision_mode.setCurrentIndex(self.vision_mode.findData(profile.mode))  # Keep the shape used by the tuning worker. / 保持调参任务选择的形状。
            self.circularity.setValue(profile.circularity)
            self.red_saturation.setValue(profile.red_sat_min)
            self.red_hue_center.setValue(profile.red_hue_center)
            self.red_hue_width.setValue(profile.red_hue_width)
            self.red_value.setValue(profile.red_val_min)
        finally:
            self._loading_settings = False
        self._sync_settings_from_ui()
        self.tuning_status.setText(
            self._t(
                "调参完成：样本画面检测到 {count} 个所选物块，参数已应用。", count=count
            )
        )
        self.detect_once()

    def _tuning_finished(self) -> None:
        worker = self.tuning_thread
        self.tuning_thread = None
        if worker is not None:
            worker.deleteLater()
        self._update_busy_controls()

    def save_snapshot(self) -> None:
        if self.current_frame is None:
            self.show_error(self._t("当前没有可保存的画面。"))
            return
        default = str(
            Path.home() / f"xiaoy_snapshot_{time.strftime('%Y%m%d_%H%M%S')}.png"
        )
        path, _ = QFileDialog.getSaveFileName(
            self, self._t("保存画面"), default, "PNG Image (*.png)"
        )
        if path:
            ok, encoded = cv2.imencode(".png", self.current_frame)
            if ok:
                Path(path).write_bytes(encoded.tobytes())
                self.append_log("HOST", self._t("画面已保存：{path}", path=path))

    def _guard_motion(self) -> bool:
        if self.serial.busy or self._auto_active:
            self.append_log("QUEUE", self._t("正在执行上一条操作，已忽略重复点击。"))
            return False
        if not self.serial.is_connected:
            self.show_error(self._t("请先连接串口或安全模拟器。"))
            return False
        if not self.arm_checkbox.isChecked():
            self.show_error(self._t("请先勾选“允许发送运动命令”。"))
            return False
        if not self.serial.is_simulator and not self._hardware_arm_confirmed:
            answer = QMessageBox.warning(
                self,
                self._t("首次启用真实运动"),
                self._t(
                    "即将向真实 MKS 主控板发送运动命令。请确认机械臂周围无人、无障碍物，吸盘线和相机线有足够余量。"
                ),
                QMessageBox.Ok | QMessageBox.Cancel,
                QMessageBox.Cancel,
            )
            if answer != QMessageBox.Ok:
                self.arm_checkbox.setChecked(False)
                return False
            self._hardware_arm_confirmed = True
        return True

    def _send_guarded(self, command: str, movement: bool = True) -> bool:
        if movement and not self._guard_motion():
            return False
        if not movement and not self.serial.is_connected:
            self.show_error(self._t("请先连接串口或安全模拟器。"))
            return False
        return self.serial.send_line(command)

    def jog(self, axis: str, direction: int) -> None:
        if not self._guard_motion():
            return
        self._sync_settings_from_ui()
        distance = direction * self.jog_distance.value()
        speed = self.jog_speed.value()
        axes = {"X": 0.0, "Y": 0.0, "Z": 0.0}
        axes[axis] = distance
        self.serial.send_program(
            [
                "G91",
                "G1 X{X:.3f} Y{Y:.3f} Z{Z:.3f} F{F:.3f}".format(**axes, F=speed),
                "G90",
                "M114",
            ]
        )

    # ---- 末端类型与垃圾分类 / end effector and waste sorting -----------------

    def _labels_path(self) -> Path:
        """Where the teacher-editable label table lives. / 教师可编辑的标签表位置。"""
        return user_data_dir() / "garbage_labels.json"

    def _project_root(self) -> Path:
        """The Programs folder, used to resolve {root} in a classifier command.

        Programs 目录，用于展开分类命令里的 {root}；双击 .app 时工作目录不是这里。
        """
        return Path(__file__).resolve().parents[2]

    def _refresh_tool_labels(self) -> None:
        """Update the automation hint; the four buttons keep fixed labels. / 只更新提示，按钮文案固定。"""
        tool = self.settings.motion.tool
        self.tool_hint.setText(
            self._t(
                "手动开合用四个按钮，与末端下拉无关；自动流程用「{name}」。{state}",
                name=self._t(TOOL_NAMES[tool]),
                state=self._t("已空载核实开合方向。")
                if self.settings.motion.tool_verified
                else self._t("尚未空载核实开合方向，自动分拣会被拒绝。"),
            )
        )

    def _on_tool_changed(self) -> None:
        if self._loading_settings or not hasattr(self, "tool_combo"):
            return
        tool = str(self.tool_combo.currentData())
        if tool == self.settings.motion.tool:
            return
        self.settings.motion.tool = tool
        self.settings.motion.tool_verified = False
        # 换末端后旧的像素-毫米矩阵与工具偏移都不再成立。
        # After a tool change the old pixel-to-mm fit and tool offset no longer hold.
        if self.settings.calibration.valid:
            self.settings.calibration.valid = False
            self.settings.calibration.note = self._t("末端类型已更换，需要重新标定。")
            self._calibration_samples.clear()
            self._update_calibration_status()
        self._refresh_tool_labels()
        self._save_timer.stop()
        self._save_settings()
        self.append_log(
            "TOOL", f"{tool} {TOOL_COMMANDS[tool][0]}/{TOOL_COMMANDS[tool][1]}"
        )

    def verify_tool(self) -> None:
        """Record that the on/off direction was checked unloaded. / 记录已空载核实开合方向。"""
        if not self.serial.is_connected:
            self.show_error(self._t("请先连接串口或安全模拟器。"))
            return
        answer = QMessageBox.question(
            self,
            self._t("确认末端动作"),
            self._t("请先在空载下各点一次开与关，亲眼确认方向正确。已经确认？"),
            QMessageBox.Yes | QMessageBox.No,
            QMessageBox.No,
        )
        if answer != QMessageBox.Yes:
            return
        self.settings.motion.tool_verified = True
        self._refresh_tool_labels()
        self._save_timer.stop()
        self._save_settings()

    def record_zone(self, which: str) -> None:
        """Use the current robot position as one drop zone. / 用当前位置记录一个投放区。"""
        if self._auto_active:
            return
        tag = "zone-recyclable" if which == RECYCLABLE else "zone-other"
        if self.serial.request_position(tag=tag):
            self.zone_status.setText(self._t("正在查询当前位置，收到回报后更新投放区…"))

    def classify_current(self) -> dict | None:
        """Identify the object in the current frame, or explain why not. / 识别当前画面。"""
        if self.current_frame is None:
            self.show_error(self._t("请先开启摄像头。"))
            return None
        template = self.classifier_edit.text().strip()
        if not template:
            self.sort_result.setText(self._t("手动模式：请直接选择投放区。"))
            return None
        frame_path = user_data_dir() / "sort_frame.png"
        frame_path.parent.mkdir(parents=True, exist_ok=True)
        ok, encoded = cv2.imencode(".png", self.current_frame)
        if not ok:
            self.sort_result.setText(self._t("识别失败：{error}", error="PNG 编码失败"))
            return None
        encoded.tofile(str(frame_path))
        template = template.replace("{root}", str(self._project_root()))
        try:
            raw = classify_with_command(template, frame_path)
        except ValueError as error:
            self.sort_result.setText(self._t("识别失败：{error}", error=error))
            self.append_log("SORT", str(error))
            return None
        decision = judge(
            raw["label"],
            raw["confidence"],
            load_table(self._labels_path()),
            self.confidence_spin.value(),
        )
        self._last_decision = decision
        if decision["bin"]:
            text = self._t(
                "识别：{label}（{conf:.2f}）→ {bin}",
                label=decision["label"],
                conf=decision["confidence"],
                bin=self._t(BIN_LABELS[decision["bin"]]),
            )
        else:
            text = self._t(
                "识别：{label}（{conf:.2f}）→ 不分拣：{reason}",
                label=decision["label"],
                conf=decision["confidence"],
                reason=decision["reason"],
            )
        self.sort_result.setText(text)
        self.append_log("SORT", text)
        return decision

    def sort_into(self, bin_name: str) -> None:
        """Pick the first valid target and release it in the chosen zone. / 抓一件放到所选区域。"""
        if not self._guard_motion():
            return
        if not self.settings.motion.tool_verified:
            self.show_error(self._t("请先在空载下核实末端开合方向。"))
            return
        if not self.settings.calibration.valid:
            self.show_error(self._t("请先完成三点视觉标定。"))
            self.tabs.setCurrentIndex(3)
            return
        if self.classifier_edit.text().strip():
            decision = self.classify_current()
            if decision is None:
                return
            if decision["bin"] is None:
                self.sort_status.setText(
                    self._t("放弃本次分拣：{reason}", reason=decision["reason"])
                )
                return
            if decision["bin"] != bin_name:
                answer = QMessageBox.warning(
                    self,
                    self._t("与识别结果不一致"),
                    self._t(
                        "识别为「{seen}」，你选择的是「{chosen}」。仍要按选择投放？",
                        seen=self._t(BIN_LABELS[decision["bin"]]),
                        chosen=self._t(BIN_LABELS[bin_name]),
                    ),
                    QMessageBox.Yes | QMessageBox.No,
                    QMessageBox.No,
                )
                if answer != QMessageBox.Yes:
                    return
        if self.current_frame is None:
            self.show_error(self._t("请先开启摄像头。"))
            return
        detections = self.detect_once()
        if not detections:
            self.sort_status.setText(self._t("视野中没有符合当前识别模式的物块。"))
            return
        target = detections[0]
        actual = [self.current_frame.shape[1], self.current_frame.shape[0]]
        if actual != list(self.settings.calibration.image_size):
            self.show_error(self._t("画面分辨率与标定不一致，请重新标定。"))
            return
        try:
            target_x, target_y = pixel_to_robot(
                target.x, target.y, self.settings.calibration
            )
        except ValueError as error:
            self.show_error(self._t("坐标换算失败：{error}", error=error))
            return
        if not (-400 <= target_x <= 400 and 20 <= target_y <= 500):
            self.show_error(self._t("换算坐标超出保守范围，已放弃。"))
            return
        if bin_name == RECYCLABLE:
            bin_x, bin_y = self.recyclable_x.value(), self.recyclable_y.value()
        else:
            bin_x, bin_y = self.other_x.value(), self.other_y.value()
        plan = make_sort_plan(
            target_x,
            target_y,
            bin_x,
            bin_y,
            self.sort_place_z.value(),
            self.settings.motion,
        )
        ref_x, ref_y, ref_z = self.settings.calibration.reference_robot
        commands = list(plan.commands) + [
            f"G1 X{ref_x:.3f} Y{ref_y:.3f} Z{ref_z:.3f} F{self.settings.motion.speed:.3f}",
            "M114",
        ]
        text = self._t(
            "pixel({px:.0f},{py:.0f}) → X{x:.1f} Y{y:.1f} → {bin}",
            px=target.x,
            py=target.y,
            x=target_x,
            y=target_y,
            bin=self._t(BIN_LABELS[bin_name]),
        )
        self.sort_status.setText(text)
        self.append_log("SORT", text)
        if not self.serial.send_program(commands, tag="sort"):
            self.show_error(self._t("命令发送失败"))

    # ---- 全自动流程 / fully automatic run ----------------------------------

    def _flow_offset(self) -> tuple[float, float]:
        """Assembly correction between the camera and the gripper. / 摄像头与夹爪的装配偏差。"""
        return (self.offset_x_spin.value(), self.offset_y_spin.value())

    def _flow_set_status(self, text: str) -> None:
        self.full_auto_status.setText(text)
        self.append_log("FLOW", text)

    def start_full_auto(self) -> None:
        """Home, locate the three printed zones, then sort. / 归位、找三区、再分拣。"""
        if self._flow_active or self._auto_active or self.tuning_thread is not None:
            return
        if not self._guard_motion():
            return
        if not self.settings.motion.tool_verified:
            self.show_error(self._t("请先在空载下核实末端开合方向。"))
            return
        if not self.settings.calibration.valid:
            self.show_error(self._t("请先完成三点视觉标定。"))
            self.tabs.setCurrentIndex(4)
            return
        if not self.classifier_edit.text().strip():
            self.show_error(
                self._t("全自动需要配置分类命令；只验证动作请用下面的单件分拣。")
            )
            return
        if self.current_frame is None:
            self.show_error(self._t("请先开启摄像头。"))
            return
        x_min, x_max = self.search_x_min.value(), self.search_x_max.value()
        y_min, y_max = self.search_y_min.value(), self.search_y_max.value()
        if not (x_min < x_max and y_min < y_max):
            self.show_error(self._t("搜索范围无效：最小值必须小于最大值。"))
            return
        self._sync_settings_from_ui()
        try:
            preview_points = len(
                grid_points(
                    x_min, x_max, y_min, y_max, self.search_step_spin.value()
                )
            )
        except ValueError as error:
            self.show_error(str(error))
            return
        answer = QMessageBox.warning(
            self,
            self._t("确认全自动流程"),
            self._t(
                "机械臂将先回零，先在搜索范围中心看一次，认不全再逐点扫描（最多 {count} 个位置）。"
                "找到三张标记后才开始搬运。请确认运动区域已清空、标记纸已摆好、手边能随时断电。开始？",
                count=preview_points,
            ),
            QMessageBox.Yes | QMessageBox.No,
            QMessageBox.No,
        )
        if answer != QMessageBox.Yes:
            return
        self._flow_active = True
        self._flow_generation += 1
        self._flow_zones = {}
        self._flow_count = 0
        self._flow_index = 0
        self._overlay_markers = {}
        self._overlay_items = []
        self.full_auto_button.setEnabled(False)
        self.full_auto_stop_button.setEnabled(True)
        self._flow_set_status(self._t("正在归位（G28）…"))
        self._update_busy_controls()
        if not self.serial.send_program(["G28"], tag="flow-home"):
            self._flow_finish(self._t("归位命令发送失败"))

    def stop_full_auto(self) -> None:
        if not self._flow_active:
            return
        self._flow_active = False
        self._flow_generation += 1
        self._flow_set_status(self._t("已手动停止全自动流程。"))
        self.full_auto_button.setEnabled(True)
        self.full_auto_stop_button.setEnabled(False)
        self._update_busy_controls()

    def _flow_next_grid(self) -> None:
        if not self._flow_active:
            return
        if self._flow_index >= len(self._flow_points):
            self._flow_confirm_zones()
            return
        x, y = self._flow_points[self._flow_index]
        self._flow_index += 1
        z = self.scan_z_spin.value()
        self._flow_set_status(
            self._t(
                "扫描第 {index}/{total} 点：X{x:.0f} Y{y:.0f}",
                index=self._flow_index,
                total=len(self._flow_points),
                x=x,
                y=y,
            )
        )
        # 每条运动指令后控制器都会自动补一个 M114 屏障，所以这里只发一条：
        # G90 与抬高 Z 各只做一次，逐点只移动 XY。
        # Every motion command costs one M114 barrier, so send exactly one line per point.
        self.serial.send_program(
            [f"G1 X{x:.3f} Y{y:.3f} Z{z:.3f} F{self.settings.motion.speed:.3f}"],
            tag="flow-locate",
        )

    def _flow_scan_here(self) -> None:
        """Look for the three printed markers in the freshly captured frame."""
        if not self._flow_active:
            return
        if self.current_frame is None:
            self._flow_finish(self._t("相机画面丢失"))
            return
        found = markers.detect(self.current_frame)
        self._overlay_markers = found
        if found:
            x, y, _z = self.serial.position
            placed = place_markers(
                found, x, y, self.settings.calibration, self._flow_offset()
            )
            for name, xy in placed.items():
                self._flow_zones.setdefault(name, xy)
            self._flow_set_status(
                self._t(
                    "已定位 {count}/3：{names}",
                    count=len(self._flow_zones),
                    names="、".join(
                        self._t(markers.ZONE_NAMES[name]) for name in self._flow_zones
                    ),
                )
            )
        if len(self._flow_zones) >= 3:
            self._flow_confirm_zones()
            return
        QTimer.singleShot(50, self._flow_next_grid)

    def _flow_confirm_zones(self) -> None:
        missing = [name for name in markers.ZONE_NAMES if name not in self._flow_zones]
        if missing:
            names = "、".join(self._t(markers.ZONE_NAMES[name]) for name in missing)
            QMessageBox.warning(
                self,
                self._t("未能找齐三个区域"),
                self._t(
                    "没有找到：{names}。请确认标记纸在搜索范围内、颜色未被遮挡，然后重试。",
                    names=names,
                ),
            )
            self._flow_finish(self._t("缺少区域：{names}", names=names))
            return
        # 把定位结果写进投放区，单件分拣也能直接用。
        # Persist the located zones so the single-item flow shares them.
        sorting = self.settings.sorting
        sorting.recyclable_x, sorting.recyclable_y = self._flow_zones[markers.RECYCLABLE]
        sorting.other_x, sorting.other_y = self._flow_zones[markers.NON_RECYCLABLE]
        self._loading_settings = True
        try:
            self.recyclable_x.setValue(sorting.recyclable_x)
            self.recyclable_y.setValue(sorting.recyclable_y)
            self.other_x.setValue(sorting.other_x)
            self.other_y.setValue(sorting.other_y)
        finally:
            self._loading_settings = False
        self._save_timer.stop()
        self._save_settings()
        detail = "\n".join(
            f"{self._t(markers.ZONE_NAMES[name])}: X{xy[0]:.1f} Y{xy[1]:.1f}"
            for name, xy in self._flow_zones.items()
        )
        answer = QMessageBox.question(
            self,
            self._t("已定位三个区域"),
            self._t("已定位：\n{detail}\n\n开始垃圾分类？", detail=detail),
            QMessageBox.Yes | QMessageBox.No,
            QMessageBox.Yes,
        )
        if answer != QMessageBox.Yes:
            self._flow_finish(self._t("已定位，但用户取消了分拣"))
            return
        self._flow_count = 0
        QTimer.singleShot(50, self._flow_sort_round)

    def _flow_sort_round(self) -> None:
        if not self._flow_active:
            return
        if self._flow_count >= self.max_items_spin.value():
            self._flow_finish(self._t("达到分拣件数上限"))
            return
        zone = self._flow_zones.get(markers.UNCLASSIFIED)
        if zone is None:
            self._flow_finish(self._t("缺少未分类区域坐标"))
            return
        z = self.scan_z_spin.value()
        self._flow_set_status(
            self._t("第 {count} 件：移动到未分类区上方观察…", count=self._flow_count + 1)
        )
        self.serial.send_program(
            [f"G1 X{zone[0]:.3f} Y{zone[1]:.3f} Z{z:.3f} F{self.settings.motion.speed:.3f}"],
            tag="flow-observe",
        )

    def _flow_scan_items(self) -> None:
        """Classify what lies in the unclassified zone. / 识别未分类区里的目标。"""
        if not self._flow_active:
            return
        if self.current_frame is None:
            self._flow_finish(self._t("相机画面丢失"))
            return
        template = self.classifier_edit.text().strip().replace(
            "{root}", str(self._project_root())
        )
        frame_path = user_data_dir() / "sort_frame.png"
        frame_path.parent.mkdir(parents=True, exist_ok=True)
        ok, encoded = cv2.imencode(".png", self.current_frame)
        if not ok:
            self._flow_finish(self._t("图像编码失败"))
            return
        encoded.tofile(str(frame_path))
        self._flow_set_status(self._t("正在识别（首次加载模型约需数秒）…"))
        QApplication.processEvents()
        try:
            raw = classify_with_command(template, frame_path, timeout=30.0)
        except ValueError as error:
            self._flow_finish(self._t("识别失败：{error}", error=error))
            return
        detections = list(raw.get("detections") or [])
        if not detections:
            # 分类器只给类别时，用几何检测提供位置。 / Fall back to the geometric detector for positions.
            try:
                geometric = self.detect_once()
            except (cv2.error, ValueError):
                geometric = []
            detections = [
                {
                    "u": item.x,
                    "v": item.y,
                    "label": raw["label"],
                    "confidence": raw["confidence"],
                }
                for item in geometric
            ]
        x, y, _z = self.serial.position
        items = build_candidates(
            detections,
            x,
            y,
            self.settings.calibration,
            self._flow_zones,
            load_table(self._labels_path()),
            self.confidence_spin.value(),
            self.settings.sorting.marker_clear_mm,
            self._flow_offset(),
        )
        self._overlay_items = items
        if not items:
            self._flow_finish(self._t("未分类区没有可搬运的目标"))
            return
        item = items[0]
        zone_key = (
            markers.RECYCLABLE if item["bin"] == RECYCLABLE else markers.NON_RECYCLABLE
        )
        bin_zone = self._flow_zones.get(zone_key)
        if bin_zone is None:
            self._flow_finish(self._t("缺少对应投放区坐标"))
            return
        plan = make_sort_plan(
            item["x"],
            item["y"],
            bin_zone[0],
            bin_zone[1],
            self.sort_place_z.value(),
            self.settings.motion,
        )
        self._flow_set_status(
            self._t(
                "第 {count} 件：{label}（{conf:.2f}）→ {zone}",
                count=self._flow_count + 1,
                label=item["label"] or "未命名",
                conf=item["confidence"],
                zone=self._t(markers.ZONE_NAMES[zone_key]),
            )
        )
        ref_x, ref_y, ref_z = self.settings.calibration.reference_robot
        commands = list(plan.commands) + [
            f"G1 X{ref_x:.3f} Y{ref_y:.3f} Z{ref_z:.3f} F{self.settings.motion.speed:.3f}",
            "M114",
        ]
        if not self.serial.send_program(commands, tag="flow-pick"):
            self._flow_finish(self._t("命令发送失败"))

    def _flow_finish(self, reason: str) -> None:
        was_active = self._flow_active
        self._flow_active = False
        self._flow_generation += 1
        self._overlay_items = []
        self.full_auto_button.setEnabled(True)
        self.full_auto_stop_button.setEnabled(False)
        self._flow_set_status(
            self._t("结束：{reason}；本次已分拣 {count} 件", reason=reason, count=self._flow_count)
        )
        if was_active:
            self.append_log("FLOW", "finished: " + reason)
        self._update_busy_controls()

    def _draw_sort_items(self, frame: np.ndarray, items: list) -> np.ndarray:
        """Draw classification boxes like the reference screenshot. / 在画面上框出识别结果。"""
        view = frame.copy()
        colours = {RECYCLABLE: (90, 200, 90), OTHER: (70, 160, 240)}
        for item in items:
            box = item.get("box")
            if box:
                x, y, w, h = (int(v) for v in box)
            else:
                x = int(item["u"]) - 40
                y = int(item["v"]) - 40
                w = h = 80
            colour = colours.get(item["bin"], (200, 200, 200))
            cv2.rectangle(view, (x, y), (x + w, y + h), colour, 2)
            # putText 只支持 ASCII：箭头和中文都会变成问号，所以这里固定用英文标签。
            # cv2.putText is ASCII-only, so the overlay text stays in English.
            tag = "RECYCLABLE" if item["bin"] == RECYCLABLE else "OTHER"
            text = f"{item['label'] or '?'} {item['confidence']:.2f} -> {tag}"
            cv2.putText(
                view,
                text,
                (x, max(20, y - 8)),
                cv2.FONT_HERSHEY_SIMPLEX,
                0.6,
                colour,
                2,
            )
        return view

    def _on_flow_step_done(self, tag: str) -> None:
        """Continue the run after one motion step completes. / 单步动作完成后继续流程。"""
        if not self._flow_active:
            return
        generation = self._flow_generation
        if tag == "flow-home":
            try:
                self._flow_points = grid_points(
                    self.search_x_min.value(),
                    self.search_x_max.value(),
                    self.search_y_min.value(),
                    self.search_y_max.value(),
                    self.search_step_spin.value(),
                )
            except ValueError as error:
                self._flow_finish(str(error))
                return
            self._flow_index = 0
            self._flow_set_status(self._t("归位完成，准备扫描"))
            # 抬高到扫描高度并切到绝对坐标，只做这一次。 / Lift and switch to absolute once.
            self.serial.send_program(
                [
                    "G90",
                    f"G1 Z{self.scan_z_spin.value():.3f} F{self.settings.motion.speed:.3f}",
                ],
                tag="flow-ready",
            )
            return
        if tag == "flow-ready":
            # 先到搜索范围中心看一眼：三张纸都摆得近时，一次就能认全，省掉整轮扫描。
            # Probe the centre first; if all three sheets are close, the grid is unnecessary.
            cx = (self.search_x_min.value() + self.search_x_max.value()) / 2.0
            cy = (self.search_y_min.value() + self.search_y_max.value()) / 2.0
            self._flow_set_status(self._t("先看搜索范围中心…"))
            self.serial.send_program(
                [f"G1 X{cx:.3f} Y{cy:.3f} Z{self.scan_z_spin.value():.3f} "
                 f"F{self.settings.motion.speed:.3f}"],
                tag="flow-probe",
            )
            return
        if tag in ("flow-locate", "flow-observe", "flow-probe"):
            delay = 300 if tag == "flow-observe" else 180
            if tag == "flow-probe":
                target = self._flow_scan_here  # 中心没认全就自动转入网格扫描。 / Falls back to the grid.
            elif tag == "flow-locate":
                target = self._flow_scan_here
            else:
                target = self._flow_scan_items
            QTimer.singleShot(
                delay,
                lambda: target() if generation == self._flow_generation else None,
            )
            return
        if tag == "flow-pick":
            self._flow_count += 1
            QTimer.singleShot(
                300,
                lambda: (
                    self._flow_sort_round()
                    if generation == self._flow_generation
                    else None
                ),
            )

    def home_robot(self) -> None:
        if not self._guard_motion():
            return
        answer = QMessageBox.warning(
            self,
            self._t("确认归位"),
            self._t(
                "G28 会寻找限位开关并产生较大范围运动。本 MKS 固件每次上电只允许成功归位一次。确认执行？"
            ),
            QMessageBox.Yes | QMessageBox.No,
            QMessageBox.No,
        )
        if answer == QMessageBox.Yes:
            self.serial.send_line("G28")

    def reset_controller(self) -> None:
        if not self.serial.is_connected:
            self.show_error(self._t("请先连接主控板。"))
            return
        answer = QMessageBox.warning(
            self,
            self._t("确认重置 MKS 主控板"),
            self._t(
                "这会通过 USB DTR 让主控板重新启动、清空命令队列并丢失当前归位状态；它不会自动移动。重启后应重新执行 G28。"
            ),
            QMessageBox.Yes | QMessageBox.No,
            QMessageBox.No,
        )
        if answer == QMessageBox.Yes:
            self.stop_automation()
            self.serial.firmware_reset()

    def go_observation_pose(self) -> None:
        if not self._guard_motion():
            return
        self.serial.send_program(["G90", "G1 X0 Y205 Z180 F60", "M114"])

    def emergency_stop(self) -> None:
        self.stop_automation(release=False)
        self.serial.emergency_release()
        self.arm_checkbox.setChecked(False)
        self.append_log(
            "SAFETY", self._t("已请求立即清空动作：主控板重启、步进释放、吸盘关闭")
        )

    def _on_position(self, x: float, y: float, z: float) -> None:
        self.pose_label.setText(f"X {x:8.2f}   Y {y:8.2f}   Z {z:8.2f}")

    def _update_busy_controls(self, _busy: bool = False) -> None:
        idle = not self.serial.busy and not self._auto_active and not self._flow_active
        self.transport_status.setText(
            self._t(
                "执行中：按位置回报逐条发送，请等待本次操作完成。"
                if not idle
                else "串口空闲：每次点击执行一步，执行中不累计点击。"
            )
        )
        for widget in (
            *self.jog_buttons.values(),
            self.home_button,
            self.init_pose_button,
            self.query_pose_button,
            self.set_stack_here_button,
            self.lift_cal_button,
            self.move_x_button,
            self.move_y_button,
            self.capture_ref_button,
            self.capture_x_button,
            self.capture_y_button,
            self.send_command_button,
            self.suction_on_button,
            self.suction_off_button,
            self.gripper_close_button,
            self.gripper_open_button,
            self.tool_verify_button,
            self.classify_button,
            self.sort_blue_button,
            self.sort_black_button,
            self.record_blue_button,
            self.record_black_button,
            self.full_auto_button,
        ):
            widget.setEnabled(idle)
        self.start_auto_button.setEnabled(idle and self.tuning_thread is None)
        self.auto_tune_button.setEnabled(
            not self._auto_active and self.tuning_thread is None
        )
        self.vision_mode.setEnabled(not self._auto_active and self.tuning_thread is None and idle)  # Freeze target choice during movement and tuning. / 运动及调参时锁定目标选择。
        for spin in (
            self.stack_x,
            self.stack_y,
            self.stack_z,
            self.safe_z,
            self.pick_z,
            self.block_height,
            self.max_blocks,
        ):
            spin.setEnabled(not self._auto_active)

    def _on_program_finished(self, tag: str) -> None:
        if tag.startswith("flow-"):
            self._on_flow_step_done(tag)
            return
        if tag in ("zone-recyclable", "zone-other"):
            x, y, _z = self.serial.position
            spins = (
                (self.recyclable_x, self.recyclable_y)
                if tag == "zone-recyclable"
                else (self.other_x, self.other_y)
            )
            if not all(
                spin.minimum() <= value <= spin.maximum()
                for spin, value in zip(spins, (x, y))
            ):
                self.zone_status.setText(self._t("坐标超出输入范围，投放区未修改。"))
                return
            self._loading_settings = True
            try:
                spins[0].setValue(x)
                spins[1].setValue(y)
            finally:
                self._loading_settings = False
            self._sync_settings_from_ui()
            self._save_timer.stop()
            self._save_settings()
            self.zone_status.setText(
                self._t("已记录投放区：X{x:.1f} Y{y:.1f}", x=x, y=y)
            )
            return
        if tag == "stack-position":
            x, y, z = self.serial.position
            if not all(
                spin.minimum() <= value <= spin.maximum()
                for spin, value in zip(
                    (self.stack_x, self.stack_y, self.stack_z), (x, y, z)
                )
            ):
                self.stack_status.setText(
                    self._t("机器人坐标超出输入范围，放置点未修改。")
                )
                return
            self._loading_settings = True
            try:
                self.stack_x.setValue(x)
                self.stack_y.setValue(y)
                self.stack_z.setValue(z)
            finally:
                self._loading_settings = False
            self._sync_settings_from_ui()
            self._save_timer.stop()
            self._save_settings()
        elif tag == "auto" and self._auto_active and self._awaiting_cycle_end:
            self._awaiting_cycle_end = False
            if self._cycle_is_pick:
                self._stack_count += 1
            if self._stop_after_cycle:
                self._finish_automation(self._t("已完成当前操作，按要求停止。"))
                return
            generation = self._auto_generation
            QTimer.singleShot(
                900,
                lambda: (
                    self._automation_next()
                    if generation == self._auto_generation
                    else None
                ),
            )

    def _on_program_failed(self, tag: str, reason: str) -> None:
        if tag.startswith("flow-"):
            self._flow_finish(reason)
            return
        if tag == "stack-position":
            self.stack_status.setText(self._t("位置查询失败，放置点未修改。"))
        if self._auto_active:
            self._finish_automation(reason)

    def set_stack_here(self) -> None:
        if self._auto_active:
            return
        if self.serial.request_position(tag="stack-position"):
            self._save_timer.stop()
            self.stack_status.setText(
                self._t("正在查询当前位置，收到回报后更新放置点…")
            )

    def lift_for_calibration(self) -> None:
        if not self._guard_motion():
            return
        self._sync_settings_from_ui()
        self.serial.send_program(
            [
                "G90",
                f"G1 Z{self.settings.motion.safe_z:.3f} F{self.settings.motion.speed:.3f}",
                "M114",
            ]
        )
        self.append_log("CAL", self._t("已升到安全观察高度；等待停止后捕获基准"))

    def _nearest_detection_to_center(self) -> CircleDetection:
        detections = self.detect_once()
        if not detections or self.current_frame is None:
            raise ValueError(
                self._t("没有识别到所选物块；请调整光线、尺寸范围或画面。")
            )
        h, w = self.current_frame.shape[:2]
        return min(detections, key=lambda d: (d.x - w / 2) ** 2 + (d.y - h / 2) ** 2)

    def capture_calibration_sample(self, key: str) -> None:
        if self.current_frame is None:
            self.show_error(self._t("请先开启摄像头。"))
            return
        try:
            target = self._nearest_detection_to_center()
        except ValueError as exc:
            self.show_error(str(exc))
            return
        x, y, _z = self.serial.position
        self._calibration_samples[key] = CalibrationSample(x, y, target.x, target.y)
        labels = {"ref": self._t("基准"), "x": "X", "y": "Y"}
        self.append_log(
            "CAL",
            self._t(
                "{label} 样本：robot=({x:.2f},{y:.2f}), pixel=({px:.1f},{py:.1f})",
                label=labels[key],
                x=x,
                y=y,
                px=target.x,
                py=target.y,
            ),
        )
        self._update_calibration_status()

    def move_calibration_x(self) -> None:
        ref = self._calibration_samples.get("ref")
        if ref is None:
            self.show_error(self._t("请先捕获基准样本。"))
            return
        if not self._guard_motion():
            return
        _x, _y, z = self.serial.position
        step = self.cal_step.value()
        self.serial.send_program(
            [
                "G90",
                f"G1 X{ref.robot_x + step:.3f} Y{ref.robot_y:.3f} Z{z:.3f} F{self.jog_speed.value():.3f}",
                "M114",
            ]
        )

    def move_calibration_y(self) -> None:
        ref = self._calibration_samples.get("ref")
        if ref is None:
            self.show_error(self._t("请先捕获基准样本。"))
            return
        if not self._guard_motion():
            return
        _x, _y, z = self.serial.position
        step = self.cal_step.value()
        self.serial.send_program(
            [
                "G90",
                f"G1 X{ref.robot_x:.3f} Y{ref.robot_y + step:.3f} Z{z:.3f} F{self.jog_speed.value():.3f}",
                "M114",
            ]
        )

    def capture_y_and_solve(self) -> None:
        self.capture_calibration_sample("y")
        if not all(key in self._calibration_samples for key in ("ref", "x", "y")):
            self.show_error(self._t("需要基准、X、Y 三个样本。"))
            return
        if self.current_frame is None:
            return
        try:
            self.settings.calibration = solve_calibration(
                self._calibration_samples["ref"],
                self._calibration_samples["x"],
                self._calibration_samples["y"],
                self.serial.position[2],
                (self.current_frame.shape[1], self.current_frame.shape[0]),
            )
            self.settings.save()
        except ValueError as exc:
            self.show_error(self._t("标定失败：{error}", error=self._t(str(exc))))  # Translate both the heading and its reason. / 标题与具体原因都翻译。
            return
        self._update_calibration_status()
        self.append_log(
            "CAL", self._t("标定完成：{note}", note=self.settings.calibration.note)
        )
        QMessageBox.information(
            self, self._t("标定完成"), self.settings.calibration.note
        )

    def clear_calibration(self) -> None:
        from .config import CalibrationData

        self.settings.calibration = CalibrationData()
        self._calibration_samples.clear()
        self.settings.save()
        self._update_calibration_status()

    def _update_calibration_status(self) -> None:
        cal = self.settings.calibration
        samples = ", ".join(sorted(self._calibration_samples)) or self._t("无")
        if cal.valid:
            matrix = np.asarray(cal.pixel_per_robot)
            if self.language == "en":
                status = (
                    "Calibration valid ✓\n"
                    f"Reference pixel: {cal.reference_pixel}\n"
                    f"Reference robot: {cal.reference_robot}\n"
                    f"pixel/mm matrix:\n{matrix[0, 0]:9.4f} {matrix[0, 1]:9.4f}\n"
                    f"{matrix[1, 0]:9.4f} {matrix[1, 1]:9.4f}\n{cal.note}\n"
                    f"Temporary samples this session: {samples}"
                )
            else:
                status = (
                    "标定有效 ✓\n"
                    f"参考像素: {cal.reference_pixel}\n参考机器人: {cal.reference_robot}\n"
                    f"pixel/mm 矩阵:\n{matrix[0, 0]:9.4f} {matrix[0, 1]:9.4f}\n"
                    f"{matrix[1, 0]:9.4f} {matrix[1, 1]:9.4f}\n{cal.note}\n本次临时样本: {samples}"
                )
            self.calibration_status.setText(status)
            if hasattr(self, "auto_status"):
                self.auto_status.setText(
                    self._t("标定有效；确认堆叠坐标和高度后可启动。")
                )
        else:
            self.calibration_status.setText(
                self._t("尚未标定；本次临时样本: {samples}", samples=samples)
            )

    def start_automation(self) -> None:
        if self.tuning_thread is not None:
            return
        self._sync_settings_from_ui()
        if not self._guard_motion():
            return
        if self.current_frame is None:
            self.show_error(self._t("请先开启摄像头并确保实时画面稳定。"))
            return
        if not self.settings.calibration.valid:
            self.show_error(self._t("请先完成三点视觉标定。"))
            self.tabs.setCurrentIndex(2)
            return
        answer = QMessageBox.warning(
            self,
            self._t("确认自动堆叠"),
            self._t(
                "程序将自动移动、开启/关闭吸盘，并在每块后回观察位重新识别。首次真实运行建议把“最多吸取”设为 1，并把下降高度留高一些。是否开始？"
            ),
            QMessageBox.Yes | QMessageBox.No,
            QMessageBox.No,
        )
        if answer != QMessageBox.Yes:
            return
        self._auto_active = True
        self._stop_after_cycle = False
        self._auto_generation += 1
        self._cycle_is_pick = False
        self._awaiting_cycle_end = False
        self._stack_count = 0
        self.start_auto_button.setEnabled(False)
        self.stop_auto_button.setEnabled(True)
        ref_x, ref_y, ref_z = self.settings.calibration.reference_robot
        self.auto_status.setText(self._t("正在回到标定观察位…"))
        self._awaiting_cycle_end = True
        accepted = self.serial.send_program(
            [
                "G90",
                f"G1 Z{self.settings.motion.safe_z:.3f} F{self.settings.motion.speed:.3f}",
                f"G1 X{ref_x:.3f} Y{ref_y:.3f} Z{ref_z:.3f} F{self.settings.motion.speed:.3f}",
                "M114",
            ],
            tag="auto",
        )
        self._update_busy_controls()
        if not accepted:
            self._finish_automation(self._t("命令发送失败"))

    def _automation_next(self) -> None:
        if not self._auto_active:
            return
        if self._stack_count >= self.settings.motion.max_blocks:
            self._finish_automation(self._t("达到最大吸取数量"))
            return
        detections = self.detect_once()
        if not detections:
            self._finish_automation(self._t("视野中已没有符合条件的所选物块"))
            return
        target = detections[0]
        if self.current_frame is None:
            self._finish_automation(self._t("相机画面丢失"))
            return
        actual_size = [self.current_frame.shape[1], self.current_frame.shape[0]]
        if actual_size != list(self.settings.calibration.image_size):
            self._finish_automation(
                self._t(
                    "画面分辨率 {actual} 与标定 {calibrated} 不一致",
                    actual=actual_size,
                    calibrated=self.settings.calibration.image_size,
                )
            )
            return
        try:
            target_x, target_y = pixel_to_robot(
                target.x, target.y, self.settings.calibration
            )
        except ValueError as exc:
            self._finish_automation(self._t("坐标换算失败：{error}", error=exc))
            return
        if not (-400 <= target_x <= 400 and 20 <= target_y <= 500):
            self._finish_automation(
                self._t(
                    "换算坐标超出保守范围：X{x:.1f} Y{y:.1f}",
                    x=target_x,
                    y=target_y,
                )
            )
            return
        plan = make_pick_plan(
            target_x, target_y, self._stack_count, self.settings.motion
        )
        ref_x, ref_y, ref_z = self.settings.calibration.reference_robot
        commands = list(plan.commands) + [
            f"G1 X{ref_x:.3f} Y{ref_y:.3f} Z{ref_z:.3f} F{self.settings.motion.speed:.3f}",
            "M114",
        ]
        self.auto_status.setText(
            self._t(
                "第 {count} 块：pixel({px:.0f},{py:.0f}) → X{x:.1f} Y{y:.1f}",
                count=self._stack_count + 1,
                px=target.x,
                py=target.y,
                x=target_x,
                y=target_y,
            )
        )
        self.append_log("AUTO", self.auto_status.text())
        self._awaiting_cycle_end = True
        self._cycle_is_pick = True
        if not self.serial.send_program(commands, tag="auto"):
            self._finish_automation(self._t("命令发送失败"))
            return

    def request_stop_after_cycle(self) -> None:
        if self._auto_active and self.serial.busy:
            self._stop_after_cycle = True
            self.stop_auto_button.setEnabled(False)
            self.auto_status.setText(self._t("本次操作完成后停止，后续物块不再吸取。"))
        else:
            self.stop_automation()

    def stop_automation(self, release: bool = False) -> None:
        was_active = self._auto_active
        self._auto_active = False
        self._auto_generation += 1
        self._awaiting_cycle_end = False
        if hasattr(self, "start_auto_button"):
            self.start_auto_button.setEnabled(True)
            self.stop_auto_button.setEnabled(False)
        if was_active:
            self.auto_status.setText(
                self._t("流程已停止；已完成 {count} 块", count=self._stack_count)
            )
            self.append_log("AUTO", self.auto_status.text())
        if release:
            self.serial.emergency_release()
        self._update_busy_controls()

    def _finish_automation(self, reason: str) -> None:
        self._auto_active = False
        self._auto_generation += 1
        self._awaiting_cycle_end = False
        self.start_auto_button.setEnabled(True)
        self.stop_auto_button.setEnabled(False)
        self.auto_status.setText(
            self._t(
                "完成：{reason}；共处理 {count} 块",
                reason=reason,
                count=self._stack_count,
            )
        )
        self.append_log("AUTO", self.auto_status.text())
        self._update_busy_controls()

    def send_custom_command(self) -> None:
        if self._auto_active:
            return
        command = self.command_edit.text().strip()
        if not command:
            return
        if not self.serial.is_connected:
            self.show_error(self._t("请先连接串口或模拟器。"))
            return
        if command.upper().startswith(("G0", "G1", "G28")) and not self._guard_motion():
            return
        self.serial.send_line(command)
        self.command_edit.clear()

    def append_log(self, kind: str, text: str) -> None:
        if not hasattr(self, "log_view"):
            return
        stamp = time.strftime("%H:%M:%S")
        self.log_view.appendPlainText(f"{stamp} [{kind:6}] {text}")
        self.log_view.moveCursor(QTextCursor.End)

    def show_error(self, message: str) -> None:
        self.append_log("ERROR", message)
        QMessageBox.warning(self, self._t("提示"), message)

    def closeEvent(self, event) -> None:
        if self.tuning_thread is not None and self.tuning_thread.isRunning():
            event.ignore()
            self.tuning_thread.finished.connect(self.close)
            return
        self.stop_automation()
        self.stop_camera()
        self.serial.disconnect_device()
        self._sync_settings_from_ui()
        self._save_timer.stop()
        try:
            self.settings.save()
        except OSError:
            pass
        event.accept()
