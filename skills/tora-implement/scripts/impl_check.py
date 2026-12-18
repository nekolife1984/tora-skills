#!/usr/bin/env python3
"""Check implementation traceability: approved spec items vs code references.
Usage: python3 impl_check.py <specs_folder> <code_dir> [--domain DOMAIN] [--autonomous] [ITEM_ID ...]
Rules:
  - Scoped items with unresolved open_questions are always BLOCKED.
  - Scoped items that are not 'approved' are BLOCKED unless --autonomous is
    given for declared draft/review items, which are checked as approval pending.
  - Implementation targets (specification/flow/screen/interface/data/design/permission/state/job) must be
    referenced by ID somewhere under <code_dir>.
  - Test items (test) must also be referenced by ID under <code_dir>.
  - Names defined by eligible design items (classes, functions) and physical
    data items (table, columns) must appear verbatim under <code_dir>.
  - Files under the specs folder never count as evidence, and an ID only
    counts as a whole token (SPEC-AUTH-001 does not match SPEC-AUTH-0011).
  - Requirements, nonfunctional items and decisions are context: listed, not required.
Prints IMPL CHECK: OK / NG. Exit 1 on NG (blocked or missing references).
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

import yaml

IMPL_TYPES = {"specification", "flow", "screen", "interface", "data", "design", "permission", "state", "job", "deployment", "operation"}
SKIP_DIRS = {".git", "node_modules", "__pycache__", "generated", ".venv", "venv", "dist", "build"}

SPEC_METADATA_FILES = {"project.yaml", "glossary.yaml", "params.yaml", "errors.yaml", "logs.yaml", "systems.yaml", "metrics.yaml", "calendars.yaml", "design.yaml", "notifications.yaml"}
SPEC_SKIP_DIRS = {"_templates", "_project", "_schemas", "tools", "generated", "_plans"}


def parse_args(argv):
    args, domain = [], None
    for index, arg in enumerate(argv):
        if arg == "--domain" and index + 1 < len(argv):
            domain = argv[index + 1]
        elif arg.startswith("--") or (index > 0 and argv[index - 1] == "--domain"):
            continue
        else:
            args.append(arg)
    return args, domain, "--autonomous" in argv


def load_items(specs):
    items = {}
    for f in sorted(specs.rglob("*.yaml")):
        rel_dirs = f.relative_to(specs).parts[:-1]
        if f.name in SPEC_METADATA_FILES or SPEC_SKIP_DIRS.intersection(rel_dirs):
            continue
        d = yaml.safe_load(f.read_text(encoding="utf-8"))
        if isinstance(d, dict) and d.get("id"):
            items[d["id"]] = d

    return items


def scan_code(root, code_dir):
    # scan code once; the specs tree itself is never implementation evidence,
    # so files under the specs folder are excluded even if code_dir contains it
    specs_root = root.resolve()
    texts = []
    for f in sorted(code_dir.rglob("*")):
        if f.is_dir() or any(p in SKIP_DIRS for p in f.parts) or f.suffix in (".png", ".jpg", ".ico", ".lock"):
            continue
        try:
            rf = f.resolve()
            if rf == specs_root or specs_root in rf.parents:
                continue
            if f.stat().st_size <= 2_000_000:
                texts.append((f, f.read_text(encoding="utf-8", errors="ignore")))
        except OSError:
            pass

    return texts


def _hit(iid, txt):
    return re.search(r"(?<![A-Z0-9-])" + re.escape(iid) + r"(?![A-Z0-9-])", txt) is not None


def defined_names(d):
    names = []
    if d.get("type") == "design":
        for c in d.get("classes") or []:
            if isinstance(c, dict) and c.get("name"):
                names.append((str(c["name"]), "class"))
        for f in d.get("functions") or []:
            if isinstance(f, dict) and f.get("name"):
                names.append((str(f["name"]), "function"))
    if d.get("type") == "data" and d.get("layer") == "physical":
        if d.get("table"):
            names.append((str(d["table"]), "table"))
        for f in d.get("fields") or []:
            if isinstance(f, dict) and f.get("column"):
                names.append((str(f["column"]), "column"))
    return names


def _name_hit(name, txt):
    return re.search(r"(?<![A-Za-z0-9_])" + re.escape(name) + r"(?![A-Za-z0-9_])", txt) is not None


def classify_items(scope, code_dir, texts, autonomous=False) -> tuple[list[str], list[str], list[str], list[str], list[str], list[str]]:
    blocked: list[str] = []
    approval_pending: list[str] = []
    missing: list[str] = []
    found: list[str] = []
    context: list[str] = []
    missing_names: list[str] = []
    defined: dict[str, tuple[str, set[str]]] = {}
    for iid in sorted(scope):
        d = scope[iid]
        if d.get("open_questions"):
            blocked.append(f"BLOCKED (unresolved open_questions): {iid}")
            continue
        if autonomous and d.get("status") in ("draft", "review"):
            approval_pending.append(f"{iid} (status: {d.get('status')})")
        elif d.get("status") != "approved":
            blocked.append(f"BLOCKED (not approved): {iid} (status: {d.get('status')})")
            continue
        t = d.get("type")
        if t in IMPL_TYPES or t == "test":
            hits = [str(f.relative_to(code_dir)) for f, txt in texts if _hit(iid, txt)]
            if hits:
                found.append(f"{iid} -> {', '.join(hits[:3])}")
            else:
                missing.append(iid)
            for name, kind in defined_names(d):
                if name in defined:
                    defined[name][1].add(iid)
                else:
                    defined[name] = (kind, {iid})
        else:
            context.append(iid)
    for name in sorted(defined):
        kind, iids = defined[name]
        if not any(_name_hit(name, txt) for _, txt in texts):
            missing_names.append(f"{name} ({kind}, defined in {', '.join(sorted(iids))})")

    return blocked, missing, found, context, missing_names, approval_pending


def report_results(blocked, missing, found, context, missing_names, approval_pending):
    for item in approval_pending:
        print("承認待ち (autonomous):", item)
    for b in blocked:
        print(b)
    for m in missing:
        print("MISSING (no code reference):", m)
    for n in missing_names:
        print("MISSING NAME (not in code):", n)
    for f in found:
        print("FOUND:", f)
    if context:
        print("context (no reference required):", ", ".join(context))
    # BLOCKED is a failure, but declared draft/review items are eligible for
    # implementation. Approval pending alone is not a traceability failure.
    if blocked or missing or missing_names:
        print(f"IMPL CHECK: NG ({len(blocked)} blocked, {len(missing)} missing, {len(missing_names)} missing names)")
        sys.exit(1)
    print(f"IMPL CHECK: OK ({len(found)} targets referenced, {len(context)} context items)")


def main() -> None:
    args, domain, autonomous = parse_args(sys.argv[1:])
    if len(args) < 2:
        print("usage: impl_check.py <specs_folder> <code_dir> [--domain DOMAIN] [--autonomous] [ITEM_ID ...]")
        sys.exit(2)
    root, code_dir = pathlib.Path(args[0]), pathlib.Path(args[1])
    wanted = set(args[2:])
    if not (root / "yaml").is_dir():
        print(f"ERROR: {root}/yaml not found (the split layout specs/yaml + specs/markdown is required)")
        sys.exit(1)
    specs = root / "yaml"
    items = load_items(specs)
    scope = {i: d for i, d in items.items()
             if (not wanted or i in wanted) and (not domain or d.get("domain") == domain)}
    if wanted:
        for w in sorted(wanted - set(items)):
            print(f"UNKNOWN: {w} (not in specs)")
        if wanted - set(items):
            print("IMPL CHECK: NG")
            sys.exit(1)
    if not scope:
        print("IMPL CHECK: NG (empty scope)")
        sys.exit(1)

    texts = scan_code(root, code_dir)
    report_results(*classify_items(scope, code_dir, texts, autonomous))


if __name__ == "__main__":
    main()
