"""Markdownと概要図で使う矢印の集約。"""

import re

DATA_DIAGRAM_NOTE = (
    "矢印は参照する側から参照先へ向かう。\n"
    "ラベルは属性の参照なら属性名、関係なら種類と多重度を表す。"
)


def clean_label(value):
    return re.sub(r"[\r\n]+", " ", str(value)).strip() if value is not None else ""


def merge_edges(edges):
    """始点と終点の順序を保ち、空欄を除いたラベルを初出順に並べる。"""
    groups = {}
    for source, target, value in edges:
        labels = groups.setdefault((source, target), {})
        label = clean_label(value)
        if label:
            labels[label] = None
    for (source, target), labels in groups.items():
        yield source, target, tuple(labels)


def wrap_labels(labels, limit, size=len):
    """ラベルの境界を優先し、区切りは直前の行に残す。"""
    lines = []
    line = ""
    for index, label in enumerate(labels):
        separator = "、" if index else ""
        if line and size(line + separator + label) > limit:
            lines.append(line + separator)
            line = ""
        else:
            line += separator
        for char in label:
            if char != "、" and size(line + char) > limit:
                lines.append(line)
                line = ""
            line += char
    if line:
        lines.append(line)
    return lines
