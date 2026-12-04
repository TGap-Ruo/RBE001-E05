from __future__ import annotations

import json
from dataclasses import asdict, dataclass, field
from pathlib import Path
from typing import Any


# 末端指令表：换末端必须连同固件一起换，指令由固件实现。
# End-effector commands: changing the tool requires the matching firmware.
TOOL_COMMANDS: dict[str, tuple[str, str]] = {
    "suction": ("M13", "M14"),  # 吸盘 开 / 关
    "gripper": ("M3", "M5"),    # 夹爪 合 / 开（方向须空载验证）
}
TOOL_NAMES: dict[str, str] = {"suction": "吸盘", "gripper": "夹爪"}


def user_data_dir() -> Path:
    """Return a writable cross-platform folder beside neither source nor executable."""
    import os
    import platform

    if os.environ.get("XIAOY_DATA_DIR"):
        return Path(os.environ["XIAOY_DATA_DIR"])
    system = platform.system()
    if system == "Windows":
        root = Path(os.environ.get("APPDATA", Path.home()))
    elif system == "Darwin":
        root = Path.home() / "Library" / "Application Support"
    else:
        root = Path(os.environ.get("XDG_CONFIG_HOME", Path.home() / ".config"))
    return root / "XiaoYRobot"


@dataclass
class VisionSettings:
    mode: str = "red_circle"
    min_radius_px: int = 50
    max_radius_px: int = 500
    min_area_px: int = 250
    circularity: float = 0.90
    red_sat_min: int = 50
    red_val_min: int = 55
    red_hue_center: int = 0
    red_hue_width: int = 15
    blur_size: int = 7


@dataclass
class CalibrationData:
    valid: bool = False
    reference_pixel: list[float] = field(default_factory=lambda: [0.0, 0.0])
    reference_robot: list[float] = field(default_factory=lambda: [0.0, 205.0, 180.0])
    pixel_per_robot: list[list[float]] = field(
        default_factory=lambda: [[-2.3, 0.0], [0.0, 2.3]]
    )
    image_size: list[int] = field(default_factory=lambda: [1280, 720])
    note: str = ""


@dataclass
class MotionSettings:
    jog_mm: float = 5.0
    speed: float = 60.0
    safe_z: float = 100.0
    pick_z: float = -105.0
    stack_x: float = 140.0
    stack_y: float = 205.0
    stack_base_z: float = -105.0
    block_height: float = 15.0  # Millimetres: 1.5 cm; saved measurements take precedence. / 毫米：1.5厘米，已有实测设置优先。
    settle_seconds: float = 1.0
    max_blocks: int = 2
    tool: str = "suction"  # 当前末端类型。 / Currently fitted end effector.
    tool_verified: bool = False  # 是否已在空载下核实物动作方向。 / On/off direction checked unloaded.


@dataclass
class SortingSettings:
    """垃圾分类的两个投放区与识别来源。 / Two drop zones and the classifier source."""

    recyclable_x: float = 140.0  # 蓝色区（可回收）。 / Blue zone (recyclable).
    recyclable_y: float = 205.0
    other_x: float = -140.0      # 黑色区（其他垃圾）。 / Black zone (residual waste).
    other_y: float = 205.0
    place_z: float = -105.0      # 两个投放区共用的放置高度。 / Shared placement height.
    classifier_cmd: str = ""     # 外部分类命令模板，用 {image} 占位；留空表示手动指定。 / External command template; empty means manual.
    min_confidence: float = 0.60  # 低于该置信度拒绝分拣。 / Below this the item is refused.

    # 全自动流程 / fully automatic flow
    offset_x: float = 0.0        # 摄像头与夹爪的装配偏差（毫米）。 / Camera-to-gripper offset in mm.
    offset_y: float = 0.0
    scan_z: float = 180.0        # 扫描与观察所用的 Z（应与标定观察位一致）。 / Height used while scanning.
    search_x_min: float = -120.0  # 寻找三个标记的搜索范围。 / Search box for the three markers.
    search_x_max: float = 120.0
    search_y_min: float = 120.0
    search_y_max: float = 320.0
    search_step: float = 60.0     # 网格间距：要小于相机视野。 / Grid pitch; must be smaller than the view.
    max_items: int = 6            # 一次最多分拣多少件。 / How many items one run may handle.
    marker_clear_mm: float = 60.0  # 标记中心附近多少毫米内不算垃圾。 / Ignore detections this close to a marker.


