"""既存資料の取り込みと原典対応表の検証。"""

from collections import Counter, defaultdict
from datetime import date
from hashlib import sha256
from pathlib import Path
from unicodedata import normalize

from jsonschema import Draft202012Validator
import yaml

from .bindings import scan_bindings
from .definitions import object_schema
from .project import read_yaml
from .records import REVISION, array
from .revision import candidate_digest, digest


TEXT = {"type": "string", "pattern": r"\S"}
IDS = array(TEXT, 1)
STATUSES = ("pending", "mapped", "out_of_scope", "unconfirmed")
SOURCE = object_schema({
    "locator": TEXT, "path": TEXT, "revision": TEXT, "digest": REVISION,
}, optional=("path", "revision", "digest"))
CANDIDATE = object_schema({
    "id": TEXT, "title": TEXT, "rationale": TEXT, "entries": IDS, "item": TEXT,
}, optional=("item",))
ENTRY = object_schema({
    "id": TEXT, "locator": TEXT, "status": {"enum": list(STATUSES)},
    "order": {"type": "integer", "minimum": 1}, "items": IDS, "reason": TEXT,
    "divergence": TEXT, "decision": TEXT, "verified_at": TEXT, "verified_by": TEXT,
}, optional=("order", "items", "reason", "divergence", "decision", "verified_at", "verified_by"))
JUDGMENT = object_schema({
    "topic": TEXT, "kind": {"enum": ["duplicate", "conflict", "unresolved"]},
    "reason": TEXT, "entries": IDS, "items": IDS,
    "questions": IDS,
}, optional=("entries", "items", "questions"))
MAP = Draft202012Validator(object_schema({
    "id": TEXT, "source": SOURCE, "target": TEXT,
    "candidates": array(CANDIDATE, 1), "entries": array(ENTRY, 1),
    "judgments": {**array(JUDGMENT), "uniqueItems": False},
}, optional=("target", "judgments")))


def validate_map(data):
    error = next(MAP.iter_errors(data), None)
    if error:
        location = ".".join(map(str, error.absolute_path))
        raise ValueError(f"{location} {error.message}")
    source = data["source"]
    if "path" in source and "digest" not in source:
        raise ValueError("source.path には digest が必要です。")
    for group in ("entries", "candidates"):
        ids = [row["id"] for row in data[group]]
        if len(set(ids)) != len(ids):
            raise ValueError(f"{group} のIDが重複しています。")
    for entry in data["entries"]:
        status = entry["status"]
        if status == "mapped" and "items" not in entry:
            raise ValueError("mapped には items が必要です。")
        if status in ("unconfirmed", "out_of_scope") and "reason" not in entry:
            raise ValueError(f"{status} には reason が必要です。")
        if status == "out_of_scope" and "order" in entry:
            raise ValueError("out_of_scope に order は指定できません。")
        if ("divergence" in entry) != ("decision" in entry):
            raise ValueError("divergence と decision は組で指定してください。")
        if ("verified_at" in entry) != ("verified_by" in entry):
            raise ValueError("verified_at と verified_by は組で指定してください。")
        if "verified_at" in entry:
            if status != "mapped":
                raise ValueError("verified_at と verified_by は mapped に指定してください。")
            if date.fromisoformat(entry["verified_at"]).isoformat() != entry["verified_at"]:
                raise ValueError("verified_at は YYYY-MM-DD で指定してください。")


def defer(project, change, category, message):
    """完了済み変更では警告に落とすため、対応表の検証結果を工程判定まで保留する。"""
    project.intake_issues.setdefault(change["id"], []).append(
        {"category": category, "target": change["id"], "message": message})


