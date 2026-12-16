#!/usr/bin/env python3
"""Record and check approval hashes: detect meaning changes made to
an item after it was approved (issue #560).

Usage:
  python3 approval.py [specs_folder] record [ITEM-ID ...]
  python3 approval.py [specs_folder] check

record writes `approved_hash` into approved items (all of them, or
only the named ones): a hash of the item's meaning fields at approval
time. Bookkeeping fields that do not carry meaning (status, version,
updated, approved_by, approved_at, approved_hash itself, suspect,
owner, tags, pending_confirmations) are excluded, so routine updates
such as a suspect flag, a version bump or clearing a pending
confirmation do not count as a change. The field is edited in
place as text (replaced when present, inserted after approved_at
otherwise, and never after a trailing suspect block) so the rest of
the file's formatting is untouched. Re-approval re-records the hash.

check lists approved items whose current meaning no longer matches
the recorded hash (changed after approval; exit 1) and approved
items with no hash recorded yet (unrecorded; not an error, so
projects that predate this field are not flooded). The same hash is
recomputed by validate.py (judgment warning), checkup.py (report
section) and build_html.py (confirmation digest); keep the copies of
the hash function in sync.
"""
import base64
import datetime
import hashlib
import json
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

# Fields that do not carry the item's meaning, or that change as part
# of routine operation after approval. Everything else (title, body
# fields, ...) is part of the approved meaning. Links are
# excluded: adding a downstream link after approval is routine,
# and upstream changes propagate through suspect instead.
# Pending confirmations are excluded too (#628): they track
# verification work, not the approved meaning, so clearing one
# after approval must not invalidate the hash.
APPROVAL_EXCLUDED = {"status", "version", "updated", "approved_by",
                     "approved_at", "approved_hash", "suspect", "owner", "tags",
                      "links", "created", "pending_confirmations"}


def approval_hash(data):
    """Hash of an item's meaning fields, as recorded at approval."""
    def norm(v):
        if isinstance(v, dict):
            return {(k if isinstance(k, str) else f"{type(k).__name__}:{k}"): norm(x)
                    for k, x in v.items()}
        if isinstance(v, (list, tuple)):
            return [norm(x) for x in v]
        if isinstance(v, (set, frozenset)):
            return sorted((norm(x) for x in v),
                          key=lambda x: json.dumps(x, ensure_ascii=False,
                                                   sort_keys=True, default=str))
        if isinstance(v, (datetime.date, datetime.datetime)):
            return v.isoformat()
        if isinstance(v, bytes):
            return {"__bytes__": base64.b64encode(v).decode("ascii")}
        return v
    payload = {k: norm(v) for k, v in data.items() if k not in APPROVAL_EXCLUDED}
    text = json.dumps(payload, ensure_ascii=False, sort_keys=True,
                      separators=(",", ":"), default=str)
    return hashlib.sha256(text.encode("utf-8")).hexdigest()[:16]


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
        if isinstance(data, dict) and isinstance(data.get("id"), str):
            items[data["id"]] = (data, path)
    return items


HASH_LINE = re.compile(r"^approved_hash:[^\n#]*(#[^\n]*)?$")
SUSPECT_HEAD = re.compile(r"^suspect:")


def _edited_lines(lines, digest):
    """Return the file lines with approved_hash set to digest.

    Replaces an existing top-level approved_hash line (keeping a
    trailing comment), else inserts after approved_at (or
    approved_by), else before a trailing suspect block, else at the
    end of the file.
    """
    new_line = f'approved_hash: "{digest}"'
    for i, line in enumerate(lines):
        m = HASH_LINE.match(line)
        if m:
            comment = f"  {m.group(1)}" if m.group(1) else ""
            return lines[:i] + [new_line + comment] + lines[i + 1:]
    for key in ("approved_at:", "approved_by:"):
        for i, line in enumerate(lines):
            if line.startswith(key):
                return lines[:i + 1] + [new_line] + lines[i + 1:]
    for i, line in enumerate(lines):
        if SUSPECT_HEAD.match(line):
            return lines[:i] + [new_line] + lines[i:]
    trimmed = list(lines)
    while trimmed and trimmed[-1] == "":
        trimmed.pop()
    return trimmed + [new_line, ""]


