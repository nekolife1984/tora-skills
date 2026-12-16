#!/usr/bin/env python3
"""Verify generated output against the YAML source of truth.
Usage: python3 check_generated.py [specs_folder] [generated_dir]
Checks (the generator's output, not the source):
  - every source item has exactly one generated file, at the path that
    mirrors its source folder, and no extra item files exist
  - each item file carries its item ID in the frontmatter
  - markdown/index.md exists and links to every item file
Prints POST-BUILD CHECK: OK / NG. Exit 1 on NG.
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

SKIP_DIRS = {"_templates", "_project", "_schemas", "tools", "generated", "_plans"}
SKIP_FILES = {"project.yaml", "glossary.yaml", "params.yaml", "errors.yaml", "logs.yaml", "systems.yaml", "metrics.yaml", "calendars.yaml", "design.yaml", "notifications.yaml"}


def collect_source_items(specs):
    items = {}
    for f in sorted(specs.rglob("*.yaml")):
        rel = f.relative_to(specs)
        if f.name in SKIP_FILES or not SKIP_DIRS.isdisjoint(rel.parts[:-1]):
            continue
        d = yaml.safe_load(f.read_text(encoding="utf-8"))
        if isinstance(d, dict) and d.get("id"):
            items[d["id"]] = pathlib.Path(*rel.parts[:-1]) if len(rel.parts) > 1 else pathlib.Path(".")
    return items


def main() -> None:
    root = pathlib.Path(sys.argv[1]) if len(sys.argv) > 1 else pathlib.Path(__file__).resolve().parents[2]
    if not (root / "yaml").is_dir():
        print(f"ERROR: {root}/yaml not found (the split layout specs/yaml + specs/markdown is required)")
        sys.exit(1)
    specs = root / "yaml"
    gen = pathlib.Path(sys.argv[2]) if len(sys.argv) > 2 else root / "markdown"
    problems: list[str] = []
    source_items = collect_source_items(specs)
    if not source_items:
        problems.append("no source items found in the specs folder")

    expected = {}
    for iid, rel_dir in source_items.items():
        rel = iid if rel_dir == pathlib.Path(".") else f"{rel_dir.as_posix()}/{iid}"
        expected[rel] = iid
    actual = {}
    if gen.exists():
        for p in gen.rglob("*.md"):
            rel = p.relative_to(gen)
            if rel.name == "index.md" and len(rel.parts) == 1:
                continue
            if "_project" in rel.parts:
                continue
            actual[rel.as_posix()[:-3]] = p
    for rel, iid in sorted(expected.items()):
        if rel not in actual:
            problems.append(f"{iid}: generated file {rel}.md is missing")
    for rel in sorted(actual):
        if rel not in expected:
            problems.append(f"{rel}.md: no source item for this generated file")
    for rel, iid in sorted(expected.items()):
        p = actual.get(rel)
        if p is None:
            continue
        text = p.read_text(encoding="utf-8")
        if not text.startswith("---\n"):
            problems.append(f"{iid}: {rel}.md has no frontmatter")
            continue
        fm = text[4:].split("\n---", 1)[0]
        if f"id: {iid}" not in fm.splitlines():
            problems.append(f"{iid}: {rel}.md frontmatter does not carry its item ID")

    idx = gen / "index.md"
    if not idx.exists():
        problems.append("markdown/index.md is missing")
    else:
        targets = set(re.findall(r"\]\(([^)]+)\)", idx.read_text(encoding="utf-8")))
        for rel in sorted(expected):
            if f"{rel}.md" not in targets:
                problems.append(f"{expected[rel]}: not linked from index.md")

    if problems:
        for msg in problems:
            print("NG:", msg)
        print(f"POST-BUILD CHECK: NG ({len(problems)} problems)")
        sys.exit(1)
    print(f"items checked: {len(source_items)} (per-item files, frontmatter IDs, index links)")
    print("POST-BUILD CHECK: OK")


if __name__ == "__main__":
    main()
