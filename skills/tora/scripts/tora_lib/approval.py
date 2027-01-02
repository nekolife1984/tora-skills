"""承認に使う差分と詳細を依頼ごとに保存し、提示時の内容を照合する。"""

from hashlib import sha256
import json
from pathlib import Path
from uuid import uuid4

from .project import check_text, references
from .revision import APPROVED_OVERVIEW, digest, snapshot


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
        # 仕様リビジョンと同じく、入れ子の値も真偽値・整数・浮動小数点数を区別する。
        if old_hash == new_hash and digest(old) == digest(new):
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


def setting_changes(base, current):
    """承認資料と承認待ちの例外判定で、同じ設定差分を使う。"""
    changes = []
    for key, label in (*APPROVED_OVERVIEW.items(), ("title", "題名"), ("domains", "ドメイン名"),
                       ("review_policy", "レビュー方針"), ("format", "形式の版"), ("id", "ID規則")):
        before, after = base.get(key), current.get(key)
        if digest(before) == digest(after):
            continue
        # empty には比較元の方針や規則がない。
        if key in ("review_policy", "format", "id") and "definitions" not in base:
            continue
        if key in ("domains", "id"):
            before, after = ("、".join(f"{k}={v}" for k, v in sorted((value or {}).items())) or None
                             for value in (before, after))
        changes.append({"label": label, "before": before, "after": after})

    # 全体版にだけ含まれる対象外の項目定義は比較から除く。
    if "definitions" in base:
        for kind, after in sorted(current["definitions"].items()):
            before = base["definitions"].get(kind)
            if digest(before) != digest(after):
                changes.append({"label": f"項目定義（{kind}）",
                                "before": json.dumps(before, ensure_ascii=False, sort_keys=True) if before else None,
                                "after": json.dumps(after, ensure_ascii=False, sort_keys=True)})
    return changes


EXPIRY_SETTING_LABELS = {
    **APPROVED_OVERVIEW, "title": "題名", "domains": "ドメイン名", "proposal": "提案",
    "kind": "変更の種類", "symptom": "症状", "reproduction": "再現",
    "preserved_behaviors": "変えない振る舞い", "review_policy": "レビュー方針",
    "route": "工程の重さ", "definitions": "項目定義", "references": "参照資料",
    "source_maps": "原典対応表", "base_revision": "基準版", "format": "形式の版",
    "id": "ID規則",
}


def target_changes(before, current):
    """対象操作の差分を返し、追加以外の変更はNoneを返す。"""
    old, new = before.get("targets"), current.get("targets")
    if not isinstance(old, dict) or not isinstance(new, dict):
        return None
    added = []
    for operation in ("add", "update", "delete"):
        before_ids = set(old.get(operation) or [])
        current_ids = set(new.get(operation) or [])
        if before_ids - current_ids:
            return None
        added.extend({"id": key, "operation": operation}
                     for key in sorted(current_ids - before_ids))
    return sorted(added, key=lambda row: (row["id"], row["operation"]))


def targets_added(before, current):
    changes = target_changes(before, current)
    return None if changes is None else sorted({row["id"] for row in changes})


def _kind_of(key):
    return key.split(":", 1)[0] if ":" in key else key.split("-", 1)[0]


def _fields_for(project, data, key):
    """保存版の定義を優先し、項目・登録簿行の欄定義を返す。"""
    kind = _kind_of(key)
    definition = (data.get("definitions") or {}).get(kind)
    if definition:
        fields = definition.get("fields") or {}
    else:
        try:
            fields = project.fields(kind)
        except (KeyError, TypeError):
            return None
    if ":" in key:
        records = next((field for field in fields.values()
                        if field.get("type") == "records"), None)
        return (records or {}).get("columns") or {}
    return fields


