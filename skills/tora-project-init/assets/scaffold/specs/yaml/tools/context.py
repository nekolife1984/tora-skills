#!/usr/bin/env python3
"""Print a context pack for one spec item: the item itself, the items
linked within a few hops, the registry entries those items reference,
and the approved policies. The pack is the working set an AI agent (or
a reviewer) needs for one task, gathered mechanically from the source
YAML instead of collected by hand.

Usage: python3 context.py [specs_folder] <ITEM-ID> [--depth N]
Depth defaults to 1; 0 packs only the item itself (plus registries
and policies).
"""
import pathlib
import sys

# Keep stdio in UTF-8 on every platform: on Windows the default
# console encoding (cp932) garbles the Japanese output (#475).
for _stream in (sys.stdout, sys.stderr):
    try:
        _stream.reconfigure(encoding="utf-8")
    except Exception:
        pass

import yaml

try:
    from signal import SIG_DFL, SIGPIPE, signal
    signal(SIGPIPE, SIG_DFL)
except Exception:
    pass


class UniqueKeyLoader(yaml.SafeLoader):
    """SafeLoader that raises on duplicate mapping keys (PyYAML normally overwrites silently)."""


def _unique_mapping(loader, node, deep=False):
    keys = []
    for key_node, _ in node.value:
        key = loader.construct_object(key_node, deep=deep)
        try:
            dup = key in keys
        except TypeError:
            dup = False
        if dup:
            raise ValueError(f"duplicate key: {key!r} at line {key_node.start_mark.line + 1}")
        keys.append(key)
    return yaml.SafeLoader.construct_mapping(loader, node, deep=deep)


UniqueKeyLoader.add_constructor(yaml.resolver.BaseResolver.DEFAULT_MAPPING_TAG, _unique_mapping)


def load_yaml(path):
    return yaml.load(path.read_text(encoding="utf-8"), Loader=UniqueKeyLoader)


SKIP_DIRS = {"_project", "_schemas", "_templates", "tools", "generated", "_plans"}
SKIP_FILES = {"project.yaml", "glossary.yaml", "params.yaml", "errors.yaml", "logs.yaml", "systems.yaml", "metrics.yaml", "calendars.yaml", "design.yaml", "notifications.yaml"}

ITEM_SKIP = {"id", "type", "title", "status", "version", "owner", "created", "updated",
             "domain", "component",
             "links", "approved_by", "approved_at", "tags", "layout",
             "uses_params", "error_codes", "log_events", "metric_events", "notification_events",
             "description", "rationale"}

REGISTRIES = [
    ("params.yaml", "parameters", "name", "uses_params", "共通パラメータ"),
    ("errors.yaml", "errors", "code", "error_codes", "エラーコード"),
    ("logs.yaml", "logs", "event", "log_events", "ログイベント"),
    ("metrics.yaml", "metrics", "name", "metric_events", "計測イベント"),
    ("notifications.yaml", "notifications", "event", "notification_events", "通知イベント"),
    ("design.yaml", "tokens", "name", "design_rules", "デザイントークン"),
]


def collect_items(source: pathlib.Path):
    items = {}
    for path in sorted(source.rglob("*.yaml")):
        relative_dirs = path.relative_to(source).parts[:-1]
        if not SKIP_DIRS.isdisjoint(relative_dirs) or path.name in SKIP_FILES:
            continue
        try:
            data = load_yaml(path)
        except Exception as error:
            print(f"ERROR: {path}: {error}")
            sys.exit(1)
        if isinstance(data, dict) and "id" in data:
            items[data["id"]] = data
    return items


def scalar(v):
    if isinstance(v, bool):
        return "true" if v else "false"
    if v is None:
        return ""
    return str(v)


def flat(v):
    """A scalar on one line (registry excerpts join values with 、)."""
    return scalar(v).replace("\n", " ")


def emit(lines, prefix, key, value):
    """One `- key: value` line; a multi-line value keeps its remaining
    lines indented under the first, so the bullet structure survives."""
    text = scalar(value)
    parts = text.split("\n")
    while len(parts) > 1 and parts[-1] == "":
        parts.pop()
    if key is None:
        lines.append(f"{prefix}{parts[0]}")
    else:
        lines.append(f"{prefix}{key}: {parts[0]}")
    cont = prefix.replace("-", " ") + "  "
    for extra in parts[1:]:
        lines.append(f"{cont}{extra}")


