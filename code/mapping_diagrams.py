"""Shared vector diagrams for the local page and PDF. / 网页与 PDF 共用的矢量示意图。"""
from html import escape  # Escape labels before inserting them in SVG/HTML. / 插入 SVG/HTML 前转义文字。


def text(x, y, value, color="#203747", size=16):
    """Place one readable SVG label. / 放置一行清晰的 SVG 标签。"""
    return f'<text x="{x}" y="{y}" fill="{color}" font-size="{size}" font-family="YaHei,Microsoft YaHei,Arial">{escape(str(value))}</text>'


def arrow(x1, y1, x2, y2, color="#087b88"):
    """Draw a line with an arrowhead without external assets. / 绘制带箭头线段，无需外部素材。"""
    from math import atan2, cos, sin  # Compute arrowhead direction. / 计算箭头朝向。
    angle = atan2(y2-y1, x2-x1)  # Orient the head along the line. / 箭头沿线段朝向。
    points = [(x2, y2)] + [(x2-9*cos(angle+d), y2-9*sin(angle+d)) for d in (-0.5, 0.5)]  # Two side corners. / 箭头的两个侧角。
    polygon = " ".join(f"{x:.1f},{y:.1f}" for x, y in points)  # SVG point list. / SVG 坐标列表。
    return f'<path d="M{x1},{y1} L{x2},{y2}" stroke="{color}" stroke-width="3" fill="none"/><polygon points="{polygon}" fill="{color}"/>'


def cross(x, y):
    """Mark the tool-aligned reference pixel in blue. / 蓝色十字表示与工具对准的基准像素。"""
    return f'<path d="M{x-9},{y} H{x+9} M{x},{y-9} V{y+9}" stroke="#087bba" stroke-width="3"/>'


def panel(en, zh, drawing):
    """Wrap a numbered bilingual diagram in a fixed-size card. / 将带编号双语示意图装入统一图框。"""
    return '<rect x="1" y="1" width="318" height="218" rx="10" fill="#f4f8fa" stroke="#bfd1d8"/>' + text(14, 25, en, size=16) + text(14, 48, zh, size=15) + drawing


def image_panel(mode):
    """Show synthetic input, its mask, and the detected center. / 展示合成输入、掩膜与识别中心。"""
    background = "#18202b" if mode == 1 else "#ffffff"  # White selected pixels stand out on a black mask. / 黑色掩膜衬托被选中的白色像素。
    body = f'<rect x="25" y="65" width="270" height="132" fill="{background}" stroke="#9eafb8"/>'
    body += f'<circle cx="192" cy="139" r="29" fill="{"#ffffff" if mode == 1 else "#bf3838"}"/>'
    if mode == 0:  # Include a non-red distractor only in the conceptual image. / 原理示意图加入非红色干扰物。
        body += '<rect x="60" y="85" width="27" height="27" fill="#bcc5cf"/>'
    if mode == 2:  # Show that geometry and localization follow the color filter. / 说明颜色筛选后还有几何识别和定位。
        body += '<rect x="158" y="105" width="68" height="68" fill="none" stroke="#238152" stroke-width="3"/><circle cx="192" cy="139" r="4" fill="#152934"/>'
        body += text(32, 89, "circle / 圆形", size=14) + text(30, 188, "center / 中心 (380, 260)", size=14)
    return body


def pixels(mode):
    """Compare axes, two pixel locations, and the required image shift. / 对比像素轴、两个位置与所需图像位移。"""
    body = '<rect x="30" y="65" width="260" height="131" fill="white" stroke="#9eafb8"/>'
    if mode == 0:
        return body + arrow(50, 88, 247, 88) + arrow(50, 88, 50, 177) + text(255, 94, "u") + text(60, 180, "v") + text(60, 115, "(0,0)") + text(80, 166, "pixels / 像素", size=15)
    body += cross(146, 119) + '<circle cx="204" cy="150" r="11" fill="#bf3838"/>'
    body += text(41, 88, "reference / 基准 (320,240)", size=14) + text(42, 187, "target / 目标 (380,260)", size=14)
    if mode == 2:  # The marker must approach the reference, not the reverse. / 目标要移向基准，不是反过来。
        body += arrow(202, 135, 156, 120) + text(204, 116, "(-60,-20)", size=13)
    return body


