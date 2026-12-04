from __future__ import annotations

from dataclasses import dataclass

from .config import TOOL_COMMANDS, MotionSettings


@dataclass(frozen=True)
class PickPlan:
    target_x: float
    target_y: float
    stack_index: int
    commands: tuple[str, ...]


def _tool_commands(tool: str | None, motion: MotionSettings) -> tuple[str, str]:
    """Resolve the on/off pair for the fitted end effector. / 取当前末端的开合指令对。"""
    name = tool or motion.tool
    if name not in TOOL_COMMANDS:
        raise ValueError(f"Unknown tool: {name}")
    return TOOL_COMMANDS[name]


def make_pick_plan(
    target_x: float,
    target_y: float,
    stack_index: int,
    motion: MotionSettings,
    tool: str | None = None,
) -> PickPlan:
    """Build a conservative pick/place path using absolute coordinates and safe Z."""
    if stack_index < 0:
        raise ValueError("stack_index must be non-negative")
    place_z = motion.stack_base_z + stack_index * motion.block_height
    f = max(1.0, motion.speed)
    dwell_ms = max(100, round(motion.settle_seconds * 1000))
    grip, release = _tool_commands(tool, motion)  # 吸盘 M13/M14，夹爪 M3/M5。 / Suction M13/M14, gripper M3/M5.
    commands = (
        "G90",
        f"G1 Z{motion.safe_z:.3f} F{f:.3f}",
        f"G1 X{target_x:.3f} Y{target_y:.3f} Z{motion.safe_z:.3f} F{f:.3f}",
        f"G1 Z{motion.pick_z:.3f} F{f:.3f}",
        grip,
        f"G4 S{dwell_ms}",
        f"G1 Z{motion.safe_z:.3f} F{f:.3f}",
        f"G1 X{motion.stack_x:.3f} Y{motion.stack_y:.3f} Z{motion.safe_z:.3f} F{f:.3f}",
        f"G1 Z{place_z:.3f} F{f:.3f}",
        release,
        f"G4 S{dwell_ms}",
        f"G1 Z{motion.safe_z:.3f} F{f:.3f}",
    )
    return PickPlan(target_x, target_y, stack_index, commands)


@dataclass(frozen=True)
class SortPlan:
    """One bin-directed pick and place. / 一次按类别投放的抓取与放置。"""

    target_x: float
    target_y: float
    bin_x: float
    bin_y: float
    commands: tuple[str, ...]


def make_sort_plan(
    target_x: float,
    target_y: float,
    bin_x: float,
    bin_y: float,
    place_z: float,
    motion: MotionSettings,
    tool: str | None = None,
) -> SortPlan:
    """Pick at the target, carry it horizontally at safe Z, release at the bin.

    与堆叠流程的区别：投放点由类别决定，不做堆叠高度累加。
    Unlike the stacking flow, the drop point comes from the waste class, not a stack index.
    """
    f = max(1.0, motion.speed)
    dwell_ms = max(100, round(motion.settle_seconds * 1000))
    grip, release = _tool_commands(tool, motion)
    commands = (
        "G90",
        f"G1 Z{motion.safe_z:.3f} F{f:.3f}",
        f"G1 X{target_x:.3f} Y{target_y:.3f} Z{motion.safe_z:.3f} F{f:.3f}",
        f"G1 Z{motion.pick_z:.3f} F{f:.3f}",
        grip,
        f"G4 S{dwell_ms}",
        f"G1 Z{motion.safe_z:.3f} F{f:.3f}",
        f"G1 X{bin_x:.3f} Y{bin_y:.3f} Z{motion.safe_z:.3f} F{f:.3f}",
        f"G1 Z{place_z:.3f} F{f:.3f}",
        release,
        f"G4 S{dwell_ms}",
        f"G1 Z{motion.safe_z:.3f} F{f:.3f}",
    )
    return SortPlan(target_x, target_y, bin_x, bin_y, commands)
