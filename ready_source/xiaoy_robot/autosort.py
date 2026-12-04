"""全自动分拣的纯逻辑：扫描网格、标记定位、候选挑选。

Pure logic for the automatic run: search grid, marker placement, candidate picking.
No Qt, no serial — everything here can be tested without hardware.
"""

from __future__ import annotations

import math
from typing import Callable, Iterable

from .calibration import CalibrationData, pixel_to_robot_at
from .garbage import RECYCLABLE, OTHER, decide


def grid_points(
    x_min: float, x_max: float, y_min: float, y_max: float, step: float
) -> list[tuple[float, float]]:
    """Serpentine scan order; boustrophedon avoids crossing the same row twice.

    蛇形往返扫描，避免每行都从同一端空跑回去。
    """
    if not (x_min < x_max and y_min < y_max):
        raise ValueError("搜索范围必须满足 min < max")
    if step <= 0:
        raise ValueError("搜索间距必须为正")
    xs: list[float] = []
    x = x_min
    while x <= x_max + 1e-9:
        xs.append(round(x, 3))
        x += step
    ys: list[float] = []
    y = y_min
    while y <= y_max + 1e-9:
        ys.append(round(y, 3))
        y += step
    points: list[tuple[float, float]] = []
    for row, y in enumerate(ys):
        ordered = xs if row % 2 == 0 else list(reversed(xs))
        points.extend((x, y) for x in ordered)
    return points


def place_markers(
    markers: dict[str, dict],
    current_x: float,
    current_y: float,
    calibration: CalibrationData,
    offset: tuple[float, float] = (0.0, 0.0),
) -> dict[str, tuple[float, float]]:
    """Turn the pixels of one frame into robot coordinates. / 把一帧里的标记换算成机器人坐标。"""
    placed: dict[str, tuple[float, float]] = {}
    for name, item in markers.items():
        placed[name] = pixel_to_robot_at(
            item["u"], item["v"], current_x, current_y, calibration, offset
        )
    return placed


def build_candidates(
    detections: Iterable[dict],
    current_x: float,
    current_y: float,
    calibration: CalibrationData,
    zones: dict[str, tuple[float, float]],
    table: dict[str, list[str]],
    min_confidence: float,
    clear_mm: float,
    offset: tuple[float, float] = (0.0, 0.0),
) -> list[dict]:
    """Convert detections into sortable items, nearest to the unclassified zone first.

    标记本身也在视野里，所以按「离任一区域中心太近就不是垃圾」把它们排除。
    Markers sit in the same view, so anything within clear_mm of a zone centre is skipped.
    """
    items: list[dict] = []
    for detection in detections:
        try:
            u = float(detection["u"])
            v = float(detection["v"])
        except (KeyError, TypeError, ValueError):
            continue
        confidence = float(detection.get("confidence", 0.0) or 0.0)
        label = str(detection.get("label", "") or "")
        if confidence < min_confidence:
            continue
        try:
            x, y = pixel_to_robot_at(u, v, current_x, current_y, calibration, offset)
        except ValueError:
            continue
        if zones and min(
            math.hypot(x - zx, y - zy) for zx, zy in zones.values()
        ) < clear_mm:
            continue  # 这是标记纸本身。 / This is the marker sheet itself.
        if detection.get("bin") in (RECYCLABLE, OTHER):
            target = detection["bin"]  # 分类器直接给了类别。 / The classifier returned a bin.
            reason = "分类器直接返回类别"
        else:
            target, reason = decide(label, table)
        if target is None:
            continue
        items.append(
            {
                "u": u,
                "v": v,
                "x": x,
                "y": y,
                "label": label,
                "confidence": confidence,
                "bin": target,
                "reason": reason,
                "box": detection.get("box"),
            }
        )
    origin = zones.get("unclassified")
    if origin is not None:
        items.sort(key=lambda item: math.hypot(item["x"] - origin[0], item["y"] - origin[1]))
    return items


def covers(target_xy: tuple[float, float], markers: dict[str, tuple[float, float]], radius: float) -> bool:
    """True when a planned motion would land on a marker sheet. / 目标是否落在标记纸上。"""
    return any(
        math.hypot(target_xy[0] - mx, target_xy[1] - my) < radius
        for mx, my in markers.values()
    )


def distance(a: tuple[float, float], b: tuple[float, float]) -> float:
    return math.hypot(a[0] - b[0], a[1] - b[1])
