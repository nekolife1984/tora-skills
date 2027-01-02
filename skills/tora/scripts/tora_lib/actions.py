"""書き込みコマンドは工程判定で許可された操作だけを行う。"""

from datetime import datetime

from .approval import check_presentation, present, presented_delta
from .bindings import binding_key, binding_problems, context, initial_bindings, read_bindings
from .records import check_withdrawal, recorded_at, validate_record, withdrawal_digest
from .testing import latest_test_results, make_plan, test_requirements
from .workflow import latest, recorded_after


def stop(result, *reasons):
    result.update(stop_reasons=list(reasons), message=" ".join(reasons), action_failed=True)


def intake_records(args, unit, result):
    if not unit["intake"]:
        raise ValueError("import は kind: import の変更に指定してください。")
    if not args.present and not args.confirm:
        if args.actor or args.evidence or args.at:
            raise ValueError("記録には --present または --confirm を指定してください。")
        return []
    if unit["phase"] == "完了":
        stop(result, "完了した変更の取り込み記録は固定されています。")
        return []
    if not args.actor or not args.evidence or (args.at and not args.confirm):
        raise ValueError("--actor と --evidence を指定してください。--at は --confirm で使います。")
    if args.confirm:
        missing = [row["path"] for row in unit["intake"] if not row["presented"]]
        if missing:
            stop(result, "現在の digest に一致する最新の候補提示がありません。import --present で提示してください。",
                 *missing)
            return []
    at = args.at or datetime.now().astimezone().isoformat()
    if args.confirm and recorded_at({"type": "intake_confirmation", "at": at}) > datetime.now().astimezone():
        raise ValueError("粒度確認日時は現在以前にしてください。")
    records = []
    for row in unit["intake"]:
        record = {"type": "intake_presentation", "source_map": row["path"], "digest": row["digest"],
                  "actor": args.actor, "evidence": args.evidence}
        if args.confirm:
            record.update(type="intake_confirmation", at=at)
        validate_record(record, {})
        records.append(record)
    return records


def withdraw(args, change, unit, result):
    if not args.request_id or not (args.actor or "").strip() or not (args.reason or "").strip():
        raise ValueError("--request-id と、空白でない --actor、--reason を指定してください。")
    if not unit.get("can_withdraw"):
        stop(result, "取り下げには提示済みの変更が必要です。")
        return
    records = change["records"]
    shown = latest(records, "presentation")
    record = {"type": "withdrawal", "request_id": args.request_id, "revision": shown["revision"],
              "actor": args.actor, "reason": args.reason, "at": args.at or datetime.now().astimezone().isoformat(),
              "targets": {operation: sorted(ids) for operation, ids in change["targets"].items()}}
    record["withdrawal_digest"] = withdrawal_digest(change["id"], records, record)
    validate_record(record, {})
    check_withdrawal(change["id"], records, record)
    return record


def approve(project, args, change, unit, result):
    shown = unit.get("presentation")
    if not args.request_id or not args.actor:
        raise ValueError("確認した依頼IDを --request-id、承認者を --actor で指定してください。")
    if not unit.get("can_approve") or args.request_id != shown["request_id"]:
        if unit["guidance"].get("limits"):
            stop(result, *unit["stop_reasons"])
        else:
            stop(result, *unit["stop_reasons"], "現在の依頼IDを確認し、仕様レビュー後に request で新しい差分を提示してください。")
        return
    # 照合は仕様リビジョンの一致と、保存済み提示物の改変検査に限る。
    # 無関係なパック追加などリビジョンを変えない表示変更では再提示を求めない。
    try:
        check_presentation(project, change["id"], shown)
        delta = presented_delta(project, change["id"], shown)
    except (OSError, ValueError) as error:
        stop(result, f"{error} request で新しい差分を提示してください。")
        return
    record = {**shown, "type": "approval", "actor": args.actor,
              "at": args.at or datetime.now().astimezone().isoformat()}
    if recorded_at(record) > datetime.now().astimezone():
        raise ValueError("承認日時は現在以前にしてください。")
    result["delta"] = delta
    return record


def binding_moves(args):
    if not args.move:
        if args.actor or args.reason:
            raise ValueError("--actor と --reason は --move と一緒に指定してください。")
        return []
    if args.before or not args.actor or not args.reason:
        raise ValueError("束縛の移動は編集後に --move、--actor、--reason で指定してください。")
    moves = []
    for kind, ident, old_path, old_anchor, new_path, new_anchor in args.move:
        old = {"kind": kind, "id": ident, "path": old_path}
        if old_anchor != "-":
            old["anchor"] = old_anchor
        new = {"kind": kind, "id": ident, "path": new_path, "anchor": new_anchor}
        moves.append({"from": old, "to": new, "actor": args.actor, "reason": args.reason})
    return moves