def without_relations(project, data, key, item):
    """関係の欄だけを除いた項目を返し、関係だけの変更かどうかを判定できるようにする。"""
    if not isinstance(item, dict):
        return item
    fields = _fields_for(project, data, key)
    if fields is None:
        return None
    result = {}
    for name, value in item.items():
        field = fields.get(name) or {}
        if field.get("type") in ("links", "references"):
            continue
        if field.get("type") == "records" and isinstance(value, list):
            columns = field.get("columns") or {}
            value = [{column: cell for column, cell in row.items()
                      if (columns.get(column) or {}).get("type")
                      not in ("item_ref", "registry_ref")}
                     if isinstance(row, dict) else row for row in value]
        result[name] = value
    return result


def relation_records(project, data, key, item):
    """関係を始点・欄・レコード・種別・終点で表し、表示名に依存させない。"""
    if not isinstance(item, dict):
        return set()
    fields = _fields_for(project, data, key)
    if fields is None:
        return set()
    result = set()
    for name, field in fields.items():
        kind = field.get("type")
        if kind == "links":
            for link in item.get(name, []) or []:
                if isinstance(link, dict) and link.get("id") and link.get("relation"):
                    result.add((key, name, "", link["relation"], link["id"]))
        elif kind == "references":
            for value in item.get(name, []) or []:
                result.add((key, name, "", f"references:{field.get('registry')}",
                            f"{field.get('registry')}:{value}"))
        elif kind == "records":
            columns = field.get("columns") or {}
            for index, row in enumerate(item.get(name, []) or []):
                if not isinstance(row, dict):
                    continue
                record_key = row.get(field["key"]) if field.get("key") else index
                for column, spec in columns.items():
                    if column not in row or row[column] in (None, ""):
                        continue
                    if spec.get("type") == "item_ref":
                        result.add((key, name, str(record_key), column, row[column]))
                    elif spec.get("type") == "registry_ref":
                        result.add((key, name, str(record_key), column,
                                    f"{spec.get('registry')}:{row[column]}"))
    return result


def _relation_rows(records, change):
    return [{"change": change, "source": source, "field": field, "record": record,
             "relation": relation, "target": target}
            for source, field, record, relation, target in sorted(records)]


def _closure(edges, seeds, direction):
    """関係グラフで下流（依存する側）または上流（依存先）をたどる。"""
    neighbors = {}
    for source, target in edges:
        start, end = (target, source) if direction == "downstream" else (source, target)
        neighbors.setdefault(start, set()).add(end)
    seen = set(seeds)
    pending = list(seeds)
    while pending:
        key = pending.pop()
        for target in neighbors.get(key, ()):
            if target not in seen:
                seen.add(target)
                pending.append(target)
    return seen - set(seeds)


def _upstream_paths(edges, starts, seeds):
    """開始項目から上流へたどり、差分項目へ至る経路の中間項目を返す。"""
    neighbors = {}
    for source, target in edges:
        neighbors.setdefault(source, set()).add(target)
    found = set()
    for start in starts:
        pending = [(start, [start])]
        seen = {start}
        while pending:
            key, path = pending.pop()
            if key in seeds and key != start:
                found.update(path)
                continue
            for target in neighbors.get(key, ()):
                if target not in seen:
                    seen.add(target)
                    pending.append((target, [*path, target]))
    return found


