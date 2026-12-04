"""Find red circles and squares, without controlling hardware. / 识别红色圆形与正方形，不控制硬件。"""

import cv2  # Image conversion, masks and contours. / 图像转换、掩膜与轮廓工具。
import numpy as np  # Numerical arrays for images and geometry. / 图像与几何计算所需的数组。


def red_mask(frame, cfg):
    """Select red pixels; return a black/white mask. / 选出红色像素，返回黑白掩膜。"""
    width = int(np.clip(cfg.get("red_hue_width", 12), 4, 22))  # Tolerance around red. / 红色两侧的容差。
    saturation = int(np.clip(cfg.get("red_s_min", 55), 20, 180))  # Reject pale background. / 排除颜色很淡的背景。
    hsv = cv2.cvtColor(frame, cv2.COLOR_BGR2HSV)  # Separate hue, saturation and brightness. / 分离色相、饱和度和亮度。
    low_red = cv2.inRange(hsv, (0, saturation, 35), (width, 255, 255))  # Red near hue zero. / 色相零附近的红色。
    high_red = cv2.inRange(hsv, (180 - width, saturation, 35), (179, 255, 255))  # Red wraps around hue's endpoint. / 红色还跨越色相范围的另一端。
    mask = cv2.bitwise_or(low_red, high_red)  # Keep pixels from either red range. / 合并两个红色范围。
    kernel = np.ones((5, 5), np.uint8)  # A small neighborhood, not a student tuning parameter. / 固定的小邻域，无需学生调整。
    mask = cv2.morphologyEx(mask, cv2.MORPH_CLOSE, kernel)  # Bridge small gaps caused by glare. / 连接反光造成的小缺口。
    mask = cv2.morphologyEx(mask, cv2.MORPH_OPEN, np.ones((3, 3), np.uint8))  # Remove tiny noise specks. / 去掉细小噪点。
    return mask  # White means selected; black means rejected. / 白色表示选中，黑色表示排除。


def classify(contour):
    """Return circle/square or None for an uncertain shape. / 返回圆形、正方形，或拒绝不确定形状。"""
    area = cv2.contourArea(contour)  # Measure the enclosed region in square pixels. / 测量轮廓包围的像素面积。
    perimeter = cv2.arcLength(contour, True)  # Measure the closed boundary length. / 测量闭合边界长度。
    if perimeter <= 0 or area <= 0:  # Exclude degenerate regions before dividing. / 先排除零面积和零周长。
        return None  # No usable shape. / 没有可用形状。
    hull = cv2.convexHull(contour)  # The convex outline spans small edge notches. / 凸包跨过边缘的小凹口。
    hull_area = cv2.contourArea(hull)  # Compare actual area with its convex envelope. / 用凸包面积衡量凹陷程度。
    (_, _), (w, h), _ = cv2.minAreaRect(hull)  # Rotated box handles a turned square. / 旋转包围框允许正方形转动。
    if min(w, h) <= 0 or min(w, h) / max(w, h) < 0.78:  # Reject long thin objects. / 排除细长物体。
        return None  # Not one of the two classroom shapes. / 不属于本课的两类形状。
    if area / max(hull_area, 1) < 0.78:  # Allow modest glare gaps but reject strongly concave silhouettes. / 容忍一定反光缺口，但排除明显凹陷的轮廓。
        return None  # Do not force a classification. / 不强行归类。
    polygon = cv2.approxPolyDP(hull, 0.025 * cv2.arcLength(hull, True), True)  # Simplify the boundary. / 将边界简化为少量顶点。
    fill = area / (w * h)  # Squares fill their box; circles leave corner gaps. / 方形较满，圆形在包围框四角留空。
    circularity = 4 * np.pi * hull_area / cv2.arcLength(hull, True) ** 2  # Envelope roundness avoids pixel-edge noise; a circle scores one. / 凸包圆度减小像素边缘噪声；理想圆形得分为一。
    if len(polygon) == 4 and fill >= 0.72 and hull_area / (w * h) >= 0.90:  # Four corners; tolerate glare without accepting a diamond-shaped parallelogram. / 四个角并容忍反光，同时排除明显倾斜的平行四边形。
        return "square"  # Shape label, not a learned object category. / 这是几何形状标签，不是模型学习的物体类别。
    if len(polygon) >= 7 and circularity >= 0.90 and 0.66 <= fill <= 0.88:  # Require roundness as well as red color. / 同时要求红色和近似圆形。
        return "circle"  # Only return the supported label. / 只返回支持的类别。
    return None  # Triangles and ambiguous outlines are ignored. / 忽略三角形及不确定轮廓。


def detect(frame, cfg):
    """Return red targets with pixel centers and their mask. / 返回红色目标、像素中心及掩膜。"""
    mask = red_mask(frame, cfg)  # First decide which pixels are red. / 先决定哪些像素属于红色。
    contours, _ = cv2.findContours(mask, cv2.RETR_EXTERNAL, cv2.CHAIN_APPROX_SIMPLE)  # Follow outer boundaries, ignoring glare holes. / 提取外边界，不把反光孔洞当作新目标。
    image_area = frame.shape[0] * frame.shape[1]  # Adapt size filtering to frame resolution. / 根据画面分辨率适配面积筛选。
    minimum = max(100, image_area * 0.0007)  # Ignore tiny specks without an extra slider. / 自动排除小噪点，不增加滑块。
    targets = []  # Collect only accepted circles and squares. / 只收集通过筛选的圆形与正方形。
    for contour in contours:  # Examine each disconnected red region. / 逐一检查独立红色区域。
        area = cv2.contourArea(contour)  # Area of this region. / 当前区域的面积。
        if not minimum <= area <= image_area * 0.40:  # Exclude tiny noise and frame-filling backgrounds. / 排除小噪点及占据大部分画面的背景。
            continue  # Try the next region. / 继续检查下一块。
        shape = classify(contour)  # Decide between circle, square and rejection. / 判断为圆形、正方形或拒绝。
        if shape is None:  # Unsupported or ambiguous outline. / 不支持或无法确定的形状。
            continue  # Leave it unlabelled. / 不给它贴标签。
        moments = cv2.moments(cv2.convexHull(contour))  # Use the outer envelope so small glare gaps shift the center less. / 用外轮廓凸包计算中心，减小反光缺口造成的偏移。
        u = moments["m10"] / moments["m00"]  # Horizontal coordinate, increasing to the right. / 水平像素坐标，向右增大。
        v = moments["m01"] / moments["m00"]  # Vertical coordinate, increasing downward. / 竖直像素坐标，向下增大。
        targets.append({"shape": shape, "u": u, "v": v, "area": area, "box": list(cv2.boundingRect(contour))})  # Keep geometry for display and later mapping. / 保存显示及后续坐标转换所需的信息。
    return sorted(targets, key=lambda target: target["u"]), mask  # Stable left-to-right display; not a robot execution order. / 按从左到右显示，不代表机械臂执行顺序。
