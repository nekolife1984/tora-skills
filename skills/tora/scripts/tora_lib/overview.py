"""正本の表示範囲から、1枚の概要図を組み立てる。"""

from collections import defaultdict
from html import escape

from .diagrams import merge_edges, wrap_labels


# 900pxの共通キャンバスに置く挿絵。座標は各絵の中心からの相対値。
ICONS = {
    "REQ": '<circle cy="-12" r="31" fill="#ffe7b1" stroke="none"/>'
           '<circle cy="-23" r="13" fill="#fffaf0"/>'
           '<path d="M-26 27 Q-26 -5 0 -5 T26 27 Z" fill="#f2af55"/>'
           '<path d="M18 -37 H46 V-13 H32 L23 -6 V-13 H18 Z" fill="#fff"/>'
           '<path d="M26 -25 H38"/>',
    "SPEC": '<path d="M-33 -36 H16 L33 -19 V36 H-33 Z" fill="#fff"/>'
            '<path d="M16 -36 V-19 H33 M-20 -12 H5 M-20 0 H20 M-20 12 H12"/>'
            '<path d="M4 26 L15 37 L37 11" stroke="#00816c" stroke-width="6"/>',
    "SCR": '<rect x="-45" y="-32" width="90" height="60" rx="6" fill="#fff"/>'
           '<path d="M-45 -16 H45 M0 28 V37 M-18 37 H18 M-33 -4 H-5 M-33 7 H-16"/>'
           '<rect x="6" y="-5" width="26" height="16" rx="4" fill="#73cbbb" stroke="none"/>',
    "DATA": '<path d="M-34 -23 V22 A34 12 0 0 0 34 22 V-23 Z" fill="#bce5da"/>'
            '<ellipse cy="-23" rx="34" ry="12" fill="#fff"/>'
            '<path d="M-34 -1 A34 12 0 0 0 34 -1"/>',
    "IF": '<path d="M-41 -16 H41 L30 -27 M41 -16 L30 -5 M41 16 H-41 L-30 27 M-41 16 L-30 5"/>',
    "FLOW": '<path d="M-35 21 H-11 V-21 H35 L22 -34 M35 -21 L22 -8"/>'
            '<circle cx="-35" cy="21" r="9" fill="#f2af55"/>',
    "TEST": '<circle r="35" fill="#bce5da"/><path d="M-17 0 L-4 14 L20 -14"/>',
}


def short(value, limit):
    value = " ".join(value.split())
    return escape(value if len(value) <= limit else value[:limit - 1] + "…")


def text(x, y, value, size=18, limit=10, color="#183b50", weight="normal"):
    return (f'<text x="{x}" y="{y}" font-size="{size}" font-weight="{weight}" '
            f'fill="{color}">{short(value, limit)}</text>')


def scene(groups):
    """優先する画面遷移から、つながる仕様・要件を逆引きする。"""
    screens = {s["id"]: s for s in sorted(groups["SCR"], key=lambda s: s["id"])}
    visible = ((source, screens[row["to"]]) for source in screens.values()
               for row in source.get("transitions", []) if row["to"] in screens)
    first_loop = None
    for screen, target in visible:
        if screen != target:
            break
        if first_loop is None:
            first_loop = screen
    else:
        screen = first_loop or next(iter(screens.values()), None)
        target = None
    spec = related(groups["SPEC"], screen, "実現する仕様", fallback=False)
    direct = related(groups["REQ"], screen, "満たす要件", fallback=False)
    # 直接満たす要件があるときは、操作の呼び出し先を実現する仕様の代わりに置かない。
    if not screen:
        spec = next(iter(groups["SPEC"]), None)
    elif not spec and not direct:
        spec = related(groups["SPEC"], screen, "実現する仕様")
    req = direct if direct and not spec else related(groups["REQ"], spec or screen, "満たす要件")
    if not screen and not req:
        req = next(iter(groups["REQ"]), None)
    nodes = [item for item in (req, spec, screen) if item]
    if target:
        nodes.append(target)
    for kind in ("DATA", "IF", "FLOW", "TEST"):
        if len(nodes) < 4 and groups[kind]:
            nodes.append(groups[kind][0])
    return nodes


def related(candidates, downstream, relation, *, fallback=True):
    upstream = downstream["links"]["upstream"] if downstream else []
    labels = downstream.get("link_labels", {}) if downstream else {}
    referenced = [item for item in candidates if item["id"] in upstream]
    for item in referenced:
        if relation in labels.get(item["id"], []):
            return item
    return next(iter(referenced), None) if fallback else None


