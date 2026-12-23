#!/usr/bin/env python3
"""Assemble the material pack for a semantic (AI) conformance check of one item.
Usage: python3 semantic_prep.py <specs_folder> <code_dir> <ITEM-ID>
Prints, for the item: its full YAML, the registry entries it references
(params / errors / logs / metrics / notifications / design tokens,
resolved to their definitions), a
per-reference checklist for those references, the downstream
TEST items, files recorded in implementation plans, and code files that
mention the item ID. Read-only; the judgment itself is the AI's job
(see references/semantic-check.md).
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

SKIP_FILES = ("project.yaml", "glossary.yaml", "params.yaml", "errors.yaml", "logs.yaml", "systems.yaml", "metrics.yaml", "calendars.yaml", "design.yaml", "notifications.yaml")
SKIP_PARTS = ("_templates", "_schemas", "_project", "tools", "generated", "_plans")
SKIP_CODE_DIRS = {".git", "node_modules", "__pycache__", ".venv", "venv", "dist", "build", "generated"}


def load_items(src):
    items = {}
    for f in sorted(src.rglob("*.yaml")):
        rel_dirs = f.relative_to(src).parts[:-1]
        if f.name in SKIP_FILES or any(p in rel_dirs for p in SKIP_PARTS):
            continue
        try:
            d = yaml.safe_load(f.read_text(encoding="utf-8"))
        except Exception:
            continue
        if isinstance(d, dict) and d.get("id"):
            items[d["id"]] = d

    return items


def load_registry(src, fname, top, key):
    p = src / "_project" / fname
    if not p.exists():
        return {}
    data = yaml.safe_load(p.read_text(encoding="utf-8")) or {}
    return {e[key]: e for e in data.get(top, []) if isinstance(e, dict) and key in e}


def _registry_refs(src, item):
    return [("params", load_registry(src, "params.yaml", "parameters", "name"), item.get("uses_params") or []),
            ("errors", load_registry(src, "errors.yaml", "errors", "code"), item.get("error_codes") or []),
            ("logs", load_registry(src, "logs.yaml", "logs", "event"), item.get("log_events") or []),
            ("metrics", load_registry(src, "metrics.yaml", "metrics", "name"), item.get("metric_events") or []),
            ("notifications", load_registry(src, "notifications.yaml", "notifications", "event"), item.get("notification_events") or []),
            ("design", load_registry(src, "design.yaml", "tokens", "name"),
             [token for rule in (item.get("design_rules") if isinstance(item.get("design_rules"), list) else [])
              if isinstance(rule, dict)
              for token in (rule.get("tokens") if isinstance(rule.get("tokens"), list) else [])])]


def print_registries(src, item):
    print("## Resolved registry entries")
    regs = _registry_refs(src, item)
    any_reg = False
    for label, table, refs in regs:
        for ref in refs:
            any_reg = True
            e = table.get(ref)
            print(f"- [{label}] {ref}: {e if e else 'NOT REGISTERED'}")
    if not any_reg:
        print("- (none referenced)")
    print()


def print_reference_checklist(src, item):
    print("## Registry reference checklist")
    regs = _registry_refs(src, item)
    rows = [(label, ref) for label, _table, refs in regs for ref in refs]
    if not rows:
        print("- (no registry references)")
        print()
        return
    for label, ref in rows:
        print(f"- [{label}] {ref}: record the implementation location and the condition for this value, one row per reference")
    for label, _table, refs in regs:
        # Design tokens are bound to their rule in design_rules, so
        # the condition for each token is already stated there (#670).
        if label != "design" and len(refs) >= 2:
            print(f"- NOTE: this item references {len(refs)} [{label}] values. If the item does not state which condition uses which value, report that as an ambiguity.")
    print()


def print_policies(items, target, item):
    print("## Policies")
    pols = [d for d in items.values() if d.get("type") == "policy"]
    linked = [d for d in pols if target in ((d.get("links") or {}).get("downstream") or [])
              or target in ((d.get("links") or {}).get("upstream") or [])
              or d["id"] in ((item.get("links") or {}).get("upstream") or [])
              or d["id"] in ((item.get("links") or {}).get("downstream") or [])]
    for d in sorted(linked, key=lambda x: x["id"]):
        print(f"### {d['id']} {d.get('title', '')} (linked, status: {d.get('status')})")
        print(yaml.safe_dump(d, allow_unicode=True, sort_keys=False).rstrip())
    others = [d for d in pols if d not in linked and d.get("status") == "approved"]
    for d in sorted(others, key=lambda x: x["id"]):
        print(f"- {d['id']} {d.get('title', '')} / scope: {d.get('scope')} (judge applicability from the scope)")
    if not pols:
        print("- (no policies defined)")
    print()


def print_downstream_tests(items, target):
    print("## Downstream TEST items")
    tests = [d for d in items.values() if d.get("type") == "test" and (d.get("target") == target or target in ((d.get("links") or {}).get("upstream") or []))]
    if not tests:
        print("- (none)")
    for d in sorted(tests, key=lambda x: x["id"]):
        print(f"- {d['id']} {d.get('title', '')} (target: {d.get('target')})")
        for s in d.get("steps") or []:
            print(f"  - action: {s.get('action')} / expected: {s.get('expected')}")
    print()
    return tests


def print_plan_files(src, target):
    print("## Files recorded in plans")
    plan_files = []
    plans_dir = src / "_plans"
    if plans_dir.is_dir():
        for pf in sorted(plans_dir.glob("*.plan.yaml")) + sorted((plans_dir / "archive").glob("*.plan.yaml")):
            plan = yaml.safe_load(pf.read_text(encoding="utf-8")) or {}
            for e in plan.get("items", []):
                if e.get("id") == target and e.get("files"):
                    plan_files += list(e["files"])
    for f in plan_files:
        print(f"- {f}")
    if not plan_files:
        print("- (none recorded)")


def code_mentions(code_dir, target):
    return code_mentions_many(code_dir, [target])[target]


def code_mentions_many(code_dir, targets):
    found = {target: [] for target in targets}
    if code_dir.is_dir():
        for f in sorted(code_dir.rglob("*")):
            if not f.is_file() or any(p in SKIP_CODE_DIRS for p in f.parts):
                continue
            try:
                text = f.read_text(encoding="utf-8")
            except Exception:
                continue
            for target in found:
                if target in text:
                    found[target].append(str(f.relative_to(code_dir)))
    return found


def print_code_paths(found):
    for rel in found:
        print(f"- {rel}")
    if not found:
        print("- (none)")


def main() -> None:
    args = [a for a in sys.argv[1:] if not a.startswith("--")]
    if len(args) < 3:
        print("usage: semantic_prep.py <specs_folder> <code_dir> <ITEM-ID>")
        sys.exit(2)
    root, code_dir, target = pathlib.Path(args[0]), pathlib.Path(args[1]), args[2]
    if not (root / "yaml").is_dir():
        print(f"ERROR: {root}/yaml not found (the split layout specs/yaml + specs/markdown is required)")
        sys.exit(1)
    src = root / "yaml"
    items = load_items(src)
    if target not in items:
        print(f"UNKNOWN: {target} (not in specs)")
        sys.exit(1)
    item = items[target]

    print(f"# Semantic check material: {target} {item.get('title', '')}")
    print(f"- type: {item.get('type')} / status: {item.get('status')} / domain: {item.get('domain')} / component: {item.get('component')}")
    print()
    print("## Item (source of truth)")
    print(yaml.safe_dump(item, allow_unicode=True, sort_keys=False).rstrip())
    print()
    print_registries(src, item)
    print_reference_checklist(src, item)
    print_policies(items, target, item)
    tests = print_downstream_tests(items, target)
    print_plan_files(src, target)
    print()
    print(f"## Code files mentioning {target}")
    mentions = code_mentions_many(code_dir, [target] + [test["id"] for test in tests])
    print_code_paths(mentions[target])
    for test in sorted(tests, key=lambda item: item["id"]):
        test_id = test["id"]
        found = mentions[test_id]
        print()
        print(f"## Code files mentioning {test_id}")
        print_code_paths(found)


if __name__ == "__main__":
    main()
