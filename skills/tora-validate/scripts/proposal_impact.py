#!/usr/bin/env python3
"""Attach impact candidates to a change proposal.

Usage:
  python3 proposal_impact.py [specs_folder] <change-name> [--depth N]

Reads the change proposal at yaml/_plans/<change-name>.change.yaml,
walks the link graph from every existing item the proposal targets,
and writes the reached items back into the proposal as an `impacts`
list: each entry records the item, the direction (upstream /
downstream / both), the hop count from the nearest target, and a
disposition slot (follow / unaffected / null while unrecorded).

Re-running refreshes the candidates from the current graph. A
disposition (and note) already recorded for an item is kept; an item
that is no longer reachable keeps its entry only when a disposition
was recorded for it, so the record of a decision is not lost.
The impacts block is edited as text: it must be a block-style list at
the end of the proposal file, or the tool reports instead of editing.
"""
import pathlib
import re
import sys

# Keep stdio in UTF-8 on every platform: on Windows the default
# console encoding (cp932) garbles the Japanese output (#475).
for _stream in (sys.stdout, sys.stderr):
    try:
        _stream.reconfigure(encoding="utf-8")
    except Exception:
        pass
from collections import deque

import yaml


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

TOP_KEY = re.compile(r"^[A-Za-z_][A-Za-z0-9_]*:")
IMPACTS_HEAD = re.compile(r"^impacts:[ \t]*(#.*)?$")

DISPOSITIONS = ("follow", "unaffected")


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


def bfs(items, targets, relation, depth):
    """Shortest hop count from any target, following one link relation."""
    dist = {}
    queue = deque()
    for t in targets:
        queue.append((t, 0))
    seen = set(targets)
    while queue:
        item_id, d = queue.popleft()
        if depth and d >= depth:
            continue
        links = items.get(item_id, {}).get("links") or {}
        for nxt in links.get(relation) or []:
            nxt = str(nxt)
            if nxt in items and nxt not in seen:
                seen.add(nxt)
                dist[nxt] = d + 1
                queue.append((nxt, d + 1))
    return dist


def find_block(lines):
    """Locate a block-style top-level `impacts:` block.

    Returns (head_index, entry_indent) or None when there is no
    impacts key. Raises ValueError when the block cannot be edited
    safely (flow style, or another top-level key follows it).
    """
    head = None
    for i, line in enumerate(lines):
        if line.startswith("impacts:"):
            if not IMPACTS_HEAD.match(line):
                raise ValueError("impacts is written in flow style; rewrite it as a block list before using this tool")
            head = i
            break
    if head is None:
        return None
    indent = "  "
    indent_found = False
    for j in range(head + 1, len(lines)):
        line = lines[j]
        if TOP_KEY.match(line):
            raise ValueError("the impacts block is not the last block of the file; move it to the end before using this tool")
        m = re.match(r"^(\s*)- ", line)
        if m and not indent_found:
            indent = m.group(1)
            indent_found = True
    return head, indent


