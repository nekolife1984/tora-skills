"""工程判定と保存済みの仕様から、閲覧用の状態とテスト到達を求める。"""

from collections import defaultdict
from datetime import date

from .approval import ARCHIVE, load_snapshot, presented_delta
from .project import references
from .records import recorded_at
from .workflow import frozen_completion, latest, pending


COVERAGE_LABELS = ("承認済みあり", "接続あり・承認未確認", "未承認のみ", "削除済みのみ", "TEST未接続")


def matches(project, snapshot, key):
    return (project.nodes.get(key) == snapshot["content"][key]
            and project.image_hashes.get(key) == snapshot.get("image_hashes", {}).get(key))


def history(project, units):
    """完了後の追記を除き、承認時の内容と現在の正本を項目単位で比べる。"""
    reports = []
    for unit in units:
        change = project.changes[unit["id"]]
        records = change["records"]
        completed = unit["phase"] == "完了"
        withdrawn = unit["phase"] == "取り下げ"
        if completed:
            completion = frozen_completion(change, records)
            records = records[:records.index(completion)]
        approval = latest(records, "approval")
        shown = latest(records, "presentation")
        approved = completed or unit.get("can_implement", False)
        if withdrawn:
            state = "取り下げ"
            delta = presented_delta(project, unit["id"], shown)
            unit = {**unit, "preserved_behaviors": list(delta.get("preserved_behaviors") or []),
                    "route": dict(delta["route"]) if delta.get("route") else {"mode": "standard"}}
            if "proposal" in delta:
                unit = {**unit, "proposal": delta["proposal"]}
        elif approved:
            state = "完了" if completed else "承認済み"
        elif unit.get("can_approve"):
            state = "承認待ち"
        elif approval and approval["revision"] != unit["revision"]:
            state = "再承認待ち"
        elif unit.get("can_request"):
            state = "提示待ち"
        else:
            state = "承認前"
        targets = change["targets"]
        keys = set() if withdrawn else {key for group in targets.values() for key in group}
        previous = load_snapshot(project, approval["revision"]) if approval and not withdrawn else {"content": {}}
        changed = {key for key in previous["content"] if not matches(project, previous, key)}
        if approval and not completed and not withdrawn:
            changed.update(project.scope(change) - previous["content"].keys())
        questions, topics, waived = pending(records, unit["revision"], date.today())
        if completed or withdrawn:
            questions = []
        else:
            questions.extend(topic for topic in topics if not waived.get(topic))
            for summary in unit["intake"]:
                questions.extend(j["topic"] for j in summary["judgments"] if not j["resolved"])
        reports.append(dict(unit=unit, change=change, records=records, targets=keys, state=state,
                            previous=previous, changed=changed, questions=list(dict.fromkeys(questions)), shown=shown,
                            approval=approval))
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


def item_states(project, reports):
    owners = defaultdict(list)
    for report in reports:
        for key in report["targets"]:
            owners[key].append(report)
    result = {}
    for key in project.nodes:
        active = [r for r in owners[key] if r["state"] != "完了"]
        if active:
            states = [value for r in active for value in (r["unit"]["phase"], r["state"])]
        elif owners[key]:
            states = ["完了"] if any(not r["changed"] for r in owners[key]) else ["承認後に変更"]
        else:
            states = ["変更対象外"]
        if any(key in r["changed"] for r in reports):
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

    承認済み・完了の変更対象は「承認済みあり」、変更対象外の既存TESTは「接続あり・承認未確認」。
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
                 and not {"承認後に変更", "未決事項あり"} & set(states[test]) for test in tests):
            label = "承認済みあり"
        elif any("変更対象外" in states[test] for test in tests):
            label = "接続あり・承認未確認"
        elif tests or any(state not in ("承認済み", "完了")
                          for test in gone for state in owners[test]):
            label = "未承認のみ"
        elif gone:
            label = "削除済みのみ"
        else:
            label = "TEST未接続"
        yield key, label, tests, gone
