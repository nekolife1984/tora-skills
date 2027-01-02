"""変更単位の履歴と正本から工程を導出する。"""

from collections import defaultdict
from datetime import date, datetime
from typing import NamedTuple

from jsonschema import Draft202012Validator
import yaml

from .approval import (comparison_plan, differences, full_expiry_plan, load_snapshot,
                       public_plan, setting_changes)
from .bindings import binding_changes, binding_problems
from .generate import supplemental_guides
from .intake import load_maps, question_topics, summarize
from .project import CHANGES, read_yaml
from .testing import latest_test_results, plan_problem, test_requirements
from .records import CHANGE, PHASES, recorded_at, validate_change, validate_record
from .revision import (digest, generated_state, implementation_files, implementation_version,
                       snapshot, specification)


def interview_action(proposal):
    return (
        "既存設定を確認し、未決事項だけを聞く\n"
        "1. 利用者範囲を聞く。init の既定値 public だけでは確認済みと扱わず、依頼者に確認してから設定する\n"
        "2. 背景、目的、対象利用者、ゴール、やらないことを聞く。未定の項目は省略できる\n"
        "3. 材料を確認して必要なパックを提案し、合意してから有効化する\n"
        "4. プロジェクト題名、ドメイン名、変更対象の範囲を確認する\n"
        "   範囲が明確で1つの成果に収まり、削除や広い更新を含まない場合は、対象範囲を提案文に残し、承認依頼の提示時に確認する\n"
        "   それ以外は項目作成前に変更単位の分け方と対象範囲を確認する\n"
        "5. specs/tora.yaml の review_policy に利用者範囲を、specs/tora.yaml の purpose に目的を、"
        "background、audience、goal、out_of_scope に概要の残りの項目を、title と domains に題名を設定する\n"
        f"6. {proposal}、聞き取りで決まったことと未決事項を追記する"
    )


PRESENTATION_GUIDANCE = "提示文は references/review.md の定型に従い、返信に依頼IDを含めるよう求めない"
POLICY_CHECK = "specs/tora.yaml の review_policy を確認する"
MISSING_COMPLETION = "完了記録（completion）がありません。"
REREVIEW_ACTION = "現在の仕様を再レビューし、結果を記録する"
REVIEW_LABELS = {"review": "仕様レビュー", "implementation_review": "実装レビュー"}
ERROR_ACTION = "検証エラーを修正して再検証する"
WITHDRAWAL_GUIDANCE = "人が中止を決めた場合は"
PARTIAL_REASONS = {
    "evidence_gap": ("証拠不足", "追加確認や証拠の収集を行い、意味的チェックを再判定する。"
                     "例外として残す場合は、影響と期限を依頼者または承認者に確認する"),
    "implementation_gap": ("実装未達", "実装を修正し、check --after で記録し直してから再テストと再判定を行う"),
    "rejudgeable": ("再判定可能", "証拠を読み直し、意味的チェックを再判定する"),
    None: ("種類未記録", "partialの理由の種類を判定し、--partial-reason を付けて意味的チェックを記録し直す"),
}
POLICY_GUIDANCE = {
    "personal": "個人（personal）は通常利用を中心に考える",
    "limited": "限定（limited）は通常利用に加え、権限とデータの取り違えを確認する",
    "public": "公開（public）は悪用への対策、権限、入力検証、認証情報の扱いを最初から考える",
}
GUIDANCE = {
    "聞き取り": (interview_action("変更提案を確認し"), ["interview"]),
    "作成": ("正本を整え、影響候補への対応を記録する", ["authoring"]),
    "レビュー": ("生成物を確認し、独立した仕様レビューを記録する", ["review"]),
    "承認": (f"提示された版の差分と詳細を人が確認する。{PRESENTATION_GUIDANCE}", ["review"]),
    "実装": ("承認済みの仕様に対応する実装と検証対象を記録する", ["implementation"]),
    "検証": ("テスト、受入判定、意味的チェック、実装レビューを確認する", ["verification"]),
    "完了": ("完了した変更と記録を確認し、SKILL.md の定型で報告する。冒頭に結論を示す。"
           "追加依頼や未決が出たら新しい変更単位を作り、未決を質問した時点で記録する", ["interview"]),
    "取り下げ": ("取り下げの判断と履歴を確認する。続きは新しい変更単位で扱う", ["review"]),
}


def load_changes(project):
    for ident, item in project.nodes.items():
        for confirmation in item.get("pending_confirmations", []):
            if "due" in confirmation:
                try:
                    date.fromisoformat(confirmation["due"])
                except ValueError:
                    project.issue("structure", ident, "確認待ちの due は YYYY-MM-DD で指定してください。")
            if confirmation["blocks"] not in PHASES:
                project.issue("structure", ident, f"確認待ち（{confirmation['what']}）の blocks が不正です。"
                              f"工程名を指定してください（{'、'.join(PHASES)}）。")
    for path in sorted((project.root / CHANGES).glob("*.yaml")):
        try:
            change = read_yaml(path)
            error = next(Draft202012Validator(CHANGE).iter_errors(change), None)
            if error:
                raise ValueError(error.message)
            ident = change["id"]
            if ident in project.changes:
                raise ValueError(f"変更ID {ident} が重複しています。")
            project.changes[ident] = change
            project.change_paths[ident] = path
            load_maps(project, change)
        except (OSError, ValueError, TypeError, yaml.YAMLError) as error:
            project.issue("structure", path.name, f"{path.name} {error}")


def stage(phase, reasons=(), decisions=(), back=None, *, action=None, kind=None):
    default_action, docs = GUIDANCE[phase]
    return {
        "phase": phase, "stop_reasons": list(reasons), "human_decisions": list(decisions),
        "next_actions": [action or default_action], "return_to": back or phase,
        "guidance": {"kind": kind or ("review" if phase == "レビュー" else "phase")},
        "references": [f"references/{doc}.md" for doc in docs],
    }


def route_of(change):
    """route が無い既存の変更単位は通常ルートとして扱う。"""
    return dict(change["route"]) if change.get("route") else {"mode": "standard"}


def frozen_route(project, revision, change):
    """完了・取り下げ後は、その時点のリビジョンに凍結された route を表示する。"""
    try:
        frozen = load_snapshot(project, revision)
    except (OSError, ValueError):
        # 凍結が外れたことを黙って現在の値で置き換えない。
        project.issue("judgment", change["id"],
                      "完了・取り下げ時点の保存済み正本を読めないため、工程の重さは現在の変更ファイルの値を表示しています。保存済み正本を確認してください。")
        frozen = {}
    if "route" in frozen:
        return dict(frozen["route"])
    if frozen:
        return {"mode": "standard"}
    return route_of(change)


def preserved_targets(change):
    return [f"{change['id']}/preserved-{index}"
            for index, _ in enumerate(change.get("preserved_behaviors") or [], 1)]


def latest(records, kind):
    return next((r for r in reversed(records) if r["type"] == kind), None)


def recorded_after(records, first, second):
    """同じ内容の追記があっても最後の出現位置で比較する。"""
    return next((r is second for r in reversed(records) if r is first or r is second), False)


def confirmation_exception(item, waived):
    return waived.get(item.get("target")) or waived.get(item["what"])


def pending(records, revision, on_date):
    questions = set()
    topics = {}
    waived = {}
    for record in records:
        kind = record["type"]
        if kind == "interview":
            questions.update(record["unresolved"])
        elif kind == "question":
            questions.add(record["topic"])
        elif kind in ("confirmation", "recheck"):
            topics[record["topic"]] = record
            waived.pop(record["topic"], None)
        elif kind == "decision":
            questions.discard(record["topic"])
            topics.pop(record["topic"], None)
        elif kind == "exception":
            valid = record["revision"] == revision and date.fromisoformat(record["expires"]) >= on_date
            waived[record["topic"]] = record if valid else None
    return sorted(questions), topics, waived


def required_findings(review, policy):
    required = {"normal", "privacy", "credentials", "money", "legal"}
    if policy in ("limited", "public"):
        required.add("access")
    if policy == "public":
        required.add("abuse")
    return review["findings"] + [entry["finding"] for entry in review["assessment"]
                                 if entry["category"] in required]


def review_problem(review, policy):
    if review["author"].strip() == review["reviewer"].strip():
        return "作成者と別のレビュー担当者が必要です。"
    if findings := required_findings(review, policy):
        return "必須指摘が残っています。 " + "、".join(findings)
    return None


REVIEW_VIEWPOINTS = [
    "想定する使い方で必要な振る舞いが決まっているか",
    "項目間の意味の整合が取れているか",
    "実現できる内容になっているか",
    "利用者範囲に応じた必須と推奨の線引きが妥当か",
    "初見で何をすべきか分かるか",
]
MECHANICAL_CHECKS = ["構造と必須欄", "参照とリンク", "未決事項と確認待ち", "記録の形式", "受入条件の有無"]


class PendingSource(NamedTuple):
    unit: str
    topic: str
    kind: str
    source_id: str
    relation: str
    text: str
    blocks: str
    waived: bool
    question: bool


class ConfirmationRow(NamedTuple):
    kind: str
    id: str
    topic: str
    sources: tuple[PendingSource, ...]


def collect_pending_sources(nodes, change, unit, records, on_date, scope, checked):
    """変更単位ごとに元の文言で例外を判定し、取り込みの対応で論点をそろえる。"""
    ident = change["id"]
    targets = {key for ids in change["targets"].values() for key in ids}
    impacts = set(unit["impact_candidates"])
    intake = unit.get("intake", [])
    aliases = question_topics(intake)
    questions, topics, waived = pending(records, unit.get("revision"), on_date)
    sources = []

    def add(kind, source_id, relation, text, blocks, *, question=False, waived_key=None):
        sources.append(PendingSource(
            ident, aliases.get(text, text), kind, source_id, relation, text, blocks,
            not question and bool(waived.get(waived_key) or waived.get(text)), question))

    for text in questions:
        add("record", ident, "record", text, "聞き取り", question=True)
    for text, record in topics.items():
        add(record["type"], ident, "record", text, "作成")
    for summary in intake:
        for judgment in summary["judgments"]:
            if not judgment["resolved"]:
                add("intake", judgment["digest"], "intake", judgment["topic"], "作成", question=True)
    for key in checked:
        if key in targets:
            relation = "target"
        elif key in scope:
            relation = "upstream"
        elif key in impacts:
            relation = "impact"
        else:
            relation = "review"
        item = nodes.get(key, {})
        for text in item.get("open_questions", []):
            add("item", key, relation, text, "聞き取り", question=True)
        for row in item.get("pending_confirmations", []):
            add("item", key, relation, row["what"], row["blocks"], waived_key=row.get("target"))
    return tuple(sources)


REVIEW_PHASES = ("聞き取り", "作成", "レビュー")


def review_topics(sources):
    """一単位のレビュー対象を論点別にまとめ、未決事項を確認待ちより優先する。"""
    grouped = defaultdict(list)
    for source in sorted(sources):
        # 後工程を止める確認待ちは工程判定で扱う。
        if not source.waived and source.blocks in REVIEW_PHASES:
            grouped[source.topic].append(source)
    questions = {}
    confirmations = {}
    for topic, group in grouped.items():
        if any(s.question for s in group):
            questions[topic] = tuple(group)
        else:
            confirmations[topic] = tuple(group)
    return questions, confirmations


