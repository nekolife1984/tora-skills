#!/usr/bin/env python3
"""Manage suspect flags: downstream items that need re-confirmation
after an upstream item changed.

Usage:
  python3 suspect.py [specs_folder] list
  python3 suspect.py [specs_folder] mark <ITEM-ID> [--date YYYY-MM-DD] [--via TEXT]
  python3 suspect.py [specs_folder] clear <ITEM-ID> [--from ITEM-ID]
  python3 suspect.py [specs_folder] suggest

mark appends a `suspect` entry to every direct downstream item of the
given item (skipping items already flagged for it). Entries are appended
as a block at the end of the item file; a hand-written suspect block
that is not the last block of the file, or one written in flow style,
is reported instead of edited. clear removes entries again once the
downstream item has been checked; record the confirmation in the
change proposal that caused the flag.

suggest prints, for each flag, whether it is a candidate for clearing
without re-confirmation. A flag is a candidate only when the upstream
change committed on the day the flag was set (its `since` date) touched
prose fields only (title, description, summary, rationale) plus
bookkeeping fields (version, updated, approved_by, approved_at), as
seen in the git history of the upstream item file. Anything else --
structural fields, a later upstream change, no git history, or no
upstream commit on the flag date -- keeps the flag for re-confirmation.
suggest never edits files; clear a candidate with `clear` and record
the printed reason in the change proposal.
"""
import datetime
import pathlib
import re
import shlex
import subprocess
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

TOP_KEY = re.compile(r"^[A-Za-z_][A-Za-z0-9_]*:")
SUSPECT_HEAD = re.compile(r"^suspect:[ \t]*(#.*)?$")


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
            items[data["id"]] = (data, path)
    return items


def find_block(lines):
    """Locate a block-style top-level `suspect:` block.

    Returns (head_index, end_index, entry_indent) or None when there is
    no suspect key. Raises ValueError when the block cannot be edited
    safely (flow style, or another top-level key follows it).
    """
    head = None
    for i, line in enumerate(lines):
        if line.startswith("suspect:"):
            if not SUSPECT_HEAD.match(line):
                raise ValueError("suspect is written in flow style; rewrite it as a block list before using this tool")
            head = i
            break
    if head is None:
        return None
    indent = "  "
    indent_found = False
    for j in range(head + 1, len(lines)):
        line = lines[j]
        if TOP_KEY.match(line):
            raise ValueError("the suspect block is not the last block of the file; move it to the end before using this tool")
        m = re.match(r"^(\s*)- ", line)
        if m and not indent_found:
            indent = m.group(1)
            indent_found = True
    return head, len(lines), indent


def entry_lines(indent, item_id, since, via):
    out = [f"{indent}- item: {item_id}", f"{indent}  since: {since}"]
    if via:
        needs_quote = any(c in via for c in ":#{}[],&*?|-<>=!%@`\"'") or via != via.strip()
        if needs_quote:
            via = "'" + via.replace("'", "''") + "'"
        out.append(f"{indent}  via: {via}")
    return out


def cmd_list(items):
    found = False
    for item_id in sorted(items):
        data, _ = items[item_id]
        sus = data.get("suspect")
        if not isinstance(sus, list):
            continue
        for e in sus:
            if isinstance(e, dict) and e.get("item"):
                found = True
                extra = f", since {e['since']}" if e.get("since") else ""
                extra += f", via {e['via']}" if e.get("via") else ""
                print(f"{item_id}: flagged for {e['item']}{extra}")
    if not found:
        print("no suspect flags")
    return 0


def cmd_mark(items, target, since, via):
    if target not in items:
        print(f"ERROR: unknown item {target}")
        return 1
    data, _ = items[target]
    downstream = [str(d) for d in ((data.get("links") or {}).get("downstream") or []) if str(d) in items]
    if not downstream:
        print(f"{target}: no downstream items")
        return 0
    plan = []
    problems = []
    for down_id in downstream:
        ddata, dpath = items[down_id]
        sus = ddata.get("suspect")
        if sus is not None and (not isinstance(sus, list) or any(not isinstance(e, dict) for e in sus)):
            problems.append(f"{down_id}: suspect is not a list of entries; fix it by hand")
            continue
        if isinstance(sus, list) and any(e.get("item") == target for e in sus):
            plan.append((down_id, dpath, None))
            continue
        text = dpath.read_text(encoding="utf-8")
        lines = text.split("\n")
        try:
            block = find_block(lines)
        except ValueError as error:
            problems.append(f"{down_id}: {error}")
            continue
        plan.append((down_id, dpath, (lines, block)))
    if problems:
        for p in problems:
            print(f"ERROR: {p}")
        print("nothing was written")
        return 1
    marked, skipped = [], []
    for down_id, dpath, prep in plan:
        if prep is None:
            skipped.append(down_id)
            continue
        lines, block = prep
        if block is None:
            while lines and lines[-1] == "":
                lines.pop()
            lines += ["suspect:"] + entry_lines("  ", target, since, via) + [""]
        else:
            _, _, indent = block
            while lines and lines[-1] == "":
                lines.pop()
            lines += entry_lines(indent, target, since, via) + [""]
        dpath.write_text("\n".join(lines), encoding="utf-8")
        marked.append(down_id)
    for d in marked:
        print(f"marked: {d}")
    for d in skipped:
        print(f"already flagged: {d}")
    return 0