def cmd_record(items, targets):
    if targets:
        problems = []
        for target in targets:
            if target not in items:
                problems.append(f"unknown item {target}")
            elif items[target][0].get("status") != "approved":
                problems.append(f"{target} is not approved (status: {items[target][0].get('status')}); approve it before recording")
        if problems:
            for p in problems:
                print(f"ERROR: {p}")
            print("nothing was written")
            return 1
        chosen = sorted(dict.fromkeys(targets))
    else:
        chosen = sorted(i for i, (d, _) in items.items() if d.get("status") == "approved")
    if not chosen:
        print("no approved items")
        return 0
    plan = []
    problems = []
    for item_id in chosen:
        data, path = items[item_id]
        if isinstance(data.get("approved_hash"), (dict, list)):
            # A block-style value cannot be replaced line-wise safely.
            problems.append(f"{item_id}: approved_hash is not a plain string; fix it by hand")
            continue
        digest = approval_hash(data)
        if data.get("approved_hash") == digest:
            plan.append((item_id, None))
            continue
        lines = path.read_text(encoding="utf-8").split("\n")
        plan.append((item_id, (path, _edited_lines(lines, digest))))
    if problems:
        for p in problems:
            print(f"ERROR: {p}")
        print("nothing was written")
        return 1
    for item_id, edit in plan:
        if edit is None:
            print(f"unchanged: {item_id}")
            continue
        path, lines = edit
        path.write_text("\n".join(lines), encoding="utf-8")
        print(f"recorded: {item_id}")
    return 0


def cmd_check(items):
    changed, unrecorded = [], []
    for item_id in sorted(items):
        data, _ = items[item_id]
        if data.get("status") != "approved":
            continue
        recorded = data.get("approved_hash")
        if recorded is None:
            unrecorded.append(item_id)
        elif recorded != approval_hash(data):
            changed.append(item_id)
    for item_id in changed:
        print(f"changed: {item_id} (meaning differs from the approved_hash recorded at approval; if this is an approved change-proposal diff reflected as approved, update approved_by/approved_at and re-record without re-approval after the post-reflection review confirms it is within scope, if this is an emergency-fix catch-up, get post-approval and then update approved_by/approved_at and re-record; otherwise update the change proposal (only if nothing has been reflected yet or the reflected part was reverted) or create a separate change proposal for the additional diff and get it approved, or revert the excess, before re-recording)")
    for item_id in unrecorded:
        print(f"unrecorded: {item_id} (no approved_hash yet)")
    if not changed and not unrecorded:
        print("all approved items match their approved_hash")
    print(f"changed {len(changed)}, unrecorded {len(unrecorded)}")
    return 1 if changed else 0


def main(argv):
    args = list(argv)
    specs = pathlib.Path("specs")
    # Accept both `approval.py <specs> record ...` (the other tools'
    # convention) and `approval.py record <specs> ...`.
    if args and args[0] in ("record", "check") and len(args) > 1 \
            and pathlib.Path(args[1]).is_dir():
        specs = pathlib.Path(args.pop(1))
    elif args and not args[0].startswith("-") and pathlib.Path(args[0]).is_dir():
        specs = pathlib.Path(args.pop(0))
    if not args:
        print(__doc__)
        return 1
    command, rest = args[0], args[1:]
    source = specs / "yaml"
    if not source.is_dir():
        print(f"ERROR: {source} is not a folder")
        return 1
    items = collect_items(source)
    if command == "record":
        if any(a.startswith("-") for a in rest):
            print(f"ERROR: unknown option: {next(a for a in rest if a.startswith('-'))}")
            return 1
        return cmd_record(items, rest)
    if command == "check":
        if rest:
            print(f"ERROR: unknown option: {rest[0]}")
            return 1
        return cmd_check(items)
    print(f"ERROR: unknown command: {command}")
    return 1


if __name__ == "__main__":
    sys.exit(main(sys.argv[1:]))
