"""仕様の承認対象と、検証に使う実装の版を独立に計算する。"""

import hashlib
import json
from pathlib import Path


# 背景は参考情報として表示し、承認の判断に使う項目だけを版に含める。
OVERVIEW_LABELS = {
    "background": "背景", "purpose": "目的", "audience": "対象利用者",
    "goal": "ゴール", "out_of_scope": "やらないこと",
}
APPROVED_OVERVIEW = {key: label for key, label in OVERVIEW_LABELS.items() if key != "background"}

BUILD_RECORD = Path("specs/.tora/build.json")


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
    # 未設定の欄を省き、既存プロジェクトの承認済みリビジョンを保つ。
    for key in (*APPROVED_OVERVIEW, "title", "domains"):
        if key in project.config:
            data[key] = project.config[key]
    if change:
        data.update(targets=change["targets"], references=change["references"],
                    base_revision=change["base_revision"])
        if change.get("kind") == "import":
            data["source_maps"] = {path: candidate_digest(project.source_maps[path])
                                   for path in change["source_maps"]}
        if change.get("kind") == "bugfix":
            data.update(kind="bugfix", symptom=change["symptom"], reproduction=change["reproduction"],
                        proposal=change["proposal"])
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


def rendering_unit(unit):
    """描画に使う行動判定を保ち、CLIの操作案内と鮮度判定の結果を除く。"""
    unit = {key: value for key, value in unit.items() if key not in ("next_actions", "predecessor_guidance")}
    prep = unit.get("review_prep")
    if not prep or "generated_outputs" not in prep:
        return unit
    return {**unit,
            "review_prep": {key: value for key, value in prep.items()
                            if key not in ("generated_state", "generated_outputs")}}


def build_inputs(project, revision, units):
    # intake は候補の版を計算するためにこのモジュールを読み込む。
    from .intake import source_digest
    from .report import display_rows

    # 描画に使った版を記録し、同じ原典を再走査しない。
    sources = project.source_digests.copy()
    for data in project.source_maps.values():
        name = data["source"].get("path")
        if name is None or name in sources:
            continue
        try:
            sources[name] = source_digest(project.root, name, project.config["intake_exclude"])
        except (OSError, ValueError, RuntimeError):
            # 完了・取り下げ済みの変更では原典がなくても生成できる。
            sources[name] = None
    rendering = {"units": [rendering_unit(unit) for unit in units],
                 "display_rows": display_rows(project, units),
                 "questions": project.change_questions, "confirmations": project.confirmation_rows,
                 "approval_confirmations": project.approval_confirmations,
                 "warnings": project.warnings, "errors": project.errors}
    return {"revision": revision, "changes": digest(project.changes), "rendering": digest(rendering),
            "config": digest(project.config), "source_maps": digest(project.source_maps),
            "source_digests": sources, **project.versions}


def generated_state(project, units):
    """生成物の照合は変更単位によらず、正本全体について一度だけ行う。"""
    from .build import extra_outputs

    path = project.root / BUILD_RECORD
    try:
        if path.is_symlink() or path.parent.is_symlink():
            return "stale"
        if not path.exists():
            return "missing"
        if project.errors or not path.is_file():
            return "stale"
        record = json.loads(path.read_text(encoding="utf-8"))
        if not isinstance(record, dict) or record.pop("checksum", None) != digest(record):
            return "stale"
        files = record.pop("files", None)
        if not isinstance(files, dict) or not files or record != build_inputs(project, specification(project), units):
            return "stale"
        for name, expected in files.items():
            relative = Path(name)
            if relative.is_absolute() or ".." in relative.parts or relative.parts[:1] != ("specs",):
                return "stale"
            output = project.root
            for part in relative.parts:
                output = output / part
                if output.is_symlink():
                    return "stale"
            if not output.is_file() or hashlib.sha256(output.read_bytes()).hexdigest() != expected:
                return "stale"
        if any(extra_outputs(project.root, files)):
            return "stale"
    except (OSError, ValueError, TypeError, RecursionError):
        return "stale"
    return "current"
