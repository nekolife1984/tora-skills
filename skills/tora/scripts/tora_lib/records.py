"""変更提案と追記型の記録の構造を検証する。"""

from datetime import date, datetime
from pathlib import Path
from tempfile import NamedTemporaryFile

from jsonschema import Draft202012Validator
import yaml

from .approval import check_presentation
from .bindings import binding_changes
from .definitions import object_schema
from .generate import TEXT
from .project import read_yaml
from .revision import digest
from .testing import plan_version


def array(items, minimum=0):
    return {"type": "array", "items": items, "uniqueItems": True, "minItems": minimum}


PHASES = ("聞き取り", "作成", "レビュー", "承認", "実装", "検証", "完了")
COMPLETION_GUIDANCE = "不正な完了記録を取り除き、完了条件を確認して complete で追記してください"
STRINGS = array(TEXT)
REVISION = {"type": "string", "pattern": "^[0-9a-f]{64}$"}
SOURCE_MAP = {"type": "string", "pattern": r"^specs/intake/[^/\\\s]+\.source-map\.yaml\Z"}
INTAKE = {"source_map": SOURCE_MAP, "digest": REVISION, "actor": TEXT, "evidence": TEXT}
FILE = object_schema({"path": TEXT, "hash": REVISION})
PRESENTATION = {"revision": REVISION, "request_id": {"type": "string", "pattern": "^[0-9a-f]{32}$"},
                "digest": FILE, "detail": {**array(FILE, 2), "maxItems": 2}}
ASSESSMENT = object_schema({
    "category": {"enum": ["normal", "access", "abuse", "privacy", "credentials", "money", "legal"]},
    "finding": TEXT, "reason": TEXT,
})
REVIEW = {"reviewer": TEXT, "author": TEXT, "findings": STRINGS, "evidence": TEXT,
          "assessment": array(ASSESSMENT)}
BINDING = object_schema({"path": TEXT, "kind": {"enum": ["Implements", "Verifies"]},
                         "id": {"type": "string", "pattern": "^[A-Z]+-[A-Z]+-[0-9]+$"},
                         "anchor": {"type": "string", "pattern": r"^[\w$]+$"}}, optional=("anchor",))
MOVE = object_schema({"from": BINDING, "to": {**BINDING, "required": list(BINDING["properties"])},
                      "actor": TEXT, "reason": TEXT})
PLAN = {"revision": REVISION, "actor": TEXT, "evidence": TEXT, "targets": STRINGS, "regression": STRINGS,
        "excluded": {"type": "object", "additionalProperties": TEXT},
        "inputs": {"type": "object", "additionalProperties": REVISION}, "version": REVISION}