def check_references(project, change, path, data):
    def check_item(key, kind=None):
        # 対応付け先には項目だけでなく登録簿の行（glossary:用語 など）も指定できる。
        if key in project.unavailable:
            defer(project, change, "pack", f"{path} の参照先 {key} は未有効です。pack enable {project.unavailable[key]} を実行してください。")
        elif key not in project.nodes:
            registry, sep, _ = key.partition(":")
            if sep and registry in project.definitions["registries"]:
                defer(project, change, "reference",
                      f"{path} の参照先 {key} は登録簿 {registry} にありません。登録簿の行のキーを確認してください。")
            else:
                defer(project, change, "reference", f"{path} の参照先 {key} がありません。")
        elif kind and project.kinds[key] != kind:
            defer(project, change, "reference", f"{path} の参照先 {key} は {kind} である必要があります。")

    ident = change["id"]
    entries = {entry["id"] for entry in data["entries"]}
    for row in data["candidates"] + data.get("judgments", []):
        for key in row.get("entries", []):
            if key not in entries:
                defer(project, change, "reference", f"{path} の節 {key} がありません。")
        if "item" in row:
            check_item(row["item"], "REQ")
            if row["item"] in change["targets"]["delete"]:
                defer(project, change, "structure", f"候補の REQ {row['item']} は削除対象にできません。")
    for row in data["entries"]:
        for key in row.get("items", []):
            check_item(key)
            if key in change["targets"]["delete"]:
                defer(project, change, "structure", f"対応行の対応付け先 {key} は削除対象にできません。")
        if "decision" in row:
            check_item(row["decision"], "DEC")
            if row["decision"] in change["targets"]["delete"]:
                defer(project, change, "structure", f"差異の判断 {row['decision']} は削除対象にできません。")
    for row in data.get("judgments", []):
        for key in row.get("items", []):
            check_item(key)


def load_maps(project, change):
    ids = set()
    items = set()
    for path in change.get("source_maps", []):
        file = project.root / path
        try:
            if file.resolve() != project.root.resolve() / path:
                raise ValueError("対応表の別名やシンボリックリンクは使えません。")
            if not file.exists():
                continue
            if not file.is_file():
                raise ValueError("対応表は通常ファイルで指定してください。")
            data = read_yaml(file)
            validate_map(data)
            project.source_maps[path] = data
            if data["id"] in ids:
                raise ValueError(f"対応表ID {data['id']} が重複しています。")
            ids.add(data["id"])
            for candidate in data["candidates"]:
                if "item" in candidate:
                    if candidate["item"] in items:
                        raise ValueError(f"候補の item {candidate['item']} が重複しています。")
                    items.add(candidate["item"])
            check_references(project, change, path, data)
        except (OSError, ValueError, TypeError, RuntimeError, yaml.YAMLError) as error:
            defer(project, change, "structure", f"{path} {error}")


def management_file(relative):
    """TORAの正本・生成物・管理ファイルは、原典の版の対象にしない。

    対応表（specs/intake/*.source-map.yaml）、変更記録（specs/changes/*.yaml）、
    設定（specs/tora.yaml）、項目化で増える正本（specs/yaml/ 以下）、
    build の生成物（specs/spec.md、specs/spec.html、specs/markdown/ 以下）、
    request や build が保存する版（specs/.tora/ 以下）は、取り込みの進行で
    必ず変わる。原典ディレクトリ（specs 自体やプロジェクトルート）に含めると、
    提示・項目化・生成のたびに digest が変わり、永遠に一致しなくなるため除く。
    """
    parts = relative.parts
    if parts[:1] != ("specs",):
        return False
    rest = parts[1:]
    return (rest in (("tora.yaml",), ("spec.md",), ("spec.html",))
            or rest[:1] in (("yaml",), (".tora",), ("markdown",))
            or (len(rest) == 2 and rest[0] == "intake" and rest[1].endswith(".source-map.yaml"))
            or (len(rest) == 2 and rest[0] == "changes" and rest[1].endswith(".yaml")))


VCS_DIRS = (".git", ".svn", ".hg")


def vcs_path(relative):
    """バージョン管理の管理領域（.git・.svn・.hg）か、その配下かどうか。

    git add やコミット、svn・hg の操作で必ず変わるため、原典の版の対象に
    しない。プロジェクトルートを原典にすると、提示・確認後にコミットする
    通常の進め方で digest が変わり、一致し直すまで進めなくなる。
    入れ子リポジトリ（サブモジュールや同梱チェックアウト）の管理領域も
    同じ理由で除く。作業ツリーのファイル自体は除かないので、原典の内容は
    そのまま版に固定される。worktree やサブモジュールでは .git がファイル
    形式になるため、ファイル・ディレクトリの別なく名前で判定する。
    """
    return any(part in VCS_DIRS for part in relative.parts)


