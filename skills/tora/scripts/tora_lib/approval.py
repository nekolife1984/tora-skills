"""承認に使う差分と詳細を依頼ごとに保存し、提示時の内容を照合する。"""

from hashlib import sha256
import json
from pathlib import Path
from uuid import uuid4

from .project import check_text, references
from .revision import digest, snapshot


ARCHIVE = Path("specs/.tora")


def save_snapshot(project, change=None):
    data = snapshot(project, change)
    revision = digest(data)
    path = project.root / ARCHIVE / "revisions" / f"{revision}.json"
    path.parent.mkdir(parents=True, exist_ok=True)
    if path.exists():
        load_snapshot(project, revision)
    else:
        path.write_text(json.dumps(data, ensure_ascii=False, sort_keys=True), encoding="utf-8")
    return revision


def load_snapshot(project, revision):
    if revision == "empty":
        return {"content": {}}
    path = project.root / ARCHIVE / "revisions" / f"{revision}.json"
    if not path.is_file():
        raise ValueError(f"基準リビジョン {revision} の保存済み正本がありません。変更前の build または request の版を指定してください。")
    data = json.loads(path.read_text(encoding="utf-8"))
    if digest(data) != revision:
        raise ValueError(f"保存済み正本の内容がリビジョン {revision} と一致しません。")
    check_text(data, f"保存済み正本 {revision}")
    return data


def differences(base, current):
    before = base["content"]
    after = current["content"]
    targets = current["targets"]
    keys = set(after)
    # 全体版を基準にした場合も、旧上流を含めて対象に関係する差分だけを表示する。
    pending = [key for group in targets.values() for key in group]
    visited = set()
    while pending:
        key = pending.pop()
        if key in visited:
            continue
        visited.add(key)
        item = before.get(key) or {}
        if "id" in item and ":" not in key:
            kind = key.split("-", 1)[0]
            fields = base["definitions"][kind]["fields"]
            pending.extend(target for target, _ in references(fields, item))
    changes = []
    for key in sorted(keys | visited):
        old, new = before.get(key), after.get(key)
        old_hash = base.get("image_hashes", {}).get(key)
        new_hash = current.get("image_hashes", {}).get(key)
        if old == new and old_hash == new_hash:
            continue
        if new is None:
            action = "削除" if key in targets["delete"] else "依存解除"
        elif old is None:
            action = "追加" if key in targets["add"] else "依存追加"
        else:
            action = "更新" if key in targets["update"] else "依存変更"
        entry = {"id": key, "action": action, "before": old, "after": new}
        if old_hash != new_hash:
            entry["image_change"] = {"before": old_hash, "after": new_hash}
        changes.append(entry)
    return changes


def presentation_files(project, change, revision):
    from .build import render

    data = snapshot(project, change)
    base = load_snapshot(project, change["base_revision"])
    for operation in ("update", "delete"):
        for key in change["targets"][operation]:
            if not base["content"].get(key):
                raise ValueError(f"基準リビジョンに {key} がありません。")
    for key in change["targets"]["add"]:
        if base["content"].get(key):
            raise ValueError(f"追加対象 {key} が基準リビジョンにあります。")
    delta = {"change_id": change["id"], "base_revision": change["base_revision"], "revision": revision,
             "targets": change["targets"], "changes": differences(base, data)}
    if base.get("purpose") != data.get("purpose"):
        delta["purpose_change"] = {"before": base.get("purpose"), "after": data.get("purpose")}
    setting_changes = []
    for key, label in (("purpose", "目的"), ("title", "題名")):
        if base.get(key) != data.get(key):
            setting_changes.append({"label": label, "before": base.get(key), "after": data.get(key)})
    if base.get("domains") != data.get("domains"):
        def format_domains(value):
            return "、".join(f"{code}={name}" for code, name in sorted((value or {}).items())) or None
        setting_changes.append({"label": "ドメイン名", "before": format_domains(base.get("domains")),
                                "after": format_domains(data.get("domains"))})
    if setting_changes:
        delta["setting_changes"] = setting_changes
    if "proposal" in data:
        delta["proposal"] = data["proposal"]
    if "preserved_behaviors" in data:
        delta["preserved_behaviors"] = data["preserved_behaviors"]
    if "route" in data:
        delta["route"] = data["route"]
    details = render(project, revision, [], scope=set(data["content"]), changes=delta)
    files = {"digest.json": json.dumps(delta, ensure_ascii=False, sort_keys=True, indent=2) + "\n",
             "spec.md": details["specs/spec.md"], "spec.html": details["specs/spec.html"]}
    return delta, files


def reference(path, content):
    return {"path": str(path), "hash": sha256(content.encode()).hexdigest()}


def present(project, change, revision, units, reuse):
    if reuse:
        from .build import file_bytes, render

        for name, content in render(project, digest(snapshot(project)), units).items():
            path = project.root / name
            if not path.is_file() or path.read_bytes() != file_bytes(content):
                raise ValueError(f"{name} が現在の生成物と一致しません。build で再生成してください。")
    delta, files = presentation_files(project, change, revision)
    save_snapshot(project, change)
    request_id = uuid4().hex
    directory = ARCHIVE / "requests" / request_id
    (project.root / directory).mkdir(parents=True)
    refs = {}
    for name, content in files.items():
        path = directory / name
        (project.root / path).write_bytes(content.encode())
        refs[name] = reference(path, content)
    record = {"type": "presentation", "request_id": request_id, "revision": revision,
              "digest": refs["digest.json"], "detail": [refs["spec.md"], refs["spec.html"]]}
    return record, delta


def read_presented_file(project, record, name, ref):
    path = ARCHIVE / "requests" / record["request_id"] / name
    if ref["path"] != str(path) or not (project.root / path).is_file():
        raise ValueError(f"提示した生成物 {path} を確認できません。")
    content = (project.root / path).read_bytes()
    if sha256(content).hexdigest() != ref["hash"]:
        raise ValueError(f"提示した生成物 {path} が変更されています。")
    return content


def presented_delta(project, ident, record):
    delta = json.loads(read_presented_file(project, record, "digest.json", record["digest"]))
    if not isinstance(delta, dict) or delta.get("revision") != record["revision"] or delta.get("change_id") != ident:
        raise ValueError("差分の変更IDまたは仕様リビジョンが提示記録と一致しません。")
    return delta


def check_presentation(project, ident, record):
    delta = presented_delta(project, ident, record)
    for name, ref in zip(("spec.md", "spec.html"), record["detail"]):
        read_presented_file(project, record, name, ref)
    return delta.get("targets")
