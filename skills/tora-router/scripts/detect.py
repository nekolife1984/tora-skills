#!/usr/bin/env python3
"""Detect the state of a spec project, to support routing decisions.
Usage: python3 detect.py <project_root>
Read-only. Prints PROJECT STATE lines: specs presence, item counts by status,
open questions, generated output presence, and implementation plans progress.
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

SKIP_FILES = {"project.yaml", "glossary.yaml", "params.yaml", "errors.yaml", "logs.yaml", "systems.yaml", "metrics.yaml", "calendars.yaml", "design.yaml", "notifications.yaml"}
SKIP_DIRS = {"_templates", "_project", "_schemas", "tools", "generated", "_plans"}


def load_items(src):
    items = {}
    for f in sorted(src.rglob("*.yaml")):
        rel_dirs = f.relative_to(src).parts[:-1]
        if f.name in SKIP_FILES or SKIP_DIRS.intersection(rel_dirs):
            continue
        try:
            d = yaml.safe_load(f.read_text(encoding="utf-8"))
        except Exception:
            continue
        if isinstance(d, dict) and d.get("id"):
            items[d["id"]] = d

    return items


def summarize_items(items) -> tuple[dict, int, int]:
    by_status: dict = {}
    oq_total, oq_approved = 0, 0
    for d in items.values():
        status = d.get("status")
        by_status[status] = by_status.get(status, 0) + 1
        n = len(d.get("open_questions") or [])
        oq_total += n
        if status == "approved":
            oq_approved += n
    return by_status, oq_total, oq_approved


def summarize_plans(src):
    plans_dir = src / "_plans"
    plans = []
    if plans_dir.exists():
        for pf in sorted(plans_dir.glob("*.plan.yaml")):
            try:
                plan = yaml.safe_load(pf.read_text(encoding="utf-8")) or {}
                es = plan.get("items", [])
                done = sum(1 for e in es if e.get("status") == "done")
                plans.append(f"{pf.stem.replace('.plan', '')}: done {done}/{len(es)}")
            except Exception:
                pass
    return plans


def main() -> None:
    root = pathlib.Path(sys.argv[1]) if len(sys.argv) > 1 else pathlib.Path(".")
    specs = root / "specs"
    if not specs.exists():
        print("PROJECT STATE: specs missing")
        print("ROUTE HINT: tora-project-init (no spec project here yet)")
        sys.exit(0)

    if not (specs / "yaml").is_dir():
        print("PROJECT STATE: specs/yaml missing (the split layout specs/yaml + specs/markdown is required)")
        print("ROUTE HINT: tora-project-init (migrate the project to the split layout)")
        sys.exit(0)
    src = specs / "yaml"
    items = load_items(src)
    by_status, oq_total, oq_approved = summarize_items(items)
    print(f"PROJECT STATE: specs present, items {len(items)} "
          f"(approved {by_status.get('approved', 0)}, draft {by_status.get('draft', 0)}, "
          f"review {by_status.get('review', 0)}, deprecated {by_status.get('deprecated', 0)})")
    print(f"OPEN QUESTIONS: {oq_total} total, {oq_approved} on approved items")
    gen = specs / "markdown" / "index.md"
    print("GENERATED:", "present" if gen.exists() else "missing")

    plans = summarize_plans(src)
    print("PLANS:", "; ".join(plans) if plans else "none")

    hints = []
    if oq_approved:
        hints.append("tora-validate (approved items still carry open questions)")
    if by_status.get("draft") or by_status.get("review"):
        hints.append("tora-author (unapproved items exist; implementation needs approved items)")
    if not gen.exists() and items:
        hints.append("tora-build (no generated documents yet)")
    if plans:
        hints.append("tora-implement (an implementation plan exists; check its progress for resuming)")
    print("ROUTE HINTS:", "; ".join(hints) if hints else "(no specific hint from state)")


if __name__ == "__main__":
    main()
