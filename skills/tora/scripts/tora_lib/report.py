"""工程判定と保存済みの仕様から、閲覧用の状態とテスト到達を求める。"""

from collections import defaultdict

from .approval import ARCHIVE, load_snapshot, presented_delta
from .intake import question_topics
from .project import references
from .records import recorded_at
from .revision import digest
from .workflow import REVIEW_PHASES, frozen_completion, latest


COVERAGE_LABELS = ("承認済みあり", "接続あり・承認未確認", "未承認のみ", "削除済みのみ", "TEST未接続")


def matches(project, snapshot, key):
    return (digest(project.nodes.get(key)) == digest(snapshot["content"][key])
            and project.image_hashes.get(key) == snapshot.get("image_hashes", {}).get(key))


def history_records(change, unit):
    """完了後の追記を閲覧用の履歴から除く。"""
    records = change["records"]
    if unit["phase"] == "完了":
        completion = frozen_completion(change, records)
        return records[:records.index(completion)]
    return records


def history(project, units):
    """完了後の追記を除き、承認時の内容と現在の正本を項目単位で比べる。"""
    reports = []
    for unit in units:
        change = project.changes[unit["id"]]
        records = history_records(change, unit)
        completed = unit["phase"] == "完了"
        withdrawn = unit["phase"] == "取り下げ"
        approval = latest(records, "approval")
        shown = latest(records, "presentation")
        # 同じ版への承認は、継続判断や確認事項で実装が止まっても有効。
        approved = completed or unit["guidance"].get("approval_valid", False)
        if withdrawn:
            state = "取り下げ"
            delta = presented_delta(project, unit["id"], shown)
            unit = {**unit, "preserved_behaviors": list(delta.get("preserved_behaviors") or []),
                    "route": dict(delta["route"]) if delta.get("route") else {"mode": "standard"}}
            if delta.get("kind") == "bugfix":
                unit.update(kind="bugfix", symptom=delta["symptom"], reproduction=delta["reproduction"])
            if "proposal" in delta:
                unit = {**unit, "proposal": delta["proposal"]}
        elif approved:
            state = "完了" if completed else "承認済み"
        elif unit.get("can_approve"):
            state = "承認待ち"
        elif unit.get("can_request"):
            state = "提示待ち"
        else:
            state = "承認前"
        targets = change["targets"]
        keys = {key for group in targets.values() for key in group}
        snapshot_missing = False
        try:
            previous = load_snapshot(project, approval["revision"]) if approval and not withdrawn else {"content": {}}
        except (OSError, ValueError, KeyError, TypeError):
            # 承認時の正本を読めない場合は履歴を確認できないため、範囲全体を
            # 承認後に変わったものとして表示し、生成は止めない。
            previous = {"content": {}}
            snapshot_missing = True
        changed = {key for key in previous["content"] if not matches(project, previous, key)}
        if approval and not withdrawn and (not completed or snapshot_missing):
            changed.update(project.scope(change) - previous["content"].keys())
        # 証拠状態を分け、欠損を「変更を確認」と混同しない。
        # 後続承認との一致は下で独立に照合し、古い欠損が現在内容の承認を打ち消さない。
        if not approval or withdrawn:
            evidence_state = "比較不能" if snapshot_missing else "一致"
            item_evidence = {}
        elif snapshot_missing:
            evidence_state = "比較不能"
            item_evidence = {key: "比較不能" for key in changed}
        else:
            evidence_state = "変更を確認" if changed else "一致"
            item_evidence = {key: ("変更を確認" if key in changed else "一致")
                             for key in previous["content"]}
        questions = project.change_questions.get(unit["id"], [])
        reports.append(dict(unit=unit, change=change, records=records, state=state,
                            targets=set() if withdrawn else keys, withdrawn_targets=keys if withdrawn else set(),
                            previous=previous, changed=changed, questions=questions, shown=shown,
                            approval=approval, snapshot_missing=snapshot_missing,
                            evidence_state=evidence_state, item_evidence=item_evidence))
    # 後続の承認済み・完了の版と一致する内容は、その承認で確定している。
    # 一致しない編集（完了後の未承認編集など）は警告として残す。
    approved = [report for report in reports if report["state"] in ("承認済み", "完了") and report["approval"]]
    for report in reports:
        if not report["approval"] or not report["changed"]:
            continue
        successors = [other for other in approved if other is not report
                      and recorded_at(other["approval"]) > recorded_at(report["approval"])]
        report["changed"] = {
            key for key in report["changed"]
            if not any(key in other["previous"]["content"]
                       and matches(project, other["previous"], key)
                       for other in successors)
        }
    return reports


