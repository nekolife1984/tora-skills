#!/usr/bin/env python3
"""Implementation plan with resumable progress state.
Usage:
  plan.py create <spec_root> <code_dir> <plan_name> [--domain D] [--only ID[,ID...]] [--autonomous | --no-autonomous] [ITEM_ID ...]
  plan.py status <spec_root> <code_dir> <plan_name>
  plan.py mark   <spec_root> <plan_name> <ITEM_ID> <pending|in_progress|done|blocked>
                 [--files a.py,b.py] [--tests TEST-..] [--boundary src/auth,src/users] [--evidence "..."] [--note "..."]
State lives in <spec_root>/plans/<plan_name>.plan.yaml (source of truth for
progress) with a rendered <plan_name>.plan.md beside it. Re-running create
refreshes the scope while preserving recorded progress, so an interrupted
implementation can resume from the first unfinished item. status cross-checks
'done' items against code references and flags mismatches as NEEDS ATTENTION.
--only (or positional item IDs) narrows the plan to those items; their
upstream items are included as context. Re-running create without a scope
reuses the item list recorded in the existing plan file, so a narrowed plan
stays narrow. Unknown item IDs are an error, never silently dropped.
--autonomous allows draft/review items without open questions within the declared scope; create
reuses the recorded mode unless --autonomous or --no-autonomous is given.
"""
import datetime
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

TYPE_ORDER = {"requirement": 0, "specification": 1, "flow": 2, "screen": 3, "interface": 4,
              "data": 5, "nonfunctional": 6, "permission": 7, "state": 8, "job": 9, "deployment": 10, "operation": 11, "design": 12, "decision": 13, "policy": 14, "test": 15}
IMPL_TYPES = {"specification", "flow", "screen", "interface", "data", "design", "test", "permission", "state", "job", "deployment", "operation"}
SKIP_DIRS = {".git", "node_modules", "__pycache__", "generated", ".venv", "venv", "dist", "build"}
STATUSES = ("pending", "in_progress", "done", "blocked", "context")
SPEC_METADATA_FILES = {"project.yaml", "glossary.yaml", "params.yaml", "errors.yaml", "logs.yaml", "systems.yaml", "metrics.yaml", "calendars.yaml", "design.yaml", "notifications.yaml"}
SPEC_SKIP_DIRS = {"_templates", "_project", "_schemas", "tools", "generated", "_plans"}


def source_dir(p):
    if not (p / "yaml").is_dir():
        print(f"ERROR: {p}/yaml not found (the split layout specs/yaml + specs/markdown is required)")
        sys.exit(1)
    return p / "yaml"


def today():
    return datetime.date.today().isoformat()


def load_specs(root):
    items = {}
    for f in sorted(root.rglob("*.yaml")):
        rel_dirs = f.relative_to(root).parts[:-1]
        if f.name in SPEC_METADATA_FILES or SPEC_SKIP_DIRS.intersection(rel_dirs):
            continue
        d = yaml.safe_load(f.read_text(encoding="utf-8"))
        if isinstance(d, dict) and d.get("id"):
            items[d["id"]] = d
    return items


def defined_names(d):
    names = []
    if d.get("type") == "design":
        for c in d.get("classes") or []:
            if isinstance(c, dict) and c.get("name"):
                names.append(str(c["name"]))
        for f in d.get("functions") or []:
            if isinstance(f, dict) and f.get("name"):
                names.append(str(f["name"]))
    if d.get("type") == "data" and d.get("layer") == "physical":
        if d.get("table"):
            names.append(str(d["table"]))
        for f in d.get("fields") or []:
            if isinstance(f, dict) and f.get("column"):
                names.append(str(f["column"]))
    return names


def topo_order(scope):
    deps = {i: {u for u in ((d.get("links") or {}).get("upstream") or []) if u in scope} for i, d in scope.items()}
    done, order = set(), []
    while len(order) < len(scope):
        ready = [i for i in scope if i not in done and deps[i] <= done]
        if not ready:
            ready = [i for i in scope if i not in done]
        ready.sort(key=lambda i: (TYPE_ORDER.get(scope[i].get("type"), 99), i))
        next_id = ready[0]
        order.append(next_id)
        done.add(next_id)
    return order


