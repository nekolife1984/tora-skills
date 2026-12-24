#!/usr/bin/env python3
"""Print the impact scope of a spec item or a registry entry.
Usage: python3 impact.py [specs_folder] <ITEM-ID>
       python3 impact.py [specs_folder] --registry <params|errors|logs|metrics|notifications|design> <key>
"""
from collections import deque
from collections.abc import Hashable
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
SKIP_FILES = {"project.yaml", "glossary.yaml", "params.yaml", "errors.yaml", "logs.yaml", "systems.yaml", "metrics.yaml", "calendars.yaml", "design.yaml", "notifications.yaml"}

REGISTRIES = {
    "params": ("parameters", "name", "uses_params"),
    "errors": ("errors", "code", "error_codes"),
    "logs": ("logs", "event", "log_events"),
    "metrics": ("metrics", "name", "metric_events"),
    "notifications": ("notifications", "event", "notification_events"),
    "design": ("tokens", "name", "design_rules"),
}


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


def is_registry_scalar(value):
    if isinstance(value, str):
        return bool(value)
    return isinstance(value, (int, float)) and not isinstance(value, bool)


def require_registry_key(path, section, key_field, key):
    try:
        registry = load_yaml(path)
    except FileNotFoundError:
        raise ValueError(f"{path}: registry file not found") from None
    except Exception as error:
        raise ValueError(f"{path}: cannot read registry ({error})") from error

    rows = registry.get(section) if isinstance(registry, dict) else None
    if not isinstance(rows, list):
        raise ValueError(f"{path}: '{section}' must be a list")
    keys = set()
    for row_number, row in enumerate(rows, start=1):
        location = f"{path}: '{section}' row {row_number}"
        if not isinstance(row, dict):
            raise ValueError(f"{location}: must be a mapping")
        if key_field not in row:
            raise ValueError(f"{location}: missing '{key_field}'")
        if not is_registry_scalar(row[key_field]):
            raise ValueError(f"{location}: '{key_field}' must be a non-empty string or a number")
        value = str(row[key_field])
        if value in keys:
            raise ValueError(f"{path}: duplicate registry key {value!r}")
        keys.add(value)
    if key not in keys:
        raise ValueError(f"{path}: registry key {key!r} not found")


def shortest_paths(items, direct, relation, *, sort_neighbors=False):
    # Seed all direct references at distance zero so the first visit is shortest.
    parents = dict.fromkeys(direct)
    pending = deque(direct)
    while pending:
        item_id = pending.popleft()
        links = items[item_id].get("links")
        targets = links.get(relation) if isinstance(links, dict) else None
        if not isinstance(targets, list):
            continue
        if sort_neighbors:
            targets = sorted(target for target in targets if isinstance(target, str))
        for target in targets:
            if isinstance(target, Hashable) and target in items and target not in parents:
                parents[target] = item_id
                pending.append(target)

    paths = []
    for target, parent in parents.items():
        if parent is None:
            continue
        path = [target]
        while parent is not None:
            path.append(parent)
            parent = parents[parent]
        paths.append(path[::-1])
    return sorted(paths, key=lambda path: (len(path), path[-1]))


def print_item_candidates(items, target, relation):
    paths = shortest_paths(items, [target], relation, sort_neighbors=True)
    print(f"{relation}:")
    for label, direct in (("direct", True), ("indirect", False)):
        print(f"  {label}:")
        group = [path for path in paths if (len(path) == 2) == direct]
        if not group:
            print("    (none)")
        for path in group:
            item_id = path[-1]
            item = items[item_id]
            hops = len(path) - 1
            unit = "hop" if hops == 1 else "hops"
            print(f"    {item_id} [{item.get('type', '?')}] {item.get('title', '')}"
                  f" ({hops} {unit}, via {' -> '.join(path)})")


def registry_impact(source, name, key):
    if name not in REGISTRIES:
        supported = ", ".join(REGISTRIES)
        raise ValueError(f"unsupported registry {name!r} (supported: {supported})")
    section, key_field, reference_field = REGISTRIES[name]
    require_registry_key(source / "_project" / f"{name}.yaml", section, key_field, key)

    items = collect_items(source)
    direct = []
    for item_id, item in items.items():
        if reference_field == "design_rules":
            # Design rules reference tokens from inside each rule (#670).
            refs = [token for rule in (item.get("design_rules") if isinstance(item.get("design_rules"), list) else [])
                    if isinstance(rule, dict)
                    for token in (rule.get("tokens") if isinstance(rule.get("tokens"), list) else [])]
        else:
            refs = item.get(reference_field)
        if isinstance(refs, list) and any(is_registry_scalar(ref) and str(ref) == key for ref in refs):
            direct.append(item_id)
    direct.sort()
    paths = shortest_paths(items, direct, "downstream")

    print(f"registry: {name} {key}")
    print(f"direct references (via {reference_field}):")
    if not direct:
        print("  (none)")
    for item_id in direct:
        print(f"  {item_id} {items[item_id].get('title')} (via {reference_field})")
    print("downstream (transitive):")
    if not paths:
        print("  (none)")
    for path in paths:
        item_id = path[-1]
        via = " -> ".join(path[:-1])
        print(f"  {item_id} {items[item_id].get('title')} (via {via} links.downstream, {len(path) - 1} hops)")


def main() -> None:
    args = sys.argv[1:]
    registry_mode = (len(args) == 3 and args[0] == "--registry") or (
        len(args) == 4 and args[1] == "--registry"
    )
    item_mode = (len(args) == 1 and args[0] != "--registry") or (
        len(args) == 2 and not (args[0] == "--registry" and args[1] in REGISTRIES)
    )
    if not (registry_mode or item_mode):
        print("usage: impact.py [specs_folder] <ITEM-ID>")
        print("       impact.py [specs_folder] --registry <params|errors|logs|metrics|notifications|design> <key>")
        sys.exit(2)
    if registry_mode:
        root = pathlib.Path(args[0]) if len(args) == 4 else pathlib.Path(__file__).resolve().parents[2]
        try:
            registry_impact(root / "yaml", args[-2], args[-1])
        except ValueError as error:
            print(f"ERROR: {error}")
            sys.exit(1)
        return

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
    print("impact candidates (review required):")
    print_item_candidates(items, target, "upstream")
    print_item_candidates(items, target, "downstream")


if __name__ == "__main__":
    main()