IMPACT_SNAPSHOT = {"impact_candidates": STRINGS, "impact_basis": {"type": "object", "additionalProperties": REVISION}}
RESULT = {"actor": TEXT, "evidence": TEXT, "result": {"enum": ["pass", "fail", "error"]}}
TARGETS = object_schema({"add": STRINGS, "update": STRINGS, "delete": STRINGS})
RECORDS = {
    "intake_presentation": INTAKE,
    "intake_confirmation": {**INTAKE, "at": TEXT},
    "interview": {"agreed": STRINGS, "unresolved": STRINGS},
    "question": {"topic": TEXT},
    "recheck": {"topic": TEXT},
    "confirmation": {"topic": TEXT, "owner": TEXT, "evidence": TEXT},
    "decision": {"topic": TEXT, "actor": TEXT, "outcome": {"enum": ["resolved", "deferred", "delegated"]},
                 "reason": TEXT, "judgment": REVISION},
    "exception": {"topic": TEXT, "actor": TEXT, "reason": TEXT, "impact": TEXT,
                  "revision": REVISION, "implementation": REVISION, "expires": TEXT},
    "impact": {"target": TEXT, "actor": TEXT, "action": {"enum": ["include", "defer"]},
               "reason": TEXT, "revision": REVISION, "basis": REVISION, "successor": TEXT},
    "review": {"revision": REVISION, **REVIEW, **IMPACT_SNAPSHOT},
    "review_continue": {"review": {"enum": ["review", "implementation_review"]},
                        "actor": TEXT, "reason": TEXT},
    "presentation": PRESENTATION,
    "approval": {**PRESENTATION, "actor": TEXT, "at": TEXT},
    "withdrawal": {"request_id": PRESENTATION["request_id"], "revision": REVISION,
                   "actor": TEXT, "reason": TEXT, "at": TEXT, "targets": TARGETS, "withdrawal_digest": REVISION},
    "boundary": {"revision": REVISION, "author": TEXT, "files": array(TEXT, 1), "bindings": array(BINDING)},
    "test_plan": PLAN,
    "implementation": {"revision": REVISION, "files": array(TEXT, 1), "bindings": array(BINDING),
                       "tests": array(TEXT, 1), "moves": array(MOVE, 1),
                       "semantic_targets": array(TEXT, 1)},
    "test": {"revision": REVISION, "implementation": REVISION, "target": TEXT,
             "input": REVISION, "acceptance": {"enum": ["pass", "fail", "unknown"]}, **RESULT},
    "semantic": {"revision": REVISION, "implementation": REVISION, "target": TEXT, **RESULT,
                 "result": {"enum": ["pass", "fail", "unknown", "partial", "error"]},
                 "partial_reason": {"enum": ["evidence_gap", "implementation_gap", "rejudgeable"]}},
    "implementation_review": {"revision": REVISION, "implementation": REVISION, **REVIEW},
}
RECORDS["completion"] = {
    "revision": REVISION, "implementation": REVISION, "actor": TEXT, "at": TEXT, "evidence": TEXT,
    "implementation_files": array(object_schema({"path": TEXT, "hash": REVISION}), 1),
    "implementation_bindings": array(BINDING),
    "completion_digest": REVISION, "test_plan_version": REVISION,
    "review_policy": {"enum": ["personal", "limited", "public"]},
    "tests": array(TEXT, 1), "semantic_targets": array(TEXT, 1),
    "exceptions": array(object_schema({
        "topic": TEXT, "revision": REVISION, "implementation": REVISION, "expires": TEXT,
    }, optional=("implementation",))),
    "pending_confirmations": array(object_schema({
        "what": TEXT, "owner": TEXT, "evidence": TEXT, "blocks": {"enum": list(PHASES)}, "due": TEXT,
        "target": TEXT,
    }, optional=("due", "target"))),
    "unresolved": STRINGS,
    **IMPACT_SNAPSHOT,
    "impact_decisions": {"type": "object", "additionalProperties": object_schema({
        "type": {"const": "impact"}, **RECORDS["impact"],
    }, optional=("successor",))},
}
ROUTE = object_schema({
    "mode": {"enum": ["standard", "light"]},
    "actor": {"type": "string", "pattern": r"\S"},
    "reason": {"type": "string", "pattern": r"\S"},
})
CHANGE = object_schema({
    "id": TEXT,
    "kind": {"enum": ["new", "feature", "change", "import", "bugfix"]},
    "proposal": TEXT,
    "symptom": {"type": "string", "pattern": r"\S"},
    "reproduction": object_schema({
        "steps": {"type": "string", "pattern": r"\S"},
        "test": {"type": "string", "pattern": r"\S"},
        "actual": {"type": "string", "pattern": r"\S"},
    }, optional=("test", "actual")),
    "route": ROUTE,
    "preserved_behaviors": array({"type": "string", "pattern": r"\S"}, 1),
    "base_revision": {"type": "string", "pattern": "^(empty|[0-9a-f]{64})$"},
    "targets": TARGETS,
    "references": array(object_schema({"source": TEXT, "version": TEXT})),
    "records": {"type": "array"},
    "source_maps": array(SOURCE_MAP, 1),
}, optional=("source_maps", "preserved_behaviors", "route", "symptom", "reproduction"))
CHANGE.update({
    "if": {"properties": {"kind": {"const": "import"}}},
    "then": {"required": ["source_maps"]},
    "else": {"properties": {"source_maps": False}},
})