def check(project, args, change, unit, result):
    moves = binding_moves(args)
    revision = unit["revision"]
    records = change["records"]
    boundary = latest(records, "boundary")
    current = [r for r in records if r.get("revision") == revision]
    impl = latest(current, "implementation")
    if (not boundary or boundary["revision"] != revision
            or not recorded_after(records, latest(records, "approval"), boundary)):
        boundary = None
    if args.before:
        if args.test:
            raise ValueError("--test は編集後に指定してください。")
        files = args.file or (boundary or {}).get("files", [])
        bindings, problems = read_bindings(project.root, files)
        result.update(files=files, bindings=bindings, items=context(project, change, bindings),
                      preserved_behaviors=list(change.get("preserved_behaviors") or []))
        if problems:
            stop(result, *problems)
        elif args.author:
            if not files:
                raise ValueError("編集範囲を --file で指定してください。")
            return {"type": "boundary", "revision": revision, "files": files,
                    "author": args.author, "bindings": bindings}
        else:
            result["message"] = "編集前に確認する項目と決定を表示しました。"
        return
    if args.author:
        raise ValueError("--author は編集前に指定してください。")
    if not boundary:
        stop(result, "check --before で編集範囲と実装者を記録してください。")
        return
    files = boundary["files"]
    outside = sorted(set(args.file or []) - set(files))
    if outside:
        stop(result, "境界違反（" + "、".join(outside) + "）編集前に指定した範囲外です。")
        return
    tests = set(args.test or [])
    tests.update(key for key in project.scope(change) if project.kinds.get(key) == "TEST")
    if not args.test and impl:
        tests.update(impl["tests"])
    plan = latest(current, "test_plan")
    _, _, required, _ = test_requirements(project, change, tests, plan)
    bindings, problems = binding_problems(project, change, boundary, files, required, moves=moves)
    for key in sorted(tests):
        if project.kinds.get(key) != "TEST":
            problems.append(f"検証対象の TEST {key} がありません。")
    for name in files:
        if not (project.root / name).is_file():
            problems.append(f"実装ファイル {name} がありません。")
    if not tests:
        problems.append("検証対象の TEST を --test で指定してください。")
    result.update(files=files, bindings=bindings, items=context(project, change, bindings),
                  preserved_behaviors=list(change.get("preserved_behaviors") or []))
    if problems:
        stop(result, *problems)
        return
    record = {"type": "implementation", "revision": revision, "files": files, "bindings": bindings,
              "tests": sorted(tests), "semantic_targets": unit["semantic_targets"]}
    if moves:
        record["moves"] = moves
    return record


def test_plan(project, args, change, unit):
    if any((args.target, args.result, args.acceptance, args.revision, args.implementation)) or args.input is not None:
        raise ValueError("対応付けと実行結果は別々に記録してください。"
                         "--plan では --revision と --implementation を外し、実行結果の記録時に指定してください。")
    if not args.actor or not args.evidence:
        raise ValueError("網羅性と除外理由の確認者を --actor、根拠を --evidence で指定してください。")
    inputs = unit["test_inputs"]
    targets = unit["test_targets"]
    additional = set(latest(change["records"], "implementation")["tests"]) - set(targets)
    regression = set(args.regression or []) | additional
    excluded = {}
    for entry in args.exclude or []:
        key, sep, reason = entry.partition("=")
        if not sep or not reason.strip() or key in excluded:
            raise ValueError("除外は --exclude TEST-ID=理由 の形式で1件ずつ指定してください。")
        excluded[key] = reason
    if set(targets) & regression or regression & excluded.keys() or set(targets) & excluded.keys():
        raise ValueError("対象、回帰、除外に同じ TEST を重複して指定できません。")
    outside = regression - inputs.keys()
    if outside:
        unknown = sorted(key for key in outside if project.kinds.get(key) != "TEST")
        if unknown:
            raise ValueError("回帰に指定した TEST がありません。ID を確認してください。" + "、".join(unknown))
        # 候補が増えると旧計画が無効になる。初回の境界にない Verifies の維持に必要な回帰だけを再指定する。
        # 旧計画がすでに無効だと unit["tests"] から旧回帰が外れるため、最新計画の回帰も維持対象に含める。
        initial = initial_bindings(change["records"], unit["revision"])
        bound = {b["id"] for b in unit["bindings"]
                 if b["kind"] == "Verifies" and binding_key(b) not in initial}
        plan = latest([r for r in change["records"] if r.get("revision") == unit["revision"]], "test_plan")
        planned = set(plan["regression"]) if plan else set()
        retained = (bound & (set(unit["tests"]) | planned)) - set(targets) - additional
        options = " ".join(f"--test {key}" for key in sorted(additional | outside | retained))
        notice = ""
        if retained:
            notice = (f"候補の追加で旧計画が無効になるため、Verifies を維持する回帰 TEST "
                      f"{'、'.join(sorted(retained))} も再指定します。再指定した TEST は実装上の必須 TEST になります。\n")
        raise ValueError(
            f"候補外の回帰 TEST は {'、'.join(sorted(outside))} です。\n"
            "自動テストを追加する場合は、その code_ref を編集境界に含め、"
            "code_ref のファイルに Verifies: <TEST-ID> が必要です。\n"
            "code_ref が編集境界の外にある場合は、先に "
            f"check {change['id']} --before --author <実装者> --file <既存の全ファイル> "
            "--file <code_ref> で境界を再記録してください。\n"
            f"check {change['id']} --after {options} で検証対象に追加してください。\n"
            f"{notice}"
            f"追加後に record-test {change['id']} --plan を再実行し、全候補を対象、回帰、除外に対応付けてください。"
        )
    if set(inputs) != set(targets) | regression | excluded.keys():
        raise ValueError("全候補を対象、回帰、除外に対応付けてください。候補 " + "、".join(inputs))
    return make_plan(change["id"], unit["revision"], targets, inputs, regression, excluded,
                     args.actor, args.evidence)