def plan_path(root, name):
    return root / "_plans" / f"{name}.plan.yaml"


def within_boundary(file, boundary):
    f = str(file).replace("\\", "/").strip("/")
    for b in boundary:
        b = str(b).replace("\\", "/").strip("/")
        if f == b or f.startswith(b + "/"):
            return True
    return False


def render_md(root, name, plan):
    lines = [f"# 実装計画: {plan['plan']['name']}", "",
             f"- 範囲: {plan['plan'].get('scope', {})}",
             f"- コード: {plan['plan'].get('code_dir', '')}",
             f"- 更新日: {plan['plan'].get('updated', '')}", ""]
    if plan["plan"].get("autonomous"):
        lines.insert(-1, "- 自律モード（承認待ち項目を含む）")
    mark = {"pending": " ", "in_progress": "~", "done": "x", "blocked": "!", "context": "-"}
    for e in plan["items"]:
        extra = []
        if e.get("names"):
            extra.append("names (use verbatim): " + ", ".join(e["names"]))
        if e.get("boundary"):
            extra.append("boundary: " + ", ".join(e["boundary"]))
        if e.get("files"):
            extra.append("files: " + ", ".join(e["files"]))
        if e.get("evidence"):
            extra.append("evidence: " + e["evidence"])
        if e.get("note"):
            extra.append(e["note"])
        lines.append(f"- [{mark.get(e['status'], ' ')}] {e['id']} ({e['type']}) {e.get('title', '')}"
                     + (f" — {'; '.join(extra)}" if extra else ""))
    (root / "_plans" / f"{name}.plan.md").write_text("\n".join(lines) + "\n", encoding="utf-8")


def save(root, name, plan):
    plan["plan"]["updated"] = today()
    p = plan_path(root, name)
    p.parent.mkdir(parents=True, exist_ok=True)
    p.write_text(yaml.safe_dump(plan, allow_unicode=True, sort_keys=False), encoding="utf-8")
    render_md(root, name, plan)


def code_texts(code_dir, exclude=None):
    texts = []
    ex = exclude.resolve() if exclude else None
    for f in sorted(code_dir.rglob("*")):
        if f.is_dir() or any(p in SKIP_DIRS for p in f.parts):
            continue
        try:
            if ex is not None:
                rf = f.resolve()
                if rf == ex or ex in rf.parents:
                    continue
            if f.stat().st_size <= 2_000_000:
                texts.append(f.read_text(encoding="utf-8", errors="ignore"))
        except OSError:
            pass
    return texts


def referenced(code_dir, iid, exclude=None):
    pat = re.compile(r"(?<![A-Z0-9-])" + re.escape(iid) + r"(?![A-Z0-9-])")
    return any(pat.search(t) for t in code_texts(code_dir, exclude))


def parse_scope(argv):
    domain, ids = None, []
    av = list(argv)
    for i, a in enumerate(av):
        if a == "--domain" and i + 1 < len(av):
            domain = av[i + 1]
        elif a == "--only" and i + 1 < len(av):
            ids.extend(x for x in av[i + 1].split(",") if x)
        elif a.startswith("--") or (i > 0 and av[i - 1] in ("--domain", "--only")):
            continue
        else:
            ids.append(a)
    return domain, list(dict.fromkeys(ids))


