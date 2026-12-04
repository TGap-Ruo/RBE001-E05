from __future__ import annotations

import math
import platform
from dataclasses import dataclass, replace

import cv2
import numpy as np
from PySide6.QtCore import QThread, Signal

from .config import VisionSettings


@dataclass(frozen=True)
class CircleDetection:
    """A block center; radius is circle radius or square half-side. / 物块中心；尺寸为圆半径或正方形半边长。"""
    x: float
    y: float
    radius: float
    score: float
    red_fraction: float
    shape: str = "circle"  # Preserve compatibility with existing circle callers. / 兼容已有圆形调用。
    corners: tuple = ()  # Rotated square outline, when present. / 正方形的旋转轮廓。


def _odd(value: int) -> int:
    value = max(3, int(value))
    return value if value % 2 else value + 1


def red_mask(frame: np.ndarray, settings: VisionSettings) -> np.ndarray:
    hsv = cv2.cvtColor(frame, cv2.COLOR_BGR2HSV)
    hue_distance = np.abs(
        (hsv[:, :, 0].astype(np.int16) - settings.red_hue_center + 90) % 180 - 90
    )
    mask = (
        (hue_distance <= settings.red_hue_width)
        & (hsv[:, :, 1] >= settings.red_sat_min)
        & (hsv[:, :, 2] >= settings.red_val_min)
    ).astype(np.uint8) * 255
    kernel = np.ones((3, 3), np.uint8)
    return cv2.morphologyEx(mask, cv2.MORPH_OPEN, kernel, iterations=1)


def _split_touching(contour: np.ndarray, minimum_radius: int) -> list[np.ndarray]:
    """Separate lobes using distance peaks; keep geometry validation downstream.

    Work in a contour-local crop. Plateaus have one seed, so a rectangle does
    not acquire dozens of artificial circular targets along its centerline.
    """
    x, y, w, h = cv2.boundingRect(contour)
    if w < 3 * minimum_radius and h < 3 * minimum_radius:
        return [contour]
    offset = np.array([[[x - 2, y - 2]]], dtype=np.int32)
    local = np.zeros((h + 4, w + 4), np.uint8)
    cv2.drawContours(local, [contour - offset], -1, 255, -1)
    distance = cv2.distanceTransform(local, cv2.DIST_L2, 5)
    smooth = cv2.GaussianBlur(distance, (5, 5), 0)
    maxima = (
        (smooth >= cv2.dilate(smooth, np.ones((11, 11), np.uint8)) - 0.01)
        & (smooth >= minimum_radius * 0.75)
    ).astype(np.uint8)
    count, labels = cv2.connectedComponents(maxima)
    peaks = []
    for label in range(1, count):
        ys, xs = np.where(labels == label)
        best = np.argmax(smooth[ys, xs])
        peaks.append(
            (int(xs[best]), int(ys[best]), float(distance[ys[best], xs[best]]))
        )
    seeds = []
    for peak in sorted(peaks, key=lambda p: -p[2]):
        if all(
            math.hypot(peak[0] - s[0], peak[1] - s[1]) > 1.25 * min(peak[2], s[2])
            for s in seeds
        ):
            seeds.append(peak)
    if not 2 <= len(seeds) <= 8:
        return [contour]
    yy, xx = np.indices(local.shape)
    # Radius-normalized distance preserves unequal touching circles.
    costs = np.stack(
        [((xx - sx) ** 2 + (yy - sy) ** 2) / radius**2 for sx, sy, radius in seeds]
    )
    owner = np.argmin(costs, axis=0)
    pieces = []
    for index in range(len(seeds)):
        piece = ((owner == index) & (local > 0)).astype(np.uint8) * 255
        contours, _ = cv2.findContours(
            piece, cv2.RETR_EXTERNAL, cv2.CHAIN_APPROX_SIMPLE
        )
        if contours:
            pieces.append(max(contours, key=cv2.contourArea) + offset)
    return pieces if len(pieces) == len(seeds) else [contour]


