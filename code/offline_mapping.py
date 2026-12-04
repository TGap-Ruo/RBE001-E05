"""A visible pixel-to-motion explanation using invented measurements. / 用虚构测量值图解像素到运动的过程。"""
from pathlib import Path  # Result paths. / 结果路径。
import cv2  # Draw the synthetic input. / 绘制合成输入。
import numpy as np  # Image and coordinate arrays. / 图像及坐标数组。
from common import DATA, save_image, write, open_local  # Save only into the demo folder. / 只写入演示目录。
from vision import color_targets, annotate  # Same red detector as the live lesson. / 与相机实验使用同一红色识别器。
import eye_hand  # Three-point coordinate mapping. / 三点坐标映射。
from motion import plan  # Compute a plan; never construct a Robot connection. / 只计算计划，不建立 Robot 连接。


def generate(folder=None):
    """Create images, a result record and a bilingual explanation. / 生成图片、结果记录和双语解释。"""
    folder = Path(folder) if folder else DATA / "demo"  # Isolate simulation from real settings. / 将模拟与真实设置隔离。
    folder.mkdir(parents=True, exist_ok=True)  # Create output directory if needed. / 按需建立输出目录。
    frame = np.full((480, 640, 3), 245, np.uint8)  # A synthetic white desk, not a camera photo. / 合成白色桌面，不是相机照片。
    cv2.circle(frame, (380, 260), 35, (0, 0, 190), -1)  # Exactly one red circle. / 只放一个红色圆形。
    samples = [[0, 205, 100, 320, 240], [20, 205, 100, 260, 240], [0, 225, 100, 320, 300]]  # Invented robot XYZ and image uv pairs. / 虚构的机器人 XYZ 与图像 uv 对应点。
    model = eye_hand.solve(samples, 0, [640, 480], "raw", "suction")  # Fit the same type of mapping used later. / 拟合后续会使用的同类映射。
    targets, mask = color_targets(frame, {})  # Detect with fixed red defaults, not the group's live settings. / 使用红色默认值，不读取本组实机设置。
    if len(targets) != 1:  # Refuse an ambiguous demo input. / 拒绝不明确的演示输入。
        raise ValueError("Demo needs one target / 演示需要一个目标")
    target = targets[0]  # The only detected object. / 唯一检测到的物体。
    xy = eye_hand.transform(model, target["u"], target["v"])  # Pixels become local robot millimetres. / 将像素转换为局部机器人毫米坐标。
    cfg = {"tool": "suction", "tool_verified": True, "pick_z": 0, "drop": [60, 205, 0], "limits": [-100, 180, 100, 300, -20, 180], "feed": 20}  # Invented plan-only values; never save as settings. / 仅用于计划的虚构参数，不保存成实机设置。
    steps = plan(cfg, model, xy, [0, 205, 100])  # Build actions without sending a byte to a serial port. / 生成动作，不向串口发送任何字节。
    view = annotate(frame, targets)  # Show the detected center. / 显示识别中心。
    cv2.drawMarker(view, (320, 240), (200, 80, 0), cv2.MARKER_CROSS, 20, 2)  # Reference pixel aligned to the tool in the example. / 演示中与工具对准的基准像素。
    cv2.putText(view, "reference (320,240)", (120, 218), cv2.FONT_HERSHEY_SIMPLEX, 0.5, (200, 80, 0), 1)  # Identify the cross. / 说明十字标记。
    save_image(folder / "detection.png", view)  # Annotated synthetic input. / 标注后的合成输入。
    save_image(folder / "mask.png", mask)  # Red-pixel selection. / 红色像素筛选结果。
    record = {"simulation": True, "physical_motion": False, "pixel": [target["u"], target["v"]], "target_xy": xy, "samples": samples, "model": model, "steps": steps}  # Transparent calculation record. / 清楚记录计算过程。
    write(folder / "result.json", record)  # Never overwrite eye_hand.json or settings.json. / 不覆盖真实映射和设置。
    from mapping_diagrams import page  # Shared illustrated content for HTML and PDF. / HTML 与 PDF 共用图解内容。
    (folder / "explanation.html").write_text(page(record), encoding="utf-8")  # Keep the page available for manual opening. / 保留页面供手动打开。
    return record  # Return data for automated tests. / 返回数据供自动测试。


def main():
    """Generate the explanation and open it locally. / 生成图解并在本地打开。"""
    generate()  # Pure offline calculation. / 纯离线计算。
    page = DATA / "demo/explanation.html"  # The illustrated explanation page. / 图解说明页面。
    print("Simulation only / 仅模拟:", page)  # Show where to reopen it. / 显示重新打开的位置。
    try:  # The page remains available if the default browser is unavailable. / 默认浏览器不可用时页面仍保留。
        open_local(page)  # Opens with the platform's own viewer; no upload. / 用系统自带程序打开，不上传。
    except OSError:  # Explain the manual alternative. / 给出手动打开方式。
        print("Open Programs/data/demo/explanation.html manually. / 请手动打开上述本地页面。")


if __name__ == "__main__":  # Avoid auto-opening when imported in tests. / 测试导入时不自动打开。
    main()  # Start the illustrated demonstration. / 开始图解演示。