def comparison_plan(project, change, purpose, previous_revision, before, current,
                    impact_candidates=()):
    """比較入力を正規化し、差分と再確認範囲を一つの計画として返す。

    保存範囲にないこと、項目が存在しないこと、証拠を読めず不明なことを分ける。
    追加された削除対象の削除前情報は基準版から補い、補完元を残す。
    補えない場合は差分限定を断定せず、全体確認へ戻す。
    承認そのものは現在の版へ引き継がない。
    """
    before_content = dict(before.get("content") or {})
    current_content = dict(current.get("content") or {})
    before_images = dict(before.get("image_hashes") or {})
    current_images = dict(current.get("image_hashes") or {})
    before_scope = set(before_content)
    current_scope = set(current_content)
    operations = target_changes(before, current)
    added_operations = operations or []
    added_target_ids = {row["id"] for row in added_operations}
    delete_added = {row["id"] for row in added_operations if row["operation"] == "delete"}

    auxiliary = None
    auxiliary_revision = change.get("base_revision")
    if auxiliary_revision and auxiliary_revision not in ("empty", previous_revision):
        try:
            auxiliary = load_snapshot(project, auxiliary_revision)
        except (OSError, ValueError, KeyError, TypeError):
            auxiliary = None
    evidence_sources = {}
    unknown = set()
    for key in sorted(delete_added):
        if key in before_content:
            continue
        item = (auxiliary or {}).get("content", {}).get(key)
        if item is None:
            unknown.add(key)
            continue
        before_content[key] = item
        if key in (auxiliary.get("image_hashes") or {}):
            before_images[key] = auxiliary["image_hashes"][key]
        evidence_sources[key] = auxiliary_revision

    settings = [label for key, label in EXPIRY_SETTING_LABELS.items()
                if key != "definitions"
                and digest(before.get(key)) != digest(current.get(key))]
    before_definitions = before.get("definitions") or {}
    current_definitions = current.get("definitions") or {}
    if any(digest(definition) != digest(current_definitions[kind])
           for kind, definition in before_definitions.items()
           if kind in current_definitions):
        settings.append(EXPIRY_SETTING_LABELS["definitions"])
    if operations is None and digest(before.get("targets")) != digest(current.get("targets")):
        settings.append("変更対象")

    reasons = {}

    def reason(key, value):
        reasons.setdefault(key, [])
        if value not in reasons[key]:
            reasons[key].append(value)

    item_changes = []
    added, modified, relation_only, deleted, scope_exit, scope_entry = (
        set(), set(), set(), set(), set(), set())
    keys = set(before_content) | set(current_content) | added_target_ids
    for key in sorted(keys):
        before_present = before_content.get(key) is not None
        current_present = current_content.get(key) is not None
        before_state = ("supplemented" if key in evidence_sources else
                        "present" if before_present else
                        "absent" if key in before_scope else "outside_scope")
        current_state = ("present" if current_present else
                         "absent" if key in current_scope else "outside_scope")
        kind = None
        if key in unknown:
            kind = "unknown"
            deleted.add(key)
        elif before_present and current_present:
            if (digest(before_content[key]) != digest(current_content[key])
                    or before_images.get(key) != current_images.get(key)):
                stripped_before = without_relations(project, before, key, before_content[key])
                stripped_current = without_relations(project, current, key, current_content[key])
                if (before_images.get(key) == current_images.get(key)
                        and stripped_before is not None
                        and digest(stripped_before) == digest(stripped_current)):
                    kind = "relation_only"
                    relation_only.add(key)
                else:
                    kind = "modified"
                    modified.add(key)
        elif current_present:
            auxiliary_present = (auxiliary or {}).get("content", {}).get(key) is not None
            kind = "scope_entry" if auxiliary_present else "added"
            added.add(key)
            if kind == "scope_entry":
                scope_entry.add(key)
        elif before_present:
            if key in project.nodes and current_state == "outside_scope":
                kind = "scope_exit"
                scope_exit.add(key)
            else:
                kind = "deleted"
                deleted.add(key)
        elif key in added_target_ids:
            kind = "target_added"
        if kind:
            item_changes.append({"id": key, "kind": kind, "before_state": before_state,
                                 "current_state": current_state,
                                 "evidence_source": evidence_sources.get(key, previous_revision)})
            reason(key, kind)
        if key in added_target_ids:
            reason(key, "target_added")
            if not kind:
                item_changes.append({"id": key, "kind": "target_added",
                                     "before_state": before_state,
                                     "current_state": current_state,
                                     "evidence_source": evidence_sources.get(key, previous_revision)})
    seed = {row["id"] for row in item_changes} | added_target_ids | unknown

    # 範囲の出入りだけでは関係が消えた・生えたとは扱わない。
    # 範囲外へ出た現存項目は現在の正本、範囲へ入った既存項目は基準版と照合する。
    before_relation_content = dict(before_content)
    for key in scope_entry:
        before_relation_content[key] = auxiliary["content"][key]
    current_relation_content = dict(current_content)
    for key in scope_exit:
        if key in project.nodes:
            current_relation_content[key] = project.nodes[key]
    before_relations = set()
    for key, item in before_relation_content.items():
        before_relations |= relation_records(project, before, key, item)
    current_relations = set()
    for key, item in current_relation_content.items():
        current_relations |= relation_records(project, current, key, item)
    relation_added = current_relations - before_relations
    relation_removed = before_relations - current_relations
    relation_changes = (_relation_rows(relation_added, "added")
                        + _relation_rows(relation_removed, "removed"))

    # 現在の全体グラフは影響探索にだけ使い、関係差分は比較範囲で確定する。
    current_graph_relations = set()
    for key, item in project.nodes.items():
        current_graph_relations |= relation_records(project, current, key, item)
    edges = {(source, target) for source, _, _, _, target
             in before_relations | current_relations | current_graph_relations}
    affected = set()
    relation_endpoints = set()
    supersedes_endpoints = set()
    for source, _, _, relation, target in relation_added | relation_removed:
        for key in (source, target):
            relation_endpoints.add(key)
            if relation == "supersedes":
                supersedes_endpoints.add(key)
            if key not in seed:
                affected.add(key)
                reason(key, "relation_endpoint")
    # 範囲の出入りだけの項目と、通常の関係先は下流へ一律に広げない。
    # 置き換え関係は旧項目の位置づけを変えるため、その下流までたどる。
    propagation = (seed - scope_entry - scope_exit) | (seed & added_target_ids)
    propagation |= supersedes_endpoints
    for key in _closure(edges, propagation, "downstream"):
        if key not in seed:
            affected.add(key)
            reason(key, "downstream")
    targets = {key for ids in change["targets"].values() for key in ids}
    for key in _upstream_paths(edges, targets | set(impact_candidates),
                               seed | relation_endpoints):
        if key not in seed:
            affected.add(key)
            reason(key, "upstream_path")
    for key in impact_candidates:
        if key not in seed:
            affected.add(key)
            reason(key, "impact_candidate")
    affected -= seed
    full = bool(settings or unknown)
    recheck = seed | affected
    if full:
        # 全体確認では現在の対象範囲を再確認へ含め、対象外と矛盾させない。
        recheck |= current_scope
        for key in sorted(current_scope - seed - affected):
            reason(key, "full_scope")
    unchanged = sorted(key for key in before_scope & current_scope
                       if before_content.get(key) is not None
                       and current_content.get(key) is not None
                       and key not in recheck)
    context = _closure(edges, recheck | set(impact_candidates), "upstream") - recheck
    if full:
        context -= current_scope
    for key in context:
        reason(key, "context")
    reason_texts = []
    if settings:
        reason_texts.append("設定や提案など判断の前提が変わったため（"
                            + "、".join(settings) + "）")
    if unknown:
        reason_texts.append("削除前の内容を確認できる保存済み正本がないため（"
                            + "、".join(sorted(unknown)) + "）")
    deleted_evidence = {}
    for key in sorted(deleted):
        deleted_evidence[key] = (evidence_sources.get(key) if key in evidence_sources else
                                 None if key in unknown else previous_revision)
    return {
        "purpose": purpose,
        "previous_revision": previous_revision,
        "scope": "full" if full else "limited",
        "evidence_state": "比較不能" if unknown else "変更を確認" if seed or settings else "一致",
        "reason": "、".join(reason_texts) + "。" if reason_texts else None,
        "added_items": sorted(added),
        "modified_items": sorted(modified),
        "changed_items": sorted(seed),
        "relation_only_items": sorted(relation_only),
        "deleted_items": sorted(deleted),
        "scope_exit_items": sorted(scope_exit),
        "affected_items": sorted(affected),
        "context_items": sorted(context),
        "recheck_items": sorted(recheck),
        "unchanged_items": unchanged,
        "outside_items": unchanged,
        "settings_changed": settings,
        "targets_added": sorted(added_target_ids),
        "target_changes": added_operations,
        "relation_changes": relation_changes,
        "item_changes": sorted(item_changes, key=lambda row: row["id"]),
        "reasons": {key: reasons[key] for key in sorted(reasons)},
        "evidence_sources": evidence_sources,
        "deleted_evidence": deleted_evidence,
        "unknown_items": sorted(unknown),
        "_before_content": before_content,
        "_current_content": current_content,
        "_before_images": before_images,
        "_current_images": current_images,
    }