def detect_circles(
    frame: np.ndarray, settings: VisionSettings
) -> tuple[list[CircleDetection], np.ndarray, np.ndarray]:
    """Detect circular pieces using contour geometry, optionally constrained to red."""
    if frame is None or frame.size == 0:
        raise ValueError("Empty frame")
    blur = cv2.GaussianBlur(
        frame, (_odd(settings.blur_size), _odd(settings.blur_size)), 0
    )
    red = red_mask(blur, settings)
    if settings.mode == "red_circle":
        binary = red
    else:
        gray = cv2.cvtColor(blur, cv2.COLOR_BGR2GRAY)
        binary = cv2.adaptiveThreshold(
            gray, 255, cv2.ADAPTIVE_THRESH_GAUSSIAN_C, cv2.THRESH_BINARY_INV, 31, 5
        )
    contours, _ = cv2.findContours(binary, cv2.RETR_EXTERNAL, cv2.CHAIN_APPROX_SIMPLE)
    if settings.mode == "red_circle":
        contours = [
            piece
            for contour in contours
            for piece in _split_touching(contour, settings.min_radius_px)
        ]
    detections: list[CircleDetection] = []
    for contour in contours:
        area = float(cv2.contourArea(contour))
        if area < settings.min_area_px:
            continue
        perimeter = float(cv2.arcLength(contour, True))
        if perimeter <= 0:
            continue
        circularity = 4.0 * math.pi * area / (perimeter * perimeter)
        # Low-saturation plastic and camera moire make the threshold boundary very
        # jagged. The convex hull keeps the real outline while solidity prevents a
        # crescent/star-shaped blob from being promoted to a circle.
        hull = cv2.convexHull(contour)
        polygon = cv2.approxPolyDP(hull, 0.025 * cv2.arcLength(hull, True), True)  # Four clear corners are not circular. / 明显四角不应被当作圆形。
        if len(polygon) == 4:  # Keep square blocks out even after relaxed red auto-tuning. / 即使自动调参放宽阈值，也排除方块。
            continue
        hull_area = float(cv2.contourArea(hull))
        hull_perimeter = float(cv2.arcLength(hull, True))
        hull_circularity = (
            4.0 * math.pi * hull_area / (hull_perimeter * hull_perimeter)
            if hull_perimeter > 0
            else 0.0
        )
        solidity = area / max(hull_area, 1.0)
        robust_circularity = max(circularity, hull_circularity * solidity)
        (x, y), radius = cv2.minEnclosingCircle(contour)
        if not (settings.min_radius_px <= radius <= settings.max_radius_px):
            continue
        fill = area / max(math.pi * radius * radius, 1.0)
        if robust_circularity < settings.circularity or fill < 0.58:
            continue
        circle_mask = np.zeros(binary.shape, np.uint8)
        cv2.circle(
            circle_mask, (round(x), round(y)), max(1, round(radius * 0.8)), 255, -1
        )
        pixels = cv2.countNonZero(circle_mask)
        red_fraction = cv2.countNonZero(cv2.bitwise_and(red, circle_mask)) / max(
            pixels, 1
        )
        if settings.mode == "red_circle" and red_fraction < 0.45:
            continue
        score = min(1.0, 0.6 * robust_circularity + 0.4 * fill)
        detections.append(CircleDetection(x, y, radius, score, red_fraction))
    detections.sort(key=lambda d: (-d.score, d.y, d.x))
    annotated = annotate_frame(frame, detections)
    return detections, annotated, binary