def source_content(path):
    """原典では独立した有効な束縛コメント行だけを除き、他のバイトを保つ。"""
    data = path.read_bytes()
    lines, _ = scan_bindings(path, data)
    omit = {number for number, standalone, _, entries in lines
            if standalone and all(entry for _, entry in entries)}
    if not omit:
        return data
    # BOM はコメント行に含めず、元のファイルの先頭に残す。
    bom = b"\xef\xbb\xbf" if data.startswith(b"\xef\xbb\xbf") else b""
    lines = data[len(bom):].splitlines(keepends=True)
    return bom + b"".join(raw for number, raw in enumerate(lines) if number not in omit)


def source_digest(root, name, exclude=()):
    """ディレクトリは原典からの相対パスと各ファイルのハッシュを固定する。

    TORAの正本・生成物・管理ファイル（management_file）とバージョン管理の
    管理領域（vcs_path）は、取り込みの進行やコミットで変わるため、
    ディレクトリに含まれていても除く。specs 自体やプロジェクトルートを
    原典にした場合も、除いた残りの原典ファイルで版を固定する。
    """
    root = root.resolve()
    relative = Path(name)
    if relative.is_absolute() or ".." in relative.parts:
        raise ValueError(f"プロジェクト内の相対パスを指定してください（{name}）。")
    if management_file(relative):
        raise ValueError(f"TORAの正本・生成物・管理ファイルそのものは原典にできません（{name}）。"
                         "原典のファイルや、それを含むディレクトリを指定してください。")
    if vcs_path(relative):
        raise ValueError(f"バージョン管理の管理領域（.git・.svn・.hg）そのものや、その配下は"
                         f"原典にできません（{name}）。"
                         "原典のファイルや、それを含むディレクトリを指定してください。")
    excluded = {Path(item) for item in exclude}
    source = root / relative
    # シンボリックリンクで管理領域そのものを指す指定も原典にできない。
    resolved_source = source.resolve()
    if resolved_source.is_relative_to(root) and vcs_path(resolved_source.relative_to(root)):
        raise ValueError(f"バージョン管理の管理領域（.git・.svn・.hg）そのものや、その配下は"
                         f"原典にできません（{name}）。"
                         "原典のファイルや、それを含むディレクトリを指定してください。")
    files = {}

    def is_excluded(path, relative_path):
        if not excluded or not any(relative_path.is_relative_to(item) for item in excluded):
            return False
        if path == source:
            raise ValueError(f"intake_exclude の対象やその配下は原典にできません（{name}）。")
        return True

    def visit(path, parents):
        relative_path = path.relative_to(root)
        if is_excluded(path, relative_path):
            return
        resolved = path.resolve(strict=True)
        if not resolved.is_relative_to(root):
            raise ValueError(f"原典がプロジェクト外を指しています（{path}）。")
        resolved_path = resolved.relative_to(root)
        if is_excluded(path, resolved_path):
            return
        if path != source and (vcs_path(relative_path) or vcs_path(resolved_path)):
            return
        if path.is_file():
            if management_file(relative_path) or management_file(resolved_path):
                return
            files[path.relative_to(source).as_posix()] = sha256(source_content(path)).hexdigest()
        elif path.is_dir():
            if resolved in parents:
                raise ValueError(f"原典のディレクトリが循環しています（{path}）。")
            for child in sorted(path.iterdir()):
                visit(child, parents | {resolved})
        elif path == source:
            raise ValueError(f"原典はファイルまたはディレクトリで指定してください（{name}）。")

    visit(source, set())
    if source.is_file():
        if "." not in files:
            raise ValueError(f"TORAの正本・生成物・管理ファイルそのものは原典にできません（{name}）。"
                             "原典のファイルや、それを含むディレクトリを指定してください。")
        return files["."]
    if not files:
        if excluded:
            raise ValueError(f"原典 {name} に除外後のファイルがありません。"
                             "原典の範囲と intake_exclude を確認してください。")
        raise ValueError(f"原典 {name} に、TORAの正本・生成物・管理ファイルやバージョン管理の"
                         "管理領域以外のファイルがありません。"
                         "原典の範囲を確認してください。")
    return digest(sorted(files.items()))


def confirmation(records, path, current):
    presented = confirmed = False
    for record in records:
        if record.get("source_map") != path:
            continue
        if record["type"] == "intake_presentation":
            presented = record["digest"] == current
            confirmed = False
        elif record["type"] == "intake_confirmation":
            confirmed = presented and record["digest"] == current
    return presented, confirmed