def public_plan(plan):
    """内部の証拠本文を除き、statusや提示資料へ出す計画にする。"""
    return {key: value for key, value in plan.items() if not key.startswith("_")}


def full_expiry_plan(project, change, previous_revision, reason):
    """比較証拠を読めない場合の全体再確認計画を、通常の計画と同じ形式で返す。"""
    current_scope = sorted(snapshot(project, change)["content"])
    return {
        "purpose": "approval", "previous_revision": previous_revision,
        "scope": "full", "evidence_state": "比較不能", "reason": reason,
        "added_items": [], "modified_items": [], "changed_items": [],
        "relation_only_items": [], "deleted_items": [], "scope_exit_items": [],
        "affected_items": [], "context_items": [], "recheck_items": current_scope,
        "unchanged_items": [], "outside_items": [], "settings_changed": [],
        "targets_added": [], "target_changes": [], "relation_changes": [],
        "item_changes": [],
        "reasons": {key: ["evidence_unknown"] for key in current_scope},
        "evidence_sources": {}, "deleted_evidence": {},
        "unknown_items": current_scope,
    }


def plan_changes(plan, change):
    """計画の項目差分を、再提示の差分表示へ変換する。"""
    targets = change["targets"]
    changes = []
    for row in plan["item_changes"]:
        key = row["id"]
        old = plan["_before_content"].get(key)
        new = plan["_current_content"].get(key)
        if new is None:
            action = "削除" if key in targets["delete"] else "依存解除"
        elif old is None:
            action = "追加" if key in targets["add"] else "依存追加"
        else:
            action = "更新" if key in targets["update"] else "依存変更"
        entry = {"id": key, "action": action, "before": old, "after": new}
        old_hash = plan["_before_images"].get(key)
        new_hash = plan["_current_images"].get(key)
        if old_hash != new_hash:
            entry["image_change"] = {"before": old_hash, "after": new_hash}
        changes.append(entry)
    return changes