def detect_squares(
    frame: np.ndarray, settings: VisionSettings
) -> tuple[list[CircleDetection], np.ndarray, np.ndarray]:
    """Detect red rotated squares, rejecting circles and ambiguous outlines. / 检测旋转的红色正方形，拒绝圆形与不明确轮廓。"""
    if frame is None or frame.size == 0:  # Validate the image before processing. / 处理前检查图像。
        raise ValueError("Empty frame")
    blur = cv2.GaussianBlur(frame, (_odd(settings.blur_size), _odd(settings.blur_size)), 0)  # Reduce isolated image noise. / 减小图像噪声。
    binary = red_mask(blur, settings)  # Reuse the existing red HSV controls. / 沿用现有红色 HSV 控件。
    binary = cv2.morphologyEx(binary, cv2.MORPH_CLOSE, np.ones((5, 5), np.uint8))  # Bridge small glare gaps. / 连接小反光缺口。
    contours, _ = cv2.findContours(binary, cv2.RETR_EXTERNAL, cv2.CHAIN_APPROX_SIMPLE)  # Ignore interior glare holes. / 不把内部反光孔洞当作新物块。
    detections = []  # Collect only accepted squares. / 只收集通过判断的正方形。
    for contour in contours:  # Inspect each disconnected red object. / 逐个检查独立红色区域。
        area = float(cv2.contourArea(contour))  # Region area, in square pixels. / 区域面积，单位平方像素。
        if area < settings.min_area_px:  # Reject tiny specks. / 排除小噪点。
            continue
        bx, by, bw, bh = cv2.boundingRect(contour)  # Check whether the object is clipped by the picture edge. / 检查物块是否被画面边缘截断。
        if bx <= 0 or by <= 0 or bx+bw >= frame.shape[1] or by+bh >= frame.shape[0]:
            continue  # Do not invent an unseen corner. / 不猜测看不到的角。
        hull = cv2.convexHull(contour)  # Tolerate modest edge notches caused by glare. / 容忍反光造成的小凹口。
        hull_area = float(cv2.contourArea(hull))  # Convex envelope area. / 凸包面积。
        perimeter = cv2.arcLength(hull, True)  # Closed envelope perimeter. / 闭合凸包周长。
        polygon = cv2.approxPolyDP(hull, 0.025 * perimeter, True)  # A square must have four dominant corners. / 正方形需要四个主要角。
        rect = cv2.minAreaRect(hull)  # Rotation-independent box and center. / 与旋转角度无关的包围框和中心。
        (x, y), (w, h), _ = rect
        if min(w, h) <= 0 or len(polygon) != 4:  # Reject degenerate shapes and circles. / 拒绝退化形状与圆形。
            continue
        aspect = min(w, h) / max(w, h)  # Equal sides indicate a square rather than an elongated rectangle. / 用边长比例排除长方形。
        solidity = area / max(hull_area, 1.0)  # Reject strongly concave or merged objects. / 排除明显凹陷或粘连物块。
        fill = hull_area / (w*h)  # Reject skewed four-sided outlines that do not fill their box. / 排除不能填满包围框的倾斜四边形。
        radius = min(w, h) / 2  # For a square, the existing size limits mean half-side length. / 正方形沿用尺寸范围，含义为半边长。
        if aspect < 0.78 or solidity < 0.78 or fill < 0.90 or area/(w*h) < 0.72:
            continue  # Fixed geometry checks need no extra student sliders. / 固定几何检查，不增加学生调节参数。
        if not settings.min_radius_px <= radius <= settings.max_radius_px:
            continue  # Honor the selected pixel-size limits. / 遵守所选像素尺寸范围。
        score = min(1.0, (aspect+solidity+fill)/3)  # Geometry ranking, not a calibrated probability. / 几何排序分数，不是概率。
        corners = tuple(tuple(float(v) for v in point) for point in cv2.boxPoints(rect))  # Keep the actual rotated box for display. / 保留真实旋转包围框用于显示。
        detections.append(CircleDetection(x,y,radius,score,area/max(hull_area,1.0),"square",corners))  # Same center interface used by mapping and suction. / 与坐标映射和吸取共用中心接口。
    detections.sort(key=lambda d: (-d.score,d.y,d.x))  # Stable ranking for one-at-a-time suction. / 稳定排序，供逐个吸取。
    return detections, annotate_frame(frame,detections), binary  # Return results, preview and mask. / 返回结果、预览及掩膜。


def detect_targets(frame: np.ndarray, settings: VisionSettings):
    """Dispatch the selected shape for preview, calibration and suction. / 为预览、标定与吸取统一分发选定形状。"""
    if settings.mode == "red_square":  # Squares never pass through circle splitting. / 正方形不经过圆块分离逻辑。
        return detect_squares(frame, settings)
    if settings.mode in {"red_circle", "any_circle"}:  # Retain the existing circle modes. / 保留已有圆形模式。
        return detect_circles(frame, settings)
    raise ValueError("Unknown target shape / 未知目标形状")  # Reject unexpected modes instead of changing targets. / 遇到未知模式停止，不擅自更换目标。


