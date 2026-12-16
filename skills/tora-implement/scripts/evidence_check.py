#!/usr/bin/env python3
"""Check that semantic-check evidence locations still exist in the code.
Usage: python3 evidence_check.py <specs_folder> <code_dir>
Rules:
  - Reads the semantic-check reports at specs/yaml/_plans/*-semantic-check.md
  (the current round only; finished reports move to _plans/archive/).
    Finding no report is NG: the tool runs right after a report is written,
    so zero reports means a wrong path or file name, not success.
  - Condition tables are identified by a header whose cells are exactly
    条件 and 判定 (leading whitespace on a line is allowed). A report with
    no condition table at all is NG. A table without
    a 根拠箇所 (evidence locations) column is NG: old-format reports must be
    rewritten, never silently skipped. Every data row must have exactly as
    many cells as the header; a row missing cells is NG.
  - In the 根拠箇所 cell, locations are written exactly as
    "<path>: <function>()" separated by "; " (the spaces are part of the
    notation), or （なし） when no location could be examined.
  - A location is valid when the file exists under <code_dir> and the
    function is defined there. Paths must be relative and stay inside
    <code_dir> after resolution (no absolute paths, no "..", no symlink
    escapes). For a qualified name in a non-Python file, the full string or
    every part of it must appear as a token. For Python files the defined names are collected with ast, so
    a "def" inside a string, an argument name or a comment never counts.
    The recorded name must equal a defined qualified name exactly
    (Class.method for a method, outer.inner for a nested function); a bare
    name matches a top-level definition only. For other files
    the name must appear as a whole token; per-language definition parsing
    is out of scope, so for non-Python files this is a staleness check on
    the record (the same convention as impl_check), not a definition proof.
  - A condition judged 充足 (satisfied) must record at least one valid
    location; 根拠を示せない条件を充足にはできない.
  - This checks that the record points at real code. It does not judge
    whether the implementation is correct; that stays the semantic check's
    AI judgement, which is an opinion, not proof.
Prints EVIDENCE CHECK: OK / NG on every path, including usage and layout
errors. Exit 1 on NG.
"""
import ast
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
from typing import NoReturn


def fail(msg: str) -> NoReturn:
    print(f"ERROR: {msg}")
    print("EVIDENCE CHECK: NG")
    sys.exit(1)


def valid_func(func):
    if not func.endswith("()"):
        return False
    for part in func[:-2].split("."):
        if not part or part[0].isdigit():
            return False
        if not part.replace("$", "").isidentifier() and set(part) != {"$"}:
            return False
    return True


def cells(line):
    s = line.strip()
    if s.startswith("|"):
        s = s[1:]
    trailing = s.endswith("|") and not s.endswith("\\|")
    parts, cur, i = [], "", 0
    while i < len(s):
        if s[i] == "\\" and i + 1 < len(s) and s[i + 1] == "|":
            cur += "|"
            i += 2
        elif s[i] == "|":
            parts.append(cur)
            cur = ""
            i += 1
        else:
            cur += s[i]
            i += 1
    parts.append(cur)
    if trailing:
        parts.pop()
    return [c.strip() for c in parts]


def is_separator(cs, ncols):
    return len(cs) == ncols and all(re.fullmatch(r":?-+:?", c) for c in cs)


def token_in(text, name):
    return re.search(r"(?<![\w.$])" + re.escape(name) + r"(?![\w.$])", text) is not None


def defined_names(f):
    tree = ast.parse(f.read_bytes())
    names = set()
    stack = [(tree.body, "")]
    while stack:
        body, prefix = stack.pop()
        for node in body:
            if isinstance(node, (ast.FunctionDef, ast.AsyncFunctionDef)):
                q = prefix + node.name
                names.add(q)
                stack.append((node.body, q + "."))
            elif isinstance(node, ast.ClassDef):
                stack.append((node.body, prefix + node.name + "."))
            else:
                stack.append((list(ast.iter_child_nodes(node)), prefix))
    return names


_py_cache: dict[pathlib.Path, set[str] | None] = {}


def check_function(f, name):
    """Return '' when the function is confirmed, else a short reason."""
    if f.suffix == ".py":
        if f not in _py_cache:
            try:
                _py_cache[f] = defined_names(f)
            except (SyntaxError, ValueError, RuntimeError):
                _py_cache[f] = None
            except OSError as e:
                return f"根拠ファイルを読めません（{e.strerror or e}）"
        names = _py_cache[f]
        if names is None:
            return "Pythonファイルとして解析できないため、関数の定義を確認できません"
        return "" if name in names else "関数が見つかりません"
    try:
        text = f.read_text(encoding="utf-8", errors="replace")
    except OSError as e:
        return f"根拠ファイルを読めません（{e.strerror or e}）"
    if token_in(text, name):
        return ""
    if "." in name and all(token_in(text, part) for part in name.split(".")):
        return ""
    return "関数が見つかりません"