def create_plan(root, code_dir, name, scope_args):
    domain, ids = parse_scope(scope_args)
    items = load_specs(root)
    pf = plan_path(root, name)
    old_plan = {}
    if pf.exists():
        old_plan = yaml.safe_load(pf.read_text(encoding="utf-8")) or {}
    if "--autonomous" in scope_args and "--no-autonomous" in scope_args:
        print("PLAN: NG (--autonomous and --no-autonomous are mutually exclusive)")
        sys.exit(2)
    autonomous = bool((old_plan.get("plan") or {}).get("autonomous", False))
    if "--autonomous" in scope_args:
        autonomous = True
    elif "--no-autonomous" in scope_args:
        autonomous = False
    if not ids:
        ids = list(((old_plan.get("plan") or {}).get("scope") or {}).get("items") or [])
    if domain is None:
        domain = ((old_plan.get("plan") or {}).get("scope") or {}).get("domain")
    wanted = set(ids)
    unknown = sorted(wanted - set(items))
    if unknown:
        print(f"PLAN: NG (unknown item IDs: {', '.join(unknown)})")
        sys.exit(1)
    scope = {i: d for i, d in items.items() if (not wanted or i in wanted) and (not domain or d.get("domain") == domain)}
    if not scope:
        print("PLAN: NG (empty scope)")
        sys.exit(1)
    context_ids = set()
    if wanted:
        frontier = list(wanted)
        while frontier:
            cur = frontier.pop()
            for u in ((items.get(cur, {}).get("links") or {}).get("upstream") or []):
                if u in items and u not in wanted and u not in context_ids:
                    context_ids.add(u)
                    frontier.append(u)
        for u in sorted(context_ids):
            if not domain or items[u].get("domain") == domain:
                scope[u] = items[u]
    old = {e["id"]: e for e in old_plan.get("items", [])}
    entries = []
    for iid in topo_order(scope):
        d = scope[iid]
        e = old.get(iid, {})
        status = e.get("status", "pending")
        reason = ""
        approval_pending = autonomous and d.get("status") in ("draft", "review")
        if d.get("open_questions"):
            status, reason = "blocked", "unresolved open_questions"
        elif d.get("status") != "approved" and not approval_pending:
            status, reason = "blocked", f"not approved (status: {d.get('status')})"
        elif iid in context_ids or d.get("type") not in IMPL_TYPES:
            status = "context"
        elif status == "context" or (status == "blocked"
                                     and (e.get("blocked_reason", "").startswith("not approved (status:")
                                          or e.get("blocked_reason") == "unresolved open_questions")):
            status = "pending"
        tests = sorted(t for t in ((d.get("links") or {}).get("downstream") or [])
                       if t in items and items[t].get("type") == "test")
        entries.append({"id": iid, "type": d.get("type"), "title": d.get("title", ""),
                        "status": status, "blocked_reason": reason,
                        "names": defined_names(d),
                        "tests": tests, "files": e.get("files", []),
                        "boundary": e.get("boundary", []), "evidence": e.get("evidence", ""), "note": e.get("note", "")})
    plan = {"plan": {"name": name, "scope": {"domain": domain, "items": ids},
                     "code_dir": str(code_dir), "autonomous": autonomous, "created": today(), "updated": today()},
            "items": entries}
    save(root, name, plan)
    kept = sum(1 for e in entries if e["id"] in old and old[e["id"]].get("status") in ("done", "in_progress"))
    print(f"PLAN CREATED: {pf} ({len(entries)} items, progress preserved for {kept} started/done items)")