def question_rows(project, items, units):
    """取り込みの論点は変更提案で代表し、質問文は各項目に残す。"""
    grouped = set()
    intake_items = set()
    changes = {}
    for unit in units:
        ident = unit["id"]
        questions = project.change_questions.get(ident, [])
        intake = unit["intake"]
        if intake:
            texts = set(questions)
            texts.update(text for text, topic in question_topics(intake).items() if topic in questions)
            checked = project.scope(project.changes[ident]) | set(unit["impact_candidates"])
            intake_items.update(checked)
            grouped.update((key, text) for key in checked for text in texts)
        # 同じ論点に複数の未解決の判断事項がある場合は内訳を示す。
        digests = defaultdict(set)
        for summary in intake:
            for judgment in summary["judgments"]:
                if not judgment["resolved"]:
                    digests[judgment["topic"]].add(judgment["digest"])
        for question in questions:
            count = len(digests[question])
            text = f"{question}（判断事項{count}件）" if count > 1 else question
            changes[ident, text] = {"kind": "change", "id": ident, "text": text}

    rows = []
    seen = set()
    for key, item in items.items():
        for text in item.get("open_questions", []):
            marker = (None if key in intake_items else key, text)
            if (key, text) not in grouped and marker not in seen:
                seen.add(marker)
                rows.append({"kind": "item", "id": key, "text": text})
    rows.extend(changes.values())
    return rows


def decision_rows(project, items, units):
    """決定記録を優先し、変更履歴では論点ごとの最新の判断を使う。"""
    result = {"agreed": [], "delegated": []}
    seen = set()

    def decide(basis, kind, ident, text, note):
        if text not in seen:
            seen.add(text)
            result[basis].append({"kind": kind, "id": ident, "text": text, "note": note})

    for key, item in items.items():
        if project.kinds[key] == "DEC":
            decide(item["basis"], "item", key, item["decision"], item.get("delegation", "—"))
    for unit in units:
        if unit["phase"] == "取り下げ":
            continue
        ident = unit["id"]
        latest_by_topic = {}
        for row in history_records(project.changes[ident], unit):
            if row["type"] == "interview":
                for text in row["agreed"]:
                    decide("agreed", "change", ident, text, "—")
            elif row["type"] == "decision":
                latest_by_topic[row["topic"]] = row
        for row in latest_by_topic.values():
            if row["outcome"] != "deferred":
                basis = "delegated" if row["outcome"] == "delegated" else "agreed"
                decide(basis, "change", ident, row["topic"], row["reason"])
    return result


def display_rows(project, units, *, scope=None, change_id=None):
    """全体版と単一版のダイジェストに載せる行を表示順で確定する。"""
    keys = project.nodes if scope is None else scope
    items = {key: project.nodes[key] for key in sorted(keys)
             if key in project.nodes and project.kinds[key] in project.definitions["items"]}
    if scope is not None:
        units = []
    confirmations = (project.confirmation_rows if change_id is None
                     else project.approval_confirmations.get(change_id, []))
    rows = {
        "questions": question_rows(project, items, units),
        "confirmations": [{"kind": row.kind, "id": row.id, "text": row.topic}
                          for row in confirmations
                          if row.kind == "change" or (scope is None and row.id in items)],
    }
    if change_id is None:
        rows["decisions"] = decision_rows(project, items, units)
        # 変更単位への所属や参照数にかかわらず、項目の登録ごとに一度だけ数える。
        earlier = later = 0
        for item in items.values():
            for row in item.get("pending_confirmations", []):
                if row["blocks"] in REVIEW_PHASES:
                    earlier += 1
                else:
                    later += 1
        rows["confirmation_summary"] = (
            f"確認待ち　{len(rows['confirmations'])}件（レビュー以前の論点）　"
            f"項目の確認待ち　レビュー以前{earlier}件・承認以降{later}件（登録数）")
    return rows


