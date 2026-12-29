"""ファイルの束縛コメントと、編集前に決めた範囲を照合する。"""

from pathlib import Path
import re

from .comments import lexical_lines


SPLIT_GUIDANCE = (
    "実装範囲を分ける場合は変更単位を分けてください。"
    "承認依頼の提示前なら対象を分けてください。"
    "提示後は依頼者に確認し、withdraw で取り下げて新しい変更単位に分け直すか、"
    "当初の範囲で不足する実装と束縛を補い、check --after を再実行して完了まで進めてください。"
)


COMMENT = re.compile(r"^(?:#|//|--|;|/\*+|\*|<!--)\s*(Implements|Verifies):\s*(.*?)\s*(?:\*/|-->)?$")
ENTRY = re.compile(r"([A-Z]+-[A-Z]+-[0-9]+)(?:\s+@([\w$]+))?")
DEFINITION = re.compile(
    r"^\s*(?:(?:export|default|async|public|private|static)\s+)*"
    r"(?:def|class|function|const|let|var|interface|type|enum|CREATE\s+TABLE)\s+([\w$]+)"
)


def scan_bindings(path, data, *, anchors=False):
    """原典と実装で同じコメント位置と書式を使う。行番号は元のバイト列に対応する。"""
    if b"Implements:" not in data and b"Verifies:" not in data:
        return [], set()
    try:
        text = data.decode("utf-8-sig").replace("\r\n", "\n").replace("\r", "\n")
    except UnicodeDecodeError:
        return [], set()
    candidates = {}
    lines = text.split("\n")
    for number, raw in enumerate(lines):
        line = raw.strip(" \t")
        if match := COMMENT.match(line):
            if (line.startswith("/*") != line.endswith("*/")
                    or line.startswith("<!--") != line.endswith("-->")):
                continue
            candidates[number] = match
    if not candidates:
        return [], set()
    comments, code = lexical_lines(path, text, candidates)
    bindings = []
    for number, match in candidates.items():
        if number not in comments:
            continue
        entries = [(entry, ENTRY.fullmatch(entry.strip())) for entry in match[2].split("/")]
        bindings.append((number, not match[0].startswith("*"), match[1], entries))
    names = set()
    if anchors:
        names = {m[1] for number in code if (m := DEFINITION.match(lines[number]))}
    return bindings, names


def read_bindings(root, files):
    bindings = []
    problems = []
    for name in files:
        path = Path(name)
        if (path.is_absolute() or str(path) != name or ".." in path.parts
                or not (root / path).resolve().is_relative_to(root.resolve())
                or path.parts[:1] == ("specs",)):
            raise ValueError(f"実装ファイルの相対パスを確認してください（{name}）。")
        if not (root / path).is_file():
            continue
        data = (root / path).read_bytes()
        lines, names = scan_bindings(path, data, anchors=True)
        for _, _, kind, entries in lines:
            for entry, parsed in entries:
                if not parsed:
                    problems.append(f"{name} の束縛の形式が不正です（{entry}）。")
                    continue
                binding = {"path": name, "kind": kind, "id": parsed[1]}
                if parsed[2]:
                    binding["anchor"] = parsed[2]
                    if parsed[2] not in names:
                        problems.append(f"{name} のアンカー @{parsed[2]} の定義がありません。")
                if binding not in bindings:
                    bindings.append(binding)
    return bindings, problems


def binding_key(binding):
    return binding["path"], binding["kind"], binding["id"], binding.get("anchor")


def initial_bindings(records, revision, implementation=None):
    """各パスの最初の編集前記録を使い、再記録で対象外の追加を既存扱いにしない。"""
    seen = set()
    bindings = {}
    for record in records:
        if record is implementation:
            break
        if record.get("revision") != revision:
            continue
        if record["type"] == "approval":
            seen.clear()
            bindings.clear()
        elif record["type"] == "boundary":
            bindings.update((binding_key(b), b) for b in record["bindings"] if b["path"] not in seen)
            seen.update(record["files"])
    return bindings