def confirmation_rows(sources_by_unit):
    """承認資料は単位内の対象・上流・記録に限定し、全体一覧には影響候補も載せる。"""
    approval = {}
    changes = {}
    impacts = []
    for ident, sources in sorted(sources_by_unit.items()):
        _, topics = review_topics(s for s in sources if s.relation in ("target", "upstream", "record", "intake"))
        approval[ident] = [ConfirmationRow("change", ident, topic, group)
                           for topic, group in topics.items()]
        _, topics = review_topics(s for s in sources if s.relation != "review")
        for topic, group in topics.items():
            if any(s.relation != "impact" for s in group):
                changes[ident, topic] = list(group)
            else:
                impacts.append(group)

    # 同じ項目の同じ確認に実際の表示行がある場合だけ、別単位の影響候補をそこへまとめる。
    # 例外で消えた行や、文言だけが一致する別の項目は代表にできない。
    representatives = {}
    for key, group in changes.items():
        for source in group:
            if source.kind == "item":
                representatives.setdefault((source.source_id, source.text, source.topic), key)
    items = {}
    item_representatives = {}
    for group in impacts:
        keys = [(s.source_id, s.text, s.topic) for s in group]
        match = next((representatives[key] for key in keys if key in representatives), None)
        # 一つの変更単位が複数の影響候補の行をつなぐ場合は、既存行の出典もまとめて移す。
        matches = {item_representatives[key] for key in keys if key in item_representatives}
        if match is None:
            representative = min(matches, default=keys[0])
            matches.discard(representative)
        merged = list(group)
        for previous in matches:
            merged.extend(items.pop(previous))
        if match is not None:
            changes[match].extend(merged)
        else:
            items.setdefault(representative, []).extend(merged)
        for source in merged:
            key = (source.source_id, source.text, source.topic)
            if match is not None:
                item_representatives.pop(key, None)
                representatives.setdefault(key, match)
            else:
                item_representatives[key] = representative
    rows = [ConfirmationRow("change", ident, topic, tuple(sorted(group)))
            for (ident, topic), group in changes.items()]
    rows.extend(ConfirmationRow("item", key, topic, tuple(sorted(group)))
                for (key, _, topic), group in sorted(items.items()))
    return rows, approval


def review_prep(project, change, records, unit, on_date, expiry=None):
    """レビュー依頼の下ごしらえ。機械チェックの結果と、読む範囲を機械で出す。"""
    scope = project.scope(change)
    prep = {
        "mechanical_check": {"passed": False, "checks": list(MECHANICAL_CHECKS),
                             "error_count": 0, "unresolved_count": 0, "warning_count": 0},
        "mode": "full", "reason": "前回のレビューがないため、対象範囲全体をレビューします。",
        "previous_revision": None, "scope_items": sorted(scope),
        "changed_items": [], "affected_items": [], "context_items": [], "deleted_items": [],
        "added_items": [], "modified_items": [], "relation_only_items": [], "scope_exit_items": [],
        "targets_added": [], "target_changes": [], "relation_changes": [], "item_changes": [],
        "reasons": {}, "evidence_sources": {}, "deleted_evidence": {}, "unknown_items": [],
        "settings_changed": [], "previous_findings": [],
        "previous_findings_scope": "previous_findings は前回レビューの必須指摘だけです。推奨指摘は含みません。",
        "viewpoints": list(REVIEW_VIEWPOINTS),
        "warnings_note": "警告（judgment）は機械チェックの合否には入れません。読む範囲の警告はレビュアーが判断してください。",
        "scope_change_note": "対象範囲が大きく変わったかどうかは機械では判定しません。大きく変わったと判断したら全体レビューに戻してください。",
    }

    def finish():
        # レビューで読む項目（対象範囲・影響候補・変更項目・影響項目）の
        # エラー・未決を機械チェックに数える。
        # 差分レビューでは対象範囲内の上流も文脈に含める。
        if prep.get("_plan_context") is not None:
            context = set(prep.pop("_plan_context"))
        else:
            context = {row["id"] for key in (set(prep["changed_items"]) | set(prep["affected_items"])
                                             | set(unit.get("impact_candidates", [])))
                       for row in project.paths(key, "upstream")}
            context -= set(prep["changed_items"]) | set(prep["affected_items"])
            if prep["mode"] != "diff":
                context -= scope
        prep["context_items"] = sorted(context)
        checked = (scope | set(unit.get("impact_candidates", []))
                   | set(prep["changed_items"]) | set(prep["affected_items"]))
        sources = collect_pending_sources(project.nodes, change, unit, records, on_date, scope, checked)
        unresolved, confirmations = review_topics(sources)
        intake = unit.get("intake", [])
        # 対応付けなどの作業待ちも停止条件だが、回答が必要な論点には数えない。
        intake_blocked = any(summary["stop_reasons"] for summary in intake)
        # 他の変更単位の項目だけのエラーは除く。登録簿の行（glossary:行キー形式）や
        # ファイル全体のエラーは当該単位にも数える。自単位と共有する項目は除かない。
        others = {key for key in set(project.nodes) - checked if ":" not in key}
        others |= set(project.changes) - {change["id"]}
        others |= {key for ident, other in project.changes.items() if ident != change["id"]
                   for ids in other["targets"].values() for key in ids}
        others -= checked
        errors = [error for error in project.errors if error["target"] not in others]
        warning_targets = checked | context | {change["id"], "glossary"}
        warnings = [warning for warning in project.warnings if warning["target"] in warning_targets]
        prep["mechanical_check"] = {
            "passed": (not errors and not unresolved and not confirmations
                       and not intake_blocked and bool(unit.get("semantic_targets"))),
            "checks": list(MECHANICAL_CHECKS),
            "error_count": len(errors), "unresolved_count": len(unresolved) + len(confirmations),
            "warning_count": len(warnings)}
        if intake:
            prep["mechanical_check"].update(question_count=len(unresolved), confirmation_count=len(confirmations))
        if not prep["mechanical_check"]["passed"]:
            causes = [f"未回答の論点（{topic}）" for topic in unresolved]
            causes.extend(f"確認待ち（{topic}）" for topic in confirmations)
            causes.extend(reason for summary in intake for reason in summary["stop_reasons"])
            if errors:
                causes.append(f"検証エラーが{len(errors)}件あります。")
            if not unit.get("semantic_targets"):
                causes.append("受入条件がありません。")
            prep["blockers"] = list(dict.fromkeys(causes))
        return prep, sources

    review = latest(records, "review")
    if review:
        prep["previous_revision"] = review["revision"]
        prep["previous_findings"] = required_findings(review, project.config["review_policy"])
        if review["revision"] == unit.get("revision"):
            prep.update(mode="current", reason="現在の版はレビュー済みです。")
            return finish()
    if expiry and "承認時の保存済み正本を読めない" in (expiry.get("reason") or ""):
        # 承認時の正本を読めない場合は、差分ではなく全体を再確認する。
        # 直近の必須指摘は解消確認のため保持する。
        prep["reason"] = expiry["reason"] + "対象範囲全体をレビューします。"
        return finish()
    if not review:
        return finish()
    try:
        before = load_snapshot(project, review["revision"])
    except (OSError, ValueError, KeyError, TypeError):
        prep["reason"] = "前回レビューした版の保存済み正本がないため、対象範囲全体をレビューします。"
        return finish()
    current = snapshot(project, change)
    plan = public_plan(comparison_plan(
        project, change, "review", review["revision"], before, current,
        unit.get("impact_candidates", [])))
    for key in ("changed_items", "affected_items", "deleted_items", "added_items",
                "modified_items", "relation_only_items", "scope_exit_items", "targets_added",
                "target_changes", "relation_changes", "item_changes", "reasons",
                "evidence_sources", "deleted_evidence", "unknown_items", "settings_changed"):
        prep[key] = plan[key]
    prep["_plan_context"] = plan["context_items"]
    if plan["scope"] == "full":
        prep["reason"] = (plan["reason"] or "設定や提案が変わったため。") + "対象範囲全体をレビューします。"
        return finish()
    prep.update(mode="diff",
                reason="前回レビューからの差分と影響を受ける項目、前回指摘の解消確認だけをレビューします。")
    return finish()

def mechanical_check_failure(check):
    counts = f"未決・確認待ち{check['unresolved_count']}件"
    if "question_count" in check:
        counts = f"未決事項{check['question_count']}件、確認待ち{check['confirmation_count']}件"
    return f"未合格（検証エラー{check['error_count']}件、{counts}）"


def review_prep_guidance(prep):
    check = prep["mechanical_check"]
    if not check["passed"]:
        return (f"機械チェック{mechanical_check_failure(check)}。"
                "レビューを依頼する前に直して再検証する")
    checks = "、".join(check["checks"])
    head = (f"レビュー依頼の下ごしらえ: 機械チェック合格済み（{checks}）。"
            f"{prep.get('generated_outputs', '')}"
            f"警告（judgment）{check['warning_count']}件は合否に入れていないため、読む範囲の警告はレビュアーが判断する。")
    viewpoints = "判断観点（" + "、".join(prep["viewpoints"]) + "）"
    previous = ""
    if prep["previous_revision"]:
        previous = (f"前回指摘（必須指摘{len(prep['previous_findings'])}件、推奨は含まない）の"
                    "解消確認も行う。")
    deleted = ""
    if prep["deleted_items"]:
        sources = prep.get("deleted_evidence") or {}
        known = sorted({revision for revision in sources.values() if revision})
        unknown = [key for key, revision in sources.items() if not revision]
        parts = []
        if known:
            locations = "、".join(f"specs/.tora/revisions/{revision}.json" for revision in known)
            parts.append(f"削除項目{len(prep['deleted_items'])}件の削除前の内容は、保存済み正本 "
                         f"{locations} の content で確認する。")
        if unknown:
            parts.append(f"削除項目{'、'.join(unknown)}の削除前の内容は確認できないため、全体を確認する。")
        deleted = "".join(parts)
    if prep["mode"] == "diff":
        return (head + f"差分レビューとし、status の review_prep にある変更項目{len(prep['changed_items'])}件と"
                f"影響項目{len(prep['affected_items'])}件と文脈項目（上流・兄弟経路）{len(prep['context_items'])}件だけを読む。"
                f"{previous}{deleted}{viewpoints}で判断し、全体を読み直さない。"
                "ただし個人情報・認証情報・金銭・法規制に触れる項目は、差分範囲外でも確認範囲を狭めず確認する。"
                "対象範囲が大きく変わったと判断したら全体レビューに戻す（機械では判定しない）")
    return (head + f"全体レビューとし、status の review_prep にある対象範囲{len(prep['scope_items'])}件と"
            f"文脈項目{len(prep['context_items'])}件を読む。{previous}{deleted}{viewpoints}だけを渡し、"
            "機械で確認済みのことを再確認させない。観点ごとに担当を分けない")


def review_limits(records, config):
    """修正で版が変わっても、変更単位内で種別ごとに連続回数を数える。"""
    counts = {"review": 0, "implementation_review": 0}
    for record in records:
        kind = record["type"]
        if kind == "review_continue":
            counts[record["review"]] = 0
        elif kind in counts:
            counts[kind] = counts[kind] + 1 if required_findings(record, config["review_policy"]) else 0
    limit = config["review_limit"]
    return {kind: (f"{label}で必須指摘が {counts[kind]} 回連続で残り、上限 {limit} 回を超えました。"
                   "継続するか人の判断が必要です。")
            for kind, label in REVIEW_LABELS.items() if counts[kind] > limit}


def known_unmet(record):
    """条件を満たさないことが分かっている判定か。実機確認待ちでは引き継げない。"""
    return record["result"] == "fail" or (
        record["result"] == "partial" and record.get("partial_reason") == "implementation_gap")