def sample(index):
    """Show three views of the same stationary marker at fixed height. / 展示同一静止标记在固定高度下的三次成像。"""
    positions = [(160, 143), (118, 143), (160, 179)]  # Schematic locations, not a scaled camera image. / 示意位置，不按真实像素比例。
    labels = ["XY (0,205) mm", "XY (20,205) mm", "XY (0,225) mm"]
    uv = ["uv (320,240) px", "uv (260,240) px", "uv (320,300) px"]
    body = text(15, 76, labels[index], size=15) + text(15, 99, "Z = 100 mm; same tool pose", size=13)
    body += '<rect x="91" y="113" width="140" height="81" fill="white" stroke="#9eafb8"/>' + cross(160, 143)
    x, y = positions[index]  # Select where the same marker appears. / 选出同一标记在本次图像中的位置。
    body += f'<circle cx="{x}" cy="{y}" r="7" fill="#bf3838"/>'
    if index:  # Compare both offsets with the reference, not with each other. / 两个位移均相对基准，不互相累加。
        body += arrow(160, 143, x, y)
    return body + text(85, 211, uv[index], size=14)


def conversion(index):
    """Explain pixel displacement, unit conversion, and robot destination. / 解释像素差、单位换算和机器人目的地。"""
    lines = [
        [("reference - target", "基准减目标"), ("(320,240) - (380,260)", ""), ("= (-60,-20) px", "= 图像需要的位移")],
        [("X +20 mm -> u -60 px", "X 每 +1 mm，u 变 -3 px"), ("Y +20 mm -> v +60 px", "Y 每 +1 mm，v 变 +3 px"), ("dX = -60 / -3 = +20 mm", "dY = -20 / +3 = -6.67 mm")],
        [("start XY / 起点 (0,205)", "单位：mm / millimetres"), ("+ delta / 加位移 (+20,-6.67)", ""), ("= target / 目标 (20,198.33)", "不是把像素直接当毫米")],
    ]
    body = ""  # Keep formula lines separate for readability. / 分行放公式，便于阅读。
    for row, (en, zh) in enumerate(lines[index]):
        body += text(13, 80 + row*48, en, size=14) + text(13, 99 + row*48, zh, size=13)
    return body


def action(index):
    """Draw a suction sequence with the camera attached to the moving tool. / 绘制相机与工具一起运动的吸取顺序。"""
    tool_x = [75, 75, 75, 235, 235, 160][index]  # Pickup, drop, then observation locations. / 吸取点、放置点，最后观察位。
    tool_y = [90, 140, 90, 90, 140, 75][index]  # Lift before travelling sideways. / 横向搬运前先抬升。
    body = '<path d="M25,179 H296" stroke="#8e9fa8" stroke-width="3"/>' + text(34, 207, "pick / 吸取点", size=13) + text(194, 207, "drop / 放置点", size=13)
    body += f'<path d="M{tool_x},{tool_y-24} V{tool_y+12}" stroke="#526779" stroke-width="8"/><path d="M{tool_x-13},{tool_y+17} H{tool_x+13}" stroke="#087b88" stroke-width="5"/>'
    body += f'<rect x="{tool_x+17}" y="{tool_y-9}" width="23" height="21" rx="3" fill="#087bba"/><circle cx="{tool_x+29}" cy="{tool_y+1}" r="5" fill="white"/>'  # Blue camera follows tool in every panel. / 每幅蓝色相机都随工具移动。
    block_x = tool_x if index in (2, 3) else (235 if index >= 4 else 75)  # The block follows only while held. / 只在被吸住时随工具移动。
    block_y = tool_y+30 if index in (2, 3) else 169
    body += f'<rect x="{block_x-12}" y="{block_y-7}" width="24" height="13" fill="#bf3838"/>'
    directions = [(45, 90, 45, 136), (111, 93, 111, 133), (44, 143, 44, 95), (104, 111, 206, 111), (203, 100, 203, 141), (247, 122, 183, 85)]
    body += (arrow(280, 139, 280, 69) + arrow(265, 69, 195, 69)) if index == 5 else arrow(*directions[index])  # Return only after lifting. / 抬升后再返回。
    return body