def cmd_clear(items, target, from_id):
    if target not in items:
        print(f"ERROR: unknown item {target}")
        return 1
    data, path = items[target]
    sus = data.get("suspect")
    if not isinstance(sus, list) or not sus:
        print(f"{target}: no suspect flags")
        return 0
    if any(not isinstance(e, dict) or not e.get("item") for e in sus):
        print(f"ERROR: {target}: suspect entries are malformed; fix them by hand")
        return 1
    text = path.read_text(encoding="utf-8")
    lines = text.split("\n")
    try:
        block = find_block(lines)
    except ValueError as error:
        print(f"ERROR: {target}: {error}")
        return 1
    if block is None:
        print(f"ERROR: {target}: suspect data found but no block in the file; fix it by hand")
        return 1
    head, end, indent = block
    starts = [j for j in range(head + 1, end)
              if lines[j].startswith(f"{indent}- ")]
    if len(starts) != len(sus):
        print(f"ERROR: {target}: could not match the suspect block to its entries; fix it by hand")
        return 1
    chunks = [(start, stop, entry["item"])
              for start, stop, entry in zip(starts, starts[1:] + [end], sus)]
    remove = [c for c in chunks if from_id is None or c[2] == from_id]
    if not remove:
        print(f"{target}: no suspect flag from {from_id}")
        return 0
    drop = set()
    for start, stop, _ in remove:
        drop.update(range(start, stop))
    kept = [ln for i, ln in enumerate(lines) if i not in drop]
    cleared = [c[2] for c in remove]
    if len(remove) == len(chunks):
        kept = [ln for i, ln in enumerate(kept) if i != head]
    path.write_text("\n".join(kept), encoding="utf-8")
    for c in cleared:
        print(f"cleared: {target} (was flagged for {c})")
    return 0


PROSE_FIELDS = {"title", "description", "summary", "rationale"}
BOOKKEEPING_FIELDS = {"version", "updated", "approved_by", "approved_at", "approved_hash"}


def _git(cwd, *args):
    try:
        r = subprocess.run(["git", "-C", str(cwd), *args],
                           capture_output=True, text=True, encoding="utf-8",
                           errors="replace")
    except OSError:
        return None
    return r.stdout if r.returncode == 0 else None


def _changed_fields(old, new):
    def differs(a, b):
        # 1 == True == 1.0 in Python; a type change is a change,
        # including inside nested structures.
        if type(a) is not type(b):
            return True
        if isinstance(a, dict):
            return (len(a) != len(b)
                    or any(k not in b or differs(v, b[k]) for k, v in a.items()))
        if isinstance(a, list):
            return len(a) != len(b) or any(differs(x, y) for x, y in zip(a, b))
        return a != b
    keys = set(old) | set(new)
    return sorted(k for k in keys if differs(old.get(k), new.get(k)))