def binding_changes(records, revision, after, deleted, *, implementation=None, moves=()):
    """初回の境界と成立済みの実装を保護し、再記録した境界の途中の編集は取り消せる。"""
    initial = initial_bindings(records, revision, implementation)
    before = initial.copy()
    previous = []
    for record in records:
        if record is implementation:
            moves = record.get("moves", [])
            break
        if record.get("revision") != revision:
            continue
        if record["type"] == "approval":
            # 再承認より前の移動で、新しい境界の束縛を解除しない。
            before = initial.copy()
        elif record["type"] == "implementation":
            previous = record["bindings"]
            # 過去の移動は、初回の境界から引き継いだ保護対象にも反映する。
            for move in record.get("moves", []):
                before.pop(binding_key(move["from"]), None)
                before[binding_key(move["to"])] = move["to"]
    before.update((binding_key(b), b) for b in previous)
    current = {binding_key(binding) for binding in after}
    problems = []
    moved = set()
    destinations = set()
    for move in moves:
        old, new = move["from"], move["to"]
        source, destination = binding_key(old), binding_key(new)
        if (old["kind"] != new["kind"] or old["id"] != new["id"] or old["id"] in deleted
                or source not in before or source in current or source in moved
                or destination in before or destination not in current or destination in destinations):
            problems.append(f"{old['id']} の束縛の移動には、消失した束縛と新しい束縛の一対一の対応が必要です。")
            continue
        moved.add(source)
        destinations.add(destination)
    if implementation:
        # 現物の検査では、移動先も含めて最新の実装記録自体の束縛を保護する。
        before.update((binding_key(b), b) for b in implementation["bindings"])
    for key, binding in before.items():
        if binding["id"] not in deleted and key not in current and key not in moved:
            anchor = f" @{binding['anchor']}" if "anchor" in binding else ""
            reason = f"{binding['path']} の束縛 {binding['id']}{anchor} が消失しました。"
            if reason not in problems:
                problems.append(reason)
    for binding in after:
        if binding["id"] in deleted:
            problems.append(f"{binding['path']} に削除対象 {binding['id']} の束縛が残っています。")
    if implementation:
        recorded = {binding_key(binding) for binding in implementation["bindings"]}
        if current != recorded:
            problems.append("束縛が最新の実装記録と一致しません。check --after で実装を再記録してください。")
    return problems


def binding_problems(project, change, boundary, files, tests, *, implementation=None, moves=()):
    bindings, problems = read_bindings(project.root, files)
    for name in sorted(set(files) - set(boundary["files"])):
        problems.append(f"境界違反（{name}）編集前に指定した範囲外です。")
    deleted = set(change["targets"]["delete"])
    problems.extend(binding_changes(change["records"], boundary["revision"], bindings,
                                    deleted, implementation=implementation, moves=moves))
    scope = project.scope(change)
    existing = initial_bindings(change["records"], boundary["revision"], implementation)
    for binding in bindings:
        key = binding["id"]
        if key in deleted:
            continue
        kind = project.kinds.get(key)
        if not kind:
            problems.append(f"{binding['path']} の束縛先 {key} がありません。")
        elif binding["kind"] == "Verifies":
            if kind != "TEST" or (key not in tests and binding_key(binding) not in existing):
                problems.append(f"境界違反（{key}）Verifies は検証対象の TEST を指定してください。")
        elif (kind not in project.definitions["items"] or kind == "TEST"
              or (key not in scope and binding_key(binding) not in existing)):
            problems.append(f"境界違反（{key}）Implements は対象または上流の仕様項目を指定してください。")
    implemented = {b["id"] for b in bindings if b["kind"] == "Implements"}
    missing = sorted(key for key in scope if project.kinds.get(key) == "SPEC" and key not in implemented)
    if missing:
        problems.extend(f"{key} の Implements がありません。" for key in missing)
        problems.append("部分実装では先に進めません。対象と上流のすべてのSPECに Implements: の束縛が必要です。"
                        + SPLIT_GUIDANCE)
    for key in sorted(tests):
        item = project.nodes.get(key, {})
        if item.get("automation") == "automated" and not any(
                b["id"] == key and b["kind"] == "Verifies" and b["path"] == item["code_ref"] for b in bindings):
            problems.append(f"{key} の {item['code_ref']} に Verifies がありません。")
    return bindings, problems


def context(project, change, bindings):
    ids = project.scope(change) | {b["id"] for b in bindings}
    for key in list(ids):
        ids.update(row["id"] for row in project.paths(key, "upstream"))
        ids.update(row["id"] for row in project.paths(key, "downstream")
                   if project.kinds.get(row["id"]) in ("DEC", "POL"))
    return {key: project.nodes[key] for key in sorted(ids) if key in project.nodes}