def item_states(project, reports):
    owners = defaultdict(list)
    withdrawn = set()
    for report in reports:
        withdrawn.update(report["withdrawn_targets"])
        for key in report["targets"]:
            owners[key].append(report)
    result = {}
    for key in project.nodes:
        active = [r for r in owners[key] if r["state"] != "完了"]
        if active:
            states = [value for r in active for value in (r["unit"]["phase"], r["state"])]
        elif owners[key]:
            states = ["完了"] if any(not r["changed"] for r in owners[key]) else []
        elif key in withdrawn:
            states = ["取り下げた変更の対象"]
        else:
            states = ["変更対象外"]
        changed_reports = [r for r in reports if key in r["changed"]]
        if changed_reports:
            if all(r.get("item_evidence", {}).get(key) == "比較不能"
                   for r in changed_reports):
                states.append("承認履歴と比較不能")
            else:
                states.append("承認後に変更")
        if project.nodes[key].get("open_questions"):
            states.append("未決事項あり")
        result[key] = list(dict.fromkeys(states))
    return result


def deleted_tests(project, reports):
    """削除されたTESTは、保存済みの上流経路からだけ到達先を復元する。"""
    removed = defaultdict(set)
    for report in reports:
        if report["state"] == "取り下げ":
            continue
        change = report["change"]
        deleted = [key for key in change["targets"]["delete"]
                   if key.startswith("TEST-") and key not in project.nodes]
        if not deleted:
            continue
        base = change["base_revision"]
        if base != "empty" and (project.root / ARCHIVE / "revisions" / f"{base}.json").is_file():
            data = load_snapshot(project, base)
        else:
            data = {"content": {}, "definitions": {}}
            for old in reports:
                snapshot = old["previous"]
                if any(test in snapshot["content"] for test in deleted):
                    data = snapshot
                    break
        for test in deleted:
            todo = [test]
            seen = set()
            while todo:
                key = todo.pop()
                if key in seen or not data["content"].get(key) or ":" in key:
                    continue
                seen.add(key)
                if key in project.nodes:
                    removed[key].add(test)
                fields = data["definitions"][key.split("-", 1)[0]]["fields"]
                todo.extend(target for target, _ in references(fields, data["content"][key]))
    return removed


def coverage(project, scope, states, reports):
    """3.00では承認が変更単位に付くため、TESTの属する変更の状態で到達を分ける。

    承認済み・完了の変更対象は「承認済みあり」、変更対象外や取り下げた変更の対象は「接続あり・承認未確認」。
    未承認の変更対象だけなら「未承認のみ」、承認済み・完了の削除で消えた
    TESTだけなら「削除済みのみ」、到達するTESTが無ければ「TEST未接続」。
    承認後に変わったTESTと未決事項のあるTESTは承認済みとして数えない。
    依頼の詳細（statesが空）では承認状態を判定せず接続の有無だけを示す。
    """
    removed = deleted_tests(project, reports)
    owners = defaultdict(list)
    for report in reports:
        for key in report["targets"]:
            owners[key].append(report["state"])
    for key in sorted(scope):
        if project.kinds.get(key) not in project.definitions["items"] or project.kinds[key] == "TEST":
            continue
        tests = sorted(row["id"] for row in project.paths(key, "downstream")
                       if row["id"] in scope and project.kinds.get(row["id"]) == "TEST")
        gone = sorted(removed[key])
        if not states:
            label = "接続あり" if tests else "TEST未接続"
        elif any({"承認済み", "完了"} & set(states[test])
                 and not {"承認後に変更", "承認履歴と比較不能", "未決事項あり"}
                 & set(states[test]) for test in tests):
            label = "承認済みあり"
        elif any({"変更対象外", "取り下げた変更の対象"} & set(states[test]) for test in tests):
            label = "接続あり・承認未確認"
        elif tests or any(state not in ("承認済み", "完了")
                          for test in gone for state in owners[test]):
            label = "未承認のみ"
        elif gone:
            label = "削除済みのみ"
        else:
            label = "TEST未接続"
        yield key, label, tests, gone