def title_key(title):
    return "".join(normalize("NFKC", title).casefold().split())


def duplicates(project, summaries):
    """同じタイトルの候補と既存REQを全対応表にわたって照合する。"""
    titles = defaultdict(list)
    for summary in summaries:
        for candidate in summary["candidates"]:
            titles[title_key(candidate["title"])].append((summary, candidate))
    existing = defaultdict(set)
    for key, kind in project.kinds.items():
        if kind == "REQ":
            existing[title_key(project.nodes[key]["title"])].add(key)
    for title, group in titles.items():
        seen = set()
        for summary, candidate in group:
            # 同じ対応表内の候補群では、検出判断を対応表×タイトルで1件にまとめる。
            if id(summary) in seen:
                continue
            seen.add(id(summary))
            others = existing[title] - {row.get("item") for current, row in group if current is summary}
            if len(group) == 1 and not others:
                continue
            entries = {entry for current, row in group if current is summary for entry in row["entries"]}
            # 候補同士の重複は、同じ節を指す別件の判断では抑止しない。
            # 候補群のREQを判断の items が全部覆う場合だけ、その重複への判断とみなす。
            group_items = {row.get("item") for _, row in group}
            matches = [j for j in summary["judgments"] if j["kind"] == "duplicate"
                       and entries <= set(j.get("entries", []))
                       and others <= set(j.get("items", []))
                       and (len(group) == 1 or (None not in group_items
                                                and group_items <= set(j.get("items", []))))]
            if matches:
                continue
            names = [f"{current['id']}/{row['id']}" for current, row in group] + sorted(others)
            summary["judgments"].append({
                "kind": "duplicate", "topic": candidate["title"],
                "reason": "REQタイトルの重複（" + "、".join(names) + "）",
                "entries": sorted(entries), "items": sorted(others), "detected": True,
            })


def pending_message(entry):
    label = f"{entry['id']}（{entry['locator']}）"
    reason = entry.get("reason", "項目への対応付けがありません。")
    status = "未対応" if entry["status"] == "pending" else "未確認"
    message = f"{label} {status}（{reason}）"
    if "order" in entry:
        return message + " 対応付けるか、order を外して後回しにしてください。"
    return message + " order がないため今回は後回しです。"


def check_progress(project, change, summary, targets, scope):
    path = summary["path"]
    warnings = summary["warnings"]
    stops = summary["stop_reasons"]
    source = summary["source"]
    if "path" not in source and "revision" not in source:
        warnings.append("原典の版を固定できません。プロジェクト内の原典は source.path と digest を、"
                        "外部の原典は source.revision に版を記してください。")
    elif "path" in source:
        try:
            current = source_digest(project.root, source["path"], project.config["intake_exclude"])
            project.source_digests[source["path"]] = current
            summary["source_digest"] = current
            if current != source["digest"]:
                stops.append(f"原典 {source['path']} の digest が一致しません。差分と対応する項目を再確認し、"
                             "確認した版の digest を対応表に記して、候補を再提示し粒度確認を受け直してください。")
        except (OSError, ValueError, RuntimeError) as error:
            message = f"{path} 原典を確認できません。{error}"
            project.issue("reference", change["id"], message)
            stops.append(message)
    if not summary["confirmed"]:
        stops.append("REQ候補の粒度確認が必要です。import --present で候補一覧を提示し、"
                     "人の確認を import --confirm で記録してから項目化してください。")
    for candidate in summary["candidates"]:
        item = candidate.get("item")
        if summary["confirmed"] and item not in targets:
            stops.append(f"候補 {candidate['id']} の item（{item or '未記入'}）を"
                         "変更対象の REQ（add/update）に対応付けてください。")
        if item in project.nodes and project.kinds.get(item) == "REQ":
            title = project.nodes[item]["title"]
            if title_key(title) != title_key(candidate["title"]):
                stops.append(f"候補 {candidate['id']} のタイトル「{candidate['title']}」と "
                             f"{item} のタイトル「{title}」が食い違っています。"
                             "REQのタイトルを候補に合わせるか、候補を直して再提示し粒度確認を受け直してください。")
    shared = Counter(key for row in summary["candidates"] for key in row["entries"])
    for entry in summary["entries"]:
        label = f"{entry['id']}（{entry['locator']}）"
        if shared[entry["id"]] > 1:
            warnings.append(f"{label} は複数のREQ候補で共有されています。粒度が重なっていないか確認してください。")
        status = entry["status"]
        if status in ("pending", "unconfirmed"):
            if "order" in entry:
                stops.append(pending_message(entry))
            else:
                warnings.append(pending_message(entry))
        if status == "mapped":
            if "verified_at" not in entry:
                warnings.append(f"{label} は原典との突き合わせ未確認です。"
                                "突き合わせたら verified_by と verified_at を記してください。")
            for key in entry["items"]:
                if key not in targets:
                    stops.append(f"{label} の {key} は変更対象外です。add/update に加えて承認範囲に含めるか、"
                                 "items の対応付けを見直してください。登録簿の行は glossary:用語 のように指定します。")
        if "decision" in entry and entry["decision"] not in scope:
            message = (f"{label} の差異の判断 {entry['decision']} が変更対象と上流にありません。"
                       "DEC を add/update に加えるか、対象項目の上流（based_on）に結び付けて"
                       "承認範囲に含めてください。")
            # DECを承認範囲に入れる必要があるのは、採用する行（mapped）だけ。
            # 対象外・後回しなど採用しない行では警告に留め、採用時に止める。
            if status == "mapped":
                stops.append(message)
            else:
                warnings.append(message)