def arrow_labels(left, right):
    """画面遷移は操作名、上流への参照は実際の関係で表す。"""
    source, target = left["id"], right["id"]
    if left["type"] == right["type"] == "screen":
        edges = [(source, target, row["action"]) for row in left.get("actions", [])
                 if row.get("destination") == target]
        return next((labels for _, _, labels in merge_edges(edges)), None)
    labels = right.get("link_labels", {}).get(source, [])
    if "満たす要件" in labels:
        return ("仕様化" if right["type"] == "specification" else "実現",)
    if "実現する仕様" in labels:
        return ("実現",)
    if "検証対象" in labels:
        return ("検証",)
    return None


def arrow(left, right):
    labels = arrow_labels(left, right)
    return "、".join(labels) if labels is not None else None


def overview(project, items, labels, revision):
    groups = defaultdict(list)
    for item in items:
        groups[item["id"].split("-")[0]].append(item)
    nodes = scene(groups)
    drawn = {item["id"].split("-")[0] for item in nodes}
    details = [kind for kind in ("SPEC", "FLOW", "DATA", "IF") if groups[kind] and kind not in drawn]
    screens = [item for item in nodes if item["type"] == "screen"]
    self_lines = []
    if len(screens) == 1:
        self_lines = wrap_labels(arrow_labels(screens[0], screens[0]) or (), 11)
    arrows = {}
    for i, (left, right) in enumerate(zip(nodes, nodes[1:]), 1):
        parts = arrow_labels(left, right)
        if parts is not None:
            arrows[i] = wrap_labels(parts, 8)
    extra = 17 * max((len(lines) - 1 for lines in arrows.values()), default=0)
    below = 17 * len(self_lines)
    height = (420 if details else 330) + extra + below
    parts = [
        f'<svg xmlns="http://www.w3.org/2000/svg" width="900" height="{height}" viewBox="0 0 900 {height}" role="img">',
        '<title>プロジェクト概要図</title>',
        f'<desc>生成元の仕様リビジョン {escape(revision)}</desc>',
        f'<rect width="900" height="{height}" fill="#f4faf7"/>',
        '<path d="M0 0 H900 V120 Q650 149 450 124 T0 129 Z" fill="#e0f1eb"/>',
        '<g text-anchor="middle" font-family="sans-serif">',
        text(450, 52, project["title"], 32, 25, weight="bold"),
        text(450, 94, project["purpose"], 18, 46, "#315867"),
    ]
    if extra:
        parts.append(f'<g transform="translate(0 {extra})">')
    if not nodes:
        parts.append(text(450, 235, "項目数　" + str(len(items)), 24))
    for i, item in enumerate(nodes):
        kind = item["id"].split("-")[0]
        x = round(900 * (i + 0.5) / len(nodes))
        parts.append(f'<g transform="translate({x} 205)" stroke="#21475c" stroke-width="3" '
                     f'stroke-linejoin="round" stroke-linecap="round" fill="none">{ICONS[kind]}</g>')
        count = len(groups[kind])
        label = labels[kind] + (f"（{count}件）" if count > 1 else "")
        parts.append(text(x, 271, label, 15, 13, color="#31695f"))
        parts.append(text(x, 301, item["title"], 19, 11, weight="bold"))
        if kind == "SCR":
            for j, line in enumerate(self_lines):
                parts.append(text(x, 322 + 17 * j, line, 14, len(line), "#795018"))
        if i in arrows:
            mid = round(900 * i / len(nodes))
            for j, line in enumerate(arrows[i]):
                y = 184 - 17 * (len(arrows[i]) - 1 - j)
                parts.append(text(mid, y, line, 14, len(line), "#795018"))
            parts.append(f'<path d="M{mid - 47} 205 h94 l-12 -8 m12 8 l-12 8" '
                         'stroke="#c47c24" stroke-width="3" fill="none"/>')
    for i, kind in enumerate(details):
        item = groups[kind][0]
        if kind == "SPEC" and screens:
            item = related(groups[kind], screens[0], "呼び出し先", fallback=False) or item
        x = round(900 * (i + 0.5) / len(details))
        caption = item["title"]
        if kind == "FLOW":
            caption = item["stages"][0]["actor"] + "　" + caption
        if kind == "IF" and item.get("participants"):
            caption = item["participants"][0]["system"] + "　" + caption
        count = len(groups[kind])
        label = labels[kind] + (f"（{count}件）" if count > 1 else "")
        parts.append(text(x, 354 + below, label, 15, 15, color="#31695f"))
        parts.append(text(x, 384 + below, caption, 18, 15))
    if extra:
        parts.append("</g>")
    return "\n".join(parts + ["</g>", "</svg>", ""])