def auto_tune_red(
    frame: np.ndarray, settings: VisionSettings
) -> tuple[VisionSettings, int]:
    """Fit red HSV using the selected shape. / 使用所选形状拟合红色 HSV。

    Size limits are user measurements and never change. No plausible targets
    means no settings change, rather than relaxing thresholds indefinitely.
    """
    candidates = []
    for saturation, value, hue_width, circularity in (
        (
            settings.red_sat_min,
            settings.red_val_min,
            settings.red_hue_width,
            settings.circularity,
        ),
        (35, 35, 20, 0.86),
        (20, 20, 25, 0.80),
    ):
        profile = replace(
            settings,
            mode="red_square" if settings.mode == "red_square" else "red_circle",  # Fit only the selected shape. / 只针对所选形状拟合。
            red_sat_min=saturation,
            red_val_min=value,
            red_hue_center=0,
            red_hue_width=hue_width,
            circularity=circularity,
        )
        detections, _, _ = detect_targets(frame, profile)
        if detections:
            candidates.append(
                (float(np.mean([d.score for d in detections])), profile, detections)
            )
    if not candidates:
        raise ValueError(
            "没有找到可信的所选红色物块，保留原参数。请检查目标形状和尺寸范围。"
        )
    # Prefer recovering all geometry-validated targets, including a pale block
    # beside a saturated one. Mean score alone favors the bright subset.
    _, profile, detections = max(candidates, key=lambda item: (len(item[2]), item[0]))
    hsv = cv2.cvtColor(frame, cv2.COLOR_BGR2HSV)
    sample_mask = np.zeros(frame.shape[:2], np.uint8)
    for d in detections:
        cv2.circle(
            sample_mask, (round(d.x), round(d.y)), round(d.radius * 0.65), 255, -1
        )
    pixels = hsv[sample_mask > 0]
    signed_hues = (pixels[:, 0].astype(np.int16) + 90) % 180 - 90
    valid = (np.abs(signed_hues) <= 25) & (pixels[:, 1] >= 20) & (pixels[:, 2] >= 20)
    pixels, signed_hues = pixels[valid], signed_hues[valid]
    if len(pixels) < 100:
        raise ValueError("红色样本不足，保留原参数。")
    center = int(np.clip(np.median(signed_hues), -18, 18))
    fitted = replace(
        profile,
        red_hue_center=center,
        red_hue_width=int(
            np.clip(np.percentile(np.abs(signed_hues - center), 95) + 5, 8, 25)
        ),
        red_sat_min=int(np.clip(np.percentile(pixels[:, 1], 10) * 0.65, 20, 180)),
        red_val_min=int(np.clip(np.percentile(pixels[:, 2], 10) * 0.55, 20, 180)),
    )
    verified, _, _ = detect_targets(frame, fitted)
    # Never publish a profile that loses the candidates it was fitted to.
    if len(verified) < len(detections):
        fitted = profile
        verified = detections
    return fitted, len(verified)


class AutoTuneThread(QThread):
    result_ready = Signal(object, int)
    tuning_error = Signal(str)

    def __init__(self, frame: np.ndarray, settings: VisionSettings, parent=None):
        super().__init__(parent)
        self.frame = frame.copy()
        self.settings = replace(settings)

    def run(self) -> None:
        try:
            profile, count = auto_tune_red(self.frame, self.settings)
            self.result_ready.emit(profile, count)
        except (ValueError, cv2.error) as exc:
            self.tuning_error.emit(str(exc))


