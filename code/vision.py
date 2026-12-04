"""Camera preview and red shapes, without motion. / 相机预览与红色形状识别，不控制运动。"""
import cv2  # Image processing and windows. / 图像处理与窗口。
import numpy as np  # Image arrays. / 图像数组。
from common import DATA, settings, save_settings, save_image, tr, shortcut_key  # Shared settings. / 共用设置。
from camera import open_selected, choose  # Selected camera, not always camera 0. / 所选相机，不默认零号。
from intrinsics import correct  # Uses raw images by default. / 默认使用原图。
from red_shapes import detect  # Shared with robot integration. / 与机器人联调共用识别函数。


def color_targets(frame, cfg):
    """Return red circles/squares and their mask. / 返回红色圆形、正方形及掩膜。"""
    return detect(frame, cfg)  # Return the same detections to preview and robot control. / 向预览和机器人控制返回相同检测结果。


def template_target(frame, template, threshold=0.18):
    """Match one textured patch, without rotation compensation. / 匹配有纹理的模板，不补偿旋转。"""
    h, w = template.shape[:2]  # Template dimensions. / 模板尺寸。
    if h > frame.shape[0] or w > frame.shape[1] or min(h, w) < 4 or np.std(template) < 2:  # Exclude unusable patches. / 排除不可用模板。
        raise ValueError("Choose a textured patch inside the image. / 请在图内选择有纹理的区域。")
    result = cv2.matchTemplate(frame, template, cv2.TM_SQDIFF_NORMED)  # Smaller difference is better. / 差异越小越相近。
    error, _, location = cv2.minMaxLoc(result)[0:3]  # Best score and its position. / 最佳分数及位置。
    if error > threshold:  # Reject weak matches. / 排除不可靠匹配。
        return []  # No target. / 没有目标。
    x, y = location  # Top-left corner. / 左上角位置。
    return [{"u": x + w / 2, "v": y + h / 2, "box": [x, y, w, h]}]  # Center and box. / 中心与包围框。


def annotate(frame, targets):
    """Draw shape labels and pixel centers on a copy. / 在副本上标注形状及像素中心。"""
    view = frame.copy()  # Preserve the input image. / 保留原输入图。
    for t in targets:  # Draw each accepted target. / 标出每个通过的目标。
        x, y, w, h = t["box"]  # Display box. / 显示用包围框。
        cv2.rectangle(view, (x, y), (x + w, y + h), (0, 180, 0), 2)  # Green outline. / 绿色边框。
        cv2.circle(view, (round(t["u"]), round(t["v"])), 4, (255, 80, 0), -1)  # Center marker. / 中心标记。
        label = f"{t.get('shape', 'target')} ({t['u']:.0f}, {t['v']:.0f})"  # Names translated in the tutorial. / 名称在教程中有翻译。
        cv2.putText(view, label, (x, max(22, y - 8)), cv2.FONT_HERSHEY_SIMPLEX, 0.65, (0, 110, 0), 2)  # Add label. / 添加标签。
    return view  # Return annotated copy. / 返回标注副本。


def make_sliders(cfg):
    """Create two red-filter controls. / 创建两个红色筛选控件。"""
    cv2.namedWindow("Red settings")  # Separate control window. / 独立参数窗口。
    cv2.createTrackbar("Red tolerance", "Red settings", cfg.get("red_hue_width", 12), 22, lambda value: None)  # Hue range. / 色相范围。
    cv2.setTrackbarMin("Red tolerance", "Red settings", 4)  # Stay near red. / 保持在红色附近。
    cv2.createTrackbar("Min saturation", "Red settings", cfg.get("red_s_min", 55), 180, lambda value: None)  # Color strength. / 颜色浓淡门槛。
    cv2.setTrackbarMin("Min saturation", "Red settings", 20)  # Exclude neutral grey. / 避免选入灰色。