def lead_width(ln):
    w = 0
    for ch in ln:
        if ch == " ":
            w += 1
        elif ch == "\t":
            w += 4 - (w % 4)
        else:
            break
    return w


def excluded_lines(lines):
    excluded = set()
    in_fence = False
    fence_char, fence_len = "", 0
    in_comment = False
    in_indented = False
    prev_blank = True
    for j, ln in enumerate(lines):
        st = ln.strip()
        w = lead_width(ln)
        content = ln.lstrip(" \t")
        if in_fence:
            excluded.add(j)
            if w <= 3 and st and set(st) == {fence_char} and len(st) >= fence_len:
                in_fence = False
            prev_blank = False
            continue
        if in_comment:
            excluded.add(j)
            if "-->" in ln:
                in_comment = False
            prev_blank = False
            continue
        if in_indented:
            if not st or w >= 4:
                excluded.add(j)
                prev_blank = not st
                continue
            in_indented = False
        m = re.match(r"(`{3,}|~{3,})", content) if w <= 3 else None
        if m and not (m.group(1)[0] == "`" and "`" in content[len(m.group(1)):]):
            in_fence = True
            fence_char, fence_len = m.group(1)[0], len(m.group(1))
            excluded.add(j)
            prev_blank = False
            continue
        if prev_blank and st and w >= 4:
            in_indented = True
            excluded.add(j)
            prev_blank = False
            continue
        if content.startswith("<!--"):
            excluded.add(j)
            if "-->" not in ln.split("<!--", 1)[1]:
                in_comment = True
            prev_blank = False
            continue
        prev_blank = not st or (w <= 3 and re.match(r"#{1,6}(\s|$)", content) is not None)
    return excluded


def check_location(code_root, path_s, name, label, problems):
    if pathlib.Path(path_s).is_absolute():
        problems.append(f"{label}: 根拠箇所は相対パスで書いてください: {path_s}")
        return
    if ".." in pathlib.PurePath(path_s).parts:
        problems.append(f"{label}: 根拠箇所に「..」は使えません: {path_s}")
        return
    try:
        f = (code_root / path_s).resolve()
    except (OSError, ValueError, RuntimeError):
        problems.append(f"{label}: 根拠箇所のパスを解決できません: {path_s}")
        return
    if not f.is_relative_to(code_root):
        problems.append(f"{label}: 根拠箇所がコードの場所の外を指しています: {path_s}")
        return
    try:
        is_file = f.is_file()
    except OSError as e:
        problems.append(f"{label}: ファイルを確認できません: {path_s}（{e.strerror or e}）")
        return
    if not is_file:
        problems.append(f"{label}: ファイルがありません: {path_s}")
    else:
        reason = check_function(f, name)
        if reason:
            problems.append(f"{label}: {reason}: {path_s}: {name}()")


def parse_locations(loc_cell, verdict, label, problems):
    locs = []
    if not loc_cell:
        problems.append(f"{label}: 根拠箇所が空です")
    elif loc_cell != "（なし）":
        for entry in loc_cell.split("; "):
            if ": " not in entry:
                problems.append(f"{label}: 根拠箇所の記法が違います: {entry}")
                continue
            path_s, func = entry.rsplit(": ", 1)
            if ":" in path_s or ";" in path_s or not valid_func(func):
                problems.append(f"{label}: 根拠箇所の記法が違います: {entry}")
                continue
            locs.append((path_s, func[:-2]))
    if verdict == "充足" and not locs:
        problems.append(f"{label}: 充足なのに根拠箇所がありません")
    return locs