def handover_block_reason(record):
    """実機確認待ちとして引き継げない判定の理由。引き継げる場合はNone。

    failと実装未達のpartialは、条件を満たさないことが分かっているため引き継げない。
    再判定可能なpartialは、証拠を読み直せば判定できるため、引き継ぐ前に再判定する。
    証拠不足のpartial、不明、種類が記録されていない既存のpartialは引き継げる。
    """
    if known_unmet(record):
        return "条件を満たさないことが分かっている対象は、確認待ちとして引き継げません。"
    if record["result"] == "partial" and record.get("partial_reason") == "rejudgeable":
        return "再判定可能なpartialは、実機確認待ちとして引き継ぐ前に証拠を読み直して再判定してください。"
    return None


def partial_summary(records, version, targets, waived, author, converged=False):
    """現在の版で最新の判定がpartialの対象を、理由の種類ごとに数える。

    種類が無い既存記録は種類未記録として数える。
    実装者自身の判定は有効な判定ではないため数えない。
    例外で受け入れ済みの対象と、まだ残っている対象を分ける。
    """
    current = [r for r in records if r.get("implementation") == version]
    review = latest(current, "implementation_review")
    semantic = {r["target"]: r for r in current if r["type"] == "semantic"}
    grouped = {}
    for key in targets:
        record = semantic.get(key)
        if not record or record["result"] != "partial":
            continue
        if record["actor"].strip() == author.strip() or (
                review and record["actor"].strip() == review["author"].strip()):
            continue
        reason = record.get("partial_reason")
        entry = grouped.setdefault(reason, {"targets": [], "pending_targets": [], "accepted_targets": []})
        entry["targets"].append(key)
        accepted = (waived.get(key) or {}).get("implementation") == version
        entry["accepted_targets" if accepted else "pending_targets"].append(key)
    summary = []
    for reason, (label, action) in PARTIAL_REASONS.items():
        if reason not in grouped:
            continue
        entry = grouped[reason]
        pending = entry["pending_targets"]
        summary.append({
            "reason": reason, "label": label, "count": len(entry["targets"]),
            "targets": entry["targets"], "pending_targets": pending,
            "accepted_targets": entry["accepted_targets"],
            "next_action": action if pending else (
                "例外で受け入れ済み。検証が収束してから、影響と期限を確認して完了記録を残す"
                if not converged else
                "例外として残すpartialの影響と期限を確認し、完了記録を残す"),
        })
    return summary


def exception_candidates(records, version, targets, waived, author, confirmations):
    """例外受け入れの判断材料を、未充足の意味的チェックごとに一覧にする。

    対象、結果、未確認内容（判定の証拠）、影響、期限の案を示す。
    影響は機械が捏造せず要記入とし、期限の案は対応する確認待ちの due が
    あればそれ、無ければ依頼者または承認者と決める旨を示す。
    例外で受け入れ済みの対象、実行エラー、判定が無い対象は含めない。
    判断がない間は exception 記録を作らない。記録は既存の exception のままで、
    まとめて受け入れる場合は同じ受入者・理由・影響・期限で複数の topic を、
    個別に分ける場合は topic ごとに分けて記録する。
    受け入れを見送って修正・追加確認に戻す選択肢もある。
    確認待ちの対象でそのまま実機確認待ちとして引き継げない場合は、
    その旨を handover_note に示す。
    対象ID付き確認待ちに due がない場合は confirmation_due_missing を付け、
    決めた期限を確認待ちの due にも記入して例外の expires と同日にする旨を
    expires_note に示す。expires にだけ記録すると完了判定で止まるためである。
    """
    current = [r for r in records if r.get("implementation") == version]
    review = latest(current, "implementation_review")
    semantic = {r["target"]: r for r in current if r["type"] == "semantic"}
    dues = {item["target"]: item["due"] for item in confirmations
            if item.get("target") and item.get("due")}
    confirmation_targets = {item["target"] for item in confirmations if item.get("target")}
    labels = {"fail": "未充足", "unknown": "不明"}
    candidates = []
    for key in targets:
        record = semantic.get(key)
        if not record or record["result"] not in ("partial", "fail", "unknown"):
            continue
        if record["actor"].strip() == author.strip() or (
                review and record["actor"].strip() == review["author"].strip()):
            continue
        if (waived.get(key) or {}).get("implementation") == version:
            continue
        reason = record.get("partial_reason") if record["result"] == "partial" else None
        label = PARTIAL_REASONS[reason][0] if record["result"] == "partial" else labels[record["result"]]
        due = dues.get(key)
        due_missing = key in confirmation_targets and not due
        if due:
            expires_note = f"対応する確認待ちの期限 {due} を案とする"
        elif due_missing:
            expires_note = ("期限は依頼者または承認者と決める。決めた期限は確認待ちの due にも"
                            "記入し、例外の expires と同日にする"
                            "（expires にだけ記録すると完了判定で止まる）")
        else:
            expires_note = "期限は依頼者または承認者と決める"
        candidate = {
            "target": key, "result": record["result"], "partial_reason": reason,
            "label": label, "evidence": record["evidence"], "impact": "要記入",
            "expires_proposal": due,
            "expires_note": expires_note,
        }
        if due_missing:
            candidate["confirmation_due_missing"] = True
        if key in confirmation_targets and handover_block_reason(record):
            if reason == "rejudgeable":
                candidate["handover_note"] = (
                    "確認待ちの対象だが、再判定可能なpartialのため、そのまま"
                    "実機確認待ちとして引き継げない。証拠を読み直して再判定し、"
                    "証拠不足のpartialかunknownになってから引き継ぐ")
            else:
                candidate["handover_note"] = (
                    "確認待ちの対象だが、条件を満たさないことが分かっているため、"
                    "実機確認待ちとして引き継げない。期限の案をそのまま使って"
                    "受け入れを記録しても完了できないため、修正して再判定するか、"
                    "確認待ちの扱いを見直す")
        candidates.append(candidate)
    return candidates


def verification_problems(records, version, required, targets, waived, inputs, author, policy):
    current = [r for r in records if r.get("implementation") == version]
    reasons = []
    tests = latest_test_results(current, inputs)
    for key in sorted(required):
        test = tests.get(key)
        if not test:
            reasons.append(f"{key} のテスト実行記録がありません。")
        elif test["result"] == "error":
            reasons.append(f"{key} のテスト実行エラーです。")
        elif test["result"] != "pass":
            reasons.append(f"{key} のテストが未合格です。")
        elif test["acceptance"] != "pass":
            reasons.append(f"{key} の受入判定が未合格です。")
    review = latest(current, "implementation_review")
    semantic = {r["target"]: r for r in current if r["type"] == "semantic"}
    for key in targets:
        record = semantic.get(key)
        if not record:
            reasons.append(f"{key} の意味的チェックの記録がありません。")
        elif record["actor"].strip() == author.strip() or (review and record["actor"].strip() == review["author"].strip()):
            reasons.append(f"{key} の意味的チェックには実装者と別の判定者が必要です。")
        elif record["result"] == "error":
            reasons.append(f"{key} の意味的チェックでエラーが発生しました。")
        elif record["result"] != "pass" and (waived.get(key) or {}).get("implementation") != version:
            detail = record["result"]
            if detail == "partial":
                detail += f"、{PARTIAL_REASONS[record.get('partial_reason')][0]}"
            reason = f"{key} の意味的チェックが未充足です（{detail}）。"
            if key in waived and not waived[key]:
                reason += " 例外の期限切れまたは仕様の版の変更により再判定が必要です。"
            reasons.append(reason)
    if not review:
        reasons.append("実装レビューの記録がありません。")
    elif review["author"] != author:
        reasons.append("実装レビューの作成者と着手時の実装者が一致しません。")
    elif problem := review_problem(review, policy):
        reasons.append(problem)
    return reasons


def used_exceptions(records, version, targets, topics, confirmations, waived):
    used = set(topics) | {(item.get("target") if waived.get(item.get("target")) else item["what"])
                          for item in confirmations}
    semantic = {r["target"]: r for r in records
                if r["type"] == "semantic" and r["implementation"] == version}
    used.update(key for key in targets if semantic[key]["result"] != "pass")
    return [{key: waived[topic][key] for key in ("topic", "revision", "implementation", "expires")
             if key in waived[topic]} for topic in sorted(used)]


def recorded_confirmations(topics):
    return [{"what": topic, "owner": record["owner"], "evidence": record["evidence"], "blocks": "作成"}
            for topic, record in topics.items() if record["type"] == "confirmation"]


def completion_digest(ident, records, completion):
    # 雛形には含めず、complete が確認した履歴と完了記録を一緒に固定する。
    evidence = {key: value for key, value in completion.items() if key != "completion_digest"}
    return digest({"id": ident, "records": records, "completion": evidence})


def frozen_completion(change, records):
    """最初に成立した完了記録までの証拠だけを照合する。"""
    for index, record in enumerate(records):
        if record["type"] != "completion":
            continue
        prefix = records[:index]
        if (record["completion_digest"] == completion_digest(change["id"], prefix, record)
                and not completion_problem(prefix, record, change)):
            return record


def make_completion(change, template, actor, at, evidence):
    record = {**template, "actor": actor, "at": at, "evidence": evidence}
    records = change["records"]
    record["completion_digest"] = completion_digest(change["id"], records, record)
    validate_record(record, {})
    return record


def completion_problem(records, completion, change):
    revision = completion["revision"]
    version = completion["implementation"]
    current = [r for r in records if r.get("revision") == revision]
    at = recorded_at(completion)
    policy = completion["review_policy"]
    if problem := sequence_problem(records, revision, at, policy):
        return problem["stop_reasons"][0]
    impl = latest(records, "implementation")
    files = completion["implementation_files"]
    if ([item["path"] for item in files] != impl["files"] or implementation_version(files) != version
            or not set(impl["tests"]) <= set(completion["tests"])
            or impl["semantic_targets"] != completion["semantic_targets"]):
        return "実装記録と完了時の証拠が一致しません。"
    questions, topics, waived = pending(records, revision, at.date())
    confirmations = completion["pending_confirmations"]
    if completion["unresolved"] or questions or not latest(records, "interview"):
        return "聞き取り記録と未決事項を確認してください。"
    if any(item not in confirmations for item in recorded_confirmations(topics)):
        return "確認待ちの記録が不足しています。"
    if any(not waived.get(topic) for topic in topics) or any(
            not confirmation_exception(item, waived) for item in confirmations):
        return "完了日時点の確認待ちと例外の期限を確認してください。"
    if any(item.get("target") and not item.get("due") for item in confirmations):
        return "対象ID付き確認待ちには期限 due が必要です。"
    if any(item.get("target") and item.get("due")
           and confirmation_exception(item, waived)["expires"] != item["due"]
           for item in confirmations):
        return "確認待ちの期限と例外の期限をそろえてください。"
    semantic = {r["target"]: r for r in current
                if r["type"] == "semantic" and r["implementation"] == version}
    # 保存済みの完了記録の照合では完了時の基準を保つ。再判定可能なpartialで
    # 完了していた単位を開き直さず、引き継ぎ表示も残す。新規の完了は
    # completion_guidance が再判定を求めて止める。
    if any(item.get("target") in semantic and known_unmet(semantic[item["target"]])
           for item in confirmations):
        return "条件を満たさないことが分かっている対象は、確認待ちとして引き継げません。"
    plan = latest(current, "test_plan")
    boundary = latest(current, "boundary")
    if (not plan or plan_problem(change["id"], plan, impl["tests"])
            or plan["version"] != completion["test_plan_version"]
            or sorted(plan["targets"] + plan["regression"]) != completion["tests"]):
        return "テストの対応付けと完了記録が一致しません。"
    if (not boundary or set(impl["files"]) != set(boundary["files"])
            or not recorded_after(current, latest(current, "approval"), boundary)
            or not recorded_after(current, boundary, impl)):
        return "実装の境界が一致しません。"
    if problems := binding_changes(records, revision, completion["implementation_bindings"],
                                   set(change["targets"]["delete"]), implementation=impl):
        return problems[0]
    if reasons := verification_problems(current, version, completion["tests"], completion["semantic_targets"],
                                        waived, plan["inputs"], boundary["author"], policy):
        return reasons[0]
    if completion["exceptions"] != used_exceptions(
            current, version, completion["semantic_targets"], topics, confirmations, waived):
        return "使用した例外が完了記録と一致しません。"
    decisions = impact_decisions(records)
    if (completion["impact_decisions"] != decisions
            or set(completion["impact_candidates"]) != completion["impact_basis"].keys()
            or impact_waiting(completion, latest(current, "review"), change, completing=True)):
        return "影響候補と判断記録が一致しません。"