CHANGE["allOf"] = [{
    "if": {"properties": {"kind": {"const": "bugfix"}}},
    "then": {"required": ["symptom", "reproduction"],
             "properties": {"proposal": {"pattern": r"\S"}}},
    "else": {"properties": {"symptom": False, "reproduction": False}},
}]


def recorded_at(record):
    at = datetime.fromisoformat(record["at"].replace("Z", "+00:00"))
    if not at.tzinfo:
        label = {"approval": "承認", "completion": "完了", "withdrawal": "取り下げ",
                 "intake_confirmation": "粒度確認"}[record["type"]]
        raise ValueError(f"{label}日時にタイムゾーンが必要です。")
    return at


def validate_record(record, presentations):
    kind = record.get("type") if isinstance(record, dict) else None
    if not isinstance(kind, str) or kind not in RECORDS:
        raise ValueError("記録の種別が不明です。")
    optional = {"exception": ("implementation",), "impact": ("successor",), "decision": ("judgment",),
                "implementation": ("moves",), "withdrawal": ("targets",),
                "semantic": ("partial_reason",)}.get(kind, ())
    schema = object_schema({"type": TEXT, **RECORDS[kind]}, optional=optional)
    error = next(Draft202012Validator(schema).iter_errors(record), None)
    if error:
        path = ".".join([kind, *map(str, error.absolute_path)])
        if kind == "completion":
            raise ValueError(f"{path} {error.message}")
        raise ValueError(f"{path} {error.message} 現行形式で書き直してください。")
    if any(isinstance(value, str) and not value.strip() for value in record.values()):
        raise ValueError("空白だけの記録があります。")
    if kind == "impact" and "successor" in record and record["action"] != "include":
        raise ValueError("successor は include の影響判断に指定してください。")
    if kind == "semantic" and "partial_reason" in record and record["result"] != "partial":
        raise ValueError("partial_reason は partial の意味的チェックに指定してください。")
    if kind in ("boundary", "implementation"):
        if any(item["path"] not in record["files"] for item in record["bindings"]):
            raise ValueError("束縛のパスが実装ファイルの範囲外です。")
    for move in record.get("moves", []):
        if not move["actor"].strip() or not move["reason"].strip():
            raise ValueError("束縛の移動には判断者と理由が必要です。")
        if any(move[key]["path"] not in record["files"] for key in ("from", "to")):
            raise ValueError("束縛の移動元と移動先は実装ファイルの範囲内にしてください。")
    if kind == "test_plan":
        groups = record["targets"] + record["regression"] + list(record["excluded"])
        if len(groups) != len(set(groups)) or set(groups) != record["inputs"].keys():
            raise ValueError("test_plan の対象、回帰、除外、入力の対応を確認してください。")
        if not record["targets"] and not record["regression"]:
            raise ValueError("実行するテストが必要です。")
        if any(not reason.strip() for reason in record["excluded"].values()):
            raise ValueError("除外理由が必要です。")
    if kind in ("review", "implementation_review"):
        if any(not value.strip() for item in record["assessment"] for value in item.values()):
            raise ValueError("レビューの指摘と根拠は空白にできません。")
    if kind == "review" and set(record["impact_candidates"]) != record["impact_basis"].keys():
        raise ValueError("レビューの影響候補と判断根拠のIDが一致しません。")
    if kind in ("exception", "completion"):
        for exception in ([record] if kind == "exception" else record["exceptions"]):
            date.fromisoformat(exception["expires"])
    if kind in ("approval", "completion", "withdrawal", "intake_confirmation"):
        recorded_at(record)
    if kind == "presentation":
        if record["request_id"] in presentations:
            raise ValueError("依頼IDが重複しています。")
        presentations[record["request_id"]] = record
    if kind == "approval":
        original = presentations.get(record["request_id"], {})
        if any(record[key] != original.get(key) for key in ("revision", "digest", "detail")):
            raise ValueError("依頼時の版、差分、詳細と承認記録が一致しません。")


