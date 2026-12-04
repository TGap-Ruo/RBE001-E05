"""可回收与其它垃圾的两分类规则，以及可插拔的外部识别接口。

Two-bin waste rules (recyclable / residual) with a pluggable external classifier.

识别与决策是分开的：分类器只负责给出「物品名称 + 置信度」，
本模块负责把名称映射成投放类别。这样换模型不用改规则，改规则不用重训模型。
Recognition and decision are separate: the classifier names the object, this module
maps the name to a bin. Swapping the model never touches the rules, and vice versa.
"""

from __future__ import annotations

import json
import shlex
import subprocess
from pathlib import Path

RECYCLABLE = "recyclable"
OTHER = "other"
BIN_LABELS = {RECYCLABLE: "可回收", OTHER: "其他垃圾"}

# 默认标签表：覆盖 YOLOE 词表里实际存在的生活垃圾相关类别，以及中文叫法。
# Default label table: covers the waste-related names that exist in the bundled YOLOE
# vocabulary, plus common Chinese names a teacher may type by hand.
DEFAULT_TABLE: dict[str, list[str]] = {
    RECYCLABLE: [
        "bottle", "glass bottle", "beer bottle", "bottle cap", "jar", "glass jar",
        "cardboard", "cardboard box", "carton", "box", "paper bag", "paper cup",
        "paper plate", "tinfoil", "foil", "can", "tin can", "aluminum can", "plastic",
        "塑料瓶", "矿泉水瓶", "易拉罐", "铝罐", "纸盒", "纸箱", "纸袋", "玻璃瓶", "塑料",
    ],
    OTHER: [
        "tissue", "napkin", "paper towel", "toilet paper", "mask", "straw",
        "cigarette", "chopstick", "diaper", "foam", "ceramic",
        "纸巾", "餐巾纸", "口罩", "吸管", "烟头", "筷子", "一次性筷子", "泡沫", "陶瓷",
    ],
}


def normalize(label: str) -> str:
    """Fold case and spaces so table entries match loosely. / 归一化标签，便于宽松匹配。"""
    return " ".join(str(label).strip().lower().split())


def load_table(path: Path | None = None) -> dict[str, list[str]]:
    """Load the editable table, falling back to the built-in one. / 读取可编辑映射表。"""
    table = {name: list(values) for name, values in DEFAULT_TABLE.items()}
    if path is None or not path.exists():
        return table
    try:
        raw = json.loads(path.read_text(encoding="utf-8"))
    except (OSError, json.JSONDecodeError):
        return table  # 表坏了就用默认值，不阻断课堂。 / A broken table must not block the lesson.
    for name in (RECYCLABLE, OTHER):
        extra = raw.get(name)
        if isinstance(extra, list):
            table[name] = sorted({normalize(item) for item in extra if str(item).strip()})
    return table


def save_table(path: Path, table: dict[str, list[str]]) -> None:
    """Write the table next to the settings so a teacher can edit it. / 写回映射表。"""
    path.parent.mkdir(parents=True, exist_ok=True)
    payload = {name: sorted({normalize(item) for item in table.get(name, [])})
               for name in (RECYCLABLE, OTHER)}
    path.write_text(json.dumps(payload, ensure_ascii=False, indent=2), encoding="utf-8")


def decide(label: str, table: dict[str, list[str]]) -> tuple[str | None, str]:
    """Map one label to a bin. Returns (bin or None, reason). / 把标签映射到投放类别。"""
    key = normalize(label)
    if not key:
        return None, "空标签"
    for name in (RECYCLABLE, OTHER):
        if key in {normalize(item) for item in table.get(name, [])}:
            return name, "命中映射表"
    # 允许「可回收」这类直接写着类别的返回值。 / Accept a classifier that returns the bin directly.
    if key in ("recyclable", "recycle", "可回收", "可回收物"):
        return RECYCLABLE, "分类器直接返回类别"
    if key in ("other", "residual", "其他垃圾", "其它垃圾", "干垃圾"):
        return OTHER, "分类器直接返回类别"
    return None, "映射表中没有该名称"


def classify_with_command(
    template: str,
    image_path: Path,
    timeout: float = 20.0,
) -> dict:
    """Run an external classifier and parse one JSON object from its output.

    约定：命令模板用 {image} 占位；程序向标准输出打印一行
    {"label": "...", "confidence": 0.0~1.0}，其余输出会被忽略。
    Contract: the template contains {image}; the program prints one JSON object.
    """
    if not template.strip():
        raise ValueError("未配置外部识别命令")
    if not image_path.exists():
        raise ValueError(f"图片不存在：{image_path}")
    command = template.replace("{image}", shlex.quote(str(image_path)))
    try:
        completed = subprocess.run(
            command,
            shell=True,
            capture_output=True,
            text=True,
            timeout=timeout,
        )
    except subprocess.TimeoutExpired as error:
        raise ValueError(f"识别超时（{timeout:.0f} 秒）") from error
    payload = None
    for line in reversed(completed.stdout.splitlines()):
        line = line.strip()
        if not line.startswith("{"):
            continue
        try:
            payload = json.loads(line)
            break
        except json.JSONDecodeError:
            continue
    if not isinstance(payload, dict) or "label" not in payload:
        detail = (completed.stderr or completed.stdout or "").strip().splitlines()
        tail = detail[-1] if detail else "无输出"
        raise ValueError(f"识别程序没有返回有效结果：{tail}")
    try:
        confidence = float(payload.get("confidence", 0.0))
    except (TypeError, ValueError):
        confidence = 0.0
    boxes = payload.get("detections")
    if not isinstance(boxes, list):
        boxes = []  # 只给单个结果的分类器也能用。 / Classifiers returning one result still work.
    return {
        "label": str(payload["label"]),
        "confidence": confidence,
        "raw": payload,
        "detections": boxes,
    }


def judge(
    label: str,
    confidence: float,
    table: dict[str, list[str]],
    min_confidence: float = 0.60,
) -> dict:
    """Combine the label, the confidence and the table into one decision. / 合成一次判定。"""
    if confidence < min_confidence:
        return {"bin": None, "label": label, "confidence": confidence,
                "reason": f"置信度 {confidence:.2f} 低于阈值 {min_confidence:.2f}"}
    target, reason = decide(label, table)
    return {"bin": target, "label": label, "confidence": confidence, "reason": reason}