def main() -> int:
    args = sys.argv[1:]
    depth = 0
    if "--depth" in args:
        i = args.index("--depth")
        try:
            depth = int(args[i + 1])
        except (IndexError, ValueError):
            print("ERROR: --depth needs a number")
            return 2
        if depth < 1:
            print("ERROR: --depth must be 1 or more")
            return 2
        del args[i:i + 2]
    if not args:
        print("usage: proposal_impact.py [specs_folder] <change-name> [--depth N]")
        return 2
    name = args[-1]
    root = pathlib.Path(args[0]) if len(args) > 1 else pathlib.Path(__file__).resolve().parents[2]
    if not (root / "yaml").is_dir():
        print(f"ERROR: {root}/yaml not found (the split layout specs/yaml + specs/markdown is required)")
        return 1
    source = root / "yaml"
    prop_path = source / "_plans" / f"{name}.change.yaml"
    if not prop_path.is_file() and (source / "_plans" / "archive" / f"{name}.change.yaml").is_file():
        prop_path = source / "_plans" / "archive" / f"{name}.change.yaml"
    if not prop_path.is_file():
        # File names carry a date prefix (#640); the short change
        # name alone also resolves when it matches exactly one file.
        import re as _re
        _cands = [c for c in sorted((source / "_plans").glob("*.change.yaml"))
                  + sorted((source / "_plans" / "archive").glob("*.change.yaml"))
                  if (_m := _re.match(r"^\d{4}-\d{2}-\d{2}-(.+)\.change\.yaml$", c.name))
                  and _m.group(1) == name]
        if len(_cands) == 1:
            prop_path = _cands[0]
        elif len(_cands) > 1:
            print(f"ERROR: change name {name} matches several proposals: "
                  + ", ".join(str(c.relative_to(source)) for c in _cands)
                  + " (pass the full dated name)")
            return 1
    if not prop_path.is_file():
        print(f"ERROR: change proposal not found: {prop_path}")
        return 1
    try:
        proposal = load_yaml(prop_path)
    except Exception as error:
        print(f"ERROR: {prop_path}: {error}")
        return 1
    if not isinstance(proposal, dict) or not isinstance(proposal.get("change"), dict):
        print(f"ERROR: {prop_path}: no change block")
        return 1

    items = collect_items(source)
    targets = []
    for e in proposal.get("changes") or []:
        if not isinstance(e, dict):
            continue
        iid = str(e.get("item") or "")
        if not iid or iid.startswith("new:"):
            continue
        if iid not in items:
            print(f"ERROR: proposal target not found in the specs: {iid}")
            return 1
        if iid not in targets:
            targets.append(iid)
    if not targets:
        print(f"{name}: no existing items are targeted; nothing to attach")
        return 0

    up = bfs(items, targets, "upstream", depth)
    down = bfs(items, targets, "downstream", depth)
    candidates = {}
    for iid in set(up) | set(down):
        if iid in up and iid in down:
            direction, hops = "both", min(up[iid], down[iid])
        elif iid in down:
            direction, hops = "downstream", down[iid]
        else:
            direction, hops = "upstream", up[iid]
        candidates[iid] = {"item": iid, "direction": direction, "hops": hops, "disposition": None, "note": None}

    old = {}
    raw_old = proposal.get("impacts")
    if raw_old is not None:
        if not isinstance(raw_old, list) or any(not isinstance(e, dict) or not e.get("item") for e in raw_old):
            print(f"ERROR: {prop_path}: impacts is not a list of entries; fix it by hand")
            return 1
        for e in raw_old:
            old[str(e["item"])] = e
    kept_history = []
    for iid, e in old.items():
        disp = e.get("disposition")
        if disp is not None and disp not in DISPOSITIONS:
            print(f"ERROR: {prop_path}: unknown disposition {disp!r} for {iid} (follow / unaffected)")
            return 1
        if iid in candidates:
            candidates[iid]["disposition"] = disp
            candidates[iid]["note"] = e.get("note")
        elif disp is not None:
            kept_history.append({"item": iid, "direction": str(e.get("direction") or ""),
                                 "hops": e.get("hops") or 0, "disposition": disp, "note": e.get("note")})

    entries = sorted(candidates.values(), key=lambda e: (e["hops"], e["item"])) + \
        sorted(kept_history, key=lambda e: e["item"])

    text = prop_path.read_text(encoding="utf-8")
    lines = text.split("\n")
    try:
        block = find_block(lines)
    except ValueError as error:
        print(f"ERROR: {prop_path}: {error}")
        return 1
    head, indent = block if block is not None else (len(lines), "  ")
    base = lines[:head]
    while base and base[-1] == "":
        base.pop()
    expected = dict(proposal)
    expected.pop("impacts", None)
    try:
        if entries:
            impacts = [{k: v for k, v in entry.items() if k != "note" or v is not None}
                       for entry in entries]
            expected["impacts"] = impacts
            serialized = yaml.safe_dump(impacts, allow_unicode=True, sort_keys=False)
            base.append("impacts:")
            base.extend(indent + line if line else line for line in serialized.rstrip("\n").split("\n"))
        updated = "\n".join(base) + "\n"
        if yaml.load(updated, Loader=UniqueKeyLoader) != expected:
            raise ValueError("regenerated proposal does not match the expected content")
    except (ValueError, yaml.YAMLError) as error:
        print(f"ERROR: {prop_path}: {error}")
        return 1
    prop_path.write_text(updated, encoding="utf-8")

    for e in sorted(candidates.values(), key=lambda e: (e["hops"], e["item"])):
        mark = f", disposition {e['disposition']}" if e["disposition"] else ""
        print(f"candidate: {e['item']} ({e['direction']}, {e['hops']} hops{mark})")
    for e in sorted(kept_history, key=lambda e: e["item"]):
        print(f"kept: {e['item']} (disposition {e['disposition']})")
    print(f"{name}: {len(candidates)} impact candidates attached, {len(kept_history)} recorded entries kept")
    return 0


if __name__ == "__main__":
    sys.exit(main())
