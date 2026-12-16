#!/usr/bin/env python3
"""Report overlaps between parallel change proposals.

Usage:
  python3 proposal_conflicts.py [specs_folder]

Reads every change proposal in yaml/_plans/*.change.yaml (and
archive/*.change.yaml, where applied and rejected proposals are filed) and
considers the active ones (status proposed or approved; applied
and rejected proposals are history). Two active proposals
conflict when they both change the same item, or when one
changes an item the other declares unchanged. The result
depends on approval order, so the overlaps are listed for a
human decision before approval; nothing is resolved
automatically. Registry rows are not referenced structurally
by proposals, so overlaps there cannot be detected here.

Exit code is 1 when conflicts (or unreadable proposals) are
found, 0 when the active proposals are disjoint, and 2 on a
usage error.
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


ACTIVE_STATUSES = ("proposed", "approved")


def proposal_items(data):
    """(changed item ids, unchanged item ids, shape errors)."""
    changed, unchanged, errors = set(), set(), []
    changes = data.get("changes")
    if changes is not None and not isinstance(changes, list):
        errors.append("changes is not a list")
    if isinstance(changes, list):
        for row in changes:
            if isinstance(row, dict) and isinstance(row.get("item"), str):
                item = row["item"]
                # new:<type> entries do not name an existing item,
                # so two proposals adding items never collide here.
                if not item.startswith("new:"):
                    changed.add(item)
    declared = data.get("unchanged")
    if declared is not None and not isinstance(declared, list):
        errors.append("unchanged is not a list")
    if isinstance(declared, list):
        for entry in declared:
            if isinstance(entry, str):
                unchanged.add(entry)
            elif isinstance(entry, dict) and isinstance(entry.get("item"), str):
                unchanged.add(entry["item"])
    return changed, unchanged, errors


def main() -> int:
    args = sys.argv[1:]
    if len(args) > 1:
        print("usage: proposal_conflicts.py [specs_folder]")
        return 2
    root = pathlib.Path(args[0]) if args else pathlib.Path(__file__).resolve().parents[2]
    if not (root / "yaml").is_dir():
        print(f"ERROR: {root}/yaml not found (the split layout specs/yaml + specs/markdown is required)")
        return 1
    plans = root / "yaml" / "_plans"
    proposals = []
    problems = 0
    _paths = []
    if plans.is_dir():
        _paths = sorted(plans.glob("*.change.yaml")) + sorted((plans / "archive").glob("*.change.yaml"))
    for path in _paths:
        try:
            data = load_yaml(path)
        except Exception as error:
            print(f"ERROR: {path.name}: {error}")
            problems += 1
            continue
        if not isinstance(data, dict) or not isinstance(data.get("change"), dict):
            print(f"ERROR: {path.name}: not a change proposal (no change block)")
            problems += 1
            continue
        change = data["change"]
        if change.get("status") not in ACTIVE_STATUSES + ("applied", "rejected"):
            print(f"ERROR: {path.name}: unknown status {change.get('status')!r} (expected proposed, approved, applied or rejected)")
            problems += 1
            continue
        if change.get("status") not in ACTIVE_STATUSES:
            continue
        name = change.get("name") if isinstance(change.get("name"), str) else path.name[: -len(".change.yaml")]
        changed, unchanged, errors = proposal_items(data)
        for error in errors:
            print(f"ERROR: {path.name}: {error}")
            problems += 1
        proposals.append((name, change.get("status"), changed, unchanged))

    conflicts = []
    for name, _status, changed, unchanged in proposals:
        for item in sorted(changed & unchanged):
            conflicts.append(f"{item}: changed and declared unchanged in the same proposal {name}")
    for i, (name_a, _status_a, changed_a, unchanged_a) in enumerate(proposals):
        for name_b, _status_b, changed_b, unchanged_b in proposals[i + 1:]:
            for item in sorted(changed_a & changed_b):
                conflicts.append(f"{item}: changed by both {name_a} and {name_b}")
            for item in sorted(changed_a & unchanged_b):
                conflicts.append(f"{item}: changed by {name_a} but declared unchanged in {name_b}")
            for item in sorted(changed_b & unchanged_a):
                conflicts.append(f"{item}: changed by {name_b} but declared unchanged in {name_a}")

    print(f"active proposals: {len(proposals)}")
    for line in conflicts:
        print(f"CONFLICT: {line}")
    print(f"conflicts: {len(conflicts)}")
    return 1 if conflicts or problems else 0


if __name__ == "__main__":
    sys.exit(main())