def withdrawal_digest(ident, records, withdrawal):
    decision = {key: value for key, value in withdrawal.items() if key != "withdrawal_digest"}
    return digest({"id": ident, "records": records, "withdrawal": decision})


def check_withdrawal(ident, prefix, record):
    shown = next((r for r in reversed(prefix) if r["type"] == "presentation"), None)
    if not shown or any(record[key] != shown[key] for key in ("request_id", "revision")):
        raise ValueError("取り下げには最新の提示の依頼IDと仕様リビジョンが必要です。")
    at = recorded_at(record)
    if at > datetime.now().astimezone() or any(
            recorded_at(r) > at for r in prefix if r["type"] == "approval"):
        raise ValueError("取り下げ日時は承認日時以降、現在以前にしてください。")
    if record["withdrawal_digest"] != withdrawal_digest(ident, prefix, record):
        raise ValueError("取り下げ記録とそれまでの履歴が一致しません。")


def target_groups(targets):
    return {operation: sorted(ids) for operation, ids in targets.items()}


def targets_include(new, old):
    return all(set(old.get(operation, [])) <= set(new.get(operation, []))
               for operation in ("add", "update", "delete"))


def validate_change(project, change):
    """履歴の照合には、最初の不正な記録より前の検証済みの範囲を使う。"""
    ident = change["id"]
    targets = change["targets"]
    ids = [key for group in targets.values() for key in group]
    if len(ids) != len(set(ids)):
        project.issue("structure", ident, "変更対象が重複しています。")
    presentations = {}
    intake_presentations = {}
    reviewed = set()
    latest_targets = None
    approval_seen = False
    changed_targets = False
    target_error = ("提示した変更対象を外す、区分を変える、差し替えることはできません。"
                    "新しい変更単位で扱ってください。")
    approved_target_error = ("承認後に変更対象を追加することはできません。"
                             "対象を提示時の内容に戻してから取り下げ、新しい変更単位で扱ってください。")

    def target_change_error(current, shown):
        if not targets_include(current, shown):
            return target_error
        if approval_seen and current != shown:
            return approved_target_error
        return None
    valid_count = len(change["records"])
    withdrawn = False
    withdrawn_targets = None
    for index, record in enumerate(change["records"], 1):
        try:
            validate_record(record, presentations)
            if withdrawn:
                raise ValueError("取り下げた変更に記録を追記できません。")
            if record["type"] == "withdrawal" and index <= valid_count:
                if changed_targets:
                    valid_count = index - 1
                    continue
                check_withdrawal(ident, change["records"][:index - 1], record)
                withdrawn = True
                withdrawn_targets = target_groups(record["targets"]) if "targets" in record else latest_targets
            if record["type"] in ("review", "implementation_review"):
                reviewed.add(record["type"])
            if record["type"] == "review_continue" and record["review"] not in reviewed:
                raise ValueError("review_continue は対象のレビューの後に記録してください。")
            if record["type"] in ("intake_presentation", "intake_confirmation"):
                path = record["source_map"]
                if path not in change.get("source_maps", []):
                    raise ValueError(f"source_maps に {path} がありません。")
                if record["type"] == "intake_presentation":
                    intake_presentations[path] = record["digest"]
                elif intake_presentations.get(path) != record["digest"]:
                    raise ValueError(f"{path} の最新の候補提示と粒度確認が一致しません。")
            if record["type"] == "approval":
                approval_seen = True
                if latest_targets is not None:
                    changed_targets = target_groups(targets) != latest_targets
            if record["type"] == "presentation":
                shown = check_presentation(project, ident, record)
                if not Draft202012Validator(TARGETS).is_valid(shown):
                    raise ValueError("差分の targets が不正です。")
                shown_groups = target_groups(shown)
                if latest_targets is not None:
                    error = target_change_error(shown_groups, latest_targets)
                    if error:
                        raise ValueError(error)
                latest_targets = shown_groups
                changed_targets = target_change_error(target_groups(targets), latest_targets) is not None
            if record["type"] == "test_plan" and record["version"] != plan_version(ident, record):
                raise ValueError("test_plan の版が一致しません。網羅性と除外理由を再確認してください。")
            if record["type"] == "implementation" and index <= valid_count:
                history = change["records"][:index]
                if record.get("moves"):
                    boundary = next((r for r in reversed(history) if r["type"] in ("approval", "boundary")), None)
                    if (not boundary or boundary["type"] != "boundary" or boundary["revision"] != record["revision"]
                            or set(boundary["files"]) != set(record["files"])):
                        raise ValueError("束縛の移動には同じ版の編集前の境界が必要です。")
                # moves を削除した記録でも、その時点の保護対象の消失を検出する。
                problems = binding_changes(history, record["revision"], record["bindings"],
                                           set(targets["delete"]), implementation=record)
                if problems:
                    raise ValueError(problems[0])
            if not ids and record["type"] not in ("interview", "question", "decision", "confirmation", "recheck",
                                                   "intake_presentation", "intake_confirmation"):
                raise ValueError("変更対象を決めてから記録してください。")
        except (OSError, ValueError) as error:
            valid_count = min(valid_count, index - 1)
            category = "approval" if isinstance(record, dict) and record.get("type") == "approval" else "structure"
            message = str(error)
            if isinstance(record, dict) and record.get("type") == "completion":
                message = f"{message} {COMPLETION_GUIDANCE}"
            project.issue(category, ident, f"記録 {index} {message}")
    if withdrawn_targets is not None and target_groups(targets) != withdrawn_targets:
        project.issue("structure", ident,
                      "取り下げた変更の対象は変えられません。新しい変更単位で扱ってください。")
    elif changed_targets and latest_targets is not None:
        project.issue("structure", ident,
                      target_change_error(target_groups(targets), latest_targets) or target_error)
    return change["records"][:valid_count]


