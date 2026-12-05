"""识别三张 A4 区域标记，只依赖颜色。

Detect the three A4 zone markers by colour alone.

三个标记的色相差别很大（实测：未分类≈0、可回收≈71、不可回收≈108），
所以不需要模型，也不受光照强弱影响，只要不把纸放在彩色桌布上。
The three markers differ strongly in hue, so colour is more reliable than a model here.
"""

from __future__ import annotations

import cv2
import numpy as np

UNCLASSIFIED = "unclassified"
RECYCLABLE = "recyclable"
NON_RECYCLABLE = "non_recyclable"

ZONE_NAMES: dict[str, str] = {
    UNCLASSIFIED: "未分类",
    RECYCLABLE: "可回收",
    NON_RECYCLABLE: "不可回收",
}

# OpenCV 的 putText 只支持 ASCII，中文会画成问号，所以画面标注固定用英文。
# cv2.putText only renders ASCII; Chinese would come out as question marks.
DRAW_LABELS: dict[str, str] = {
    UNCLASSIFIED: "UNCLASSIFIED",
    RECYCLABLE: "RECYCLABLE",
    NON_RECYCLABLE: "NON-RECYCLABLE",
}

# OpenCV 的色相范围是 0–179；红色跨越 0 两端，所以要两段。
# OpenCV hue runs 0-179; red wraps around zero, hence two ranges.
HUE_RANGES: dict[str, list[tuple[int, int]]] = {
    UNCLASSIFIED: [(0, 12), (165, 179)],
    RECYCLABLE: [(45, 90)],
    NON_RECYCLABLE: [(95, 135)],
}

MIN_SATURATION = 90  # 白纸上的印刷色饱和度很高，灰色和浅色会被排除。 / Printed marks are strongly saturated.
MIN_VALUE = 40
MAX_AREA_RATIO = 0.90  # 几乎铺满画面的是桌布/背景。近距离拍摄时标记本身可达 0.82。 / Only near-full frames are background.
# 红色标记是空心圆角框，填充率很低（实测 0.07）；机械臂本身是红色的实心块（通常在 0.6 以上）。
# The red marker is a hollow outline (measured fill 0.07); a red robot arm is solid.
RED_MAX_FILL = 0.40


def _mask(frame: np.ndarray, ranges: list[tuple[int, int]]) -> np.ndarray:
    hsv = cv2.cvtColor(frame, cv2.COLOR_BGR2HSV)
    mask = np.zeros(hsv.shape[:2], np.uint8)
    for low, high in ranges:
        mask |= cv2.inRange(
            hsv,
            np.array([low, MIN_SATURATION, MIN_VALUE], np.uint8),
            np.array([high, 255, 255], np.uint8),
        )
    kernel = np.ones((5, 5), np.uint8)
    mask = cv2.morphologyEx(mask, cv2.MORPH_CLOSE, kernel)  # 连接虚线/反光断开处。 / Bridge glare gaps.
    return cv2.morphologyEx(mask, cv2.MORPH_OPEN, np.ones((3, 3), np.uint8))


def _on_white_paper(hsv: np.ndarray, box: list[int], pad_ratio: float = 0.10) -> bool:
    """True when the box sits on white paper, not on a coloured table.

    标记印在 A4 白纸上，所以框外一圈应该是低饱和、高亮度的白色；
    彩色桌布或深色桌面会在这一步被排除。
    """
    x, y, w, h = box
    height, width = hsv.shape[:2]
    pad = max(5, int(min(w, h) * pad_ratio))
    x0, y0 = max(0, x - pad), max(0, y - pad)
    x1, y1 = min(width, x + w + pad), min(height, y + h + pad)
    patch = hsv[y0:y1, x0:x1]
    if patch.size == 0:
        return False
    ring = np.ones(patch.shape[:2], bool)
    ring[max(0, y - y0) : max(0, y - y0 + h), max(0, x - x0) : max(0, x - x0 + w)] = False
    if ring.sum() < 40:  # 贴边或太小，无法判断。 / Too close to the edge to judge.
        return True
    sat = patch[:, :, 1][ring]
    val = patch[:, :, 2][ring]
    white_share = float(np.mean((sat < 80) & (val > 110)))
    return white_share >= 0.55