def semantic_material(project, change, unit):
    conditions = project.spec_rules(project.scope(change))
    if not conditions:
        conditions[change["id"]] = {"proposal": change["proposal"]}
    for index, behavior in enumerate(change.get("preserved_behaviors") or [], 1):
        conditions[f"{change['id']}/preserved-{index}"] = {"preserved_behavior": behavior}
    current = [r for r in change["records"] if r.get("revision") == unit["revision"]
               and r.get("implementation") == unit["implementation_version"]]
    tests = latest_test_results(current, unit["test_inputs"])
    items = context(project, change, unit["bindings"])
    items.update({key: project.nodes[key] for key in unit["tests"]})
    return {"conditions": conditions, "items": items, "revision": unit["revision"],
            "implementation": unit["implementation_version"], "files": unit["implementation_files"],
            "bindings": unit["bindings"], "test_plan_version": unit.get("test_plan_version"),
            "tests": [r for key, r in tests.items() if key in unit["tests"]],
            "implementation_review": latest(current, "implementation_review"),
            "author": unit["boundary"]["author"]}


def action(project, args, unit, units, result):
    change = project.changes[args.id]
    if args.command == "withdraw":
        return withdraw(args, change, unit, result)
    if args.command == "request":
        if not unit.get("can_request"):
            stop(result, *unit["stop_reasons"] or ["現在の工程では承認依頼を作成できません。"])
            return
        record, delta = present(project, change, unit["revision"], units, args.reuse)
        result["delta"] = delta
        return record
    if args.command == "approve":
        return approve(project, args, change, unit, result)
    if not unit.get("can_implement"):
        stop(result, *unit["stop_reasons"] or ["現在の工程では実装を進められません。"])
        return
    if args.command == "check":
        return check(project, args, change, unit, result)
    if unit["phase"] != "検証":
        stop(result, *unit["stop_reasons"])
        return
    if args.command == "record-test":
        if args.plan:
            return test_plan(project, args, change, unit)
        if args.regression or args.exclude:
            raise ValueError("回帰と除外は --plan で指定してください。")
    partial_reason = getattr(args, "partial_reason", None)
    if args.command == "semantic":
        if not any((args.target, args.actor, args.result, args.evidence, args.revision, args.implementation,
                    partial_reason)):
            result["message"] = "意味的チェックの判定対象と証拠を表示しました。"
            return
    if not all((args.target, args.actor, args.result, args.evidence, args.revision, args.implementation)):
        raise ValueError("--target、--actor、--result、--evidence、--revision、--implementation を指定してください。")
    if args.command == "semantic" and args.result == "partial" and not partial_reason:
        raise ValueError("partial には理由の種類 --partial-reason を指定してください。"
                         "evidence_gap（証拠不足）、implementation_gap（実装未達）、"
                         "rejudgeable（再判定可能）のいずれかです。")
    if args.command == "semantic" and args.result != "partial" and partial_reason:
        raise ValueError("--partial-reason は partial のときだけ指定してください。")
    if args.revision != unit["revision"] or args.implementation != unit["implementation_version"]:
        stop(result, "仕様または実装の版が変わりました。現在の版を確認してください。")
        return
    record = {"type": "semantic", "revision": args.revision, "implementation": args.implementation,
              "target": args.target, "actor": args.actor, "result": args.result, "evidence": args.evidence}
    if args.command == "record-test":
        if not unit.get("test_plan_version") or args.target not in unit["tests"]:
            stop(result, "現在の対応付けと実行対象の TEST を確認してください。")
            return
        if not args.acceptance:
            raise ValueError("受入判定を --acceptance で指定してください。")
        if not args.input:
            raise ValueError("実行時に確認した TEST の入力版を --input で指定してください。")
        if args.input != unit["test_inputs"][args.target]:
            stop(result, f"{args.target} の入力版が変わりました。現在の入力でテストを再実行してください。")
            return
        record.update(type="test", acceptance=args.acceptance, input=args.input)
    elif args.target not in unit["semantic_targets"]:
        raise ValueError("現在の受入条件を --target で指定してください。")
    elif args.actor.strip() == unit["boundary"]["author"].strip():
        stop(result, f"{args.target} には実装者と別の判定者が必要です。")
        return
    if args.command == "semantic" and partial_reason:
        record["partial_reason"] = partial_reason
    return record