def preview(mode):
    """Run the camera lesson; S saves, Q returns. / 运行相机实验；S 保存，Q 返回。"""
    cfg = settings()  # Load saved choices. / 读取已保存的选择。
    cap = open_selected(cfg)  # Open the selected device. / 打开所选设备。
    cfg = settings()  # Camera selection may have updated settings. / 相机选择可能更新了设置。
    template = None  # Separate later template exercise. / 独立的后续模板实验。
    if mode == "template" and (DATA / "template.png").exists():  # Restore an existing patch. / 恢复已有模板。
        template = cv2.imdecode(np.fromfile(str(DATA / "template.png"), dtype=np.uint8), 1)  # Chinese paths supported. / 支持中文路径。
    if mode == "tune":  # Controls only in tuning mode. / 仅调参模式显示控件。
        make_sliders(cfg)  # Two controls, not six. / 两个控件，而非六个。
    print(tr("点击图像窗口：C 换相机，S 保存，Q 返回。", "Click the image: C camera, S save, Q return."))
    try:  # Release devices on normal exit or error. / 正常或异常退出都释放设备。
        while True:  # Continuous camera frames. / 连续相机画面。
            ok, raw = cap.read()  # Read one frame. / 读取一帧。
            if not ok:  # Acquisition failure is not an empty scene. / 取图失败不是空场景。
                raise RuntimeError("No camera frame; ask the instructor. / 无相机画面，请找老师。")
            frame = correct(raw, cfg)  # Raw classroom images by default. / 课堂默认原始图像。
            targets, mask = [], None  # Clear previous results. / 清除上一帧结果。
            if mode == "tune":  # Read both sliders. / 读取两个滑块。
                cfg["red_hue_width"] = cv2.getTrackbarPos("Red tolerance", "Red settings")  # Hue tolerance. / 色相容差。
                cfg["red_s_min"] = cv2.getTrackbarPos("Min saturation", "Red settings")  # Saturation floor. / 饱和度下限。
            if mode in ("color", "tune"):  # Same algorithm in both modes. / 两种模式共用同一算法。
                targets, mask = color_targets(frame, cfg)  # Detect shapes and centers. / 识别形状及中心。
                cv2.imshow("Mask - white is selected", mask)  # White selected, black rejected. / 白色选中，黑色排除。
            if mode == "template" and template is not None:  # Only template mode uses the crop. / 仅模板模式使用框选区域。
                targets = template_target(frame, template)  # Compare appearance. / 比较外观。
            view = annotate(frame, targets)  # Draw current results. / 绘制当前结果。
            hint = "C camera | S save | Q return" + (" | T template" if mode == "template" else "")  # Relevant keys only. / 只列相关快捷键。
            cv2.putText(view, hint, (10, 30), cv2.FONT_HERSHEY_SIMPLEX, 0.6, (0, 100, 0), 2)  # Visible help. / 显示提示。
            cv2.imshow("Vision exercise", view)  # Show result. / 显示结果。
            key = shortcut_key(cv2.waitKey(30))  # Case-insensitive shortcuts. / 快捷键不区分大小写。
            if key == ord("q"):  # Return to menu. / 返回菜单。
                break  # End loop. / 结束循环。
            if key == ord("c"):  # Switch after releasing old camera. / 释放旧相机后切换。
                cap.release()  # Avoid device contention. / 避免占用冲突。
                cv2.destroyAllWindows()  # Close old windows. / 关闭旧窗口。
                cfg = choose(cfg)  # Select by actual view. / 根据实际画面选择。
                cap = open_selected(cfg)  # Open new device. / 打开新设备。
                template = None  # Old crop may not match. / 旧模板可能不匹配。
                if mode == "tune":  # Restore controls. / 恢复控件。
                    make_sliders(cfg)  # Keep chosen red settings. / 保留红色设置。
                continue  # Do not save the previous camera's frame. / 不保存旧相机画面。
            if key == ord("s"):  # Save settings and matching evidence. / 保存设置和对应画面。
                save_settings(cfg)  # Reused by menu 5. / 菜单5会沿用。
                save_image(DATA / "frame.png", frame)  # Unannotated input. / 未标注输入图。
                save_image(DATA / "detection.png", annotate(frame, targets))  # Detection result. / 识别结果。
                if mask is not None:  # Mask exists in color modes. / 颜色模式才有掩膜。
                    save_image(DATA / "mask.png", mask)  # Same-frame mask. / 同一帧掩膜。
                print(tr("已保存到 Programs/data；下次保存会覆盖，请先复制要保留的图片。", "Saved to Programs/data; copy images elsewhere before another save."))
            if key == ord("t") and mode == "template":  # No template controls in color lessons. / 颜色实验不使用模板控件。
                x, y, w, h = map(int, cv2.selectROI("Crop template", frame, False))  # Drag box, Enter accepts. / 拖框后回车确认。
                cv2.destroyWindow("Crop template")  # Close temporary window. / 关闭临时窗口。
                if min(w, h) >= 4:  # Ignore cancelled selections. / 忽略取消的选择。
                    template = frame[y:y + h, x:x + w].copy()  # Isolate patch. / 提取模板。
                    save_image(DATA / "template.png", template)  # Save for reuse. / 保存以便复用。
    finally:  # Always release resources. / 总是释放资源。
        cap.release()  # Free camera. / 释放相机。
        cv2.destroyAllWindows()  # Close windows. / 关闭窗口。


def click(frame):
    """Select the same stationary marker during sampling. / 采样时选择同一个静止标记。"""
    point = []  # Empty until clicked. / 点击前为空。
    name = "Click target | Enter accepts | Esc cancels"  # Confirm/cancel instructions. / 确认和取消提示。

    def callback(event, x, y, flags, param):
        """Remember and show a left-click. / 记录并显示鼠标左键位置。"""
        if event == cv2.EVENT_LBUTTONDOWN:  # Ignore movement and other buttons. / 忽略移动和其他按键。
            point[:] = [x, y]  # Replace selection. / 替换选择。
            view = frame.copy()  # Preserve original. / 保留原图。
            cv2.circle(view, (x, y), 6, (0, 0, 255), 2)  # Show selected pixel. / 显示所选像素。
            cv2.imshow(name, view)  # Review before confirming. / 确认前检查。

    cv2.imshow(name, frame)  # Display still frame. / 显示静止帧。
    cv2.setMouseCallback(name, callback)  # Connect mouse events. / 接收鼠标事件。
    try:  # Clean up even on cancellation. / 取消时也清理。
        while True:  # Wait for confirmation. / 等待确认。
            key = shortcut_key(cv2.waitKey(30))  # Read keyboard. / 读取键盘。
            if key == 27:  # Esc cancels. / Esc 取消。
                raise ValueError("Cancelled / 已取消")
            if key in (10, 13) and point:  # Enter after a click. / 点击后回车确认。
                return point  # Return pixel pair. / 返回像素坐标。
    finally:  # Always close selection window. / 总是关闭选择窗口。
        cv2.destroyWindow(name)  # Preserve other windows. / 不影响其他窗口。