def detect(frame: np.ndarray, min_side_ratio: float = 0.12) -> dict[str, dict]:
    """Return one entry per visible marker: centre, box and filled area.

    返回画面中可见的标记；同名颜色只取最大的一块，避免误把物块当成标记。
    Only the largest blob per colour is kept, so a coloured object cannot win over the marker.
    """
    height, width = frame.shape[:2]
    shortest = min(height, width)
    frame_area = float(height * width)
    hsv = cv2.cvtColor(frame, cv2.COLOR_BGR2HSV)
    found: dict[str, dict] = {}
    for name, ranges in HUE_RANGES.items():
        mask = _mask(frame, ranges)
        # RETR_LIST 而不是 RETR_EXTERNAL：彩色桌布把白纸整个包住时，
        # 白纸上的标记属于「洞的内部」，用 EXTERNAL 会整块漏掉。
        # RETR_LIST keeps markers that sit inside a hole of a coloured table.
        contours, _ = cv2.findContours(mask, cv2.RETR_LIST, cv2.CHAIN_APPROX_SIMPLE)
        best = None
        for contour in contours:
            x, y, w, h = cv2.boundingRect(contour)
            if min(w, h) < shortest * min_side_ratio:
                continue  # 太小，不可能是整张 A4 标记。 / Too small to be the A4 marker.
            if w * h > frame_area * MAX_AREA_RATIO:
                continue  # 桌布、背景或铺满画面的色块。 / Tablecloth or background.
            area = int(cv2.countNonZero(mask[y : y + h, x : x + w]))
            fill = area / float(max(w * h, 1))
            if name == UNCLASSIFIED and fill > RED_MAX_FILL:
                continue  # 实心红块（例如红色机械臂）不是空心标记。 / A solid red blob is not the hollow marker.
            if not _on_white_paper(hsv, [x, y, w, h]):
                continue  # 不在白纸上，说明是桌面或物体。 / Not on white paper.
            if best is None or area > best["area"]:
                best = {
                    "u": x + w / 2.0,
                    "v": y + h / 2.0,
                    "box": [int(x), int(y), int(w), int(h)],
                    "area": area,
                    "fill": fill,
                }
        if best is not None:
            found[name] = best
    return found


def annotate(frame: np.ndarray, markers: dict[str, dict]) -> np.ndarray:
    """Draw the recognised zones for the live preview. / 在预览画面上框出已识别的区域。"""
    view = frame.copy()
    colours = {
        UNCLASSIFIED: (60, 60, 230),
        RECYCLABLE: (60, 170, 60),
        NON_RECYCLABLE: (200, 110, 40),
    }
    for name, item in markers.items():
        x, y, w, h = item["box"]
        colour = colours.get(name, (200, 200, 200))
        cv2.rectangle(view, (x, y), (x + w, y + h), colour, 3)
        label = DRAW_LABELS.get(name, name)
        # 标签画在框内并加底色：画在框外会压到标记纸的图案，看起来像被裁掉。
        # Draw the caption inside the box with a filled background, so it cannot look clipped.
        size, base = cv2.getTextSize(label, cv2.FONT_HERSHEY_SIMPLEX, 0.7, 2)
        ty = y + size[1] + 12
        # 贴边的标记要把标签夹回画面内，否则文字会被裁掉。
        # Clamp the caption inside the frame so edge markers never lose their text.
        tx = min(x, view.shape[1] - size[0] - 16)
        tx = max(0, tx)
        cv2.rectangle(view, (tx, y), (tx + size[0] + 14, ty + 6), colour, -1)
        cv2.putText(
            view,
            label,
            (tx + 7, ty),
            cv2.FONT_HERSHEY_SIMPLEX,
            0.7,
            (255, 255, 255),
            2,
            cv2.LINE_AA,
        )
    return view