def _judge_flag(items, down_id, entry):
    """Return (is_candidate, reason) for one suspect entry."""
    up_id = entry.get("item")
    if up_id not in items:
        return False, f"上流 {up_id} が見つからない"
    since = entry.get("since")
    if isinstance(since, datetime.date):
        since = since.isoformat()
    if not isinstance(since, str) or not re.fullmatch(r"\d{4}-\d{2}-\d{2}", since):
        return False, "印の日（since）が無いか日付でない"
    _, up_path = items[up_id]
    root = _git(up_path.parent, "rev-parse", "--show-toplevel")
    if root is None:
        return False, "git履歴が無い（リポジトリ外か未コミット）"
    root = pathlib.Path(root.strip())
    try:
        rel = up_path.resolve().relative_to(root.resolve()).as_posix()
    except ValueError:
        return False, "上流ファイルがgitリポジトリの外にある"
    # An uncommitted upstream change is not in the history yet, so
    # the flag cannot be judged until it is committed.
    dirty = _git(root, "status", "--porcelain", "--", f":(literal){rel}")
    if dirty is None:
        return False, "上流ファイルの状態を確認できない"
    if dirty.strip():
        return False, "上流ファイルに未コミットの変更がある（コミット後に再実行）"
    # --first-parent: a merge must not let the baseline version come
    # from a side branch that already carries a structural change.
    # Commit timestamps are converted to this machine's local date:
    # `since` is a local date, while a committer timezone (GitHub
    # merges are UTC) can shift %cd by a day and hide a structural
    # change committed on the flag date.
    log = _git(root, "log", "--first-parent", "--format=%H %ct",
               "--", f":(literal){rel}")
    if log is None:
        return False, "git履歴を読めない"
    commits = []
    for line in log.splitlines():
        parts = line.split()
        if len(parts) == 2 and parts[1].isdigit():
            date = datetime.datetime.fromtimestamp(int(parts[1])).date().isoformat()
            commits.append((parts[0], date))  # newest first
    if any(date > since for _, date in commits):
        return False, "印を付けた後に上流がさらに変更されている"
    on_day = [c for c, date in commits if date == since]
    if not on_day:
        return False, "印を付けた日に上流の変更コミットが無い（未コミットか日付のずれ）"
    before = [c for c, date in commits if date < since]
    # Committer dates are normally monotonic along the history. If a
    # commit dated before the flag appears ahead of the flag-date
    # commit, the baseline could come from a descendant and hide a
    # structural change, so do not judge.
    first_on_day = next(i for i, (_, date) in enumerate(commits) if date == since)
    if any(date < since for _, date in commits[:first_on_day]):
        return False, "上流のコミット日付が履歴順に単調でない"
    if not before:
        return False, "印を付けた日より前の上流の版が無い"
    old_text = _git(root, "show", f"{before[0]}:{rel}")
    new_text = _git(root, "show", f"{on_day[0]}:{rel}")
    if old_text is None or new_text is None:
        return False, "上流の変更前後の版を読めない"
    try:
        old = yaml.load(old_text, Loader=UniqueKeyLoader)
        new = yaml.load(new_text, Loader=UniqueKeyLoader)
    except Exception:
        return False, "上流の変更前後の版をYAMLとして読めない"
    if not isinstance(old, dict) or not isinstance(new, dict):
        return False, "上流の変更前後の版が項目の形でない"
    changed = _changed_fields(old, new)
    structural = [k for k in changed
                  if k not in PROSE_FIELDS and k not in BOOKKEEPING_FIELDS]
    if structural:
        return False, f"上流の構造欄が変わっている（{', '.join(structural)}）"
    if not any(k in PROSE_FIELDS for k in changed):
        return False, "上流の文言の変更が確認できない"
    return True, (f"上流ファイルの変更は文言のみ（{', '.join(changed)}、"
                  f"印を付けた日 {since} の変更、最新コミット {on_day[0][:7]}）")


def cmd_suggest(items, specs):
    found = False
    malformed = False
    for down_id in sorted(items):
        data, _ = items[down_id]
        sus = data.get("suspect")
        if sus is None:
            continue
        if not isinstance(sus, list) or any(
                not isinstance(e, dict) or not e.get("item") for e in sus):
            print(f"ERROR: {down_id}: suspect entries are malformed; fix them by hand")
            malformed = True
            continue
        for entry in sus:
            found = True
            candidate, reason = _judge_flag(items, down_id, entry)
            label = "candidate" if candidate else "keep"
            line = f"{label}: {down_id} (flagged for {entry['item']}): {reason}"
            if candidate:
                # --from matters: clearing without it would also drop
                # flags from other upstream items that must stay.
                line += f"; clear with: suspect.py {shlex.quote(str(specs))} clear {down_id} --from {entry['item']}"
            print(line)
    if not found and not malformed:
        print("no suspect flags")
    return 1 if malformed else 0


def main(argv):
    args = list(argv)
    specs = pathlib.Path("specs")
    if args and not args[0].startswith("-") and pathlib.Path(args[0]).is_dir():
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
    if command == "list":
        return cmd_list(items)
    if command == "suggest":
        if rest:
            print(f"ERROR: unknown option: {rest[0]}")
            return 1
        return cmd_suggest(items, specs)
    if command == "mark":
        if not rest:
            print("ERROR: mark needs an item id")
            return 1
        target = rest[0]
        since = datetime.date.today().isoformat()
        via = None
        opts = rest[1:]
        while opts:
            if opts[0] == "--date" and len(opts) > 1:
                try:
                    since = datetime.date.fromisoformat(opts[1]).isoformat()
                except ValueError:
                    print(f"ERROR: not a date: {opts[1]}")
                    return 1
                opts = opts[2:]
            elif opts[0] == "--via" and len(opts) > 1:
                via = opts[1]
                opts = opts[2:]
            else:
                print(f"ERROR: unknown option: {opts[0]}")
                return 1
        return cmd_mark(items, target, since, via)
    if command == "clear":
        if not rest:
            print("ERROR: clear needs an item id")
            return 1
        target = rest[0]
        from_id = None
        opts = rest[1:]
        while opts:
            if opts[0] == "--from" and len(opts) > 1:
                from_id = opts[1]
                opts = opts[2:]
            else:
                print(f"ERROR: unknown option: {opts[0]}")
                return 1
        return cmd_clear(items, target, from_id)
    print(f"ERROR: unknown command: {command}")
    return 1


if __name__ == "__main__":
    sys.exit(main(sys.argv[1:]))