def presentation_files(project, change, revision, impact_candidates=()):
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
    settings = setting_changes(base, data)
    if settings:
        delta["setting_changes"] = settings
    if data.get("kind") == "bugfix":
        delta.update(kind="bugfix", symptom=data["symptom"], reproduction=data["reproduction"])
    if "proposal" in data:
        delta["proposal"] = data["proposal"]
    if "preserved_behaviors" in data:
        delta["preserved_behaviors"] = data["preserved_behaviors"]
    if "route" in data:
        delta["route"] = data["route"]
    approval = next((record for record in reversed(change["records"])
                     if record["type"] == "approval"), None)
    if approval and approval["revision"] != revision:
        # 再提示では、基準版からの全体差分に加えて、直近承認後に変わった分だけを示す。
        # 確認する範囲は変わった項目と影響先に限るが、承認は現在の版全体へ記録する。
        try:
            approved = load_snapshot(project, approval["revision"])
            plan = comparison_plan(project, change, "approval", approval["revision"],
                                   approved, data, impact_candidates)
            delta["since_approval"] = {
                "revision": approval["revision"],
                "changes": plan_changes(plan, change),
                "setting_changes": setting_changes(approved, data),
                "expiry": public_plan(plan),
            }
        except (OSError, ValueError, KeyError, TypeError):
            delta["since_approval"] = {
                "revision": approval["revision"],
                "changes": [],
                "setting_changes": [],
                "expiry": full_expiry_plan(
                    project, change, approval["revision"],
                    "承認時の保存済み正本を読めないため全体を再確認します。"),
            }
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
    unit = next((row for row in units if row.get("id") == change["id"]), {})
    delta, files = presentation_files(
        project, change, revision, unit.get("impact_candidates", []))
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