def impact_decisions(records):
    return {r["target"]: r for r in records if r["type"] == "impact"}


def show_impact(project, change, result):
    result["impact_decisions"] = impact_decisions(change["records"])
    current = [r for r in change["records"] if r.get("revision") == result["revision"]]
    review = latest(current, "review")
    candidates = set(result["impact_candidates"])
    reviewed = set(review["impact_candidates"]) if review else set()
    decided = impact_decisions(current).keys()
    targets = {key for ids in change["targets"].values() for key in ids}
    result["impact_candidates"] = sorted((candidates | reviewed | decided) - targets)
    removed = {}
    for key in result["impact_candidates"]:
        data = {
            "revision": result["revision"], "proposal": change["proposal"],
            "kind": change["kind"], "base_revision": change["base_revision"],
            "candidate": project.nodes.get(key),
        }
        if "preserved_behaviors" in change:
            data["preserved_behaviors"] = list(change["preserved_behaviors"])
        if "route" in change:
            data["route"] = dict(change["route"])
        if key in project.image_hashes:
            data["image_hash"] = project.image_hashes[key]
        if key not in candidates:
            removed[key] = "リンク解除" if key in project.nodes else "削除"
            data["state"] = removed[key]
        result["impact_basis"][key] = digest(data)
    if removed:
        result["impact_removed"] = removed


def successor_valid(decision, key, ident, changes):
    """引き継ぎが成立するのは、引き継ぎ先が実在し、候補を対象に含む場合だけ。"""
    successor = decision.get("successor")
    return bool(successor and successor != ident and successor in changes
                and any(key in ids for ids in changes[successor]["targets"].values()))


def impact_waiting(result, review, change, *, changes=None, completing=False):
    decisions = result["impact_decisions"]
    reviewed_basis = review["impact_basis"] if review else None
    bases = result["impact_basis"]
    if reviewed_basis and not reviewed_basis.keys() <= bases.keys():
        return ["レビュー済みの影響候補の判断根拠が不足しています。"]
    presented = completing or latest(change["records"], "presentation")
    waiting = []
    for key, basis in bases.items():
        state = result.get("impact_removed", {}).get(key)
        label = f"{key}（{state}）" if state else key
        # レビュー後に増えた子の未判断だけを完了時まで待つ。
        if key not in decisions:
            if completing or reviewed_basis is None or key in reviewed_basis:
                waiting.append(f"{label} の対応範囲を判断してください。")
        elif decisions[key]["basis"] != basis:
            waiting.append(f"{label} の影響判断は要再確認です。現在の根拠で判断を記録してください。")
        elif decisions[key]["action"] != "include":
            continue
        else:
            # 提示前でも、後続の変更単位へ回す意図は include と successor で記録できる。
            # successor が無い include は、提示前なら今回の対象への追加、提示後は引き継ぎ先の記入を求める。
            successor = decisions[key].get("successor")
            if not successor and not presented:
                waiting.append(f"{key} を今回の変更対象に加えるか、後続の変更単位で扱う場合は"
                               "引き継ぎ先の変更IDを impact.successor に記録してください。")
            elif not successor:
                waiting.append(f"{key} の引き継ぎ先の変更IDを impact.successor に記録してください。")
            elif successor == change["id"]:
                waiting.append(f"{key} の引き継ぎ先には {successor} 以外の変更IDを指定してください。")
            elif changes is not None and not successor_valid(decisions[key], key, change["id"], changes):
                # 完了後の照合には、完了時に固定した判断だけを使う。
                if successor not in changes:
                    waiting.append(f"{key} の引き継ぎ先の変更 {successor} がありません。")
                else:
                    waiting.append(f"{successor} の変更対象に {key} を加えてください。")
    return waiting


def missing_target_message(key):
    return f"変更対象 {key} がありません。"


def pending_stage(records, questions, topics, waived, waiting, *, needs_targets=False):
    if not latest(records, "interview"):
        if needs_targets:
            return stage("聞き取り", ["聞き取り記録がありません。", "変更対象のIDが未定です。"], questions)
        return stage("聞き取り", ["聞き取り記録がありません。"], questions)
    if questions:
        return stage("聞き取り", ["未決事項が残っています。"], questions, action="未決事項を確認し、判断を追記する")
    if needs_targets:
        return stage("聞き取り", ["変更対象のIDが未定です。"], ["変更対象の選定"],
                     action="変更対象を確認し、targets の追加・更新・削除に対象IDを記録する")
    for topic, record in topics.items():
        if not waived.get(topic):
            label = "要再確認" if record["type"] == "recheck" else "確認待ち"
            reason = f"{label}（{topic}）"
            if topic in waived:
                reason += " 例外の期限切れまたは版の変更"
            waiting.append(reason)
    if waiting:
        return stage("作成", waiting, waiting, kind="confirmation",
                     action="停止理由にある確認・判断を済ませ、正本と変更記録に反映する")


def sequence_problem(records, revision, at, policy):
    """進行中と完了時で同じ記録順と承認日時を確認する。"""
    positions = {r["type"]: i for i, r in enumerate(records)
                 if r["type"] != "review" or r["revision"] == revision}
    review = records[positions["review"]] if "review" in positions else None
    if not review or review != latest(records, "review"):
        if latest(records, "review"):
            reason = "レビュー後に仕様が変わりました。"
            if latest(records, "approval"):
                reason += " 以前の承認は失効しました。"
            return stage("作成", [reason], action=REREVIEW_ACTION, kind="rereview")
        return stage("レビュー", ["仕様レビューの記録がありません。"], back="作成")
    if problem := review_problem(review, policy):
        return stage("作成", [problem], action="仕様レビューの指摘を解消し、独立したレビューを記録する",
                     kind="review_findings")
    presentation = latest(records, "presentation")
    approval = latest(records, "approval")
    if not presentation or presentation["revision"] != revision:
        action = "再提示" if presentation else "提示"
        return {**stage("承認", ["現在の版の差分と詳細の提示記録がありません。"], ["提示内容の確認と承認"], "作成",
                        kind="presentation",
                        action=f"現在の版の差分と詳細を{action}し、人の承認を求める。{PRESENTATION_GUIDANCE}"), "can_request": True}
    if positions["presentation"] < positions["review"]:
        return {**stage("承認", ["仕様レビューの後に差分と詳細を再提示してください。"], ["再提示と承認"],
                        kind="presentation",
                        action=f"現在の版の差分と詳細を再提示し、人の承認を求める。{PRESENTATION_GUIDANCE}"), "can_request": True}
    if not approval or approval["request_id"] != presentation["request_id"]:
        return {**stage("承認", ["現在の依頼に対する承認がありません。"], ["承認または保留"], "作成", kind="approval"),
                "can_request": True, "can_approve": True, "presentation": presentation}
    if positions["approval"] < positions["presentation"]:
        return stage("承認", ["提示の後に承認を記録してください。"], action="提示後の承認を記録する", kind="approval")
    if recorded_at(approval) > at:
        return stage("承認", ["完了日時は承認日時以降にしてください。"], action="承認日時以降の完了日時を指定する")
    impl = latest(records, "implementation")
    if not impl or impl["revision"] != revision:
        return stage("実装", ["現在の仕様に対する実装記録がありません。"])
    if positions["implementation"] < positions["approval"]:
        return stage("実装", ["承認の後に実装を記録してください。"], action="承認後の実装と検証対象を記録する")


def derive(project, change, result, questions, topics, waived, at, active_changes):
    records = change["records"]
    revision = result["revision"]
    scope = project.scope(change)
    current = [r for r in records if r.get("revision") == revision]
    review = latest(current, "review")
    waiting = impact_waiting(result, review, change, changes=active_changes)
    waiting.extend(reason for summary in result["intake"] for reason in summary["stop_reasons"])
    for key in sorted(scope):
        questions.extend(project.nodes.get(key, {}).get("open_questions", []))
    for key in change["targets"]["delete"]:
        if key in project.nodes:
            waiting.append(f"削除対象 {key} が残っています。")
    blocked = sequence_problem(records, revision, at, project.config["review_policy"])
    if pending := pending_stage(records, questions, topics, waived, waiting):
        # 確認待ちで止まっても、解消後に残る工程は既存の工程判定から引き継ぐ。
        if blocked:
            pending["guidance"]["sequence"] = blocked["guidance"]["kind"]
        return pending
    if blocked and blocked["phase"] != "実装":
        return blocked
    result["can_implement"] = True
    if blocked:
        return blocked
    return verify(project, current, change, result, waived)


def verify(project, current, change, result, waived):
    impl = latest(change["records"], "implementation")
    try:
        files = implementation_files(project.root, impl["files"])
    except (OSError, ValueError) as error:
        return stage("実装", [f"実装の版を確認できません。{error}"], action="実装ファイルと記録したパスを確認する")
    result["implementation_files"] = files
    version = result["implementation_version"] = implementation_version(files)
    boundary = latest(current, "boundary")
    if (not boundary or not recorded_after(current, boundary, impl)
            or not recorded_after(current, latest(current, "approval"), boundary)):
        return stage("実装", ["編集前の境界を記録してから実装を記録してください。"])
    if set(impl["files"]) != set(boundary["files"]):
        return stage("実装", ["実装ファイルと編集前の境界が一致しません。"])
    result["boundary"] = boundary
    plan = latest(current, "test_plan")
    targets, inputs, required, problem = test_requirements(project, change, impl["tests"], plan)
    result.update(test_targets=targets, test_inputs=inputs)
    reasons = []
    if problem:
        reasons.append(problem)
    else:
        result["test_plan_version"] = plan["version"]
    result["tests"] = sorted(required)
    bindings, problems = binding_problems(project, change, boundary, impl["files"], required, implementation=impl)
    result["bindings"] = bindings
    reasons.extend(problems)
    targets = result["semantic_targets"]
    reasons.extend(verification_problems(current, version, required, targets, waived, inputs,
                                         boundary["author"], project.config["review_policy"]))
    if impl["semantic_targets"] != targets:
        reasons.append("実装記録に現在の意味的チェック対象を記録してください。")
    if reasons:
        return stage("検証", reasons, back="実装")