def show_status(root, code_dir, name):
    pf = plan_path(root, name)
    if not pf.exists() and (root / "_plans" / "archive" / f"{name}.plan.yaml").exists():
        pf = root / "_plans" / "archive" / f"{name}.plan.yaml"
    if not pf.exists():
        print(f"PLAN STATUS: no plan file ({pf}). Run create first.")
        sys.exit(1)
    plan = yaml.safe_load(pf.read_text(encoding="utf-8"))
    if (plan.get("plan") or {}).get("autonomous"):
        print("自律モード（承認待ち項目を含む）")
    counts = {s: 0 for s in STATUSES}
    problems = []
    for e in plan["items"]:
        counts[e["status"]] = counts.get(e["status"], 0) + 1
        if e["status"] == "in_progress":
            problems.append(f"INTERRUPTED?: {e['id']} is marked in_progress (inspect its code and tests before continuing)")
        if e["status"] == "done" and e["type"] in IMPL_TYPES and not referenced(code_dir, e["id"], exclude=root.parent):
            problems.append(f"NEEDS ATTENTION: {e['id']} is marked done but has no reference in the code")
        if e["status"] == "done" and e["type"] in IMPL_TYPES and not e.get("evidence"):
            problems.append(f"NO EVIDENCE: {e['id']} is marked done but has no test evidence recorded")
        if e["status"] == "done" and e.get("boundary") and e.get("files"):
            for f in e["files"]:
                if not within_boundary(f, e["boundary"]):
                    problems.append(f"BOUNDARY VIOLATION: {e['id']} file {f} is outside the boundary ({', '.join(e['boundary'])})")
    print(f"PLAN STATUS: done {counts['done']} / total {len(plan['items'])} "
          f"(in_progress {counts['in_progress']}, pending {counts['pending']}, blocked {counts['blocked']}, context {counts.get('context', 0)})")
    _blocked = [e for e in plan["items"] if e["status"] == "blocked"]
    _held_by: dict[str, str] = {}
    if _blocked:
        _specs = load_specs(root)
        _blocked_ids = {e["id"] for e in _blocked}
        _changed = True
        while _changed:
            _changed = False
            for e in plan["items"]:
                if e["status"] != "pending" or e["id"] in _held_by:
                    continue
                for u in ((_specs.get(e["id"], {}).get("links") or {}).get("upstream") or []):
                    if u in _blocked_ids or u in _held_by:
                        _held_by[e["id"]] = u
                        _changed = True
                        break
        print("HELD SCOPE (not implemented in this plan):")
        for e in _blocked:
            print(f"- BLOCKED: {e['id']} ({e.get('blocked_reason', '')})")
        for _hid, _via in _held_by.items():
            print(f"- HELD: {_hid} (waits on {_via})")
    for p in problems:
        print(p)
    nxt = next((e["id"] for e in plan["items"]
                if e["status"] == "pending" and e["id"] not in _held_by), None)
    if nxt:
        print(f"NEXT: {nxt}")
    elif counts["in_progress"] == 0:
        print("NEXT: (none - all finished or blocked)")
    sys.exit(1 if any(p.startswith(("NEEDS ATTENTION", "BOUNDARY VIOLATION", "NO EVIDENCE")) for p in problems) else 0)


def mark_item(root, name, iid, status, av):
    if status not in STATUSES:
        print(f"PLAN MARK: NG (status must be one of {STATUSES})")
        sys.exit(1)
    pf = plan_path(root, name)
    plan = yaml.safe_load(pf.read_text(encoding="utf-8"))
    hit = None
    for e in plan["items"]:
        if e["id"] == iid:
            hit = e
            break
    if hit is None:
        print(f"PLAN MARK: NG ({iid} is not in the plan)")
        sys.exit(1)
    hit["status"] = status
    for i, a in enumerate(av):
        if a == "--files" and i + 1 < len(av):
            hit["files"] = [x for x in av[i + 1].split(",") if x]
        if a == "--tests" and i + 1 < len(av):
            hit["tests"] = [x for x in av[i + 1].split(",") if x]
        if a == "--boundary" and i + 1 < len(av):
            hit["boundary"] = [x for x in av[i + 1].split(",") if x]
        if a == "--evidence" and i + 1 < len(av):
            hit["evidence"] = av[i + 1]
        if a == "--note" and i + 1 < len(av):
            hit["note"] = av[i + 1]
    save(root, name, plan)
    print(f"PLAN MARK: {iid} -> {status}")


def main() -> None:
    cmd = sys.argv[1] if len(sys.argv) > 1 else ""
    if cmd in ("create", "status") and len(sys.argv) >= 5:
        root = source_dir(pathlib.Path(sys.argv[2]))
        code_dir, name = pathlib.Path(sys.argv[3]), sys.argv[4]
        if cmd == "create":
            create_plan(root, code_dir, name, sys.argv[5:])
        else:
            show_status(root, code_dir, name)
    elif cmd == "mark" and len(sys.argv) >= 6:
        root = source_dir(pathlib.Path(sys.argv[2]))
        name, item_id, status = sys.argv[3:6]
        mark_item(root, name, item_id, status, sys.argv[6:])
    else:
        print(__doc__.strip().splitlines()[1])
        sys.exit(2)


if __name__ == "__main__":
    main()