def dump_value(lines, key, value, indent):
    pad = "  " * indent
    if isinstance(value, dict):
        lines.append(f"{pad}- {key}:")
        for k, v in value.items():
            dump_value(lines, str(k), v, indent + 1)
    elif isinstance(value, list):
        if all(not isinstance(x, (dict, list)) for x in value):
            lines.append(f"{pad}- {key}: " + "、".join(flat(x) for x in value))
        else:
            lines.append(f"{pad}- {key}:")
            for x in value:
                if isinstance(x, dict):
                    dump_entry(lines, x, indent + 1)
                elif isinstance(x, list):
                    lines.append(f"{pad}  - " + "、".join(flat(y) for y in x))
                else:
                    emit(lines, f"{pad}  - ", None, x)
    else:
        emit(lines, f"{pad}- ", key, value)


def dump_entry(lines, entry, indent):
    """One dict inside a list: the first key rides on the dash line,
    the rest align under it without dashes."""
    pad = "  " * indent
    if not entry:
        lines.append(f"{pad}- （空）")
        return
    for i, (k, v) in enumerate(entry.items()):
        prefix = f"{pad}- " if i == 0 else f"{pad}  "
        if isinstance(v, (dict, list)):
            lines.append(f"{prefix}{k}:")
            if isinstance(v, dict):
                for kk, vv in v.items():
                    dump_value(lines, str(kk), vv, indent + 2)
            else:
                for x in v:
                    if isinstance(x, dict):
                        dump_entry(lines, x, indent + 2)
                    else:
                        emit(lines, f"{pad}    - ", None, x)
        else:
            emit(lines, prefix, k, v)


def render_item(lines, item):
    lines.append(f"### {item['id']} {item.get('title', '')}")
    lines.append("")
    meta = f"- 種別: {item.get('type', '')} ／ 状態: {item.get('status', '')}"
    if item.get("component"):
        meta += f" ／ コンポーネント: {item['component']}"
    lines.append(meta)
    if item.get("description"):
        lines.append("")
        lines.append(str(item["description"]).strip())
    if item.get("rationale"):
        lines.append("")
        lines.append(f"理由: {str(item['rationale']).strip()}")
    body = []
    for k, v in item.items():
        if k in ITEM_SKIP or v is None or v == "" or v == []:
            continue
        dump_value(body, str(k), v, 0)
    if body:
        lines.append("")
        lines += body
    links = item.get("links") or {}
    rel = []
    if links.get("upstream"):
        rel.append("上流: " + "、".join(str(x) for x in links["upstream"]))
    if links.get("downstream"):
        rel.append("下流: " + "、".join(str(x) for x in links["downstream"]))
    if rel:
        lines.append("")
        lines.append("- " + " ／ ".join(rel))
    lines.append("")