def completion_guidance(change, result, topics, waived, confirmations):
    records = change["records"]
    current = [r for r in records if r.get("revision") == result["revision"]]
    if waiting := impact_waiting(result, latest(current, "review"), change, completing=True):
        return stage("検証", waiting, waiting, action="影響候補の対応範囲を判断し、変更記録に追記する")
    handover_problem = None
    if any(item.get("target") and not item.get("due") for item in confirmations):
        handover_problem = "対象ID付き確認待ちには期限 due が必要です。"
    elif any(item.get("target") and item.get("due") and confirmation_exception(item, waived)
             and confirmation_exception(item, waived)["expires"] != item["due"]
             for item in confirmations):
        handover_problem = "確認待ちの期限と例外の期限をそろえてください。"
    else:
        semantic = {r["target"]: r for r in current
                    if r["type"] == "semantic" and r["implementation"] == result["implementation_version"]}
        for item in confirmations:
            record = semantic.get(item.get("target"))
            if record and (reason := handover_block_reason(record)):
                handover_problem = reason
                break
    if handover_problem:
        return stage("検証", [handover_problem], [handover_problem], kind="confirmation")
    version = result["implementation_version"]
    targets = result["semantic_targets"]
    reason = MISSING_COMPLETION
    if latest(records, "completion"):
        reason = "完了記録（completion）と証拠が一致しません。"
    state = stage("検証", [reason])
    state["next_actions"] = [f"tora complete {change['id']} --actor <完了者> --evidence <証拠> で completion を記録する"]
    pending_items = confirmations + recorded_confirmations(topics)
    state["completion_template"] = {
        "type": "completion", "revision": result["revision"], "implementation": version,
        "implementation_files": result["implementation_files"], "test_plan_version": result["test_plan_version"],
        "implementation_bindings": result["bindings"],
        "review_policy": result["review_policy"],
        "actor": "<完了者>", "at": "<タイムゾーン付き完了日時>", "evidence": "<完了の証拠>",
        "tests": result["tests"], "semantic_targets": targets,
        "exceptions": used_exceptions(current, version, targets, topics, confirmations, waived),
        "pending_confirmations": list({(item.get("target") or item["what"]): item
                                       for item in pending_items}.values()),
        "unresolved": [],
        "impact_candidates": result["impact_candidates"], "impact_basis": result["impact_basis"],
        "impact_decisions": result["impact_decisions"],
    }
    return state


def converge(unit, errors):
    """検証工程で機械判定できるズレを、完了前の確認として束ねる。原因の分類は行わない。"""
    template = unit.get("completion_template")
    ready = bool(template) and not errors
    # partialの集計行は対象ごとの停止理由の内訳であり、独立したズレとして数えない。
    blockers = [] if ready else [reason for reason in unit["stop_reasons"]
                                  if reason != MISSING_COMPLETION
                                  and not reason.startswith("意味的チェックのpartialが")]
    if not ready and not blockers:
        blockers = ["検証エラーを修正してください。"]
    return {"ready": ready, "blockers": blockers,
            "exceptions": [item["topic"] for item in template["exceptions"]] if ready else []}


def apply_confirmations(items, state, waived, on_date):
    # 到達済みの工程のうち、最初に止まる工程の確認事項をまとめる。
    confirmations = {}
    for item in items:
        if not confirmation_exception(item, waived):
            reason = f"確認待ち（{item['what']}） 担当者 {item['owner']} 必要な証拠 {item['evidence']}"
            phase = item["blocks"]
            if (item.get("due") and date.fromisoformat(item["due"]) < on_date) or item["what"] in waived or item.get("target") in waived:
                reason += " 期限切れまたは例外の失効"
                if phase in ("実装", "検証", "完了"):
                    phase = "承認"
            confirmations.setdefault(phase, []).append(reason)
    for phase in PHASES:
        if phase in confirmations:
            # 完了の確認が済むまで検証工程に留まり、重なる変更の承認を待たせる。
            blocked = stage("検証" if phase == "完了" else phase, confirmations[phase], confirmations[phase],
                            kind="confirmation")
            if state:
                blocked["guidance"]["sequence"] = state["guidance"].get("sequence", state["guidance"]["kind"])
            if state and phase == state["phase"]:
                blocked["stop_reasons"].extend(state["stop_reasons"])
                blocked["human_decisions"].extend(state["human_decisions"])
                blocked["return_to"] = state["return_to"]
            blocked["next_actions"] = ["確認事項の証拠を集め、担当者の判断を正本に反映する"]
            return {**blocked, "confirmation_block": True}
        if state and phase == state["phase"]:
            break
    return state


def evaluate(project, change, records, deleted, at, active_changes):
    ident = change["id"]
    completion = frozen_completion(change, records)
    withdrawal = latest(records, "withdrawal")
    if completion and withdrawal:
        project.issue("structure", ident, "完了済みの変更は取り下げられません。")
    # 記録追記コマンドは警告を戻して再判定するため、対応表の問題は消費せず保持する。
    # 消費すると、完了済み対応表の参照切れなどの警告が最終出力から消える。
    for issue in project.intake_issues.get(ident, []):
        if completion or withdrawal:
            warning = {**issue, "category": "judgment"}
            if warning not in project.warnings:
                project.warnings.append(warning)
        elif issue not in project.errors:
            project.errors.append(issue)
    if completion:
        result = {
            "intake": summarize(project, change, records, frozen=True),
            "id": ident, "revision": completion["revision"], "implementation_version": completion["implementation"],
            "implementation_files": completion["implementation_files"],
            "bindings": completion["implementation_bindings"],
            "tests": completion["tests"], "semantic_targets": completion["semantic_targets"],
            "test_plan_version": completion["test_plan_version"], "review_policy": completion["review_policy"],
            "impact_candidates": completion["impact_candidates"],
            "impact_basis": completion["impact_basis"], "impact_decisions": completion["impact_decisions"],
            **stage("完了"),
        }
        result["preserved_behaviors"] = []
        result["route"] = frozen_route(project, completion["revision"], change)
        if change["kind"] == "bugfix" or ident in completion["semantic_targets"] or any(
                target.startswith(f"{ident}/preserved-")
                for target in completion["semantic_targets"]):
            data = load_snapshot(project, completion["revision"])
            result["preserved_behaviors"] = list(data.get("preserved_behaviors") or [])
            if data.get("kind") == "bugfix":
                result.update(kind="bugfix", symptom=data["symptom"], reproduction=data["reproduction"],
                              proposal=data["proposal"])
        if ident in completion["semantic_targets"]:
            if "proposal" not in data:
                raise ValueError(f"{ident} の保存済み仕様リビジョンに受入条件の proposal がありません。")
            result["proposal"] = data["proposal"]
        return result

    if withdrawal:
        return {
            **stage("取り下げ"), "return_to": None, "id": ident, "withdrawal": withdrawal,
            "revision": withdrawal["revision"], "implementation_version": None,
            "intake": summarize(project, change, records, frozen=True),
            "impact_candidates": [], "impact_basis": {}, "impact_decisions": {},
            "route": frozen_route(project, withdrawal["revision"], change),
        }

    targets = change["targets"]
    missing = [key for key in targets["add"] + targets["update"] if key not in project.nodes]
    for key in missing:
        if key not in deleted and key not in project.unavailable:
            project.issue("reference", ident, missing_target_message(key))
    for key in targets["delete"]:
        if key in project.nodes:
            project.issue("judgment", ident, f"削除対象 {key} が残っています。")
    scope = project.scope(change)
    result = {"id": ident, "revision": None, "implementation_version": None,
              "intake": summarize(project, change, records),
              "review_policy": project.config["review_policy"],
              "impact_candidates": project.candidates(change), "impact_decisions": {},
              "impact_basis": {}, "semantic_targets": list(project.spec_rules(scope)),
              "route": route_of(change),
              "preserved_behaviors": list(change.get("preserved_behaviors") or [])}
    if change["kind"] == "bugfix":
        result.update(kind="bugfix", symptom=change["symptom"], reproduction=change["reproduction"],
                      proposal=change["proposal"])
    if scope and not result["semantic_targets"]:
        result["semantic_targets"] = [ident]
        result["proposal"] = change["proposal"]
    result["semantic_targets"] += preserved_targets(change)
    invalid = bool(scope & project.unavailable.keys()) or any(
        e["target"] in scope or e["target"] == ident for e in project.errors)
    if scope and not missing and not invalid:
        result["revision"] = specification(project, change)
    # 削除済みの TEST を許すのは過去版の実装記録だけ。
    tests = set()
    for record in records:
        if record["type"] != "implementation":
            continue
        for key in record["tests"]:
            if record["revision"] != result["revision"] and key in deleted and key not in project.nodes:
                continue
            tests.add(key)
    for key in sorted(tests):
        if project.kinds.get(key) != "TEST":
            project.issue("reference", ident, f"implementation.tests の参照先 TEST {key} がありません。")
            invalid = True
            result["revision"] = None
    questions, topics, waived = pending(records, result["revision"], at.date())
    confirmations = [topic for topic in topics if not waived.get(topic)]
    for topic in sorted(set(questions) | set(confirmations)):
        project.issue("judgment", ident, f"判断事項（{topic}）")
    unresolved = list(questions)
    for summary in result["intake"]:
        unresolved.extend(j["topic"] for j in summary["judgments"] if not j["resolved"])
    aliases = question_topics(result["intake"])
    project.change_questions[ident] = list(dict.fromkeys(aliases.get(text, text) for text in unresolved))
    if invalid:
        return {**result, **stage("作成", ["検証エラーを修正してください。"], action=ERROR_ACTION, kind="error")}
    if any(not summary["confirmed"] for summary in result["intake"]):
        reasons = [f"{summary['path']} {reason}" for summary in result["intake"]
                   for reason in summary["stop_reasons"]]
        return {**result, **stage("聞き取り", reasons, questions + reasons,
                                  action="import でREQ候補一覧を提示し、粒度確認を得てから項目化する")}
    if not scope:
        if any(summary["stop_reasons"] for summary in result["intake"]):
            reasons = [reason for summary in result["intake"] for reason in summary["stop_reasons"]]
            return {**result, **stage("作成", reasons, reasons, kind="confirmation")}
        state = pending_stage(records, questions, topics, waived, [], needs_targets=True)
        return {**result, **state}
    if missing:
        return {**result, **stage("作成", [f"変更対象が削除され、完了記録がそろっていません（{'、'.join(missing)}）。"],
                                  action="削除された変更対象と完了記録を確認する")}
    show_impact(project, change, result)
    confirmations = []
    for key in sorted(scope):
        for item in project.nodes.get(key, {}).get("pending_confirmations", []):
            confirmations.append(item)
            if item["blocks"] == "完了" and not item.get("due"):
                project.issue("judgment", ident,
                              f"確認待ち（{item['what']}）は完了を止めるため期限 due が必要です。", item_id=key)
            if not confirmation_exception(item, waived):
                project.issue("judgment", ident, f"確認待ち（{item['what']}）", item_id=key)
    state = derive(project, change, result, questions, topics, waived, at, active_changes)
    state = apply_confirmations(confirmations, state, waived, at.date())
    if state and state.get("confirmation_block") and state["phase"] != "検証":
        result.pop("can_implement", None)
    if not state:
        state = completion_guidance(change, result, topics, waived, confirmations)
    if result.get("can_implement") and any("が消失しました。" in reason for reason in state["stop_reasons"]):
        state["next_actions"].append("意図した移動なら人の判断を確認し、check --after --move で対応を記録する")
        if "references/implementation.md" not in state["references"]:
            state["references"].append("references/implementation.md")
    if state["phase"] == "検証" and result.get("implementation_version"):
        boundary = result.get("boundary") or latest(
            [r for r in records if r.get("revision") == result["revision"]], "boundary")
        if boundary:
            summary = partial_summary(
                [r for r in records if r.get("revision") == result["revision"]],
                result["implementation_version"], result["semantic_targets"], waived, boundary["author"],
                converged="completion_template" in state)
            if summary:
                state["partial_summary"] = summary
                pending_entries = [entry for entry in summary if entry["pending_targets"]]
                if pending_entries:
                    counts = "、".join(f"{entry['label']}{len(entry['pending_targets'])}件"
                                        for entry in pending_entries)
                    total = sum(len(entry["pending_targets"]) for entry in pending_entries)
                    state["stop_reasons"].append(
                        f"意味的チェックのpartialが{total}件残っています（{counts}）。")
                    for entry in pending_entries:
                        state["next_actions"].append(
                            f"partial（{entry['label']}{len(entry['pending_targets'])}件）: "
                            f"{entry['next_action']}")
                elif "completion_template" in state:
                    counts = "、".join(f"{entry['label']}{entry['count']}件" for entry in summary)
                    state["next_actions"].append(
                        f"例外として残すpartial（{counts}）の影響と期限を確認してから完了記録を残す")
            candidates = exception_candidates(
                [r for r in records if r.get("revision") == result["revision"]],
                result["implementation_version"], result["semantic_targets"], waived,
                boundary["author"], confirmations)
            if candidates:
                state["exception_candidates"] = candidates
                action = (
                    f"例外候補{len(candidates)}件を一覧（exception_candidates）で示し、"
                    "各候補を受け入れる（まとめて／個別に）か、受け入れを見送って"
                    "修正・追加確認に戻すか、影響と期限を含めて"
                    "依頼者または承認者に確認する。判断がない間はexception記録を作らない")
                blocked = [c for c in candidates if c.get("handover_note")]
                if blocked:
                    action += (f"。うち{len(blocked)}件は確認待ちの対象だが、そのまま"
                               "実機確認待ちとして引き継げない（handover_note）")
                due_missing = [c for c in candidates if c.get("confirmation_due_missing")]
                if due_missing:
                    action += (f"。うち{len(due_missing)}件は確認待ちに期限 due がないため、"
                               "決めた期限は確認待ちの due にも記入し、"
                               "例外の expires と同日にする")
                state["next_actions"].append(action)
    return {**result, **state}


