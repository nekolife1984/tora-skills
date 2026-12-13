#!/usr/bin/env python3
"""Print the impact scope of one spec item: transitive upstream and downstream.
Usage: python3 impact.py [specs_folder] <ITEM-ID>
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
SKIP_FILES = {"project.yaml", "glossary.yaml", "params.yaml", "errors.yaml", "logs.yaml", "systems.yaml", "metrics.yaml", "calendars.yaml", "design.yaml"}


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


def walk(items, start, relation):
    pending = [start]
    visited = set()
    while pending:
        item_id = pending.pop()
        links = items.get(item_id, {}).get("links") or {}
        for target in links.get(relation) or []:
            if target not in visited and target in items:
                visited.add(target)
                pending.append(target)
    return sorted(visited)


def main() -> None:
    args = sys.argv[1:]
    if not args:
        print("usage: impact.py [specs_folder] <ITEM-ID>")
        sys.exit(2)
    target = args[-1]
    root = pathlib.Path(args[0]) if len(args) > 1 else pathlib.Path(__file__).resolve().parents[2]
    if not (root / "yaml").is_dir():
        print(f"ERROR: {root}/yaml not found (the split layout specs/yaml + specs/markdown is required)")
        sys.exit(1)
    items = collect_items(root / "yaml")
    if target not in items:
        print(f"ERROR: {target} not found")
        sys.exit(1)

    print(f"target: {target} {items[target].get('title')}")
    print("upstream (transitive):", ", ".join(walk(items, target, "upstream")) or "(none)")
    print("downstream (transitive):", ", ".join(walk(items, target, "downstream")) or "(none)")


if __name__ == "__main__":
    main()