def stages():
    """Return the same ordered teaching content to HTML and PDF. / 向 HTML 与 PDF 返回同一套有序教学内容。"""
    return [
        {"en": "1. See a target", "zh": "1. 看见目标", "paragraphs": [
            ("Read left to right, then the next row. Color filtering selects red pixels; shape detection finds an accepted outline and its center. A white region in the mask is not yet a confirmed circle.", "按从左到右、从上到下读图。颜色筛选先选出红色像素，再由形状识别判断轮廓并计算中心。掩膜里的白色区域还不等于已经确认的圆形。")],
         "panels": [panel("1A. Image", "输入图像", image_panel(0)), panel("1B. Red mask", "红色掩膜：白色表示被选中", image_panel(1)), panel("1C. Detect a circle", "判断形状并计算中心", image_panel(2))]},
        {"en": "2. Locate it in the picture", "zh": "2. 在画面中定位", "paragraphs": [
            ("u increases rightward; v increases downward. The blue cross is the tool-aligned reference pixel. The target must move left 60 pixels and up 20 pixels in the image to reach it. This is not yet a robot movement in millimetres.", "u 向右增大，v 向下增大。蓝色十字是与工具对准的基准像素。目标在图像中需要左移60像素、上移20像素，才能到达基准位置；这还不是以毫米表示的机器人运动。"),
            ("The reference happens to be the image center in this example. On a real robot, measure it by aligning the tool with the marker; do not assume it is the image center.", "本例基准恰好位于图像中心。实机需要让工具对准标记来测得基准，不能默认使用图像中心。")],
         "panels": [panel("2A. Pixel axes", "像素坐标轴", pixels(0)), panel("2B. Reference and target", "基准与目标不是同一个位置", pixels(1)), panel("2C. Desired image shift", "目标应移向蓝色十字", pixels(2))]},
        {"en": "3. Convert with three samples", "zh": "3. 用三次采样换算", "paragraphs": [
            ("The camera is rigidly attached beside the end-effector tool. Keep the SAME marker fixed on the table. Record the reference pose, move along X, return to the reference, then move along Y. Keep height and orientation unchanged; these are three views of one marker, not three objects.", "相机固定在末端工具旁。桌面上同一个标记保持不动，记录基准位，再沿 X 移动，返回基准后再沿 Y 移动。保持高度与姿态不变。这是同一标记的三次成像，不是三个物体。"),
            ("Here X +20 mm shifts the marker 60 pixels left, while Y +20 mm shifts it 60 pixels down. These invented samples happen to separate X and Y neatly; real measurements use a local matrix J and may couple the two axes.", "本例 X 增加20毫米让标记左移60像素，Y 增加20毫米让标记下移60像素。虚构例子恰好能将 X、Y 分开计算；实测中两轴可能相互影响，程序会用局部矩阵 J 一起换算。"),
            ("Reference minus target is (-60,-20) pixels. The example mapping gives (+20,-6.67) mm. Add this to observation XY (0,205): the target is (20,198.33) mm. These values describe this example only.", "基准减目标为(-60,-20)像素，本例映射得到(+20,-6.67)毫米，加到观察位 XY=(0,205)上，得到目标(20,198.33)毫米。这些数值只属于本示例。")],
         "panels": [panel("3A. Reference sample", "基准采样：工具与标记对准", sample(0)), panel("3B. X sample", "相对基准沿 X 移动 +20 mm", sample(1)), panel("3C. Y sample", "回基准后，沿 Y 移动 +20 mm", sample(2)), panel("3D. Pixel difference", "先算图像中需要的位移", conversion(0)), panel("3E. Pixels to millimetres", "用采样关系换算单位", conversion(1)), panel("3F. Robot destination", "起点加位移，得到目标坐标", conversion(2))]},
        {"en": "4. Preview actions; do not execute", "zh": "4. 预览动作，不执行", "paragraphs": [
            ("Blue rectangles show the camera moving with the suction tool. The panels summarize the route; they are not a wiring drawing or a clearance measurement. First release suction, approach above the target, lower and attach, lift, travel above the drop point, lower and release, lift, then return to observation.", "蓝色矩形表示随吸盘工具运动的相机。下图概括动作路线，不是接线图，也不表示实测安全间隙。先释放吸盘、到目标上方、下降吸取、抬升、移到放置点上方、下降释放、抬升，最后回观察位。"),
            ("The program only computes an action list. It never sends it to a robot. In the real experiment, measure heights and workspace limits, check the tool and test two independent mapping positions before automatic motion.", "程序只计算动作列表，不向机器人发送。实机自动运动前，要实测高度与工作范围，检查工具，并用两个未参与采样的位置验证映射。")],
         "panels": [panel("4A. Approach above target", "先释放，再到目标上方", action(0)), panel("4B. Lower and attach", "下降并开启吸取", action(1)), panel("4C. Lift the block", "吸住后抬升", action(2)), panel("4D. Travel above drop point", "保持抬升，移到放置点上方", action(3)), panel("4E. Lower and release", "下降并释放物块", action(4)), panel("4F. Lift; return to observe", "先抬升，再回观察位", action(5))]},
    ]