def priority(records, unit, *, independent=False):
    current = [r for r in records if r.get("revision") == unit["revision"]]
    # 承認後に作成や聞き取りへ戻った単位も、完了まで重なる範囲を確保する。
    if approval := next((r for r in records if r["type"] == "approval"), None):
        return (0, recorded_at(approval), unit["id"])
    # 両方が提示済みでも、通常の変更を先に評価してバグ修正側で例外を判定する。
    return (1 if latest(current, "presentation") else 2, independent, unit["id"])


def pending_additions(project):
    """追加予定の正本の欠落だけを、変更単位ごとにまとめる。"""
    missing = {(ident, missing_target_message(key))
               for ident, change in project.changes.items() for key in change["targets"]["add"]
               if key not in project.nodes}
    grouped = defaultdict(list)
    for error in project.errors:
        ident = error["target"]
        if error["category"] == "reference" and (ident, error["message"]) in missing:
            grouped[ident].append(error)
    return grouped


def approval_expiry(project, change, records, unit):
    """承認後に版が変わった場合に、直近承認との比較計画を返す。"""
    approval = latest(records, "approval")
    if not approval or not unit.get("revision") or approval["revision"] == unit["revision"]:
        return None
    try:
        before = load_snapshot(project, approval["revision"])
    except (OSError, ValueError, KeyError, TypeError):
        result = full_expiry_plan(
            project, change, approval["revision"],
            "承認時の保存済み正本を読めないため全体を再確認します。")
        result["approved_revision"] = approval["revision"]
        return result
    result = public_plan(comparison_plan(
        project, change, "approval", approval["revision"], before,
        snapshot(project, change), unit.get("impact_candidates", [])))
    result["approved_revision"] = approval["revision"]
    return result


def expiry_guidance(expiry):
    if expiry["scope"] == "full":
        reason = expiry.get("reason") or (
            "設定や提案など判断の前提が変わったため（"
            + "、".join(expiry["settings_changed"]) + "）")
        if expiry.get("reason"):
            return f"承認失効の再確認は、{reason}対象範囲全体を行います。"
        return f"承認失効の再確認は、{reason}、対象範囲全体を行います。"
    recheck = "、".join(expiry["recheck_items"]) or "なし"
    return (f"承認失効の再確認は、追加・変更・関係だけの変更・削除と影響先の"
            f"{len(expiry['recheck_items'])}件（{recheck}）に限ります。"
            f"内容が変わっていない{len(expiry['unchanged_items'])}件は再確認の対象にしません。"
            "ただし個人情報・認証情報・金銭・法規制に触れる項目は、範囲を狭めず確認します。")


def select_guidance(unit, records, config, errors, additions):
    """工程、確認事項、レビュー準備、検証結果がそろった後に行動を決める。"""
    plan = unit["guidance"]
    phase = unit["phase"]
    prep = unit["review_prep"]
    shown = latest(records, "presentation")
    approval = latest(records, "approval")
    if approval and unit["revision"]:
        previous_review = latest(records, "review")
        plan["approval_valid"] = (approval["revision"] == unit["revision"]
                                  and approval["request_id"] == shown["request_id"]
                                  and previous_review is not None and recorded_after(records, previous_review, shown))
    limits = review_limits(records, config)
    plan["limits"] = limits
    # 未決事項で聞き取りに止まる場合も、確認待ちと同じく作成・レビューの前提条件にする。
    conditions = list(unit["human_decisions"]) if plan["kind"] == "confirmation" or phase == "聞き取り" else []
    plan["conditions"] = conditions
    reasons = unit["stop_reasons"]
    actions = unit["next_actions"]
    review = plan["kind"] in ("review", "rereview", "review_findings")
    failed = review and not prep["mechanical_check"]["passed"]
    if failed:
        reasons[:0] = prep["blockers"]
        actions[:] = [review_prep_guidance(prep)]
        plan["kind"] = "check"
    elif plan["kind"] == "rereview" and not errors:
        prefix = "継続が決まった後に、" if limits else ""
        reasons[0] += f"{prefix}現在の版を再レビューしてください。"
    elif phase == "作成" and conditions:
        actions.append("確認・判断が済んだ後に、仕様を作成し、確認結果を反映する")
    if errors:
        if phase in ("承認", "実装", "検証") or (review and not failed):
            actions[:] = [ERROR_ACTION]
        elif failed:
            actions.append(ERROR_ACTION)
        if additions:
            reasons.append(f"targets.add に登録した{len(additions)}件の正本が未作成です。")
            actions.insert(0, "作成途中なら登録したIDで項目・登録簿の行を作成する。"
                           "作成済みならIDの書き間違い・作成漏れを確認する")
        if plan["kind"] not in ("error", "dependency"):
            reasons.append("検証エラーを修正してください。")
    if limits or errors:
        for key in ("can_request", "can_approve", "can_implement", "completion_template"):
            unit.pop(key, None)
    if limits:
        reasons[:0] = limits.values()
        unit["human_decisions"][:0] = limits.values()
        if not (errors or conditions or failed):
            actions[:] = ["指摘を解消して再レビューする"]
        plan["after_decision"] = actions.copy()
        actions[:] = [f"人が継続を決めたら records に review_continue（review: {kind}、actor、reason）を追記する"
                      for kind in limits]
        actions.extend(f"継続が決まった後に、{action}" for action in plan["after_decision"])
        plan["kind"] = "decision"
    if limits or conditions or failed or errors:
        prep["reference_only"] = True
        if prep["mode"] != "current":
            prep["reason"] = "レビューの範囲は進行条件を満たした後に確認します。"
    if review and "references/review.md" not in unit["references"]:
        unit["references"].append("references/review.md")
    if unit.get("approval_expiry") and plan["kind"] in ("rereview", "presentation", "approval"):
        actions.append(expiry_guidance(unit["approval_expiry"]))
    if not errors and shown:
        unit["can_withdraw"] = True
        withdrawal = (f"{WITHDRAWAL_GUIDANCE} tora withdraw {unit['id']} --request-id {shown['request_id']} "
                      "--actor <判断者> --reason <理由> で取り下げを記録する")
        actions.insert(len(limits) if limits else 1, withdrawal)
        if "references/review.md" not in unit["references"]:
            unit["references"].append("references/review.md")