def append_record(path, change, *records_to_add):
    """既存のコメントと表記を保ち、追記後の内容を確認してから置き換える。"""
    source = path.read_text(encoding="utf-8")
    if read_yaml(path) != change:
        raise ValueError("変更記録が更新されました。再実行してください。")
    root = yaml.compose(source, Loader=yaml.SafeLoader)
    records = next(value for key, value in root.value if key.value == "records")
    end = records.end_mark.index
    if records.flow_style:
        end -= 1
        # records の閉じ括弧直前のトークンを調べる。コメント内のカンマは除外される。
        previous = None
        for token in yaml.scan(source, Loader=yaml.SafeLoader):
            if token.start_mark.index >= end:
                break
            previous = token
        if not records.value:
            separator = ""
        else:
            separator = " " if isinstance(previous, yaml.tokens.FlowEntryToken) else ", "
        items = [yaml.safe_dump(record, allow_unicode=True, sort_keys=False, default_flow_style=True).rstrip()
                 for record in records_to_add]
        addition = separator + ", ".join(items)
    else:
        item = yaml.safe_dump(list(records_to_add), allow_unicode=True, sort_keys=False)
        indent = " " * records.start_mark.column
        addition = "".join(indent + line for line in item.splitlines(keepends=True))
        if source[end - 1] != "\n":
            addition = "\n" + addition
    expected = {**change, "records": [*change["records"], *records_to_add]}
    with NamedTemporaryFile(dir=path.parent, delete=False) as stream:
        temporary = Path(stream.name)
        try:
            stream.write((source[:end] + addition + source[end:]).encode("utf-8"))
            stream.close()
            if read_yaml(temporary) != expected:
                raise ValueError("変更記録を追記できません。")
            temporary.chmod(path.stat().st_mode)
            temporary.replace(path)
        finally:
            temporary.unlink(missing_ok=True)
