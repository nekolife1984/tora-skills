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
  - Files under the specs folder or installed skill directories (.agents/skills,
    .claude/skills) never count as evidence, and an ID only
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
        # Installed skills contain illustrative bindings, not project code.
        if any(parent.name == "skills" and parent.parent.name in {".agents", ".claude"}
               for parent in f.parents):
            continue
        try:
            rf = f.resolve()
            if rf == specs_root or specs_root in rf.parents:
                continue
            if f.stat().st_size <= 2_000_000:
                texts.append((f, f.read_text(encoding="utf-8-sig", errors="ignore")))
        except OSError:
            pass

    return texts


def _hit(iid, txt):
    return re.search(r"(?<![A-Z0-9-])" + re.escape(iid) + r"(?![A-Z0-9-])", txt) is not None


ID_TOKEN = re.compile(r"[A-Z0-9-]+")
NAME_TOKEN = re.compile(r"[A-Za-z0-9_]+")


def token_targets(targets, pattern):
    regular, fallback = set(), set()
    for target in targets:
        (regular if isinstance(target, str) and pattern.fullmatch(target) else fallback).add(target)
    return regular, fallback


def matching_tokens(text, pattern, regular, fallback, hit):
    # Maximal runs have the same boundaries as the legacy lookarounds.
    matches = regular.intersection(match[0] for match in pattern.finditer(text)) if regular else set()
    matches.update(target for target in fallback if hit(target, text))
    return matches


def referenced_ids(ids, text):
    regular, fallback = token_targets(ids, ID_TOKEN)
    return matching_tokens(text, ID_TOKEN, regular, fallback, _hit)


# Existing slash-separated bindings and standalone docstring lines are supported.
BINDING_LINE = re.compile(r"^\s*(?:(?:#|//+|--|/\*+|\*|<!--|;|%)\s*)?(?:Implements|Verifies):\s*(.*)$")
BINDING_ENTRY = re.compile(
    r"^\s*((?:REQ|SPEC|FLOW|SCR|IF|DATA|PDATA|NFR|PERM|STATE|JOB|DEP|OPS|DES|DDES|DEC|TEST|POL)"
    r"-(?:[A-Z]+-[0-9]{3}|[0-9]{4}))(?![A-Za-z0-9_-])(?:\s+@([\w$]+))?"
)

# Match strings and comments in source order. Mask triple-quoted strings as
# well as comments, while retaining single-line quoted SQL identifiers.
COMMENT_OR_QUOTE = re.compile(
    r'(?P<multiline>"""(?:\\[\s\S]|(?!""")[^\\])*(?:"""|\Z)'
    r"|'''(?:\\[\s\S]|(?!''')[^\\])*(?:'''|\Z))|"
    r'''"(?:\\.|[^"\\\n])*"|'(?:\\.|[^'\\\n])*'|`(?:\\.|[^`\\])*`'''
    r"|(?P<comment>/\*[\s\S]*?(?:\*/|\Z)|<!--[\s\S]*?(?:-->|\Z)|//[^\n]*|--[^\n]*|#[^\n]*|^[ \t]*[;%][^\n]*)",
    re.MULTILINE,
)


def parse_bindings(text):
    for line in text.removeprefix("\ufeff").splitlines():
        match = BINDING_LINE.match(line)
        if match:
            for entry in match[1].split("/"):
                binding = BINDING_ENTRY.match(entry)
                if binding:
                    yield binding[1], binding[2]


def mask_comments(text):
    return COMMENT_OR_QUOTE.sub(
        lambda match: re.sub(r"[^\n]", " ", match[0]) if match["comment"] or match["multiline"] else match[0],
        text,
    )


def symbol_defined(symbol, text):
    return _symbol_defined(symbol, mask_comments(text))