def workflow(project, completion_id=None, completed_at=None, building=False):
    now = datetime.now().astimezone()
    project.change_questions.clear()
    records = {ident: validate_change(project, change) for ident, change in project.changes.items()}
    active_changes = {ident: change for ident, change in project.changes.items()
                      if not latest(records[ident], "withdrawal")}
    # 取り下げで競合は解消するが、正本から消えたIDの削除履歴は残る。
    deleted = {key for change in project.changes.values() for key in change["targets"]["delete"]}
    units = [evaluate(project, change, records[ident], deleted, completed_at if ident == completion_id else now,
                      active_changes)
             for ident, change in project.changes.items()]
    # 待機や継続判断で行動が差し替わる前に、本人の工程判定を保存する。
    own = {unit["id"]: {"phase": unit["phase"], "kind": unit["guidance"]["kind"],
                        "sequence": unit["guidance"].get("sequence", unit["guidance"]["kind"]),
                        "confirmation_block": bool(unit.get("confirmation_block")),
                        "human_decisions": list(unit["human_decisions"])}
           for unit in units}
    predecessors = serialize(project, units, records)
    cycles = handover_cycles(units, records)
    by_id = {unit["id"]: unit for unit in units}
    sources_by_unit = {}
    for unit in units:
        if unit["phase"] not in ("完了", "取り下げ"):
            ident = unit["id"]
            expiry = approval_expiry(project, project.changes[ident], records[ident], unit)
            if expiry:
                unit["approval_expiry"] = expiry
            unit["review_prep"], sources_by_unit[ident] = review_prep(
                project, project.changes[ident], records[ident], unit, now.date(), expiry)
    project.confirmation_rows, project.approval_confirmations = confirmation_rows(sources_by_unit)
    additions = pending_additions(project) if project.errors else {}
    for unit in units:
        if "review_prep" in unit:
            ident = unit["id"]
            select_guidance(unit, records[ident], project.config, project.errors, additions.get(ident))
        if unit["intake"]:
            unit["references"].append("references/intake.md")
            for summary in unit["intake"]:
                for message in summary["warnings"] + summary["stop_reasons"]:
                    if message not in unit["human_decisions"]:
                        unit["human_decisions"].append(message)
    covered = {key for change in active_changes.values() for key in project.scope(change)}
    for key in sorted(project.nodes.keys() - covered):
        for item in project.nodes[key].get("pending_confirmations", []):
            project.issue("judgment", key, f"確認待ち（{item['what']}）", item_id=key)
    for unit in units:
        if unit["phase"] == "検証":
            unit["converge"] = converge(unit, project.errors)
            if not unit["converge"]["ready"]:
                # 別単位の検証エラーなどで収束が崩れた場合も、完了記録を促さない。
                for entry in unit.get("partial_summary", []):
                    if not entry["pending_targets"]:
                        entry["next_action"] = ("例外で受け入れ済み。検証が収束してから、"
                                                "影響と期限を確認して完了記録を残す")
    # 描画入力がそろってから照合し、鮮度案内だけを後から反映する。
    guides = [f"references/{name}.md" for name in project.enabled]
    guides.extend(path.as_posix() for path, _ in supplemental_guides(project.definitions, project.enabled))
    for unit in units:
        unit["references"].extend(guides)
    # 完了・取り下げ単位の案内は、全体が完了・取り下げで閉じたときにだけ出す。
    # 他の単位が残る間は案内と参照文書を外し、報告済みかどうかを記録せずに繰り返しを防ぐ。
    if any(unit["phase"] not in ("完了", "取り下げ") for unit in units):
        for unit in units:
            if unit["phase"] in ("完了", "取り下げ"):
                unit["next_actions"] = []
                unit["references"] = []
    output_state = "current" if building and not project.errors else generated_state(project, units)
    outputs = {
        "generated_state": output_state,
        "generated_outputs": {
            "current": "一致。生成物は現在の正本と変更記録に一致しています。",
            "stale": "要再生成。レビュー依頼前に build してください。",
            "missing": "要再生成（照合記録がありません）。レビュー依頼前に build してください。",
        }[output_state],
    }
    if output_state != "current" and any(unit["review_prep"].get("reference_only")
                                         for unit in units if "review_prep" in unit):
        outputs["generated_outputs"] = "要再生成。レビュー依頼前の build が必要です。"
    focus = POLICY_GUIDANCE[project.config["review_policy"]]
    guidance = (f"{POLICY_CHECK}。{focus}。"
                "個人情報・認証情報・金銭・法規制の確認は全範囲で必須")
    for unit in units:
        if prep := unit.get("review_prep"):
            actions = unit["next_actions"]
            prep.update(outputs)
            if unit["guidance"]["kind"] in ("review", "rereview") and not prep.get("reference_only"):
                actions.append(review_prep_guidance(prep))
            elif unit["guidance"]["kind"] == "review_findings" and output_state != "current" and not project.errors:
                actions.insert(0, outputs["generated_outputs"])
            if unit["phase"] == "作成" or (unit["phase"] == "実装" and not project.errors):
                actions.append(guidance)
        if origins := predecessors.get(unit["id"]):
            entries = [
                predecessor_guidance(by_id[origin], unit, records[origin], records[unit["id"]],
                                     own[origin], own[unit["id"]], wait,
                                     has_errors=bool(project.errors), cycles=cycles)
                for origin, wait in origins.items()
            ]
            # 同じ循環への案内は、待機の種類が複数あっても1件にまとめる。
            seen_cycle = False
            unit["predecessor_guidance"] = []
            for entry in entries:
                if "cycle" in entry:
                    if seen_cycle:
                        continue
                    seen_cycle = True
                unit["predecessor_guidance"].append(entry)
            unit["next_actions"].extend(item["message"] for item in unit["predecessor_guidance"])
        if cycle := cycles.get(unit["id"]):
            # 作成・レビュー工程でも循環で提示へ進めないことを停止理由と人の判断に出す。
            reason = cycle_reason(cycle)
            if reason not in unit["stop_reasons"]:
                unit["stop_reasons"].append(reason)
            decision = f"引き継ぎの循環（{'、'.join(cycle['changes'])}）を解消する判断"
            if decision not in unit["human_decisions"]:
                unit["human_decisions"].append(decision)
    if project.errors:
        summary = stage("作成", ["検証エラーを修正してください。"], action=ERROR_ACTION, kind="error")
        waiting = [unit for unit in units if unit["human_decisions"]]
        # 上限超過の継続判断を先に置き、他の判断待ちも全体要約から落とさない。
        waiting.sort(key=lambda unit: not unit["guidance"].get("limits"))
        if waiting:
            if len(waiting) == 1:
                summary["guidance"] = waiting[0]["guidance"]
            for key in ("stop_reasons", "human_decisions", "next_actions"):
                summary[key] = list(dict.fromkeys(value for unit in waiting for value in unit[key]))
            if not any(unit["guidance"].get("limits") for unit in waiting) \
                    and ERROR_ACTION not in summary["next_actions"]:
                summary["next_actions"].insert(0, ERROR_ACTION)
        elif any(unit["phase"] == "作成" for unit in units):
            summary["next_actions"].append(guidance)
    elif not units:
        summary = stage("聞き取り", ["変更提案がありません。"],
                        action=interview_action("変更提案を specs/changes/ に記録し"))
    elif len(units) == 1:
        summary = {key: value for key, value in units[0].items() if key != "id"}
    else:
        summary = {"phase": "変更単位別", "return_to": None}
        for key in ("stop_reasons", "human_decisions", "next_actions", "references"):
            summary[key] = list(dict.fromkeys(value for unit in units for value in unit[key]))
    if any(unit["intake"] for unit in units) and "references/intake.md" not in summary["references"]:
        summary["references"].append("references/intake.md")
    if project.errors or not units:
        summary["references"].extend(guides)
    handover = []
    seen = set()
    current_rows = [row for node in project.nodes.values()
                    for row in node.get("pending_confirmations", [])]
    for unit in units:
        if unit["phase"] != "完了":
            continue
        completion = latest(records[unit["id"]], "completion") or {}
        for item in completion.get("pending_confirmations", []):
            # 解消の途中で確認内容の文言が変わっても、対象IDで追えるようにする。
            # 表示は完了時点の写しではなく、現在の確認待ちの担当・証拠・期限を使う。
            row = next((row for row in current_rows
                        if (row.get("target") == item["target"] if item.get("target")
                            else row["what"] == item["what"] and not row.get("target"))), None)
            key = item.get("target") or item["what"]
            if row is None or key in seen:
                continue
            seen.add(key)
            handover.append({"change": unit["id"], "target": row.get("target"),
                             "what": row["what"], "owner": row["owner"],
                             "evidence": row["evidence"], "due": row.get("due"),
                             "overdue": bool(row.get("due")
                                             and date.fromisoformat(row["due"]) < now.date())})
    return {"intake": [], **summary, **outputs, "changes": units,
            "handover_confirmations": handover}


def unchanged_bugfix(project, change):
    """承認待ちとの重なりを許すのは、再現結果を記録した既存仕様の修正だけ。"""
    if change["kind"] != "bugfix" or not change.get("preserved_behaviors"):
        return False
    if not {"test", "actual"} <= change["reproduction"].keys():
        return False
    targets = change["targets"]
    if targets["add"] or targets["delete"] or not targets["update"]:
        return False
    try:
        base = load_snapshot(project, change["base_revision"])
        current = snapshot(project, change)
        return not differences(base, current) and not setting_changes(base, current)
    except (OSError, ValueError, KeyError, TypeError):
        return False


def pending_difference(project, change, scope):
    """バグ修正の基準版に取り込まれた先行単位の変更も、先行単位の基準版から確認する。"""
    try:
        base = load_snapshot(project, change["base_revision"])
        current = snapshot(project, change)
        return (bool(setting_changes(base, current))
                or any(entry["id"] in scope for entry in differences(base, current)))
    except (OSError, ValueError, KeyError, TypeError):
        return True


class Wait(NamedTuple):
    reason: str
    release: str
    action: str


ERROR_WAIT = Wait("対象または依存先が重なる変更の検証エラー", "再検証", "の検証エラーを修正して再検証する")
HANDOFF = Wait("引き継ぎ元の変更の完了待ち", "完了", "の完了を待ち、工程を再確認して再開する")
PARENT_PRESENTATION = Wait("親の提示を優先します", "提示・影響判断", "の影響判断後に工程を再確認する")
PARENT_IMPACT = Wait("親の影響判断待ち", "影響判断", "の影響判断後に工程を再確認する")
PARENT_DECISION = Wait("親の対応範囲の判断待ち", "影響判断", "の影響候補の判断を確認し、工程を再確認する")
PARENT_INTERVIEW = Wait("親の未決事項の解消待ち", "未決事項の解消", "の未決事項を解消し、工程を再確認する")
PRESENTATION = Wait("対象または依存先が重なる変更の提示待ち", "提示", "の提示後に工程を再確認する")
CONFIRMATION = Wait("対象または依存先が重なる変更の確認・判断待ち", "確認・判断",
                    "の確認・判断後に工程を再確認する")
OVERLAP = Wait("対象または依存先が重なる変更の完了待ち", "完了",
               "の完了を待ち、対象と依存先の競合が解消したら工程を再確認して再開する")


def approval_state(unit, records):
    if not latest(records, "approval"):
        return "none"
    return "valid" if unit["guidance"].get("approval_valid", False) else "expired"


def blocker_order(unit, own, *, include_conditions=True):
    """引き継ぎ元本人の停止条件を、順序の先頭に置く要素として返す。"""
    ident = unit["id"]
    plan = unit["guidance"]
    order = []
    if plan.get("limits"):
        order.append(f"{ident}の継続判断")
    # 提示・承認そのものの人の判断は工程の一部であり、停止条件として重ねない。
    conditions = own["confirmation_block"] or own["kind"] == "confirmation" or (
        own["human_decisions"] and own["kind"] not in ("presentation", "approval"))
    if include_conditions and conditions:
        order.append(f"{ident}の確認・判断")
    elif not include_conditions and own["confirmation_block"]:
        order.append(f"{ident}の確認・判断")
    if plan["kind"] == "check":
        order.append(f"{ident}のレビュー準備の問題解消")
    return order


def handover_edges(units, records):
    """明示的な引き継ぎ（include と successor）で、引き継ぎ先が待つ辺を返す。"""
    unfinished = {unit["id"] for unit in units if unit["phase"] not in ("完了", "取り下げ")}
    edges = []
    for ident in sorted(unfinished):
        # 根拠の再確認中も、候補ごとの最新の判断で引き継ぎ順序を維持する。
        for decision in impact_decisions(records[ident]).values():
            successor = decision.get("successor")
            if decision["action"] == "include" and successor in unfinished and successor != ident:
                edges.append({"change": ident, "target": decision["target"], "successor": successor})
    return sorted(edges, key=lambda edge: (edge["change"], edge["target"], edge["successor"]))


def handover_cycles(units, records):
    """引き継ぎが循環する変更単位の組を、構成員ごとに返す。

    循環の中では全単位が相手の完了を待つため、どの単位も提示・承認へ進めない。
    """
    edges = handover_edges(units, records)
    graph = defaultdict(set)
    for edge in edges:
        graph[edge["change"]].add(edge["successor"])

    def reachable(start):
        seen = set()
        stack = list(graph[start])
        while stack:
            node = stack.pop()
            if node not in seen:
                seen.add(node)
                stack.extend(graph[node] - seen)
        return seen

    cycles = {}
    grouped = set()
    for ident in sorted(graph):
        if ident in grouped:
            continue
        members = {other for other in reachable(ident)
                   if other != ident and ident in reachable(other)}
        if not members:
            continue
        members.add(ident)
        grouped |= members
        cycle = {"changes": sorted(members),
                 "handoffs": [edge for edge in edges
                              if edge["change"] in members and edge["successor"] in members]}
        for member in members:
            cycles[member] = cycle
    return cycles


def cycle_reason(cycle):
    return f"明示的な引き継ぎが循環しています（{'、'.join(cycle['changes'])}）"


def cycle_message(cycle):
    handoffs = "、".join(f"{edge['change']}の{edge['target']}→{edge['successor']}"
                          for edge in cycle["handoffs"])
    return (f"{cycle_reason(cycle)}。このままでは循環する変更単位の提示・承認へ進めません。"
            f"見直すべき引き継ぎ判断は「{handoffs}」です。"
            "少なくとも1件について、引き継ぎ先を変更するか、対象に含める形へ見直すか、"
            "見送り（defer）へ判断を記録し直して循環を解消し、工程を再確認してください。")