def check_tables(report, lines, code_root, problems):
    excluded = excluded_lines(lines)
    n_rows = n_locations = 0
    i = 0
    n_tables = 0
    while i < len(lines):
        head = cells(lines[i]) if "|" in lines[i] and i not in excluded else []
        if ("条件" in head) != ("判定" in head):
            nxt = cells(lines[i + 1]) if i + 1 < len(lines) and (i + 1) not in excluded and "|" in lines[i + 1] else []
            if nxt and all(re.fullmatch(r":?-+:?", c) for c in nxt if c):
                problems.append(f"{report.name}: 条件表の見出しが様式と違います（見出しは 条件・判定・根拠箇所・備考）")
                i += 1
                while i < len(lines) and lines[i].strip() and not re.match(r"#{1,6}(\s|$)", lines[i].lstrip()):
                    i += 1
                continue
            i += 1
            continue
        if "条件" in head and "判定" in head:
            n_tables += 1
            ci_cond = head.index("条件")
            ci_verdict = head.index("判定")
            ci_loc = head.index("根拠箇所") if "根拠箇所" in head else -1
            if ci_loc < 0:
                problems.append(f"{report.name}: 根拠箇所の列がありません（旧様式のレポートは新しい様式へ書き直してください）")
            if "備考" not in head:
                problems.append(f"{report.name}: 備考の列がありません")
            dup = [col for col in ("条件", "判定", "根拠箇所", "備考") if head.count(col) > 1]
            if dup:
                problems.append(f"{report.name}: 見出しの列が重複しています: {'・'.join(dup)}")
                ci_loc = -1
            i += 1
            table_rows = 0
            first_row = True
            while i < len(lines) and i not in excluded and lines[i].strip() and not re.match(r"#{1,6}(\s|$)", lines[i].lstrip()):
                cs = cells(lines[i])
                i += 1
                if first_row:
                    first_row = False
                    if is_separator(cs, len(head)):
                        continue
                    problems.append(f"{report.name}: 条件表に区切り行がありません")
                cond = cs[ci_cond][:40] if len(cs) > ci_cond else "?"
                if ci_loc < 0:
                    continue
                n_rows += 1
                table_rows += 1
                if len(cs) != len(head):
                    problems.append(f"{report.name}: {cond}: セルの数が見出しと一致しません（{len(cs)}セル、見出しは{len(head)}セル）")
                    continue
                if not cs[ci_cond]:
                    problems.append(f"{report.name}: 条件のセルが空です")
                    continue
                verdict = cs[ci_verdict]
                if verdict not in ("充足", "部分的", "未充足", "不明"):
                    problems.append(f"{report.name}: {cond}: 判定は 充足・部分的・未充足・不明 のいずれかで書いてください: {verdict}")
                label = f"{report.name}: {cond}"
                locations = parse_locations(cs[ci_loc], verdict, label, problems)
                for path_s, name in locations:
                    n_locations += 1
                    check_location(code_root, path_s, name, label, problems)
            if table_rows == 0 and ci_loc >= 0:
                problems.append(f"{report.name}: 条件表にデータ行がありません")
            continue
        i += 1
    if n_tables == 0:
        problems.append(f"{report.name}: 条件表が見つかりません（見出しは 条件・判定・根拠箇所・備考）")
    return n_rows, n_locations


def main() -> None:
    if len(sys.argv) != 3:
        print("usage: evidence_check.py <specs_folder> <code_dir>")
        print("EVIDENCE CHECK: NG")
        sys.exit(1)
    root, code_dir = pathlib.Path(sys.argv[1]), pathlib.Path(sys.argv[2])
    src = root / "yaml"
    try:
        src_ok = src.is_dir()
        code_ok = code_dir.is_dir()
    except (OSError, ValueError, RuntimeError) as e:
        fail(f"cannot check the given paths: {e}")
    if not src_ok:
        fail(f"{root}/yaml not found (the split layout specs/yaml + specs/markdown is required)")
    if not code_ok:
        fail(f"code dir not found: {code_dir}")
    try:
        code_root = code_dir.resolve()
    except (OSError, ValueError, RuntimeError) as e:
        fail(f"cannot resolve the code dir: {e}")

    problems = []
    try:
        plans_dir = src / "_plans"
        reports = sorted(plans_dir.glob("*-semantic-check.md")) if plans_dir.is_dir() else []
    except (OSError, ValueError, RuntimeError) as e:
        fail(f"cannot list the reports: {e}")
    if not reports:
        problems.append("対象の意味的チェックレポートがありません（specs/yaml/_plans/*-semantic-check.md）")
    n_rows = 0
    n_locations = 0
    for report in reports:
        try:
            lines = report.read_text(encoding="utf-8").splitlines()
        except (OSError, UnicodeError) as e:
            problems.append(f"{report.name}: レポートを読めません: {e}")
            continue
        rows, locations = check_tables(report, lines, code_root, problems)
        n_rows += rows
        n_locations += locations
    print(f"reports: {len(reports)}, conditions: {n_rows}, locations checked: {n_locations}")
    for p in problems:
        print(f"NG: {p}")
    print(f"EVIDENCE CHECK: {'NG' if problems else 'OK'}")
    sys.exit(1 if problems else 0)


if __name__ == "__main__":
    main()