def _symbol_defined(symbol, text):
    escaped = re.escape(symbol)
    name = escaped + r"(?![\w$])"
    modifiers = r"(?:(?:export|default|declare|public|private|protected|static|abstract|async)\s+)*"
    schema = r'(?:[\w$]+|"[^"]+"|`[^`]+`|\[[^\]]+\])'
    table = rf'(?:{name}|"{escaped}"|`{escaped}`|\[{escaped}\])'
    # Class methods have a body after their parameter list and optional return
    # type. A Java/C# declaration can also have a return type before the name.
    return_type = r"(?!(?:await|return|throw|new|yield|else|case|async)\b)[\w$]+(?:[.\w$<>\[\],? \t]*[\w$>\]?])?"
    method = (rf"(?:{return_type}[ \t]+)?{name}\s*\((?:[^();{{}}]|\([^()]*\))*\)"
              r"\s*(?::\s*[\w$][\w$<>.,? \t\[\]]*)?\s*\{")
    definitions = (
        r"(?:def|class|function\s*\*?|interface|type|enum)\s+" + name,
        r"(?:const|let|var)\s+" + name,
        method,
        r"(?i:CREATE\s+TABLE\s+(?:IF\s+NOT\s+EXISTS\s+)?)"
        + rf"(?:{schema}\s*\.\s*)*{table}(?!\s*\.)",
    )
    return any(re.search(r"^\s*" + modifiers + pattern, text, re.MULTILINE)
               for pattern in definitions)


def check_bindings(items, code_dir, texts):
    bound = set()
    errors = []
    for path, text in texts:
        masked = None
        for iid, symbol in parse_bindings(text):
            bound.add(iid)
            relative = path.relative_to(code_dir)
            if iid not in items:
                errors.append(f"未知の束縛: {iid} -> {relative}")
            elif symbol:
                if masked is None:
                    masked = mask_comments(text)
                if not _symbol_defined(symbol, masked):
                    errors.append(f"アンカーの定義なし: {iid} -> {relative} @{symbol}")
    for error in errors:
        print(error)
    return bound, errors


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


def classify_items(scope, code_dir, texts, autonomous=False, bound=None) -> tuple[list[str], list[str], list[str], list[str], list[str], list[str]]:
    blocked: list[str] = []
    approval_pending: list[str] = []
    missing: list[str] = []
    found: list[str] = []
    context: list[str] = []
    missing_names: list[str] = []
    defined: dict[str, tuple[str, set[str]]] = {}
    targets = []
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
            targets.append(iid)
            for name, kind in defined_names(d):
                if name in defined:
                    defined[name][1].add(iid)
                else:
                    defined[name] = (kind, {iid})
        else:
            context.append(iid)
    ids, special_ids = token_targets(targets, ID_TOKEN)
    names, special_names = token_targets(defined, NAME_TOKEN)
    hits_by_id = {iid: [] for iid in targets}
    found_names = set()
    for path, text in texts:
        for iid in matching_tokens(text, ID_TOKEN, ids, special_ids, _hit):
            if len(hits_by_id[iid]) < 3:
                hits_by_id[iid].append(str(path.relative_to(code_dir)))
        found_names.update(matching_tokens(text, NAME_TOKEN, names, special_names, _name_hit))

    for iid in targets:
        hits = hits_by_id[iid]
        if hits:
            found.append(f"{iid} -> {', '.join(hits)}")
            if bound is not None and iid not in bound:
                print(f"警告 (束縛なし): {iid}")
        else:
            missing.append(iid)
    for name in sorted(defined):
        kind, iids = defined[name]
        if name not in found_names:
            missing_names.append(f"{name} ({kind}, defined in {', '.join(sorted(iids))})")

    return blocked, missing, found, context, missing_names, approval_pending


def report_results(blocked, missing, found, context, missing_names, approval_pending, binding_errors=()):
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
    if blocked or missing or missing_names or binding_errors:
        detail = f", {len(binding_errors)} binding errors" if binding_errors else ""
        print(f"IMPL CHECK: NG ({len(blocked)} blocked, {len(missing)} missing, {len(missing_names)} missing names{detail})")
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
    bound, binding_errors = check_bindings(items, code_dir, texts)
    report_results(*classify_items(scope, code_dir, texts, autonomous, bound), binding_errors=binding_errors)


if __name__ == "__main__":
    main()