def svg(body, width=320, height=220):
    """Wrap vector content for standalone rendering. / 封装矢量内容供独立渲染。"""
    return f'<svg xmlns="http://www.w3.org/2000/svg" width="{width}" height="{height}" viewBox="0 0 {width} {height}" role="img">{body}</svg>'


def sheet(panels):
    """Arrange diagrams in two columns for the PDF. / 将示意图排成两列供 PDF 使用。"""
    body = ""  # Assemble a single vector sheet; keep every panel readable. / 拼成矢量图页，保留各图清晰度。
    for index, drawing in enumerate(panels):
        body += f'<g transform="translate({(index%2)*336},{(index//2)*236})">{drawing}</g>'
    return svg(body, 656, ((len(panels)+1)//2)*236-16)


def page(record):
    """Create an offline bilingual page with all diagrams visible. / 生成全部示意图直接可见的离线双语网页。"""
    sections = []  # Use the same stages as the PDF, avoiding duplicate lesson text. / 与 PDF 共用步骤，避免两套正文失步。
    for stage in stages():
        paragraphs = "".join(f'<p>{escape(en)}<br><span lang="zh">{escape(zh)}</span></p>' for en, zh in stage["paragraphs"])
        figures = "".join(f'<figure aria-label="{escape(stage["en"])}">{svg(drawing)}</figure>' for drawing in stage["panels"])
        sections.append(f'<section><h2>{stage["en"]}<br><span lang="zh">{stage["zh"]}</span></h2>{paragraphs}<div class="diagrams">{figures}</div></section>')
    return '''<!doctype html><html lang="en"><head><meta charset="utf-8"><meta name="viewport" content="width=device-width,initial-scale=1"><title>Pixels to robot coordinates</title>
<style>body{font:18px/1.65 Arial,"Microsoft YaHei",sans-serif;max-width:1080px;margin:30px auto;padding:0 18px;color:#203747;background:#fff}h1,h2{color:#086e79;line-height:1.4}h1{font-size:30px}h2{font-size:24px}section{border-top:2px solid #d1e0e5;padding-top:14px;margin-top:32px}.warn{padding:16px;background:#fff1d5;border-left:5px solid #b67510}.diagrams{display:grid;grid-template-columns:repeat(auto-fit,minmax(280px,1fr));gap:16px}figure{margin:0}svg{display:block;width:100%;height:auto}span[lang=zh]{color:#405768}code{overflow-wrap:anywhere}a{color:#086e79}@media(max-width:380px){body{padding:0 10px}.diagrams{grid-template-columns:1fr}}@media print{figure{break-inside:avoid}body{font-size:12pt}}</style></head><body>
<h1>Pixels to robot coordinates<br>像素到机器人坐标</h1><p class="warn">SIMULATION ONLY. No camera, serial port or robot is opened. All pictures and measurements are illustrative, not to scale, and must not be used as real robot settings.<br>仅为模拟。不打开相机、串口或机器人。所有图与数值均为示意，不按比例，不能用作实机设置。</p>
<p>Follow four steps: image → pixels → robot XY → action plan.<br>按四步理解：图像 → 像素 → 机器人 XY → 动作计划。</p>''' + "".join(sections) + f'''<p>The calculated plan contains {len(record['steps'])} entries; none is sent. <a href="result.json">result.json</a> contains the numerical record. The actual synthetic detector outputs are <a href="detection.png">detection.png</a> and <a href="mask.png">mask.png</a>.<br>计算计划共 {len(record['steps'])} 项，一项也不发送。result.json 保存数值记录；detection.png 与 mask.png 是程序对合成输入的实际处理结果。</p><p>Close this page to return to the terminal. Real measurements and checks are explained in the Week 8 Robot Integration Guide.<br>看完关闭此页，返回终端。实机测量和验证步骤见第八周机器人联调教程。</p></body></html>'''
