"""テストの対応付けと個別の実行入力を別々に固定する。"""

from .revision import digest, specification


def test_inputs(project, change, tests):
    scope = project.scope(change)
    targets = {key for key in scope if project.kinds.get(key) == "TEST"}
    candidates = {key for key in project.candidates(change) if project.kinds.get(key) == "TEST"}
    candidates.update(tests)
    inputs = {}
    for key in sorted(targets | candidates):
        test = {"targets": {"add": [key], "update": [], "delete": []}, "references": [], "base_revision": "empty"}
        inputs[key] = specification(project, test)
    return sorted(targets), inputs


def plan_version(ident, plan):
    return digest({"id": ident, **{key: value for key, value in plan.items() if key != "version"}})


def make_plan(ident, revision, targets, inputs, regression, excluded, actor, evidence):
    plan = {"type": "test_plan", "revision": revision, "targets": targets, "inputs": inputs,
            "regression": sorted(regression), "excluded": excluded, "actor": actor, "evidence": evidence}
    plan["version"] = plan_version(ident, plan)
    return plan


def plan_problem(ident, plan, tests, targets=None, inputs=None):
    if not plan:
        return "テストの対応付けがありません。record-test --plan で網羅性と除外理由を確認してください。"
    if plan["version"] != plan_version(ident, plan):
        return "テストの対応付けの版が一致しません。"
    if (targets is not None and (plan["targets"] != targets or plan["inputs"] != inputs)
            or not set(tests) <= set(plan["targets"] + plan["regression"])):
        changed = sorted(key for key in set(inputs or {}) | plan["inputs"].keys()
                         if (inputs or {}).get(key) != plan["inputs"].get(key))
        return "テストの対応付けが変わりました。網羅性と除外理由を再確認してください。" + "、".join(changed)


def test_requirements(project, change, tests, plan):
    """実装で指定したTESTと、有効な対応付けによる回帰TESTを区別する。"""
    targets, inputs = test_inputs(project, change, tests)
    problem = plan_problem(change["id"], plan, tests, targets, inputs)
    required = set(tests) | set(targets)
    if not problem:
        required.update(plan["regression"])
    return targets, inputs, required, problem


def latest_test_results(current, inputs):
    """仕様と実装の版で絞った履歴から、個別の入力版が一致する最新結果を選ぶ。"""
    return {r["target"]: r for r in current
            if r["type"] == "test" and r["input"] == inputs.get(r["target"])}
