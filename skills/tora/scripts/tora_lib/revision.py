"""仕様の承認対象と、検証に使う実装の版を独立に計算する。"""

import hashlib
import json
from pathlib import Path


def digest(data):
    # マッピングの順序とYAMLのコメントを除き、配列の順序を保つ。
    canonical = json.dumps(data, sort_keys=True, ensure_ascii=False,
                           separators=(",", ":"), allow_nan=False)
    return hashlib.sha256(canonical.encode()).hexdigest()


def candidate_digest(data):
    """候補の粒度、根拠の位置、対象範囲、原典の版を固定し、項目化の進捗を除く。"""
    source = data["source"]
    return digest({
        "id": data["id"],
        "source": {key: source.get(key) for key in ("locator", "path", "revision", "digest")},
        "target": data.get("target"),
        "candidates": [{key: row[key] for key in ("id", "title", "rationale", "entries")}
                       for row in data["candidates"]],
        "entries": [{"id": row["id"], "locator": row["locator"], "order": row.get("order"),
                     "out_of_scope": row["status"] == "out_of_scope"} for row in data["entries"]],
    })


def interpretation(fields):
    result = {}
    for name, field in fields.items():
        spec = {key: value for key, value in field.items() if key not in ("label", "display")}
        if "choices" in spec:
            spec["choices"] = sorted(spec["choices"])
        if "relations" in spec:
            spec["relations"] = {key: value["targets"] for key, value in spec["relations"].items()}
        if "columns" in spec:
            spec["columns"] = interpretation(spec["columns"])
        result[name] = spec
    return result


def snapshot(project, change=None):
    """build と承認依頼で共有する。履歴、実行時刻、下流の追加は対象外。"""
    if change is None:
        scope = set(project.nodes)
    else:
        scope = project.scope(change)
    kinds = {project.kinds[key] for key in scope if key in project.nodes}
    definitions = project.definitions
    rules = {
        kind: {"fields": interpretation(project.fields(kind)),
               "key": definitions["registries"].get(kind, {}).get("key")}
        for kind in kinds
    }
    data = {
        "format": project.config["format_version"],
        # 運用設定の review_limit、intake_exclude、forbidden_terms は含めない。
        "review_policy": project.config["review_policy"],
        "definitions": rules,
        "id": {k: definitions["id"][k] for k in ("domain", "serial")},
        "content": {key: project.nodes.get(key) for key in scope},
    }
    images = {key: project.image_hashes[key] for key in scope if key in project.image_hashes}
    if images:
        data["image_hashes"] = images
    # 目的が未設定の既存プロジェクトでは承認済みのリビジョンを保つ。
    if "purpose" in project.config:
        data["purpose"] = project.config["purpose"]
    for key in ("title", "domains"):
        if key in project.config:
            data[key] = project.config[key]
    if change:
        data.update(targets=change["targets"], references=change["references"],
                    base_revision=change["base_revision"])
        if change.get("kind") == "import":
            data["source_maps"] = {path: candidate_digest(project.source_maps[path])
                                   for path in change["source_maps"]}
        # 個別の TEST の入力版もこの処理を使う。提案は変更単位の受入条件にだけ含める。
        if "proposal" in change and not project.spec_rules(scope):
            data["proposal"] = change["proposal"]
        # 欄が無い既存の変更単位では承認済みのリビジョンを保つ。
        if "preserved_behaviors" in change:
            data["preserved_behaviors"] = list(change["preserved_behaviors"])
        # 工程の重さの選択も承認対象に含め、承認後に勝手に軽くできないようにする。
        if "route" in change:
            data["route"] = dict(change["route"])
    else:
        # 登録簿の行順も全体の生成物に反映する。
        data["registries"] = project.registries
    return data


def specification(project, change=None):
    return digest(snapshot(project, change))


def implementation_files(root, files):
    """コード、束縛コメント、テスト、設定、依存定義の現物を含む。"""
    root = root.resolve()
    inputs = []
    for name in files:
        relative = Path(name)
        path = (root / relative).resolve()
        if relative.is_absolute() or not path.is_relative_to(root):
            raise ValueError(f"プロジェクト内の相対パスを指定してください（{name}）")
        inputs.append({"path": name, "hash": hashlib.sha256(path.read_bytes()).hexdigest()})
    return inputs


def implementation_version(files):
    return digest({item["path"]: item["hash"] for item in files})


def implementation(root, files):
    return implementation_version(implementation_files(root, files))