def predecessor_guidance(origin, successor, records, successor_records, own, successor_own, wait,
                         *, has_errors, cycles=None):
    ident = origin["id"]
    target = successor["id"]
    approval = approval_state(origin, records)
    successor_approval = approval_state(successor, successor_records)
    label = {"none": "未承認です", "valid": "承認は有効です", "expired": "承認は失効しています"}[approval]
    cycles = cycles or {}
    origin_cycle = cycles.get(ident)
    successor_cycle = cycles.get(target)
    if origin_cycle and origin_cycle is successor_cycle:
        # 引き継ぎでも範囲の競合でも、相手の完了を先に案内しても解除できないため、
        # 循環そのものの直し方を示す。
        order = ["循環する引き継ぎ判断の見直し", f"{target}の工程を再確認"]
        message = cycle_message(origin_cycle)
        if has_errors:
            order.insert(0, "検証エラーの修正・再検証")
            message = f"検証エラーを修正して再検証してください。{message}"
        message += f"順序は「{' → '.join(order)}」です。"
        return {"change": ident, "phase": own["phase"], "approval": approval,
                "completion": "missing", "order": order, "message": message,
                "cycle": origin_cycle["changes"], "cycle_handoffs": origin_cycle["handoffs"]}
    if wait.release == "完了":
        order = blocker_order(origin, own) + completion_order(
            origin, successor, approval, successor_approval, own, successor_own)
    elif wait in (PRESENTATION, CONFIRMATION):
        # 独立したバグ修正は先行変更が承認可能になると待機が解けるため、完了までは求めない。
        order = blocker_order(origin, own, include_conditions=True)
        if wait == PRESENTATION:
            order.append(f"{ident}の提示")
        order.append(f"{target}の工程を再確認")
    else:
        # 解除条件そのものを停止条件として重ねず、解消後の工程再確認で順序を決め直す。
        order = blocker_order(origin, own, include_conditions=False) + [
            f"{ident}の{wait.release}", f"{target}の工程を再確認"]
    message = f"引き継ぎ元の{ident}は{own['phase']}工程で、完了記録は未記録です。{label}。"
    if has_errors:
        message += "検証エラー解消後の"
    else:
        if wait.release != "完了":
            message += f"{wait.reason}。"
        plan = successor["guidance"]
        if plan.get("limits"):
            message += "継続が決まった後の"
        elif plan.get("conditions") or successor.get("confirmation_block"):
            message += "確認・判断が済んだ後の"
        elif plan["kind"] == "check":
            message += "レビュー準備の問題を解消した後の"
        elif wait.release == "完了" and successor_own["phase"] in ("作成", "レビュー"):
            message += f"{target}の作成とレビューは進められます。"
    # 循環の外との案内でも、循環が残る間は完了・提示へ進めないことを落とさない。
    involved = []
    for cycle in (origin_cycle, successor_cycle):
        if cycle and cycle not in involved:
            involved.append(cycle)
    if involved:
        order.insert(0, "循環する引き継ぎ判断の見直し")
        names = "と".join(f"（{'、'.join(cycle['changes'])}）" for cycle in involved)
        message += f"ただし引き継ぎの循環{names}の解消も必要です。"
    if approval == "expired" and origin.get("approval_expiry"):
        message += expiry_guidance(origin["approval_expiry"])
    message += f"順序は「{' → '.join(order)}」です。"
    return {"change": ident, "phase": own["phase"], "approval": approval,
            "completion": "missing", "order": order, "message": message}


def completion_tail(unit, own, approval):
    ident = unit["id"]
    if unit.get("converge", {}).get("ready"):
        return f"{ident}の完了記録"
    if approval == "valid" and own["phase"] == "検証":
        return f"{ident}の検証・完了記録"
    return f"{ident}の実装・検証・完了記録"


def completion_order(origin, successor, approval, successor_approval, own, successor_own):
    ident = origin["id"]
    target = successor["id"]
    order = []
    if approval != "valid":
        remaining = {"approval": ["承認"], "presentation": ["提示", "承認"]}
        actions = remaining.get(own["sequence"], ["レビュー", "提示", "承認"])
        prefix = "再" if approval == "expired" else ""
        order.append(f"{ident}の" + "・".join(prefix + action for action in actions))
    order.append(completion_tail(origin, own, approval))
    # 後続が提示済み・承認済みなら、済んだ提示を順序に再度入れない。
    if successor_approval == "valid":
        order.append(completion_tail(successor, successor_own, successor_approval))
    else:
        prefix = "再" if successor_approval == "expired" else ""
        actions = ["承認"] if successor_own["sequence"] == "approval" else ["提示", "承認"]
        order.append(f"{target}の" + "・".join(prefix + action for action in actions))
    return order


def serialize(project, units, records):
    unfinished = {unit["id"]: unit for unit in units if unit["phase"] not in ("完了", "取り下げ")}
    scopes = {ident: project.scope(project.changes[ident]) for ident in unfinished}
    # 引き継ぎ先の実在は取り下げを除く変更単位で判定し、影響判断待ちと同じ条件を使う。
    existing = {unit["id"]: project.changes[unit["id"]] for unit in units if unit["phase"] != "取り下げ"}
    cycles = handover_cycles(units, records)
    waits = {ident: {} for ident in unfinished}
    for edge in handover_edges(units, records):
        waits[edge["successor"]][edge["change"]] = HANDOFF
    invalid = {error["target"] for error in project.errors}
    invalid_units = {ident for ident, scope in scopes.items() if ident in invalid or scope & invalid}
    approved = {ident for ident in unfinished if latest(records[ident], "approval")}
    phases = ("承認", "実装", "検証")
    creating_with_errors = {ident for ident in invalid_units if unfinished[ident]["phase"] == "作成"}
    active = approved | {ident for ident, unit in unfinished.items() if unit["phase"] in phases}
    # 親の提示・影響判断と明示的な引き継ぎは、範囲の予約に先立って方向を決める。
    for parent, unit in unfinished.items():
        if parent in approved or parent in invalid_units or unit["phase"] not in ("聞き取り", "作成", "承認"):
            continue
        candidates = set(project.candidates(project.changes[parent]))
        if unit["phase"] == "承認":
            # 提示済みの親に残るのは影響判断だけであり、提示を再度求めない。
            presented = unit["guidance"].get("sequence", unit["guidance"]["kind"]) == "approval"
            wait = PARENT_IMPACT if presented else PARENT_PRESENTATION
        elif unit["phase"] == "作成":
            wait = PARENT_DECISION
        else:
            # 聞き取り中は影響判断がまだ閉じておらず、完了までの順序は決められない。
            # 未決事項の解消後に工程を再確認し、その時点の予約で順序を示す。
            wait = PARENT_INTERVIEW
        if unit["phase"] in ("作成", "承認"):
            # 現在の根拠で判断済みの候補は、済んだ影響判断を再度求めない。
            # include は引き継ぎ先が実在し候補を対象に含む場合だけ判断が閉じている。
            candidates -= {key for key, decision in unit["impact_decisions"].items()
                           if decision.get("basis") == unit.get("impact_basis", {}).get(key)
                           and (decision.get("action") != "include"
                                or successor_valid(decision, key, parent, existing))}
        # 作成・聞き取り中の親への判断待ちは、子が提示に進む時点で発生する。
        children = unfinished.keys() if wait in (PARENT_PRESENTATION, PARENT_IMPACT) else active
        for ident in children - approved - {parent}:
            if candidates.intersection(project.changes[ident]["targets"]["add"]) and ident not in waits[parent]:
                waits[ident].setdefault(parent, wait)
    # 独立したバグ修正は、予約できなかった単位の未承認差分も確認する。
    independent = {ident for ident in unfinished.keys() - approved - invalid_units
                   if unfinished[ident]["phase"] != "聞き取り"
                   and unchanged_bugfix(project, project.changes[ident])}
    for ident in independent:
        for other in unfinished.keys() - approved - {ident}:
            if other in waits[ident] or ident in waits[other] or not scopes[other] & scopes[ident]:
                continue
            if pending_difference(project, project.changes[other], scopes[ident]):
                waits[ident][other] = OVERLAP

    ranks = {ident: priority(records[ident], unit, independent=ident in independent)
             for ident, unit in unfinished.items()}
    occupied = {}
    # 同じ相手の検証エラーと承認済み範囲の完了待ちは併存する。
    errors = {ident: {other for other in invalid_units - {ident} if scopes[ident] & scopes[other]}
              for ident in unfinished}
    # 作成・レビュー中の予告は、実際の予約が確定してから同じ範囲で判定する。
    for ident in sorted(active, key=ranks.get) + sorted(unfinished.keys() - active, key=ranks.get):
        scope = scopes[ident]
        overlaps = {occupied[key] for key in scope if key in occupied}
        for other in overlaps:
            if ident in waits[other]:
                continue
            if ident in independent and other not in approved:
                if unfinished[other].get("can_approve"):
                    continue
                # 範囲内の差分がある競合は完了待ちを先に記録済みであり、ここでは承認可能化で解ける競合を扱う。
                sequence = unfinished[other]["guidance"].get(
                    "sequence", unfinished[other]["guidance"]["kind"])
                waits[ident].setdefault(other, CONFIRMATION if sequence == "approval" else PRESENTATION)
                continue
            waits[ident].setdefault(other, OVERLAP)
        # 承認履歴のある単位は待機中でも、先行予約に含まれない範囲をすべて確保する。
        if ident in approved or (ident in active and not waits[ident] and not errors[ident]
                                 and ident not in creating_with_errors):
            for key in scope:
                occupied.setdefault(key, ident)

    predecessors = {}
    for ident, unit in unfinished.items():
        relations = [(other, ERROR_WAIT) for other in errors[ident]] + list(waits[ident].items())
        # 循環する引き継ぎは、検証エラー中でも直し方の案内を落とさない。
        predecessors[ident] = {other: wait for other, wait in sorted(relations, key=lambda item: ranks[item[0]])
                               if other not in invalid_units
                               or (cycles.get(ident) is cycles.get(other) and ident in cycles)}
        if ident in creating_with_errors:
            # 作成中の検証エラーには、承認済みの範囲との競合だけを追記する。
            relevant = [(other, wait) for other, wait in relations if other in approved and wait != ERROR_WAIT]
            apply_waits(unit, relevant, append=True, cycles=cycles)
        elif unit["phase"] in phases:
            apply_waits(unit, relations, cycles=cycles)
    return predecessors


def apply_waits(unit, waits, *, append=False, cycles=None):
    if not waits:
        return
    cycles = cycles or {}
    cycle = cycles.get(unit["id"])
    reasons = []
    actions = []
    cycle_shown = False
    for rule in (ERROR_WAIT, HANDOFF, PARENT_PRESENTATION, PARENT_IMPACT, PARENT_DECISION,
                 PARENT_INTERVIEW, PRESENTATION, CONFIRMATION, OVERLAP):
        idents = sorted(ident for ident, wait in waits if wait == rule)
        if cycle and rule != ERROR_WAIT:
            # 循環内では相手の完了を待っても解除できないため、待機の種類によらず
            # 循環の見直しを案内する。検証エラーの修正案内はそのまま残す。
            cyclic = [ident for ident in idents if cycles.get(ident) is cycle]
            if cyclic:
                if not cycle_shown:
                    reasons.append(cycle_reason(cycle))
                    actions.append("循環する引き継ぎ判断のうち少なくとも1件を見直して循環を解消し、"
                                   "工程を再確認する")
                    cycle_shown = True
                idents = [ident for ident in idents if ident not in cyclic]
        names = "、".join(idents)
        if names:
            reasons.append(f"{rule.reason}（{names}）")
            actions.append(f"{names} {rule.action}")
    if append:
        unit["stop_reasons"].extend(reasons)
        unit["next_actions"].extend(actions)
        return
    for key in ("can_request", "can_approve", "can_implement", "completion_template", "partial_summary",
                      "exception_candidates"):
        unit.pop(key, None)
    decisions = []
    if unit["phase"] == "検証" and unit["human_decisions"]:
        reasons.extend(unit["stop_reasons"])
        decisions = unit["human_decisions"]
    phase = "作成" if all(wait == ERROR_WAIT for _, wait in waits) else "承認"
    unit.update(stage(phase, reasons, decisions, kind="dependency"))
    unit["next_actions"] = actions