def question_topics(summaries):
    """同じ判断に結び付いた質問文を、変更単位内で一つの論点にまとめる。"""
    topics = defaultdict(set)
    for summary in summaries:
        for judgment in summary["judgments"]:
            if not judgment["resolved"]:
                for question in judgment.get("questions", []):
                    topics[question].add(judgment["topic"])
    # 複数の論点にまたがる質問は独立して残す。
    return {question: next(iter(names)) for question, names in topics.items() if len(names) == 1}


def summarize(project, change, records, *, frozen=False):
    summaries = []
    for path in change.get("source_maps", []):
        data = project.source_maps.get(path)
        summary = {
            "path": path, "digest": None, "presented": False, "confirmed": False,
            "candidates": [], "entries": [], "judgments": [], "counts": dict.fromkeys(STATUSES, 0),
            "stop_reasons": [], "warnings": [],
        }
        summaries.append(summary)
        if not data:
            message = f"原典対応表 {path} を確認できません。"
            if frozen:
                summary["warnings"].append(message)
            else:
                project.issue("reference", change["id"], message)
                summary["stop_reasons"].append(message)
            continue
        current = candidate_digest(data)
        presented, confirmed = confirmation(records, path, current)
        summary.update(data, digest=current, presented=presented, confirmed=confirmed,
                       judgments=[dict(row) for row in data.get("judgments", [])])
        for entry in data["entries"]:
            summary["counts"][entry["status"]] += 1
    if not summaries:
        return summaries
    decisions = {(r["topic"], r.get("judgment")): r for r in records if r["type"] == "decision"}
    if not frozen:
        targets = set(change["targets"]["add"] + change["targets"]["update"])
        scope = project.scope(change) - set(change["targets"]["delete"])
        duplicates(project, summaries)
        for summary in summaries:
            if summary["digest"]:
                check_progress(project, change, summary, targets, scope)
        if all(summary["confirmed"] for summary in summaries):
            covered = {row.get("item") for summary in summaries for row in summary["candidates"]}
            for key in sorted(targets - covered):
                if project.kinds.get(key) == "REQ":
                    summaries[0]["stop_reasons"].append(f"{key} は候補にない未確認の粒度です。候補一覧を見直してください。")
    for summary in summaries:
        for judgment in summary["judgments"]:
            content = {key: judgment.get(key) for key in ("topic", "kind", "reason", "entries", "items")}
            if "questions" in judgment:
                content["questions"] = judgment["questions"]
            judgment["digest"] = digest(content)
            record = decisions.get((judgment["topic"], judgment["digest"]), {})
            judgment["resolved"] = record.get("outcome") == "resolved"
            if not frozen and not judgment["resolved"]:
                summary["stop_reasons"].append(f"判断事項（{judgment['topic']}） {judgment['reason']}")
        for message in summary["warnings"] + summary["stop_reasons"]:
            project.issue("judgment", change["id"], f"{summary['path']} {message}")
    return summaries