def annotate_frame(frame: np.ndarray, detections: list[CircleDetection]) -> np.ndarray:
    output = frame.copy()
    for index, item in enumerate(detections, start=1):
        center = (round(item.x), round(item.y))
        if item.shape == "square" and item.corners:  # Draw a rotated square rather than a circle around it. / 正方形画旋转方框，不画圆圈。
            cv2.polylines(output, [np.rint(item.corners).astype(np.int32)], True, (55,230,120), 2, cv2.LINE_AA)
        else:  # Preserve the circle preview. / 保留圆形预览。
            cv2.circle(output, center, round(item.radius), (55, 230, 120), 2, cv2.LINE_AA)
        cv2.drawMarker(output, center, (255, 210, 40), cv2.MARKER_CROSS, 14, 2)
        cv2.putText(
            output,
            f"{index} {item.shape}",  # Identify both object order and selected geometry. / 显示编号与形状。
            (center[0] + round(item.radius) + 4, center[1]),
            cv2.FONT_HERSHEY_SIMPLEX,
            0.55,
            (55, 230, 120),
            2,
            cv2.LINE_AA,
        )
    return output


def synthetic_scene(width: int = 960, height: int = 540) -> np.ndarray:
    """Generate a live-looking scene for safe UI and vision testing."""
    canvas = np.full((height, width, 3), (55, 62, 67), np.uint8)
    cv2.rectangle(canvas, (35, 35), (width - 35, height - 35), (218, 218, 212), -1)
    # Keep simulator targets inside the production default radius range so the
    # out-of-box detector demonstrates exactly the settings shown in the UI.
    for x, y, radius in ((250, 180, 58), (500, 335, 54), (720, 190, 64)):
        cv2.circle(canvas, (x, y), radius, (38, 40, 205), -1, cv2.LINE_AA)
        cv2.circle(canvas, (x - 8, y - 8), max(4, radius // 5), (90, 100, 245), -1)
    square_center = (round(width * 0.80), round(height * 0.74))  # Add a square so both choices work in simulation. / 加入正方形，让两种选择都能在模拟中观察。
    cv2.rectangle(canvas, (square_center[0]-58,square_center[1]-58), (square_center[0]+58,square_center[1]+58), (38,40,205), -1)
    cv2.putText(
        canvas,
        "SIMULATION CAMERA",
        (50, height - 52),
        cv2.FONT_HERSHEY_SIMPLEX,
        0.72,
        (70, 70, 70),
        2,
        cv2.LINE_AA,
    )
    return canvas


def camera_backend() -> int:
    system = platform.system()
    if system == "Windows":
        return cv2.CAP_DSHOW
    if system == "Darwin":
        return cv2.CAP_AVFOUNDATION
    return cv2.CAP_ANY


def discover_cameras(max_index: int = 8) -> list[tuple[int, str]]:
    cameras: list[tuple[int, str]] = []
    backend = camera_backend()
    for index in range(max_index):
        cap = cv2.VideoCapture(index, backend)
        try:
            if cap.isOpened():
                ok, _ = cap.read()
                if ok:
                    cameras.append((index, f"摄像头 {index}"))
        finally:
            cap.release()
    return cameras


class CameraThread(QThread):
    frame_ready = Signal(object)
    camera_error = Signal(str)

    def __init__(
        self,
        index: int,
        width: int,
        height: int,
        simulation: bool = False,
        parent=None,
    ) -> None:
        super().__init__(parent)
        self.index = int(index)
        self.width = int(width)
        self.height = int(height)
        self.simulation = simulation
        self._running = True

    def stop(self) -> None:
        self._running = False
        self.wait(1500)

    def run(self) -> None:
        if self.simulation:
            frame = synthetic_scene(self.width, self.height)
            while self._running:
                self.frame_ready.emit(frame.copy())
                self.msleep(66)
            return
        cap = cv2.VideoCapture(self.index, camera_backend())
        if not cap.isOpened():
            self.camera_error.emit(f"无法打开摄像头 {self.index}")
            return
        cap.set(cv2.CAP_PROP_FRAME_WIDTH, self.width)
        cap.set(cv2.CAP_PROP_FRAME_HEIGHT, self.height)
        cap.set(cv2.CAP_PROP_BUFFERSIZE, 1)
        failures = 0
        try:
            while self._running:
                ok, frame = cap.read()
                if ok:
                    failures = 0
                    self.frame_ready.emit(frame)
                else:
                    failures += 1
                    if failures > 20:
                        self.camera_error.emit("摄像头连续读取失败")
                        break
                self.msleep(10)
        finally:
            cap.release()