def main(argv):
    args = list(argv)
    specs = pathlib.Path("specs")
    if args and pathlib.Path(args[0]).is_dir():
        specs = pathlib.Path(args.pop(0))
    depth = 1
    target = None
    while args:
        a = args.pop(0)
        if a == "--depth" and args:
            try:
                depth = int(args.pop(0))
            except ValueError:
                print("ERROR: --depth needs a number")
                return 1
            if depth < 0:
                print("ERROR: --depth must be 0 or more")
                return 1
        elif target is None:
            target = a
        else:
            print(f"ERROR: unexpected argument: {a}")
            return 1
    if target is None:
        print(__doc__)
        return 1
    source = specs / "yaml"
    if not source.is_dir():
        print(f"ERROR: {source} is not a folder")
        return 1
    items = collect_items(source)
    if target not in items:
        print(f"ERROR: unknown item {target}")
        return 1

    # Breadth-first over links. A neighbour keeps the label 上流/下流
    # only when every step of the path that reached it went the same
    # way; a mixed path (up, then down) makes it 関連, not a downstream
    # item of the target.
    reached = {target: (0, "対象")}
    ptype = {target: "対象"}
    frontier = [target]
    for dist in range(1, depth + 1):
        nxt = []
        for cur in frontier:
            links = items[cur].get("links") or {}
            for direction, key in (("上流", "upstream"), ("下流", "downstream")):
                for nb in links.get(key) or []:
                    nb = str(nb)
                    if nb in items and nb not in reached:
                        ptype[nb] = direction if ptype[cur] in ("対象", direction) else "関連"
                        reached[nb] = (dist, ptype[nb])
                        nxt.append(nb)
        frontier = nxt

    proj_title = ""
    pfile = source / "_project" / "project.yaml"
    if pfile.is_file():
        try:
            pdata = load_yaml(pfile)
            proj = pdata.get("project") if isinstance(pdata, dict) else None
            if isinstance(proj, dict):
                proj_title = str(proj.get("title") or proj.get("name") or "")
        except Exception:
            proj_title = ""

    lines = [f"# コンテキスト・パック: {target} {items[target].get('title', '')}", ""]
    if proj_title:
        lines.append(f"プロジェクト: {proj_title}")
    lines.append(f"対象: {target} ／ 深さ: {depth} ／ 辿った項目: {len(reached)}件（承認済みの方針は別掲）")
    lines.append("（正本は specs/yaml の各項目のYAMLである。このパックは作業用の抜粋であり、判断の根拠は正本で確かめること）")
    lines.append("")

    groups = {}
    for iid, (dist, direction) in reached.items():
        groups.setdefault((dist, direction), []).append(iid)
    lines += ["## 対象項目", ""]
    render_item(lines, items[target])
    for dist in range(1, depth + 1):
        for direction in ("上流", "下流", "関連"):
            ids = sorted(groups.get((dist, direction), []))
            if not ids:
                continue
            head = f"## 関連項目（{dist}ホップ）" if direction == "関連" else f"## {direction}の項目（{dist}ホップ）"
            lines += [head, ""]
            for iid in ids:
                render_item(lines, items[iid])

    included = [items[i] for i in reached]
    reg_lines = []
    for fname, top_key, key_field, item_field, label in REGISTRIES:
        wanted = []
        for it in included:
            if item_field == "design_rules":
                # Design rules reference tokens from inside each rule
                # (#670), not from a flat reference field.
                _rules = it.get("design_rules")
                refs = [token for rule in (_rules if isinstance(_rules, list) else [])
                        if isinstance(rule, dict)
                        for token in (rule.get("tokens") if isinstance(rule.get("tokens"), list) else [])]
            else:
                refs = it.get(item_field) or []
            for ref in refs:
                if str(ref) not in wanted:
                    wanted.append(str(ref))
        if not wanted:
            continue
        rfile = source / "_project" / fname
        entries = {}
        load_failed = False
        if rfile.is_file():
            try:
                rdata = load_yaml(rfile)
                for e in (rdata.get(top_key) if isinstance(rdata, dict) else None) or []:
                    if isinstance(e, dict) and e.get(key_field) is not None:
                        entries[str(e[key_field])] = e
            except Exception:
                entries = {}
                load_failed = True
        reg_lines.append(f"### {label}")
        reg_lines.append("")
        if load_failed:
            reg_lines.append(f"- （登録簿ファイル {fname} が読み込めなかったため、内容を引けなかった）")
        for w in wanted:
            e = entries.get(w)
            if e is None:
                reg_lines.append(f"- {w}: （登録簿に見つからない）")
            else:
                rest = "、".join(f"{k}: {flat(v)}" for k, v in e.items() if k != key_field and not isinstance(v, (dict, list)))
                reg_lines.append(f"- {w}" + (f": {rest}" if rest else ""))
        reg_lines.append("")
    if reg_lines:
        lines += ["## 登録簿の抜粋", ""] + reg_lines

    pols = sorted(i for i, d in items.items() if d.get("type") == "policy" and d.get("status") == "approved")
    if pols:
        lines += ["## 適用される方針（承認済み）", ""]
        for pid in pols:
            render_item(lines, items[pid])

    try:
        print("\n".join(lines).rstrip("\n"))
    except BrokenPipeError:
        import os
        os.dup2(os.open(os.devnull, os.O_WRONLY), sys.stdout.fileno())
    return 0


if __name__ == "__main__":
    sys.exit(main(sys.argv[1:]))
