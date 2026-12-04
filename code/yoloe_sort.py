"""用 YOLOE 识别一张图片里的物体，输出一行 JSON 供图形界面读取。

Recognise the object in one image with YOLOE and print a single JSON line.

约定：标准输出最后一行是 {"label": "...", "confidence": 0.0~1.0}
类别到投放区的映射由界面负责，本脚本只报物体名称，两者互不绑定。
The GUI maps the name to a bin; this script only reports the name.

用法 / Usage:
  .venv_yolo/bin/python code/yoloe_sort.py 图片路径 [--model s|m|l|x]
"""

import argparse
import json
import os
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT / "code"))

# 让 ultralytics 把配置写进包内，避免污染用户主目录。
# Keep Ultralytics settings inside the package instead of the home directory.
os.environ.setdefault("YOLO_CONFIG_DIR", str(ROOT / "data" / "yolo_settings"))
os.environ["YOLO_AUTOINSTALL"] = "false"
(ROOT / "data" / "yolo_settings").mkdir(parents=True, exist_ok=True)

MODELS = {
    "s": "yoloe-26s-seg-pf.pt",
    "m": "yoloe-26m-seg-pf.pt",
    "l": "yoloe-26l-seg-pf.pt",
    "x": "yoloe-26x-seg-pf.pt",
}

PREDICT = dict(device="cpu", imgsz=640, conf=0.25, max_det=10, nms=False, verbose=False)


def main() -> int:
    parser = argparse.ArgumentParser(description="YOLOE 单图识别")
    parser.add_argument("image", help="待识别图片路径")
    parser.add_argument("--model", default="s", choices=sorted(MODELS))
    args = parser.parse_args()

    image = Path(args.image)
    if not image.is_file():
        print(f"image not found: {image}", file=sys.stderr)
        return 1

    weights = ROOT / "models" / MODELS[args.model]
    if not weights.is_file():
        print(f"model missing: {weights.name}", file=sys.stderr)
        return 1

    from ultralytics import YOLOE  # 延迟导入，参数错误时不必等加载。 / Import late so argument errors fail fast.

    model = YOLOE(str(weights))
    result = model.predict(str(image), **PREDICT)[0]

    if len(result.boxes) == 0:
        # 没有检出任何物体时明确返回空标签，界面会据此拒绝分拣。
        # No detection at all; the GUI will refuse to sort.
        print(
            json.dumps(
                {"label": "", "confidence": 0.0, "count": 0, "detections": []},
                ensure_ascii=False,
            )
        )
        return 0

    best = max(
        range(len(result.boxes)),
        key=lambda i: float(result.boxes.conf[i]),
    )
    label = model.names[int(result.boxes.cls[best])]
    confidence = float(result.boxes.conf[best])

    # 逐个框输出，供界面在画面上实时框出。 / Every box is reported so the GUI can draw it.
    detections = []
    for index in range(len(result.boxes)):
        x1, y1, x2, y2 = (float(v) for v in result.boxes.xyxy[index].tolist())
        detections.append(
            {
                "label": model.names[int(result.boxes.cls[index])],
                "confidence": round(float(result.boxes.conf[index]), 4),
                "box": [round(x1, 1), round(y1, 1), round(x2 - x1, 1), round(y2 - y1, 1)],
                "u": round((x1 + x2) / 2.0, 1),
                "v": round((y1 + y2) / 2.0, 1),
            }
        )
    print(
        json.dumps(
            {
                "label": label,
                "confidence": round(confidence, 4),
                "count": len(result.boxes),
                "detections": detections,
            },
            ensure_ascii=False,
        )
    )
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