@dataclass
class AppSettings:
    schema_version: int = 2
    baudrate: int = 115200
    camera_index: int = 0
    camera_width: int = 1280
    camera_height: int = 720
    simulation: bool = True
    vision: VisionSettings = field(default_factory=VisionSettings)
    calibration: CalibrationData = field(default_factory=CalibrationData)
    motion: MotionSettings = field(default_factory=MotionSettings)
    sorting: SortingSettings = field(default_factory=SortingSettings)

    @classmethod
    def load(cls, path: Path | None = None) -> AppSettings:
        path = path or (user_data_dir() / "settings.json")
        if not path.exists():
            return cls()
        try:
            raw = json.loads(path.read_text(encoding="utf-8"))
            schema_version = int(raw.get("schema_version", 1))
            settings = cls(
                schema_version=schema_version,
                baudrate=int(raw.get("baudrate", 115200)),
                camera_index=int(raw.get("camera_index", 0)),
                camera_width=int(raw.get("camera_width", 1280)),
                camera_height=int(raw.get("camera_height", 720)),
                simulation=bool(raw.get("simulation", True)),
                vision=VisionSettings(**raw.get("vision", {})),
                calibration=CalibrationData(**raw.get("calibration", {})),
                motion=MotionSettings(**raw.get("motion", {})),
                sorting=SortingSettings(**raw.get("sorting", {})),
            )
            if schema_version < 2:
                # Apply the requested v2 startup values once while keeping camera,
                # robot coordinates and any completed calibration intact.
                settings.vision.min_radius_px = 50
                settings.vision.max_radius_px = 500
                settings.vision.circularity = 0.90
                settings.vision.red_sat_min = 50
                settings.motion.max_blocks = 2
                settings.schema_version = 2
            settings.validate()
            return settings
        except (OSError, ValueError, TypeError, json.JSONDecodeError):
            return cls()

    def save(self, path: Path | None = None) -> Path:
        path = path or (user_data_dir() / "settings.json")
        path.parent.mkdir(parents=True, exist_ok=True)
        path.write_text(
            json.dumps(asdict(self), ensure_ascii=False, indent=2), encoding="utf-8"
        )
        return path

    def update_nested(self, section: str, values: dict[str, Any]) -> None:
        target = getattr(self, section)
        for key, value in values.items():
            if hasattr(target, key):
                setattr(target, key, value)

    def validate(self) -> None:
        """Repair unsafe or impossible persisted values without discarding good calibration."""
        if self.vision.mode not in {"red_circle", "red_square", "any_circle"}:  # Reject unknown persisted detector modes. / 拒绝未知的识别模式。
            self.vision.mode = "red_circle"  # Use the existing default, never arbitrary targets. / 使用默认圆形，不识别任意目标。
        if self.vision.min_radius_px < 3:
            self.vision.min_radius_px = 50
        invalid_radius_range = self.vision.max_radius_px <= self.vision.min_radius_px
        if invalid_radius_range:
            self.vision.max_radius_px = 500
        self.vision.circularity = min(0.98, max(0.3, self.vision.circularity))
        self.camera_width = max(320, self.camera_width)
        self.camera_height = max(240, self.camera_height)
        self.motion.max_blocks = max(1, self.motion.max_blocks)
        if self.motion.tool not in TOOL_COMMANDS:  # 只接受已实现指令的末端。 / Only implemented tools are accepted.
            self.motion.tool = "suction"
            self.motion.tool_verified = False
        self.sorting.min_confidence = min(0.99, max(0.1, self.sorting.min_confidence))
