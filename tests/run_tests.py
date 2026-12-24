#!/usr/bin/env python3
"""Tests for the yaml-spec skills. Run: python3 tests/run_tests.py"""
import atexit
import datetime
import hashlib
import json
import os
import pathlib
import re
import shutil
import subprocess
import sys
import tempfile

REPO = pathlib.Path(__file__).resolve().parents[1]
EXAMPLE = REPO / "examples" / "auth-sample"
SKILLS = REPO / "skills"
VAL = SKILLS / "tora-validate" / "scripts"
BLD = SKILLS / "tora-build" / "scripts"
INIT = SKILLS / "tora-project-init" / "scripts" / "init.py"
results: list = []

def run(*args):
    return subprocess.run([sys.executable, *map(str, args)], capture_output=True, text=True)

def check(name, ok, detail=""):
    results.append((name, ok, detail))
    print(("PASS" if ok else "FAIL"), name, detail)

tmp = pathlib.Path(tempfile.mkdtemp(dir=REPO / "tests"))
# Later sections recreate this directory after the first batch removes it.
atexit.register(shutil.rmtree, tmp, ignore_errors=True)
try:
    # 1. example validates clean
    r = run(VAL / "validate.py", EXAMPLE / "specs")
    check("example validate OK", r.returncode == 0 and "0 errors, 0 warnings" in r.stdout, r.stdout.strip().splitlines()[-1] if r.stdout else r.stderr[:200])
    # 2. broken link is detected
    ng = tmp / "ng"; shutil.copytree(EXAMPLE, ng, ignore=shutil.ignore_patterns("__pycache__"))
    p = ng / "specs/yaml/specifications/common/auth/SPEC-AUTH-002.yaml"
    p.write_text(p.read_text(encoding="utf-8").replace("TEST-AUTH-002", "TEST-AUTH-999"), encoding="utf-8")
    r = run(VAL / "validate.py", ng / "specs")
    check("broken link detected", r.returncode == 1 and "TEST-AUTH-999" in r.stdout)
    # 3. build is reproducible against the committed generated files
    cp = tmp / "cp"; shutil.copytree(EXAMPLE, cp, ignore=shutil.ignore_patterns("__pycache__"))
    r = run(BLD / "build.py", cp / "specs")
    same = r.returncode == 0 and "POST-BUILD CHECK: OK" in r.stdout
    if same:
        _gen_e = EXAMPLE / "specs" / "markdown"
        _gen_c = cp / "specs" / "markdown"
        _set_e = {f.relative_to(_gen_e) for f in _gen_e.rglob("*") if f.is_file()}
        _set_c = {f.relative_to(_gen_c) for f in _gen_c.rglob("*") if f.is_file()}
        if _set_e != _set_c:
            same = False; print("  file set diff:", sorted(_set_e ^ _set_c))
        for f in sorted(_gen_e.rglob("*")):
            if f.is_file() and (_gen_c / f.relative_to(_gen_e)).read_bytes() != f.read_bytes():
                same = False; print("  diff:", f.relative_to(EXAMPLE))
    check("build reproducible", same)
    # 4. impact lists transitive downstream tests
    r = run(VAL / "impact.py", EXAMPLE / "specs", "REQ-AUTH-002")
    check("impact REQ-AUTH-002", r.returncode == 0 and "TEST-AUTH-002" in r.stdout and "SPEC-AUTH-002" in r.stdout)
    # 5. init creates a project that validates empty, and is idempotent
    proj = tmp / "proj"
    r1 = run(INIT, proj, "--name", "demo")
    v = run(proj / "specs/yaml/tools/validate.py", proj / "specs") if (proj / "specs/yaml/tools/validate.py").exists() else None
    r2 = run(INIT, proj, "--name", "demo")
    check("init + empty validate + idempotent",
          r1.returncode == 0 and v is not None and v.returncode == 0 and "items: 0" in v.stdout
          and r2.returncode == 0 and "skipped" in r2.stdout,
          (v.stdout.strip().splitlines()[-1] if v and v.stdout else ""))
    # 7. schemas for the other five types reject a missing type-specific required field
    cases = [
        ("specs/yaml/specifications/frontend/auth/SCR-AUTH-001.yaml", "fields:", "xfields:"),
        ("specs/yaml/interfaces/IF-AUTH-001.yaml", "method:", "xmethod:"),
        ("specs/yaml/data/logical/DATA-USER-001.yaml", "fields:", "xfields:"),
        ("specs/yaml/nonfunctional/NFR-AUTH-001.yaml", "metrics:", "xmetrics:"),
        ("specs/yaml/decisions/DEC-0001.yaml", "\ndecision: ", "\nxdecision: "),
    ]
    all_ok = True
    for i, (rel, old, new) in enumerate(cases):
        c = tmp / f"schema{i}"; shutil.copytree(EXAMPLE, c, ignore=shutil.ignore_patterns("__pycache__"))
        f = c / rel
        txt = f.read_text(encoding="utf-8")
        if old not in txt:
            all_ok = False; print("  case setup failed:", rel); continue
        f.write_text(txt.replace(old, new, 1), encoding="utf-8")
        r = run(VAL / "validate.py", c / "specs")
        if not (r.returncode == 1 and "schema" in r.stdout):
            all_ok = False; print("  schema case not detected:", rel, r.stdout[-200:])
    check("schemas for other 5 types reject missing fields", all_ok)
    # 8. duplicate YAML keys are rejected
    c = tmp / "dup"; shutil.copytree(EXAMPLE, c, ignore=shutil.ignore_patterns("__pycache__"))
    f = c / "specs/yaml/requirements/auth/REQ-AUTH-001.yaml"
    f.write_text(f.read_text(encoding="utf-8") + "\ntitle: duplicate title\n", encoding="utf-8")
    r = run(VAL / "validate.py", c / "specs")
    check("duplicate key detected", r.returncode == 1 and "duplicate key" in r.stdout, r.stdout.strip().splitlines()[-2] if r.stdout else "")
    # 9. build gate: invalid specs abort the build and leave generated files untouched
    c = tmp / "gate"; shutil.copytree(EXAMPLE, c, ignore=shutil.ignore_patterns("__pycache__"))
    before: dict = {f.relative_to(c): f.read_bytes() for f in (c / "specs" / "markdown").rglob("*") if f.is_file()}
    f = c / "specs/yaml/specifications/common/auth/SPEC-AUTH-002.yaml"
    f.write_text(f.read_text(encoding="utf-8").replace("TEST-AUTH-002", "TEST-AUTH-999"), encoding="utf-8")
    r = run(BLD / "build.py", c / "specs")
    after: dict = {f.relative_to(c): f.read_bytes() for f in (c / "specs" / "markdown").rglob("*") if f.is_file()}
    check("build gate aborts on invalid specs", r.returncode == 1 and "BUILD ABORTED" in r.stdout and before == after)
    r = run(BLD / "build.py", c / "specs", "--no-validate")
    check("build --no-validate bypass is explicit", r.returncode == 0 and "validation SKIPPED" in r.stdout)
    # 10. tora-author finish_check passes on the example and fails on a broken copy
    FINISH = SKILLS / "tora-author" / "scripts" / "finish_check.py"
    c = tmp / "finishok"; shutil.copytree(EXAMPLE, c, ignore=shutil.ignore_patterns("__pycache__"))
    r = run(FINISH, c / "specs")
    ok1 = r.returncode == 0 and "AUTHOR CHECK: OK" in r.stdout and "generated docs rebuilt" in r.stdout
    c = tmp / "finish"; shutil.copytree(EXAMPLE, c, ignore=shutil.ignore_patterns("__pycache__"))
    f = c / "specs/yaml/data/logical/DATA-USER-001.yaml"
    f.write_text(f.read_text(encoding="utf-8").replace("fields:", "xfields:"), encoding="utf-8")
    r = run(FINISH, c / "specs")
    ok2 = r.returncode == 1 and "AUTHOR CHECK: NG" in r.stdout
    r = run(FINISH, EXAMPLE / "specs", "--no-build")
    ok3 = r.returncode == 0 and "build skipped by --no-build" in r.stdout
    check("author finish_check --no-build skips build", ok3)
    check("author finish_check OK/NG", ok1 and ok2)
    # 11. post-build check: OK standalone, NG when a generated item file is removed
    r = run(VAL / "check_generated.py", EXAMPLE / "specs")
    ok1 = r.returncode == 0 and "POST-BUILD CHECK: OK" in r.stdout
    c = tmp / "postcheck"; shutil.copytree(EXAMPLE, c, ignore=shutil.ignore_patterns("__pycache__"))
    (c / "specs/markdown/specifications/common/auth/SPEC-AUTH-001.md").unlink()
    r = run(VAL / "check_generated.py", c / "specs")
    ok2 = r.returncode == 1 and "POST-BUILD CHECK: NG" in r.stdout
    check("post-build check OK/NG", ok1 and ok2)
    # 12. impl_check: fixture OK, missing reference NG, unapproved item BLOCKED
    IMPL = SKILLS / "tora-implement" / "scripts" / "impl_check.py"
    ROUTER = SKILLS / "tora-router" / "scripts"
    r = run(IMPL, EXAMPLE / "specs", EXAMPLE / "impl")
    ok1 = r.returncode == 0 and "IMPL CHECK: OK" in r.stdout
    c = tmp / "implmiss"; shutil.copytree(EXAMPLE, c, ignore=shutil.ignore_patterns("__pycache__"))
    f = c / "impl/src/auth/login.py"
    f.write_text(f.read_text(encoding="utf-8").replace("DDES-AUTH-001", "DDES-AUTH-XXX"), encoding="utf-8")
    r = run(IMPL, c / "specs", c / "impl")
    ok2 = r.returncode == 1 and "MISSING" in r.stdout and "IMPL CHECK: NG" in r.stdout
    c = tmp / "implblock"; shutil.copytree(EXAMPLE, c, ignore=shutil.ignore_patterns("__pycache__"))
    f = c / "specs/yaml/specifications/common/auth/SPEC-AUTH-001.yaml"
    f.write_text(f.read_text(encoding="utf-8").replace("status: approved", "status: draft"), encoding="utf-8")
    r = run(IMPL, c / "specs", c / "impl")
    ok3 = r.returncode == 1 and "BLOCKED" in r.stdout
    check("impl_check OK/missing/blocked", ok1 and ok2 and ok3)
    # 13. project-defined components are validated; the output does not depend on the profile
    c = tmp / "generic"; shutil.copytree(EXAMPLE, c, ignore=shutil.ignore_patterns("__pycache__"))
    pj = c / "specs/yaml/_project/project.yaml"
    pj.write_text(pj.read_text(encoding="utf-8").replace("components: [common, frontend, backend]", "components: [common, batch]").replace("profile: web", "profile: generic"), encoding="utf-8")
    for f in (c / "specs").rglob("*.yaml"):
        if "_schemas" in f.parts or "_templates" in f.parts or f.name in ("project.yaml", "glossary.yaml"):
            continue
        txt = f.read_text(encoding="utf-8")
        txt = txt.replace("component: frontend", "component: batch").replace("component: backend", "component: batch")
        f.write_text(txt, encoding="utf-8")
    r = run(VAL / "validate.py", c / "specs")
    ok1 = r.returncode == 0
    r = run(BLD / "build.py", c / "specs")
    gen13 = c / "specs" / "markdown"
    ok2 = r.returncode == 0 and "POST-BUILD CHECK: OK" in r.stdout and (gen13 / "index.md").exists() \
        and (gen13 / "specifications" / "common" / "auth" / "SPEC-AUTH-001.md").exists() and not list(gen13.glob("01_*.md"))
    f = next((c / "specs").rglob("SPEC-AUTH-001.yaml"))
    f.write_text(f.read_text(encoding="utf-8").replace("component: common", "component: web"), encoding="utf-8")
    r = run(VAL / "validate.py", c / "specs")
    ok3 = r.returncode == 1 and "not defined in project.yaml" in r.stdout
    check("generic profile + project-defined components", ok1 and ok2 and ok3)
    # 14. plan lifecycle: create order, progress survives refresh, status cross-checks code
    PLAN = SKILLS / "tora-implement" / "scripts" / "plan.py"
    c = tmp / "plan"; shutil.copytree(EXAMPLE, c, ignore=shutil.ignore_patterns("__pycache__"))
    r = run(PLAN, "create", c / "specs", c / "impl", "auth", "--domain", "auth")
    plan_md = (c / "specs/yaml/_plans/auth.plan.md").read_text(encoding="utf-8") if (c / "specs/yaml/_plans/auth.plan.md").exists() else ""
    ok1 = r.returncode == 0 and plan_md.index("SPEC-AUTH-001") < plan_md.index("TEST-AUTH-001")
    run(PLAN, "mark", c / "specs", "auth", "SPEC-AUTH-001", "done", "--files", "src/auth/login.py", "--evidence", "pytest: all passed")
    r = run(PLAN, "create", c / "specs", c / "impl", "auth", "--domain", "auth")
    r2 = run(PLAN, "status", c / "specs", c / "impl", "auth")
    ok2 = "progress preserved for 1" in r.stdout and "done 1 / total 29" in r2.stdout and "NEXT: FLOW-AUTH-001" in r2.stdout
    empty = tmp / "emptycode"; empty.mkdir()
    r = run(PLAN, "status", c / "specs", empty, "auth")
    ok3 = r.returncode == 1 and "NEEDS ATTENTION" in r.stdout
    check("plan create/mark/refresh/status", ok1 and ok2 and ok3)
    # 15. open_questions block approval; vague wording warns but passes
    c = tmp / "oq"; shutil.copytree(EXAMPLE, c, ignore=shutil.ignore_patterns("__pycache__"))
    f = c / "specs/yaml/specifications/common/auth/SPEC-AUTH-002.yaml"
    f.write_text(f.read_text(encoding="utf-8") + "\nopen_questions:\n  - ロック時間は30分でよいか\n", encoding="utf-8")
    r = run(VAL / "validate.py", c / "specs")
    ok1 = r.returncode == 1 and "open question" in r.stdout
    f.write_text(f.read_text(encoding="utf-8").replace("status: approved", "status: draft"), encoding="utf-8")
    r = run(VAL / "validate.py", c / "specs")
    ok2 = r.returncode == 0 and "open question" in r.stdout
    f.write_text(f.read_text(encoding="utf-8").replace("アカウントロックの振る舞い", "アカウントロックの振る舞い（速やかに対応）"), encoding="utf-8")
    r = run(VAL / "validate.py", c / "specs")
    ok3 = r.returncode == 0 and "vague" in r.stdout
    check("open_questions gate + vague warning", ok1 and ok2 and ok3)
    # 16. router detect: example state and missing-specs routing
    r = run(ROUTER / "detect.py", EXAMPLE)
    ok1 = "specs present, items 29" in r.stdout and "approved 29" in r.stdout
    empty = tmp / "noproj"; empty.mkdir()
    r = run(ROUTER / "detect.py", empty)
    ok2 = "specs missing" in r.stdout and "tora-project-init" in r.stdout
    check("router detect", ok1 and ok2)
    # 17. change flows documented and referenced from router/author/implement
    cf = ROUTER.parent / "references/change-flows.md"
    ok1 = cf.exists() and all(w in cf.read_text(encoding="utf-8") for w in ("新規作成", "仕様変更", "機能追加", "バグ修正", "切り分け", "廃止", "承認", "導入", "定期点検", "緊急修正"))
    ok2 = "change-flows.md" in (ROUTER.parent / "SKILL.md").read_text(encoding="utf-8")
    ok3 = "change-flows" in (SKILLS / "tora-author/SKILL.md").read_text(encoding="utf-8")
    ok4 = "change-flows" in (SKILLS / "tora-implement/SKILL.md").read_text(encoding="utf-8")
    check("change flows documented and linked", ok1 and ok2 and ok3 and ok4)
    # 49. hand-back guidance: shared guide exists and every skill points at the next action
    def section(text, heading):
        i = text.find(heading)
        if i < 0:
            return ""
        rest = text[i + len(heading):]
        cut = len(rest)
        for j, line in enumerate(rest.splitlines(keepends=True)):
            if j > 0 and line.startswith("#"):
                cut = sum(len(x) for x in rest.splitlines(keepends=True)[:j])
                break
        return rest[:cut]
    hg = ROUTER.parent / "references/handback-guide.md"
    ok1 = hg.exists() and all(w in hg.read_text(encoding="utf-8") for w in ("結果と状態", "ユーザーに必要な判断", "次のアクション", "承認依頼"))
    hsecs = (("tora-router", "結果を集めて伝える"), ("tora-project-init", "### 4. 報告する"),
             ("tora-validate", "## 完了時の案内"), ("tora-build", "### 5. 報告する"),
             ("tora-implement", "### 6. 終了チェックと報告"))
    ok2 = all("次のアクション" in section((SKILLS / f"{name}/SKILL.md").read_text(encoding="utf-8"), head) for name, head in hsecs)
    atext = (SKILLS / "tora-author/SKILL.md").read_text(encoding="utf-8")
    ok3 = "handback-guide" in section(atext, "### 8. 承認を依頼する（必須）")
    ok4 = 0 <= atext.find("承認を依頼する") < atext.find("### 9. 報告する")
    ok5 = "次のアクション" in section(atext, "### 9. 報告する")
    check("hand-back guidance", ok1 and ok2 and ok3 and ok4 and ok5)
    # 18. single-folder layout: init puts everything under specs/
    proj2 = tmp / "onefolder"
    r = run(INIT, proj2, "--name", "demo")
    ok = (r.returncode == 0
          and (proj2 / "specs/yaml/tools/validate.py").exists()
          and (proj2 / "specs/yaml/tools/build.py").exists()
          and (proj2 / "specs/markdown").is_dir()
          and (proj2 / "specs/yaml/_plans").is_dir()
          and not (proj2 / "tools").exists()
          and not (proj2 / "generated").exists()
          and not (proj2 / "plans").exists())
    check("single-folder layout under specs/", ok)
    # 19. physical data + file interface: validate, schema enum, generated files
    c = tmp / "phys"; shutil.copytree(EXAMPLE, c, ignore=shutil.ignore_patterns("__pycache__"))
    phys_dir = c / "specs/yaml/data/physical"; phys_dir.mkdir(parents=True, exist_ok=True)
    (phys_dir / "PDATA-USER-001.yaml").write_text(
        "id: PDATA-USER-001\ntype: data\ntitle: usersテーブル（物理）\ndomain: auth\ncomponent: backend\n"
        "status: draft\nversion: 0.1\nowner: test\ncreated: 2026-11-20\nupdated: 2026-11-20\ntags: []\n"
        "links:\n  upstream: [DATA-USER-001]\n  downstream: []\ndescription: usersテーブルの物理定義\n"
        "rationale: 論理データを物理化するため\nlayer: physical\ntable: users\nengine: PostgreSQL\n"
        "fields:\n  - { name: id, column: id, physical_type: bigint, primary_key: true, required: true }\n"
        "indexes:\n  - { name: idx_users_email, columns: [email], unique: true }\nretention: 退会後1年\n",
        encoding="utf-8")
    lf = c / "specs/yaml/data/logical/DATA-USER-001.yaml"
    lf.write_text(lf.read_text(encoding="utf-8").replace("downstream: [DES-AUTH-001]", "downstream: [DES-AUTH-001, PDATA-USER-001]"), encoding="utf-8")
    (c / "specs/yaml/interfaces/IF-AUTH-002.yaml").write_text(
        "id: IF-AUTH-002\ntype: interface\ntitle: ユーザー連携ファイル\ndomain: auth\ncomponent: common\n"
        "status: draft\nversion: 0.1\nowner: test\ncreated: 2026-11-20\nupdated: 2026-11-20\ntags: []\n"
        "links:\n  upstream: []\n  downstream: []\ndescription: 日次で出力する連携ファイル\n"
        "rationale: 外部システムとの契約のため\nkind: file\ndirection: output\nformat: csv\nencoding: UTF-8\n"
        "delimiter: \",\"\nline_ending: LF\nheader: true\ntrailer: false\n"
        "file_name_pattern: users_YYYYMMDD.csv\nlocation: SFTP /outgoing\ntiming: 日次バッチ後\n"
        "records:\n  - { name: id, position: 1, length: 10, type: string, required: true }\n",
        encoding="utf-8")
    r = run(VAL / "validate.py", c / "specs")
    ok1 = r.returncode == 0
    r = run(BLD / "build.py", c / "specs")
    gen19 = c / "specs/markdown"
    ok2 = r.returncode == 0 and (gen19 / "data/physical/PDATA-USER-001.md").exists() and (gen19 / "interfaces/IF-AUTH-002.md").exists()
    bad = phys_dir / "PDATA-USER-001.yaml"
    bad.write_text(bad.read_text(encoding="utf-8").replace("layer: physical", "layer: bogus"), encoding="utf-8")
    r = run(VAL / "validate.py", c / "specs")
    ok3 = r.returncode == 1
    check("physical data + file interface", ok1 and ok2 and ok3)
    # 20. approval record: approved without record fails; stale record on draft warns
    c = tmp / "appr"; shutil.copytree(EXAMPLE, c, ignore=shutil.ignore_patterns("__pycache__"))
    f = c / "specs/yaml/requirements/auth/REQ-AUTH-001.yaml"
    f.write_text(f.read_text(encoding="utf-8").replace("approved_by: sample-reviewer\n", ""), encoding="utf-8")
    r = run(VAL / "validate.py", c / "specs")
    ok1 = r.returncode == 1 and "approval record" in r.stdout
    f.write_text(f.read_text(encoding="utf-8").replace("approved_by:", "approved_by:").replace("status: approved", "status: draft"), encoding="utf-8")
    r = run(VAL / "validate.py", c / "specs")
    ok2 = r.returncode == 0 and "approval record" in r.stdout
    check("approval record gate", ok1 and ok2)
    # 21. permission type + params registry: schema, reference checks, placement
    c = tmp / "perm"; shutil.copytree(EXAMPLE, c, ignore=shutil.ignore_patterns("__pycache__"))
    r = run(BLD / "build.py", c / "specs")
    gen21 = c / "specs/markdown"
    params21 = (gen21 / "_project/params.md").read_text(encoding="utf-8") if (gen21 / "_project/params.md").exists() else ""
    ok1 = r.returncode == 0 and (gen21 / "permissions/auth/PERM-AUTH-001.md").exists() and params21.startswith("# 共通パラメータ\n") and "auth.lock_minutes" in params21
    pf = c / "specs/yaml/permissions/auth/PERM-AUTH-001.yaml"
    pf.write_text(pf.read_text(encoding="utf-8").replace("matrix:", "xmatrix:"), encoding="utf-8")
    r = run(VAL / "validate.py", c / "specs")
    ok2 = r.returncode == 1 and "schema" in r.stdout
    s2 = c / "specs/yaml/specifications/common/auth/SPEC-AUTH-002.yaml"
    s2.write_text(s2.read_text(encoding="utf-8").replace("auth.lock_minutes", "auth.unknown_param"), encoding="utf-8")
    r = run(VAL / "validate.py", c / "specs")
    ok3 = r.returncode == 1 and "unknown parameter" in r.stdout
    check("permission type + params registry", ok1 and ok2 and ok3)
    # 22. state type + job type + errors registry
    c = tmp / "statejob"; shutil.copytree(EXAMPLE, c, ignore=shutil.ignore_patterns("__pycache__"))
    r = run(BLD / "build.py", c / "specs")
    gen22 = c / "specs/markdown"
    errors22 = (gen22 / "_project/errors.md").read_text(encoding="utf-8") if (gen22 / "_project/errors.md").exists() else ""
    ok1 = r.returncode == 0 and (gen22 / "states/auth/STATE-AUTH-001.md").exists() and errors22.startswith("# エラーコード一覧\n") and (gen22 / "jobs/auth/JOB-AUTH-001.md").exists()
    sf = c / "specs/yaml/states/auth/STATE-AUTH-001.yaml"
    sf.write_text(sf.read_text(encoding="utf-8").replace("to: 通常, trigger: 管理者", "to: 存在しない状態, trigger: 管理者"), encoding="utf-8")
    r = run(VAL / "validate.py", c / "specs")
    ok2 = r.returncode == 1 and "not in states" in r.stdout
    s1 = c / "specs/yaml/specifications/common/auth/SPEC-AUTH-001.yaml"
    s1.write_text(s1.read_text(encoding="utf-8").replace("E-AUTH-002", "E-AUTH-999"), encoding="utf-8")
    r = run(VAL / "validate.py", c / "specs")
    ok3 = r.returncode == 1 and "unknown code" in r.stdout
    jf = c / "specs/yaml/jobs/auth/JOB-AUTH-001.yaml"
    jf.write_text(jf.read_text(encoding="utf-8").replace("schedule:", "xschedule:"), encoding="utf-8")
    r = run(VAL / "validate.py", c / "specs")
    ok4 = r.returncode == 1 and "schema" in r.stdout
    proj = tmp / "init3"; run(INIT, proj)
    ok5 = (proj / "specs/yaml/_project/errors.yaml").exists() and not (proj / "specs/yaml/states").exists() and not (proj / "specs/yaml/jobs").exists()
    check("state + job types and errors registry", ok1 and ok2 and ok3 and ok4 and ok5)
    # 23. log registry: reference checks and the _project table
    c = tmp / "logs"; shutil.copytree(EXAMPLE, c, ignore=shutil.ignore_patterns("__pycache__"))
    r = run(BLD / "build.py", c / "specs")
    logs23p = c / "specs/markdown/_project/logs.md"
    logs23 = logs23p.read_text(encoding="utf-8") if logs23p.exists() else ""
    ok1 = r.returncode == 0 and logs23.startswith("# ログ一覧\n") and "auth.login_success" in logs23
    s1 = c / "specs/yaml/specifications/common/auth/SPEC-AUTH-001.yaml"
    s1.write_text(s1.read_text(encoding="utf-8").replace("auth.login_success", "auth.unknown_event"), encoding="utf-8")
    r = run(VAL / "validate.py", c / "specs")
    ok2 = r.returncode == 1 and "unknown event" in r.stdout
    proj = tmp / "init4"; run(INIT, proj)
    ok3 = (proj / "specs/yaml/_project/logs.yaml").exists()
    check("log registry", ok1 and ok2 and ok3)
    # 24. design tech_stack field: rendered and schema-checked
    c = tmp / "stack"; shutil.copytree(EXAMPLE, c, ignore=shutil.ignore_patterns("__pycache__"))
    r = run(BLD / "build.py", c / "specs")
    des24p = c / "specs/markdown/designs/backend/DES-AUTH-001.md"
    des24 = des24p.read_text(encoding="utf-8") if des24p.exists() else ""
    ok1 = r.returncode == 0 and "技術スタック" in des24 and "PostgreSQL" in des24
    df = c / "specs/yaml/designs/backend/DES-AUTH-001.yaml"
    txt = df.read_text(encoding="utf-8")
    block = "tech_stack:\n  - { name: Python, category: 言語, version: '3.12' }\n  - { name: PostgreSQL, category: データベース, version: '15' }"
    df.write_text(txt.replace(block, "tech_stack: notalist"), encoding="utf-8")
    r = run(VAL / "validate.py", c / "specs")
    ok2 = r.returncode == 1 and "schema" in r.stdout
    check("design tech_stack field", ok1 and ok2)
    # 27. design layout fields: directories/layers/classes render and validate
    c = tmp / "layout"; shutil.copytree(EXAMPLE, c, ignore=shutil.ignore_patterns("__pycache__"))
    r = run(BLD / "build.py", c / "specs")
    ddes27p = c / "specs/markdown/designs/backend/DDES-AUTH-001.md"
    ddes27 = ddes27p.read_text(encoding="utf-8") if ddes27p.exists() else ""
    des27p = c / "specs/markdown/designs/backend/DES-AUTH-001.md"
    des27 = des27p.read_text(encoding="utf-8") if des27p.exists() else ""
    ok1 = r.returncode == 0 and "フォルダ構成" in des27 and "クラス構成" in ddes27 and "AuthService" in ddes27
    df = c / "specs/yaml/designs/backend/DDES-AUTH-001.yaml"
    _blk = "classes:\n  - { name: AuthService, responsibility: ログイン処理とロック判定, location: src/auth/login.py }\n  - { name: UnlockJob, responsibility: 期限切れロックの自動解除, location: src/auth/unlock_job.py }"
    df.write_text(df.read_text(encoding="utf-8").replace(_blk, "classes: notalist"), encoding="utf-8")
    r = run(VAL / "validate.py", c / "specs")
    ok2 = r.returncode == 1 and "schema" in r.stdout
    check("design layout fields", ok1 and ok2)
    # 28. policy type: standing rules with approval
    c = tmp / "policy"; shutil.copytree(EXAMPLE, c, ignore=shutil.ignore_patterns("__pycache__"))
    r = run(BLD / "build.py", c / "specs")
    pol28p = c / "specs/markdown/policies/POL-0001.md"
    ok1 = r.returncode == 0 and pol28p.exists() and "id: POL-0001" in pol28p.read_text(encoding="utf-8")
    pf = c / "specs/yaml/policies/POL-0001.yaml"
    _blk = pf.read_text(encoding="utf-8")
    pf.write_text(_blk.replace("policy: |", "xpolicy: |"), encoding="utf-8")
    r = run(VAL / "validate.py", c / "specs")
    ok2 = r.returncode == 1 and "schema" in r.stdout
    check("policy type", ok1 and ok2)
    # 50. evidence records: semantic-check locations use the fixed notation and are verified
    EVDIR = SKILLS / "tora-implement" / "scripts"
    evrep = (EXAMPLE / "specs/yaml/_plans/archive/auth-semantic-check.md").read_text(encoding="utf-8")
    ok1 = "根拠箇所" in evrep and "src/auth/login.py: login()" in evrep and "src/auth/unlock_job.py: run_unlock_job()" in evrep
    _ev50 = tmp / "evidence-sample"; shutil.copytree(EXAMPLE, _ev50, ignore=shutil.ignore_patterns("__pycache__"))
    # the sample report is archived (#640); the check reads the
    # current round in _plans/ itself, so bring it back for the check
    shutil.move(_ev50 / "specs/yaml/_plans/archive/auth-semantic-check.md",
                _ev50 / "specs/yaml/_plans/auth-semantic-check.md")
    r = run(EVDIR / "evidence_check.py", _ev50 / "specs", _ev50 / "impl")
    ok2 = r.returncode == 0 and "EVIDENCE CHECK: OK" in r.stdout and "conditions: 5" in r.stdout and "locations checked: 6" in r.stdout
    c = tmp / "evidence"; shutil.copytree(_ev50, c, ignore=shutil.ignore_patterns("__pycache__"))
    lf = c / "impl/src/auth/login.py"
    lforig = lf.read_text(encoding="utf-8")
    lf.write_text(lforig.replace("def login", "def sign_in"), encoding="utf-8")
    r = run(EVDIR / "evidence_check.py", c / "specs", c / "impl")
    ok3 = r.returncode == 1 and "EVIDENCE CHECK: NG" in r.stdout
    lf.write_text(lforig, encoding="utf-8")
    (c / "specs/yaml/_plans/fixture-semantic-check.md").write_text(
        "# 意味的チェック: fixture\n\n| 条件 | 判定 | 根拠箇所 | 備考 |\n|---|---|---|---|\n| C1 | 充足 | （なし） | 根拠なし |\n", encoding="utf-8")
    (c / "specs/yaml/_plans/fixture2-semantic-check.md").write_text(
        "# 意味的チェック: fixture2\n\n"
        "| 条件 | 判定 | 根拠箇所 | 備考 |\n|---|---|---|---|\n| C2 | 充足 |\n\n"
        "| 条件 | 判定 | 根拠 | 備考 |\n|---|---|---|---|\n| C3 | 充足 | どこか | |\n\n"
        "| 条件 | 判定 | 根拠箇所 | 備考 |\n|---|---|---|---|\n"
        "| C4 | 部分的 | src/auth/login.py: password() | 引数名だけ |\n"
        "| C5 | 部分的 | src/auth/login.py:login() | 空白なし |\n"
        "| C6 | 部分的 | ../outside.py: f() | 範囲外 |\n"
        "| C7 | 充足 | src/auth/login.py: login() |\n"
        "| C8 | 部分的 | src/auth/login.py: Missing.login() | 修飾名違い |\n", encoding="utf-8")
    (c / "specs/yaml/_plans/fixture3-semantic-check.md").write_text(
        "# 意味的チェック: fixture3\n\n"
        "  | 条件 | 判定 | 根拠 | 備考 |\n  |---|---|---|---|\n  | C9 | 充足 | どこか | |\n\n"
        "| 条件数 | 判定内訳 |\n|---|---|\n| 5 | 充足 5 |\n", encoding="utf-8")
    (c / "impl/src/auth/stringy.py").write_text('S = """\ndef phantom():\n    pass\n"""\n', encoding="utf-8")
    (c / "impl/src/auth/cond.py").write_text("if True:\n    def conditional_fn():\n        return 1\n", encoding="utf-8")
    (c / "impl/src/auth/methods.py").write_text("class Auth:\n    def method_only(self):\n        return 1\n", encoding="utf-8")
    (c / "specs/yaml/_plans/fixture4-semantic-check.md").write_text(
        "# 意味的チェック: fixture4\n\n| 条件 | 判定 | 根拠箇所 | 備考 |\n|---|---|---|---|\n"
        "| C10 | 部分的 | src/auth/login.py: login();src/auth/unlock_job.py: run_unlock_job() | 区切りの空白なし |\n"
        "| C11 | 部分的 | src/auth/stringy.py: phantom() | 文字列内のdef |\n"
        "| C12 | 部分的 | src/auth/login.py: login() ||\n"
        "| C13 | 部分的 | src/auth/login.py: login() | 備考 ||\n"
        "| C14 | 部分的 | src/auth/methods.py: method_only() | メソッドを裸名で |\n"
        "| C15 | 部分的 | src/auth/methods.py: Auth.method_only() | 修飾名 |\n"
        "| C16 | 部分的 | src/auth/cond.py: conditional_fn() | 条件分岐内 |\n"
        "| C18 | 部分的 | src/auth/login.py: login() | A\\|B |\n"
        "| C19 | 部分的 | src/auth/exc.py: fallback_fn() | except節内 |\n"
        "| C20 | 部分的 | src/auth/bom.py: bom_fn() | BOM付き |\n"
        "| C21 | 部分的 | src/auth/\x00x.py: f() | NULパス |\n"
        "| C23 | 部分的 | src/auth/../auth/login.py: login() | ドットドット |\n"
        "| C24 | 部分的 | src/auth/uni.py: 認証() | 日本語の関数名 |\n"
        "| C26 | 部分的 | src/auth/escape.py: login() | シンボリックリンクで外へ |\n"
        "| C31 | 部分的 | src/auth/a\\|b.py: piped() | パイプ入りファイル名 |\n"
        "| C54 | 部分的 | src/auth/service.ts: AuthService.login() | TypeScriptのメソッド |\n"
        "| C55 | 部分的 | src/auth/api.ts: $fetch() | ドル名 |\n"
        "| C56 | 部分的 | src/auth/api.ts: fetch() | ドルなし誤記 |\n", encoding="utf-8")
    (c / "impl/src/auth/escape.py").symlink_to(EXAMPLE / "impl/src/auth/login.py")
    (c / "impl/src/auth/uni.py").write_text("def 認証():\n    return 1\n", encoding="utf-8")
    (c / "specs/yaml/_plans/fixture7-semantic-check.md").write_text(
        "# 意味的チェック: fixture7\n\n"
        "条件 | 判定 | 根拠箇所 | 備考\n--- | --- | --- | ---\n"
        "C27\nC28 | 充足 | （なし） | 後続行\n", encoding="utf-8")
    (c / "specs/yaml/_plans/fixture8-semantic-check.md").write_text(
        "# 意味的チェック: fixture8\n\n"
        "| 条件 | 判定 | 根拠箇所 | 備考 |\n|---|---|---|---|\n"
        "| C29 | **充足** | （なし） | 装飾つき |\n"
        "| C30 | 充足済 | （なし） | 未知の区分 |\n\n"
        "条件 | 判定 | 根拠箇所 | 備考\n--- | --- | --- | ---\n"
        "#1 | 充足 | （なし） | 条件名がシャープ始まり\n", encoding="utf-8")
    (c / "impl/src/auth/a|b.py").write_text("def piped():\n    return 1\n", encoding="utf-8")
    (c / "impl/src/auth/service.ts").write_text("class AuthService {\n  login() { return 1; }\n}\n", encoding="utf-8")
    (c / "impl/src/auth/api.ts").write_text("export function $fetch() { return 1; }\n", encoding="utf-8")
    (c / "specs/yaml/_plans/fixture9-semantic-check.md").write_text(
        "# 意味的チェック: fixture9\n\n```\n"
        "| 条件 | 判定 | 根拠箇所 | 備考 |\n|---|---|---|---|\n| C32 | 不明 | （なし） | 書式例 |\n```\n", encoding="utf-8")
    (c / "specs/yaml/_plans/fixture10-semantic-check.md").write_text(
        "# 意味的チェック: fixture10\n\n"
        "| 条件 | 判定 | 根拠箇所 | 備考 |\n|---|---|---|---|\n| C33 | 部分的 | src/auth/login.py: login() | 正常な表 |\n\n"
        "| 条件 | 判定結果 | 根拠箇所 | 備考 |\n|---|---|---|---|\n| C34 | 充足 | （なし） | 見出し誤記 |\n", encoding="utf-8")
    (c / "specs/yaml/_plans/fixture11-semantic-check.md").write_text(
        "# 意味的チェック: fixture11\n\n~~~~\n```\n"
        "| 条件 | 判定 | 根拠箇所 | 備考 |\n|---|---|---|---|\n| C35 | 不明 | （なし） | 例 |\n~~~~\n", encoding="utf-8")
    (c / "specs/yaml/_plans/fixture12-semantic-check.md").write_text(
        "# 意味的チェック: fixture12\n\n"
        "| 条件 | 判定 | 根拠箇所 | 根拠箇所 |\n|---|---|---|---|\n"
        "| C36 | 部分的 | src/auth/login.py: login() | src/auth/nope.py: f() |\n\n"
        "| 条件 | 判定 | 根拠箇所 | 備考 |\n|---|---|---|---|\n|  | 不明 | （なし） | 条件なし |\n", encoding="utf-8")
    (c / "specs/yaml/_plans/fixture13-semantic-check.md").write_text(
        "# 意味的チェック: fixture13\n\n"
        "| 条件 | 判定 | 根拠箇所 | 備考 |\n|---|---|---|---|\n| C37 | 部分的 | src/auth/login.py: login() | 正常な表 |\n\n"
        "```例```\n\n"
        "| 条件 | 判定 | 根拠箇所 | 備考 |\n|---|---|---|---|\n| C38 | 充足 | （なし） | フェンス誤認で漏らさない |\n", encoding="utf-8")
    (c / "specs/yaml/_plans/fixture14-semantic-check.md").write_text(
        "# 意味的チェック: fixture14\n\n"
        "| 条件 | 判定 | 根拠箇所 | 備考 |\n|---|---|---|---|\n", encoding="utf-8")
    (c / "specs/yaml/_plans/fixture15-semantic-check.md").write_text(
        "# 意味的チェック: fixture15\n\n"
        "| 条件 | 判定 | 根拠箇所 | 備考 |\n|---|---|---|---|\n| C39 | 部分的 | src/auth/login.py: login() | 正常な表 |\n\n"
        "    ~~~\n\n"
        "| 条件 | 判定 | 根拠箇所 | 備考 |\n|---|---|---|---|\n| C40 | 充足 | （なし） | 字下げフェンスで漏らさない |\n", encoding="utf-8")
    (c / "specs/yaml/_plans/fixture16-semantic-check.md").write_text(
        "# 意味的チェック: fixture16\n\n"
        "| 条件 | 判定 | 根拠箇所 | 備考 |\n| C41 | 部分的 | src/auth/login.py: login() | 区切り行なし |\n", encoding="utf-8")
    (c / "specs/yaml/_plans/fixture17-semantic-check.md").write_text(
        "# 意味的チェック: fixture17\n\n"
        "| 条件 | 判定 | 根拠箇所 |\n|---|---|---|\n| C42 | 部分的 | src/auth/login.py: login() |\n", encoding="utf-8")
    (c / "specs/yaml/_plans/fixture18-semantic-check.md").write_text(
        "# 意味的チェック: fixture18\n\n"
        "    | 条件 | 判定 | 根拠箇所 | 備考 |\n    |---|---|---|---|\n    | C43 | 不明 | （なし） | 字下げコード例 |\n", encoding="utf-8")
    (c / "specs/yaml/_plans/fixture19-semantic-check.md").write_text(
        "# 意味的チェック: fixture19\n\n<!--\n"
        "| 条件 | 判定 | 根拠箇所 | 備考 |\n|---|---|---|---|\n| C44 | 不明 | （なし） | コメント内の例 |\n\n-->\n", encoding="utf-8")
    (c / "specs/yaml/_plans/fixture20-semantic-check.md").write_text(
        "# 意味的チェック: fixture20\n\n```\n\t```\n"
        "| 条件 | 判定 | 根拠箇所 | 備考 |\n|---|---|---|---|\n| C45 | 不明 | （なし） | 例 |\n```\n", encoding="utf-8")
    (c / "specs/yaml/_plans/fixture21-semantic-check.md").write_text(
        "# 意味的チェック: fixture21\n\n"
        "| 条件 | 判定 | 根拠箇所 | 備考 |\n|---|---|---|---|\n"
        "| C46 | 部分的 | src/auth/login.py: login() | 正常 |\n"
        "| C47 | 部分的 | src/auth/login.py: login() | <!-- メモ --> |\n"
        "| C48 | 充足 | （なし） | コメント行の後 |\n", encoding="utf-8")
    (c / "specs/yaml/_plans/fixture22-semantic-check.md").write_text(
        "# 意味的チェック: fixture22\n\n<!--\n~~~\n-->\n"
        "| 条件 | 判定 | 根拠箇所 | 備考 |\n|---|---|---|---|\n| C49 | 充足 | （なし） | コメント後の表 |\n", encoding="utf-8")
    (c / "specs/yaml/_plans/fixture23-semantic-check.md").write_text(
        "# 意味的チェック: fixture23\n\n    <!-- 例\n\n"
        "| 条件 | 判定 | 根拠箇所 | 備考 |\n|---|---|---|---|\n| C50 | 充足 | （なし） | 字下げコードの後 |\n", encoding="utf-8")
    (c / "specs/yaml/_plans/fixture24-semantic-check.md").write_text(
        "# 意味的チェック: fixture24\n\n<!-- A | B\n"
        "| 条件 | 判定 | 根拠箇所 | 備考 |\n|---|---|---|---|\n| C51 | 不明 | （なし） | コメント内の例 |\n-->\n", encoding="utf-8")
    (c / "specs/yaml/_plans/fixture25-semantic-check.md").write_text(
        "# 意味的チェック: fixture25\n\n# 書式例\n"
        "    | 条件 | 判定 | 根拠箇所 | 備考 |\n    |---|---|---|---|\n    | C52 | 不明 | （なし） | 見出し直後の字下げ例 |\n", encoding="utf-8")
    (c / "specs/yaml/_plans/fixture26-semantic-check.md").write_text(
        "# 意味的チェック: fixture26\n\n"
        "| 条件 | 判定 | 根拠箇所 | 備考 |\n|---|---|---|---|\n| C53 | 部分的 | src/auth/login.py: login() | 正常な表 |\n\n"
        "| 項目 | 説明 |\n|---|---|\n| 判定 | レビュー結果 |\n", encoding="utf-8")
    (c / "specs/yaml/_plans/fixture6-semantic-check.md").write_text(
        "# 意味的チェック: fixture6\n\n"
        "| 条件 | 判定結果 | 根拠箇所 | 備考 |\n|---|---|---|---|\n| C25 | 充足 | （なし） | 見出し誤記 |\n", encoding="utf-8")
    (c / "impl/src/auth/exc.py").write_text("try:\n    pass\nexcept ImportError:\n    def fallback_fn():\n        return 2\n", encoding="utf-8")
    (c / "impl/src/auth/bom.py").write_bytes(b"\xef\xbb\xbfdef bom_fn():\n    return 3\n")
    (c / "specs/yaml/_plans/fixture5-semantic-check.md").write_text(
        "# 意味的チェック: fixture5\n\n"
        "条件 | 判定 | 根拠箇所 | 備考\n--- | --- | --- | ---\n"
        "C17 | 充足 | （なし） | 外側のパイプなし\n", encoding="utf-8")
    r = run(EVDIR / "evidence_check.py", c / "specs", c / "impl")
    ok4 = (r.returncode == 1 and "Traceback" not in r.stderr
        and "C1: 充足なのに根拠箇所がありません" in r.stdout
        and "C2: セルの数が見出しと一致しません" in r.stdout
        and "fixture2-semantic-check.md: 根拠箇所の列がありません" in r.stdout
        and "C4: 関数が見つかりません: src/auth/login.py: password()" in r.stdout
        and "C5: 根拠箇所の記法が違います" in r.stdout
        and "C6: 根拠箇所に「..」は使えません" in r.stdout
        and "C7: セルの数が見出しと一致しません" in r.stdout
        and "C8: 関数が見つかりません: src/auth/login.py: Missing.login()" in r.stdout
        and "fixture3-semantic-check.md: 根拠箇所の列がありません" in r.stdout
        and "C10: 根拠箇所の記法が違います" in r.stdout
        and "C11: 関数が見つかりません: src/auth/stringy.py: phantom()" in r.stdout
        and "C12" not in r.stdout
        and "C13: セルの数が見出しと一致しません" in r.stdout
        and "C14: 関数が見つかりません: src/auth/methods.py: method_only()" in r.stdout
        and "C15" not in r.stdout
        and "conditional_fn" not in r.stdout
        and "C17: 充足なのに根拠箇所がありません" in r.stdout
        and "C18" not in r.stdout
        and "fallback_fn" not in r.stdout
        and "bom_fn" not in r.stdout
        and "C21: 根拠箇所のパスを解決できません" in r.stdout
        and "C23: 根拠箇所に「..」は使えません" in r.stdout
        and "認証" not in r.stdout
        and "fixture6-semantic-check.md: 条件表が見つかりません" in r.stdout
        and "C26: 根拠箇所がコードの場所の外を指しています" in r.stdout)
    ok8 = ("fixture24-semantic-check.md: 条件表が見つかりません" in r.stdout
        and "fixture25-semantic-check.md: 条件表が見つかりません" in r.stdout
        and "fixture26" not in r.stdout
        and "C48: 充足なのに根拠箇所がありません" in r.stdout
        and "C47" not in r.stdout
        and "C49: 充足なのに根拠箇所がありません" in r.stdout
        and "C50: 充足なのに根拠箇所がありません" in r.stdout
        and "fixture18-semantic-check.md: 条件表が見つかりません" in r.stdout
        and "fixture19-semantic-check.md: 条件表が見つかりません" in r.stdout
        and "fixture20-semantic-check.md: 条件表が見つかりません" in r.stdout
        and "C40: 充足なのに根拠箇所がありません" in r.stdout
        and "fixture16-semantic-check.md: 条件表に区切り行がありません" in r.stdout
        and "fixture17-semantic-check.md: 備考の列がありません" in r.stdout
        and "C38: 充足なのに根拠箇所がありません" in r.stdout
        and "fixture14-semantic-check.md: 条件表にデータ行がありません" in r.stdout
        and "fixture11-semantic-check.md: 条件表が見つかりません" in r.stdout
        and "fixture12-semantic-check.md: 見出しの列が重複しています" in r.stdout
        and "fixture12-semantic-check.md: 条件のセルが空です" in r.stdout
        and "fixture10-semantic-check.md: 条件表の見出しが様式と違います" in r.stdout
        and "fixture9-semantic-check.md: 条件表が見つかりません" in r.stdout
        and "C31" not in r.stdout and "piped" not in r.stdout and "C54" not in r.stdout and "AuthService" not in r.stdout
        and "C55" not in r.stdout and "C56: 関数が見つかりません: src/auth/api.ts: fetch()" in r.stdout)
    ok7 = ("C27: セルの数が見出しと一致しません" in r.stdout and "C28: 充足なのに根拠箇所がありません" in r.stdout
        and "C29: 判定は 充足・部分的・未充足・不明 のいずれかで書いてください" in r.stdout
        and "C30: 判定は 充足・部分的・未充足・不明 のいずれかで書いてください" in r.stdout
        and "#1: 充足なのに根拠箇所がありません" in r.stdout)
    es = tmp / "evidence2"; (es / "specs/yaml/_plans").mkdir(parents=True)
    (es / "specs/yaml/_plans/only-semantic-check.md").write_text(
        "# 意味的チェック: only\n\n| 条件 | 判定 | 根拠箇所 | 備考 |\n|---|---|---|---|\n"
        "| C22 | 部分的 | src/auth/login.py: login() | 正常な行 |\n||\n", encoding="utf-8")
    r = run(EVDIR / "evidence_check.py", es / "specs", c / "impl")
    ok6 = r.returncode == 1 and "セルの数が見出しと一致しません" in r.stdout
    r = run(EVDIR / "evidence_check.py", EXAMPLE / "specs", EXAMPLE / "impl", "extra")
    ok5 = r.returncode == 1 and "EVIDENCE CHECK: NG" in r.stdout
    r = run(EVDIR / "evidence_check.py", EXAMPLE / "specs")
    ok5 = ok5 and r.returncode == 1 and "EVIDENCE CHECK: NG" in r.stdout
    es3 = tmp / "evidence3"; (es3 / "specs/yaml").mkdir(parents=True)
    r = run(EVDIR / "evidence_check.py", es3 / "specs", EXAMPLE / "impl")
    ok9 = r.returncode == 1 and "対象の意味的チェックレポートがありません" in r.stdout
    es4 = tmp / "evidence4"; (es4 / "specs/yaml/_plans").mkdir(parents=True)
    (es4 / "specs/yaml/_plans/positive-semantic-check.md").write_text(
        "# 意味的チェック: positive\n\n| 条件 | 判定 | 根拠箇所 | 備考 |\n|---|---|---|---|\n"
        "| P1 | 充足 | src/auth/login.py: login() | 正常 |\n"
        "| P2 | 充足 | src/auth/methods.py: Auth.method_only() | 修飾名 |\n"
        "| P3 | 部分的 | src/auth/login.py: login() | A\\|B |\n", encoding="utf-8")
    r = run(EVDIR / "evidence_check.py", es4 / "specs", c / "impl")
    ok10 = r.returncode == 0 and "EVIDENCE CHECK: OK" in r.stdout and "conditions: 3" in r.stdout and "locations checked: 3" in r.stdout
    check("evidence records", ok1 and ok2 and ok10)
    check("evidence check negatives", ok3 and ok4)
    check("evidence check args", ok5 and ok9)
    check("evidence check broken rows", ok6 and ok7 and ok8)
    # 29. semantic check prep: material pack resolves registries and code candidates
    IMPLDIR = SKILLS / "tora-implement" / "scripts"
    r = run(IMPLDIR / "semantic_prep.py", EXAMPLE / "specs", EXAMPLE / "impl", "SPEC-AUTH-002")
    ok1 = r.returncode == 0 and "auth.max_login_attempts" in r.stdout and "E-AUTH-003" in r.stdout and "login.py" in r.stdout and "TEST-AUTH-002" in r.stdout and "POL-0001" in r.stdout
    r = run(IMPLDIR / "semantic_prep.py", EXAMPLE / "specs", EXAMPLE / "impl", "SPEC-NOPE-999")
    ok2 = r.returncode == 1 and "UNKNOWN" in r.stdout
    check("semantic prep", ok1 and ok2)
    # 32. starter policies: selected ones deploy as approved; unselected do not deploy
    import datetime as _dt32
    sp = tmp / "starter"
    r = run(INIT, sp, "--with-starter-policies", "--approved-by", "tester")
    pdir = sp / "specs/yaml/policies"
    files = sorted(f.name for f in pdir.glob("POL-*.yaml"))
    ok1 = r.returncode == 0 and files == ["POL-0001.yaml", "POL-0002.yaml", "POL-0003.yaml", "POL-0004.yaml", "POL-0005.yaml", "POL-0006.yaml"]
    pol1 = (pdir / "POL-0001.yaml").read_text(encoding="utf-8")
    ok2 = "status: approved" in pol1 and "approved_by: tester" in pol1 and f"approved_at: {_dt32.date.today().isoformat()}" in pol1
    r = run(VAL / "validate.py", sp / "specs")
    ok3 = r.returncode == 0
    sp2 = tmp / "nostarter"
    run(INIT, sp2)
    ok4 = not list((sp2 / "specs/yaml/policies").glob("POL-*.yaml"))
    sp3 = tmp / "starter-subset"
    r = run(INIT, sp3, "--starter-policies", "POL-0002,POL-0005", "--approved-by", "tester")
    ok5 = r.returncode == 0 and sorted(f.name for f in (sp3 / "specs/yaml/policies").glob("POL-*.yaml")) == ["POL-0002.yaml", "POL-0005.yaml"]
    sp4 = tmp / "starter-unknown"
    r = run(INIT, sp4, "--starter-policies", "POL-9999", "--approved-by", "tester")
    ok6 = r.returncode != 0 and "POL-9999" in (r.stdout + r.stderr)
    sp5 = tmp / "starter-noapprover"
    r = run(INIT, sp5, "--with-starter-policies")
    ok7 = r.returncode != 0 and not list((sp5 / "specs/yaml/policies").glob("POL-*.yaml"))
    pol2 = (sp3 / "specs/yaml/policies/POL-0002.yaml").read_text(encoding="utf-8")
    r = run(VAL / "validate.py", sp3 / "specs")
    ok8 = "status: approved" in pol2 and "approved_by: tester" in pol2 and r.returncode == 0
    sp6 = tmp / "starter-both"
    r = run(INIT, sp6, "--with-starter-policies", "--starter-policies", "POL-0001", "--approved-by", "tester")
    ok9 = r.returncode != 0 and not (sp6 / "specs").exists()
    check("starter policies", ok1 and ok2 and ok3 and ok4 and ok5 and ok6 and ok7 and ok8 and ok9)
    # 33. init creates only structural folders; item folders grow on demand
    mp = tmp / "minimal"
    run(INIT, mp)
    src = mp / "specs/yaml"
    item_dirs = ["requirements", "specifications", "designs", "data", "interfaces",
                 "nonfunctional", "decisions", "tests", "permissions", "states", "jobs", "policies"]
    ok1 = all(not (src / d).exists() for d in item_dirs)
    ok2 = (src / "tools").is_dir() and (mp / "specs/markdown").is_dir()
    tpl = (src / "_templates/requirement.yaml").read_text(encoding="utf-8")
    (src / "requirements").mkdir(parents=True)
    (src / "requirements/REQ-DEMO-001.yaml").write_text(
        tpl.replace("REQ-<DOMAIN>-001", "REQ-DEMO-001").replace("<domain>", "demo"), encoding="utf-8")
    r = run(VAL / "validate.py", mp / "specs")
    ok3 = r.returncode == 0 and "items: 1" in r.stdout
    check("init minimal + on-demand folders", ok1 and ok2 and ok3)
    # 34. project files live in _project only; the legacy root location is not read
    pj = tmp / "projfiles"
    run(INIT, pj)
    ok1 = (pj / "specs/yaml/_project/project.yaml").exists() and (pj / "specs/yaml/_project/glossary.yaml").exists() \
        and (pj / "specs/yaml/tools/requirements.txt").exists() and not (pj / "specs/yaml/project.yaml").exists()
    lg = tmp / "legacy"; shutil.copytree(EXAMPLE, lg, ignore=shutil.ignore_patterns("__pycache__"))
    for name in ("project.yaml", "glossary.yaml", "params.yaml", "errors.yaml", "logs.yaml"):
        shutil.move(str(lg / "specs/yaml/_project" / name), str(lg / "specs/yaml" / name))
    r = run(BLD / "build.py", lg / "specs")
    ok2 = r.returncode == 0 and not (lg / "specs/markdown/_project/params.md").exists()
    check("project files in _project (no legacy compat)", ok1 and ok2)
    # 35. the pre-split flat layout is rejected with a clear error
    fl = tmp / "flat"; shutil.copytree(EXAMPLE, fl, ignore=shutil.ignore_patterns("__pycache__"))
    for child in list((fl / "specs/yaml").iterdir()):
        shutil.move(str(child), str(fl / "specs" / child.name))
    (fl / "specs/yaml").rmdir()
    r = run(VAL / "validate.py", fl / "specs")
    ok1 = r.returncode == 1 and "split layout" in r.stdout
    r = run(BLD / "build.py", fl / "specs")
    ok2 = r.returncode == 1 and "split layout" in r.stdout
    check("flat layout rejected", ok1 and ok2)
    # 36. impl_check: the specs tree is not evidence; IDs match as whole tokens
    IMPL = SKILLS / "tora-implement" / "scripts"
    r = run(IMPL / "impl_check.py", EXAMPLE / "specs", EXAMPLE / "impl")
    ok1 = r.returncode == 0 and "IMPL CHECK: OK" in r.stdout
    r = run(IMPL / "impl_check.py", EXAMPLE / "specs", EXAMPLE / "specs")
    ok2 = r.returncode == 1 and "MISSING" in r.stdout
    cd = tmp / "codex36"; cd.mkdir()
    (cd / "a.py").write_text("# SPEC-AUTH-0011 only\n", encoding="utf-8")
    r = run(IMPL / "impl_check.py", EXAMPLE / "specs", cd, "SPEC-AUTH-001")
    ok3 = r.returncode == 1 and "MISSING" in r.stdout
    check("impl_check evidence rules", ok1 and ok2 and ok3)
    # 37. build is atomic on failure: a failed build leaves the previous output untouched
    c = tmp / "atomic"; shutil.copytree(EXAMPLE, c, ignore=shutil.ignore_patterns("__pycache__"))
    sf = c / "specs/yaml/specifications/common/auth/SPEC-AUTH-001.yaml"
    sf.write_text(sf.read_text(encoding="utf-8").replace("component: common", "component: frontend"), encoding="utf-8")
    r = run(BLD / "build.py", c / "specs")
    ok1 = r.returncode == 0 and (c / "specs/markdown/specifications/common/auth/SPEC-AUTH-001.md").exists()
    before = {str(f.relative_to(c)): f.read_bytes() for f in (c / "specs/markdown").rglob("*") if f.is_file()}
    lf = c / "specs/yaml/specifications/frontend/auth/SCR-AUTH-001.yaml"
    lf.write_text(lf.read_text(encoding="utf-8").replace("assets/layout-login.svg", "assets/no-such-layout.svg"), encoding="utf-8")
    r = run(BLD / "build.py", c / "specs", "--no-validate")
    after = {str(f.relative_to(c)): f.read_bytes() for f in (c / "specs/markdown").rglob("*") if f.is_file()}
    ok2 = r.returncode == 1 and "ERROR" in r.stdout and before == after
    check("build atomicity", ok1 and ok2)
    # 38. approved requirement coverage: REQ->TEST fails, REQ->SCR->TEST passes
    c = tmp / "covfail"; shutil.copytree(EXAMPLE, c, ignore=shutil.ignore_patterns("__pycache__"))
    rq = c / "specs/yaml/requirements/auth/REQ-AUTH-002.yaml"
    rq.write_text(rq.read_text(encoding="utf-8").replace("downstream: [SPEC-AUTH-002, FLOW-AUTH-001]", "downstream: [TEST-AUTH-002]"), encoding="utf-8")
    sp = c / "specs/yaml/specifications/common/auth/SPEC-AUTH-002.yaml"
    sp.write_text(sp.read_text(encoding="utf-8").replace("upstream: [REQ-AUTH-002, FLOW-AUTH-001]", "upstream: []"), encoding="utf-8")
    te = c / "specs/yaml/tests/auth/TEST-AUTH-002.yaml"
    te.write_text(te.read_text(encoding="utf-8").replace("upstream: [SPEC-AUTH-002,", "upstream: [REQ-AUTH-002, SPEC-AUTH-002,"), encoding="utf-8")
    r = run(VAL / "validate.py", c / "specs")
    ok1 = r.returncode == 0 and "REQ-AUTH-002: approved requirement has no downstream specification" in r.stdout
    rc38 = run(VAL / "checkup.py", c / "specs")
    seg38 = rc38.stdout.split("## 下流の仕様が未作成の承認済み要件", 1)[-1].split("## ", 1)[0] if "## 下流の仕様が未作成の承認済み要件" in rc38.stdout else ""
    ok3 = "REQ-AUTH-002" in seg38 and "REQ-AUTH-001" not in seg38
    c = tmp / "covok"; shutil.copytree(EXAMPLE, c, ignore=shutil.ignore_patterns("__pycache__"))
    rq = c / "specs/yaml/requirements/auth/REQ-AUTH-001.yaml"
    rq.write_text(rq.read_text(encoding="utf-8").replace("downstream: [SPEC-AUTH-001, NFR-AUTH-001]", "downstream: [SCR-AUTH-001, NFR-AUTH-001]"), encoding="utf-8")
    sp = c / "specs/yaml/specifications/common/auth/SPEC-AUTH-001.yaml"
    sp.write_text(sp.read_text(encoding="utf-8").replace("upstream: [REQ-AUTH-001]", "upstream: []"), encoding="utf-8")
    scf = next((c / "specs/yaml").rglob("SCR-AUTH-001.yaml"))
    scf.write_text(scf.read_text(encoding="utf-8").replace("upstream: [SPEC-AUTH-001]", "upstream: [SPEC-AUTH-001, REQ-AUTH-001]"), encoding="utf-8")
    r = run(VAL / "validate.py", c / "specs")
    ok2 = r.returncode == 0
    check("requirement coverage rule", ok1 and ok2 and ok3)
    # 39. a broken registry is an error in validate and aborts build
    c = tmp / "badreg"; shutil.copytree(EXAMPLE, c, ignore=shutil.ignore_patterns("__pycache__"))
    ef = c / "specs/yaml/_project/errors.yaml"
    ef.write_text(ef.read_text(encoding="utf-8") + "\n  - broken: [\n", encoding="utf-8")
    r = run(VAL / "validate.py", c / "specs")
    ok1 = r.returncode == 1 and "errors.yaml" in r.stdout
    before = {f.name: f.read_bytes() for f in (c / "specs/markdown").glob("*") if f.is_file()}
    r = run(BLD / "build.py", c / "specs", "--no-validate")
    after = {f.name: f.read_bytes() for f in (c / "specs/markdown").glob("*") if f.is_file()}
    ok2 = r.returncode == 1 and "errors.yaml" in r.stdout and before == after
    c = tmp / "badreg2"; shutil.copytree(EXAMPLE, c, ignore=shutil.ignore_patterns("__pycache__"))
    pf = c / "specs/yaml/_project/params.yaml"
    pf.write_text(pf.read_text(encoding="utf-8").replace(", value: 5,", ","), encoding="utf-8")
    r = run(VAL / "validate.py", c / "specs")
    ok3 = r.returncode == 1 and "params.yaml" in r.stdout and "missing required key 'value'" in r.stdout
    check("broken registry is an error", ok1 and ok2 and ok3)
    # 40. check_generated: an extra item file and a lost index link are caught
    c = tmp / "duphead"; shutil.copytree(EXAMPLE, c, ignore=shutil.ignore_patterns("__pycache__"))
    extra40 = c / "specs/markdown/specifications/common/auth/SPEC-AUTH-001-COPY.md"
    extra40.write_text((c / "specs/markdown/specifications/common/auth/SPEC-AUTH-001.md").read_text(encoding="utf-8"), encoding="utf-8")
    r = run(VAL / "check_generated.py", c / "specs")
    ok1 = r.returncode == 1 and "no source item" in r.stdout
    c = tmp / "tracerow"; shutil.copytree(EXAMPLE, c, ignore=shutil.ignore_patterns("__pycache__"))
    idx40 = c / "specs/markdown/index.md"
    idx40.write_text("\n".join(l for l in idx40.read_text(encoding="utf-8").splitlines() if "REQ-AUTH-001" not in l) + "\n", encoding="utf-8")
    r = run(VAL / "check_generated.py", c / "specs")
    ok2 = r.returncode == 1 and "REQ-AUTH-001" in r.stdout and "not linked from index.md" in r.stdout
    check("check_generated strictness", ok1 and ok2)
    # 48. item loading keys on specs-relative paths: a parent folder named tools changes nothing
    rproj = tmp / "tools" / "proj"; rproj.parent.mkdir(parents=True, exist_ok=True)
    shutil.copytree(EXAMPLE, rproj, ignore=shutil.ignore_patterns("__pycache__"))
    rv = run(VAL / "validate.py", rproj / "specs")
    rb = run(BLD / "build.py", rproj / "specs")
    ok1 = rv.returncode == 0 and "items: 29" in rv.stdout
    ok2 = rb.returncode == 0 and any(l.startswith("items written: 29") for l in rb.stdout.splitlines())
    check("relative-path item loading", ok1 and ok2)
    # 41. validate reports malformed structures instead of crashing
    base = "id: {iid}\ntype: {typ}\ntitle: malformed\ndomain: auth\ncomponent: common\nstatus: draft\nversion: 1\nowner: test\ncreated: 2026-11-20\nupdated: 2026-11-20\n{extra}description: malformed\nrationale: malformed\n"
    mcases = []
    c = tmp / "badid"; shutil.copytree(EXAMPLE, c, ignore=shutil.ignore_patterns("__pycache__"))
    (c / "specs/yaml/requirements/auth/REQ-AUTH-011.yaml").write_text(base.format(iid="[REQ-AUTH-011]", typ="requirement", extra="links: {up: [], down: []}\n".replace("up: [], down: []", "upstream: [], downstream: []")), encoding="utf-8")
    mcases.append((c, "id must be a string"))
    c = tmp / "badlinks"; shutil.copytree(EXAMPLE, c, ignore=shutil.ignore_patterns("__pycache__"))
    (c / "specs/yaml/requirements/auth/REQ-AUTH-009.yaml").write_text(base.format(iid="REQ-AUTH-009", typ="requirement", extra="links: [foo]\n"), encoding="utf-8")
    mcases.append((c, "schema"))
    c = tmp / "badtype"; shutil.copytree(EXAMPLE, c, ignore=shutil.ignore_patterns("__pycache__"))
    (c / "specs/yaml/requirements/auth/REQ-AUTH-010.yaml").write_text(base.format(iid="REQ-AUTH-010", typ="widget", extra="links: {}\n"), encoding="utf-8")
    mcases.append((c, "unknown type"))
    ok = True
    for c, marker in mcases:
        r = run(VAL / "validate.py", c / "specs")
        ok = ok and r.returncode == 1 and "RESULT: NG" in r.stdout and marker in r.stdout and "Traceback" not in r.stderr
    check("validate survives malformed items", ok)
    # 46. checkup report: per-section expectations, malformed inputs, init deployment
    def _sections(text):
        out = {}
        for chunk in ("\n" + text).split("\n## "):
            if chunk.strip():
                out[chunk.split("\n", 1)[0].strip()] = chunk
        return out
    r = run(VAL / "checkup.py", EXAMPLE / "specs")
    secs = _sections(r.stdout)
    ok1 = r.returncode == 0 and "| 承認済み | 29 |" in secs.get("状態別の件数", "") and "| 合計 | 29 |" in secs.get("状態別の件数", "")
    ok2 = "（該当なし）" in secs.get("長く止まっている項目", "") and "（該当なし）" in secs.get("未解決の確認事項がある項目", "") \
        and all(x in secs.get("承認済みで下流のない項目", "") for x in ("POL-0001", "TEST-AUTH-001", "TEST-AUTH-006")) \
        and "JOB-AUTH-001" not in secs.get("承認済みで下流のない項目", "") and "PERM-AUTH-001" not in secs.get("承認済みで下流のない項目", "") \
        and secs.get("参照されていない登録簿", "").count("（なし）") == 8 and "（該当なし）" in secs.get("廃止済みの項目", "")
    c = tmp / "checkup"; shutil.copytree(EXAMPLE, c, ignore=shutil.ignore_patterns("__pycache__"))
    rf = c / "specs/yaml/requirements/auth/REQ-AUTH-001.yaml"
    rf.write_text(rf.read_text(encoding="utf-8").replace("status: approved", "status: draft").replace("updated: 2026-11-20", "updated: 2020-01-01")
                  + "\nopen_questions:\n  - 確認が終わっていない\n", encoding="utf-8")
    pf = c / "specs/yaml/policies/POL-0001.yaml"
    pf.write_text(pf.read_text(encoding="utf-8").replace("status: approved", "status: deprecated"), encoding="utf-8")
    (c / "specs/yaml/requirements/auth/REQ-AUTH-099.yaml").write_text(
        "id: REQ-AUTH-099\ntype: requirement\ntitle: 型の壊れた項目\ndomain: auth\ncomponent: common\n"
        "status: [draft]\nversion: 1\nowner: test\ncreated: 2026-11-20\nupdated: 2026-11-20\n"
        "links: [x]\ndescription: malformed\nrationale: malformed\n", encoding="utf-8")
    (c / "specs/yaml/requirements/auth/REQ-AUTH-098.yaml").write_text("id: [broken\n", encoding="utf-8")
    prm = c / "specs/yaml/_project/params.yaml"
    prm.write_text(prm.read_text(encoding="utf-8") + "  - { name: auth.unused_param, value: 1, unit: 回, description: 未参照の確認用 }\n", encoding="utf-8")
    dup_src = (c / "specs/yaml/requirements/auth/REQ-AUTH-002.yaml").read_text(encoding="utf-8")
    (c / "specs/yaml/requirements/auth/REQ-AUTH-097.yaml").write_text(dup_src, encoding="utf-8")
    (c / "specs/yaml/requirements/auth/REQ-AUTH-096.yaml").write_text("id: 123\ntitle: IDが数値の項目\n", encoding="utf-8")
    r = run(VAL / "checkup.py", c / "specs")
    secs = _sections(r.stdout)
    ok3 = r.returncode == 0 and "REQ-AUTH-001" in secs.get("長く止まっている項目", "") and "2020-01-01" in secs.get("長く止まっている項目", "") \
        and "確認が終わっていない" in secs.get("未解決の確認事項がある項目", "") and "POL-0001" in secs.get("廃止済みの項目", "") \
        and "| 下書き | 1 |" in secs.get("状態別の件数", "") and "| 承認済み | 27 |" in secs.get("状態別の件数", "") and "| 合計 | 30 |" in secs.get("状態別の件数", "")
    ok4 = "（不明）" in secs.get("状態別の件数", "") and "REQ-AUTH-098" in secs.get("集計から除いたファイル", "") \
        and "REQ-AUTH-096" in secs.get("集計から除いたファイル", "") and "REQ-AUTH-002.yaml" in secs.get("集計から除いたファイル", "") \
        and "auth.unused_param" in secs.get("参照されていない登録簿", "") and "未参照の判定は不完全" in secs.get("参照されていない登録簿", "")
    r = run(EXAMPLE / "specs/yaml/tools/checkup.py", "--stale-days", "7")
    ok5 = r.returncode == 0 and "停滞の目安: 7日" in r.stdout and "項目数: 29" in r.stdout
    proj = tmp / "init6"; run(INIT, proj)
    ok6 = (proj / "specs/yaml/tools/checkup.py").exists()
    r = run(proj / "specs/yaml/tools/checkup.py", proj / "specs")
    ok6 = ok6 and r.returncode == 0 and "項目数: 0" in r.stdout and _sections(r.stdout).get("参照されていない登録簿", "").count("（登録値なし）") == 8
    c = tmp / "checkup3"; shutil.copytree(EXAMPLE, c, ignore=shutil.ignore_patterns("__pycache__"))
    (c / "specs/yaml/_project/params.yaml").write_text("parameters: {}\n", encoding="utf-8")
    ef = c / "specs/yaml/_project/errors.yaml"
    ef.write_text(ef.read_text(encoding="utf-8") + "\n  - broken: [\n", encoding="utf-8")
    r = run(VAL / "checkup.py", c / "specs")
    reg_secs = {}
    for chunk in ("\n" + _sections(r.stdout).get("参照されていない登録簿", "")).split("\n### "):
        if chunk.strip():
            reg_secs[chunk.split("\n", 1)[0].strip()] = chunk
    ok7 = r.returncode == 0 and "未参照を確定できない" in reg_secs.get("共通パラメータ", "") and "未参照を確定できない" in reg_secs.get("エラーコード", "")
    check("checkup report", ok1 and ok2 and ok3 and ok4 and ok5 and ok6 and ok7)
    # 42. finish_check finds sibling tools by owner when the project has none deployed
    c = tmp / "notools"; shutil.copytree(EXAMPLE, c, ignore=shutil.ignore_patterns("__pycache__"))
    for f in (c / "specs/yaml/tools").glob("*.py"):
        f.unlink()
    r = run(SKILLS / "tora-author" / "scripts" / "finish_check.py", c / "specs")
    ok = r.returncode == 0 and "AUTHOR CHECK: OK" in r.stdout and "generated docs rebuilt" in r.stdout
    check("finish_check sibling lookup by owner", ok)
    # 43. the type lists agree everywhere: init prefixes, schemas, skill docs
    import yaml as _yaml
    proj = tmp / "typesproj"
    run(INIT, proj)
    _types = _yaml.safe_load((proj / "specs/yaml/_project/project.yaml").read_text(encoding="utf-8"))["id_rules"]["types"]
    ok1 = set(_types) == {"REQ", "SPEC", "FLOW", "SCR", "IF", "DATA", "PDATA", "NFR", "PERM", "STATE", "JOB", "DEP", "OPS", "DES", "DDES", "DEC", "TEST", "POL"}
    _schemas = {f.name.split(".")[0] for f in (SKILLS / "tora-project-init" / "assets/scaffold/specs/yaml/_schemas").glob("*.schema.json")}
    ok2 = _schemas == {"requirement", "specification", "flow", "screen", "interface", "data", "nonfunctional", "permission", "state", "job", "deployment", "operation", "design", "decision", "test", "policy",
                       "registry-glossary", "registry-params", "registry-errors", "registry-logs", "registry-systems", "registry-metrics", "registry-calendars", "registry-design", "registry-notifications", "project"}
    ok3 = "全16種" in (SKILLS / "tora-validate" / "SKILL.md").read_text(encoding="utf-8")
    check("type lists consistent", ok1 and ok2 and ok3)
    # 44. field labels are type-aware at the item top level; nested keys keep global labels
    c = tmp / "labels"; shutil.copytree(EXAMPLE, c, ignore=shutil.ignore_patterns("__pycache__"))
    scf = next((c / "specs/yaml").rglob("SCR-AUTH-001.yaml"))
    scf.write_text(scf.read_text(encoding="utf-8").replace(
        "- { on: ok, to: ダッシュボード画面 }",
        "- { on: ok, to: ダッシュボード画面, actions: 通知を送る }"), encoding="utf-8")
    r = run(BLD / "build.py", c / "specs")
    gen44 = c / "specs/markdown"
    scr44 = (gen44 / "specifications/frontend/auth/SCR-AUTH-001.md").read_text(encoding="utf-8").splitlines()
    state44 = (gen44 / "states/auth/STATE-AUTH-001.md").read_text(encoding="utf-8").splitlines()
    pol44 = (gen44 / "policies/POL-0001.md").read_text(encoding="utf-8").splitlines()
    spec44 = (gen44 / "specifications/common/auth/SPEC-AUTH-001.md").read_text(encoding="utf-8").splitlines()
    ok1 = r.returncode == 0 and "## 画面遷移" in scr44 and "## 操作" in scr44 and "## 状態遷移" not in scr44
    ok2 = any("遷移時の処理: 通知を送る" in line for line in scr44)
    ok3 = "## 状態遷移" in state44
    ok4 = "| 例外 | なし |" in pol44 and "## 例外処理" not in pol44
    ok5 = "## 例外処理" in spec44
    check("type-aware field labels", ok1 and ok2 and ok3 and ok4 and ok5)
    # 47. test kind value renders in Japanese; interface kind values are unchanged
    kc = tmp / "kindlabels"; shutil.copytree(EXAMPLE, kc, ignore=shutil.ignore_patterns("__pycache__"))
    r = run(BLD / "build.py", kc / "specs")
    gen47 = kc / "specs/markdown"
    kfe = (gen47 / "tests/frontend/TEST-AUTH-003.md").read_text(encoding="utf-8")
    kbe = (gen47 / "tests/auth/TEST-AUTH-001.md").read_text(encoding="utf-8")
    ksy = (gen47 / "interfaces/IF-AUTH-001.md").read_text(encoding="utf-8")
    ok1 = r.returncode == 0 and "| 種別 | 受け入れ |" in kfe and "| 種別 | 受け入れ |" in kbe
    ok2 = "| 種別 | acceptance |" not in kfe and "| 種別 | acceptance |" not in kbe
    ok3 = "| 種別 | API |" in ksy
    (kc / "specs/yaml/interfaces/IF-AUTH-002.yaml").write_text(
        "id: IF-AUTH-002\ntype: interface\ntitle: ユーザー連携ファイル\ndomain: auth\ncomponent: common\n"
        "status: draft\nversion: 0.1\nowner: test\ncreated: 2026-11-20\nupdated: 2026-11-20\ntags: []\n"
        "links:\n  upstream: []\n  downstream: []\ndescription: 日次で出力する連携ファイル\n"
        "rationale: 外部システムとの契約のため\nkind: file\ndirection: output\nformat: csv\nencoding: UTF-8\n"
        "delimiter: \",\"\nline_ending: LF\nheader: true\ntrailer: false\n"
        "file_name_pattern: users_YYYYMMDD.csv\nlocation: SFTP /outgoing\ntiming: 日次バッチ後\n"
        "records:\n  - { name: id, position: 1, length: 10, type: string, required: true }\n",
        encoding="utf-8")
    r = run(BLD / "build.py", kc / "specs")
    ksy = (kc / "specs/markdown/interfaces/IF-AUTH-002.md").read_text(encoding="utf-8")
    ok4 = r.returncode == 0 and "| 種別 | ファイル |" in ksy
    check("test kind value label", ok1 and ok2 and ok3 and ok4)
    # 6. scaffold assets stay in sync with the canonical skills
    sync = True
    for name, canon in (("validate.py", VAL), ("impact.py", VAL), ("check_generated.py", VAL), ("checkup.py", VAL), ("suspect.py", VAL), ("approval.py", VAL), ("proposal_impact.py", VAL), ("proposal_conflicts.py", VAL), ("build.py", BLD), ("context.py", BLD), ("build_html.py", BLD)):
        if (SKILLS / "tora-project-init/assets/scaffold/specs/yaml/tools" / name).read_bytes() != (canon / name).read_bytes():
            sync = False; print("  tool out of sync:", name)
        if (EXAMPLE / "specs/yaml/tools" / name).read_bytes() != (canon / name).read_bytes():
            sync = False; print("  example tool out of sync:", name)
    for f in (SKILLS / "tora-author/templates").glob("*.yaml"):
        if (SKILLS / "tora-project-init/assets/scaffold/specs/yaml/_templates" / f.name).read_bytes() != f.read_bytes():
            sync = False; print("  template out of sync:", f.name)
    check("scaffold assets in sync", sync)
    # 51. install script: deploy, check, restore, prune
    inst_target = tmp / "inst-target"
    r = run(REPO / "install.py", "--target", inst_target)
    ok_i1 = r.returncode == 0 and "INSTALL: OK" in r.stdout and (inst_target / "tora-implement" / "scripts" / "evidence_check.py").is_file()
    r = run(REPO / "install.py", "--target", inst_target, "--check")
    ok_i2 = r.returncode == 0 and "INSTALL CHECK: OK" in r.stdout
    victim = inst_target / "tora-router" / "SKILL.md"
    victim.write_text("tampered\n", encoding="utf-8")
    (inst_target / "tora-router" / "stale.txt").write_text("stale\n", encoding="utf-8")
    (inst_target / "other-skill").mkdir()
    (inst_target / "other-skill" / "keep.txt").write_text("keep\n", encoding="utf-8")
    r = run(REPO / "install.py", "--target", inst_target, "--check")
    ok_i3 = r.returncode == 1 and "INSTALL CHECK: NG" in r.stdout
    ok_i3b = victim.read_text(encoding="utf-8") == "tampered\n" and (inst_target / "tora-router" / "stale.txt").is_file()
    r = run(REPO / "install.py", "--target", inst_target)
    ok_i4 = (r.returncode == 0 and "INSTALL: OK" in r.stdout
        and victim.read_text(encoding="utf-8") == (SKILLS / "tora-router" / "SKILL.md").read_text(encoding="utf-8")
        and not (inst_target / "tora-router" / "stale.txt").exists()
        and (inst_target / "other-skill" / "keep.txt").is_file())
    check("install script", ok_i1 and ok_i2 and ok_i3 and ok_i3b and ok_i4)
    # 52. install script: file/directory transitions, symlinks, default target
    fake = tmp / "fakerepo"; (fake / "skills" / "demo").mkdir(parents=True)
    shutil.copy2(REPO / "install.py", fake / "install.py")
    (fake / "skills" / "demo" / "foo").write_text("v1 foo\n", encoding="utf-8")
    (fake / "skills" / "demo" / "baz").mkdir()
    (fake / "skills" / "demo" / "baz" / "x.md").write_text("v1 x\n", encoding="utf-8")
    ftarget = tmp / "fake-target"
    r = run(fake / "install.py", "--target", ftarget)
    ok_t1 = r.returncode == 0 and (ftarget / "demo" / "foo").is_file() and (ftarget / "demo" / "baz" / "x.md").is_file()
    (fake / "skills" / "demo" / "foo").unlink(); (fake / "skills" / "demo" / "foo").mkdir()
    (fake / "skills" / "demo" / "foo" / "bar.md").write_text("v2 bar\n", encoding="utf-8")
    shutil.rmtree(fake / "skills" / "demo" / "baz"); (fake / "skills" / "demo" / "baz").write_text("v2 baz\n", encoding="utf-8")
    r = run(fake / "install.py", "--target", ftarget)
    ok_t1 = ok_t1 and r.returncode == 0 and "INSTALL: OK" in r.stdout and (ftarget / "demo" / "foo" / "bar.md").is_file() and (ftarget / "demo" / "baz").is_file()
    outside = tmp / "outside.txt"; outside.write_text("outside\n", encoding="utf-8")
    (ftarget / "demo" / "baz").unlink(); (ftarget / "demo" / "baz").symlink_to(outside)
    r = run(fake / "install.py", "--target", ftarget, "--check")
    ok_t2 = r.returncode == 1
    r = run(fake / "install.py", "--target", ftarget)
    ok_t2 = ok_t2 and r.returncode == 0 and not (ftarget / "demo" / "baz").is_symlink() and (ftarget / "demo" / "baz").read_text(encoding="utf-8") == "v2 baz\n" and outside.read_text(encoding="utf-8") == "outside\n"
    proj = tmp / "proj-dir"; proj.mkdir()
    r = subprocess.run([sys.executable, str(fake / "install.py")], cwd=proj, capture_output=True, text=True)
    ok_t3 = r.returncode == 0 and (proj / ".agents" / "skills" / "demo" / "baz").is_file()
    check("install transitions and links", ok_t1 and ok_t2 and ok_t3)
    # 53. install script: linked target root stops, skill folder as a file, empty dirs in check
    real_root = tmp / "real-root"; real_root.mkdir()
    link_root = tmp / "link-root"; link_root.symlink_to(real_root, target_is_directory=True)
    r = run(fake / "install.py", "--target", link_root / "skills")
    ok_u1 = r.returncode == 1 and "symbolic link" in r.stdout and not (real_root / "skills").exists()
    r = run(fake / "install.py", "--target", link_root / "skills", "--check")
    ok_u1 = ok_u1 and r.returncode == 1 and "INSTALL CHECK: NG" in r.stdout
    shutil.rmtree(ftarget / "demo"); (ftarget / "demo").write_text("not a dir\n", encoding="utf-8")
    r = run(fake / "install.py", "--target", ftarget, "--check")
    ok_u2 = r.returncode == 1
    r = run(fake / "install.py", "--target", ftarget)
    ok_u2 = ok_u2 and r.returncode == 0 and (ftarget / "demo" / "baz").is_file()
    (ftarget / "demo" / "empty" / "nested").mkdir(parents=True)
    r = run(fake / "install.py", "--target", ftarget, "--check")
    ok_u3 = r.returncode == 1 and "INSTALL CHECK: NG" in r.stdout
    r = run(fake / "install.py", "--target", ftarget)
    ok_u3 = ok_u3 and r.returncode == 0 and not (ftarget / "demo" / "empty").exists()
    (ftarget / "demo" / "__pycache__").mkdir()
    (ftarget / "demo" / "__pycache__" / "x.pyc").write_text("pyc\n", encoding="utf-8")
    r = run(fake / "install.py", "--target", ftarget, "--check")
    ok_u4 = r.returncode == 0 and "INSTALL CHECK: OK" in r.stdout
    r = run(fake / "install.py", "--target", ftarget)
    ok_u4 = ok_u4 and r.returncode == 0 and (ftarget / "demo" / "__pycache__" / "x.pyc").is_file()
    (ftarget / "demo" / "__pycache__" / "x.pyc").unlink()
    r = run(fake / "install.py", "--target", ftarget, "--check")
    ok_u5 = r.returncode == 0 and "INSTALL CHECK: OK" in r.stdout
    r = run(fake / "install.py", "--target", ftarget)
    ok_u5 = ok_u5 and r.returncode == 0 and (ftarget / "demo" / "__pycache__").is_dir()
    check("install guards", ok_u1 and ok_u2 and ok_u3 and ok_u4 and ok_u5)
    # 54. install script: a hard-linked deployed file is replaced, never written through
    backup = tmp / "baz-backup.txt"
    os.link(ftarget / "demo" / "baz", backup)
    (fake / "skills" / "demo" / "baz").write_text("v3 baz\n", encoding="utf-8")
    r = run(fake / "install.py", "--target", ftarget)
    ok_v1 = (r.returncode == 0 and "INSTALL: OK" in r.stdout
        and (ftarget / "demo" / "baz").read_text(encoding="utf-8") == "v3 baz\n"
        and backup.read_text(encoding="utf-8") == "v2 baz\n")
    check("install hardlink safety", ok_v1)
    # 55. install script: updating a .py drops its stale bytecode cache (end to end)
    (fake / "skills" / "demo" / "mod.py").write_text("def val():\n    return 1\n", encoding="utf-8")
    r = run(fake / "install.py", "--target", ftarget)
    def import_val():
        rr = subprocess.run([sys.executable, "-E", "-c", "import sys; sys.path.insert(0, sys.argv[1]); import mod; print(mod.val())", str(ftarget / "demo")], capture_output=True, text=True)
        return rr.stdout.strip()
    ok_w1 = r.returncode == 0 and import_val() == "1" and list((ftarget / "demo" / "__pycache__").glob("mod.*.pyc"))
    mod_dst = ftarget / "demo" / "mod.py"
    (fake / "skills" / "demo" / "mod.py").write_text("def val():\n    return 2\n", encoding="utf-8")
    st = mod_dst.stat()
    os.utime(fake / "skills" / "demo" / "mod.py", (st.st_atime, st.st_mtime))
    r = run(fake / "install.py", "--target", ftarget)
    ok_w1 = ok_w1 and r.returncode == 0 and "INSTALL: OK" in r.stdout and not list((ftarget / "demo" / "__pycache__").glob("mod.*.pyc")) and import_val() == "2"
    check("install bytecode invalidation", ok_w1)
    # 56. install script: cache edges (folder kept for an empty cache, linked cache untouched)
    (fake / "skills" / "demo" / "sub").mkdir()
    (fake / "skills" / "demo" / "sub" / "mod2.py").write_text("m2\n", encoding="utf-8")
    r = run(fake / "install.py", "--target", ftarget)
    (ftarget / "demo" / "sub" / "__pycache__").mkdir()
    shutil.rmtree(fake / "skills" / "demo" / "sub")
    r = run(fake / "install.py", "--target", ftarget)
    ok_x1 = r.returncode == 0 and not (ftarget / "demo" / "sub" / "mod2.py").exists() and (ftarget / "demo" / "sub" / "__pycache__").is_dir()
    r = run(fake / "install.py", "--target", ftarget, "--check")
    ok_x1 = ok_x1 and r.returncode == 0 and "INSTALL CHECK: OK" in r.stdout
    cache_real = tmp / "cache-real"; cache_real.mkdir()
    (cache_real / "mod.cpython-311.pyc").write_text("linked bytecode\n", encoding="utf-8")
    shutil.rmtree(ftarget / "demo" / "__pycache__"); (ftarget / "demo" / "__pycache__").symlink_to(cache_real, target_is_directory=True)
    (fake / "skills" / "demo" / "mod.py").write_text("v3\n", encoding="utf-8")
    r = run(fake / "install.py", "--target", ftarget)
    ok_x2 = (r.returncode == 1 and "stopped" in r.stdout
        and (cache_real / "mod.cpython-311.pyc").is_file()
        and (ftarget / "demo" / "mod.py").read_text(encoding="utf-8") != "v3\n")
    (cache_real / "mod.cpython-311.pyc").unlink()
    r = run(fake / "install.py", "--target", ftarget)
    ok_x2 = ok_x2 and r.returncode == 0 and (ftarget / "demo" / "mod.py").read_text(encoding="utf-8") == "v3\n"
    (cache_real / "mod.cpython-311.pyc").write_text("linked bytecode\n", encoding="utf-8")
    check("install cache edges", ok_x1 and ok_x2)
    # 57. install script: conflicting targets stop before anything is written
    (fake / "skills" / "demo" / "thing").mkdir()
    (fake / "skills" / "demo" / "thing" / "a.py").write_text("a\n", encoding="utf-8")
    r = run(fake / "install.py", "--target", ftarget)
    (ftarget / "demo" / "thing" / "__pycache__").mkdir()
    (ftarget / "demo" / "thing" / "__pycache__" / "a.pyc").write_text("cache\n", encoding="utf-8")
    shutil.rmtree(fake / "skills" / "demo" / "thing"); (fake / "skills" / "demo" / "thing").write_text("now a file\n", encoding="utf-8")
    r = run(fake / "install.py", "--target", ftarget)
    ok_y1 = (r.returncode == 1 and "stopped" in r.stdout
        and (ftarget / "demo" / "thing" / "a.py").is_file() and (ftarget / "demo" / "thing" / "__pycache__" / "a.pyc").is_file())
    shutil.rmtree(ftarget / "demo" / "thing" / "__pycache__")
    r = run(fake / "install.py", "--target", ftarget)
    ok_y1 = ok_y1 and r.returncode == 0 and (ftarget / "demo" / "thing").is_file()
    (fake / "skills" / "demo" / "mod.py").write_text("v4\n", encoding="utf-8")
    r = run(fake / "install.py", "--target", ftarget)
    ok_y2 = (r.returncode == 1 and "stopped" in r.stdout
        and (ftarget / "demo" / "mod.py").read_text(encoding="utf-8") == "v3\n")
    check("install conflict stops", ok_y1 and ok_y2)
    # 58. install script: a conflict anywhere stops the run before anything is written
    fake2 = tmp / "fakerepo2"; (fake2 / "skills" / "aaa").mkdir(parents=True); (fake2 / "skills" / "bbb").mkdir()
    shutil.copy2(REPO / "install.py", fake2 / "install.py")
    (fake2 / "skills" / "aaa" / "one.txt").write_text("a1\n", encoding="utf-8")
    (fake2 / "skills" / "bbb" / "blk").mkdir()
    (fake2 / "skills" / "bbb" / "blk" / "x.txt").write_text("b1\n", encoding="utf-8")
    t2 = tmp / "fake2-target"
    r = run(fake2 / "install.py", "--target", t2)
    (t2 / "bbb" / "blk" / "__pycache__").mkdir()
    (t2 / "bbb" / "blk" / "__pycache__" / "x.pyc").write_text("c\n", encoding="utf-8")
    (fake2 / "skills" / "aaa" / "one.txt").write_text("a2\n", encoding="utf-8")
    shutil.rmtree(fake2 / "skills" / "bbb" / "blk"); (fake2 / "skills" / "bbb" / "blk").write_text("file\n", encoding="utf-8")
    r = run(fake2 / "install.py", "--target", t2)
    ok_z1 = (r.returncode == 1 and "stopped" in r.stdout
        and (t2 / "aaa" / "one.txt").read_text(encoding="utf-8") == "a1\n"
        and (t2 / "bbb" / "blk" / "x.txt").is_file())
    shutil.rmtree(t2 / "bbb" / "blk" / "__pycache__")
    r = run(fake2 / "install.py", "--target", t2)
    ok_z1 = ok_z1 and r.returncode == 0 and (t2 / "aaa" / "one.txt").read_text(encoding="utf-8") == "a2\n" and (t2 / "bbb" / "blk").is_file()
    (fake2 / "skills" / "bbb" / "blk2").mkdir()
    (fake2 / "skills" / "bbb" / "blk2" / "y.txt").write_text("y\n", encoding="utf-8")
    r = run(fake2 / "install.py", "--target", t2)
    (t2 / "bbb" / "blk2" / "__pycache__").mkdir()
    shutil.rmtree(fake2 / "skills" / "bbb" / "blk2"); (fake2 / "skills" / "bbb" / "blk2").write_text("file2\n", encoding="utf-8")
    r = run(fake2 / "install.py", "--target", t2)
    ok_z1 = ok_z1 and r.returncode == 1 and "stopped" in r.stdout and (t2 / "bbb" / "blk2" / "y.txt").is_file()
    check("install all-skill preflight", ok_z1)
    # 59. install script: a linked source skill stops the run
    (fake2 / "skills" / "ccc").mkdir()
    (fake2 / "skills" / "ccc" / "real.txt").write_text("real\n", encoding="utf-8")
    link_src = tmp / "linked-skill"; shutil.copytree(fake2 / "skills" / "ccc", link_src)
    shutil.rmtree(fake2 / "skills" / "ccc"); (fake2 / "skills" / "ccc").symlink_to(link_src, target_is_directory=True)
    r = run(fake2 / "install.py", "--target", t2)
    ok_z2 = r.returncode == 1 and "stopped" in r.stdout and not (t2 / "ccc").exists()
    r = run(fake2 / "install.py", "--target", t2, "--check")
    ok_z2 = ok_z2 and r.returncode == 1 and "INSTALL CHECK: NG" in r.stdout
    check("install linked source stop", ok_z2)
    # 60. install script: a broken source link also stops; a replaced ancestor link is not inspected
    (fake2 / "skills" / "ddd").symlink_to(tmp / "no-such-place", target_is_directory=True)
    r = run(fake2 / "install.py", "--target", t2, "--check")
    ok_z3 = r.returncode == 1 and "INSTALL CHECK: NG" in r.stdout and "ddd" in r.stdout
    (fake / "skills" / "demo" / "pkg").mkdir()
    (fake / "skills" / "demo" / "pkg" / "mod.py").write_text("pm1\n", encoding="utf-8")
    (cache_real / "mod.cpython-311.pyc").unlink()
    r = run(fake / "install.py", "--target", ftarget)
    outside_pkg = tmp / "outside-pkg"; outside_pkg.mkdir()
    cache_real3 = tmp / "cache-real3"; cache_real3.mkdir()
    (cache_real3 / "mod.cpython-311.pyc").write_text("linked bytecode\n", encoding="utf-8")
    (outside_pkg / "__pycache__").symlink_to(cache_real3, target_is_directory=True)
    (outside_pkg / "mod.py").write_text("old\n", encoding="utf-8")
    shutil.rmtree(ftarget / "demo" / "pkg"); (ftarget / "demo" / "pkg").symlink_to(outside_pkg, target_is_directory=True)
    (fake / "skills" / "demo" / "pkg" / "mod.py").write_text("pm2\n", encoding="utf-8")
    r = run(fake / "install.py", "--target", ftarget)
    ok_z4 = (r.returncode == 0 and "INSTALL: OK" in r.stdout
        and (ftarget / "demo" / "pkg").is_dir() and not (ftarget / "demo" / "pkg").is_symlink()
        and (ftarget / "demo" / "pkg" / "mod.py").read_text(encoding="utf-8") == "pm2\n"
        and (cache_real3 / "mod.cpython-311.pyc").is_file())
    check("install source and ancestor links", ok_z3 and ok_z4)
    # 61. install script: blocked folder skips inspection, broken cache link kept, pyc directory stops
    (fake2 / "skills" / "ccc").unlink(); (fake2 / "skills" / "ddd").unlink()
    shutil.rmtree(t2 / "bbb" / "blk2" / "__pycache__")
    r = run(fake2 / "install.py", "--target", t2)
    (fake2 / "skills" / "eee").mkdir()
    (fake2 / "skills" / "eee" / "mod.py").write_text("e1\n", encoding="utf-8")
    r = run(fake2 / "install.py", "--target", t2)
    outside_eee = tmp / "outside-eee"; outside_eee.mkdir()
    cache_real4 = tmp / "cache-real4"; cache_real4.mkdir()
    (cache_real4 / "mod.cpython-311.pyc").write_text("linked bytecode\n", encoding="utf-8")
    (outside_eee / "__pycache__").symlink_to(cache_real4, target_is_directory=True)
    (outside_eee / "mod.py").write_text("old\n", encoding="utf-8")
    shutil.rmtree(t2 / "eee"); (t2 / "eee").symlink_to(outside_eee, target_is_directory=True)
    (fake2 / "skills" / "eee" / "mod.py").write_text("e2\n", encoding="utf-8")
    r = run(fake2 / "install.py", "--target", t2)
    ok_e1 = (r.returncode == 0 and "INSTALL: OK" in r.stdout
        and (t2 / "eee").is_dir() and not (t2 / "eee").is_symlink()
        and (t2 / "eee" / "mod.py").read_text(encoding="utf-8") == "e2\n"
        and (cache_real4 / "mod.cpython-311.pyc").is_file())
    (ftarget / "demo" / "__pycache__").unlink(); (ftarget / "demo" / "__pycache__").symlink_to(tmp / "gone")
    r = run(fake / "install.py", "--target", ftarget, "--check")
    ok_e2 = r.returncode == 0 and "INSTALL CHECK: OK" in r.stdout
    r = run(fake / "install.py", "--target", ftarget)
    ok_e2 = ok_e2 and r.returncode == 0 and (ftarget / "demo" / "__pycache__").is_symlink()
    (ftarget / "demo" / "__pycache__").unlink(); (ftarget / "demo" / "__pycache__").mkdir()
    (ftarget / "demo" / "__pycache__" / "mod.cpython-311.pyc").mkdir()
    (fake / "skills" / "demo" / "mod.py").write_text("v5\n", encoding="utf-8")
    r = run(fake / "install.py", "--target", ftarget)
    ok_e3 = (r.returncode == 1 and "stopped" in r.stdout
        and (ftarget / "demo" / "mod.py").read_text(encoding="utf-8") == "v4\n")
    check("install cache link edges", ok_e1 and ok_e2 and ok_e3)
    # 62. install script: a plain __pycache__ file is kept, a linked skills root stops, unreadable source stops preflight
    shutil.rmtree(ftarget / "demo" / "__pycache__")
    r = run(fake / "install.py", "--target", ftarget)
    (ftarget / "demo" / "__pycache__").write_text("not a dir\n", encoding="utf-8")
    r = run(fake / "install.py", "--target", ftarget, "--check")
    ok_f1 = r.returncode == 0 and "INSTALL CHECK: OK" in r.stdout
    r = run(fake / "install.py", "--target", ftarget)
    ok_f1 = ok_f1 and r.returncode == 0 and (ftarget / "demo" / "__pycache__").is_file()
    fake3 = tmp / "fake3"; (tmp / "fake3real" / "skills" / "demo").mkdir(parents=True)
    (tmp / "fake3real" / "skills" / "demo" / "x.txt").write_text("x\n", encoding="utf-8")
    fake3.mkdir(); shutil.copy2(REPO / "install.py", fake3 / "install.py")
    (fake3 / "skills").symlink_to(tmp / "fake3real" / "skills", target_is_directory=True)
    r = run(fake3 / "install.py", "--target", tmp / "fake3-target")
    ok_f2 = r.returncode == 1 and "symbolic link" in r.stdout and not (tmp / "fake3-target").exists()
    import socket as _socket
    _cwd = os.getcwd(); os.chdir(fake2 / "skills" / "bbb")
    _sock = _socket.socket(_socket.AF_UNIX); _sock.bind("sock.py"); _sock.close()
    os.chdir(_cwd)
    (fake2 / "skills" / "aaa" / "one.txt").write_text("a3\n", encoding="utf-8")
    r = run(fake2 / "install.py", "--target", t2)
    ok_f3 = (r.returncode == 1 and ("cannot read" in r.stdout or "special file" in r.stdout)
        and (t2 / "aaa" / "one.txt").read_text(encoding="utf-8") == "a2\n")
    (fake2 / "skills" / "bbb" / "sock.py").unlink()
    (fake2 / "skills" / "aaa" / "one.txt").write_text("a2\n", encoding="utf-8")
    check("install source guards", ok_f1 and ok_f2 and ok_f3)
    # 63. install script: special files are removed or replaced; source/target overlap stops
    _cwd = os.getcwd(); os.chdir(ftarget / "demo")
    _sock = _socket.socket(_socket.AF_UNIX); _sock.bind("junk.sock"); _sock.close()
    os.chdir(_cwd)
    r = run(fake / "install.py", "--target", ftarget, "--check")
    ok_g1 = r.returncode == 1
    r = run(fake / "install.py", "--target", ftarget)
    ok_g1 = ok_g1 and r.returncode == 0 and not (ftarget / "demo" / "junk.sock").exists()
    r = run(fake / "install.py", "--target", ftarget, "--check")
    ok_g1 = ok_g1 and r.returncode == 0
    (ftarget / "demo" / "baz").unlink(); os.chdir(ftarget / "demo")
    _sock = _socket.socket(_socket.AF_UNIX); _sock.bind("baz"); _sock.close()
    os.chdir(_cwd)
    r = run(fake / "install.py", "--target", ftarget)
    ok_g2 = (r.returncode == 0 and "INSTALL: OK" in r.stdout
        and (ftarget / "demo" / "baz").is_file() and (ftarget / "demo" / "baz").read_text(encoding="utf-8") == "v3 baz\n")
    r = subprocess.run([sys.executable, str(fake / "install.py")], cwd=fake / "skills" / "demo", capture_output=True, text=True)
    ok_g3 = r.returncode == 1 and ("overlap" in r.stdout or "inside the source" in r.stdout) and not (fake / "skills" / "demo" / ".agents").exists()
    check("install special files and overlap", ok_g1 and ok_g2 and ok_g3)
    # 64. install script: target inside source stops, source special file stops, bracket names match literally
    r = subprocess.run([sys.executable, str(fake2 / "install.py"), "--target", "skills/staging"], cwd=fake2, capture_output=True, text=True)
    ok_h1 = r.returncode == 1 and "inside the source" in r.stdout and not (fake2 / "skills" / "staging").exists()
    os.mkfifo(fake2 / "skills" / "aaa" / "pipe.py")
    r = run(fake2 / "install.py", "--target", t2)
    ok_h2 = r.returncode == 1 and "special file" in r.stdout
    (fake2 / "skills" / "aaa" / "pipe.py").unlink()
    (fake / "skills" / "demo" / "br[1].py").write_text("b1\n", encoding="utf-8")
    r = run(fake / "install.py", "--target", ftarget)
    cache_dir = ftarget / "demo" / "__pycache__"
    if cache_dir.is_file():
        cache_dir.unlink()
    cache_dir.mkdir(exist_ok=True)
    (cache_dir / "br[1].cpython-311.pyc").write_text("own\n", encoding="utf-8")
    (cache_dir / "br1.cpython-311.pyc").write_text("decoy\n", encoding="utf-8")
    (fake / "skills" / "demo" / "br[1].py").write_text("b2\n", encoding="utf-8")
    r = run(fake / "install.py", "--target", ftarget)
    ok_h3 = (r.returncode == 0 and "INSTALL: OK" in r.stdout
        and not (cache_dir / "br[1].cpython-311.pyc").exists()
        and (cache_dir / "br1.cpython-311.pyc").is_file())
    check("install root overlap and literals", ok_h1 and ok_h2 and ok_h3)
    # 65. install script: a circular link as the target skill folder is replaced, not a crash
    t3 = tmp / "t3"; t3.mkdir(); (t3 / "aaa").symlink_to(t3 / "aaa")
    r = run(fake2 / "install.py", "--target", t3)
    ok_i1 = (r.returncode == 0 and "INSTALL: OK" in r.stdout
        and (t3 / "aaa").is_dir() and not (t3 / "aaa").is_symlink()
        and (t3 / "aaa" / "one.txt").read_text(encoding="utf-8") == "a2\n")
    check("install circular target link", ok_i1)
    # 66. install script: another module's cache is neither a conflict nor deleted
    cache_dir2 = t3 / "aaa" / "__pycache__"; cache_dir2.mkdir()
    (cache_dir2 / "one.extra.cpython-311.pyc").symlink_to(cache_real)
    (fake2 / "skills" / "aaa" / "one.txt").write_text("a3\n", encoding="utf-8")
    (fake2 / "skills" / "aaa" / "one.py").write_text("x = 1\n", encoding="utf-8")
    r = run(fake2 / "install.py", "--target", t3)
    (cache_dir2 / "one.cpython-311.pyc").write_text("own cache\n", encoding="utf-8")
    (fake2 / "skills" / "aaa" / "one.py").write_text("x = 2\n", encoding="utf-8")
    r = run(fake2 / "install.py", "--target", t3)
    ok_j1 = (r.returncode == 0 and "INSTALL: OK" in r.stdout
        and (cache_dir2 / "one.extra.cpython-311.pyc").is_symlink()
        and not (cache_dir2 / "one.cpython-311.pyc").exists())
    (fake2 / "skills" / "aaa" / "one.txt").write_text("a2\n", encoding="utf-8")
    (fake2 / "skills" / "aaa" / "one.py").unlink()
    check("install own cache only", ok_j1)
    # 67. plan boundary: recorded via mark, preserved on refresh, status flags out-of-boundary files
    c = tmp / "plan-boundary"; shutil.copytree(EXAMPLE, c, ignore=shutil.ignore_patterns("__pycache__"))
    run(PLAN, "create", c / "specs", c / "impl", "auth", "--domain", "auth")
    run(PLAN, "mark", c / "specs", "auth", "SPEC-AUTH-001", "in_progress", "--boundary", "src/auth")
    run(PLAN, "mark", c / "specs", "auth", "SPEC-AUTH-001", "done", "--files", "src/auth/login.py", "--evidence", "pytest: all passed")
    run(PLAN, "create", c / "specs", c / "impl", "auth", "--domain", "auth")
    plan_md = (c / "specs/yaml/_plans/auth.plan.md").read_text(encoding="utf-8")
    line1 = next((l for l in plan_md.splitlines() if "SPEC-AUTH-001" in l), "")
    ok1 = "boundary: src/auth" in line1
    r = run(PLAN, "status", c / "specs", c / "impl", "auth")
    ok2 = "BOUNDARY VIOLATION" not in r.stdout
    run(PLAN, "mark", c / "specs", "auth", "SPEC-AUTH-002", "done", "--files", "src/users/repo.py", "--boundary", "src/auth", "--evidence", "pytest: all passed")
    r = run(PLAN, "status", c / "specs", c / "impl", "auth")
    ok3 = r.returncode == 1 and "BOUNDARY VIOLATION" in r.stdout and "SPEC-AUTH-002" in r.stdout
    check("plan boundary record/preserve/violation", ok1 and ok2 and ok3)
    # 68. plan evidence: recorded via mark, preserved on refresh, status flags done without evidence
    c = tmp / "plan-evidence"; shutil.copytree(EXAMPLE, c, ignore=shutil.ignore_patterns("__pycache__"))
    run(PLAN, "create", c / "specs", c / "impl", "auth", "--domain", "auth")
    run(PLAN, "mark", c / "specs", "auth", "SPEC-AUTH-001", "done", "--files", "src/auth/login.py", "--evidence", "pytest tests/test_login.py: 12 passed")
    run(PLAN, "create", c / "specs", c / "impl", "auth", "--domain", "auth")
    plan_md = (c / "specs/yaml/_plans/auth.plan.md").read_text(encoding="utf-8")
    line1 = next((l for l in plan_md.splitlines() if "SPEC-AUTH-001" in l), "")
    ok1 = "evidence: pytest" in line1
    r = run(PLAN, "status", c / "specs", c / "impl", "auth")
    ok2 = r.returncode == 0 and "NO EVIDENCE" not in r.stdout
    run(PLAN, "mark", c / "specs", "auth", "SPEC-AUTH-002", "done", "--files", "src/users/repo.py")
    r = run(PLAN, "status", c / "specs", c / "impl", "auth")
    ok3 = r.returncode == 1 and "NO EVIDENCE" in r.stdout and "SPEC-AUTH-002" in r.stdout
    check("plan evidence record/preserve/missing", ok1 and ok2 and ok3)
    # 69. data constraints: standard keys render with Japanese labels; guidance in templates/docs
    c = tmp / "data-constraints"; shutil.copytree(EXAMPLE, c, ignore=shutil.ignore_patterns("__pycache__"))
    dp69 = c / "specs/yaml/data/logical/DATA-USER-001.yaml"
    dt69 = dp69.read_text(encoding="utf-8")
    dt69 = dt69.replace("description: ログインIDとして使うメールアドレス }", "description: ログインIDとして使うメールアドレス, min_length: 3, max_length: 254, pattern: '^[^@]+@[^@]+$' }")
    dt69 = dt69.replace("description: 連続ログイン失敗回数 }", "description: 連続ログイン失敗回数, min: 0, max: 999, constraint: ロック中は数えない }")
    dp69.write_text(dt69, encoding="utf-8")
    run(BLD / "build.py", c / "specs")
    book69 = (c / "specs/markdown/data/logical/DATA-USER-001.md").read_text(encoding="utf-8")
    ok1 = "| 名前 | 型 | 必須 | 一意 | パターン | 最小文字数 | 最大文字数 | 最小 | 最大 | 制約 | 説明 |" in book69 and "| ^[^@]+@[^@]+$ | 3 | 254 |" in book69
    ok2 = "| 0 | 999 | ロック中は数えない |" in book69
    tpl69 = (SKILLS / "tora-author" / "templates" / "data.yaml").read_text(encoding="utf-8")
    tpl69b = (SKILLS / "tora-project-init" / "assets" / "scaffold" / "specs" / "yaml" / "_templates" / "data.yaml").read_text(encoding="utf-8")
    ok3 = "min_length" in tpl69 and "constraint" in tpl69 and tpl69 == tpl69b
    wo69 = (SKILLS / "tora-author" / "references" / "writing-others.md").read_text(encoding="utf-8")
    cl69 = (SKILLS / "tora-author" / "references" / "clarify.md").read_text(encoding="utf-8")
    hr69 = (SKILLS / "tora-author" / "references" / "hearing.md").read_text(encoding="utf-8")
    ok4 = "制約キー" in wo69 and "min_length" in wo69 and "データ項目（DATA）のフィールドに" in cl69 and "最小と最大と文字数" in hr69
    check("data constraint keys render + guidance", ok1 and ok2 and ok3 and ok4)
    # 70. policies: each POL gets its own file; empty and generic cases still build
    c = tmp / "policies-book"; shutil.copytree(EXAMPLE, c, ignore=shutil.ignore_patterns("__pycache__"))
    r = run(BLD / "build.py", c / "specs")
    gen70 = c / "specs/markdown"
    pol70p = gen70 / "policies/POL-0001.md"
    ok1 = r.returncode == 0 and pol70p.exists()
    heads70 = sum(p.read_text(encoding="utf-8").count("\nid: POL-0001\n") for p in gen70.rglob("*.md"))
    ok2 = heads70 == 1
    c = tmp / "policies-empty"; shutil.copytree(EXAMPLE, c, ignore=shutil.ignore_patterns("__pycache__"))
    for f in (c / "specs/yaml/policies").glob("*.yaml"):
        f.unlink()
    dec70 = c / "specs/yaml/decisions/DEC-0001.yaml"
    dec70.write_text(dec70.read_text(encoding="utf-8").replace(", POL-0001]", "]"), encoding="utf-8")
    r = run(BLD / "build.py", c / "specs")
    ok3 = r.returncode == 0 and not list((c / "specs/markdown").rglob("POL-*.md"))
    c = tmp / "policies-generic"; shutil.copytree(EXAMPLE, c, ignore=shutil.ignore_patterns("__pycache__"))
    pj70 = c / "specs/yaml/_project/project.yaml"
    pj70.write_text(pj70.read_text(encoding="utf-8").replace("profile: web", "profile: generic"), encoding="utf-8")
    r = run(BLD / "build.py", c / "specs")
    ok4 = r.returncode == 0 and (c / "specs/markdown/policies/POL-0001.md").exists()
    check("policies files/empty/generic", ok1 and ok2 and ok3 and ok4)
    # 73. plan --only: narrows to targets plus upstream context, preserved on refresh, unknown IDs error
    c = tmp / "plan-only"; shutil.copytree(EXAMPLE, c, ignore=shutil.ignore_patterns("__pycache__"))
    r = run(PLAN, "create", c / "specs", c / "impl", "narrow", "--only", "SPEC-AUTH-001")
    plan73 = _yaml.safe_load((c / "specs/yaml/_plans/narrow.plan.yaml").read_text(encoding="utf-8"))
    st73 = {e["id"]: e["status"] for e in plan73["items"]}
    ok1 = r.returncode == 0 and st73.get("SPEC-AUTH-001") == "pending" and st73.get("REQ-AUTH-001") == "context" and "DATA-USER-001" not in st73
    ok2 = plan73["plan"]["scope"]["items"] == ["SPEC-AUTH-001"]
    run(PLAN, "mark", c / "specs", "narrow", "SPEC-AUTH-001", "done", "--evidence", "pytest: ok")
    r = run(PLAN, "create", c / "specs", c / "impl", "narrow")
    plan73 = _yaml.safe_load((c / "specs/yaml/_plans/narrow.plan.yaml").read_text(encoding="utf-8"))
    st73 = {e["id"]: e["status"] for e in plan73["items"]}
    ok3 = r.returncode == 0 and "DATA-USER-001" not in st73 and st73.get("SPEC-AUTH-001") == "done"
    r = run(PLAN, "create", c / "specs", c / "impl", "bad", "--only", "NOPE-999")
    ok4 = r.returncode == 1 and "NOPE-999" in r.stdout
    du73 = c / "specs/yaml/data/logical/DATA-USER-001.yaml"
    du73.write_text(du73.read_text(encoding="utf-8").replace("domain: auth", "domain: user"), encoding="utf-8")
    run(PLAN, "create", c / "specs", c / "impl", "domplan", "--domain", "auth")
    run(PLAN, "create", c / "specs", c / "impl", "domplan")
    plan73 = _yaml.safe_load((c / "specs/yaml/_plans/domplan.plan.yaml").read_text(encoding="utf-8"))
    ok5 = plan73["plan"]["scope"]["domain"] == "auth" and all(e["id"] != "DATA-USER-001" for e in plan73["items"])
    run(PLAN, "create", c / "specs", c / "impl", "promote", "--only", "TEST-AUTH-001")
    plan73 = _yaml.safe_load((c / "specs/yaml/_plans/promote.plan.yaml").read_text(encoding="utf-8"))
    st73 = {e["id"]: e["status"] for e in plan73["items"]}
    run(PLAN, "create", c / "specs", c / "impl", "promote", "--only", "TEST-AUTH-001,SPEC-AUTH-001")
    plan73 = _yaml.safe_load((c / "specs/yaml/_plans/promote.plan.yaml").read_text(encoding="utf-8"))
    st73b = {e["id"]: e["status"] for e in plan73["items"]}
    ok6 = st73.get("SPEC-AUTH-001") == "context" and st73b.get("SPEC-AUTH-001") == "pending"
    check("plan --only narrow/context/preserve/unknown", ok1 and ok2 and ok3 and ok4 and ok5 and ok6)
    # 74. flow type: validates, renders in its file, plans as an implementation target, schema enforced
    c = tmp / "flow-type"; shutil.copytree(EXAMPLE, c, ignore=shutil.ignore_patterns("__pycache__"))
    r = run(VAL / "validate.py", c / "specs")
    ok1 = r.returncode == 0 and "items: 29" in r.stdout and "'flow': 1" in r.stdout
    book74 = (EXAMPLE / "specs/markdown/flows/auth/FLOW-AUTH-001.md").read_text(encoding="utf-8")
    ok2 = "id: FLOW-AUTH-001" in book74 and "引渡し条件" in book74
    r = run(PLAN, "create", c / "specs", c / "impl", "flowplan", "--only", "FLOW-AUTH-001")
    plan74 = _yaml.safe_load((c / "specs/yaml/_plans/flowplan.plan.yaml").read_text(encoding="utf-8"))
    st74 = {e["id"]: e["status"] for e in plan74["items"]}
    ok3 = r.returncode == 0 and st74.get("FLOW-AUTH-001") == "pending" and st74.get("REQ-AUTH-002") == "context"
    bad74 = c / "specs/yaml/flows/auth/FLOW-AUTH-002.yaml"
    bad74.write_text("id: FLOW-AUTH-002\ntype: flow\ntitle: 不完全なフロー\ndomain: auth\ncomponent: common\nstatus: draft\nversion: 0.1\nowner: t\nlinks: {upstream: [], downstream: []}\ndescription: x\nrationale: x\n", encoding="utf-8")
    r = run(VAL / "validate.py", c / "specs")
    ok4 = r.returncode == 1 and "FLOW-AUTH-002" in r.stdout
    check("flow type validate/build/plan/schema", ok1 and ok2 and ok3 and ok4)
    # 75. deployment type: validates, renders in its file, plans as an implementation target, schema enforced
    c = tmp / "deployment-type"; shutil.copytree(EXAMPLE, c, ignore=shutil.ignore_patterns("__pycache__"))
    r = run(VAL / "validate.py", c / "specs")
    ok1 = r.returncode == 0 and "items: 29" in r.stdout and "'deployment': 1" in r.stdout
    book75 = (EXAMPLE / "specs/markdown/deployments/auth/DEP-AUTH-001.md").read_text(encoding="utf-8")
    ok2 = "id: DEP-AUTH-001" in book75 and "昇格経路" in book75 and "切り戻し" in book75
    r = run(PLAN, "create", c / "specs", c / "impl", "depplan", "--only", "DEP-AUTH-001")
    plan75 = _yaml.safe_load((c / "specs/yaml/_plans/depplan.plan.yaml").read_text(encoding="utf-8"))
    st75 = {e["id"]: e["status"] for e in plan75["items"]}
    ok3 = r.returncode == 0 and st75.get("DEP-AUTH-001") == "pending" and st75.get("DES-AUTH-001") == "context"
    bad75 = c / "specs/yaml/deployments/auth/DEP-AUTH-002.yaml"
    bad75.write_text("id: DEP-AUTH-002\ntype: deployment\ntitle: 不完全なデプロイ\ndomain: auth\ncomponent: common\nstatus: draft\nversion: 0.1\nowner: t\nlinks: {upstream: [], downstream: []}\ndescription: x\nrationale: x\n", encoding="utf-8")
    r = run(VAL / "validate.py", c / "specs")
    ok4 = r.returncode == 1 and "DEP-AUTH-002" in r.stdout
    check("deployment type validate/build/plan/schema", ok1 and ok2 and ok3 and ok4)
    # 76. operation type: validates, renders in its file, plans as an implementation target, schema enforced, verifiable gate
    c = tmp / "operation-type"; shutil.copytree(EXAMPLE, c, ignore=shutil.ignore_patterns("__pycache__"))
    r = run(VAL / "validate.py", c / "specs")
    ok1 = r.returncode == 0 and "items: 29" in r.stdout and "'operation': 1" in r.stdout
    book76 = (EXAMPLE / "specs/markdown/operations/auth/OPS-AUTH-001.md").read_text(encoding="utf-8")
    ok2 = "id: OPS-AUTH-001" in book76 and "完了判定" in book76 and "開始・観測条件" in book76
    r = run(PLAN, "create", c / "specs", c / "impl", "opsplan", "--only", "OPS-AUTH-001")
    plan76 = _yaml.safe_load((c / "specs/yaml/_plans/opsplan.plan.yaml").read_text(encoding="utf-8"))
    st76 = {e["id"]: e["status"] for e in plan76["items"]}
    ok3 = r.returncode == 0 and st76.get("OPS-AUTH-001") == "pending" and st76.get("DATA-USER-001") == "context"
    ops2 = c / "specs/yaml/operations/auth/OPS-AUTH-002.yaml"
    ops2.write_text("id: OPS-AUTH-002\ntype: operation\ntitle: 問い合わせ窓口\ndomain: auth\ncomponent: common\nstatus: approved\napproved_by: t\napproved_at: 2026-11-20\nversion: 1.0\nowner: t\nlinks: {upstream: [], downstream: []}\ndescription: x\nrationale: x\ntargets: [問い合わせ窓口]\ntrigger_condition: 利用者から問い合わせがあった場合\nresponders: 運用担当\nprerequisites: 特になし\nsteps:\n  - { action: 問い合わせを受ける, confirm: 内容を記録したこと }\ncompletion: 回答を送ったこと\nverifiable: false\nopen_questions: []\n", encoding="utf-8")
    r = run(VAL / "validate.py", c / "specs")
    ok4 = r.returncode == 0 and "OPS-AUTH-002: approved operation has no downstream test" not in r.stdout
    rc76 = run(VAL / "checkup.py", c / "specs")
    seg76 = rc76.stdout.split("## 承認済みテストに届いていない項目", 1)[-1].split("## ", 1)[0] if "## 承認済みテストに届いていない項目" in rc76.stdout else ""
    ok4 = ok4 and "OPS-AUTH-002" not in seg76
    ops2.write_text(ops2.read_text(encoding="utf-8").replace("verifiable: false", "verifiable: true"), encoding="utf-8")
    r = run(VAL / "validate.py", c / "specs")
    ok5 = r.returncode == 0 and "OPS-AUTH-002: approved operation has no downstream test" in r.stdout
    ops2.write_text(ops2.read_text(encoding="utf-8").replace("verifiable: true\n", ""), encoding="utf-8")
    r = run(VAL / "validate.py", c / "specs")
    ok7 = r.returncode == 0 and "OPS-AUTH-002: approved operation has no downstream test" in r.stdout
    ops2.unlink()
    bad76 = c / "specs/yaml/operations/auth/OPS-AUTH-003.yaml"
    bad76.write_text("id: OPS-AUTH-003\ntype: operation\ntitle: 不完全な運用\ndomain: auth\ncomponent: common\nstatus: draft\nversion: 0.1\nowner: t\nlinks: {upstream: [], downstream: []}\ndescription: x\nrationale: x\n", encoding="utf-8")
    r = run(VAL / "validate.py", c / "specs")
    ok6 = r.returncode == 1 and "OPS-AUTH-003" in r.stdout
    check("operation type validate/build/plan/schema/verifiable", ok1 and ok2 and ok3 and ok4 and ok5 and ok6 and ok7)
    # 77. systems registry: rendered, participants resolve, unknown system fails, unreferenced system reported, init deploys
    c = tmp / "systems"; shutil.copytree(EXAMPLE, c, ignore=shutil.ignore_patterns("__pycache__"))
    r = run(BLD / "build.py", c / "specs")
    sys77p = c / "specs/markdown/_project/systems.md"
    sys77 = sys77p.read_text(encoding="utf-8") if sys77p.exists() else ""
    ok1 = r.returncode == 0 and sys77.startswith("# 連携システム一覧\n") and "auth-api" in sys77
    iff = next((c / "specs/yaml").rglob("IF-AUTH-001.yaml"))
    iff.write_text(iff.read_text(encoding="utf-8").replace("system: auth-web", "system: auth-unknown"), encoding="utf-8")
    r = run(VAL / "validate.py", c / "specs")
    ok2 = r.returncode == 1 and "unknown system" in r.stdout
    iff.write_text(iff.read_text(encoding="utf-8").replace("system: auth-unknown", "system: auth-web"), encoding="utf-8")
    syf = c / "specs/yaml/_project/systems.yaml"
    syf.write_text(syf.read_text(encoding="utf-8") + "  - { system_id: legacy-batch, name: 旧バッチシステム, provider: 自社, owner_dept: 開発チーム, contact: 窓口, status: 利用中 }\n", encoding="utf-8")
    r = run(VAL / "checkup.py", c / "specs")
    ok3 = r.returncode == 0 and "legacy-batch" in _sections(r.stdout).get("参照されていない登録簿", "")
    proj = tmp / "init7"; run(INIT, proj)
    ok4 = (proj / "specs/yaml/_project/systems.yaml").exists()
    check("systems registry + participants", ok1 and ok2 and ok3 and ok4)
    # 78. data authority + interface completion/delivery: resolve, unknown references fail, rendered
    c = tmp / "authority"; shutil.copytree(EXAMPLE, c, ignore=shutil.ignore_patterns("__pycache__"))
    r = run(VAL / "validate.py", c / "specs")
    ok1 = r.returncode == 0
    gen78 = EXAMPLE / "specs/markdown"
    b1 = (gen78 / "data/logical/DATA-USER-001.md").read_text(encoding="utf-8")
    b3 = (gen78 / "interfaces/IF-AUTH-001.md").read_text(encoding="utf-8")
    bops = (gen78 / "operations/auth/OPS-AUTH-001.md").read_text(encoding="utf-8")
    ok2 = "正本と訂正経路" in b1 and "正本システム" in b1 and "業務完了の意味" in b3 and "配送の保証" in b3 and "完了判定" in bops
    df = next((c / "specs/yaml").rglob("DATA-USER-001.yaml"))
    df.write_text(df.read_text(encoding="utf-8").replace("system_ref: auth-api", "system_ref: auth-unknown"), encoding="utf-8")
    r = run(VAL / "validate.py", c / "specs")
    ok3 = r.returncode == 1 and "authority references unknown system" in r.stdout
    df.write_text(df.read_text(encoding="utf-8").replace("system_ref: auth-unknown", "system_ref: auth-api").replace("write_via_ref: IF-AUTH-001", "write_via_ref: IF-AUTH-999"), encoding="utf-8")
    r = run(VAL / "validate.py", c / "specs")
    ok4 = r.returncode == 1 and "authority references unknown item" in r.stdout
    df.write_text(df.read_text(encoding="utf-8").replace("write_via_ref: IF-AUTH-999", "write_via_ref: TEST-AUTH-001"), encoding="utf-8")
    r = run(VAL / "validate.py", c / "specs")
    ok5 = r.returncode == 1 and "is not an interface or flow item" in r.stdout
    df.write_text(df.read_text(encoding="utf-8").replace("write_via_ref: TEST-AUTH-001", "write_via_ref: FLOW-AUTH-001"), encoding="utf-8")
    r = run(VAL / "validate.py", c / "specs")
    ok6 = r.returncode == 0
    check("data authority + interface completion/delivery", ok1 and ok2 and ok3 and ok4 and ok5 and ok6)
    # 79. interface mapping + lifecycle: references resolve, unknown references fail, rendered
    c = tmp / "if-extra"; shutil.copytree(EXAMPLE, c, ignore=shutil.ignore_patterns("__pycache__"))
    r = run(VAL / "validate.py", c / "specs")
    ok1 = r.returncode == 0
    b3 = (EXAMPLE / "specs/markdown/interfaces/IF-AUTH-001.md").read_text(encoding="utf-8")
    ok2 = "契約の状態と期間" in b3 and "契約バージョン" in b3
    ifp = next((c / "specs/yaml").rglob("IF-AUTH-001.yaml"))
    txt = ifp.read_text(encoding="utf-8")
    txt += "mapping:\n  source_ref: DATA-USER-001\n  target_ref: DATA-USER-001\n  key_fields: [email]\n  conversion: そのまま対応させる\n  unmatched: エラーにする\n  multiple: エラーにする\n"
    ifp.write_text(txt, encoding="utf-8")
    r = run(VAL / "validate.py", c / "specs")
    ok3 = r.returncode == 0
    ifp.write_text(txt.replace("target_ref: DATA-USER-001", "target_ref: DATA-USER-999"), encoding="utf-8")
    r = run(VAL / "validate.py", c / "specs")
    ok4 = r.returncode == 1 and "mapping references unknown item" in r.stdout
    ifp.write_text(txt.replace("valid_from: 2026-11-20", "valid_from: 2026-11-20\n  successor_ref: IF-AUTH-999"), encoding="utf-8")
    r = run(VAL / "validate.py", c / "specs")
    ok5 = r.returncode == 1 and "lifecycle references unknown item" in r.stdout
    ifp.write_text(txt.replace("source_ref: DATA-USER-001", "source_ref: SPEC-AUTH-001"), encoding="utf-8")
    r = run(VAL / "validate.py", c / "specs")
    ok6 = r.returncode == 1 and "is not a data item" in r.stdout
    ifp.write_text(txt.replace("valid_from: 2026-11-20", "valid_from: 2026-11-20\n  successor_ref: IF-AUTH-001"), encoding="utf-8")
    r = run(VAL / "validate.py", c / "specs")
    ok7 = r.returncode == 1 and "must not be the item itself" in r.stdout
    ifp.write_text(txt.replace("valid_from: 2026-11-20", "valid_from: 2026-11-20\n  successor_ref: TEST-AUTH-001"), encoding="utf-8")
    r = run(VAL / "validate.py", c / "specs")
    ok8 = r.returncode == 1 and "is not an interface item" in r.stdout
    ifp.write_text(txt, encoding="utf-8")
    r = run(BLD / "build.py", c / "specs")
    cb3 = (c / "specs/markdown/interfaces/IF-AUTH-001.md").read_text(encoding="utf-8")
    ok9 = r.returncode == 0 and "項目対応" in cb3 and "変換規則" in cb3 and "照合キー" in cb3
    check("interface mapping + lifecycle", ok1 and ok2 and ok3 and ok4 and ok5 and ok6 and ok7 and ok8 and ok9)
    # 80. metrics registry: rendered, references resolve, unknown event fails, unreferenced reported, init deploys
    c = tmp / "metrics"; shutil.copytree(EXAMPLE, c, ignore=shutil.ignore_patterns("__pycache__"))
    r = run(BLD / "build.py", c / "specs")
    met80p = c / "specs/markdown/_project/metrics.md"
    met80 = met80p.read_text(encoding="utf-8") if met80p.exists() else ""
    ok1 = r.returncode == 0 and met80.startswith("# 計測イベント一覧\n") and "auth.login_succeeded" in met80
    sf = next((c / "specs/yaml").rglob("SPEC-AUTH-001.yaml"))
    sf.write_text(sf.read_text(encoding="utf-8").replace("auth.login_succeeded", "auth.unknown_event"), encoding="utf-8")
    r = run(VAL / "validate.py", c / "specs")
    ok2 = r.returncode == 1 and "unknown metric" in r.stdout
    sf.write_text(sf.read_text(encoding="utf-8").replace("auth.unknown_event", "auth.login_succeeded"), encoding="utf-8")
    mf = c / "specs/yaml/_project/metrics.yaml"
    mf.write_text(mf.read_text(encoding="utf-8") + "  - { name: auth.unused_event, meaning: 使われていないイベント, trigger: なし, source: クライアント, properties: [], counting: 数える }\n", encoding="utf-8")
    r = run(VAL / "checkup.py", c / "specs")
    ok3 = r.returncode == 0 and "auth.unused_event" in _sections(r.stdout).get("参照されていない登録簿", "")
    proj = tmp / "init8"; run(INIT, proj)
    ok4 = (proj / "specs/yaml/_project/metrics.yaml").exists()
    check("metrics registry", ok1 and ok2 and ok3 and ok4)
    # 81. calendars registry: rendered, job reference resolves, unknown calendar fails, unreferenced reported, init deploys
    c = tmp / "calendars"; shutil.copytree(EXAMPLE, c, ignore=shutil.ignore_patterns("__pycache__"))
    r = run(BLD / "build.py", c / "specs")
    cal81p = c / "specs/markdown/_project/calendars.md"
    cal81 = cal81p.read_text(encoding="utf-8") if cal81p.exists() else ""
    ok1 = r.returncode == 0 and cal81.startswith("# 営業日カレンダー一覧\n") and "jp-business" in cal81
    jf81 = next((c / "specs/yaml").rglob("JOB-AUTH-002.yaml"))
    jf81.write_text(jf81.read_text(encoding="utf-8").replace("calendar_ref: jp-business", "calendar_ref: unknown-cal"), encoding="utf-8")
    r = run(VAL / "validate.py", c / "specs")
    ok2 = r.returncode == 1 and "unknown calendar" in r.stdout
    jf81.write_text(jf81.read_text(encoding="utf-8").replace("calendar_ref: unknown-cal", "calendar_ref: jp-business"), encoding="utf-8")
    cf81 = c / "specs/yaml/_project/calendars.yaml"
    cf81.write_text(cf81.read_text(encoding="utf-8") + "  - { calendar_id: legacy-cal, version: \"2025\", name: 旧カレンダー, holidays: 土日, exceptions: なし, valid_from: 2025-01-01, valid_to: 2025-12-31 }\n", encoding="utf-8")
    r = run(VAL / "checkup.py", c / "specs")
    ok3 = r.returncode == 0 and "legacy-cal" in _sections(r.stdout).get("参照されていない登録簿", "")
    proj = tmp / "init9"; run(INIT, proj)
    ok4 = (proj / "specs/yaml/_project/calendars.yaml").exists()
    c = tmp / "calendars2"; shutil.copytree(EXAMPLE, c, ignore=shutil.ignore_patterns("__pycache__"))
    cf81 = c / "specs/yaml/_project/calendars.yaml"
    base81 = cf81.read_text(encoding="utf-8")
    cf81.write_text(base81 + "  - { calendar_id: jp-business, version: \"2026\", name: 重複した行, holidays: 土日, exceptions: なし, valid_from: 2026-01-01, valid_to: 2026-12-31 }\n", encoding="utf-8")
    r = run(VAL / "validate.py", c / "specs")
    ok5 = r.returncode == 1 and "duplicate calendar" in r.stdout
    cf81.write_text(base81 + "  - { calendar_id: legacy-cal, version: \"2025\", name: 旧カレンダー, holidays: 土日, exceptions: なし, valid_from: 2025-01-01, valid_to: 2025-12-31 }\n  - { calendar_id: legacy-cal, version: \"2024\", name: 旧カレンダー, holidays: 土日, exceptions: なし, valid_from: 2024-01-01, valid_to: 2024-12-31 }\n", encoding="utf-8")
    r = run(VAL / "checkup.py", c / "specs")
    ok6 = r.returncode == 0 and _sections(r.stdout).get("参照されていない登録簿", "").count("legacy-cal") == 1
    cf81.unlink()
    r = run(VAL / "validate.py", c / "specs")
    ok7 = r.returncode == 1 and "unknown calendar" in r.stdout
    check("calendars registry", ok1 and ok2 and ok3 and ok4 and ok5 and ok6 and ok7)
    # 82. job structure: target/rerun/completion_check rendered and checked, job_dependencies checked, logs common_fields
    c = tmp / "jobstruct"; shutil.copytree(EXAMPLE, c, ignore=shutil.ignore_patterns("__pycache__"))
    r = run(BLD / "build.py", c / "specs")
    gen82 = c / "specs/markdown"
    job82 = (gen82 / "jobs/auth/JOB-AUTH-002.md").read_text(encoding="utf-8")
    logs82p = gen82 / "_project/logs.md"
    logs82 = logs82p.read_text(encoding="utf-8") if logs82p.exists() else ""
    ok1 = r.returncode == 0 and "処理対象" in job82 and "再実行" in job82 and "業務上の完了判定" in job82 and "実行ID" in logs82
    jf82 = next((c / "specs/yaml").rglob("JOB-AUTH-002.yaml"))
    orig82 = jf82.read_text(encoding="utf-8")
    # The sample JOB-AUTH-002 now declares a dependency of its own;
    # this fixture appends dependency variants, so start from the
    # file without its declared block to avoid a duplicate key.
    orig82 = "\n".join(l for l in orig82.splitlines() if not l.startswith("job_dependencies:") and "job_ref: JOB-AUTH-001, wait_for: 前月分" not in l) + "\n"
    jf82.write_text(orig82.replace("refs: [DATA-USER-001]", "refs: [JOB-AUTH-001]"), encoding="utf-8")
    r = run(VAL / "validate.py", c / "specs")
    ok2 = r.returncode == 1 and "not a specification or data" in r.stdout
    jf82.write_text(orig82 + "job_dependencies:\n  - { job_ref: JOB-AUTH-999, wait_for: 同じ業務日, condition: 完了していること }\n", encoding="utf-8")
    r = run(VAL / "validate.py", c / "specs")
    ok3 = r.returncode == 1 and "unknown item JOB-AUTH-999" in r.stdout
    jf82.write_text(orig82 + "job_dependencies:\n  - { job_ref: JOB-AUTH-001, wait_for: 対象月の最終処理回, condition: 業務上の完了判定を満たしていること }\n", encoding="utf-8")
    r = run(VAL / "validate.py", c / "specs")
    ok4 = r.returncode == 0
    lf82 = c / "specs/yaml/_project/logs.yaml"
    lf82.write_text(lf82.read_text(encoding="utf-8").replace("common_fields: [実行ID, 対象業務日, 入力版, 処理版, 出力識別子, 照合結果, 再実行元ID]", "common_fields: 実行ID"), encoding="utf-8")
    r = run(VAL / "validate.py", c / "specs")
    ok5 = r.returncode == 1 and "common_fields must be a list" in r.stdout
    jf82.write_text(orig82.replace("refs: [DATA-USER-001]", "refs: DATA-USER-001"), encoding="utf-8")
    r = run(VAL / "validate.py", c / "specs")
    ok6 = r.returncode == 1 and "refs must be a list" in r.stdout
    c = tmp / "jobstruct2"; shutil.copytree(EXAMPLE, c, ignore=shutil.ignore_patterns("__pycache__"))
    for yf in (c / "specs/yaml").rglob("*.yaml"):
        if yf.name == "logs.yaml":
            continue
        ytxt = yf.read_text(encoding="utf-8")
        if "log_events:" in ytxt:
            yf.write_text("\n".join(l for l in ytxt.splitlines() if not l.startswith("log_events:")) + "\n", encoding="utf-8")
    (c / "specs/yaml/_project/logs.yaml").write_text("common_fields: [実行ID, 対象業務日, 入力版, 処理版, 出力識別子, 照合結果, 再実行元ID]\nlogs: []\n", encoding="utf-8")
    r = run(BLD / "build.py", c / "specs")
    logs82bp = c / "specs/markdown/_project/logs.md"
    logs82b = logs82bp.read_text(encoding="utf-8") if logs82bp.exists() else ""
    ok7 = r.returncode == 0 and logs82b.startswith("# ログ一覧\n") and "実行ID" in logs82b
    check("job structure fields", ok1 and ok2 and ok3 and ok4 and ok5 and ok6 and ok7)
    # 83. deployment channels: store distribution states render and validate, minimum version via params
    c = tmp / "channels"; shutil.copytree(EXAMPLE, c, ignore=shutil.ignore_patterns("__pycache__"))
    df83 = next((c / "specs/yaml").rglob("DEP-AUTH-001.yaml"))
    df83.write_text(df83.read_text(encoding="utf-8").replace("uses_params: []", "uses_params: [app.min_version.ios]")
                    + "channels:\n  - { name: App Store, platform: iOS, store_review: 提出前に審査を受ける, availability: 審査通過後に取得開始, rollout: 段階公開は行わず一斉公開, recovery: 公開停止後も導入済みの版は動き続けるため、修正版の再提出で回復する }\n", encoding="utf-8")
    pf83 = c / "specs/yaml/_project/params.yaml"
    pf83.write_text(pf83.read_text(encoding="utf-8") + "  - { name: app.min_version.ios, value: 3.2.0, unit: '', description: iOS版の最低利用可能版 }\n", encoding="utf-8")
    r = run(VAL / "validate.py", c / "specs")
    ok1 = r.returncode == 0
    r = run(BLD / "build.py", c / "specs")
    b1 = (c / "specs/markdown/deployments/auth/DEP-AUTH-001.md").read_text(encoding="utf-8")
    ok2 = r.returncode == 0 and "配布経路" in b1 and "App Store" in b1 and "段階公開" in b1 and "審査: 提出前" in b1 and "取得開始: 審査通過後" in b1 and "停止後の回復策: 公開停止後" in b1
    check("deployment channels", ok1 and ok2)
    # 84. device state: SPEC os_permissions and DATA device_storage render and validate
    c = tmp / "device"; shutil.copytree(EXAMPLE, c, ignore=shutil.ignore_patterns("__pycache__"))
    sf84 = next((c / "specs/yaml").rglob("SPEC-AUTH-001.yaml"))
    sf84.write_text(sf84.read_text(encoding="utf-8") + "os_permissions:\n  - { permission_kind: カメラ, request_trigger: プロフィール画像の撮影を開始したとき, permission_scope: 撮影のみ（ライブラリへの保存は求めない）, when_denied: 撮影はできないが、登録済み画像の表示は可能, recheck_trigger: 設定アプリで許可が変更された後の次回起動時 }\n", encoding="utf-8")
    df84 = next((c / "specs/yaml").rglob("DATA-USER-001.yaml"))
    df84.write_text(df84.read_text(encoding="utf-8") + "device_storage:\n  migration: 旧版（1.x）からの直接更新では、端末内の下書きを新しい形式へ変換して引き継ぐ\n  restore: バックアップからの復元では、下書きは復元対象に含めない\n  erasure: ログアウト時に下書きと認証トークンを消去する\n", encoding="utf-8")
    r = run(VAL / "validate.py", c / "specs")
    ok1 = r.returncode == 0
    r = run(BLD / "build.py", c / "specs")
    gen84 = c / "specs/markdown"
    sp84 = (gen84 / "specifications/common/auth/SPEC-AUTH-001.md").read_text(encoding="utf-8")
    da84 = (gen84 / "data/logical/DATA-USER-001.md").read_text(encoding="utf-8")
    ok2 = r.returncode == 0 and "OS のアクセス許可" in sp84 and "カメラ" in sp84 and "再判定の契機" in sp84 and "端末保存" in da84 and "消去対象" in da84 and "ログアウト時に下書きと認証トークンを消去する" in da84
    check("device state fields", ok1 and ok2)
    # 85. versioned references: table_refs validation, table/save versions, applied versions render
    c = tmp / "versioned"; shutil.copytree(EXAMPLE, c, ignore=shutil.ignore_patterns("__pycache__"))
    df85 = next((c / "specs/yaml").rglob("DATA-USER-001.yaml"))
    df85.write_text(df85.read_text(encoding="utf-8") + "table_version: '2'\nsave_format:\n  format_version: '3'\n  readable_versions: 2 以降\n  written_version: '3'\n", encoding="utf-8")
    sf85 = next((c / "specs/yaml").rglob("SPEC-AUTH-001.yaml"))
    sf85.write_text(sf85.read_text(encoding="utf-8") + "table_refs:\n  - { ref: DATA-USER-001, version: '2', fixed_at: ログイン処理の開始時 }\n", encoding="utf-8")
    sc85 = next((c / "specs/yaml").rglob("SCR-AUTH-001.yaml"))
    sc85.write_text(sc85.read_text(encoding="utf-8") + "table_refs:\n  - { ref: DATA-USER-001, version: '2', fixed_at: 画面の表示時 }\n", encoding="utf-8")
    pf85 = next((c / "specs/yaml").rglob("DEP-AUTH-001.yaml"))
    pf85.write_text(pf85.read_text(encoding="utf-8") + "applied_versions:\n  - { subject: 認証ポリシーの配信, client_version: '3.2', server_version: '5.0', content_version: '7', audience: 全利用者, period: 2026-12-01 から, fixed_at: ログイン処理の開始時, granted_handling: 差し戻し前に配布済みのものはそのまま有効とする }\n", encoding="utf-8")
    r = run(VAL / "validate.py", c / "specs")
    ok1 = r.returncode == 0
    r = run(BLD / "build.py", c / "specs")
    gen85 = c / "specs/markdown"
    sp85t = (gen85 / "specifications/common/auth/SPEC-AUTH-001.md").read_text(encoding="utf-8")
    da85t = (gen85 / "data/logical/DATA-USER-001.md").read_text(encoding="utf-8")
    de85t = (gen85 / "deployments/auth/DEP-AUTH-001.md").read_text(encoding="utf-8")
    sc85t = (gen85 / "specifications/frontend/auth/SCR-AUTH-001.md").read_text(encoding="utf-8")
    ok2 = r.returncode == 0 and "参照する表" in sp85t and "表の版" in da85t and "セーブ形式" in da85t and "適用版" in de85t and "版の確定時点" in de85t and "参照する表" in sc85t
    sf85.write_text(sf85.read_text(encoding="utf-8").replace("ref: DATA-USER-001", "ref: SPEC-AUTH-002"), encoding="utf-8")
    r = run(VAL / "validate.py", c / "specs")
    ok3 = r.returncode != 0 and "table_refs" in r.stdout and "not a data item" in r.stdout
    sf85.write_text(sf85.read_text(encoding="utf-8").replace("ref: SPEC-AUTH-002", "ref: DATA-GAME-999"), encoding="utf-8")
    r = run(VAL / "validate.py", c / "specs")
    ok4 = r.returncode != 0 and "unknown item" in r.stdout
    sf85.write_text(sf85.read_text(encoding="utf-8").replace("table_refs:\n  - { ref: DATA-GAME-999, version: '2', fixed_at: ログイン処理の開始時 }\n", "table_refs: DATA-USER-001\n"), encoding="utf-8")
    r = run(VAL / "validate.py", c / "specs")
    ok5 = r.returncode != 0 and "table_refs must be a list" in r.stdout
    check("versioned references", ok1 and ok2 and ok3 and ok4 and ok5)
    # 86. realtime sync: IF realtime renders and validates
    c = tmp / "realtime"; shutil.copytree(EXAMPLE, c, ignore=shutil.ignore_patterns("__pycache__"))
    if86 = next((c / "specs/yaml").rglob("IF-AUTH-001.yaml"))
    if86.write_text(if86.read_text(encoding="utf-8") + "realtime:\n  decider: サーバーが入力の確定と結果の判定を行う\n  tick: 入力は送信時の tick 番号を持ち、その tick の入力として扱う\n  late_arrival: 対象の tick を過ぎた入力は破棄し、次の tick の状態で補正する\n  resync: 状態の不一致が続く場合は、サーバーの状態を正として再同期する\n", encoding="utf-8")
    r = run(VAL / "validate.py", c / "specs")
    ok1 = r.returncode == 0
    r = run(BLD / "build.py", c / "specs")
    b1 = (c / "specs/markdown/interfaces/IF-AUTH-001.md").read_text(encoding="utf-8")
    ok2 = r.returncode == 0 and "リアルタイム同期" in b1 and "確定主体" in b1 and "遅着時の扱い" in b1 and "再同期の条件" in b1
    check("realtime sync fields", ok1 and ok2)
    # 87. checkup suspect: downstream not updated after an upstream change is flagged
    r = run(VAL / "checkup.py", EXAMPLE / "specs")
    secs87 = _sections(r.stdout)
    ok1 = r.returncode == 0 and "（該当なし）" in secs87.get("上流の変更後に更新されていない下流（要再確認）", "")
    c = tmp / "suspect"; shutil.copytree(EXAMPLE, c, ignore=shutil.ignore_patterns("__pycache__"))
    rf87 = next((c / "specs/yaml").rglob("REQ-AUTH-001.yaml"))
    rf87.write_text(rf87.read_text(encoding="utf-8").replace("updated: 2026-11-20", "updated: 2026-12-01"), encoding="utf-8")
    r = run(VAL / "checkup.py", c / "specs")
    ok2 = r.returncode == 0 and "| SPEC-AUTH-001 | 2026-11-21 | REQ-AUTH-001 | 2026-12-01 |" in r.stdout
    check("checkup suspect downstream", ok1 and ok2)
    # 88. vague wording in rules: located warning with the rule id, no duplicate generic warning
    c = tmp / "vague-rules"; shutil.copytree(EXAMPLE, c, ignore=shutil.ignore_patterns("__pycache__"))
    sf88 = next((c / "specs/yaml").rglob("SPEC-AUTH-001.yaml"))
    sf88.write_text(sf88.read_text(encoding="utf-8").replace("パスワードが一致したとき、システムはログイン成功（result=ok）を返す",
                    "パスワードが一致したとき、システムは効率的にログイン成功（result=ok）を返す"), encoding="utf-8")
    r = run(VAL / "validate.py", c / "specs")
    ok1 = r.returncode == 0 and "SPEC-AUTH-001: possibly vague wording in rules E1: 効率的に" in r.stdout
    ok2 = r.stdout.count("SPEC-AUTH-001: possibly vague wording") == 1
    r = run(VAL / "validate.py", EXAMPLE / "specs")
    ok3 = r.returncode == 0 and "0 warnings" in r.stdout
    check("vague wording in rules", ok1 and ok2 and ok3)
    # 89. expanded vague words: located warning for rules text, generic warning elsewhere
    c = tmp / "vague-expanded"; shutil.copytree(EXAMPLE, c, ignore=shutil.ignore_patterns("__pycache__"))
    sf89 = next((c / "specs/yaml").rglob("SPEC-AUTH-001.yaml"))
    t89 = sf89.read_text(encoding="utf-8")
    t89 = t89.replace("パスワードが一致したとき、システムはログイン成功（result=ok）を返す",
                      "パスワードが一致したとき、システムは素早くログイン成功（result=ok）を返す")
    t89 = t89.replace("メールアドレスとパスワードを受け取り、認証結果を返す。",
                      "基本的にメールアドレスとパスワードを受け取り、認証結果を返す。")
    sf89.write_text(t89, encoding="utf-8")
    r = run(VAL / "validate.py", c / "specs")
    ok1 = r.returncode == 0 and "SPEC-AUTH-001: possibly vague wording in rules E1: 素早く" in r.stdout
    ok2 = "SPEC-AUTH-001: possibly vague wording: 基本的に" in r.stdout
    check("expanded vague words", ok1 and ok2)
    # 90. contract fields: postconditions (SPEC) and invariants (DATA/STATE) render in the item files
    gen90 = EXAMPLE / "specs/markdown"
    spec90 = (gen90 / "specifications/common/auth/SPEC-AUTH-001.md").read_text(encoding="utf-8")
    data90 = (gen90 / "data/logical/DATA-USER-001.md").read_text(encoding="utf-8")
    state90 = (gen90 / "states/auth/STATE-AUTH-001.md").read_text(encoding="utf-8")
    ok1 = "## 事後条件" in spec90 and "セッションが開始されていること" in spec90
    ok2 = (data90 + state90).count("## 不変条件") == 2 and "failed_count は0以上であること" in data90 + state90 and "セッションが新規に開始されないこと" in data90 + state90
    ok3 = "postconditions" in (SKILLS / "tora-author" / "templates" / "specification.yaml").read_text(encoding="utf-8") \
        and "invariants" in (SKILLS / "tora-author" / "templates" / "data.yaml").read_text(encoding="utf-8") \
        and "invariants" in (SKILLS / "tora-author" / "templates" / "state.yaml").read_text(encoding="utf-8")
    check("contract fields postconditions/invariants", ok1 and ok2 and ok3)
    # 91. legacy outputs (books, items folder, generated HTML) are removed on build
    c = tmp / "legacy-out"; shutil.copytree(EXAMPLE, c, ignore=shutil.ignore_patterns("__pycache__"))
    (c / "specs/markdown/01_system-spec.md").write_text("old book", encoding="utf-8")
    (c / "specs/markdown/index.json").write_text("{}", encoding="utf-8")
    items91 = c / "specs/markdown/items"; items91.mkdir(parents=True)
    (items91 / "SPEC-AUTH-001.md").write_text("old items output", encoding="utf-8")
    html91d = c / "specs/html/generated"; html91d.mkdir(parents=True)
    (html91d / "index.html").write_text("old html", encoding="utf-8")
    r = run(BLD / "build.py", c / "specs")
    gen91 = c / "specs/markdown"
    ok1 = r.returncode == 0 and not (gen91 / "01_system-spec.md").exists() and not (gen91 / "index.json").exists() \
        and not items91.exists() and not html91d.exists() and "legacy HTML output removed:" in r.stdout
    ok2 = (gen91 / "specifications/common/auth/SPEC-AUTH-001.md").exists() and (gen91 / "index.md").exists()
    check("legacy outputs removed on build", ok1 and ok2)
    # 93. checkup source maps: per-status counts and leftover pending/unconfirmed sections
    r = run(VAL / "checkup.py", EXAMPLE / "specs")
    ok1 = r.returncode == 0 and "## 原典の対応表" not in r.stdout
    c = tmp / "checkup-sourcemap"; shutil.copytree(EXAMPLE, c, ignore=shutil.ignore_patterns("__pycache__"))
    map93 = c / "specs/yaml/_plans/legacy.source-map.yaml"
    map93.write_text(
        "source: docs/legacy.md\n"
        "entries:\n"
        "  - section: \"1. ログイン\"\n"
        "    status: mapped\n"
        "    items: [SPEC-AUTH-001]\n"
        "  - section: \"2. 付録\"\n"
        "    status: out_of_scope\n"
        "    reason: 紐付けは不要なため\n"
        "  - section: \"3. 業務ルール\"\n"
        "    status: pending\n"
        "  - section: \"4. 障害時\"\n"
        "    status: unconfirmed\n", encoding="utf-8")
    r = run(VAL / "checkup.py", c / "specs")
    ok2 = r.returncode == 0 and "## 原典の対応表" in r.stdout and "### legacy.source-map.yaml" in r.stdout \
        and "- 節の数: 4（未対応 1 / 未確認 1 / 対応済み 1 / 対象外 1）" in r.stdout \
        and "  - 3. 業務ルール" in r.stdout and "  - 4. 障害時" in r.stdout
    map93.write_text(
        "source: docs/legacy.md\n"
        "entries:\n"
        "  - section: \"1. ログイン\"\n"
        "    status: mapped\n"
        "    items: [SPEC-AUTH-001]\n", encoding="utf-8")
    r = run(VAL / "checkup.py", c / "specs")
    ok3 = r.returncode == 0 and "- 未対応・未確認の節はない" in r.stdout
    map93.write_text("entries: [broken\n", encoding="utf-8")
    r = run(VAL / "checkup.py", c / "specs")
    ok4 = r.returncode == 0 and "（対応表を読み込めない、または形式が不正）" in r.stdout
    map93b = c / "specs/yaml/_plans/other.source-map.yaml"
    map93b.write_text(
        "source: docs/other.md\n"
        "entries:\n"
        "  - section: \"9. 謎\"\n"
        "    status: bogus\n"
        "  - \"ただの文字列\"\n", encoding="utf-8")
    r = run(VAL / "checkup.py", c / "specs")
    ok5 = r.returncode == 0 and "### other.source-map.yaml" in r.stdout \
        and "bogus 1" in r.stdout and "（不明） 1" in r.stdout
    map93b.write_text("entries: 42\n", encoding="utf-8")
    r = run(VAL / "checkup.py", c / "specs")
    ok6 = r.returncode == 0 and r.stdout.count("（対応表を読み込めない、または形式が不正）") >= 2
    check("checkup source maps", ok1 and ok2 and ok3 and ok4 and ok5 and ok6)
    # 95. checkup test coverage: approved items that cannot reach a test are listed
    r = run(VAL / "checkup.py", EXAMPLE / "specs")
    sec95 = r.stdout.split("## 承認済みテストに届いていない項目")[1].split("## ")[0] if "## 承認済みテストに届いていない項目" in r.stdout else ""
    ok1 = r.returncode == 0 and "（該当なし）" in sec95
    c = tmp / "checkup-testgap"; shutil.copytree(EXAMPLE, c, ignore=shutil.ignore_patterns("__pycache__"))
    (c / "specs/yaml/tests/auth/TEST-AUTH-006.yaml").unlink()
    def _link95(item_id, add):
        for f95 in (c / "specs/yaml").rglob("*.yaml"):
            if f"id: {item_id}" in f95.read_text(encoding="utf-8"):
                d95 = _yaml.safe_load(f95.read_text(encoding="utf-8"))
                d95["links"]["downstream"] = list(d95["links"].get("downstream") or []) + add
                f95.write_text(_yaml.safe_dump(d95, allow_unicode=True, sort_keys=False), encoding="utf-8")
                return
    r = run(VAL / "checkup.py", c / "specs")
    sec95 = r.stdout.split("## 承認済みテストに届いていない項目")[1].split("## ")[0] if "## 承認済みテストに届いていない項目" in r.stdout else ""
    ok2 = r.returncode == 0 and all(x in sec95 for x in ("JOB-AUTH-001", "JOB-AUTH-002", "PERM-AUTH-001", "STATE-AUTH-001")) \
        and "IF-AUTH-001" not in sec95 and "DATA-USER-001" not in sec95
    _link95("PERM-AUTH-001", ["TEST-AUTH-001"])
    _link95("JOB-AUTH-001", ["JOB-AUTH-002"])
    _link95("JOB-AUTH-002", ["JOB-AUTH-001", "NOPE-XXX-999"])
    (c / "specs/yaml/state-auth-099.yaml").write_text(
        "id: STATE-AUTH-099\ntype: state\ndomain: auth\nstatus: draft\ntitle: 下書きの状態\nversion: 0.1\nlinks: {upstream: [], downstream: []}\n", encoding="utf-8")
    r = run(VAL / "checkup.py", c / "specs")
    sec95 = r.stdout.split("## 承認済みテストに届いていない項目")[1].split("## ")[0] if "## 承認済みテストに届いていない項目" in r.stdout else ""
    ok3 = r.returncode == 0 and "PERM-AUTH-001" not in sec95 and "JOB-AUTH-001" in sec95 and "JOB-AUTH-002" in sec95 and "STATE-AUTH-099" not in sec95
    check("checkup test coverage", ok1 and ok2 and ok3)
    # 96. link cycles are validation errors (including self-links)
    def _link96(root, item_id, add):
        for f96 in (root / "specs/yaml").rglob("*.yaml"):
            if f"id: {item_id}" in f96.read_text(encoding="utf-8"):
                d96 = _yaml.safe_load(f96.read_text(encoding="utf-8"))
                d96["links"]["downstream"] = list(d96["links"].get("downstream") or []) + add
                f96.write_text(_yaml.safe_dump(d96, allow_unicode=True, sort_keys=False), encoding="utf-8")
                return
    c = tmp / "cycle"; shutil.copytree(EXAMPLE, c, ignore=shutil.ignore_patterns("__pycache__"))
    _link96(c, "JOB-AUTH-001", ["STATE-AUTH-001"])
    r = run(VAL / "validate.py", c / "specs")
    ok1 = r.returncode == 1 and "link cycle detected" in r.stdout and "STATE-AUTH-001" in r.stdout and "JOB-AUTH-001" in r.stdout
    c = tmp / "cycle-self"; shutil.copytree(EXAMPLE, c, ignore=shutil.ignore_patterns("__pycache__"))
    _link96(c, "PERM-AUTH-001", ["PERM-AUTH-001"])
    r = run(VAL / "validate.py", c / "specs")
    ok2 = r.returncode == 1 and "PERM-AUTH-001 -> PERM-AUTH-001" in r.stdout
    c = tmp / "cycle-multi"; shutil.copytree(EXAMPLE, c, ignore=shutil.ignore_patterns("__pycache__"))
    _link96(c, "JOB-AUTH-001", ["STATE-AUTH-001"])
    _link96(c, "PERM-AUTH-001", ["PERM-AUTH-001"])
    r = run(VAL / "validate.py", c / "specs")
    ok3 = r.returncode == 1 and r.stdout.count("link cycle detected") >= 2 and "PERM-AUTH-001 -> PERM-AUTH-001" in r.stdout
    check("link cycle check", ok1 and ok2 and ok3)

    # 97. source check records the source file digest and detects updates
    SC97 = VAL / "source_check.py"
    p97 = tmp / "src-check"
    (p97 / "specs/yaml/_plans").mkdir(parents=True)
    (p97 / "docs").mkdir(parents=True)
    src97 = p97 / "docs/src.bin"
    src97.write_bytes(b"\x00\x01source-v1")
    map97 = p97 / "specs/yaml/_plans/demo.source-map.yaml"
    map97.write_text("source: docs/src.bin\nentries:\n  - section: \"1. はじめに\"\n    status: mapped\n    items: [REQ-DOC-001]\n", encoding="utf-8")
    r = run(SC97, p97 / "specs")
    ok1 = r.returncode == 1 and "指紋が記録されていない" in r.stdout and "SOURCE CHECK: CHANGED" in r.stdout
    r = run(SC97, p97 / "specs", "--record")
    d97 = _yaml.safe_load(map97.read_text(encoding="utf-8"))
    ok2 = r.returncode == 0 and isinstance(d97.get("source_digest"), str) and len(d97["source_digest"]) == 16
    r = run(SC97, p97 / "specs")
    ok3 = r.returncode == 0 and "SOURCE CHECK: OK" in r.stdout and "更新はありません" in r.stdout
    src97.write_bytes(b"\x00\x01source-v2")
    r = run(SC97, p97 / "specs")
    ok4 = r.returncode == 1 and "更新されています" in r.stdout and "SOURCE CHECK: CHANGED" in r.stdout
    r = run(SC97, p97 / "specs", "--record")
    r2 = run(SC97, p97 / "specs")
    ok5 = r.returncode == 0 and r2.returncode == 0 and "SOURCE CHECK: OK" in r2.stdout
    d97b = _yaml.safe_load(map97.read_text(encoding="utf-8"))
    ok6 = d97b["entries"][0].get("items") == ["REQ-DOC-001"] and d97b["entries"][0].get("status") == "mapped"
    src97.unlink()
    r = run(SC97, p97 / "specs")
    ok7 = r.returncode == 1 and "原典が読めません" in r.stdout
    check("source check", ok1 and ok2 and ok3 and ok4 and ok5 and ok6 and ok7)

    # 98. impl_check name check: defined names must appear verbatim in code;
    # the plan lists the defined names per item
    IMPL98 = SKILLS / "tora-implement" / "scripts" / "impl_check.py"
    c = tmp / "namecheck"; shutil.copytree(EXAMPLE, c, ignore=shutil.ignore_patterns("__pycache__"))
    r = run(IMPL98, c / "specs", c / "impl")
    ok1 = r.returncode == 0 and "IMPL CHECK: OK" in r.stdout
    f = c / "impl/src/auth/login.py"
    f.write_text(f.read_text(encoding="utf-8").replace("AuthService", "AuthenticationService"), encoding="utf-8")
    r = run(IMPL98, c / "specs", c / "impl")
    ok2 = r.returncode == 1 and "MISSING NAME" in r.stdout and "AuthService" in r.stdout and "IMPL CHECK: NG" in r.stdout
    c2 = tmp / "nameplan"; shutil.copytree(EXAMPLE, c2, ignore=shutil.ignore_patterns("__pycache__"))
    r = run(PLAN, "create", c2 / "specs", c2 / "impl", "auth", "--domain", "auth")
    plan_md = (c2 / "specs/yaml/_plans/auth.plan.md").read_text(encoding="utf-8") if (c2 / "specs/yaml/_plans/auth.plan.md").exists() else ""
    ok3 = r.returncode == 0 and "AuthService" in plan_md and "password_hash" in plan_md
    c3 = tmp / "namecol"; shutil.copytree(EXAMPLE, c3, ignore=shutil.ignore_patterns("__pycache__"))
    sf = c3 / "impl/src/auth/users_table.sql"
    sf.write_text(sf.read_text(encoding="utf-8").replace("password_hash", "passwd_hash"), encoding="utf-8")
    r = run(IMPL98, c3 / "specs", c3 / "impl")
    ok4 = r.returncode == 1 and "MISSING NAME" in r.stdout and "password_hash" in r.stdout
    check("impl name check and plan names", ok1 and ok2 and ok3 and ok4)

    # 99. semantic check is a completion condition of tora-implement (not optional)
    isk = (SKILLS / "tora-implement" / "SKILL.md").read_text(encoding="utf-8")
    isc = (SKILLS / "tora-implement" / "references" / "semantic-check.md").read_text(encoding="utf-8")
    irf = (SKILLS / "tora-implement" / "references" / "report-format.md").read_text(encoding="utf-8")
    ok1 = "意味的チェックをする（任意）" not in isk and "実装の完了条件として、対象範囲の項目すべてに行う" in isk
    ok2 = "完了として報告しない" in isk and "意味的チェックを行わなかった場合は" not in isk and "意味的チェックを行わなかった場合は" not in irf
    ok3 = "実装の完了条件である" in isc
    itp = (SKILLS / "tora-implement" / "templates" / "implement-spec.prompt.md").read_text(encoding="utf-8")
    ok4 = "実装の完了条件として、対象範囲の項目すべてに行う" in itp and "ユーザーが求めた場合" not in itp
    check("semantic check is mandatory", ok1 and ok2 and ok3 and ok4)

    # 100. tora-review skill: independent review of specs and code by another agent
    rsk = (SKILLS / "tora-review" / "SKILL.md").read_text(encoding="utf-8")
    ok1 = "読み取り専用" in rsk and "別のエージェントが行う" in rsk and "判断過程" in rsk and "必須と提案に分ける" in rsk
    rsp = (SKILLS / "tora-review" / "references" / "spec-review.md").read_text(encoding="utf-8")
    rcd = (SKILLS / "tora-review" / "references" / "code-review.md").read_text(encoding="utf-8")
    ok2 = "整合" in rsp and "充足" in rsp and "境界値" in rsp and "仕様適合の判定は" in rcd and "テストの質" in rcd
    rrt = (SKILLS / "tora-router" / "references" / "routing-rules.md").read_text(encoding="utf-8")
    ok3 = "tora-review" in rrt and "別の目での問題の洗い出し" in rrt
    ok4 = "tora-review" in (REPO / "README.md").read_text(encoding="utf-8")
    check("review skill", ok1 and ok2 and ok3 and ok4)

    # 101. code review lenses follow the project's approved policies, not fixed starter policies
    ok1 = "初期化で入れなかったスターター方針を、ここで持ち込まない" in rcd and "プロジェクトで承認済みの方針（POL）を正本から読み" in rcd
    rtp = (SKILLS / "tora-review" / "templates" / "review.prompt.md").read_text(encoding="utf-8")
    ryaml = (SKILLS / "tora-review" / "skill.yaml").read_text(encoding="utf-8")
    ok2 = all(n not in t for n in ("POL-0001", "POL-0002", "POL-0003", "POL-0004", "POL-0005") for t in (rsk, rsp, rcd, rtp, ryaml))
    check("review policy link", ok1 and ok2)

    # 102. policy requests route to the policy-application flow; revision impact is stated there
    ok1 = "方針適用の流れ" in rrt and "方針（ポリシー）を追加したい" in rrt
    pap = (SKILLS / "tora-author" / "references" / "policy-application.md").read_text(encoding="utf-8")
    ok2 = "自動では再判定されない" in pap and "改訂と、効力の及ぶ範囲" in pap
    check("policy routing and flow", ok1 and ok2)

    # 103. impact tracing procedure: from an item ID to affected specs and code
    itr = (SKILLS / "tora-validate" / "references" / "impact-tracing.md").read_text(encoding="utf-8")
    ok1 = "逆引き" in itr and "impact.py" in itr and "影響一覧" in itr and "参照漏れ" in itr
    vsk = (SKILLS / "tora-validate" / "SKILL.md").read_text(encoding="utf-8")
    cfl = (SKILLS / "tora-router" / "references" / "change-flows.md").read_text(encoding="utf-8")
    ok2 = "impact-tracing.md" in vsk and cfl.count("impact-tracing.md") >= 3
    check("impact tracing", ok1 and ok2)

    # 104. no pre-approval review copy: approval material is the
    # confirmation digest as the entry point plus the generated
    # Markdown for detail (#547 two-stage presentation)
    ask = (SKILLS / "tora-author" / "SKILL.md").read_text(encoding="utf-8")
    hbg = (SKILLS / "tora-router" / "references" / "handback-guide.md").read_text(encoding="utf-8")
    ok1 = "確認版" not in ask and "確認版" not in hbg
    ok2 = "詳細は終了チェックで生成された Markdown の該当部分を案内して伝える二段構え" in ask and "詳細は生成済みの Markdown の該当部分を案内して示す二段構え" in hbg
    check("no pre-approval review copy", ok1 and ok2)

    # 105. DDD language and boundary: glossary as ubiquitous language, domain as bounded context
    idl = (SKILLS / "tora-author" / "references" / "id-and-links.md").read_text(encoding="utf-8")
    wot = (SKILLS / "tora-author" / "references" / "writing-others.md").read_text(encoding="utf-8")
    ok1 = "境界づけられたコンテキスト" in idl and "ユビキタス言語" in idl and "用語集へ登録する" in idl and "ドメインごとに分けて" in idl
    ok2 = "契約を決める側（上流）" in wot and "合わせる側（下流）" in wot and "別の軸" in wot
    check("ddd language and boundary", ok1 and ok2)

    # 108. visual-spec viewpoints in the screen writing guide
    wsp = (REPO / "skills" / "tora-author" / "references" / "writing-specification.md").read_text(encoding="utf-8")
    ok1 = all(s in wsp for s in ["状態の表示", "状態と操作", "条件による変化", "情報量の限界", "グラフやチャート", "表示の形式", "入力部品の見た目と動き", "メールと通知のレイアウト", "印刷時の見た目", "デザイントークンの登録簿"])
    check("visual writing viewpoints", ok1)

    # 109. design token registry: scaffolded, rendered, duplicates rejected
    p109 = tmp / "tokens"; r = run(INIT, p109, "--name", "tokens")
    dt = p109 / "specs" / "yaml" / "_project" / "design.yaml"
    ok1 = r.returncode == 0 and dt.exists() and "tokens: []" in dt.read_text(encoding="utf-8")
    c = tmp / "tokensbook"; shutil.copytree(EXAMPLE, c, ignore=shutil.ignore_patterns("__pycache__"))
    r = run(BLD / "build.py", c / "specs")
    design109p = c / "specs/markdown/_project/design.md"
    design109 = design109p.read_text(encoding="utf-8") if design109p.exists() else ""
    ok2 = r.returncode == 0 and design109.startswith("# デザイントークン\n") and "| <a id=\"エラー表示色\"></a>エラー表示色 | 色 | #B3261E |" in design109
    dup = tmp / "tokensdup"; shutil.copytree(EXAMPLE, dup, ignore=shutil.ignore_patterns("__pycache__"))
    dy = dup / "specs" / "yaml" / "_project" / "design.yaml"
    dy.write_text(dy.read_text(encoding="utf-8") + "  - name: エラー表示色\n    kind: 色\n    value: '#000000'\n", encoding="utf-8")
    r = run(VAL / "validate.py", dup / "specs")
    ok3 = r.returncode != 0 and "duplicate token" in (r.stdout + r.stderr)
    check("design tokens registry", ok1 and ok2 and ok3)

    # 110. layout figures: referenced and copied; missing file rejected
    c = tmp / "layoutfig"; shutil.copytree(EXAMPLE, c, ignore=shutil.ignore_patterns("__pycache__"))
    r = run(BLD / "build.py", c / "specs")
    b2 = (c / "specs" / "markdown" / "specifications/frontend/auth/SCR-AUTH-001.md").read_text(encoding="utf-8")
    ok1 = r.returncode == 0 and "![レイアウト図（通常時）](../../../assets/layout-login.svg)" in b2 and "拘束範囲（通常時）: 項目の順序とグループ分けは仕様" in b2
    ok2 = (c / "specs" / "markdown" / "assets" / "layout-login.svg").exists()
    (c / "specs" / "yaml" / "assets" / "layout-login.svg").unlink()
    r = run(VAL / "validate.py", c / "specs")
    ok4 = r.returncode != 0 and "layout file not found" in (r.stdout + r.stderr)
    (c / "specs" / "yaml" / "assets" / "fake.png").write_bytes(b"\x89PNG\r\n\x1a\n")
    scr = c / "specs" / "yaml" / "specifications" / "frontend" / "auth" / "SCR-AUTH-001.yaml"
    scr.write_text(scr.read_text(encoding="utf-8").replace("assets/layout-login.svg", "assets/fake.png"), encoding="utf-8")
    r = run(VAL / "validate.py", c / "specs")
    ok5 = r.returncode != 0 and "must be an SVG" in (r.stdout + r.stderr)
    check("layout figures", ok1 and ok2 and ok4 and ok5)

    # 111. handback guide treats the independent review as mandatory, not an offer
    hb = (REPO / "skills" / "tora-router" / "references" / "handback-guide.md").read_text(encoding="utf-8")
    ok1 = "承認の前に独立レビュー（tora-review の仕様レビュー）が必須で実施され" in hb
    ok2 = "独立レビュー（tora-review のコードレビュー）が必須で実施され" in hb
    ok3 = "独立レビューは、仕様の作成・改訂と実装では必須の工程である" in hb and "受けるかどうかを案内する" not in hb and "案内は提案であり" not in hb
    check("handback review is mandatory", ok1 and ok2 and ok3)

    # 112. fixed-shape lists render as tables: fields, transitions, responses, permission pivot
    c = tmp / "tablerender"; shutil.copytree(EXAMPLE, c, ignore=shutil.ignore_patterns("__pycache__"))
    d112 = c / "specs" / "yaml" / "data" / "logical" / "DATA-USER-001.yaml"
    d112.write_text(d112.read_text(encoding="utf-8").replace(
        "{ name: email, type: string, required: true, unique: true, description: ログインIDとして使うメールアドレス }",
        "{ name: email, type: string, required: true, unique: true, min_length: 3, pattern: メール形式, description: ログインIDとして使うメールアドレス }"), encoding="utf-8")
    p112 = c / "specs" / "yaml" / "permissions" / "auth" / "PERM-AUTH-001.yaml"
    p112.write_text(p112.read_text(encoding="utf-8").replace("  - 管理者\n", "  - 管理者\n  - 監査者\n"), encoding="utf-8")
    r = run(BLD / "build.py", c / "specs")
    g = c / "specs" / "markdown"
    b1 = (g / "data/logical/DATA-USER-001.md").read_text(encoding="utf-8")
    st112 = (g / "states/auth/STATE-AUTH-001.md").read_text(encoding="utf-8")
    pm112 = (g / "permissions/auth/PERM-AUTH-001.md").read_text(encoding="utf-8")
    b2 = (g / "specifications/frontend/auth/SCR-AUTH-001.md").read_text(encoding="utf-8")
    b3 = (g / "interfaces/IF-AUTH-001.md").read_text(encoding="utf-8")
    b5 = (g / "data/physical/PDATA-USER-001.md").read_text(encoding="utf-8")
    dd112 = (g / "designs/backend/DDES-AUTH-001.md").read_text(encoding="utf-8")
    ok1 = "| 名前 | 型 | 必須 | 一意 | パターン | 最小文字数 | 説明 |" in b1 and "| email | string | はい | はい | メール形式 | 3 | ログインIDとして使うメールアドレス |" in b1 and "- 名前: email, 型:" not in b1
    ok2 = "| 遷移元 | 遷移先 | きっかけ | 条件 | 遷移時の処理 |" in st112 and "| 通常 | ロック中 | ログイン失敗が上限に達した |" in st112 and "- 遷移元:" not in st112
    ok3 = "| 対象 | 一般ユーザー | 管理者 | 監査者 |" in pm112 and "禁止（ロック解除は自分では行えない）" in pm112 and "- 対象:" not in pm112
    ok4 = "| 名前 | ラベル | 入力部品 | 必須 |" in b2 and "| password | パスワード | password | はい |" in b2
    ok5 = "| 名前 | 型 | 必須 |" in b3 and "| 状態 | 本文 |" in b3 and "| 401 | { code: AUTH_FAILED } |" in b3
    ok6 = r.returncode == 0
    ok7 = "| 名前 | カラム | 物理型 | 長さ | 必須 | 主キー | 一意 |" in b5 and "| email | email | varchar | 255 | はい | いいえ | はい |" in b5
    ok8 = "- 名前: login" in dd112 and "  - 引数:" in dd112 and "- 名前: login, args:" not in dd112
    check("table rendering for fixed-shape lists", ok1 and ok2 and ok3 and ok4 and ok5 and ok6 and ok7 and ok8)

    # 114. approved items depending on unapproved items warn; plan status shows held scope
    r0 = run(VAL / "validate.py", EXAMPLE / "specs")
    ok0 = "depends on unapproved" not in r0.stdout
    c = tmp / "unapproved-dep"; shutil.copytree(EXAMPLE, c, ignore=shutil.ignore_patterns("__pycache__"))
    dd = c / "specs" / "yaml" / "designs" / "backend" / "DDES-AUTH-001.yaml"
    dd.write_text(dd.read_text(encoding="utf-8").replace("status: approved", "status: draft"), encoding="utf-8")
    sp = c / "specs" / "yaml" / "specifications" / "common" / "auth" / "SPEC-AUTH-001.yaml"
    sp.write_text(sp.read_text(encoding="utf-8").replace("TEST-AUTH-001, PERM-AUTH-001]", "TEST-AUTH-001, PERM-AUTH-001, TEST-AUTH-099]"), encoding="utf-8")
    t99 = c / "specs" / "yaml" / "tests" / "auth" / "TEST-AUTH-099.yaml"
    t99.write_text("id: TEST-AUTH-099\ntype: test\ntitle: 下位リンクだけの参照（草案）\ndomain: auth\ncomponent: backend\nstatus: draft\nversion: 0.1\nowner: okada\nlinks:\n  upstream: [SPEC-AUTH-001]\n  downstream: []\ndescription: 承認済み項目の下位にだけいる草案のテスト。\nrationale: 参考リンクでは警告しないことを確かめるため。\ntarget: SPEC-AUTH-001\nkind: acceptance\nsteps:\n  - { action: ログインする, expected: result=ok }\n", encoding="utf-8")
    r = run(VAL / "validate.py", c / "specs")
    ok1 = r.returncode == 0 and "TEST-AUTH-001: approved item depends on unapproved DDES-AUTH-001 (status: draft) via upstream" in r.stdout
    ok2 = "depends on unapproved TEST-AUTH-099" not in r.stdout
    r2 = run(PLAN, "create", c / "specs", c / "impl", "auth", "--domain", "auth")
    r3 = run(PLAN, "status", c / "specs", c / "impl", "auth")
    ok3 = r2.returncode == 0 and "HELD SCOPE" in r3.stdout and "- BLOCKED: DDES-AUTH-001" in r3.stdout and "- HELD: TEST-AUTH-001 (waits on DDES-AUTH-001)" in r3.stdout
    idl114 = (SKILLS / "tora-author" / "references" / "id-and-links.md").read_text(encoding="utf-8")
    rf114 = (SKILLS / "tora-implement" / "references" / "report-format.md").read_text(encoding="utf-8")
    ok4 = "承認の単位と未決事項" in idl114 and "別の項目に分けて書く" in idl114 and "保留範囲" in rf114 and "HELD SCOPE" in rf114
    c = tmp / "unapproved-dep2"; shutil.copytree(EXAMPLE, c, ignore=shutil.ignore_patterns("__pycache__"))
    sp2 = c / "specs" / "yaml" / "specifications" / "common" / "auth" / "SPEC-AUTH-001.yaml"
    sp2.write_text(sp2.read_text(encoding="utf-8").replace("status: approved", "status: draft"), encoding="utf-8")
    r4 = run(VAL / "validate.py", c / "specs")
    ok5 = r4.stdout.count("TEST-AUTH-001: approved item depends on unapproved SPEC-AUTH-001") == 1
    check("unapproved dependency warning and held scope", ok0 and ok1 and ok2 and ok3 and ok4 and ok5)

    # 115. semantic prep lists one checklist row per registry reference; guides require per-value checks
    r = run(IMPLDIR / "semantic_prep.py", EXAMPLE / "specs", EXAMPLE / "impl", "SPEC-AUTH-001")
    out = r.stdout
    chk = out.split("## Registry reference checklist", 1)[1].split("## ", 1)[0] if "## Registry reference checklist" in out else ""
    ok1 = r.returncode == 0 and "NOT REGISTERED" not in out and "- [logs] auth.login_success:" in chk and "- [errors] E-AUTH-002:" in chk and "- [metrics] auth.login_succeeded:" in chk
    ok2 = "references 3 [logs] values" in chk and "references 2 [errors] values" in chk and "[metrics] values" not in chk
    c = tmp / "regref1"; shutil.copytree(EXAMPLE, c, ignore=shutil.ignore_patterns("__pycache__"))
    sf = c / "specs" / "yaml" / "specifications" / "common" / "auth" / "SPEC-AUTH-001.yaml"
    st = sf.read_text(encoding="utf-8")
    st = st.replace("error_codes: [E-AUTH-001, E-AUTH-002]\n", "").replace("log_events: [auth.login_success, auth.login_failure, auth.account_locked]", "log_events: [auth.login_success]").replace("metric_events: [auth.login_succeeded]\n", "")
    sf.write_text(st, encoding="utf-8")
    r2 = run(IMPLDIR / "semantic_prep.py", c / "specs", c / "impl", "SPEC-AUTH-001")
    chk2 = r2.stdout.split("## Registry reference checklist", 1)[1].split("## ", 1)[0] if "## Registry reference checklist" in r2.stdout else ""
    ok3 = "- [logs] auth.login_success:" in chk2 and "NOTE:" not in chk2
    sc115 = (SKILLS / "tora-implement" / "references" / "semantic-check.md").read_text(encoding="utf-8")
    wo115 = (SKILLS / "tora-author" / "references" / "writing-others.md").read_text(encoding="utf-8")
    wt115 = (SKILLS / "tora-author" / "references" / "writing-test.md").read_text(encoding="utf-8")
    ok4 = "登録簿の参照の照合" in sc115 and "充足と判定しない" in sc115 and "曖昧さを報告する" in sc115
    ok5 = "どの条件でどの値を使うか" in wo115 and "登録簿の値" in wt115 and "期待結果にその値そのもの" in wt115
    check("registry reference checklist and per-value semantic check", ok1 and ok2 and ok3 and ok4 and ok5)

    # 116. source maps record the pre-approval comparison; checkup lists unverified mapped sections
    c = tmp / "sourcemap-verify"; shutil.copytree(EXAMPLE, c, ignore=shutil.ignore_patterns("__pycache__"))
    map116 = c / "specs/yaml/_plans/legacy.source-map.yaml"
    map116.write_text(
        "source: docs/legacy.md\n"
        "entries:\n"
        "  - section: \"1. ログイン\"\n"
        "    status: mapped\n"
        "    items: [SPEC-AUTH-001]\n"
        "    verified_at: 2026-11-20\n"
        "    verified_by: okada\n"
        "  - section: \"2. 業務ルール\"\n"
        "    status: mapped\n"
        "    items: [SPEC-AUTH-002]\n", encoding="utf-8")
    r = run(VAL / "checkup.py", c / "specs")
    ok1 = r.returncode == 0 and "- 突き合わせ未確認の節（mapped）: 1件" in r.stdout and "  - 2. 業務ルール" in r.stdout and "  - 1. ログイン" not in r.stdout
    map116.write_text(map116.read_text(encoding="utf-8").replace(
        "    items: [SPEC-AUTH-002]\n", "    items: [SPEC-AUTH-002]\n    verified_at: 2026-11-21\n    verified_by: okada\n"), encoding="utf-8")
    r = run(VAL / "checkup.py", c / "specs")
    ok2 = r.returncode == 0 and "突き合わせ未確認の節" not in r.stdout
    ifl116 = (SKILLS / "tora-router" / "references" / "introduction-flow.md").read_text(encoding="utf-8")
    srv116 = (SKILLS / "tora-review" / "references" / "spec-review.md").read_text(encoding="utf-8")
    ok3 = "verified_at" in ifl116 and "verified_by" in ifl116 and "どの項目のどこに書いたか" in ifl116 and "原典の対応表" in srv116 and "弱められていないか" in srv116
    check("source map verification record and checkup listing", ok1 and ok2 and ok3)

    # 117. source maps record intentional divergences with their DEC; validate checks the DEC
    _map117 = (
        "source: docs/legacy.md\n"
        "entries:\n"
        "  - section: \"1. ログイン\"\n"
        "    status: mapped\n"
        "    items: [SPEC-AUTH-001]\n"
        "    divergence: ロックまでの失敗回数を原典の5回から3回に変えた\n"
        "    decision: DEC-0001\n")
    c = tmp / "sourcemap-diverge"; shutil.copytree(EXAMPLE, c, ignore=shutil.ignore_patterns("__pycache__"))
    (c / "specs/yaml/_plans/legacy.source-map.yaml").write_text(_map117, encoding="utf-8")
    r = run(VAL / "validate.py", c / "specs")
    ok1 = r.returncode == 0 and "not found" not in r.stdout and "divergence recorded" not in r.stdout and "is not approved" not in r.stdout
    r = run(VAL / "checkup.py", c / "specs")
    ok2 = r.returncode == 0 and "- 原典と変えた節: 1件" in r.stdout and "1. ログイン（DEC-0001）: ロックまでの失敗回数を原典の5回から3回に変えた" in r.stdout
    (c / "specs/yaml/_plans/legacy.source-map.yaml").write_text(_map117.replace("DEC-0001", "DEC-9999"), encoding="utf-8")
    r = run(VAL / "validate.py", c / "specs")
    ok3 = r.returncode == 1 and "decision DEC-9999 not found" in r.stdout
    (c / "specs/yaml/_plans/legacy.source-map.yaml").write_text(_map117.replace("DEC-0001", "SPEC-AUTH-001"), encoding="utf-8")
    r = run(VAL / "validate.py", c / "specs")
    ok4 = r.returncode == 1 and "SPEC-AUTH-001 is not a decision item" in r.stdout
    (c / "specs/yaml/_plans/legacy.source-map.yaml").write_text(_map117.replace("    decision: DEC-0001\n", ""), encoding="utf-8")
    r = run(VAL / "validate.py", c / "specs")
    ok5 = r.returncode == 0 and "divergence recorded without a decision" in r.stdout
    c2 = tmp / "sourcemap-diverge2"; shutil.copytree(EXAMPLE, c2, ignore=shutil.ignore_patterns("__pycache__"))
    (c2 / "specs/yaml/_plans/legacy.source-map.yaml").write_text(_map117, encoding="utf-8")
    decf = c2 / "specs" / "yaml" / "decisions" / "DEC-0001.yaml"
    decf.write_text(decf.read_text(encoding="utf-8").replace("status: approved", "status: draft"), encoding="utf-8")
    r = run(VAL / "validate.py", c2 / "specs")
    ok6 = r.returncode == 0 and "decision DEC-0001 is not approved" in r.stdout
    ifl117 = (SKILLS / "tora-router" / "references" / "introduction-flow.md").read_text(encoding="utf-8")
    wo117 = (SKILLS / "tora-author" / "references" / "writing-others.md").read_text(encoding="utf-8")
    ok7 = "divergence" in ifl117 and "decision" in ifl117 and "divergence" in wo117
    (c / "specs/yaml/_plans/legacy.source-map.yaml").write_text(_map117.replace("decision: DEC-0001", "decision: [DEC-0001]"), encoding="utf-8")
    r = run(VAL / "validate.py", c / "specs")
    ok8 = r.returncode == 1 and "decision must be a single decision item ID" in r.stdout and "Traceback" not in r.stdout + r.stderr
    (c / "specs/yaml/_plans/legacy.source-map.yaml").write_text(_map117.replace("status: mapped", "status: out_of_scope"), encoding="utf-8")
    r = run(VAL / "validate.py", c / "specs")
    r2 = run(VAL / "checkup.py", c / "specs")
    ok9 = r.returncode == 0 and "not mapped" in r.stdout and "原典と変えた節" not in r2.stdout
    check("source map divergence records and DEC checks", ok1 and ok2 and ok3 and ok4 and ok5 and ok6 and ok7 and ok8 and ok9)

    # 118. more list shapes render as tables; rules render as a table and functions as nested bullets since #333
    gen118 = EXAMPLE / "specs" / "markdown"
    b1 = "\n".join(p.read_text(encoding="utf-8") for p in sorted(gen118.rglob("*.md")))
    ok1 = "| 名前 | 種類 | 必須 | 規則 |" in b1 and "| email | string | はい | メール形式 |" in b1
    ok2 = "| 名前 | 種類 | 値 |" in b1 and "| コード | 条件 | メッセージ |" in b1
    ok3 = "| 番号 | 行うこと | 期待結果 |" in b1 and "| 案 | 却下理由 |" in b1 and "| 指標名 | しきい値 | 測定方法 |" in b1 and "| 番号 | 行うこと | 確認すること |" in b1
    ok4 = "| システム | ロール |" in b1
    ok5 = "| コード | 内容 |" in b1 and "| 名前 | ラベル | 呼び出し先 |" in b1 and "| 名前 | 列 | 一意 |" in b1 and "| 分類 | 名前 | 版 |" in b1 and "| 名前 | 進行・停止条件 | 説明 |" in b1
    ok6 = "### イベント駆動" in b1 and "### 異常対応" in b1 and "- ID: R1, 内容:" not in b1 and "- 名前: login" in b1 and "- 名前: login, args:" not in b1
    c = tmp / "tables-exc"; shutil.copytree(EXAMPLE, c, ignore=shutil.ignore_patterns("__pycache__"))
    sp118 = c / "specs/yaml/specifications/common/auth/SPEC-AUTH-001.yaml"
    sp118.write_text(sp118.read_text(encoding="utf-8").replace(", message: メールアドレスまたはパスワードが違います }", " }"), encoding="utf-8")
    r = run(BLD / "build.py", c / "specs")
    nb1 = (c / "specs/markdown/specifications/common/auth/SPEC-AUTH-001.md").read_text(encoding="utf-8") if r.returncode == 0 else ""
    ok7 = r.returncode == 0 and "| コード | 条件 |" in nb1 and "| AUTH_FAILED | メールアドレスまたはパスワードが一致しない |" in nb1
    check("more list shapes render as tables", ok1 and ok2 and ok3 and ok4 and ok5 and ok6 and ok7)

    # 120. reviews are mandatory after authoring and implementation, looped until no required findings remain
    rsk120 = (SKILLS / "tora-review" / "SKILL.md").read_text(encoding="utf-8")
    ask120 = (SKILLS / "tora-author" / "SKILL.md").read_text(encoding="utf-8")
    isk120 = (SKILLS / "tora-implement" / "SKILL.md").read_text(encoding="utf-8")
    ok1 = "## 必須の実施と繰り返し" in rsk120 and "必須の指摘が無くなるまで繰り返す" in rsk120 and "収束しない場合" in rsk120 and "レビューは必須のゲートではない" not in rsk120
    ok2 = "仕様レビューを必須で実施する" in ask120 and "必須の指摘が無くなるまで繰り返し" in ask120
    ok3 = "### 9. コードレビューをする（必須）" in isk120 and "コードレビューを必須で実施する" in isk120
    check("mandatory reviews with fix loop", ok1 and ok2 and ok3)

    # 122. table of contents files for the generated output
    c = tmp / "toc-out"; shutil.copytree(EXAMPLE, c, ignore=shutil.ignore_patterns("__pycache__"))
    r = run(BLD / "build.py", c / "specs")
    toc122 = c / "specs" / "markdown" / "index.md"
    toc122t = toc122.read_text(encoding="utf-8") if toc122.exists() else ""
    ok1 = r.returncode == 0 and toc122.exists() and "| 設定 | [プロジェクト設定](_project/project.md) |" in toc122t \
        and "| [ログイン処理の振る舞い（SPEC-AUTH-001）](specifications/common/auth/SPEC-AUTH-001.md) | 承認済み |" in toc122t
    ok2 = not (c / "specs/html/generated").exists()
    ok3 = not (EXAMPLE / "specs/markdown/polished").exists() and not (EXAMPLE / "specs/html").exists()
    check("table of contents files", ok1 and ok2 and ok3)

    # 125. approved spec without a downstream test is a warning, not an error,
    # and checkup lists it under test-unreached items (#305)
    c = tmp / "spectestwarn"; shutil.copytree(EXAMPLE, c, ignore=shutil.ignore_patterns("__pycache__"))
    dp2 = c / "specs/yaml/deployments/auth/DEP-AUTH-001.yaml"
    dp2.write_text(dp2.read_text(encoding="utf-8").replace("downstream: [TEST-AUTH-004]", "downstream: []"), encoding="utf-8")
    te2 = c / "specs/yaml/tests/auth/TEST-AUTH-004.yaml"
    te2.write_text(te2.read_text(encoding="utf-8").replace("upstream: [DEP-AUTH-001]", "upstream: []"), encoding="utf-8")
    r = run(VAL / "validate.py", c / "specs")
    ok1 = r.returncode == 0 and "DEP-AUTH-001: approved specification has no downstream test" in r.stdout
    rc125 = run(VAL / "checkup.py", c / "specs")
    seg125 = rc125.stdout.split("## 承認済みテストに届いていない項目", 1)[-1].split("## ", 1)[0] if "## 承認済みテストに届いていない項目" in rc125.stdout else ""
    ok2 = "DEP-AUTH-001" in seg125
    sc125 = (SKILLS / "tora-implement" / "references" / "semantic-check.md").read_text(encoding="utf-8")
    ok3 = "テスト仕様（TEST）が無い項目については" in sc125 and "充足とは判定しない" in sc125
    check("spec test-gap warning", ok1 and ok2 and ok3)

    # 127. hearing keeps wishes distinct from requirements (#315)
    hr127 = (SKILLS / "tora-author" / "references" / "hearing.md").read_text(encoding="utf-8")
    ok1 = "## 要望の扱い" in hr127 and "まず要望として受け取る" in hr127
    ok2 = "発生源と、必要性" in hr127 and "対象範囲が確認できた要望だけ" in hr127
    ok3 = "要件に上げなかった要望やヒアリング中に見送った案の記録と再提案の扱いは" in hr127 and "この記録は正本ではない" in hr127
    check("hearing wish selection", ok1 and ok2 and ok3)

    # 128. checkup shows per-behavior reachable/missing types (#316)
    rc128 = run(VAL / "checkup.py", EXAMPLE / "specs")
    seg128 = rc128.stdout.split("## 振る舞いの関係の網羅", 1)[-1].split("## ", 1)[0] if "## 振る舞いの関係の網羅" in rc128.stdout else ""
    ok1 = "FLOW-AUTH-001" in seg128 and "SPEC-AUTH-002" in seg128 and "画面仕様" in seg128
    ok2 = "SPEC-AUTH-001" not in seg128 and "欠けている種別が必ず問題なのではない" in seg128
    check("checkup behavior coverage", ok1 and ok2)

    # 129. specification writing guide covers combination rules (#317)
    ws129 = (SKILLS / "tora-author" / "references" / "writing-specification.md").read_text(encoding="utf-8")
    ok1 = "規則が複数の区分の組み合わせで決まるときは" in ws129 and "条件表" in ws129
    ok2 = "軸が2つ以上あり、軸の値の組み合わせで応答が変わる規則に限る" in ws129
    ok3 = "表の各行を、番号を振った EARS の規則に落とす" in ws129 and "正本に残すのは規則である" in ws129
    check("spec combination rules guide", ok1 and ok2 and ok3)

    # 130. skill docs cleanup: single source per rule, no drift (#321)
    isk130 = (SKILLS / "tora-implement" / "SKILL.md").read_text(encoding="utf-8")
    irf130 = (SKILLS / "tora-implement" / "references" / "report-format.md").read_text(encoding="utf-8")
    ok1 = "収束ループの状態" in irf130 and "コードレビュー" in irf130 and "意味的チェックの3つ" not in isk130
    ask130 = (SKILLS / "tora-author" / "SKILL.md").read_text(encoding="utf-8")
    ok2 = "YAML そのものを、承認の材料として示さない" not in ask130 and "「承認依頼の型」に従う" in ask130
    pck130 = (SKILLS / "tora-implement" / "references" / "policy-check.md").read_text(encoding="utf-8")
    ini130 = (SKILLS / "tora-project-init" / "SKILL.md").read_text(encoding="utf-8")
    pap130 = (SKILLS / "tora-author" / "references" / "policy-application.md").read_text(encoding="utf-8")
    ok3 = "自動では再判定しない" not in pck130 and "自動では再判定されない" not in ini130 and "自動では再判定されない" in pap130
    rtr130 = (SKILLS / "tora-router" / "SKILL.md").read_text(encoding="utf-8")
    dlg130 = (SKILLS / "tora-router" / "references" / "delegation-guide.md").read_text(encoding="utf-8")
    ok4 = "サマリ行だけを根拠にしない" not in rtr130 and "サマリ行だけで、ゲートを通したことにしない" in dlg130
    rsk130 = (SKILLS / "tora-review" / "SKILL.md").read_text(encoding="utf-8")
    ok5 = rsk130.count("意図的に作らないと生じない") == 2  # personal/public definitions (#676)
    isc130 = (SKILLS / "tora-implement" / "references" / "semantic-check.md").read_text(encoding="utf-8")
    ok6 = isc130.count("再チェックのレポートは、追補計画の範囲名で新しいファイルへ書く") == 1
    hbg130 = (SKILLS / "tora-router" / "references" / "handback-guide.md").read_text(encoding="utf-8")
    ok9 = hbg130.count("回した回数と、その結果（見送った提案とその理由を含む）") == 2
    ok10 = "迷う場合は、再確認を提案する側に倒す" in pap130 and "内容の食い違いが疑われる場合は tora-review" in pap130
    check("skill docs cleanup", ok1 and ok2 and ok3 and ok4 and ok5 and ok6 and ok9 and ok10)

    # 131. per-item generated output (#323, unified as the generated output in #331)
    c = tmp / "obsidian"; shutil.copytree(EXAMPLE, c, ignore=shutil.ignore_patterns("__pycache__"))
    idir = c / "specs" / "markdown"
    if idir.exists():
        shutil.rmtree(idir)
    r = run(BLD / "build.py", c / "specs")
    ok1 = r.returncode == 0 and (idir / "index.md").exists()
    (idir / "STALE-001.md").write_text("stale", encoding="utf-8")
    r = run(BLD / "build.py", c / "specs")
    files131 = sorted(p.name for p in idir.rglob("*.md") if "_project" not in p.parts and p.name != "index.md") if idir.exists() else []
    spec131p = idir / "specifications" / "common" / "auth" / "SPEC-AUTH-001.md"
    spec131 = spec131p.read_text(encoding="utf-8") if spec131p.exists() else ""
    test131p = idir / "tests" / "auth" / "TEST-AUTH-001.md"
    test131 = test131p.read_text(encoding="utf-8") if test131p.exists() else ""
    body131 = test131.split("\n---\n", 1)[1] if "\n---\n" in test131 else ""
    ok2 = r.returncode == 0 and "items written: 29" in r.stdout and len(files131) == 29 and "STALE-001.md" not in files131
    ok3 = spec131.startswith("---\nid: SPEC-AUTH-001\n") and "\n- REQ-AUTH-001\n" in spec131 and "tora/specification" in spec131 \
        and "\n# ログイン処理の振る舞い\n" in spec131 and "\n## エラーコード\n" in spec131
    scr131p = idir / "specifications" / "frontend" / "auth" / "SCR-AUTH-001.md"
    scr131 = scr131p.read_text(encoding="utf-8") if scr131p.exists() else ""
    ok4 = "[SPEC-AUTH-001](../../specifications/common/auth/SPEC-AUTH-001.md)" in body131 and (idir / "assets" / "layout-login.svg").exists() \
        and "![レイアウト図（通常時）](../../../assets/layout-login.svg)" in scr131
    probe_src = c / "specs" / "yaml" / "specifications" / "common" / "auth" / "SPEC-AUTH-002.yaml"
    probe = _yaml.safe_load(probe_src.read_text(encoding="utf-8"))
    probe["description"] = "関連は SPEC-AUTH-001 を参照する。コードでは `SPEC-AUTH-001` と書く。リンクは [SPEC-AUTH-001](https://example.com) とする。\n\n```\nSPEC-AUTH-001\n#### フェンス内の見出し\n```"
    probe_src.write_text(_yaml.safe_dump(probe, allow_unicode=True, sort_keys=False), encoding="utf-8")
    dec_src = c / "specs" / "yaml" / "decisions" / "DEC-0001.yaml"
    dec = _yaml.safe_load(dec_src.read_text(encoding="utf-8"))
    dec["layout"] = {"file": "assets/layout-login.svg"}
    dec_src.write_text(_yaml.safe_dump(dec, allow_unicode=True, sort_keys=False), encoding="utf-8")
    r = run(BLD / "build.py", c / "specs")
    probe_outp = idir / "specifications" / "common" / "auth" / "SPEC-AUTH-002.md"
    probe_out = probe_outp.read_text(encoding="utf-8") if probe_outp.exists() else ""
    probe_body = probe_out.split("\n---\n", 1)[1] if "\n---\n" in probe_out else ""
    probe_line = next((ln for ln in probe_body.splitlines() if ln.startswith("関連は")), "")
    ok5 = r.returncode == 0 and "関連は [SPEC-AUTH-001](SPEC-AUTH-001.md) を参照する" in probe_body and "`SPEC-AUTH-001`" in probe_body \
        and "[SPEC-AUTH-001](https://example.com)" in probe_body and "```\nSPEC-AUTH-001\n#### フェンス内の見出し\n```" in probe_body \
        and probe_line.count("[SPEC-AUTH-001](") == 2 and "[[" not in probe_body
    dec_outp = idir / "decisions" / "DEC-0001.md"
    dec_out = dec_outp.read_text(encoding="utf-8") if dec_outp.exists() else ""
    ok6 = "![レイアウト図](../assets/layout-login.svg)" in dec_out
    ok7 = all("[[" not in p.read_text(encoding="utf-8") for p in idir.rglob("*.md"))
    check("per-item generated output", ok1 and ok2 and ok3 and ok4 and ok5 and ok6 and ok7)

    # 132. generated output includes _project settings and registries (#325)
    pdir = idir / "_project"
    pfiles = sorted(p.name for p in pdir.glob("*.md")) if pdir.exists() else []
    ok1 = r.returncode == 0 and "project files written: 15" in r.stdout and pfiles == [
        "calendars.md", "changes.md", "data-relations.md", "design.md", "errors.md", "glossary.md", "logs.md",
        "metrics.md", "notifications.md", "params.md", "project.md", "screen-transitions.md", "systems.md"]
    proj132 = (pdir / "project.md").read_text(encoding="utf-8") if (pdir / "project.md").exists() else ""
    err132 = (pdir / "errors.md").read_text(encoding="utf-8") if (pdir / "errors.md").exists() else ""
    log132 = (pdir / "logs.md").read_text(encoding="utf-8") if (pdir / "logs.md").exists() else ""
    ok2 = proj132.startswith("# プロジェクト設定\n") and "- タイトル: サンプル認証システム" in proj132 and "`<TYPE>-<DOMAIN>-<NNN>`" in proj132
    ok3 = err132.startswith("# エラーコード一覧\n") and "| <a id=\"e-auth-001\"></a>E-AUTH-001 |" in err132 and "共通項目（全イベントに記録する）" in log132
    for _yf in (c / "specs" / "yaml").rglob("*.yaml"):
        if "_project" in _yf.parts or "tools" in _yf.parts or "_plans" in _yf.parts:
            continue
        _yd = _yaml.safe_load(_yf.read_text(encoding="utf-8"))
        if isinstance(_yd, dict) and "log_events" in _yd:
            del _yd["log_events"]
            _yf.write_text(_yaml.safe_dump(_yd, allow_unicode=True, sort_keys=False), encoding="utf-8")
    _logs132 = _yaml.safe_load((c / "specs" / "yaml" / "_project" / "logs.yaml").read_text(encoding="utf-8"))
    del _logs132["logs"]
    (c / "specs" / "yaml" / "_project" / "logs.yaml").write_text(_yaml.safe_dump(_logs132, allow_unicode=True, sort_keys=False), encoding="utf-8")
    (c / "specs" / "yaml" / "_project" / "design.yaml").write_text("tokens: []\n", encoding="utf-8")
    _des132 = c / "specs" / "yaml" / "designs" / "frontend" / "DES-AUTH-002.yaml"
    _des132d = _yaml.safe_load(_des132.read_text(encoding="utf-8"))
    del _des132d["design_rules"]
    _des132.write_text(_yaml.safe_dump(_des132d, allow_unicode=True, sort_keys=False), encoding="utf-8")
    (c / "specs" / "yaml" / "_project" / "project.yaml").unlink()
    r = run(BLD / "build.py", c / "specs")
    log132b = (pdir / "logs.md").read_text(encoding="utf-8") if (pdir / "logs.md").exists() else ""
    ok4 = r.returncode == 0 and "project files written: 13" in r.stdout \
        and "共通項目（全イベントに記録する）" in log132b and "| イベント |" not in log132b \
        and not (pdir / "design.md").exists() and not (pdir / "project.md").exists()
    check("generated project output", ok1 and ok2 and ok3 and ok4)

    # 133. generated index (table of contents) (#327)
    c = tmp / "obsidian-index"; shutil.copytree(EXAMPLE, c, ignore=shutil.ignore_patterns("__pycache__"))
    idir133 = c / "specs" / "markdown"
    if idir133.exists():
        shutil.rmtree(idir133)
    r = run(BLD / "build.py", c / "specs")
    idxp = idir133 / "index.md"
    idx = idxp.read_text(encoding="utf-8") if idxp.exists() else ""
    item_links = [ln for ln in idx.splitlines() if ln.startswith("| [") and "_project/" not in ln]
    ok1 = r.returncode == 0 and "index written:" in r.stdout and idx.startswith("# サンプル認証システム 仕様目次\n")
    ok2 = len(item_links) == 29 and "| [ログイン処理の振る舞い（SPEC-AUTH-001）](specifications/common/auth/SPEC-AUTH-001.md) |" in idx \
        and "| 設定 | [プロジェクト設定](_project/project.md) |" in idx and "| 登録簿 | [エラーコード一覧](_project/errors.md) |" in idx
    ok3 = idx.index("## 要件") < idx.index("## 機能仕様") < idx.index("## テスト仕様")
    targets133 = [re.search(r"\]\(([^)]+)\)", ln).group(1) for ln in idx.splitlines() if "](" in ln]
    # The per-proposal detail pages under
    # _project/changes/ are likewise reached through their hub page
    # (the changes index), not the table of contents (434).
    on_disk133 = {p.relative_to(idir133).as_posix() for p in idir133.rglob("*.md") if p.name != "index.md" and not p.relative_to(idir133).as_posix().startswith("_project/changes/")}
    ok4 = all((idir133 / t).exists() for t in targets133) and set(targets133) == on_disk133
    (c / "specs" / "yaml" / "REQ-TOP-001.yaml").write_text(
        "id: REQ-TOP-001\ntype: requirement\ntitle: ルート直下の確認用要件\ndomain: auth\ncomponent: common\nstatus: draft\nversion: 0.1\nowner: okada\nlinks: {upstream: [], downstream: []}\ndescription: 目次のルート直下リンクを確認するための要件。\nrationale: テスト用である。\n",
        encoding="utf-8")
    (c / "specs" / "yaml" / "_project" / "design.yaml").write_text("tokens: []\n", encoding="utf-8")
    _des133 = c / "specs" / "yaml" / "designs" / "frontend" / "DES-AUTH-002.yaml"
    _des133d = _yaml.safe_load(_des133.read_text(encoding="utf-8"))
    del _des133d["design_rules"]
    _des133.write_text(_yaml.safe_dump(_des133d, allow_unicode=True, sort_keys=False), encoding="utf-8")
    r = run(BLD / "build.py", c / "specs")
    idx2 = idxp.read_text(encoding="utf-8") if idxp.exists() else ""
    ok5 = r.returncode == 0 and "| [ルート直下の確認用要件（REQ-TOP-001）](REQ-TOP-001.md) |" in idx2 \
        and (idir133 / "REQ-TOP-001.md").exists() and "_project/design" not in idx2 \
        and not (idir133 / "_project" / "design.md").exists()
    check("obsidian index", ok1 and ok2 and ok3 and ok4 and ok5)

    # 134. rendering cleanup (#333): more tables, bullets instead of comma joins, nested rows
    gen134 = EXAMPLE / "specs" / "markdown"
    flow134 = (gen134 / "flows/auth/FLOW-AUTH-001.md").read_text(encoding="utf-8")
    scr134 = (gen134 / "specifications/frontend/auth/SCR-AUTH-001.md").read_text(encoding="utf-8")
    spec134 = (gen134 / "specifications/common/auth/SPEC-AUTH-001.md").read_text(encoding="utf-8")
    spec2_134 = (gen134 / "specifications/common/auth/SPEC-AUTH-002.md").read_text(encoding="utf-8")
    des134 = (gen134 / "designs/backend/DES-AUTH-001.md").read_text(encoding="utf-8")
    ddes134 = (gen134 / "designs/backend/DDES-AUTH-001.md").read_text(encoding="utf-8")
    job2_134 = (gen134 / "jobs/auth/JOB-AUTH-002.md").read_text(encoding="utf-8")
    ok1 = "| 段階 | 担当者 | 説明 | 引渡し条件 |" in flow134 and "| ログイン試行の受付 | 利用者 |" in flow134
    ok2 = "| きっかけ | 遷移先 |" in scr134 and "| ok | ダッシュボード画面 |" in scr134 and "True:" not in scr134
    ok3 = "| 名前 | 責務 | 配置場所 |" in ddes134 and "| 名前 | 責務 | 依存先 |" in des134 and "| 名前 | 責務 | 配置場所 |" in des134
    ok4 = "### イベント駆動" in spec134 and "### 異常対応" in spec134 and "- **E1**:" in spec134 and "| E1 |" not in spec134
    ok5 = "- 対象範囲: 前月分のアカウントロック記録" in job2_134 and "対象範囲: 前月分のアカウントロック記録, 締め境界:" not in job2_134 and "- 再開単位:" in job2_134
    ok6 = "| [E-AUTH-001](../../../_project/errors.md#e-auth-001) | ログインの資格情報が一致しないときに発生する | メールアドレスまたはパスワードが正しくありません | 401 |" in spec134 and "- ログインに成功したとき、セッションが開始されていること" in spec134 and "| [auth.max_login_attempts](../../_project/params.md#auth-max_login_attempts) | 5 | 回 |" in flow134
    ok7 = "- 名前: login" in ddes134 and "  - 引数:" in ddes134 and "  - 手順:" in ddes134 and "- 名前: login, args:" not in ddes134
    ok8 = "判断表" not in spec2_134 and "| 前提 | 操作 | 結果 |" not in spec2_134  # specification examples abolished (#624)
    c = tmp / "render333"; shutil.copytree(EXAMPLE, c, ignore=shutil.ignore_patterns("__pycache__"))
    j134 = c / "specs/yaml/jobs/auth/JOB-AUTH-001.yaml"
    j134.write_text(j134.read_text(encoding="utf-8") + "job_dependencies:\n  - { job_ref: JOB-AUTH-002, wait_for: 当日分, condition: 前月の集計が完了していること }\n", encoding="utf-8")
    s134 = c / "specs/yaml/specifications/frontend/auth/SCR-AUTH-001.yaml"
    s134.write_text(s134.read_text(encoding="utf-8").replace("- { on: ok, to: ダッシュボード画面 }", "- { on: ok, to: ダッシュボード画面, condition: 入力チェックを通過したとき }") + "table_refs:\n  - { ref: DATA-USER-001, version: '1.0', fixed_at: ログイン画面の表示時 }\n", encoding="utf-8")
    d134 = c / "specs/yaml/deployments/auth/DEP-AUTH-001.yaml"
    d134.write_text(d134.read_text(encoding="utf-8") + "applied_versions:\n  - { subject: 認証ポリシー, client_version: '3.2', server_version: '2.8', content_version: '1.4', audience: 全利用者, period: 2026年12月, fixed_at: 配信の開始時, granted_handling: 配布済みはそのまま使う }\n", encoding="utf-8")
    q134 = c / "specs/yaml/specifications/common/auth/SPEC-AUTH-002.yaml"
    q134.write_text(q134.read_text(encoding="utf-8").replace("status: approved", "status: draft") + "open_questions:\n  - ロック解除を管理者だけに許可するか\n  - 通知の文面を誰が承認するか\n", encoding="utf-8")
    r = run(BLD / "build.py", c / "specs")
    g134 = c / "specs/markdown"
    job1_134 = (g134 / "jobs/auth/JOB-AUTH-001.md").read_text(encoding="utf-8") if r.returncode == 0 else ""
    scr134b = (g134 / "specifications/frontend/auth/SCR-AUTH-001.md").read_text(encoding="utf-8") if r.returncode == 0 else ""
    dep134 = (g134 / "deployments/auth/DEP-AUTH-001.md").read_text(encoding="utf-8") if r.returncode == 0 else ""
    spec2_134b = (g134 / "specifications/common/auth/SPEC-AUTH-002.md").read_text(encoding="utf-8") if r.returncode == 0 else ""
    ok9 = r.returncode == 0 and "| 先行ジョブ | 待つ対象 | 条件 |" in job1_134 and "| [JOB-AUTH-002](JOB-AUTH-002.md) | 当日分 |" in job1_134
    ok10 = "| 参照先 | 版 | 版の確定時点 |" in scr134b and "| [DATA-USER-001](../../../data/logical/DATA-USER-001.md) | 1.0 | ログイン画面の表示時 |" in scr134b
    ok11 = "- 対象: 認証ポリシー" in dep134 and "  - クライアント版: 3.2" in dep134 and "  - 配布済みの扱い: 配布済みはそのまま使う" in dep134
    ok12 = "## 未決事項" in spec2_134b and "- ロック解除を管理者だけに許可するか" in spec2_134b and "## open_questions" not in spec2_134b
    ok13 = "True:" not in scr134b and "- きっかけ: ok" in scr134b and "  - 条件: 入力チェックを通過したとき" in scr134b
    check("rendering cleanup tables and bullets", ok1 and ok2 and ok3 and ok4 and ok5 and ok6 and ok7 and ok8 and ok9 and ok10 and ok11 and ok12 and ok13)
    # 135. structured directories, automation/auth value labels, and the
    # optional project prose fields (#335)
    c = tmp / "labels335"; shutil.copytree(EXAMPLE, c, ignore=shutil.ignore_patterns("__pycache__"))
    r = run(BLD / "build.py", c / "specs")
    gen135 = c / "specs/markdown"
    des135 = (gen135 / "designs/backend/DES-AUTH-001.md").read_text(encoding="utf-8") if r.returncode == 0 else ""
    tst135 = (gen135 / "tests/auth/TEST-AUTH-001.md").read_text(encoding="utf-8") if r.returncode == 0 else ""
    ifc135 = (gen135 / "interfaces/IF-AUTH-001.md").read_text(encoding="utf-8") if r.returncode == 0 else ""
    prj135 = (gen135 / "_project/project.md").read_text(encoding="utf-8") if r.returncode == 0 else ""
    ok1 = "- src/" in des135 and "  - auth/ — 認証まわり（ログイン、ロック、自動解除ジョブ）" in des135 \
        and "  - users/ — ユーザー情報の取得と更新" in des135
    ok2 = "| 自動化 | 未実施 |" in tst135
    ok3 = "| 認証 | 認証なし |" in ifc135
    ok4 = all(h in prj135 for h in ("## 背景", "## 目的", "## 対象範囲", "## 対象外"))
    _wt = (SKILLS / "tora-author" / "references" / "writing-test.md").read_text(encoding="utf-8")
    ok5 = "not_applicable" in _wt and "automated" in _wt
    # an automation value outside the defined set is a schema error
    tf135 = c / "specs/yaml/tests/auth/TEST-AUTH-001.yaml"
    tf135.write_text(tf135.read_text(encoding="utf-8").replace("automation: not_yet", "automation: someday"), encoding="utf-8")
    r = run(VAL / "validate.py", c / "specs")
    ok6 = r.returncode == 1 and "schema" in r.stdout
    tf135.write_text(tf135.read_text(encoding="utf-8").replace("automation: someday", "automation: automated"), encoding="utf-8")
    r = run(BLD / "build.py", c / "specs")
    tst135b = (gen135 / "tests/auth/TEST-AUTH-001.md").read_text(encoding="utf-8") if r.returncode == 0 else ""
    ok7 = r.returncode == 0 and "| 自動化 | 自動化済み |" in tst135b
    tf135.write_text(tf135.read_text(encoding="utf-8").replace("automation: automated", "automation: not_applicable"), encoding="utf-8")
    r = run(BLD / "build.py", c / "specs")
    tst135c = (gen135 / "tests/auth/TEST-AUTH-001.md").read_text(encoding="utf-8") if r.returncode == 0 else ""
    ok7b = r.returncode == 0 and "| 自動化 | 対象外 |" in tst135c
    # the old free-text directories no longer validate
    df135 = c / "specs/yaml/designs/backend/DES-AUTH-001.yaml"
    _orig135 = df135.read_text(encoding="utf-8")
    _head135 = _orig135.split("directories:")[0]
    _tail135 = _orig135.split("layers:", 1)[1]
    df135.write_text(_head135 + "directories: |\n  src/\n    auth/ 認証まわり\nlayers:" + _tail135, encoding="utf-8")
    r = run(VAL / "validate.py", c / "specs")
    ok8 = r.returncode == 1 and "schema" in r.stdout
    df135.write_text(_orig135, encoding="utf-8")
    # an unfilled project prose field gets no section
    pf135 = c / "specs/yaml/_project/project.yaml"
    pf135.write_text(pf135.read_text(encoding="utf-8").replace("  purpose: ログインとアカウントロックの仕様を、要件から実装とテストまで辿れる形で明確にする。\n", ""), encoding="utf-8")
    r = run(BLD / "build.py", c / "specs")
    prj135b = (gen135 / "_project/project.md").read_text(encoding="utf-8") if r.returncode == 0 else ""
    ok9 = r.returncode == 0 and "## 目的" not in prj135b and "## 背景" in prj135b
    check("structure and value labels 335", ok1 and ok2 and ok3 and ok4 and ok5 and ok6 and ok7 and ok7b and ok8 and ok9)
    # 137. applicability checklist (#340): per-type decisions recorded in
    # project.yaml, format-checked by validate, compared with reality by
    # checkup, and deployed with profile defaults by init
    import yaml as _yaml137
    r = run(VAL / "checkup.py", EXAMPLE / "specs")
    sec137 = _sections(r.stdout).get("仕様書の適用方針", "")
    ok1 = r.returncode == 0 and "作る 18種別 / 作らない 0種別 / 未定 0種別" in sec137 \
        and "### 作り忘れの疑い" in sec137 and "（該当なし）" in sec137.split("### 未定の種別")[0] \
        and "（該当なし）" in sec137.split("### 未定の種別")[1]
    c = tmp / "applicability"; shutil.copytree(EXAMPLE, c, ignore=shutil.ignore_patterns("__pycache__"))
    pf137 = c / "specs/yaml/_project/project.yaml"
    _t137 = pf137.read_text(encoding="utf-8")
    _t137 = _t137.replace("- { type: STATE, decision: apply }", "- { type: STATE, decision: skip, reason: 状態を持たない仕様のため }")
    _t137 = _t137.replace("- { type: FLOW, decision: apply }", "- { type: FLOW, decision: undecided }")
    pf137.write_text(_t137, encoding="utf-8")
    for _jf in (c / "specs/yaml/jobs/auth").glob("*.yaml"):
        _jf.unlink()
    r = run(VAL / "checkup.py", c / "specs")
    sec137 = _sections(r.stdout).get("仕様書の適用方針", "")
    ok2 = r.returncode == 0 and "| バッチ・ジョブ | JOB |" in sec137.split("### 未定の種別")[0] \
        and "| 業務フロー | FLOW | 1 |" in sec137.split("### 未定の種別")[1] \
        and "| 状態遷移 | STATE | 1 | 状態を持たない仕様のため |" in sec137 \
        and "作る 16種別 / 作らない 1種別 / 未定 1種別" in sec137
    pf137.write_text(pf137.read_text(encoding="utf-8").split("applicability:")[0]
                     + "# implementation (optional, used by tora-implement)\n# code_dir: .\n# test_command: \"\"\n", encoding="utf-8")
    r = run(VAL / "checkup.py", c / "specs")
    sec137 = _sections(r.stdout).get("仕様書の適用方針", "")
    ok3 = r.returncode == 0 and "適用方針は未設定です" in sec137 and "未定 18種別" in sec137 \
        and "| 要件 | REQ | 2 |" in sec137 and "| 状態遷移 | STATE | 1 |" in sec137
    for _jf in (EXAMPLE / "specs/yaml/jobs/auth").glob("*.yaml"):
        shutil.copy(_jf, c / "specs/yaml/jobs/auth" / _jf.name)
    r = run(VAL / "validate.py", c / "specs")
    ok4 = r.returncode == 0
    pf137.write_text(pf137.read_text(encoding="utf-8").replace(
        "# implementation (optional, used by tora-implement)",
        "applicability:\n  - { type: REQ, decision: someday }\n# implementation (optional, used by tora-implement)"), encoding="utf-8")
    r = run(VAL / "validate.py", c / "specs")
    ok5 = r.returncode == 1 and "applicability" in r.stdout
    pf137.write_text(pf137.read_text(encoding="utf-8").replace("decision: someday", "decision: apply")
                     .replace("  - { type: REQ, decision: apply }",
                              "  - { type: REQ, decision: apply }\n  - { type: REQ, decision: skip }\n  - { type: XXX, decision: apply }\n  - { type: FLOW, decision: skip, reason: 3 }"), encoding="utf-8")
    r = run(VAL / "validate.py", c / "specs")
    ok6 = r.returncode == 1 and "duplicate entry for type REQ" in r.stdout and "XXX" in r.stdout and "reason must be a string" in r.stdout
    proj137 = tmp / "init137"; run(INIT, proj137)
    _app137 = _yaml137.safe_load((proj137 / "specs/yaml/_project/project.yaml").read_text(encoding="utf-8"))["applicability"]
    _dec137 = {e["type"]: e["decision"] for e in _app137}
    ok7 = len(_app137) == 18 and _dec137.get("SCR") == "apply" and _dec137.get("STATE") == "undecided" \
        and _dec137.get("JOB") == "undecided" and _dec137.get("DDES") == "undecided" and _dec137.get("REQ") == "apply" \
        and _dec137.get("PDATA") == "undecided"
    r = run(proj137 / "specs/yaml/tools/validate.py", proj137 / "specs")
    ok8 = r.returncode == 0
    r = run(proj137 / "specs/yaml/tools/checkup.py", proj137 / "specs")
    sec137 = _sections(r.stdout).get("仕様書の適用方針", "")
    ok9 = r.returncode == 0 and "作る 14種別 / 作らない 0種別 / 未定 4種別" in sec137 \
        and "| 要件 | REQ |" in sec137.split("### 未定の種別")[0] \
        and "| 状態遷移 | STATE | 0 |" in sec137.split("### 未定の種別")[1]
    c = tmp / "applicability2"; shutil.copytree(EXAMPLE, c, ignore=shutil.ignore_patterns("__pycache__"))
    (c / "specs/yaml/_project/project.yaml").unlink()
    r = run(VAL / "checkup.py", c / "specs")
    sec137 = _sections(r.stdout).get("仕様書の適用方針", "")
    ok10 = r.returncode == 0 and "適用方針は未設定です" in sec137 and "未定 18種別" in sec137
    pf137 = c / "specs/yaml/_project/project.yaml"
    pf137.write_text("project:\n  name: broken\napplicability: { type: REQ }\n", encoding="utf-8")
    r = run(VAL / "validate.py", c / "specs")
    ok11 = r.returncode == 1 and "applicability must be a list" in r.stdout
    r = run(VAL / "checkup.py", c / "specs")
    sec137 = _sections(r.stdout).get("仕様書の適用方針", "")
    ok11 = ok11 and r.returncode == 0 and "リストではないため" in sec137
    check("applicability checklist 340", ok1 and ok2 and ok3 and ok4 and ok5 and ok6 and ok7 and ok8 and ok9 and ok10 and ok11)
    # 138. mermaid diagrams for state / screen / design / flow items are
    # generated from the source data and placed before their tables;
    # names and labels with punctuation are sanitised, and items whose
    # data has no edges get no diagram (#338)
    c = tmp / "mermaid338"; shutil.copytree(EXAMPLE, c, ignore=shutil.ignore_patterns("*.pyc"))
    r = run(BLD / "build.py", c / "specs")
    gen137 = c / "specs/markdown"
    def _read137(rel):
        p = gen137 / rel
        return p.read_text(encoding="utf-8") if p.exists() else ""
    sta137 = _read137("states/auth/STATE-AUTH-001.md")
    scr137 = _read137("specifications/frontend/auth/SCR-AUTH-001.md")
    des137 = _read137("designs/backend/DES-AUTH-001.md")
    flo137 = _read137("flows/auth/FLOW-AUTH-001.md")
    ok1 = r.returncode == 0 and "## 状態遷移図" in sta137 and sta137.index("## 状態遷移図") < sta137.index("## 状態遷移\n") \
        and "stateDiagram-v2" in sta137 and 'state "通常" as s1' in sta137 and 'state "ロック中" as s2' in sta137 \
        and "[*] --> s1" in sta137 and "s1 --> s2: ログイン失敗が上限に達した" in sta137 \
        and "s2 --> s1: 管理者がロックを解除した" in sta137
    ok2 = "## 画面遷移図" in scr137 and scr137.index("## 画面遷移図") < scr137.index("## 画面遷移\n") \
        and "flowchart TD" in scr137 and 'n1["ログイン画面"]' in scr137 \
        and "n1 -->|ok| n2" in scr137 and "n1 -->|AUTH_FAILED| n3" in scr137 and "n1 -->|AUTH_LOCKED| n4" in scr137
    ok3 = "## 構成図" in des137 and des137.index("## 構成図") < des137.index("## 構成要素") \
        and 'n1["AuthService"]' in des137 and 'n2["UserRepository"]' in des137 and "n1 --> n2" in des137
    ok4 = "## 業務フロー図" in flo137 and flo137.index("## 業務フロー図") < flo137.index("## 段階") \
        and 'n1["ログイン試行の受付"]' in flo137 and "n1 -->|認証の成否| n2" in flo137 \
        and "n4 -->|解除の可否| n5" in flo137
    # punctuation in state names and triggers is sanitised, not raw
    sf137 = c / "specs/yaml/states/auth/STATE-AUTH-001.yaml"
    _st137 = sf137.read_text(encoding="utf-8")
    _st137 = _st137.replace("initial_state: 通常", "initial_state: '開始: \"A\";B'")
    _st137 = _st137.replace("states: [通常, ロック中]", "states: ['開始: \"A\";B', '終了|C']")
    _st137 = _st137.replace("- { from: 通常, to: ロック中, trigger: ログイン失敗が上限に達した, conditions: 連続失敗回数が上限値に達したこと, actions: ロック時刻を記録する }",
                            "- { from: '開始: \"A\";B', to: '終了|C', trigger: '失敗: \"x\";y', conditions: 連続失敗回数が上限値に達したこと, actions: ロック時刻を記録する }")
    _st137 = _st137.replace("- { from: ロック中, to: 通常, trigger: ロック時間が経過した, conditions: ロック時刻から所定の時間が経過したこと, actions: 失敗回数をリセットする }",
                            "- { from: '終了|C', to: '開始: \"A\";B', trigger: 戻る, conditions: 条件, actions: 処理 }")
    _st137 = _st137.replace("  - { from: ロック中, to: 通常, trigger: 管理者がロックを解除した, conditions: 権限マトリクスで許可されていること, actions: 失敗回数をリセットする }\n", "")
    sf137.write_text(_st137, encoding="utf-8")
    r = run(BLD / "build.py", c / "specs")
    sta137b = _read137("states/auth/STATE-AUTH-001.md") if r.returncode == 0 else ""
    ok5 = r.returncode == 0 and 'state "開始: ”A”；B" as s1' in sta137b and 'state "終了｜C" as s2' in sta137b \
        and "s1 --> s2: 失敗： \"x\"；y" in sta137b and "s2 --> s1: 戻る" in sta137b
    # a design whose components have no dependency edges gets no diagram
    df137 = c / "specs/yaml/designs/backend/DES-AUTH-001.yaml"
    df137.write_text(df137.read_text(encoding="utf-8").replace("depends_on: [UserRepository]", "depends_on: []"), encoding="utf-8")
    r = run(BLD / "build.py", c / "specs")
    des137b = _read137("designs/backend/DES-AUTH-001.md") if r.returncode == 0 else ""
    ok6 = r.returncode == 0 and "## 構成図" not in des137b and "## 構成要素" in des137b
    # a state item with no transitions gets no diagram (schema requires
    # transitions, so this goes through the explicit bypass)
    sf137.write_text(sf137.read_text(encoding="utf-8").replace("transitions:", "xtransitions:"), encoding="utf-8")
    r = run(BLD / "build.py", c / "specs", "--no-validate")
    sta137c = _read137("states/auth/STATE-AUTH-001.md") if r.returncode == 0 else ""
    ok7 = r.returncode == 0 and "状態遷移図" not in sta137c
    # regression checks from the independent review, on a fresh copy:
    # a transition row without to: must not crash the build (checked
    # through the --no-validate bypass, because #346 made states
    # required, so the gated path now rejects this item and §140 pins
    # that rejection); a depends_on written as a bare string is not a
    # dependency list; a quote in a flow handoff label is sanitised so
    # the flowchart stays valid
    c2 = tmp / "mermaid338b"; shutil.copytree(EXAMPLE, c2, ignore=shutil.ignore_patterns("*.pyc"))
    gen137b = c2 / "specs/markdown"
    def _read137b(rel):
        p = gen137b / rel
        return p.read_text(encoding="utf-8") if p.exists() else ""
    sf137b = c2 / "specs/yaml/states/auth/STATE-AUTH-001.yaml"
    _st137b = sf137b.read_text(encoding="utf-8")
    _orig_st137b = _st137b
    _st137b = _st137b.replace("states: [通常, ロック中]\n", "")
    _st137b = _st137b.replace("- { from: 通常, to: ロック中, trigger:", "- { from: 通常, trigger:")
    sf137b.write_text(_st137b, encoding="utf-8")
    r = run(BLD / "build.py", c2 / "specs", "--no-validate")
    sta137d = _read137b("states/auth/STATE-AUTH-001.md") if r.returncode == 0 else ""
    ok8 = r.returncode == 0 and "stateDiagram-v2" in sta137d and "s2 --> s1: ロック時間が経過した" in sta137d \
        and 'state "None"' not in sta137d
    sf137b.write_text(_orig_st137b, encoding="utf-8")
    df137b = c2 / "specs/yaml/designs/backend/DES-AUTH-001.yaml"
    df137b.write_text(df137b.read_text(encoding="utf-8").replace("depends_on: [UserRepository]", "depends_on: UserRepository"), encoding="utf-8")
    r = run(BLD / "build.py", c2 / "specs")
    des137c = _read137b("designs/backend/DES-AUTH-001.md") if r.returncode == 0 else ""
    ok9 = r.returncode == 0 and "## 構成図" not in des137c and "## 構成要素" in des137c
    fl137b = c2 / "specs/yaml/flows/auth/FLOW-AUTH-001.yaml"
    fl137b.write_text(fl137b.read_text(encoding="utf-8").replace("handoff: 認証の成否", "handoff: '結果は \"OK\" か'"), encoding="utf-8")
    r = run(BLD / "build.py", c2 / "specs")
    flo137b = _read137b("flows/auth/FLOW-AUTH-001.md") if r.returncode == 0 else ""
    ok10 = r.returncode == 0 and "n1 -->|結果は ”OK” か| n2" in flo137b
    check("mermaid diagrams 338", ok1 and ok2 and ok3 and ok4 and ok5 and ok6 and ok7 and ok8 and ok9 and ok10)
    # 139. shape-drift and unknown-field warnings (issue 345): a key
    # outside a table shape and an unknown top-level field warn without
    # failing; the clean example and a free-form list stay silent; the
    # known-field mirror covers the templates, the schemas and the
    # example items.
    c135 = tmp / "shape135"; shutil.copytree(EXAMPLE, c135, ignore=shutil.ignore_patterns("__pycache__"))
    r = run(VAL / "validate.py", c135 / "specs")
    ok1 = r.returncode == 0 and "outside the table shape" not in r.stdout and "is not a known" not in r.stdout
    st135 = next((c135 / "specs/yaml").rglob("STATE-AUTH-001.yaml"))
    d = _yaml.safe_load(st135.read_text(encoding="utf-8")); d["transitions"][0]["action"] = "ロックする"
    st135.write_text(_yaml.safe_dump(d, allow_unicode=True), encoding="utf-8")
    sp135 = next((c135 / "specs/yaml").rglob("SPEC-AUTH-001.yaml"))
    d = _yaml.safe_load(sp135.read_text(encoding="utf-8")); d["rules"]["event-driven"][0]["note"] = "メモ"; d["preconditionz"] = ["x"]
    sp135.write_text(_yaml.safe_dump(d, allow_unicode=True), encoding="utf-8")
    rq135 = next((c135 / "specs/yaml").rglob("REQ-AUTH-001.yaml"))
    d = _yaml.safe_load(rq135.read_text(encoding="utf-8")); d["constraints"] = [{"alpha": 1}, {"beta": 2}]
    rq135.write_text(_yaml.safe_dump(d, allow_unicode=True), encoding="utf-8")
    r = run(VAL / "validate.py", c135 / "specs")
    ok2 = r.returncode == 0 and "STATE-AUTH-001: transitions: key(s) action fall outside the table shape (from, to)" in r.stdout
    ok3 = "SPEC-AUTH-001: rules: key(s) note fall outside the table shape (id, text)" in r.stdout
    ok4 = "SPEC-AUTH-001: field 'preconditionz' is not a known specification field" in r.stdout
    ok5 = "REQ-AUTH-001: constraints" not in r.stdout
    import ast as _ast, json as _json
    _tree = _ast.parse((VAL / "validate.py").read_text(encoding="utf-8"))
    _known, _common = {}, set()
    for _node in _tree.body:
        if isinstance(_node, _ast.Assign) and getattr(_node.targets[0], "id", "") == "_KNOWN_FIELDS":
            _known = {k: set(v) for k, v in _ast.literal_eval(_node.value).items()}
        if isinstance(_node, _ast.Assign) and getattr(_node.targets[0], "id", "") == "_COMMON_FIELDS":
            _common = set(_ast.literal_eval(_node.value))
    _tpl = REPO / "skills/tora-project-init/assets/scaffold/specs/yaml/_templates"
    _tplmap = {"data-physical": "data", "interface-file": "interface"}
    ok6 = True
    for _tf in sorted(_tpl.glob("*.yaml")):
        _ttype = _tplmap.get(_tf.stem, _tf.stem)
        _keys = {m.group(1) for m in (re.match(r"^([a-z_][a-z0-9_]*):", ln) for ln in _tf.read_text(encoding="utf-8").splitlines()) if m}
        if not _keys <= (_common | _known.get(_ttype, set())):
            ok6 = False
    ok7 = True
    for _sf in sorted((EXAMPLE / "specs/yaml/_schemas").glob("*.schema.json")):
        _sd = _json.loads(_sf.read_text(encoding="utf-8"))
        _ttype = _sd.get("properties", {}).get("type", {}).get("const")
        if _ttype and not set(_sd.get("properties", {})) <= (_common | _known.get(_ttype, set())):
            ok7 = False
    ok8 = True
    for _f in (EXAMPLE / "specs/yaml").rglob("*.yaml"):
        if not {"_project", "_schemas", "_templates", "tools", "_plans"}.isdisjoint(_f.parts):
            continue
        _d = _yaml.safe_load(_f.read_text(encoding="utf-8"))
        if isinstance(_d, dict) and _d.get("type") and not set(_d.keys()) <= (_common | _known.get(_d["type"], set())):
            ok8 = False
    ts135 = next((c135 / "specs/yaml").rglob("TEST-AUTH-001.yaml"))
    d = _yaml.safe_load(ts135.read_text(encoding="utf-8")); d["steps"][1].pop("expected", None)
    ts135.write_text(_yaml.safe_dump(d, allow_unicode=True), encoding="utf-8")
    dc135 = next((c135 / "specs/yaml").rglob("DEC-0001.yaml"))
    d = _yaml.safe_load(dc135.read_text(encoding="utf-8")); d["alternatives"][0]["note"] = "メモ"
    dc135.write_text(_yaml.safe_dump(d, allow_unicode=True), encoding="utf-8")
    r = run(VAL / "validate.py", c135 / "specs")
    ok9 = "TEST-AUTH-001: steps: row(s) without expected or confirm" not in r.stdout  # #584: steps table numbered even without expected/confirm
    ok10 = "DEC-0001: alternatives: key(s) note fall outside the table shape (option, rejected_reason)" in r.stdout
    # shape mirror pin: validate's _TABLE_SHAPES against build.py's
    # _table_for key sets (allowed sets must match build's literals,
    # and every build literal must be a required or allowed set)
    _btree = _ast.parse((BLD / "build.py").read_text(encoding="utf-8"))
    _bsets, _btfk, _bpfk = set(), None, None
    for _node in _ast.walk(_btree):
        if isinstance(_node, _ast.Assign) and getattr(_node.targets[0], "id", "") == "_TABLE_FIELD_KEYS":
            _btfk = set(_ast.literal_eval(_node.value))
        if isinstance(_node, _ast.Assign) and getattr(_node.targets[0], "id", "") == "_PHYSICAL_FIELD_KEYS":
            _bpfk = set(_ast.literal_eval(_node.value))
        if isinstance(_node, _ast.FunctionDef) and _node.name == "_table_for":
            for _sub in _ast.walk(_node):
                if isinstance(_sub, _ast.Set) and all(isinstance(e, _ast.Constant) for e in _sub.elts):
                    _bsets.add(frozenset("on" if e.value is True else e.value for e in _sub.elts))
    _vshapes, _vtfk = [], None
    for _node in _tree.body:
        if isinstance(_node, _ast.Assign) and getattr(_node.targets[0], "id", "") == "_TABLE_FIELD_KEYS":
            _vtfk = set(_ast.literal_eval(_node.value))
        if isinstance(_node, _ast.Assign) and getattr(_node.targets[0], "id", "") == "_TABLE_SHAPES":
            _vshapes = [(set(a), set(b)) for a, b, _ in eval(compile(_ast.Expression(_node.value), "<shapes>", "eval"), {}, {"_TABLE_FIELD_KEYS": _vtfk})]
    _vall = {frozenset(a) for _, a in _vshapes}
    _vreq = {frozenset(r) for r, _ in _vshapes}
    ok11 = _vtfk == _btfk and _vall <= (_bsets | {frozenset(_btfk), frozenset(_bpfk)}) and _bsets <= (_vall | _vreq)
    check("shape drift warnings 345", ok1 and ok2 and ok3 and ok4 and ok5 and ok6 and ok7 and ok8 and ok9 and ok10 and ok11)
    # 140. state items: states is required and non-empty, and a written
    # initial_state must belong to states (issue 346; numbered 140
    # because 139 is the shape-drift section above and 136 is taken)
    c136 = tmp / "state136"; shutil.copytree(EXAMPLE, c136, ignore=shutil.ignore_patterns("__pycache__"))
    st136 = next((c136 / "specs/yaml").rglob("STATE-AUTH-001.yaml"))
    orig136 = st136.read_text(encoding="utf-8")
    d = _yaml.safe_load(orig136); d.pop("states")
    st136.write_text(_yaml.safe_dump(d, allow_unicode=True), encoding="utf-8")
    r = run(VAL / "validate.py", c136 / "specs")
    ok1 = r.returncode == 1 and "'states' is a required property" in r.stdout and "transitions are present but states is empty or missing" in r.stdout
    d = _yaml.safe_load(orig136); d["states"] = []
    st136.write_text(_yaml.safe_dump(d, allow_unicode=True), encoding="utf-8")
    r = run(VAL / "validate.py", c136 / "specs")
    ok2 = r.returncode == 1 and "transitions are present but states is empty or missing" in r.stdout
    d = _yaml.safe_load(orig136); d["initial_state"] = "未宣言"
    st136.write_text(_yaml.safe_dump(d, allow_unicode=True), encoding="utf-8")
    r = run(VAL / "validate.py", c136 / "specs")
    ok3 = r.returncode == 1 and "initial_state '未宣言' is not in states" in r.stdout
    st136.write_text(orig136, encoding="utf-8")
    r = run(VAL / "validate.py", c136 / "specs")
    ok4 = r.returncode == 0 and "is not in states" not in r.stdout and "states is empty or missing" not in r.stdout
    check("state states required 346", ok1 and ok2 and ok3 and ok4)

    # 141. requirement-stage direction check (issue 349): creating specs
    # pauses after the REQ items, validates and generates, and asks the
    # user to confirm the direction with the generated material. The
    # check is not an approval: REQ stays draft and the single approval
    # at the end is unchanged.
    ask141 = (SKILLS / "tora-author" / "SKILL.md").read_text(encoding="utf-8")
    sec141 = section(ask141, "### 4. 要件の方向性を確認する（新規作成と機能追加の場合）")
    ok1 = "終了チェックを先に実行" in sec141 and "生成された Markdown" in sec141 and "確認が取れるまで、機能仕様以下の項目は作らない" in sec141
    ok2 = "この確認は承認ではない" in sec141 and "draft のまま" in sec141 and "承認の記録は付けない" in sec141
    ok3 = "### 8. 承認を依頼する（必須）" in ask141 and "### 9. 報告する" in ask141
    cf141 = (SKILLS / "tora-router" / "references" / "change-flows.md").read_text(encoding="utf-8")
    ok4 = "方向性の確認" in section(cf141, "## 新規作成") and "閲覧HTMLの要件項目を基本として案内し" in section(cf141, "## 新規作成") and "この確認は承認ではなく" in section(cf141, "## 新規作成")
    ok5 = "方向性の確認" in section(cf141, "## 機能追加") and "閲覧HTMLの要件項目を基本として案内し" in section(cf141, "## 機能追加") and "この確認は承認ではなく" in section(cf141, "## 機能追加")
    hb141 = (SKILLS / "tora-router" / "references" / "handback-guide.md").read_text(encoding="utf-8")
    ok6 = "要件の方向性確認を求める場合は、承認依頼とは分けて案内する" in hb141 and "確認は承認ではなく" in hb141
    cl141 = (SKILLS / "tora-author" / "references" / "clarify.md").read_text(encoding="utf-8")
    ok7 = "自己レビュー（SKILL.md の手順6）" in cl141 and "承認依頼（手順8）" in cl141 and "SKILL.md の手順5" not in cl141
    check("req direction check 349", ok1 and ok2 and ok3 and ok4 and ok5 and ok6 and ok7)

    # 142. generated index title (issue 351): the H1 carries the project
    # title from project.yaml (project.title, falling back to
    # project.name, then to the plain heading when neither exists).
    c142 = tmp / "idxtitle"; shutil.copytree(EXAMPLE, c142, ignore=shutil.ignore_patterns("__pycache__"))
    pf142 = c142 / "specs" / "yaml" / "_project" / "project.yaml"
    d142 = _yaml.safe_load(pf142.read_text(encoding="utf-8"))
    d142["project"].pop("title")
    pf142.write_text(_yaml.safe_dump(d142, allow_unicode=True), encoding="utf-8")
    r = run(BLD / "build.py", c142 / "specs")
    idx142 = (c142 / "specs" / "markdown" / "index.md").read_text(encoding="utf-8")
    ok1 = r.returncode == 0 and idx142.startswith("# sample-auth-system 仕様目次\n")
    d142["project"].pop("name")
    pf142.write_text(_yaml.safe_dump(d142, allow_unicode=True), encoding="utf-8")
    r = run(BLD / "build.py", c142 / "specs")
    idx142 = (c142 / "specs" / "markdown" / "index.md").read_text(encoding="utf-8")
    ok2 = r.returncode == 0 and idx142.startswith("# 仕様目次\n")
    d142 = _yaml.safe_load(pf142.read_text(encoding="utf-8"))
    d142["project"]["title"] = " "
    d142["project"]["name"] = "sample-auth-system"
    pf142.write_text(_yaml.safe_dump(d142, allow_unicode=True), encoding="utf-8")
    r = run(BLD / "build.py", c142 / "specs")
    idx142 = (c142 / "specs" / "markdown" / "index.md").read_text(encoding="utf-8")
    ok3 = r.returncode == 0 and idx142.startswith("# sample-auth-system 仕様目次\n")
    d142["project"]["title"] = " 認証システム "
    pf142.write_text(_yaml.safe_dump(d142, allow_unicode=True), encoding="utf-8")
    r = run(BLD / "build.py", c142 / "specs")
    idx142 = (c142 / "specs" / "markdown" / "index.md").read_text(encoding="utf-8")
    ok4 = r.returncode == 0 and idx142.startswith("# 認証システム 仕様目次\n")
    check("index title 351", ok1 and ok2 and ok3 and ok4)

    # 143. resolving an unresolved matter (issue 353): the decided
    # content goes into the item itself, and the decision record goes
    # into a new DEC item, never into the item's body text.
    qr143 = (SKILLS / "tora-author" / "references" / "quality-review.md").read_text(encoding="utf-8")
    sec143 = section(qr143, "## 決まった後の手順（未解決事項の解決）")
    ok1 = "決定した内容で、対象の項目を更新する" in sec143 and "open_questions` から外す" in sec143
    ok2 = "決定記録（DEC）の項目を新規に作って記録する" in sec143 and "リンクを両側へ張る" in sec143
    ok3 = "対象項目の本文" in sec143 and "書き込んではいけない" in sec143 and "divergence" in sec143 and "decision" in sec143
    ok4 = "決まった後の手順は、「決まった後の手順（未解決事項の解決）」に従う" in section(qr143, "## 矛盾（食い違い）") \
        and "解釈が確定した後の手順は、「決まった後の手順（未解決事項の解決）」に従う" in section(qr143, "## 曖昧（判定できない表現と欠落）")
    ifl143 = (SKILLS / "tora-router" / "references" / "introduction-flow.md").read_text(encoding="utf-8")
    ok5 = "決まった後の手順" in ifl143 and "quality-review.md" in ifl143 and "divergence と decision" in ifl143
    cf143 = (SKILLS / "tora-router" / "references" / "change-flows.md").read_text(encoding="utf-8")
    ok6 = "決定記録そのものは項目の本文へ書き込まない" in cf143 and "quality-review.md" in cf143
    check("resolution into DEC 353", ok1 and ok2 and ok3 and ok4 and ok5 and ok6)

    # 144. unresolved matters carry their resolution proposals (issue
    # 356): proposals are drafted when the matter is recorded, written
    # into the same open_questions entry (with a recommendation and its
    # reason when there are several), and shown together with the
    # matter whenever it is presented to the user.
    qr144 = (SKILLS / "tora-author" / "references" / "quality-review.md").read_text(encoding="utf-8")
    sec144 = section(qr144, "## 未解決の扱い")
    ok1 = "記録する時点で、解決案も合わせて作り、同じ文へ含める" in sec144 and "推奨する案とその理由まで書く" in sec144 and "推奨: A" in sec144
    ok2 = "案を作れない場合は" in sec144 and "何が決まれば案が作れるか" in sec144 and "セットで示す" in sec144
    ok3 = "解決案の記録と提示は、「未解決の扱い」に従う" in section(qr144, "## 矛盾（食い違い）") \
        and "解決案の記録と提示は、「未解決の扱い」に従う" in section(qr144, "## 曖昧（判定できない表現と欠落）")
    cl144 = (SKILLS / "tora-author" / "references" / "clarify.md").read_text(encoding="utf-8")
    ok4 = "解決案も合わせて含める" in section(cl144, "## 手順")
    ask144 = (SKILLS / "tora-author" / "SKILL.md").read_text(encoding="utf-8")
    ok5 = "記録されている解決案と推奨もあわせて示す" in section(ask144, "### 9. 報告する")
    check("unresolved proposals 356", ok1 and ok2 and ok3 and ok4 and ok5)

    # 145. resolving an unresolved matter traces the impact (issue
    # 358): after the decision is reflected, the impact is identified
    # with the impact-tracing procedure, affected items are updated
    # too, sibling items carrying the same open question are cleaned
    # up, and the DEC links cover the affected items as well.
    sec145 = section(qr144, "## 決まった後の手順（未解決事項の解決）")
    ok1 = "tora-validate の `references/impact-tracing.md` の手順で特定し" in sec145 and "影響を受ける項目も決定に合わせて更新する" in sec145
    ok2 = "同じ事項を他の項目の `open_questions` にも記録している場合は" in sec145 and "それらの項目からも外し" in sec145
    ok3 = "決定を反映した項目（影響を受けて更新した項目を含む）" in sec145
    ok4 = -1 < sec145.find("解決した事項は、`open_questions` から外す") < sec145.find("決定の影響範囲は") < sec145.find("決定の経緯と理由と")
    check("resolution impact 358", ok1 and ok2 and ok3 and ok4)

    # 146. project overview poster asset (issue 360): project.yaml's
    # overview_image points to an asset under yaml/_project; build
    # copies it into the generated _project output and embeds it at
    # the top of project.md, and a missing asset fails the build.
    c = tmp / "overview"; shutil.copytree(EXAMPLE, c, ignore=shutil.ignore_patterns("__pycache__"))
    r = run(BLD / "build.py", c / "specs")
    pmd = (c / "specs/markdown/_project/project.md").read_text(encoding="utf-8")
    ok1 = r.returncode == 0 and "![プロジェクト概要](assets/project-overview.svg)" in pmd
    ok2 = (c / "specs/markdown/_project/assets/project-overview.svg").read_bytes() == \
        (c / "specs/yaml/_project/assets/project-overview.svg").read_bytes()
    c = tmp / "overview-missing"; shutil.copytree(EXAMPLE, c, ignore=shutil.ignore_patterns("__pycache__"))
    (c / "specs/yaml/_project/assets/project-overview.svg").unlink()
    r = run(BLD / "build.py", c / "specs")
    ok3 = r.returncode != 0
    init146 = (SKILLS / "tora-project-init" / "scripts" / "init.py").read_text(encoding="utf-8")
    ok4 = "overview_image" in init146
    sec146 = section(ask144, "### 4. 要件の方向性を確認する")
    ok5 = "プロジェクト概要ポスター" in sec146 and "下流の項目の内容は使わない" in sec146 and "overview_image" in sec146
    cf146 = (SKILLS / "tora-router" / "references" / "change-flows.md").read_text(encoding="utf-8")
    ok6 = "プロジェクト概要ポスター" in section(cf146, "## 新規作成") and "プロジェクト概要ポスター" in section(cf146, "## 機能追加") \
        and "材料は要件とプロジェクト概要（修正案がある場合はその内容）だけとする" in section(cf146, "## 機能追加")
    check("overview poster asset 360", ok1 and ok2 and ok3 and ok4 and ok5 and ok6)

    # 147. project description refresh at the direction check (issue 362):
    # step 4 of tora-author checks project.yaml's project description
    # against the drafted requirements before the poster is made;
    # revisions are proposed and confirmed by the user, never written
    # automatically. change-flows carries the same step for both new
    # creation and feature addition.
    sec147 = section(ask144, "### 4. 要件の方向性を確認する")
    ok1 = "プロジェクト説明" in sec147 and "照合" in sec147 and "自動では書き換えない" in sec147 \
        and "ユーザーの確認を得てから" in sec147 and "再生成" in sec147
    ok2 = sec147.index("照合") < sec147.index("プロジェクト概要ポスター")
    ok3 = "プロジェクト説明" in section(cf146, "## 新規作成") and "照合" in section(cf146, "## 新規作成") \
        and "自動では書き換えない" in section(cf146, "## 新規作成") \
        and "プロジェクト説明" in section(cf146, "## 機能追加") and "照合" in section(cf146, "## 機能追加") \
        and "自動では書き換えない" in section(cf146, "## 機能追加")
    # 492: the same check also covers how detailed the description
    # is: a thin entry (one line that does not convey the whole
    # picture) draws a fleshed-out revision proposal through the
    # same confirmation gate; the judgment is by content, not by
    # character count.
    ok4 = "詳しさも確認する" in sec147 and "全体像" in sec147 and "文字数では行わない" in sec147 \
        and "詳しく書いた修正案" in sec147 \
        and "詳しさの不足" in section(cf146, "## 新規作成") and "詳しさの不足" in section(cf146, "## 機能追加") \
        and "文字数では判断しない" in section(cf146, "## 新規作成") and "文字数では判断しない" in section(cf146, "## 機能追加")
    check("project description refresh 362", ok1 and ok2 and ok3 and ok4)

    # 148. generated diagrams (issue 364): job dependency flow from
    # job_dependencies, the interface connection diagram in systems.md
    # from participants, and the data relation diagram from the new
    # fields ref key (which also joins the fields table and the shape
    # checks; a missing ref target fails the build).
    c = tmp / "diagrams-base"; shutil.copytree(EXAMPLE, c, ignore=shutil.ignore_patterns("__pycache__"))
    r = run(BLD / "build.py", c / "specs")
    sysmd = (c / "specs/markdown/_project/systems.md").read_text(encoding="utf-8")
    ok1 = r.returncode == 0 and "flowchart TD" in sysmd and "IF-AUTH-001" in sysmd \
        and "ジョブ依存フロー図" in (c / "specs/markdown/jobs/auth/JOB-AUTH-001.md").read_text(encoding="utf-8") \
        and "ジョブ依存フロー図" in (c / "specs/markdown/jobs/auth/JOB-AUTH-002.md").read_text(encoding="utf-8") \
        and "データ関係図" in (c / "specs/markdown/data/logical/DATA-USER-001.md").read_text(encoding="utf-8") \
        and "データ関係図" in (c / "specs/markdown/data/logical/DATA-AUTH-001.md").read_text(encoding="utf-8")
    c = tmp / "diagrams-job"; shutil.copytree(EXAMPLE, c, ignore=shutil.ignore_patterns("__pycache__"))
    jf148 = c / "specs/yaml/jobs/auth/JOB-AUTH-001.yaml"
    jf148.write_text(jf148.read_text(encoding="utf-8") + "job_dependencies:\n  - { job_ref: JOB-AUTH-002, wait_for: 当日分, condition: 集計が完了していること }\n", encoding="utf-8")
    r = run(BLD / "build.py", c / "specs")
    jmd148 = (c / "specs/markdown/jobs/auth/JOB-AUTH-001.md").read_text(encoding="utf-8")
    ok2 = r.returncode == 0 and "ジョブ依存フロー図" in jmd148 \
        and jmd148.index("ジョブ依存フロー図") < jmd148.index("## 先行ジョブと起動条件") and "-->|当日分|" in jmd148 \
        and "ジョブ依存フロー図" in (c / "specs/markdown/jobs/auth/JOB-AUTH-002.md").read_text(encoding="utf-8")
    c = tmp / "diagrams-data"; shutil.copytree(EXAMPLE, c, ignore=shutil.ignore_patterns("__pycache__"))
    df148 = c / "specs/yaml/data/logical/DATA-USER-001.yaml"
    _dt148 = df148.read_text(encoding="utf-8")
    _d3 = _dt148.replace("id: DATA-USER-001", "id: DATA-USER-003") \
        .replace("  upstream: [SPEC-AUTH-001, SPEC-AUTH-002]", "  upstream: []") \
        .replace("  downstream: [DES-AUTH-001, STATE-AUTH-001, OPS-AUTH-001, PDATA-USER-001]", "  downstream: []")
    (c / "specs/yaml/data/logical/DATA-USER-003.yaml").write_text(_d3, encoding="utf-8")
    _anchor148 = "  - { name: locked_until, type: datetime, required: false, unique: false, description: ロック解除日時。未ロック時は null }"
    df148.write_text(_dt148.replace(_anchor148, _anchor148 + "\n  - { name: account_ref, type: string, required: false, unique: false, description: 論理アカウントへの参照, ref: DATA-USER-003 }\n  - { name: legacy_ref, type: string, required: false, unique: false, description: 物理アカウントへの参照, ref: PDATA-USER-001 }"), encoding="utf-8")
    r = run(BLD / "build.py", c / "specs")
    dmd148 = (c / "specs/markdown/data/logical/DATA-USER-001.md").read_text(encoding="utf-8")
    ok3 = r.returncode == 0 and "データ関係図" in dmd148 and "| 参照先 |" in dmd148 \
        and "データ関係図" in (c / "specs/markdown/data/logical/DATA-USER-003.md").read_text(encoding="utf-8") \
        and "データ関係図" not in (c / "specs/markdown/data/physical/PDATA-USER-001.md").read_text(encoding="utf-8")
    rv = run(VAL / "validate.py", c / "specs")
    ok4 = rv.returncode == 0 and "ずれ" not in (rv.stdout + rv.stderr)
    df148.write_text(df148.read_text(encoding="utf-8").replace("ref: DATA-USER-003", "ref: DATA-XXX-999"), encoding="utf-8")
    r = run(BLD / "build.py", c / "specs", "--no-validate")
    ok5 = r.returncode != 0
    tpl148 = (SKILLS / "tora-author" / "templates" / "data.yaml").read_text(encoding="utf-8")
    ok6 = "ref: <参照先のデータ項目 ID>" in tpl148 and "データ関係図" in (BLD.parent / "SKILL.md").read_text(encoding="utf-8")
    c = tmp / "diagrams-if-order"; shutil.copytree(EXAMPLE, c, ignore=shutil.ignore_patterns("__pycache__"))
    if148 = c / "specs/yaml/interfaces/IF-AUTH-001.yaml"
    _it148 = if148.read_text(encoding="utf-8")
    if148.write_text(_it148.replace("  - { system: auth-web, role: 呼出元 }\n  - { system: auth-api, role: 提供先 }",
                                    "  - { system: auth-api, role: 関係 }\n  - { system: auth-web, role: 関係 }"), encoding="utf-8")
    r = run(BLD / "build.py", c / "specs")
    smd148 = (c / "specs/markdown/_project/systems.md").read_text(encoding="utf-8")
    _api148 = next((l.split("[")[0].strip() for l in smd148.splitlines() if "auth-api" in l and '["' in l), "")
    _web148 = next((l.split("[")[0].strip() for l in smd148.splitlines() if "auth-web" in l and '["' in l), "")
    ok7 = r.returncode == 0 and _api148 and _web148 and f"{_api148} -->|ログインAPI（IF-AUTH-001）| {_web148}" in smd148
    check("generated diagrams 364", ok1 and ok2 and ok3 and ok4 and ok5 and ok6 and ok7)
finally:
    shutil.rmtree(tmp, ignore_errors=True)

# 149. generated readability 366: relation sections with titled
# links, glossary first-occurrence links, diagram reading notes,
# status and open-question marks in the index, automatic tables of
# contents for long files, and registry reference links.
if True:
    gen149 = EXAMPLE / "specs/markdown"
    sp149 = (gen149 / "specifications/common/auth/SPEC-AUTH-001.md").read_text(encoding="utf-8")
    _rel149 = re.findall(r"^- [^:]+: \[[^\]]*\]\(([^)]+)\)", sp149.split("## 関係", 1)[1], flags=re.M) if "## 関係" in sp149 else []
    _spdir149 = gen149 / "specifications/common/auth"
    ok1 = "## 関係" in sp149 and "### 上位" in sp149 and "### 下流" in sp149 \
        and "- 要件: [メールアドレスとパスワードでログインできる（REQ-AUTH-001）](" in sp149 \
        and "- テスト仕様: [ログイン成功と失敗の確認（TEST-AUTH-001）](" in sp149 and len(_rel149) >= 5 \
        and all((_spdir149 / t).exists() for t in _rel149)
    check("generated readability 366: relation subsections with titled links", ok1, sp149[-400:])
    rq2149 = (gen149 / "requirements/auth/REQ-AUTH-002.md").read_text(encoding="utf-8")
    jb2149 = (gen149 / "jobs/auth/JOB-AUTH-002.md").read_text(encoding="utf-8")
    ok2 = rq2149.count("[ロック](") == 1 and "[ロック](../../_project/glossary.md#アカウントロック)" in rq2149 \
        and "- ロック中も管理者による解除は可能であること" in rq2149 \
        and "[アカウントロック](" in jb2149
    check("generated readability 366: glossary terms linked in prose at first occurrence only", ok2, rq2149[:200])
    st149 = (gen149 / "states/auth/STATE-AUTH-001.md").read_text(encoding="utf-8")
    sys149 = (gen149 / "_project/systems.md").read_text(encoding="utf-8")
    scr149 = (gen149 / "specifications/frontend/auth/SCR-AUTH-001.md").read_text(encoding="utf-8")
    des149 = (gen149 / "designs/backend/DES-AUTH-001.md").read_text(encoding="utf-8")
    flo149 = (gen149 / "flows/auth/FLOW-AUTH-001.md").read_text(encoding="utf-8")
    ok3 = "*読み方: 矢印は状態の遷移を表し、ラベルは遷移のきっかけを表す。*" in st149 \
        and "*読み方: 矢印は呼び出す側から提供する側へ向かい" in sys149 \
        and "*読み方: 矢印は画面の遷移を表し" in scr149 \
        and "*読み方: 矢印は依存の向きを表し" in des149 \
        and "*読み方: 段階の順序を表し" in flo149
    check("generated readability 366: diagram reading notes", ok3, st149[:200])
    idx149 = (gen149 / "index.md").read_text(encoding="utf-8")
    ok4 = "(specifications/common/auth/SPEC-AUTH-001.md) | 承認済み |" in idx149
    check("generated readability 366: status mark in the index", ok4, idx149[:300])
    nfr149 = (gen149 / "nonfunctional/NFR-AUTH-001.md").read_text(encoding="utf-8")
    ok5 = "## 目次" in sp149 and "- [業務ルール](#業務ルール)" in sp149 and "## 目次" not in nfr149
    check("generated readability 366: automatic toc only for long files", ok5, sp149[:400])
    job149 = (gen149 / "jobs/auth/JOB-AUTH-001.md").read_text(encoding="utf-8")
    if149 = (gen149 / "interfaces/IF-AUTH-001.md").read_text(encoding="utf-8")
    ok6 = "[auth.lock_minutes](../../_project/params.md#auth-lock_minutes)" in job149 \
        and "[auth.lock_released](../../_project/logs.md#auth-lock_released)" in job149 \
        and "[auth.lock_screen_viewed](../_project/metrics.md#auth-lock_screen_viewed)" in if149 \
        and "[E-AUTH-001](../../../_project/errors.md#e-auth-001)" in sp149
    check("generated readability 366: registry reference links", ok6, job149[:300])
    c = pathlib.Path(tempfile.mkdtemp(prefix="tora-tests-149-"))
    try:
        shutil.copytree(EXAMPLE, c / "ex")
        rq149 = c / "ex/specs/yaml/requirements/auth/REQ-AUTH-001.yaml"
        t149 = rq149.read_text(encoding="utf-8").replace("status: approved", "status: draft")
        t149 = t149.replace("approved_by: sample-reviewer\n", "").replace("approved_at: 2026-11-20\n", "")
        rq149.write_text(t149 + "open_questions:\n  - ロックの対象範囲を確認中。\n", encoding="utf-8")
        r = run(BLD / "build.py", c / "ex/specs")
        idx149b = (c / "ex/specs/markdown/index.md").read_text(encoding="utf-8")
        _row149b = next((ln for ln in idx149b.splitlines() if "REQ-AUTH-001" in ln), "")
        ok7 = r.returncode == 0 and "| 下書き |" in _row149b and _row149b.endswith("| 未決事項あり |")
        check("generated readability 366: draft and open-question marks in the index", ok7, (r.stdout + r.stderr)[-300:])
    finally:
        shutil.rmtree(c, ignore_errors=True)
    c = pathlib.Path(tempfile.mkdtemp(prefix="tora-tests-149b-"))
    try:
        shutil.copytree(EXAMPLE, c / "ex")
        j149 = c / "ex/specs/yaml/jobs/auth/JOB-AUTH-001.yaml"
        j149.write_text(j149.read_text(encoding="utf-8") + "job_dependencies:\n  - { job_ref: JOB-AUTH-002, wait_for: 当日分, condition: 前日の集計が完了していること }\n", encoding="utf-8")
        d149 = c / "ex/specs/yaml/data/logical/DATA-USER-001.yaml"
        d149.write_text(d149.read_text(encoding="utf-8").replace("{ name: email, type:", "{ name: email, ref: PDATA-USER-001, type:"), encoding="utf-8")
        g149 = c / "ex/specs/yaml/_project/glossary.yaml"
        g149.write_text(g149.read_text(encoding="utf-8") + "  - { term: ユーザ, aliases: [], definition: システムの利用者。 }\n", encoding="utf-8")
        q149 = c / "ex/specs/yaml/requirements/auth/REQ-AUTH-001.yaml"
        _lines149 = q149.read_text(encoding="utf-8").splitlines()
        _i149 = next(j for j, l in enumerate(_lines149) if l.startswith("description:"))
        _lines149.insert(_i149 + 1, "  登録済みのユーザーは、ブロック対象ではない。")
        q149.write_text("\n".join(_lines149) + "\n", encoding="utf-8")
        r = run(BLD / "build.py", c / "ex/specs")
        g149o = c / "ex/specs/markdown"
        job149b = (g149o / "jobs/auth/JOB-AUTH-001.md").read_text(encoding="utf-8") if r.returncode == 0 else ""
        dat149b = (g149o / "data/logical/DATA-USER-001.md").read_text(encoding="utf-8") if r.returncode == 0 else ""
        req149b = (g149o / "requirements/auth/REQ-AUTH-001.md").read_text(encoding="utf-8") if r.returncode == 0 else ""
        ok8 = r.returncode == 0 and "*読み方: 矢印は先行ジョブから後続ジョブへ向かい" in job149b \
            and "*読み方: 矢印は参照する側から参照される側へ向かい" in dat149b \
            and "登録済みのユーザーは、ブロック対象ではない" in req149b and "[ユーザ](" not in req149b
        check("generated readability 366: job and data notes, katakana compound guard", ok8, (r.stdout + r.stderr)[-300:])
    finally:
        shutil.rmtree(c, ignore_errors=True)

# 150. data overview diagram 370/372/384: the combined data relation
# diagram lives on its own page (_project/data-relations.md); the
# index links to it from the project chapter only (384 removed the
# data chapter link), and the index itself carries no diagram.
# With no refs there is no page and no link.
if True:
    idx150 = (EXAMPLE / "specs/markdown/index.md").read_text(encoding="utf-8")
    page150 = (EXAMPLE / "specs/markdown/_project/data-relations.md").read_text(encoding="utf-8")
    _seg150 = idx150.split("## データ\n", 1)[1].split("\n## ", 1)[0] if "## データ\n" in idx150 else ""
    ok1 = "```mermaid" not in idx150 and "データ関連図" not in _seg150 \
        and idx150.count("| 図 | [データ関連図](_project/data-relations.md) |") == 1 \
        and idx150.index("## プロジェクト共通") < idx150.index("| 図 | [データ関連図](_project/data-relations.md) |") < idx150.index("## 要件") \
        and page150.startswith("# データ関連図\n") and "-->|user_ref|" in page150 \
        and "*読み方: 矢印は参照する側から参照される側へ向かい" in page150
    check("data overview diagram 372: dedicated page linked from the project chapter only", ok1, idx150[:300])
    c = pathlib.Path(tempfile.mkdtemp(prefix="tora-tests-150-"))
    try:
        shutil.copytree(EXAMPLE, c / "ex")
        (c / "ex/specs/yaml/data/logical/DATA-AUTH-001.yaml").unlink()
        sp150 = c / "ex/specs/yaml/specifications/common/auth/SPEC-AUTH-002.yaml"
        sp150.write_text(sp150.read_text(encoding="utf-8").replace(", DATA-AUTH-001", ""), encoding="utf-8")
        jb150 = c / "ex/specs/yaml/jobs/auth/JOB-AUTH-002.yaml"
        jb150.write_text(jb150.read_text(encoding="utf-8").replace(", DATA-AUTH-001", ""), encoding="utf-8")
        r = run(BLD / "build.py", c / "ex/specs")
        idx150b = (c / "ex/specs/markdown/index.md").read_text(encoding="utf-8") if r.returncode == 0 else ""
        ok2 = r.returncode == 0 and "## データ" in idx150b and "data-relations.md" not in idx150b \
            and not (c / "ex/specs/markdown/_project/data-relations.md").exists()
        check("data overview diagram 372: no page and no link without refs", ok2, (r.stdout + r.stderr)[-300:])
    finally:
        shutil.rmtree(c, ignore_errors=True)
    c = pathlib.Path(tempfile.mkdtemp(prefix="tora-tests-150b-"))
    try:
        shutil.copytree(EXAMPLE, c / "ex")
        du150 = c / "ex/specs/yaml/data/logical/DATA-USER-001.yaml"
        du150.write_text(du150.read_text(encoding="utf-8").replace("{ name: locked_until, type:", "{ name: locked_until, ref: DATA-AUTH-001, type:"), encoding="utf-8")
        r = run(BLD / "build.py", c / "ex/specs")
        page150c = (c / "ex/specs/markdown/_project/data-relations.md").read_text(encoding="utf-8") if r.returncode == 0 else ""
        ok3 = r.returncode == 0 and "-->|user_ref|" in page150c and "-->|locked_until|" in page150c and page150c.count("```mermaid") == 1
        check("data overview diagram 372: every ref becomes an edge on the page", ok3, (r.stdout + r.stderr)[-300:])
    finally:
        shutil.rmtree(c, ignore_errors=True)
    c = pathlib.Path(tempfile.mkdtemp(prefix="tora-tests-150c-"))
    try:
        shutil.copytree(EXAMPLE, c / "ex")
        shutil.rmtree(c / "ex/specs/yaml/_project")
        shutil.rmtree(c / "ex/specs/markdown")
        r = run(BLD / "build.py", c / "ex/specs", "--no-validate")
        page150d = c / "ex/specs/markdown/_project/data-relations.md"
        ok4 = r.returncode == 0 and page150d.exists() and "-->|user_ref|" in page150d.read_text(encoding="utf-8") \
            and sorted(p.name for p in (c / "ex/specs/markdown/_project").glob("*.md")) == ["changes.md", "data-relations.md", "screen-transitions.md"]
        check("data overview diagram 372: page is written even without project settings or registries", ok4, (r.stdout + r.stderr)[-300:])
    finally:
        shutil.rmtree(c, ignore_errors=True)

# 151. field order 374: generated item pages follow a canonical
# reading order regardless of the YAML key order: rationale right
# after the description, main content first, registry references
# (params / errors / logs / metrics) after the main content, and
# open questions last.
if True:
    sp151 = (EXAMPLE / "specs/markdown/specifications/common/auth/SPEC-AUTH-001.md").read_text(encoding="utf-8")
    ok1 = sp151.index("メールアドレスとパスワードを受け取り") < sp151.index("**理由**:") < sp151.index("## 事前条件") \
        and sp151.index("## 事前条件") < sp151.index("## 入力") < sp151.index("## 業務ルール") < sp151.index("## 例外処理") < sp151.index("## エラーコード") and "判断表" not in sp151 \
        and sp151.index("## エラーコード") < sp151.index("## ログイベント") < sp151.index("## 計測イベント") < sp151.index("## 関係")
    jb151 = (EXAMPLE / "specs/markdown/jobs/auth/JOB-AUTH-001.md").read_text(encoding="utf-8")
    sp151b = (EXAMPLE / "specs/markdown/specifications/common/auth/SPEC-AUTH-002.md").read_text(encoding="utf-8")
    ok2 = jb151.index("## 基本情報") < jb151.index("## ログイベント") and "| スケジュール | 1分ごと |" in jb151 \
        and sp151b.index("## 業務ルール") < sp151b.index("## 共通パラメータ") < sp151b.index("## エラーコード")
    check("field order 374: canonical reading order in the example", ok1 and ok2, sp151[:200])
    c = pathlib.Path(tempfile.mkdtemp(prefix="tora-tests-151-"))
    try:
        shutil.copytree(EXAMPLE, c / "ex")
        src151 = c / "ex/specs/yaml/specifications/common/auth/SPEC-AUTH-001.yaml"
        _d151 = _yaml.safe_load(src151.read_text(encoding="utf-8"))
        src151.write_text(_yaml.safe_dump(dict(reversed(list(_d151.items()))), allow_unicode=True, sort_keys=False), encoding="utf-8")
        r = run(BLD / "build.py", c / "ex/specs")
        gen151 = (c / "ex/specs/markdown/specifications/common/auth/SPEC-AUTH-001.md").read_text(encoding="utf-8") if r.returncode == 0 else ""
        heads = lambda t: [ln for ln in t.splitlines() if ln.startswith("## ")]
        ok3 = r.returncode == 0 and heads(gen151) == heads(sp151)
        check("field order 374: YAML key order does not change the section order", ok3, (r.stdout + r.stderr)[-300:])
    finally:
        shutil.rmtree(c, ignore_errors=True)
    c = pathlib.Path(tempfile.mkdtemp(prefix="tora-tests-151b-"))
    try:
        shutil.copytree(EXAMPLE, c / "ex")
        src151b = c / "ex/specs/yaml/jobs/auth/JOB-AUTH-001.yaml"
        _d151b = _yaml.safe_load(src151b.read_text(encoding="utf-8"))
        src151b.write_text(_yaml.safe_dump(dict(reversed(list(_d151b.items()))), allow_unicode=True, sort_keys=False), encoding="utf-8")
        r = run(BLD / "build.py", c / "ex/specs")
        gen151b = (c / "ex/specs/markdown/jobs/auth/JOB-AUTH-001.md").read_text(encoding="utf-8") if r.returncode == 0 else ""
        heads = lambda t: [ln for ln in t.splitlines() if ln.startswith("## ")]
        ok4 = r.returncode == 0 and heads(gen151b) == heads(jb151)
        check("field order 374: job section order and the appended diagram survive a key shuffle", ok4, (r.stdout + r.stderr)[-300:])
    finally:
        shutil.rmtree(c, ignore_errors=True)

# 152. description section 376: the description opens the item
# page as its own 概要 section (the rationale and the layout stay
# inside it), the TOC lists it, and an item without a description
# gets no such section.
if True:
    sp152 = (EXAMPLE / "specs/markdown/specifications/common/auth/SPEC-AUTH-001.md").read_text(encoding="utf-8")
    ok1 = "- [概要](#概要)" in sp152 \
        and sp152.index("## 概要") < sp152.index("メールアドレスとパスワードを受け取り") < sp152.index("**理由**:") < sp152.index("## 事前条件")
    scr152 = (EXAMPLE / "specs/markdown/specifications/frontend/auth/SCR-AUTH-001.md").read_text(encoding="utf-8")
    ok2 = scr152.index("## 概要") < scr152.index("![レイアウト図（通常時）]") < scr152.index("## 項目")
    check("description section 376: description under its own heading", ok1 and ok2, sp152[:200])
    c = pathlib.Path(tempfile.mkdtemp(prefix="tora-tests-152-"))
    try:
        shutil.copytree(EXAMPLE, c / "ex")
        src152 = c / "ex/specs/yaml/specifications/common/auth/SPEC-AUTH-002.yaml"
        _d152 = _yaml.safe_load(src152.read_text(encoding="utf-8"))
        del _d152["description"]
        src152.write_text(_yaml.safe_dump(_d152, allow_unicode=True, sort_keys=False), encoding="utf-8")
        r = run(BLD / "build.py", c / "ex/specs", "--no-validate")
        gen152 = (c / "ex/specs/markdown/specifications/common/auth/SPEC-AUTH-002.md").read_text(encoding="utf-8") if r.returncode == 0 else ""
        ok3 = r.returncode == 0 and "## 概要" not in gen152
        check("description section 376: no section without a description", ok3, (r.stdout + r.stderr)[-300:])
    finally:
        shutil.rmtree(c, ignore_errors=True)
    c = pathlib.Path(tempfile.mkdtemp(prefix="tora-tests-152b-"))
    try:
        shutil.copytree(EXAMPLE, c / "ex")
        src152b = c / "ex/specs/yaml/specifications/common/auth/SPEC-AUTH-002.yaml"
        _d152b = _yaml.safe_load(src152b.read_text(encoding="utf-8"))
        _d152b["description"] = "```\nGET /login\n```\n\nログイン画面を表示する。"
        src152b.write_text(_yaml.safe_dump(_d152b, allow_unicode=True, sort_keys=False), encoding="utf-8")
        r = run(BLD / "build.py", c / "ex/specs")
        gen152b = (c / "ex/specs/markdown/specifications/common/auth/SPEC-AUTH-002.md").read_text(encoding="utf-8") if r.returncode == 0 else ""
        ok4 = r.returncode == 0 and gen152b.index("## 概要") < gen152b.index("```") < gen152b.index("ログイン画面を表示する。")
        check("description section 376: a description starting with a code fence still opens the section", ok4, (r.stdout + r.stderr)[-300:])
    finally:
        shutil.rmtree(c, ignore_errors=True)

# 153. rationale discipline 378: the authoring guidance limits
# rationale to reasons about the subject (the behavior, values and
# constraints the item defines); reasons about how the documents
# are organized belong to a DEC, not to an item. The example
# follows the rule.
if True:
    ask153 = (SKILLS / "tora-author/SKILL.md").read_text(encoding="utf-8")
    ok1 = "理由には、対象（その項目が定める振る舞い・値・制約）についての理由を書く" in ask153 \
        and "仕様書の作り方についての理由は書かない" in ask153 \
        and "項目の理由ではなく決定記録（DEC）に記録する" in ask153
    org_phrases = ["1か所で定義", "一箇所で定め", "分けて管理", "一元管理するため", "書き散らさず", "伝わりにくい", "解釈をそろえる", "1対1で対応", "項目定義がずれる", "検証できる形にする"]
    bad153 = []
    for _yf in (EXAMPLE / "specs/yaml").rglob("*.yaml"):
        if "_project" in _yf.parts or "tools" in _yf.parts or "_plans" in _yf.parts:
            continue
        _yd = _yaml.safe_load(_yf.read_text(encoding="utf-8"))
        if isinstance(_yd, dict) and _yd.get("rationale"):
            if any(p in str(_yd["rationale"]) for p in org_phrases):
                bad153.append(_yd.get("id"))
    ok2 = not bad153
    check("rationale discipline 378: guidance and example keep rationale about the subject", ok1 and ok2, str(bad153))

# 154. index chapter order 380: the generated index reads in spec
# order -- state right after data, design after the specification
# chapters and before job/deployment/operation -- and the
# data-relations page is linked from the project chapter only
# (384 removed the data chapter link; from neither when absent).
if True:
    idx154 = (EXAMPLE / "specs/markdown/index.md").read_text(encoding="utf-8")
    ok1 = idx154.index("## データ\n") < idx154.index("## 状態遷移") < idx154.index("## 非機能要件") \
        and idx154.index("## 権限マトリクス") < idx154.index("## 設計") < idx154.index("## バッチ・ジョブ")
    _link154 = "| 図 | [データ関連図](_project/data-relations.md) |"
    ok2 = idx154.count(_link154) == 1 \
        and idx154.index("## プロジェクト共通") < idx154.index(_link154) < idx154.index("## 要件")
    c = pathlib.Path(tempfile.mkdtemp(prefix="tora-tests-154-")); shutil.copytree(EXAMPLE, c / "ex")
    _da154 = c / "ex/specs/yaml/data/logical/DATA-AUTH-001.yaml"
    _dt154 = _da154.read_text(encoding="utf-8")
    _da154.write_text("\n".join(_l for _l in _dt154.splitlines() if "ref: DATA-USER-001" not in _l) + "\n", encoding="utf-8")
    r = run(BLD / "build.py", c / "ex/specs")
    idx154b = (c / "ex/specs/markdown/index.md").read_text(encoding="utf-8")
    ok4 = r.returncode == 0 and "data-relations" not in idx154b \
        and not (c / "ex/specs/markdown/_project/data-relations.md").exists()
    shutil.rmtree(c, ignore_errors=True)
    heads154 = [_l for _l in idx154.splitlines() if _l.startswith("## ")]
    ok5 = heads154 == ["## 読み始め", "## プロジェクト共通", "## 要件", "## 業務フロー", "## 機能仕様", "## 画面仕様", "## インターフェース", "## データ", "## 状態遷移", "## 非機能要件", "## 権限マトリクス", "## 設計", "## バッチ・ジョブ", "## デプロイ・環境仕様", "## 運用仕様", "## 決定記録", "## 方針", "## テスト仕様"]
    check("index chapter order 380: state after data, design before job, data-relations linked from the project chapter", ok1 and ok2 and ok4 and ok5, f"{ok1} {ok2} {ok4} {ok5}")

# 155. generated sufficiency 382: item pages carry the registry
# content as tables, short scalar values are gathered into a
# basic-information table, the index explains itself and shows a
# one-line description per item, and relations carry type labels
# in reading order.
if True:
    sp155 = (EXAMPLE / "specs/markdown/specifications/common/auth/SPEC-AUTH-001.md").read_text(encoding="utf-8")
    ok1 = "| [E-AUTH-001](../../../_project/errors.md#e-auth-001) | ログインの資格情報が一致しないときに発生する | メールアドレスまたはパスワードが正しくありません | 401 | 警告 |" in sp155 \
        and "| [auth.login_failure](../../../_project/logs.md#auth-login_failure) | ログインが失敗したときに記録する | ログインに失敗しました（ユーザーID: {ユーザーID}、失敗回数: {失敗回数}） | 警告 |" in sp155 \
        and "| [auth.login_succeeded](../../../_project/metrics.md#auth-login_succeeded) | ログインが成功したこと |" in sp155
    jb155 = (EXAMPLE / "specs/markdown/jobs/auth/JOB-AUTH-001.md").read_text(encoding="utf-8")
    ok1 = ok1 and "| [auth.lock_minutes](../../_project/params.md#auth-lock_minutes) | 30 | 分 |" in jb155
    rq155 = (EXAMPLE / "specs/markdown/requirements/auth/REQ-AUTH-001.md").read_text(encoding="utf-8")
    dep155 = (EXAMPLE / "specs/markdown/deployments/auth/DEP-AUTH-001.md").read_text(encoding="utf-8")
    pol155 = (EXAMPLE / "specs/markdown/policies/POL-0001.md").read_text(encoding="utf-8")
    ok2 = "## 基本情報" in rq155 and "| 優先度 | 必須 |" in rq155 and "| 分類 | 機能 |" in rq155 \
        and "## 優先度" not in rq155 and "## 切り戻しの境界" in dep155 and "## 方針" in pol155
    idx155 = (EXAMPLE / "specs/markdown/index.md").read_text(encoding="utf-8")
    ok3 = "目的: ログインとアカウントロックの仕様を" in idx155 and "対象範囲: ログイン、" in idx155 \
        and "未決事項がある項目と要再確認の項目には「印」の列に印が付く" in idx155 \
        and "(requirements/auth/REQ-AUTH-001.md) | 承認済み | 登録済みの利用者がメールアドレスとパスワードでログインできること。 |" in idx155
    _down155 = sp155.split("### 下流\n", 1)[1] if "### 下流\n" in sp155 else ""
    _rel155 = [_l for _l in _down155.splitlines() if _l.startswith("- ") and ": [" in _l]
    ok4 = "## 関係" in sp155 and "### 上位" in sp155 and len(_rel155) == 6 and _rel155[0].startswith("- 画面仕様:") and _rel155[-1].startswith("- テスト仕様:") \
        and _down155.index("- データ:") < _down155.index("- 権限マトリクス:") < _down155.index("- 設計:")
    c = pathlib.Path(tempfile.mkdtemp(prefix="tora-tests-155-")); shutil.copytree(EXAMPLE, c / "ex")
    _sp155 = c / "ex/specs/yaml/specifications/common/auth/SPEC-AUTH-001.yaml"
    _sp155.write_text(_sp155.read_text(encoding="utf-8").replace("error_codes: [E-AUTH-001, E-AUTH-002]", "error_codes: [E-AUTH-001, E-AUTH-002, E-UNKNOWN-999]"), encoding="utf-8")
    r = run(BLD / "build.py", c / "ex/specs", "--no-validate")
    sp155b = (c / "ex/specs/markdown/specifications/common/auth/SPEC-AUTH-001.md").read_text(encoding="utf-8") if r.returncode == 0 else ""
    ok5 = r.returncode == 0 and "- E-UNKNOWN-999" in sp155b and "| コード | メッセージ |" not in sp155b
    shutil.rmtree(c, ignore_errors=True)
    ok6 = rq155.index("**理由**") < rq155.index("## 基本情報") < rq155.index("## 受け入れ条件の参照先")
    c = pathlib.Path(tempfile.mkdtemp(prefix="tora-tests-155b-")); shutil.copytree(EXAMPLE, c / "ex")
    _rq155 = c / "ex/specs/yaml/requirements/auth/REQ-AUTH-001.yaml"
    _long155 = "あ" * 130
    _rq155.write_text(_rq155.read_text(encoding="utf-8").replace("登録済みの利用者がメールアドレスとパスワードでログインできること。", _long155), encoding="utf-8")
    r = run(BLD / "build.py", c / "ex/specs")
    idx155b = (c / "ex/specs/markdown/index.md").read_text(encoding="utf-8") if r.returncode == 0 else ""
    ok7 = r.returncode == 0 and ("| " + "あ" * 120 + "… |") in idx155b and _long155 not in idx155b
    shutil.rmtree(c, ignore_errors=True)
    c = pathlib.Path(tempfile.mkdtemp(prefix="tora-tests-155c-"))
    try:
        shutil.copytree(EXAMPLE, c / "ex")
        shutil.rmtree(c / "ex/specs/yaml/_project")
        shutil.rmtree(c / "ex/specs/markdown")
        r = run(BLD / "build.py", c / "ex/specs", "--no-validate")
        idx155c = (c / "ex/specs/markdown/index.md").read_text(encoding="utf-8") if r.returncode == 0 else ""
        ok8 = r.returncode == 0 and "目的: " not in idx155c and "対象範囲: " not in idx155c \
            and idx155c.startswith("# 仕様目次\n\n> 生成物につき編集禁止")
    finally:
        shutil.rmtree(c, ignore_errors=True)
    check("generated sufficiency 382: registry tables, basic information, richer index, typed relations", ok1 and ok2 and ok3 and ok4 and ok5 and ok6 and ok7 and ok8, f"{ok1} {ok2} {ok3} {ok4} {ok5} {ok6} {ok7} {ok8}")

# 156. relation subsections 384/386: upstream and downstream are
# subsections of the relation section; a direction with no entries
# gets no subsection, and with neither direction there is no
# relation section at all; unknown ids stay plain lines inside
# their direction's subsection.
if True:
    rq156 = (EXAMPLE / "specs/markdown/requirements/auth/REQ-AUTH-001.md").read_text(encoding="utf-8")
    ok1 = "## 関係" in rq156 and "### 下流" in rq156 and "### 上位" not in rq156
    c = pathlib.Path(tempfile.mkdtemp(prefix="tora-tests-156-")); shutil.copytree(EXAMPLE, c / "ex")
    _sp156 = c / "ex/specs/yaml/specifications/common/auth/SPEC-AUTH-001.yaml"
    _t156 = _sp156.read_text(encoding="utf-8")
    _sp156.write_text(_t156.replace("downstream: [SCR-AUTH-001", "downstream: [NOPE-XXX-999, SCR-AUTH-001"), encoding="utf-8")
    r = run(BLD / "build.py", c / "ex/specs", "--no-validate")
    sp156 = (c / "ex/specs/markdown/specifications/common/auth/SPEC-AUTH-001.md").read_text(encoding="utf-8") if r.returncode == 0 else ""
    _down156 = sp156.split("### 下流\n", 1)[1] if "### 下流\n" in sp156 else ""
    ok2 = r.returncode == 0 and "\n- NOPE-XXX-999\n" in _down156 and "[NOPE-XXX-999" not in sp156 and sp156.count("NOPE-XXX-999") == 2
    shutil.rmtree(c, ignore_errors=True)
    c = pathlib.Path(tempfile.mkdtemp(prefix="tora-tests-156b-")); shutil.copytree(EXAMPLE, c / "ex")
    _rq156 = c / "ex/specs/yaml/requirements/auth/REQ-AUTH-001.yaml"
    _rq156.write_text(_rq156.read_text(encoding="utf-8").replace("downstream: [SPEC-AUTH-001, NFR-AUTH-001]", "downstream: []"), encoding="utf-8")
    r = run(BLD / "build.py", c / "ex/specs", "--no-validate")
    rq156b = (c / "ex/specs/markdown/requirements/auth/REQ-AUTH-001.md").read_text(encoding="utf-8") if r.returncode == 0 else ""
    ok3 = r.returncode == 0 and "## 関係" not in rq156b and "### 上位" not in rq156b and "### 下流" not in rq156b
    shutil.rmtree(c, ignore_errors=True)
    ok4 = "### 上位" in sp156 and "### 下流" in sp156 and sp156.index("### 上位") < sp156.index("### 下流")
    check("relation subsections 386: subsection per direction, absent direction omitted, unknown id plain", ok1 and ok2 and ok3 and ok4, f"{ok1} {ok2} {ok3} {ok4}")

# 157. index project chapter 392: the project chapter is grouped
# into settings / registries / diagrams; registry lines carry a
# one-line description and entry counts (terms for the glossary),
# as do the settings and diagram lines. An empty registry
# drops its line, and with no registries the group label goes too.
if True:
    idx157 = (EXAMPLE / "specs/markdown/index.md").read_text(encoding="utf-8")
    ok1 = "| 分類 | ページ | 説明 |" in idx157 \
        and "| 設定 | [プロジェクト設定](_project/project.md) | 目的・背景・対象範囲、仕様書の適用方針 |" in idx157 \
        and "| 登録簿 | [用語集](_project/glossary.md) | プロジェクトで使う用語の定義（2語） |" in idx157 \
        and "| 登録簿 | [共通パラメータ](_project/params.md) | 項目をまたいで使うパラメータの定義（2件） |" in idx157 \
        and "| 登録簿 | [エラーコード一覧](_project/errors.md) | エラーコードとメッセージの定義（3件） |" in idx157 \
        and "| 登録簿 | [ログ一覧](_project/logs.md) | ログイベントと記録項目の定義（4件） |" in idx157 \
        and "| 登録簿 | [連携システム一覧](_project/systems.md) | 連携先システムの情報（2件） |" in idx157 \
        and "| 登録簿 | [計測イベント一覧](_project/metrics.md) | 計測イベントの定義（2件） |" in idx157 \
        and "| 登録簿 | [営業日カレンダー一覧](_project/calendars.md) | 営業日と休日の定義（1件） |" in idx157 \
        and "| 登録簿 | [デザイントークン](_project/design.md) | 色や余白などのデザインの共通値（3件） |" in idx157 \
        and "| 登録簿 | [通知一覧](_project/notifications.md) | 通知の送信先と文面の定義（1件） |" in idx157 \
        and "| 図 | [データ関連図](_project/data-relations.md) | データ項目全体の参照関係 |" in idx157 \
        and idx157.index("| 設定 |") < idx157.index("| 登録簿 |") < idx157.index("| 図 |") < idx157.index("## 要件")
    c = pathlib.Path(tempfile.mkdtemp(prefix="tora-tests-157-")); shutil.copytree(EXAMPLE, c / "ex")
    (c / "ex/specs/yaml/_project/params.yaml").write_text("parameters: []\n", encoding="utf-8")
    r = run(BLD / "build.py", c / "ex/specs", "--no-validate")
    idx157b = (c / "ex/specs/markdown/index.md").read_text(encoding="utf-8") if r.returncode == 0 else ""
    ok2 = r.returncode == 0 and "params.md" not in idx157b and "| 登録簿 |" in idx157b and "errors.md" in idx157b
    shutil.rmtree(c, ignore_errors=True)
    c = pathlib.Path(tempfile.mkdtemp(prefix="tora-tests-157b-")); shutil.copytree(EXAMPLE, c / "ex")
    for _f157 in ("glossary", "params", "errors", "logs", "systems", "metrics", "calendars", "design", "notifications"):
        (c / f"ex/specs/yaml/_project/{_f157}.yaml").unlink()
    shutil.rmtree(c / "ex/specs/markdown")
    r = run(BLD / "build.py", c / "ex/specs", "--no-validate")
    idx157c = (c / "ex/specs/markdown/index.md").read_text(encoding="utf-8") if r.returncode == 0 else ""
    ok3 = r.returncode == 0 and "| 設定 | [プロジェクト設定](_project/project.md) |" in idx157c and "| 登録簿 |" not in idx157c \
        and "| 図 | [データ関連図](_project/data-relations.md) |" in idx157c
    shutil.rmtree(c, ignore_errors=True)
    c = pathlib.Path(tempfile.mkdtemp(prefix="tora-tests-157c-")); shutil.copytree(EXAMPLE, c / "ex")
    (c / "ex/specs/yaml/_project/logs.yaml").write_text("logs: []\ncommon_fields: [user_id, occurred_at]\n", encoding="utf-8")
    r = run(BLD / "build.py", c / "ex/specs", "--no-validate")
    idx157d = (c / "ex/specs/markdown/index.md").read_text(encoding="utf-8") if r.returncode == 0 else ""
    _log157 = next((ln for ln in idx157d.splitlines() if "ログ一覧" in ln), "")
    ok4 = r.returncode == 0 and _log157 == "| 登録簿 | [ログ一覧](_project/logs.md) | ログイベントと記録項目の定義 |"
    shutil.rmtree(c, ignore_errors=True)
    check("index project chapter 392: grouped chapter with counts and descriptions", ok1 and ok2 and ok3 and ok4, f"{ok1} {ok2} {ok3} {ok4}")

# 158. overview diagram pages 389/466: the screen transitions of
# the whole project get their own page in _project, linked from
# the index figure group; the state transitions page is abolished
# (466: state transitions close inside one item, so a merged page
# only duplicates the item pages). A project whose screens have
# no transitions gets no screen page either.
if True:
    gp158 = EXAMPLE / "specs/markdown/_project"
    scr158 = (gp158 / "screen-transitions.md").read_text(encoding="utf-8") if (gp158 / "screen-transitions.md").exists() else ""
    sta158 = (gp158 / "state-transitions.md").read_text(encoding="utf-8") if (gp158 / "state-transitions.md").exists() else ""
    idx158 = (EXAMPLE / "specs/markdown/index.md").read_text(encoding="utf-8")
    ok1 = scr158.startswith("# 画面遷移図\n") and "flowchart TD" in scr158 and "ログイン画面（SCR-AUTH-001）" in scr158 \
        and "ダッシュボード画面" in scr158 and "-->|ok|" in scr158 and "読み方: 矢印は画面の遷移を表し" in scr158
    ok2 = sta158 == "" and not (gp158 / "state-transitions.md").exists() and "state-transitions" not in idx158
    ok3 = "| 図 | [画面遷移図](_project/screen-transitions.md) | 画面全体の遷移関係 |" in idx158 \
        and idx158.index("[画面遷移図]") < idx158.index("[データ関連図]")
    c = pathlib.Path(tempfile.mkdtemp(prefix="tora-tests-158-")); shutil.copytree(EXAMPLE, c / "ex")
    _p158a = c / "ex/specs/yaml/specifications/frontend/auth/SCR-AUTH-001.yaml"
    _scr158 = _yaml.safe_load(_p158a.read_text(encoding="utf-8")); _scr158["transitions"] = []
    _p158a.write_text(_yaml.safe_dump(_scr158, allow_unicode=True, sort_keys=False), encoding="utf-8")
    _p158b = c / "ex/specs/yaml/states/auth/STATE-AUTH-001.yaml"
    _sta158 = _yaml.safe_load(_p158b.read_text(encoding="utf-8")); _sta158["transitions"] = []
    _p158b.write_text(_yaml.safe_dump(_sta158, allow_unicode=True, sort_keys=False), encoding="utf-8")
    shutil.rmtree(c / "ex/specs/markdown")
    r = run(BLD / "build.py", c / "ex/specs", "--no-validate")
    idx158b = (c / "ex/specs/markdown/index.md").read_text(encoding="utf-8") if r.returncode == 0 else ""
    ok4 = r.returncode == 0 and not (c / "ex/specs/markdown/_project/screen-transitions.md").exists() \
        and not (c / "ex/specs/markdown/_project/state-transitions.md").exists() \
        and "screen-transitions" not in idx158b and "state-transitions" not in idx158b \
        and "| 図 | [データ関連図](_project/data-relations.md) |" in idx158b
    shutil.rmtree(c, ignore_errors=True)
    c = pathlib.Path(tempfile.mkdtemp(prefix="tora-tests-158b-")); shutil.copytree(EXAMPLE, c / "ex")
    (c / "ex/specs/yaml/states/auth/STATE-AUTH-002.yaml").write_text(
        "id: STATE-AUTH-002\ntype: state\ntitle: 処理の状態遷移\ndomain: auth\ncomponent: common\nstatus: draft\nversion: 0.1\nowner: okada\nlinks: {upstream: [], downstream: []}\ndescription: 状態名の重なりを確認するための状態仕様。\nrationale: テスト用である。\ninitial_state: 通常\nstates: [通常, 処理中]\ntransitions:\n  - {from: 通常, to: 処理中, trigger: 処理を開始した}\n",
        encoding="utf-8")
    (c / "ex/specs/yaml/specifications/frontend/auth/SCR-AUTH-002.yaml").write_text(
        "id: SCR-AUTH-002\ntype: screen\ntitle: ログイン画面\ndomain: auth\ncomponent: frontend\nstatus: draft\nversion: 0.1\nowner: okada\nlinks: {upstream: [], downstream: []}\ndescription: タイトルの重なりを確認するための画面。\nrationale: テスト用である。\nfields: []\nactions: []\ntransitions:\n  - {on: done, to: 完了画面}\n",
        encoding="utf-8")
    shutil.rmtree(c / "ex/specs/markdown")
    r = run(BLD / "build.py", c / "ex/specs", "--no-validate")
    sta158c = (c / "ex/specs/markdown/_project/state-transitions.md").read_text(encoding="utf-8") if (c / "ex/specs/markdown/_project/state-transitions.md").exists() else ""
    scr158c = (c / "ex/specs/markdown/_project/screen-transitions.md").read_text(encoding="utf-8") if r.returncode == 0 else ""
    _sta2page = (c / "ex/specs/markdown/states/auth/STATE-AUTH-002.md").read_text(encoding="utf-8") if r.returncode == 0 else ""
    ok5 = r.returncode == 0 and sta158c == "" and "stateDiagram-v2" in _sta2page and "処理を開始した" in _sta2page
    ok6 = r.returncode == 0 and "ログイン画面（SCR-AUTH-001）、ログイン画面（SCR-AUTH-002）" in scr158c and "完了画面" in scr158c
    shutil.rmtree(c, ignore_errors=True)
    check("overview diagram pages 389/466: screen page kept, state page abolished", ok1 and ok2 and ok3 and ok4 and ok5 and ok6, f"{ok1} {ok2} {ok3} {ok4} {ok5} {ok6}")

# 159. open questions page 390: every item's open_questions are
# gathered on one page in _project with the total count and a
# link per item; with no open questions there is no page and no
# index line, and resolving the matters removes the page again.
if True:
    ok1 = not (EXAMPLE / "specs/markdown/_project/open-questions.md").exists() \
        and "open-questions" not in (EXAMPLE / "specs/markdown/index.md").read_text(encoding="utf-8")
    c = pathlib.Path(tempfile.mkdtemp(prefix="tora-tests-159-")); shutil.copytree(EXAMPLE, c / "ex")
    _q159a = "セッションの有効期限を何分にするか。案は30分で、推奨は30分（短すぎると再ログインが増えるため）。"
    _q159b = "失敗回数の数え方を端末ごとにするか、アカウント全体にするか。推奨はアカウント全体（端末を変えた迂回を防ぐため）。"
    _q159c = "ロック解除の通知をメールで送るか。推奨は送る（利用者が解除に気付けるため）。"
    for _p159, _qs159 in (("ex/specs/yaml/requirements/auth/REQ-AUTH-002.yaml", [_q159a]),
                          ("ex/specs/yaml/specifications/common/auth/SPEC-AUTH-002.yaml", [_q159b, _q159c])):
        _d159 = _yaml.safe_load((c / _p159).read_text(encoding="utf-8"))
        _d159["status"] = "draft"; _d159.pop("approved_by", None); _d159.pop("approved_at", None)
        _d159["open_questions"] = _qs159
        (c / _p159).write_text(_yaml.safe_dump(_d159, allow_unicode=True, sort_keys=False), encoding="utf-8")
    shutil.rmtree(c / "ex/specs/markdown")
    r = run(BLD / "build.py", c / "ex/specs")
    _oqp159 = c / "ex/specs/markdown/_project/open-questions.md"
    oq159 = _oqp159.read_text(encoding="utf-8") if _oqp159.exists() else ""
    idx159 = (c / "ex/specs/markdown/index.md").read_text(encoding="utf-8") if r.returncode == 0 else ""
    ok2 = r.returncode == 0 and oq159.startswith("# 未決事項\n") and "生成時点で未解決の事項は 3件です。" in oq159 \
        and "## [連続失敗したアカウントを一時的にロックする（REQ-AUTH-002）]" in oq159 and "## [アカウントロックの振る舞い（SPEC-AUTH-002）]" in oq159 \
        and oq159.index("## [連続失敗したアカウントを一時的にロックする（REQ-AUTH-002）]") < oq159.index("## [アカウントロックの振る舞い（SPEC-AUTH-002）]") \
        and f"- {_q159a}" in oq159 and f"- {_q159b}" in oq159 and f"- {_q159c}" in oq159 \
        and "../requirements/auth/REQ-AUTH-002.md" in oq159
    ok3 = "## ⚠ 未決事項（3件）" in idx159 \
        and "> [未決事項の一覧](_project/open-questions.md) — 決まっていない事項が残っている。対処が済むまで、関係する項目は下書きのままになる。" in idx159 \
        and idx159.index("## ⚠ 未決事項") < idx159.index("## プロジェクト共通") \
        and "- [未決事項]" not in idx159.split("## プロジェクト共通", 1)[1]
    for _p159 in ("ex/specs/yaml/requirements/auth/REQ-AUTH-002.yaml",
                  "ex/specs/yaml/specifications/common/auth/SPEC-AUTH-002.yaml"):
        _d159 = _yaml.safe_load((c / _p159).read_text(encoding="utf-8"))
        _d159["open_questions"] = []
        (c / _p159).write_text(_yaml.safe_dump(_d159, allow_unicode=True, sort_keys=False), encoding="utf-8")
    r = run(BLD / "build.py", c / "ex/specs")
    idx159b = (c / "ex/specs/markdown/index.md").read_text(encoding="utf-8") if r.returncode == 0 else ""
    ok4 = r.returncode == 0 and not (c / "ex/specs/markdown/_project/open-questions.md").exists() \
        and "open-questions" not in idx159b
    shutil.rmtree(c, ignore_errors=True)
    c = pathlib.Path(tempfile.mkdtemp(prefix="tora-tests-159b-")); shutil.copytree(EXAMPLE, c / "ex")
    shutil.rmtree(c / "ex/specs/yaml/_project")
    (c / "ex/specs/yaml/REQ-TOP-001.yaml").write_text(
        "id: REQ-TOP-001\ntype: requirement\ntitle: ルート直下の確認用要件\ndomain: auth\ncomponent: common\nstatus: draft\nversion: 0.1\nowner: okada\nlinks: {upstream: [], downstream: []}\ndescription: ルート直下の項目の未決事項を確認するための要件。\nrationale: テスト用である。\nopen_questions: ルート直下の項目の未決事項である。\n",
        encoding="utf-8")
    shutil.rmtree(c / "ex/specs/markdown")
    r = run(BLD / "build.py", c / "ex/specs", "--no-validate")
    _oqp159b = c / "ex/specs/markdown/_project/open-questions.md"
    oq159b = _oqp159b.read_text(encoding="utf-8") if _oqp159b.exists() else ""
    idx159c = (c / "ex/specs/markdown/index.md").read_text(encoding="utf-8") if r.returncode == 0 else ""
    ok5 = r.returncode == 0 and "## ⚠ 未決事項（1件）" in idx159c \
        and "> [未決事項の一覧](_project/open-questions.md) — 決まっていない事項が残っている。対処が済むまで、関係する項目は下書きのままになる。" in idx159c \
        and "生成時点で未解決の事項は 1件です。" in oq159b \
        and "## [ルート直下の確認用要件（REQ-TOP-001）](../REQ-TOP-001.md)" in oq159b
    ok6 = r.returncode == 0 and "- ルート直下の項目の未決事項である。" in oq159b and oq159b.count("\n- ") == 1
    shutil.rmtree(c, ignore_errors=True)
    # an open-questions-only project gets the warning chapter and no
    # project chapter; adding a figure page brings the project
    # chapter back for the figure link alone (436 review)
    s159 = tmp / "oq-only159"; (s159 / "specs/yaml").mkdir(parents=True)
    (s159 / "specs/yaml/REQ-T-001.yaml").write_text(
        "id: REQ-T-001\ntype: requirement\ntitle: 未決だけの要件\nstatus: draft\ndescription: 未決事項だけを持つ最小のプロジェクト。\nlinks: {upstream: [], downstream: []}\nopen_questions: [決めていないことが1つある。]\n", encoding="utf-8")
    r = run(BLD / "build.py", s159 / "specs", "--no-validate")
    idx159d = (s159 / "specs/markdown/index.md").read_text(encoding="utf-8") if r.returncode == 0 else ""
    ok7 = r.returncode == 0 and "## ⚠ 未決事項（1件）" in idx159d and "## プロジェクト共通" not in idx159d
    (s159 / "specs/yaml/DATA-T-001.yaml").write_text(
        "id: DATA-T-001\ntype: data\ntitle: 参照するデータ\nstatus: draft\ndescription: 参照を持つデータ。\nlinks: {upstream: [], downstream: []}\nfields:\n  - { name: owner_ref, type: string, ref: DATA-T-002 }\n", encoding="utf-8")
    (s159 / "specs/yaml/DATA-T-002.yaml").write_text(
        "id: DATA-T-002\ntype: data\ntitle: 参照されるデータ\nstatus: draft\ndescription: 参照されるデータ。\nlinks: {upstream: [], downstream: []}\nfields:\n  - { name: label, type: string }\n", encoding="utf-8")
    r = run(BLD / "build.py", s159 / "specs", "--no-validate")
    idx159e = (s159 / "specs/markdown/index.md").read_text(encoding="utf-8") if r.returncode == 0 else ""
    ok8 = r.returncode == 0 and "## プロジェクト共通" in idx159e and "| 図 | [データ関連図](_project/data-relations.md) | データ項目全体の参照関係 |" in idx159e \
        and idx159e.index("## ⚠ 未決事項") < idx159e.index("## プロジェクト共通")
    check("open questions page 390: gathered page with count and item links", ok1 and ok2 and ok3 and ok4 and ok5 and ok6 and ok7 and ok8, f"{ok1} {ok2} {ok3} {ok4} {ok5} {ok6} {ok7} {ok8}")

# 160. registry reverse references 391: the params, errors, logs
# and metrics pages carry a column of the items using each entry,
# linked in reading order; other registry pages do not, and an
# entry nobody uses says so.
if True:
    gp160 = EXAMPLE / "specs/markdown/_project"
    pm160 = (gp160 / "params.md").read_text(encoding="utf-8")
    er160 = (gp160 / "errors.md").read_text(encoding="utf-8")
    lg160 = (gp160 / "logs.md").read_text(encoding="utf-8")
    mt160 = (gp160 / "metrics.md").read_text(encoding="utf-8")
    row160p = [ln for ln in pm160.splitlines() if ln.startswith("| <a id=\"auth-max_login_attempts\"></a>auth.max_login_attempts |")][0]
    ok1 = "| 使っている項目 |" in pm160 and "[アカウントロック対応フロー（FLOW-AUTH-001）](../flows/auth/FLOW-AUTH-001.md)" in row160p \
        and "[アカウントロックの振る舞い（SPEC-AUTH-002）](../specifications/common/auth/SPEC-AUTH-002.md)" in row160p \
        and "[アカウントの状態遷移（STATE-AUTH-001）](../states/auth/STATE-AUTH-001.md)" in row160p \
        and row160p.index("FLOW-AUTH-001") < row160p.index("SPEC-AUTH-002") < row160p.index("STATE-AUTH-001")
    row160e = [ln for ln in er160.splitlines() if ln.startswith("| <a id=\"e-auth-003\"></a>E-AUTH-003 |")][0]
    row160l = [ln for ln in lg160.splitlines() if ln.startswith("| <a id=\"auth-lock_released\"></a>auth.lock_released |")][0]
    row160m = [ln for ln in mt160.splitlines() if ln.startswith("| <a id=\"auth-lock_screen_viewed\"></a>auth.lock_screen_viewed |")][0]
    ok2 = "[アカウントロックの振る舞い（SPEC-AUTH-002）](../specifications/common/auth/SPEC-AUTH-002.md)" in row160e \
        and "[アカウントロックの振る舞い（SPEC-AUTH-002）](../specifications/common/auth/SPEC-AUTH-002.md)" in row160l \
        and "[期限切れロックの自動解除ジョブ（JOB-AUTH-001）](../jobs/auth/JOB-AUTH-001.md)" in row160l \
        and "[ログインAPI（IF-AUTH-001）](../interfaces/IF-AUTH-001.md)" in row160m
    ok3 = all("使っている項目" not in (gp160 / n).read_text(encoding="utf-8")
              for n in ("glossary.md", "systems.md", "calendars.md", "design.md"))
    c = pathlib.Path(tempfile.mkdtemp(prefix="tora-tests-160-")); shutil.copytree(EXAMPLE, c / "ex")
    _pm160 = _yaml.safe_load((c / "ex/specs/yaml/_project/params.yaml").read_text(encoding="utf-8"))
    _pm160["parameters"].append({"name": "auth.unused_probe", "value": 1, "unit": "回", "description": "使われていない登録の確認用"})
    (c / "ex/specs/yaml/_project/params.yaml").write_text(_yaml.safe_dump(_pm160, allow_unicode=True, sort_keys=False), encoding="utf-8")
    shutil.rmtree(c / "ex/specs/markdown")
    r = run(BLD / "build.py", c / "ex/specs")
    pm160b = (c / "ex/specs/markdown/_project/params.md").read_text(encoding="utf-8") if r.returncode == 0 else ""
    row160u = [ln for ln in pm160b.splitlines() if ln.startswith("| <a id=\"auth-unused_probe\"></a>auth.unused_probe |")]
    ok4 = r.returncode == 0 and len(row160u) == 1 and row160u[0].rstrip().endswith("| なし |")
    shutil.rmtree(c, ignore_errors=True)
    c = pathlib.Path(tempfile.mkdtemp(prefix="tora-tests-160b-")); shutil.copytree(EXAMPLE, c / "ex")
    _sp160 = c / "ex/specs/yaml/specifications/common/auth/SPEC-AUTH-001.yaml"
    _d160 = _yaml.safe_load(_sp160.read_text(encoding="utf-8"))
    _d160["error_codes"] = ["E-AUTH-001", "E-AUTH-002", "E-AUTH-001"]
    _sp160.write_text(_yaml.safe_dump(_d160, allow_unicode=True, sort_keys=False), encoding="utf-8")
    shutil.rmtree(c / "ex/specs/markdown")
    r = run(BLD / "build.py", c / "ex/specs")
    er160b = (c / "ex/specs/markdown/_project/errors.md").read_text(encoding="utf-8") if r.returncode == 0 else ""
    row160d = [ln for ln in er160b.splitlines() if ln.startswith("| <a id=\"e-auth-001\"></a>E-AUTH-001 |")]
    ok5 = r.returncode == 0 and len(row160d) == 1 and row160d[0].count("[ログイン処理の振る舞い（SPEC-AUTH-001）](") == 1
    shutil.rmtree(c, ignore_errors=True)
    check("registry reverse references 391: users column on the four registry pages", ok1 and ok2 and ok3 and ok4 and ok5, f"{ok1} {ok2} {ok3} {ok4} {ok5}")

# 161. polished editions are out of TORA's role 397: the tora-polish skill,
# the polish review, the author confirmation step, the checkup freshness
# section and the polished folders are gone; the generated Markdown is the
# human-facing document.
if True:
    ok1 = not (SKILLS / "tora-polish").exists() and not (SKILLS / "tora-review" / "references" / "polish-review.md").exists()
    ask161 = (SKILLS / "tora-author" / "SKILL.md").read_text(encoding="utf-8")
    _docs161 = [p for p in SKILLS.rglob("*.md") if "__pycache__" not in p.parts]
    ok2 = all("清書" not in p.read_text(encoding="utf-8") and "tora-polish" not in p.read_text(encoding="utf-8") for p in _docs161) \
        and "### 9. 報告する" in ask161
    c = pathlib.Path(tempfile.mkdtemp(prefix="tora-tests-161-")); shutil.copytree(EXAMPLE, c / "ex")
    r = run(VAL / "checkup.py", c / "ex/specs")
    ok3 = r.returncode == 0 and "清書版の鮮度" not in r.stdout
    proj161 = pathlib.Path(tempfile.mkdtemp(prefix="tora-tests-161i-")); run(INIT, proj161)
    ok4 = (proj161 / "specs/markdown").is_dir() and not (proj161 / "specs/markdown/polished").exists()
    ok5 = not (EXAMPLE / "specs/markdown/polished").exists() and not (EXAMPLE / "specs/html").exists()
    shutil.rmtree(c, ignore_errors=True); shutil.rmtree(proj161, ignore_errors=True)
    check("polished editions removed 397: skill, review kind, author step, checkup section, folders", ok1 and ok2 and ok3 and ok4 and ok5, f"{ok1} {ok2} {ok3} {ok4} {ok5}")

# 162. AI exploration guide abolished 467 (was 399): the build
# writes neither AGENTS.md nor the per-type guides; the index is
# the only entry point into the generated output.
if True:
    ok1 = not (EXAMPLE / "specs/markdown/AGENTS.md").exists() and not (EXAMPLE / "specs/markdown/_project/guides").exists()
    c = pathlib.Path(tempfile.mkdtemp(prefix="tora-tests-162-")); shutil.copytree(EXAMPLE, c / "ex")
    shutil.rmtree(c / "ex/specs/markdown")
    r = run(BLD / "build.py", c / "ex/specs")
    ok2 = r.returncode == 0 and not (c / "ex/specs/markdown/AGENTS.md").exists() and not (c / "ex/specs/markdown/_project/guides").exists()
    shutil.rmtree(c, ignore_errors=True)
    check("agents guide abolished 467: no AGENTS.md, no per-type guides", ok1 and ok2, f"{ok1} {ok2}")
# 163. suspect flags 401: mark writes a suspect entry to every direct
# downstream item (idempotently), validate resolves the reference,
# checkup and the generated pages list the flag, clear removes it.
    c = tmp / "suspect163"; shutil.copytree(EXAMPLE, c)
    r = run(VAL / "suspect.py", c / "specs", "mark", "SPEC-AUTH-001", "--date", "2026-12-07", "--via", "test-change")
    scr163 = next((c / "specs/yaml").rglob("SCR-AUTH-001.yaml")).read_text(encoding="utf-8")
    req163 = next((c / "specs/yaml").rglob("REQ-AUTH-001.yaml")).read_text(encoding="utf-8")
    ok1 = r.returncode == 0 and "marked: SCR-AUTH-001" in r.stdout and "suspect:" in scr163 and "- item: SPEC-AUTH-001" in scr163 and "suspect:" not in req163
    r = run(VAL / "suspect.py", c / "specs", "mark", "SPEC-AUTH-001", "--date", "2026-12-07", "--via", "test-change")
    scr163 = next((c / "specs/yaml").rglob("SCR-AUTH-001.yaml")).read_text(encoding="utf-8")
    ok2 = r.returncode == 0 and "already flagged: SCR-AUTH-001" in r.stdout and scr163.count("- item: SPEC-AUTH-001") == 1
    r = run(VAL / "validate.py", c / "specs")
    ok3 = r.returncode == 0 and "suspect" not in r.stdout
    r = run(VAL / "checkup.py", c / "specs")
    ok4 = r.returncode == 0 and "## 要再確認の印（suspect）が付いた項目" in r.stdout and "| SCR-AUTH-001 | ログイン画面 | SPEC-AUTH-001 | 2026-12-07 | test-change |" in r.stdout
    r = run(VAL / "suspect.py", c / "specs", "list")
    ok4 = ok4 and r.returncode == 0 and "SCR-AUTH-001: flagged for SPEC-AUTH-001, since 2026-12-07, via test-change" in r.stdout
    r = run(BLD / "build.py", c / "specs")
    scr163md = next((c / "specs/markdown").rglob("SCR-AUTH-001.md")).read_text(encoding="utf-8")
    idx163 = (c / "specs/markdown/index.md").read_text(encoding="utf-8")
    _row163 = next((ln for ln in idx163.splitlines() if "SCR-AUTH-001" in ln), "")
    ok5 = r.returncode == 0 and "## 要再確認" in scr163md and "| 変更された上流 | 付いた日 | 起点 |" in scr163md \
        and "| 承認済み |" in _row163 and _row163.endswith("| 要再確認 |") and "「印」の列に印が付く" in idx163
    if163 = next((c / "specs/yaml").rglob("IF-AUTH-001.yaml"))
    _d = _yaml.safe_load(if163.read_text(encoding="utf-8")); _d["suspect"][0]["item"] = "NOPE-000"
    if163.write_text(_yaml.safe_dump(_d, allow_unicode=True), encoding="utf-8")
    r = run(VAL / "validate.py", c / "specs")
    ok6 = r.returncode == 1 and "IF-AUTH-001: suspect refers to unknown item NOPE-000" in r.stdout
    r = run(VAL / "suspect.py", c / "specs", "clear", "SCR-AUTH-001")
    scr163 = next((c / "specs/yaml").rglob("SCR-AUTH-001.yaml")).read_text(encoding="utf-8")
    ok7 = r.returncode == 0 and "cleared: SCR-AUTH-001" in r.stdout and "suspect:" not in scr163
    # a suspect block followed by another top-level key must stop
    # mark/clear without editing the file (#422)
    scr163p = next((c / "specs/yaml").rglob("SCR-AUTH-001.yaml"))
    _base163 = scr163p.read_text(encoding="utf-8")
    _tail163 = _base163 + ("" if _base163.endswith("\n") else "\n") \
        + "suspect:\n  - item: REQ-AUTH-001\n    since: 2026-12-07\n    via: other-change\nextra_key: 1\n"
    scr163p.write_text(_tail163, encoding="utf-8")
    r = run(VAL / "suspect.py", c / "specs", "mark", "SPEC-AUTH-001", "--date", "2026-12-07", "--via", "test-change")
    ok9 = r.returncode == 1 and "not the last block" in r.stdout and "nothing was written" in r.stdout \
        and scr163p.read_text(encoding="utf-8") == _tail163
    r = run(VAL / "suspect.py", c / "specs", "clear", "SCR-AUTH-001")
    ok10 = r.returncode == 1 and "not the last block" in r.stdout and scr163p.read_text(encoding="utf-8") == _tail163
    cf163 = (SKILLS / "tora-router/references/change-flows.md").read_text(encoding="utf-8")
    vs163 = (SKILLS / "tora-validate/SKILL.md").read_text(encoding="utf-8")
    ok8 = "suspect.py mark" in cf163 and "suspect.py clear" in cf163 \
        and "references/change-flows.md" in vs163
    check("suspect flags 401: mark/list/validate/checkup/build/clear cycle", ok1 and ok2 and ok3 and ok4 and ok5 and ok6 and ok7 and ok8 and ok9 and ok10, f"{ok1} {ok2} {ok3} {ok4} {ok5} {ok6} {ok7} {ok8} {ok9} {ok10}")
# 164. context pack 402: the pack for an item gathers the item itself,
# the items within the depth over links, the registry entries they
# reference and the approved policies; deeper items stay out.
    r = run(BLD / "context.py", EXAMPLE / "specs", "SPEC-AUTH-001")
    pk164 = r.stdout
    ok1 = r.returncode == 0 and pk164.startswith("# コンテキスト・パック: SPEC-AUTH-001") and "辿った項目: 8件" in pk164
    ok2 = "### REQ-AUTH-001" in pk164 and "### SCR-AUTH-001" in pk164 and "### TEST-AUTH-001" in pk164 and "### TEST-AUTH-003" not in pk164
    ok3 = "## 登録簿の抜粋" in pk164 and "E-AUTH-001" in pk164 and "メールアドレスまたはパスワードが正しくありません" in pk164
    ok4 = "## 適用される方針（承認済み）" in pk164 and "### POL-0001" in pk164
    r = run(BLD / "context.py", EXAMPLE / "specs", "SPEC-AUTH-001", "--depth", "2")
    ok5 = r.returncode == 0 and "### TEST-AUTH-003" in r.stdout and "## 下流の項目（2ホップ）" in r.stdout
    r = run(BLD / "context.py", EXAMPLE / "specs", "SPEC-AUTH-001", "--depth", "0")
    ok6 = r.returncode == 0 and "辿った項目: 1件" in r.stdout and "### SCR-AUTH-001" not in r.stdout
    r = run(BLD / "context.py", EXAMPLE / "specs", "NOPE-000")
    ok7 = r.returncode == 1 and "unknown item NOPE-000" in r.stdout
    bs164 = (SKILLS / "tora-build/SKILL.md").read_text(encoding="utf-8")
    ok8 = "context.py" in bs164
    r = run(BLD / "context.py", EXAMPLE / "specs", "SCR-AUTH-001", "--depth", "2")
    _parts164 = r.stdout.split("## 関連項目（2ホップ）", 1)
    ok9 = r.returncode == 0 and len(_parts164) == 2 and "### DATA-USER-001" in _parts164[1] and "### DATA-USER-001" not in _parts164[0]
    ok10 = "- policy: パスワードは平文で保存しない。\n    認証情報（パスワード、トークン）はログに出力しない。" in pk164
    check("context pack 402: target, neighbours by depth, registry excerpts, policies", ok1 and ok2 and ok3 and ok4 and ok5 and ok6 and ok7 and ok8 and ok9 and ok10, f"{ok1} {ok2} {ok3} {ok4} {ok5} {ok6} {ok7} {ok8} {ok9} {ok10}")
# 165. change proposals page 403: with proposals under _plans, the
# build writes _project/changes.md as an index (a summary table
# linking to one detail page per proposal under _project/changes/,
# split out in #434) and each detail page carries the proposal's
# status, reason and a per-item table of kind / before / after /
# summary; the index and the AGENTS guide link to the index page.
# The sample itself carries proposals since #428, so its committed
# output has the pages and the link. With validation bypassed, a
# proposal file that does not parse is named on the index.
if True:
    ok1 = (EXAMPLE / "specs/markdown/_project/changes.md").exists() \
        and "changes.md" in (EXAMPLE / "specs/markdown/index.md").read_text(encoding="utf-8")
    c = tmp / "proposals165"; shutil.copytree(EXAMPLE, c / "ex")
    _prop165 = (
        "change:\n  name: lockout-threshold\n  title: ロック条件の変更\n  status: proposed\n"
        "  created: 2026-12-07\n  reason: |\n    運用で誤入力によるロックが多かったため。\n"
        "  reason_kind: operational_learning\n  approved_by: null\n  approved_at: null\n"
        "changes:\n"
        "  - item: SPEC-AUTH-001\n    kind: modify\n    before: 失敗5回でロックする\n    after: 失敗10回でロックする\n"
        "    summary: |\n      ロックまでの失敗回数を5回から10回へ緩める。\n"
        "  - item: new:specification\n    kind: add\n    after: ロック解除の申請を受け付ける\n"
        "    summary: |\n      ロック解除申請の仕様を追加する。\n"
        "unchanged:\n  - SPEC-AUTH-002 の振る舞い\n")
    _prop165b = (
        "change:\n  name: audit-note\n  title: 監査メモの追加\n  status: applied\n"
        "  created: 2026-12-01\n  reason: |\n    監査で指摘された。\n    記録の粒度をそろえる。\n"
        "  approved_by: マスター\n  approved_at: 2026-12-02\n"
        "changes:\n"
        "  - item: SPEC-AUTH-002\n    kind: modify\n    before: 監査メモが残らない\n    after: 監査メモが残る\n"
        "    summary: |\n      監査メモを追加する。\n"
        "unchanged: SPEC-AUTH-001 の監査ログ出力\n")
    (c / "ex/specs/yaml/_plans").mkdir(parents=True, exist_ok=True)
    (c / "ex/specs/yaml/_plans/lockout-threshold.change.yaml").write_text(_prop165, encoding="utf-8")
    (c / "ex/specs/yaml/_plans/audit-note.change.yaml").write_text(_prop165b, encoding="utf-8")
    (c / "ex/specs/yaml/_plans/broken.change.yaml").write_text("change: [unclosed\n", encoding="utf-8")
    shutil.rmtree(c / "ex/specs/markdown")
    r = run(BLD / "build.py", c / "ex/specs", "--no-validate")
    _chp165 = c / "ex/specs/markdown/_project/changes.md"
    ch165 = _chp165.read_text(encoding="utf-8") if _chp165.exists() else ""
    _dt165p = c / "ex/specs/markdown/_project/changes/lockout-threshold.md"
    dt165 = _dt165p.read_text(encoding="utf-8") if _dt165p.exists() else ""
    _da165p = c / "ex/specs/markdown/_project/changes/audit-note.md"
    da165 = _da165p.read_text(encoding="utf-8") if _da165p.exists() else ""
    idx165 = (c / "ex/specs/markdown/index.md").read_text(encoding="utf-8") if r.returncode == 0 else ""
    ok2 = r.returncode == 0 and ch165.startswith("# 変更提案\n") and "生成時点の変更提案は 4件です。" in ch165 \
        and "| [ロック条件の変更](changes/lockout-threshold.md) | 提案中 | 2026-12-07 | 2件 |" in ch165 \
        and "読み込めなかった提案ファイル: broken.change.yaml" in ch165 \
        and "失敗5回でロックする" not in ch165 \
        and dt165.startswith("# ロック条件の変更\n") and "- 状態: 提案中 ／ 作成: 2026-12-07" in dt165
    ok3 = "| 項目 | 種別 | 変更前 | 変更後 | 概要 |" in dt165 \
        and "[ログイン処理の振る舞い（SPEC-AUTH-001）](../../specifications/common/auth/SPEC-AUTH-001.md)" in dt165 \
        and "| 変更 | 失敗5回でロックする | 失敗10回でロックする |" in dt165 \
        and "| new:specification | 追加 |  | ロック解除の申請を受け付ける |" in dt165 \
        and "変えない範囲:" in dt165 and "- SPEC-AUTH-002 の振る舞い" in dt165
    ok4 = "| 変更提案 | [変更提案](_project/changes.md) | 変更提案の一覧（4件） |" in idx165
    cp165 = (ROUTER.parent / "references/change-proposal.md").read_text(encoding="utf-8")
    ok5 = "before: <変更前の振る舞い>" in cp165 and "_project/changes.md" in cp165
    ok6 = "- 理由: 監査で指摘された。 記録の粒度をそろえる。" in da165 \
        and "- 状態: 反映済み ／ 作成: 2026-12-01 ／ 承認: マスター（2026-12-02）" in da165 \
        and "- SPEC-AUTH-001 の監査ログ出力" in da165 and "\n- S\n" not in da165
    # negative side: with every proposal removed there is no page and
    # no link from the index or the guide (kept after #428 put real
    # proposals into the sample itself)
    c165n = tmp / "proposals165n"; shutil.copytree(EXAMPLE, c165n / "ex")
    for _pf in (c165n / "ex/specs/yaml/_plans").rglob("*.change.yaml"):
        _pf.unlink()
    shutil.rmtree(c165n / "ex/specs/markdown")
    r = run(BLD / "build.py", c165n / "ex/specs")
    idx165n = (c165n / "ex/specs/markdown/index.md").read_text(encoding="utf-8") if r.returncode == 0 else ""
    ok7 = r.returncode == 0 and not (c165n / "ex/specs/markdown/_project/changes.md").exists() \
        and "changes.md" not in idx165n
    check("change proposals page 403: proposals listed with before/after, broken file named", ok1 and ok2 and ok3 and ok4 and ok5 and ok6 and ok7, f"{ok1} {ok2} {ok3} {ok4} {ok5} {ok6} {ok7}")
# 166. structured unchanged 404: an unchanged entry may name one
# behaviour of one item ({item, criterion, note}) instead of a plain
# string; the changes page renders those as a table with the item
# linked, plain strings stay bullets, and the bug-fix flow says to
# write unchanged at behaviour level.
if True:
    c = tmp / "unchanged166"; shutil.copytree(EXAMPLE, c / "ex")
    _prop166 = (
        "change:\n  name: bugfix-lockout\n  title: ロック解除の不具合修正\n  status: proposed\n"
        "  created: 2026-12-07\n  reason: |\n    ロックが解除されない不具合の修正。\n"
        "  reason_kind: definition_correction\n  approved_by: null\n  approved_at: null\n"
        "changes:\n"
        "  - item: SPEC-AUTH-001\n    kind: modify\n    before: ロックが自動で解除されない\n    after: ロックが期限で自動解除される\n"
        "    summary: |\n      ロックの自動解除を直す。\n"
        "unchanged:\n"
        "  - item: SPEC-AUTH-001\n    criterion: パスワードが一致しない場合、失敗回数を1増やす\n    note: ロック条件の変更後も数え方は変えない\n"
        "  - SPEC-AUTH-002 の振る舞い\n")
    _prop166b = (
        "change:\n  name: numeric-note\n  title: 数値の unchanged\n  status: proposed\n"
        "  created: 2026-12-07\n  reason: 数値で書かれた場合の確認。\n"
        "changes:\n"
        "  - item: SPEC-AUTH-001\n    kind: modify\n    summary: 要旨だけの変更。\n"
        "unchanged: 123\n")
    (c / "ex/specs/yaml/_plans").mkdir(parents=True, exist_ok=True)
    (c / "ex/specs/yaml/_plans/bugfix-lockout.change.yaml").write_text(_prop166, encoding="utf-8")
    (c / "ex/specs/yaml/_plans/numeric-note.change.yaml").write_text(_prop166b, encoding="utf-8")
    shutil.rmtree(c / "ex/specs/markdown")
    r = run(BLD / "build.py", c / "ex/specs")
    _chp166 = c / "ex/specs/markdown/_project/changes/bugfix-lockout.md"
    ch166 = _chp166.read_text(encoding="utf-8") if _chp166.exists() else ""
    _chn166 = c / "ex/specs/markdown/_project/changes/numeric-note.md"
    chn166 = _chn166.read_text(encoding="utf-8") if _chn166.exists() else ""
    ok1 = r.returncode == 0 and "| 項目 | 変えない振る舞い | 備考 |" in ch166 \
        and "| [ログイン処理の振る舞い（SPEC-AUTH-001）](../../specifications/common/auth/SPEC-AUTH-001.md) | パスワードが一致しない場合、失敗回数を1増やす | ロック条件の変更後も数え方は変えない |" in ch166
    ok2 = "- SPEC-AUTH-002 の振る舞い" in ch166
    cp166 = (ROUTER.parent / "references/change-proposal.md").read_text(encoding="utf-8")
    ok3 = "criterion: <変えない振る舞い・受け入れ条件の要旨>" in cp166 and "振る舞い単位の形で書く" in cp166
    cf166 = (ROUTER.parent / "references/change-flows.md").read_text(encoding="utf-8")
    ok4 = "振る舞い単位に書く" in cf166
    ok5 = r.returncode == 0 and "- 123" in chn166
    check("structured unchanged 404: behaviour-level entries render as a table", ok1 and ok2 and ok3 and ok4 and ok5, f"{ok1} {ok2} {ok3} {ok4} {ok5}")
# 167. EARS patterns 477 (groups; the pattern scheme is from
# 405): rules are written in pattern groups; the build shows each
# group under its Japanese heading with id-headed bullets, an
# unknown group name is a validation error, and patterned rules
# with no unwanted group and no exceptions draw a distribution
# warning.
if True:
    r = run(VAL / "validate.py", EXAMPLE / "specs")
    ok1 = r.returncode == 0 and "pattern" not in r.stdout
    c = pathlib.Path(tempfile.mkdtemp(prefix="tora-tests-167-")); shutil.copytree(EXAMPLE, c / "ex")
    _sp167 = c / "ex/specs/yaml/specifications/common/auth/SPEC-AUTH-001.yaml"
    _pg167 = c / "ex/specs/markdown/specifications/common/auth/SPEC-AUTH-001.md"
    pg167 = _pg167.read_text(encoding="utf-8")
    ok2 = "### イベント駆動" in pg167 and "### 異常対応" in pg167 and "- **E1**:" in pg167 and "- **X1**:" in pg167 \
        and "| ID | パターン | 内容 |" not in pg167 and pg167.index("### イベント駆動") < pg167.index("### 異常対応")
    r = run(VAL / "validate.py", c / "ex/specs")
    ok3 = r.returncode == 0 and "none is unwanted" not in r.stdout
    _d167 = _yaml.safe_load(_sp167.read_text(encoding="utf-8"))
    _x1 = _d167["rules"].pop("unwanted")[0]
    _x1["id"] = "E2"
    _d167["rules"]["event-driven"].append(_x1)
    _d167["exceptions"] = []
    _sp167.write_text(_yaml.safe_dump(_d167, allow_unicode=True, sort_keys=False), encoding="utf-8")
    r = run(VAL / "validate.py", c / "ex/specs")
    ok4 = r.returncode == 0 and "SPEC-AUTH-001: rules carry patterns but none is unwanted" in r.stdout
    _d167 = _yaml.safe_load(_sp167.read_text(encoding="utf-8"))
    _d167["rules"] = {"bogus": _d167["rules"]["event-driven"]}
    _sp167.write_text(_yaml.safe_dump(_d167, allow_unicode=True, sort_keys=False), encoding="utf-8")
    r = run(VAL / "validate.py", c / "ex/specs")
    ok5 = r.returncode == 1 and "rules group 'bogus' must be one of" in r.stdout
    ws167 = (SKILLS / "tora-author/references/writing-specification.md").read_text(encoding="utf-8")
    tpl167 = (SKILLS / "tora-project-init/assets/scaffold/specs/yaml/_templates/specification.yaml").read_text(encoding="utf-8")
    ok6 = "パターンごとのグループで書く" in ws167 and "グループごとに連番" in tpl167
    _d167 = _yaml.safe_load((EXAMPLE / "specs/yaml/specifications/common/auth/SPEC-AUTH-001.yaml").read_text(encoding="utf-8"))
    _r1 = dict(_d167["rules"]["event-driven"][0]); _r1["id"] = "R1"
    _r2 = dict(_d167["rules"]["unwanted"][0]); _r2["id"] = "R2"
    _d167["rules"] = {"plain": [_r1, _r2]}
    _sp167.write_text(_yaml.safe_dump(_d167, allow_unicode=True, sort_keys=False), encoding="utf-8")
    shutil.rmtree(c / "ex/specs/markdown")
    r = run(BLD / "build.py", c / "ex/specs")
    pg167b = _pg167.read_text(encoding="utf-8") if _pg167.exists() else ""
    ok7 = r.returncode == 0 and "### その他" in pg167b and "- **R1**:" in pg167b and "- **R2**:" in pg167b and "| パターン |" not in pg167b
    shutil.rmtree(c, ignore_errors=True)
    check("ears patterns 477: pattern groups, distribution warning, unknown group error", ok1 and ok2 and ok3 and ok4 and ok5 and ok6 and ok7, f"{ok1} {ok2} {ok3} {ok4} {ok5} {ok6} {ok7}")
# 168. writing quality 406: a rule whose text carries two or more
# connectives draws a possibly-composite-condition warning, and
# requirement / specification items may record a verification_method
# (test / inspection / analysis / demonstration) that validation
# enum-checks and the build renders in the basic-information table.
if True:
    r = run(VAL / "validate.py", EXAMPLE / "specs")
    ok1 = r.returncode == 0 and "composite condition" not in r.stdout and "verification_method" not in r.stdout
    c = tmp / "quality168"; shutil.copytree(EXAMPLE, c / "ex")
    _sp168 = c / "ex/specs/yaml/specifications/common/auth/SPEC-AUTH-001.yaml"
    _d168 = _yaml.safe_load(_sp168.read_text(encoding="utf-8"))
    _d168["verification_method"] = "test"
    _d168["rules"]["plain"] = [{"id": "R1", "text": "アカウントが有効かつパスワードが一致し、または管理者が許可したとき、システムはログイン成功を返す"}]
    _sp168.write_text(_yaml.safe_dump(_d168, allow_unicode=True, sort_keys=False), encoding="utf-8")
    r = run(VAL / "validate.py", c / "ex/specs")
    ok2 = r.returncode == 0 and "SPEC-AUTH-001: possibly composite condition in rules R1" in r.stdout and "unknown field" not in r.stdout
    shutil.rmtree(c / "ex/specs/markdown")
    r = run(BLD / "build.py", c / "ex/specs")
    _pg168 = c / "ex/specs/markdown/specifications/common/auth/SPEC-AUTH-001.md"
    pg168 = _pg168.read_text(encoding="utf-8") if _pg168.exists() else ""
    ok3 = r.returncode == 0 and "| 検証方法 | テスト |" in pg168
    _rq168 = c / "ex/specs/yaml/requirements/auth/REQ-AUTH-001.yaml"
    _r168 = _yaml.safe_load(_rq168.read_text(encoding="utf-8"))
    _r168["verification_method"] = "analysis"
    _rq168.write_text(_yaml.safe_dump(_r168, allow_unicode=True, sort_keys=False), encoding="utf-8")
    r = run(VAL / "validate.py", c / "ex/specs")
    ok4 = r.returncode == 0 and "verification_method" not in r.stdout
    _d168["verification_method"] = "bogus"
    _sp168.write_text(_yaml.safe_dump(_d168, allow_unicode=True, sort_keys=False), encoding="utf-8")
    r = run(VAL / "validate.py", c / "ex/specs")
    ok5 = r.returncode == 1 and "verification_method 'bogus' must be one of" in r.stdout
    wr168 = (SKILLS / "tora-author/references/writing-requirement.md").read_text(encoding="utf-8")
    ws168 = (SKILLS / "tora-author/references/writing-specification.md").read_text(encoding="utf-8")
    ok6 = "verification_method" in wr168 and "複合条件の兆候" in ws168
    _d168["verification_method"] = "test"
    _sp168.write_text(_yaml.safe_dump(_d168, allow_unicode=True, sort_keys=False), encoding="utf-8")
    r = run(BLD / "build.py", c / "ex/specs")
    _rp168 = c / "ex/specs/markdown/requirements/auth/REQ-AUTH-001.md"
    rp168 = _rp168.read_text(encoding="utf-8") if _rp168.exists() else ""
    ok7 = r.returncode == 0 and "| 検証方法 | 分析 |" in rp168
    _d168["verification_method"] = None
    _sp168.write_text(_yaml.safe_dump(_d168, allow_unicode=True, sort_keys=False), encoding="utf-8")
    r = run(VAL / "validate.py", c / "ex/specs")
    ok8 = r.returncode == 0 and "verification_method" not in r.stdout
    check("writing quality 406: composite warning and verification_method", ok1 and ok2 and ok3 and ok4 and ok5 and ok6 and ok7 and ok8, f"{ok1} {ok2} {ok3} {ok4} {ok5} {ok6} {ok7} {ok8}")
# 169. examples 407: requirement examples render as a
# given/when/then table. Specification examples were abolished
# in #624 (see section 274).
if True:
    r = run(VAL / "validate.py", EXAMPLE / "specs")
    ok1 = r.returncode == 0 and "examples" not in r.stdout
    spec1_169 = (EXAMPLE / "specs/markdown/specifications/common/auth/SPEC-AUTH-001.md").read_text(encoding="utf-8")
    ok2 = "判断表" not in spec1_169 and "| 前提 | 操作 | 結果 |" not in spec1_169
    c = tmp / "examples169"; shutil.copytree(EXAMPLE, c / "ex")
    r = run(VAL / "validate.py", c / "ex/specs")
    ok3 = r.returncode == 0 and "rules exist but no examples" not in r.stdout
    _rq169 = c / "ex/specs/yaml/requirements/auth/REQ-AUTH-001.yaml"
    _r169 = _yaml.safe_load(_rq169.read_text(encoding="utf-8"))
    _r169["examples"] = [{"given": "登録済みユーザー", "when": "正しいパスワードでログインする", "then": "ダッシュボードが表示される"}]
    _rq169.write_text(_yaml.safe_dump(_r169, allow_unicode=True, sort_keys=False), encoding="utf-8")
    r = run(VAL / "validate.py", c / "ex/specs")
    ok4 = "unknown field" not in r.stdout and "'examples'" not in r.stdout
    shutil.rmtree(c / "ex/specs/markdown")
    r = run(BLD / "build.py", c / "ex/specs")
    _rp169 = c / "ex/specs/markdown/requirements/auth/REQ-AUTH-001.md"
    rp169 = _rp169.read_text(encoding="utf-8") if _rp169.exists() else ""
    ok5 = r.returncode == 0 and "| 前提 | 操作 | 結果 |" in rp169 and "| 登録済みユーザー | 正しいパスワードでログインする | ダッシュボードが表示される |" in rp169
    wr169 = (SKILLS / "tora-author/references/writing-requirement.md").read_text(encoding="utf-8")
    ws169 = (SKILLS / "tora-author/references/writing-specification.md").read_text(encoding="utf-8")
    ok6 = "具体例（examples）は任意で" in wr169 and "判断表" not in ws169 and "具体例は最低1件" not in ws169
    check("examples 407: requirement examples render, specification examples abolished", ok1 and ok2 and ok3 and ok4 and ok5 and ok6, f"{ok1} {ok2} {ok3} {ok4} {ok5} {ok6}")

# 170. quality gates 408: the review skill gains a cross-item
# consistency check (analyze-equivalent) with an explicit division
# of labour against the mechanical checks, the self review, the
# spec review and the semantic check, plus per-type quality
# checklists the reviews consult. Documents only; the source of
# truth is never touched by either.
if True:
    cc170 = (SKILLS / "tora-review/references/cross-check.md").read_text(encoding="utf-8")
    ok1 = all(w in cc170 for w in ("機械チェック", "自己レビュー", "仕様レビュー", "意味的チェック")) and "正本（YAML）は触らない" in cc170 and "CROSS-CHECK:" in cc170
    ok2 = all(w in cc170 for w in ("## 矛盾", "## 欠落", "## 対応のない項目")) or all(w in cc170 for w in ("### 矛盾", "### 欠落", "### 対応のない項目"))
    cl170 = (SKILLS / "tora-review/references/checklists.md").read_text(encoding="utf-8")
    _types170 = ("requirement", "specification", "screen", "interface", "data", "state", "flow", "job", "nonfunctional", "permission", "design", "test", "operation", "deployment", "decision", "policy")
    ok3 = all(f"（{t}）" in cl170 for t in _types170) and cl170.count("- [ ]") >= 40
    sk170 = (SKILLS / "tora-review/SKILL.md").read_text(encoding="utf-8")
    sr170 = (SKILLS / "tora-review/references/spec-review.md").read_text(encoding="utf-8")
    ok4 = "cross-check.md" in sk170 and "checklists.md" in sk170 and "横断整合チェック" in sk170
    ok5 = "checklists.md" in sr170 and "cross-check.md" in sr170
    check("quality gates 408: cross-check step and per-type checklists documented", ok1 and ok2 and ok3 and ok4 and ok5, f"{ok1} {ok2} {ok3} {ok4} {ok5}")
# 171. proposal impact candidates 409: proposal_impact.py walks the
# link graph from a change proposal's targets and writes the reached
# items into the proposal as an impacts list (direction and hops,
# disposition slot). A recorded disposition survives a re-run, a
# depth limit drops unrecorded far candidates, the build renders the
# candidates on the changes page, and an unknown target is an error.
if True:
    c = tmp / "impact171"; shutil.copytree(EXAMPLE, c)
    (c / "specs/yaml/_plans").mkdir(parents=True, exist_ok=True)
    _prop171 = (
        "change:\n  name: impact-check\n  title: 影響候補の確認\n  status: proposed\n"
        "  created: 2026-12-07\n  reason: |\n    テスト用の提案。\n"
        "  approved_by: null\n  approved_at: null\n"
        "changes:\n"
        "  - item: SPEC-AUTH-001\n    kind: modify\n    before: 失敗5回でロックする\n    after: 失敗10回でロックする\n"
        "    summary: |\n      ロックまでの失敗回数を緩める。\n")
    p171 = c / "specs/yaml/_plans/impact-check.change.yaml"
    p171.write_text(_prop171, encoding="utf-8")
    r = run(VAL / "proposal_impact.py", c / "specs", "impact-check")
    imp171 = {e["item"]: e for e in _yaml.safe_load(p171.read_text(encoding="utf-8"))["impacts"]}
    ok1 = r.returncode == 0 and imp171["SCR-AUTH-001"]["direction"] == "downstream" and imp171["SCR-AUTH-001"]["hops"] == 1 and imp171["SCR-AUTH-001"]["disposition"] is None
    ok2 = imp171["REQ-AUTH-001"]["direction"] == "upstream" and imp171["REQ-AUTH-001"]["hops"] == 1 and "SPEC-AUTH-001" not in imp171 and imp171["TEST-AUTH-003"]["hops"] == 2
    _t171 = p171.read_text(encoding="utf-8").replace(
        "  - item: SCR-AUTH-001\n    direction: downstream\n    hops: 1\n    disposition: null",
        "  - item: SCR-AUTH-001\n    direction: downstream\n    hops: 1\n    disposition: follow")
    p171.write_text(_t171, encoding="utf-8")
    r = run(VAL / "proposal_impact.py", c / "specs", "impact-check")
    imp171 = {e["item"]: e for e in _yaml.safe_load(p171.read_text(encoding="utf-8"))["impacts"]}
    ok3 = r.returncode == 0 and imp171["SCR-AUTH-001"]["disposition"] == "follow" and imp171["TEST-AUTH-003"]["hops"] == 2
    r = run(VAL / "proposal_impact.py", c / "specs", "impact-check", "--depth", "1")
    imp171 = {e["item"]: e for e in _yaml.safe_load(p171.read_text(encoding="utf-8"))["impacts"]}
    ok4 = r.returncode == 0 and "TEST-AUTH-003" not in imp171 and imp171["SCR-AUTH-001"]["disposition"] == "follow"
    r = run(BLD / "build.py", c / "specs")
    ch171 = (c / "specs/markdown/_project/changes/impact-check.md").read_text(encoding="utf-8")
    ok5 = r.returncode == 0 and "影響候補:" in ch171 and "| 下流 | 1 | 追随する |" in ch171 and "未記録" in ch171
    (c / "specs/yaml/_plans/bad-target.change.yaml").write_text(_prop171.replace("impact-check", "bad-target").replace("SPEC-AUTH-001", "NOPE-000"), encoding="utf-8")
    r = run(VAL / "proposal_impact.py", c / "specs", "bad-target")
    ok6 = r.returncode == 1 and "NOPE-000" in r.stdout
    cp171 = (SKILLS / "tora-router/references/change-proposal.md").read_text(encoding="utf-8")
    vs171 = (SKILLS / "tora-validate/SKILL.md").read_text(encoding="utf-8")
    ok7 = "proposal_impact.py" in cp171 and "disposition" in cp171 and "リンクで拾えない影響" in cp171 and "references/change-proposal.md" in vs171
    ok8 = "| 項目 | 方向 | ホップ数 | 扱い | 備考 |" in ch171
    s171 = tmp / "impact171s"; (s171 / "specs/yaml/_plans").mkdir(parents=True)
    (s171 / "specs/yaml/REQ-T-001.yaml").write_text(
        "id: REQ-T-001\ntitle: 対象\ntype: requirement\nstatus: approved\ndescription: 対象の項目。\nlinks:\n  upstream: [SPEC-T-001]\n  downstream: [SPEC-T-001]\n", encoding="utf-8")
    (s171 / "specs/yaml/SPEC-T-001.yaml").write_text(
        "id: SPEC-T-001\ntitle: 相互\ntype: specification\nstatus: approved\ndescription: 相互に届く項目。\nlinks:\n  upstream: [REQ-T-001]\n  downstream: [REQ-T-001]\n", encoding="utf-8")
    sp171 = s171 / "specs/yaml/_plans/both-check.change.yaml"
    sp171.write_text(_prop171.replace("impact-check", "both-check").replace("SPEC-AUTH-001", "REQ-T-001"), encoding="utf-8")
    r = run(VAL / "proposal_impact.py", s171 / "specs", "both-check")
    simp171 = {e["item"]: e for e in _yaml.safe_load(sp171.read_text(encoding="utf-8"))["impacts"]}
    ok9 = r.returncode == 0 and simp171["SPEC-T-001"]["direction"] == "both" and simp171["SPEC-T-001"]["hops"] == 1
    sp171.write_text(sp171.read_text(encoding="utf-8").replace("disposition: null", "disposition: follow"), encoding="utf-8")
    (s171 / "specs/yaml/REQ-T-001.yaml").write_text(
        "id: REQ-T-001\ntitle: 対象\ntype: requirement\nstatus: approved\ndescription: 対象の項目。\nlinks:\n  upstream: []\n  downstream: []\n", encoding="utf-8")
    r = run(VAL / "proposal_impact.py", s171 / "specs", "both-check")
    simp171 = {e["item"]: e for e in _yaml.safe_load(sp171.read_text(encoding="utf-8"))["impacts"]}
    ok10 = r.returncode == 0 and simp171["SPEC-T-001"]["disposition"] == "follow" and "1 recorded entries kept" in r.stdout and "kept: SPEC-T-001" in r.stdout
    _tail171 = sp171.read_text(encoding="utf-8") + "extra_key: 1\n"
    sp171.write_text(_tail171, encoding="utf-8")
    r = run(VAL / "proposal_impact.py", s171 / "specs", "both-check")
    ok11 = r.returncode == 1 and "not the last block" in r.stdout and sp171.read_text(encoding="utf-8") == _tail171
    check("proposal impact 409: attach, preserve dispositions, depth, build table, errors", ok1 and ok2 and ok3 and ok4 and ok5 and ok6 and ok7 and ok8 and ok9 and ok10 and ok11, f"{ok1} {ok2} {ok3} {ok4} {ok5} {ok6} {ok7} {ok8} {ok9} {ok10} {ok11}")
# 172. typed links and the TIM rule table 410: an item may annotate a
# link with link_types (satisfies / verifies / derives / refines /
# uses); validate resolves the reference and the kind, the generated
# relation sections show the kind on both endpoints' pages, and when
# _project/tim.yaml defines required type pairs, checkup reports the
# items missing such a connection (a typed rule counts only links
# carrying that type, on either endpoint).
if True:
    c = tmp / "tim172"; shutil.copytree(EXAMPLE, c)
    t172 = next((c / "specs/yaml").rglob("TEST-AUTH-001.yaml"))
    _d = _yaml.safe_load(t172.read_text(encoding="utf-8")); _d["link_types"] = {"SPEC-AUTH-001": "verifies"}
    t172.write_text(_yaml.safe_dump(_d, allow_unicode=True), encoding="utf-8")
    # the sample's TEST-AUTH-002 carries a verifies annotation since
    # #428; drop it in this copy so SPEC-AUTH-002 stays the item with
    # no verifying test, which the TIM assertions below rely on
    t172b = next((c / "specs/yaml").rglob("TEST-AUTH-002.yaml"))
    _d2 = _yaml.safe_load(t172b.read_text(encoding="utf-8")); _d2.pop("link_types", None)
    t172b.write_text(_yaml.safe_dump(_d2, allow_unicode=True), encoding="utf-8")
    r = run(VAL / "validate.py", c / "specs")
    ok1 = r.returncode == 0 and "link_types" not in r.stdout
    r = run(BLD / "build.py", c / "specs")
    tst172 = next((c / "specs/markdown").rglob("TEST-AUTH-001.md")).read_text(encoding="utf-8")
    spc172 = next((c / "specs/markdown").rglob("SPEC-AUTH-001.md")).read_text(encoding="utf-8")
    ok2 = r.returncode == 0 and "SPEC-AUTH-001" in tst172 and "（検証する）" in tst172 and "（検証する）" in spc172
    ok12 = "## link_types" not in tst172 and "## link_types" not in spc172
    _d["link_types"] = {"SPEC-AUTH-001": "bogus"}
    t172.write_text(_yaml.safe_dump(_d, allow_unicode=True), encoding="utf-8")
    r = run(VAL / "validate.py", c / "specs")
    ok3 = r.returncode == 1 and "link type 'bogus' for SPEC-AUTH-001" in r.stdout
    _d["link_types"] = {"NOPE-000": "verifies"}
    t172.write_text(_yaml.safe_dump(_d, allow_unicode=True), encoding="utf-8")
    r = run(VAL / "validate.py", c / "specs")
    ok4 = r.returncode == 1 and "link_types refers to unknown item NOPE-000" in r.stdout
    _d["link_types"] = {"JOB-AUTH-001": "uses"}
    t172.write_text(_yaml.safe_dump(_d, allow_unicode=True), encoding="utf-8")
    r = run(VAL / "validate.py", c / "specs")
    ok5 = r.returncode == 0 and "link_types entry JOB-AUTH-001 is not in its links" in r.stdout
    _d["link_types"] = {"SPEC-AUTH-001": "verifies"}
    t172.write_text(_yaml.safe_dump(_d, allow_unicode=True), encoding="utf-8")
    (c / "specs/yaml/_project/tim.yaml").write_text(
        "rules:\n  - from: specification\n    to: test\n    link_type: verifies\n  - from: requirement\n    to: specification\n", encoding="utf-8")
    r = run(VAL / "checkup.py", c / "specs")
    _sec172 = r.stdout.split("## リンク必須表（TIM）との照合", 1)[1].split("## ", 1)[0] if "## リンク必須表（TIM）との照合" in r.stdout else ""
    ok6 = r.returncode == 0 and _sec172 != "" and "SPEC-AUTH-002" in _sec172 and "機能仕様 → テスト仕様（検証する）" in _sec172 and "SPEC-AUTH-001" not in _sec172 and "REQ-AUTH-001" not in _sec172
    r = run(VAL / "checkup.py", EXAMPLE / "specs")
    _sec172e = r.stdout.split("## リンク必須表（TIM）との照合", 1)[1].split("## ", 1)[0] if "## リンク必須表（TIM）との照合" in r.stdout else ""
    ok7 = r.returncode == 0 and _sec172e != "" and "（該当なし）" in _sec172e
    il172 = (SKILLS / "tora-author/references/id-and-links.md").read_text(encoding="utf-8")
    vs172 = (SKILLS / "tora-validate/SKILL.md").read_text(encoding="utf-8")
    ok8 = "link_types" in il172 and "tim.yaml" in il172 and "リンク必須表（TIM）との照合" in vs172
    _d["link_types"] = ["verifies"]
    t172.write_text(_yaml.safe_dump(_d, allow_unicode=True), encoding="utf-8")
    r = run(VAL / "validate.py", c / "specs")
    ok9 = r.returncode == 1 and "link_types must be a mapping of item id to link type" in r.stdout
    r = run(VAL / "checkup.py", c / "specs")
    _sec172b = r.stdout.split("## リンク必須表（TIM）との照合", 1)[1].split("## ", 1)[0] if "## リンク必須表（TIM）との照合" in r.stdout else ""
    ok10 = r.returncode == 0 and "SPEC-AUTH-001" in _sec172b and "SPEC-AUTH-002" in _sec172b
    (c / "specs/yaml/_project/tim.yaml").write_text(
        "rules:\n  - from: bogus\n    to: test\n  - from: specification\n    to: test\n    link_type: verifies\n", encoding="utf-8")
    r = run(VAL / "checkup.py", c / "specs")
    ok11 = r.returncode == 0 and "規則として読み取れなかった行" in r.stdout
    check("typed links and TIM 410: validate, build labels, checkup rule table", ok1 and ok2 and ok3 and ok4 and ok5 and ok6 and ok7 and ok8 and ok9 and ok10 and ok11 and ok12, f"{ok1} {ok2} {ok3} {ok4} {ok5} {ok6} {ok7} {ok8} {ok9} {ok10} {ok11} {ok12}")
# 173. per-type guides abolished 467 (was 411): no guide files
# are generated even when items carry summary fields; the summary
# field itself stays a legal item field (validate stays silent),
# and the build skill no longer describes the guides.
if True:
    ok1 = not (EXAMPLE / "specs/markdown/_project/guides").exists() and not (EXAMPLE / "specs/markdown/AGENTS.md").exists()
    c = tmp / "guide173"; shutil.copytree(EXAMPLE, c)
    s173 = next((c / "specs/yaml").rglob("SPEC-AUTH-001.yaml"))
    _d = _yaml.safe_load(s173.read_text(encoding="utf-8")); _d["summary"] = "ログインの成否を決める規則。"
    s173.write_text(_yaml.safe_dump(_d, allow_unicode=True), encoding="utf-8")
    r = run(VAL / "validate.py", c / "specs")
    ok2 = r.returncode == 0 and "summary" not in r.stdout
    shutil.rmtree(c / "specs/markdown")
    r = run(BLD / "build.py", c / "specs")
    ok3 = r.returncode == 0 and not (c / "specs/markdown/_project/guides").exists() and not (c / "specs/markdown/AGENTS.md").exists()
    bs173 = (SKILLS / "tora-build/SKILL.md").read_text(encoding="utf-8")
    ok4 = "項目ガイド" not in bs173 and "探索ガイド" not in bs173
    check("per-type guides abolished 467: none generated, summary field stays legal", ok1 and ok2 and ok3 and ok4, f"{ok1} {ok2} {ok3} {ok4}")
# 174. RDRA-style vertical coverage 412: checkup gains a section
# listing approved items whose upstream chain never reaches a
# higher layer (layers: value = policy/decision/requirement,
# business = flow, boundary = screen/interface, system = the rest).
# Top-layer items are exempt. Same-layer overlap and granularity
# stay with review; the section says so.
if True:
    r = run(VAL / "checkup.py", EXAMPLE / "specs")
    seg174 = r.stdout.split("## 縦方向のつながり（上位層への接続）")[1].split("## ")[0] if "## 縦方向のつながり（上位層への接続）" in r.stdout else ""
    ok1 = r.returncode == 0 and "（該当なし）" in seg174 and "同層内の重なりや粒度のばらつきは機械では判定せず" in seg174
    c = tmp / "vert174"; shutil.copytree(EXAMPLE, c)
    (c / "specs/yaml/SPEC-ORPHAN-001.yaml").write_text(
        "id: SPEC-ORPHAN-001\ntype: specification\ntitle: 孤立した機能仕様\ndomain: auth\ncomponent: common\nstatus: approved\nversion: 1.0\nowner: okada\nlinks: {upstream: [], downstream: [SCR-ORPHAN-001]}\ndescription: 上位に繋がっていない確認用の仕様。\nrationale: テスト用である。\napproved_by: okada\napproved_at: 2026-12-07\n", encoding="utf-8")
    (c / "specs/yaml/SCR-ORPHAN-001.yaml").write_text(
        "id: SCR-ORPHAN-001\ntype: screen\ntitle: 孤立した画面\ndomain: auth\ncomponent: common\nstatus: approved\nversion: 1.0\nowner: okada\nlinks: {upstream: [SPEC-ORPHAN-001], downstream: []}\ndescription: 上流がシステム層だけの確認用の画面。\nrationale: テスト用である。\napproved_by: okada\napproved_at: 2026-12-07\n", encoding="utf-8")
    (c / "specs/yaml/REQ-ORPHAN-001.yaml").write_text(
        "id: REQ-ORPHAN-001\ntype: requirement\ntitle: 孤立した要件\ndomain: auth\ncomponent: common\nstatus: approved\nversion: 1.0\nowner: okada\nlinks: {upstream: [], downstream: []}\ndescription: 最上位の層なので対象外になる確認用の要件。\nrationale: テスト用である。\napproved_by: okada\napproved_at: 2026-12-07\n", encoding="utf-8")
    r = run(VAL / "checkup.py", c / "specs")
    seg174b = r.stdout.split("## 縦方向のつながり（上位層への接続）")[1].split("## ")[0] if "## 縦方向のつながり（上位層への接続）" in r.stdout else ""
    ok2 = r.returncode == 0 and "| SPEC-ORPHAN-001 | 機能仕様 | システム | 孤立した機能仕様 |" in seg174b
    ok3 = "| SCR-ORPHAN-001 | 画面仕様 | 境界 | 孤立した画面 |" in seg174b
    ok4 = "REQ-ORPHAN-001" not in seg174b
    vs174 = (SKILLS / "tora-validate/SKILL.md").read_text(encoding="utf-8")
    ok5 = "縦方向のつながり" in vs174 and "価値＝方針・決定記録・要件" in vs174 and "同層内の重なりや粒度のばらつきは機械では判定せず" in vs174
    (c / "specs/yaml/SPEC-CYCLE-001.yaml").write_text(
        "id: SPEC-CYCLE-001\ntype: specification\ntitle: 循環する機能仕様1\ndomain: auth\ncomponent: common\nstatus: approved\nversion: 1.0\nowner: okada\nlinks: {upstream: [SPEC-CYCLE-002], downstream: [SPEC-CYCLE-002]}\ndescription: 循環リンクの確認用。\nrationale: テスト用である。\napproved_by: okada\napproved_at: 2026-12-07\n", encoding="utf-8")
    (c / "specs/yaml/SPEC-CYCLE-002.yaml").write_text(
        "id: SPEC-CYCLE-002\ntype: specification\ntitle: 循環する機能仕様2\ndomain: auth\ncomponent: common\nstatus: approved\nversion: 1.0\nowner: okada\nlinks: {upstream: [SPEC-CYCLE-001], downstream: [SPEC-CYCLE-001]}\ndescription: 循環リンクの確認用。\nrationale: テスト用である。\napproved_by: okada\napproved_at: 2026-12-07\n", encoding="utf-8")
    r = run(VAL / "checkup.py", c / "specs")
    seg174c = r.stdout.split("## 縦方向のつながり（上位層への接続）")[1].split("## ")[0] if "## 縦方向のつながり（上位層への接続）" in r.stdout else ""
    ok6 = r.returncode == 0 and "| SPEC-CYCLE-001 | 機能仕様 | システム | 循環する機能仕様1 |" in seg174c and "| SPEC-CYCLE-002 | 機能仕様 | システム | 循環する機能仕様2 |" in seg174c and "途中の項目の状態は問わない" in seg174c
    check("vertical coverage 412: items not reaching a higher layer are listed", ok1 and ok2 and ok3 and ok4 and ok5 and ok6, f"{ok1} {ok2} {ok3} {ok4} {ok5} {ok6}")
# 175. malformed type shape 426: an item whose type is not a string
# (here a list) must not take the whole checkup report down; the item
# is treated as untyped at load time and the report runs to its last
# section.
if True:
    c = tmp / "type-shape175"; shutil.copytree(EXAMPLE, c)
    t175 = next((c / "specs/yaml").rglob("TEST-AUTH-004.yaml"))
    t175.write_text(t175.read_text(encoding="utf-8").replace("type: test", "type: [test]"), encoding="utf-8")
    r = run(VAL / "checkup.py", c / "specs")
    ok1 = r.returncode == 0 and "## 集計から除いたファイル" in r.stdout and "Traceback" not in (r.stdout + r.stderr)
    if175 = next((c / "specs/yaml").rglob("IF-AUTH-001.yaml"))
    _d = _yaml.safe_load(if175.read_text(encoding="utf-8")); _d["participants"] = 5
    if175.write_text(_yaml.safe_dump(_d, allow_unicode=True), encoding="utf-8")
    r = run(VAL / "checkup.py", c / "specs")
    ok2 = r.returncode == 0 and "Traceback" not in (r.stdout + r.stderr)
    check("malformed type shape 426: checkup completes with a list-shaped type", ok1 and ok2, f"{ok1} {ok2} " + (r.stdout + r.stderr)[-300:])
# 176. open-questions resolution flow 438: the author skill gains a
# reference that works through remaining open questions one by one,
# with three official entry points (end of requirements work,
# just before the approval request, before the implementation
# plan), and both the author steps and the implement plan step
# point at it.
if True:
    rf176 = SKILLS / "tora-author" / "references" / "resolve-open-questions.md"
    rf = rf176.read_text(encoding="utf-8") if rf176.exists() else ""
    ok1 = "要件定義の終わり" in rf and "承認依頼の直前" in rf and "実装計画を作る前" in rf
    ok2 = "1件ずつ提示して、ユーザーの決定を得る" in rf and "見送りとして扱う" in rf \
        and "決まった後の手順（未解決事項の解決）" in rf and "ユーザーの決定なしに" in rf
    au176 = (SKILLS / "tora-author" / "SKILL.md").read_text(encoding="utf-8")
    _s8 = au176.index("### 8.")
    ok3 = au176.count("resolve-open-questions.md") >= 2 \
        and au176.index("手順3へ戻って残りの項目を作る") < au176.index("resolve-open-questions.md") \
        and au176.index("resolve-open-questions.md", _s8) < au176.index("仕様レビューを必須で実施する", _s8)
    im176 = (SKILLS / "tora-implement" / "SKILL.md").read_text(encoding="utf-8")
    ok4 = "resolve-open-questions.md" in im176 and im176.index("resolve-open-questions.md") < im176.index("plan.py create")
    check("resolution flow 438: one-by-one flow with three entry points, hooked into author and implement", ok1 and ok2 and ok3 and ok4, f"{ok1} {ok2} {ok3} {ok4}")
# 177. data id prefix 442: physical data carries a PDATA id and
# logical data a DATA id; validate ties the prefix to the layer
# (an omitted layer counts as logical), so the layer is visible
# from the id alone.
if True:
    c = pathlib.Path(tempfile.mkdtemp(prefix="tora-tests-177-")); shutil.copytree(EXAMPLE, c / "ex")
    _pp177 = c / "ex/specs/yaml/data/physical/PDATA-USER-001.yaml"
    _pt177 = _pp177.read_text(encoding="utf-8").replace("layer: physical", "layer: logical")
    _pp177.write_text(_pt177, encoding="utf-8")
    r = run(VAL / "validate.py", c / "ex/specs")
    ok1 = r.returncode == 1 and "PDATA-USER-001: logical data must use a DATA id" in r.stdout
    _pp177.write_text(_pt177.replace("layer: logical", "layer: physical").replace("id: PDATA-USER-001", "id: DATA-USER-009"), encoding="utf-8")
    _pp177.rename(c / "ex/specs/yaml/data/physical/DATA-USER-009.yaml")
    for _f177 in (c / "ex/specs/yaml/data/logical/DATA-USER-001.yaml", c / "ex/specs/yaml/designs/backend/DES-AUTH-001.yaml"):
        _f177.write_text(_f177.read_text(encoding="utf-8").replace("PDATA-USER-001", "DATA-USER-009"), encoding="utf-8")
    r = run(VAL / "validate.py", c / "ex/specs")
    ok2 = r.returncode == 1 and "DATA-USER-009: physical data must use a PDATA id" in r.stdout
    shutil.rmtree(c, ignore_errors=True)
    check("data id prefix 442: prefix tied to the layer", ok1 and ok2, f"{ok1} {ok2}")
# 178. flow branches 444: a stage may branch to another stage or
# to the reserved end marker; the diagram gains a labelled branch
# edge and an end node, the page gains a branches table, and
# validate rejects unknown or ambiguous targets.
if True:
    _fp178 = (EXAMPLE / "specs/markdown/flows/auth/FLOW-AUTH-001.md").read_text(encoding="utf-8")
    ok1 = "## 分岐" in _fp178 and "| 失敗回数の記録と判定 | 上限に達しない | 終了 |" in _fp178 \
        and '(["終了"])' in _fp178 and "-->|上限に達しない|" in _fp178
    c = pathlib.Path(tempfile.mkdtemp(prefix="tora-tests-178-")); shutil.copytree(EXAMPLE, c / "ex")
    _fl178 = c / "ex/specs/yaml/flows/auth/FLOW-AUTH-001.yaml"
    _fl178.write_text(_fl178.read_text(encoding="utf-8").replace("to: 終了", "to: 存在しない段階"), encoding="utf-8")
    r = run(VAL / "validate.py", c / "ex/specs")
    ok2 = r.returncode == 1 and "is not a stage of this flow" in r.stdout
    _fl178.write_text(_fl178.read_text(encoding="utf-8").replace("to: 存在しない段階", "to: 終了").replace("branches: [{ condition: 上限に達しない, to: 終了 }]", "branches: 上限"), encoding="utf-8")
    r = run(VAL / "validate.py", c / "ex/specs")
    ok3 = r.returncode == 1 and "must be a list of entries with a condition and a to" in r.stdout
    shutil.rmtree(c, ignore_errors=True)
    c = pathlib.Path(tempfile.mkdtemp(prefix="tora-tests-178b-")); shutil.copytree(EXAMPLE, c / "ex")
    _fl178 = c / "ex/specs/yaml/flows/auth/FLOW-AUTH-001.yaml"
    _fl178.write_text(_fl178.read_text(encoding="utf-8").replace("to: 終了", "to: ロックの解除"), encoding="utf-8")
    r = run(BLD / "build.py", c / "ex/specs")
    _fp178b = (c / "ex/specs/markdown/flows/auth/FLOW-AUTH-001.md").read_text(encoding="utf-8") if r.returncode == 0 else ""
    ok4 = r.returncode == 0 and "-->|上限に達しない|" in _fp178b and '(["終了"])' not in _fp178b
    _fl178.write_text(_fl178.read_text(encoding="utf-8").replace("to: ロックの解除", "to: 解除の受付").replace("name: ロックの解除", "name: 解除の受付"), encoding="utf-8")
    r = run(VAL / "validate.py", c / "ex/specs")
    ok5 = r.returncode == 1 and "is ambiguous" in r.stdout
    shutil.rmtree(c, ignore_errors=True)
    check("flow branches 444: branch edges, end node, branches table, target checks", ok1 and ok2 and ok3 and ok4 and ok5, f"{ok1} {ok2} {ok3} {ok4} {ok5}")
# 179. flow swimlanes 447: with two or more distinct actors the
# flow diagram groups the stages into one subgraph per actor; a
# single-actor flow keeps the plain line.
if True:
    _fp179 = (EXAMPLE / "specs/markdown/flows/auth/FLOW-AUTH-001.md").read_text(encoding="utf-8")
    ok1 = 'subgraph lane1["利用者"]' in _fp179 and 'subgraph lane2["システム"]' in _fp179 \
        and 'subgraph lane3["利用者・管理者"]' in _fp179 and "n2 -->|上限に達しない| n6" in _fp179
    c = pathlib.Path(tempfile.mkdtemp(prefix="tora-tests-179-")); shutil.copytree(EXAMPLE, c / "ex")
    _fl179 = c / "ex/specs/yaml/flows/auth/FLOW-AUTH-001.yaml"
    _t179 = _fl179.read_text(encoding="utf-8")
    for _a179 in ("利用者・管理者", "システム・管理者", "利用者"):
        _t179 = _t179.replace(f"actor: {_a179}", "actor: システム")
    _fl179.write_text(_t179, encoding="utf-8")
    r = run(BLD / "build.py", c / "ex/specs")
    _fp179b = (c / "ex/specs/markdown/flows/auth/FLOW-AUTH-001.md").read_text(encoding="utf-8") if r.returncode == 0 else ""
    ok2 = r.returncode == 0 and "subgraph" not in _fp179b and "## 業務フロー図" in _fp179b
    shutil.rmtree(c, ignore_errors=True)
    check("flow swimlanes 447: subgraphs per actor, plain line for one actor", ok1 and ok2, f"{ok1} {ok2}")
# 180. rules grouped by pattern 477 (rendering; the grouped form
# itself is from 477, the grouping on the page was 445): rules
# render under their pattern group headings as bullets headed by
# the rule id, in the fixed group order, the plain group last;
# no table is used for grouped rules.
if True:
    _s2 = (EXAMPLE / "specs/markdown/specifications/common/auth/SPEC-AUTH-002.md").read_text(encoding="utf-8")
    ok1 = "イベント駆動" in _s2 and "状態駆動" in _s2 \
        and _s2.index("- **E1**:") < _s2.index("- **E2**:") < _s2.index("状態駆動") < _s2.index("- **S1**:") \
        and "| E1 |" not in _s2
    c = pathlib.Path(tempfile.mkdtemp(prefix="tora-tests-180-")); shutil.copytree(EXAMPLE, c / "ex")
    _sp180 = c / "ex/specs/yaml/specifications/common/auth/SPEC-AUTH-001.yaml"
    _d180 = _yaml.safe_load(_sp180.read_text(encoding="utf-8"))
    _d180["rules"] = {"event-driven": _d180["rules"]["event-driven"], "plain": [{"id": "R1", "text": "常に記録する"}]}
    _sp180.write_text(_yaml.safe_dump(_d180, allow_unicode=True, sort_keys=False), encoding="utf-8")
    r = run(BLD / "build.py", c / "ex/specs")
    _pg180 = (c / "ex/specs/markdown/specifications/common/auth/SPEC-AUTH-001.md").read_text(encoding="utf-8") if r.returncode == 0 else ""
    ok2 = r.returncode == 0 and "### その他" in _pg180 and "- **R1**:" in _pg180 \
        and _pg180.index("イベント駆動") < _pg180.index("### その他") < _pg180.index("- **R1**:")
    shutil.rmtree(c, ignore_errors=True)
    check("rules by pattern 477: group headings with id-headed bullets, plain last", ok1 and ok2, f"{ok1} {ok2}")
# 181. systems related interfaces 446: the systems registry table
# gains a related-interfaces column linking the interface items
# that name the system as a participant; a system no interface
# names shows なし.
if True:
    _sy181 = (EXAMPLE / "specs/markdown/_project/systems.md").read_text(encoding="utf-8")
    ok1 = "| 関係するインターフェース |" in _sy181 \
        and "| <a id=\"auth-web\"></a>auth-web | ログイン画面（フロントエンド） | 利用者がログイン操作を行う画面 | 自社 | 開発チーム | 開発チームの問い合わせ窓口 | 利用中 |  | [ログインAPI（IF-AUTH-001）](../interfaces/IF-AUTH-001.md) |" in _sy181 \
        and "| <a id=\"auth-api\"></a>auth-api | 認証API（バックエンド） | ログインの判定とアカウントロックを扱う | 自社 | 開発チーム | 開発チームの問い合わせ窓口 | 利用中 |  | [ログインAPI（IF-AUTH-001）](../interfaces/IF-AUTH-001.md) |" in _sy181
    c = pathlib.Path(tempfile.mkdtemp(prefix="tora-tests-181-")); shutil.copytree(EXAMPLE, c / "ex")
    _syf181 = c / "ex/specs/yaml/_project/systems.yaml"
    _d181 = _yaml.safe_load(_syf181.read_text(encoding="utf-8"))
    _d181["systems"].append({"system_id": "lonely-sys", "name": "無関係システム", "provider": "自社", "status": "利用中"})
    _syf181.write_text(_yaml.safe_dump(_d181, allow_unicode=True, sort_keys=False), encoding="utf-8")
    r = run(BLD / "build.py", c / "ex/specs")
    _syp181 = (c / "ex/specs/markdown/_project/systems.md").read_text(encoding="utf-8") if r.returncode == 0 else ""
    ok2 = r.returncode == 0 and "| <a id=\"lonely-sys\"></a>lonely-sys | 無関係システム |  | 自社 |  |  | 利用中 |  | なし |" in _syp181
    shutil.rmtree(c, ignore_errors=True)
    c = pathlib.Path(tempfile.mkdtemp(prefix="tora-tests-181b-")); shutil.copytree(EXAMPLE, c / "ex")
    _if1 = c / "ex/specs/yaml/interfaces/IF-AUTH-001.yaml"
    (c / "ex/specs/yaml/interfaces/IF-AUTH-002.yaml").write_text(_if1.read_text(encoding="utf-8").replace("IF-AUTH-001", "IF-AUTH-002"), encoding="utf-8")
    _sp181 = c / "ex/specs/yaml/specifications/common/auth/SPEC-AUTH-001.yaml"
    _d181 = _yaml.safe_load(_sp181.read_text(encoding="utf-8"))
    _d181["links"]["downstream"].append("IF-AUTH-002")
    _sp181.write_text(_yaml.safe_dump(_d181, allow_unicode=True, sort_keys=False), encoding="utf-8")
    _d181 = _yaml.safe_load(_if1.read_text(encoding="utf-8"))
    _d181["participants"].append({"system": "auth-web", "role": "呼出"})
    _if1.write_text(_yaml.safe_dump(_d181, allow_unicode=True, sort_keys=False), encoding="utf-8")
    r = run(BLD / "build.py", c / "ex/specs")
    _syp181 = (c / "ex/specs/markdown/_project/systems.md").read_text(encoding="utf-8") if r.returncode == 0 else ""
    ok3 = r.returncode == 0 and "[ログインAPI（IF-AUTH-001）](../interfaces/IF-AUTH-001.md)、[ログインAPI（IF-AUTH-002）](../interfaces/IF-AUTH-002.md)" in _syp181 \
        and _syp181.count("[ログインAPI（IF-AUTH-001）](../interfaces/IF-AUTH-001.md)") == 2
    shutil.rmtree(c, ignore_errors=True)
    check("systems interfaces 446: related-interfaces column with links or なし", ok1 and ok2 and ok3, f"{ok1} {ok2} {ok3}")
# 182. interface participants diagram 448: an interface with two
# or more participants gains a participants diagram (named nodes,
# direction by role) before the participants table, and the
# table's system cells carry the name with the id; a single
# participant draws no diagram.
if True:
    _if182 = (EXAMPLE / "specs/markdown/interfaces/IF-AUTH-001.md").read_text(encoding="utf-8")
    ok1 = "## 参加システム図" in _if182 and 'n1["ログイン画面（フロントエンド）（auth-web）"]' in _if182 \
        and 'n2["認証API（バックエンド）（auth-api）"]' in _if182 and "n1 --> n2" in _if182 \
        and "| ログイン画面（フロントエンド）（auth-web） | 呼出元 |" in _if182 \
        and _if182.index("## 参加システム図") < _if182.index("## 参加システム\n")
    c = pathlib.Path(tempfile.mkdtemp(prefix="tora-tests-182-")); shutil.copytree(EXAMPLE, c / "ex")
    _if1 = c / "ex/specs/yaml/interfaces/IF-AUTH-001.yaml"
    _d182 = _yaml.safe_load(_if1.read_text(encoding="utf-8"))
    _d182["participants"] = _d182["participants"][:1]
    _if1.write_text(_yaml.safe_dump(_d182, allow_unicode=True, sort_keys=False), encoding="utf-8")
    r = run(BLD / "build.py", c / "ex/specs")
    _ifp182 = (c / "ex/specs/markdown/interfaces/IF-AUTH-001.md").read_text(encoding="utf-8") if r.returncode == 0 else ""
    ok2 = r.returncode == 0 and "## 参加システム図" not in _ifp182 and "| ログイン画面（フロントエンド）（auth-web） | 呼出元 |" in _ifp182
    shutil.rmtree(c, ignore_errors=True)
    def _arrow_ok(page):
        _ids182 = {}
        for _ln in page.splitlines():
            for _sid in ("auth-web", "auth-api"):
                if f"（{_sid}）" in _ln and '["' in _ln:
                    _ids182[_sid] = _ln.strip().split("[")[0]
        return any(_ln.strip() == f"{_ids182.get('auth-web')} --> {_ids182.get('auth-api')}" for _ln in page.splitlines()) and len(_ids182) == 2
    c = pathlib.Path(tempfile.mkdtemp(prefix="tora-tests-182b-")); shutil.copytree(EXAMPLE, c / "ex")
    _if1 = c / "ex/specs/yaml/interfaces/IF-AUTH-001.yaml"
    _d182 = _yaml.safe_load(_if1.read_text(encoding="utf-8"))
    _d182["participants"] = list(reversed(_d182["participants"]))
    _if1.write_text(_yaml.safe_dump(_d182, allow_unicode=True, sort_keys=False), encoding="utf-8")
    r = run(BLD / "build.py", c / "ex/specs")
    _ifp182 = (c / "ex/specs/markdown/interfaces/IF-AUTH-001.md").read_text(encoding="utf-8") if r.returncode == 0 else ""
    ok3 = r.returncode == 0 and _arrow_ok(_ifp182)
    _d182["participants"] = list(reversed(_d182["participants"]))
    _d182["participants"][0]["role"] = "作成元"
    _d182["participants"][1]["role"] = "受領先"
    _d182["participants"].append({"system": "lonely-sys", "role": "監視"})
    _if1.write_text(_yaml.safe_dump(_d182, allow_unicode=True, sort_keys=False), encoding="utf-8")
    _syf182 = c / "ex/specs/yaml/_project/systems.yaml"
    _dsy182 = _yaml.safe_load(_syf182.read_text(encoding="utf-8"))
    _dsy182["systems"].append({"system_id": "lonely-sys", "name": "無関係システム", "provider": "自社", "status": "利用中"})
    _syf182.write_text(_yaml.safe_dump(_dsy182, allow_unicode=True, sort_keys=False), encoding="utf-8")
    r = run(BLD / "build.py", c / "ex/specs")
    _ifp182 = (c / "ex/specs/markdown/interfaces/IF-AUTH-001.md").read_text(encoding="utf-8") if r.returncode == 0 else ""
    ok4 = r.returncode == 0 and _arrow_ok(_ifp182)
    ok5 = r.returncode == 0 and "| 無関係システム（lonely-sys） | 監視 |" in _ifp182 and '["無関係システム（lonely-sys）"]' in _ifp182
    shutil.rmtree(c, ignore_errors=True)
    check("participants diagram 448: named diagram and table for two or more", ok1 and ok2 and ok3 and ok4 and ok5, f"{ok1} {ok2} {ok3} {ok4} {ok5}")
# 184. resolution mode choice 456: the resolution flow lets the
# user choose, per run, between deciding one by one (confirmation
# mode) and delegating the decisions to the AI (delegation mode);
# delegation still records each decision in a DEC, never approves
# items, and hands matters it must not decide back to the user.
if True:
    _rf184 = (SKILLS / "tora-author/references/resolve-open-questions.md").read_text(encoding="utf-8")
    ok1 = "## 進め方の選択" in _rf184 and "確認モード" in _rf184 and "委任モード" in _rf184 \
        and "その回のフロー限り" in _rf184 and "ユーザーが選ばなかった場合は、確認モードにする" in _rf184
    ok2 = "原典・資料との矛盾の解決" in _rf184 and "推奨を付けられない事項" in _rf184 \
        and "1件ごとに決定記録（DEC）を作り" in _rf184 and "委任モードで AI が決定した旨" in _rf184 and "後から覆せる" in _rf184
    ok3 = "項目の承認は、委任モードでも従来どおりユーザーが行う" in _rf184 \
        and "確認なしに委任モードで進んではいけない" in _rf184
    ok4 = "決定した事項の一覧（事項・採用した案・理由）を全件示し" in _rf184 \
        and "原典からの divergence を伴った決定は、その旨も示す" in _rf184 \
        and "一覧で示したうえで" in _rf184 and "手順6の報告でまとめて伝える" in _rf184
    check("resolution mode 456: per-run choice, delegation with DEC record", ok1 and ok2 and ok3 and ok4, f"{ok1} {ok2} {ok3} {ok4}")

# 185. rule ids numbered per group 477 (numbering scheme from
# 460): a rule id is its group prefix (U/E/S/O/X, R for the plain
# group) plus its number within the group; a wrong prefix, a gap,
# a missing id, an unknown group, a pattern field inside a group,
# or the old flat list form is a validation error.
if True:
    r = run(VAL / "validate.py", EXAMPLE / "specs")
    ok1 = r.returncode == 0 and "id must be" not in r.stdout
    c = pathlib.Path(tempfile.mkdtemp(prefix="tora-tests-185-")); shutil.copytree(EXAMPLE, c / "ex")
    _sp185 = c / "ex/specs/yaml/specifications/common/auth/SPEC-AUTH-002.yaml"
    _base185 = _yaml.safe_load(_sp185.read_text(encoding="utf-8"))
    _d185 = _yaml.safe_load(_sp185.read_text(encoding="utf-8"))
    _d185["rules"]["event-driven"][0]["id"] = "R1"
    _sp185.write_text(_yaml.safe_dump(_d185, allow_unicode=True, sort_keys=False), encoding="utf-8")
    r = run(VAL / "validate.py", c / "ex/specs")
    ok2 = r.returncode == 1 and "SPEC-AUTH-002: rules R1: id must be E1" in r.stdout
    _d185 = _yaml.safe_load(_sp185.read_text(encoding="utf-8"))
    _d185["rules"]["event-driven"][0]["id"] = "E1"; _d185["rules"]["event-driven"][1]["id"] = "E3"
    _sp185.write_text(_yaml.safe_dump(_d185, allow_unicode=True, sort_keys=False), encoding="utf-8")
    r = run(VAL / "validate.py", c / "ex/specs")
    ok3 = r.returncode == 1 and "SPEC-AUTH-002: rules E3: id must be E2" in r.stdout
    _d185 = _yaml.safe_load(_sp185.read_text(encoding="utf-8"))
    _d185["rules"]["event-driven"][1]["id"] = "E2"; _d185["rules"]["state-driven"][0].pop("id")
    _sp185.write_text(_yaml.safe_dump(_d185, allow_unicode=True, sort_keys=False), encoding="utf-8")
    r = run(VAL / "validate.py", c / "ex/specs")
    ok4 = r.returncode == 1 and "SPEC-AUTH-002: rules: id must be S1" in r.stdout
    _d185 = _yaml.safe_load(_sp185.read_text(encoding="utf-8"))
    _d185["rules"] = {"event_driven": _d185["rules"]["event-driven"]}
    _sp185.write_text(_yaml.safe_dump(_d185, allow_unicode=True, sort_keys=False), encoding="utf-8")
    r = run(VAL / "validate.py", c / "ex/specs")
    ok5 = r.returncode == 1 and "rules group 'event_driven' must be one of" in r.stdout and "id must be" not in r.stdout
    _d185 = _base185
    _d185["rules"]["event-driven"][0]["pattern"] = "event-driven"
    _sp185.write_text(_yaml.safe_dump(_d185, allow_unicode=True, sort_keys=False), encoding="utf-8")
    r = run(VAL / "validate.py", c / "ex/specs")
    ok6 = r.returncode == 1 and "pattern is decided by the group" in r.stdout
    _d185 = _base185
    _flat185 = [dict(r, pattern=g) for g, rs in _d185["rules"].items() for r in rs]
    _d185["rules"] = _flat185
    _sp185.write_text(_yaml.safe_dump(_d185, allow_unicode=True, sort_keys=False), encoding="utf-8")
    r = run(VAL / "validate.py", c / "ex/specs")
    ok7 = r.returncode == 1 and "the flat list form is no longer accepted" in r.stdout
    _d185 = _yaml.safe_load((EXAMPLE / "specs/yaml/specifications/common/auth/SPEC-AUTH-002.yaml").read_text(encoding="utf-8"))
    _d185["rules"]["event-driven"] = {"id": "E1", "text": "失敗回数が5に達したとき、システムはロックする"}
    _sp185.write_text(_yaml.safe_dump(_d185, allow_unicode=True, sort_keys=False), encoding="utf-8")
    r = run(VAL / "validate.py", c / "ex/specs")
    ok9 = r.returncode == 1 and "rules group 'event-driven' must be a list of rules" in r.stdout
    _d185 = _yaml.safe_load((EXAMPLE / "specs/yaml/specifications/common/auth/SPEC-AUTH-002.yaml").read_text(encoding="utf-8"))
    _d185["rules"]["event-driven"][0].pop("text")
    _sp185.write_text(_yaml.safe_dump(_d185, allow_unicode=True, sort_keys=False), encoding="utf-8")
    r = run(VAL / "validate.py", c / "ex/specs")
    ok10 = r.returncode == 1 and "SPEC-AUTH-002: rules E1: text is required" in r.stdout
    shutil.rmtree(c, ignore_errors=True)
    ws185 = (SKILLS / "tora-author/references/writing-specification.md").read_text(encoding="utf-8")
    tpl185 = (SKILLS / "tora-author/templates/specification.yaml").read_text(encoding="utf-8")
    ok8 = "グループごとに連番" in ws185 and "グループごとに連番" in tpl185 and "パターンごとのグループで書く" in ws185
    check("rule ids per group 477: prefix and sequence enforced as errors", ok1 and ok2 and ok3 and ok4 and ok5 and ok6 and ok7 and ok8 and ok9 and ok10, f"{ok1} {ok2} {ok3} {ok4} {ok5} {ok6} {ok7} {ok8} {ok9} {ok10}")

# 186. tora-report abolished 462: the skill is gone, the router
# answers report requests in chat, the sample carries no _reports
# folder and no markdown/reports output, and the README counts
# seven skills.
if True:
    ok1 = not (SKILLS / "tora-report").exists()
    rr186 = (SKILLS / "tora-router" / "references" / "routing-rules.md").read_text(encoding="utf-8")
    hb186 = (SKILLS / "tora-router" / "references" / "handback-guide.md").read_text(encoding="utf-8")
    ok2 = "tora-report" not in rr186 and "チャットで報告する" in rr186 \
        and "文書としてのレポートは作らない" in hb186 \
        and "tora-report" not in (SKILLS / "tora-router" / "SKILL.md").read_text(encoding="utf-8")
    ok3 = not (EXAMPLE / "specs" / "yaml" / "_reports").exists() \
        and not (EXAMPLE / "specs" / "markdown" / "reports").exists()
    rd186 = (REPO / "README.md").read_text(encoding="utf-8")
    ok4 = "tora-report" not in rd186 and "スキル7本セット" in rd186 \
        and "markdown/reports" not in (SKILLS / "tora-project-init" / "SKILL.md").read_text(encoding="utf-8")
    ok5 = '"_reports"' not in (VAL / "validate.py").read_text(encoding="utf-8") \
        and '"_reports"' not in (BLD / "build.py").read_text(encoding="utf-8")
    check("report skill abolished 462: chat-only reporting", ok1 and ok2 and ok3 and ok4 and ok5, f"{ok1} {ok2} {ok3} {ok4} {ok5}")

# 187. layout 464: the source of truth lives in specs/yaml and the
# generated Markdown directly in specs/markdown (no generated/
# level); init creates the new folders and build stages outside
# the output folder.
if True:
    ok1 = (EXAMPLE / "specs" / "yaml").is_dir() and not (EXAMPLE / "specs" / "source").exists() \
        and (EXAMPLE / "specs" / "markdown" / "index.md").exists() \
        and not (EXAMPLE / "specs" / "markdown" / "generated").exists()
    init187 = (SKILLS / "tora-project-init" / "scripts" / "init.py").read_text(encoding="utf-8")
    ok2 = '"specs/yaml/_project"' in init187 and '"specs/markdown"' in init187 \
        and "specs/source" not in init187 and "markdown/generated" not in init187
    bld187 = (BLD / "build.py").read_text(encoding="utf-8")
    val187 = (VAL / "validate.py").read_text(encoding="utf-8")
    ok3 = 'root / "markdown" / "generated"' not in bld187 and 'root / ".markdown.tmp"' in bld187 \
        and 'root / "source"' not in val187 and 'root / "yaml"' in val187
    pi187 = (SKILLS / "tora-project-init" / "SKILL.md").read_text(encoding="utf-8")
    ok4 = "specs/yaml/" in pi187 and "specs/source" not in pi187
    _bad187 = pathlib.Path(tempfile.mkdtemp(prefix="tora-tests-187-"))
    r187 = run(VAL / "validate.py", _bad187)
    ok5 = r187.returncode != 0 and "/yaml not found" in (r187.stdout + r187.stderr) \
        and "/source not found" not in (r187.stdout + r187.stderr)
    shutil.rmtree(_bad187, ignore_errors=True)
    check("layout 464: specs/yaml and specs/markdown", ok1 and ok2 and ok3 and ok4 and ok5, f"{ok1} {ok2} {ok3} {ok4} {ok5}")

# 188. registry descriptions 469: the error, log and system
# registries take an optional one-line description per entry,
# shown as a column on the registry pages and in the registry
# tables on item pages; an entry without one renders an empty
# cell and the build still succeeds.
if True:
    _err188 = (EXAMPLE / "specs/markdown/_project/errors.md").read_text(encoding="utf-8")
    _log188 = (EXAMPLE / "specs/markdown/_project/logs.md").read_text(encoding="utf-8")
    _sys188 = (EXAMPLE / "specs/markdown/_project/systems.md").read_text(encoding="utf-8")
    ok1 = "| コード | 説明 | メッセージ | HTTP状態 | 重要度 | 対応 | 使っている項目 |" in _err188 \
        and "| <a id=\"e-auth-001\"></a>E-AUTH-001 | ログインの資格情報が一致しないときに発生する | メールアドレスまたはパスワードが正しくありません |" in _err188
    ok2 = "| イベント | 説明 | メッセージ | レベル | 記録項目 | 保持期間 | 監査 | 使っている項目 |" in _log188 \
        and "| <a id=\"auth-login_success\"></a>auth.login_success | ログインが成功したときに記録する |  | 情報 |" in _log188
    ok3 = "| システムID | 名称 | 説明 | 提供組織 |" in _sys188 \
        and "| <a id=\"auth-web\"></a>auth-web | ログイン画面（フロントエンド） | 利用者がログイン操作を行う画面 |" in _sys188
    _wo188 = (SKILLS / "tora-author/references/writing-others.md").read_text(encoding="utf-8")
    ok4 = "どんなときに発生するエラー" in _wo188 and "何が起きたときに記録するイベントか" in _wo188 and "何のシステムかを1行で書く" in _wo188
    c = tmp / "regdesc188"; shutil.copytree(EXAMPLE, c)
    _ef = c / "specs/yaml/_project/errors.yaml"
    _ef.write_text(_ef.read_text(encoding="utf-8").replace("description: ロック中のアカウントでログインが試行されたときに発生する, ", ""), encoding="utf-8")
    _lf = c / "specs/yaml/_project/logs.yaml"
    _lf.write_text(_lf.read_text(encoding="utf-8").replace("description: ログインが失敗したときに記録する, ", ""), encoding="utf-8")
    shutil.rmtree(c / "specs/markdown")
    r = run(BLD / "build.py", c / "specs")
    _err188b = (c / "specs/markdown/_project/errors.md").read_text(encoding="utf-8") if r.returncode == 0 else ""
    _log188b = (c / "specs/markdown/_project/logs.md").read_text(encoding="utf-8") if r.returncode == 0 else ""
    ok5 = r.returncode == 0 and "| <a id=\"e-auth-002\"></a>E-AUTH-002 |  | アカウントがロックされています |" in _err188b \
        and "| <a id=\"auth-login_failure\"></a>auth.login_failure |  | ログインに失敗しました（ユーザーID: {ユーザーID}、失敗回数: {失敗回数}） | 警告 |" in _log188b
    check("registry descriptions 469: description columns on registry pages and item tables", ok1 and ok2 and ok3 and ok4 and ok5, f"{ok1} {ok2} {ok3} {ok4} {ok5}")


# 189. index overview sentence 470: without a summary, the index
# overview is the description's first line, extended to the end of the sentence
# when the first line breaks mid-sentence (a description wrapped
# after a 、 no longer shows a fragment); a first line that
# already completes its sentences is shown as before.
if True:
    _idx189 = (EXAMPLE / "specs/markdown/index.md").read_text(encoding="utf-8")
    ok1 = "フロントエンドからバックエンドの認証処理を呼び出すAPI。契約として両者が従う。" in _idx189
    c = tmp / "idx189"; shutil.copytree(EXAMPLE, c)
    _rq = next((c / "specs/yaml").rglob("REQ-AUTH-001.yaml"))
    _d = _yaml.safe_load(_rq.read_text(encoding="utf-8"))
    _d.pop("summary", None)
    _d["description"] = "登録済みの利用者は、\nメールアドレスとパスワードでログインできる。ログインの記録も残す。"
    _rq.write_text(_yaml.safe_dump(_d, allow_unicode=True, sort_keys=False), encoding="utf-8")
    shutil.rmtree(c / "specs/markdown")
    r = run(BLD / "build.py", c / "specs")
    _idx189b = (c / "specs/markdown/index.md").read_text(encoding="utf-8") if r.returncode == 0 else ""
    ok2 = r.returncode == 0 and "登録済みの利用者は、メールアドレスとパスワードでログインできる。" in _idx189b \
        and "ログインの記録も残す" not in _idx189b
    _d["description"] = "句点のない説明の一行目、\n二行目まで全部つながる"
    _rq.write_text(_yaml.safe_dump(_d, allow_unicode=True, sort_keys=False), encoding="utf-8")
    shutil.rmtree(c / "specs/markdown")
    r = run(BLD / "build.py", c / "specs")
    _idx189c = (c / "specs/markdown/index.md").read_text(encoding="utf-8") if r.returncode == 0 else ""
    ok3 = r.returncode == 0 and "句点のない説明の一行目、二行目まで全部つながる" in _idx189c
    _d["description"] = "あ" * 130 + "、\n続きの文。"
    _rq.write_text(_yaml.safe_dump(_d, allow_unicode=True, sort_keys=False), encoding="utf-8")
    shutil.rmtree(c / "specs/markdown")
    r = run(BLD / "build.py", c / "specs")
    _idx189d = (c / "specs/markdown/index.md").read_text(encoding="utf-8") if r.returncode == 0 else ""
    ok4 = r.returncode == 0 and ("あ" * 120 + "…") in _idx189d and "続きの文" not in _idx189d
    check("index overview sentence 470: no mid-sentence cut, complete first lines unchanged", ok1 and ok2 and ok3 and ok4, f"{ok1} {ok2} {ok3} {ok4}")

# 190. source map verification 471: verified_at is recorded per
# section only after checking order, exceptions, boundary values
# and conditions against the source (never in bulk); validate
# warns when verified_at sits on a section that is not mapped or
# has no verified_by.
if True:
    _intro190 = (ROUTER.parent / "references/introduction-flow.md").read_text(encoding="utf-8")
    ok1 = "順序・例外・境界値・条件を原典と突き合わせた節にだけ verified_at を付ける" in _intro190 \
        and "照合済み（verified_at）を一括で付けてはならない" in _intro190 \
        and "順序・例外・境界値・条件のそれぞれについて" in _intro190
    c = tmp / "srcmap190"; shutil.copytree(EXAMPLE, c)
    (c / "specs/yaml/_plans/test.source-map.yaml").write_text(
        "source: docs/src.md\nentries:\n"
        "  - {section: 節A, status: pending, verified_at: 2026-12-09, verified_by: okada}\n"
        "  - {section: 節B, status: mapped, items: [REQ-AUTH-001], verified_at: 2026-12-09}\n"
        "  - {section: 節C, status: mapped, items: [REQ-AUTH-002], verified_at: 2026-12-09, verified_by: okada}\n",
        encoding="utf-8")
    r = run(VAL / "validate.py", c / "specs")
    ok2 = r.returncode == 0 and "section 節A: verified_at recorded on a section that is not mapped" in r.stdout
    ok3 = "section 節B: verified_at recorded without verified_by" in r.stdout and "節C" not in r.stdout
    check("source map verification 471: criteria in the flow, guards in validate", ok1 and ok2 and ok3, f"{ok1} {ok2} {ok3}")

# 191. review diagrams 472: the consistency lens of the spec
# review (and the author's self review, same yardstick) covers
# the connection targets of the generated diagrams, not only
# the YAML structure.
if True:
    _sr191 = (SKILLS / "tora-review/references/spec-review.md").read_text(encoding="utf-8")
    _qr191 = (SKILLS / "tora-author/references/quality-review.md").read_text(encoding="utf-8")
    ok1 = "図の接続先も確認する" in _sr191 and "正常完了の行き先" in _sr191 and "正本の接続の書き方の問題として指摘する" in _sr191
    ok2 = "生成される図（状態遷移、フロー、画面遷移、データ関係など）の接続先が、本文の記述と食い違っていないか" in _qr191
    check("review diagrams 472: diagram connections are a consistency check", ok1 and ok2, f"{ok1} {ok2}")

# 192. pending confirmations 473: matters decided in the spec but
# confirmable only in the real environment are recorded as
# pending_confirmations (what / owner / evidence / blocks),
# rendered as a table, listed by checkup, and do NOT block
# approval (unlike open_questions); an entry missing owner,
# evidence or blocks draws a validate warning.
if True:
    _dep192 = (EXAMPLE / "specs/markdown/deployments/auth/DEP-AUTH-001.md").read_text(encoding="utf-8")
    ok1 = "## 実環境の確認待ち" in _dep192 and "| 確認すること | 担当者 | 必要な証跡 | 止めるもの |" in _dep192 \
        and "本番環境でアカウントロックの通知メールが実際に届くこと" in _dep192
    r = run(VAL / "validate.py", EXAMPLE / "specs")
    ok2 = r.returncode == 0 and "DEP-AUTH-001: pending confirmation" not in r.stdout
    r = run(VAL / "checkup.py", EXAMPLE / "specs")
    ok3 = "## 実環境の確認待ちがある項目" in r.stdout and "DEP-AUTH-001" in r.stdout.split("## 実環境の確認待ちがある項目")[1].split("##")[0]
    c = tmp / "pend192"; shutil.copytree(EXAMPLE, c)
    _dp = next((c / "specs/yaml").rglob("DEP-AUTH-001.yaml"))
    _d = _yaml.safe_load(_dp.read_text(encoding="utf-8"))
    _d["pending_confirmations"] = [{"what": "本番の応答時間の実測"}, {"owner": "okada"}]
    _dp.write_text(_yaml.safe_dump(_d, allow_unicode=True, sort_keys=False), encoding="utf-8")
    r = run(VAL / "validate.py", c / "specs")
    ok4 = r.returncode == 0 and "DEP-AUTH-001: pending confirmation lacks owner/evidence/blocks" in r.stdout \
        and "DEP-AUTH-001: pending confirmation lacks what/evidence/blocks" in r.stdout
    _auth192 = (SKILLS / "tora-author/SKILL.md").read_text(encoding="utf-8")
    ok5 = "pending_confirmations" in _auth192 and "確認待ちがあっても承認は止めない" in _auth192
    check("pending confirmations 473: decided-but-unconfirmed is separate from open questions", ok1 and ok2 and ok3 and ok4 and ok5, f"{ok1} {ok2} {ok3} {ok4} {ok5}")

# 193. warning kinds 474: validate prints judgment warnings
# (needing a spec decision) before display notes (written form
# that only affects rendering), and the result line carries the
# per-kind counts. No warning is promoted to an error.
if True:
    c = tmp / "warn193"; shutil.copytree(EXAMPLE, c)
    _rq = next((c / "specs/yaml").rglob("REQ-AUTH-002.yaml"))
    _d = _yaml.safe_load(_rq.read_text(encoding="utf-8"))
    _d["status"] = "draft"
    _d.pop("approved_by", None)
    _d.pop("approved_at", None)
    _d["open_questions"] = ["対象の範囲を確認中"]
    _d["summry"] = "typo field"
    _rq.write_text(_yaml.safe_dump(_d, allow_unicode=True, sort_keys=False), encoding="utf-8")
    r = run(VAL / "validate.py", c / "specs")
    _j = "WARN (judgment): REQ-AUTH-002: has 1 open question(s)"
    _dp = "WARN (display): REQ-AUTH-002: field 'summry' is not a known"
    ok1 = r.returncode == 0 and _j in r.stdout and _dp in r.stdout and r.stdout.index(_j) < r.stdout.index(_dp)
    import re as _re193
    _m = _re193.search(r"\[judgment (\d+), display (\d+)\]", r.stdout)
    ok2 = bool(_m) and int(_m.group(1)) >= 1 and int(_m.group(2)) >= 1
    (c / "specs/yaml/_plans/bad.source-map.yaml").write_text("foo: bar\n", encoding="utf-8")
    r = run(VAL / "validate.py", c / "specs")
    ok1b = "WARN (judgment): bad.source-map.yaml: source map cannot be read" in r.stdout
    _vs193 = (SKILLS / "tora-validate/SKILL.md").read_text(encoding="utf-8")
    ok3 = "仕様判断が必要な警告（judgment" in _vs193 and "表示上の注意（display" in _vs193
    check("warning kinds 474: judgment first, display after, counts in the result", ok1 and ok1b and ok2 and ok3, f"{ok1} {ok1b} {ok2} {ok3}")

# 194. utf-8 explicit 475: every tool script reconfigures its
# stdio to UTF-8 (on Windows the default console encoding garbles
# the Japanese output), and the child processes build.py and
# finish_check.py spawn run with PYTHONUTF8=1 and are decoded as
# UTF-8. The functional pin runs checkup with an ascii stdio,
# which fails with a UnicodeEncodeError without the fix.
if True:
    import subprocess as _sp194, os as _os194
    _tools194 = [p for p in SKILLS.glob("*/scripts/*.py")]
    ok1 = bool(_tools194) and all('reconfigure(encoding="utf-8")' in p.read_text(encoding="utf-8") for p in _tools194)
    _env194 = {**_os194.environ, "PYTHONIOENCODING": "ascii"}
    r = _sp194.run([sys.executable, str(VAL / "checkup.py"), str(EXAMPLE / "specs")], capture_output=True, text=True, encoding="utf-8", env=_env194)
    ok2 = r.returncode == 0 and "# 定期点検レポート" in r.stdout
    _bld194 = (BLD / "build.py").read_text(encoding="utf-8")
    _fin194 = (SKILLS / "tora-author/scripts/finish_check.py").read_text(encoding="utf-8")
    ok3 = _bld194.count('"PYTHONUTF8": "1"') == 3 and _fin194.count('"PYTHONUTF8": "1"') == 1
    check("utf-8 explicit 475: stdio and child processes are UTF-8", ok1 and ok2 and ok3, f"{ok1} {ok2} {ok3}")

# 195. confirmations present the generated material 493: every
# user confirmation about the specifications (the direction
# check after drafting requirements, the approval request, and
# the handback guidance) guides the user to the generated
# generated version (HTML item page or Markdown, #610); the
# YAML source itself and a chat summary
# alone never serve as the confirmation material.
if True:
    ask195 = (SKILLS / "tora-author" / "SKILL.md").read_text(encoding="utf-8")
    sec195 = section(ask195, "### 4. 要件の方向性を確認する")
    ok1 = "生成された要件の項目をユーザーへ案内して、方向性の確認を求める" in sec195 \
        and "YAML 正本そのものや要約だけで済ませない" in sec195
    sec195b = section(ask195, "### 8. 承認を依頼する")
    ok2 = "該当部分を案内して伝える" in sec195b
    cf195 = (SKILLS / "tora-router" / "references" / "change-flows.md").read_text(encoding="utf-8")
    ok3 = "閲覧HTMLの要件項目を基本として案内し" in section(cf195, "## 新規作成") \
        and "閲覧HTMLの要件項目を基本として案内し" in section(cf195, "## 機能追加")
    hb195 = (SKILLS / "tora-router" / "references" / "handback-guide.md").read_text(encoding="utf-8")
    ok4 = "該当部分を案内して示す" in hb195 and "閲覧HTMLの要件項目を基本として案内し" in hb195
    # review M1/P1/P2: change proposals and open-question
    # resolution are confirmation surfaces too, and the poster is
    # auxiliary to the generated-material confirmation.
    cp195 = (SKILLS / "tora-router" / "references" / "change-proposal.md").read_text(encoding="utf-8")
    ok5 = "変更提案のページ" in cp195 and "案内し、要約だけで承認を求めない" in cp195
    roq195 = (SKILLS / "tora-author" / "references" / "resolve-open-questions.md").read_text(encoding="utf-8")
    ok6 = "未決事項の一覧（`_project/open-questions.md`）を案内する" in roq195
    ok7 = "確認そのものは閲覧HTMLの該当項目か生成された Markdown で行う" in sec195
    check("confirmations present the generated material 493", ok1 and ok2 and ok3 and ok4 and ok5 and ok6 and ok7, f"{ok1} {ok2} {ok3} {ok4} {ok5} {ok6} {ok7}")

# 196. all-plain rules warning 496: the writing guide makes the
# author try the five EARS patterns first (plain is the fallback
# for rules that fit none of them, never the default), and
# validate warns, as a judgment warning, when an item's rules
# are all in the plain group. An item carrying any pattern
# group draws no such warning.
if True:
    ws196 = (SKILLS / "tora-author/references/writing-specification.md").read_text(encoding="utf-8")
    ok1 = "まず5つのパターンのどれに当てはまるかを検討する" in ws196 and "全て plain に入れてはいけない" in ws196
    tpl196 = (SKILLS / "tora-author/templates/specification.yaml").read_text(encoding="utf-8")
    ok2 = "まず5パターンへの当てはめを検討し" in tpl196
    c = tmp / "allplain196"; shutil.copytree(EXAMPLE, c, ignore=shutil.ignore_patterns("__pycache__"))
    _sp196 = next((c / "specs/yaml").rglob("SPEC-AUTH-001.yaml"))
    _d196 = _yaml.safe_load(_sp196.read_text(encoding="utf-8"))
    _r196 = dict(_d196["rules"]["event-driven"][0]); _r196["id"] = "R1"
    _d196["rules"] = {"plain": [_r196]}
    _sp196.write_text(_yaml.safe_dump(_d196, allow_unicode=True, sort_keys=False), encoding="utf-8")
    r = run(VAL / "validate.py", c / "specs")
    ok3 = r.returncode == 0 and "WARN (judgment): SPEC-AUTH-001: all rules are in the plain group" in r.stdout
    r = run(VAL / "validate.py", EXAMPLE / "specs")
    ok4 = r.returncode == 0 and "all rules are in the plain group" not in r.stdout
    shutil.rmtree(c, ignore_errors=True)
    check("all-plain rules warning 496", ok1 and ok2 and ok3 and ok4, f"{ok1} {ok2} {ok3} {ok4}")

# 197. redundant body fields hidden 498: level (DES/DDES) and
# layer (DATA/PDATA) duplicate the item id prefix, and the
# summary row duplicates the description section, so the build
# keeps all three out of the generated body. The YAML fields
# themselves stay, and other basic-information rows still
# render.
if True:
    c = tmp / "hide197"; shutil.copytree(EXAMPLE, c, ignore=shutil.ignore_patterns("__pycache__"))
    r = run(BLD / "build.py", c / "specs")
    _md197 = c / "specs/markdown"
    _des197 = next(_md197.rglob("DES-AUTH-001.md")).read_text(encoding="utf-8")
    _ddes197 = next(_md197.rglob("DDES-AUTH-001.md")).read_text(encoding="utf-8")
    _pdata197 = next(_md197.rglob("PDATA-USER-001.md")).read_text(encoding="utf-8")
    _req197 = next(_md197.rglob("REQ-AUTH-001.md")).read_text(encoding="utf-8")
    ok1 = r.returncode == 0 and "| 詳細度 |" not in _des197 and "| 詳細度 |" not in _ddes197
    ok2 = "| 層 |" not in _pdata197
    ok3 = "| 概要 |" not in _req197 and "| 優先度 | 必須 |" in _req197
    shutil.rmtree(c, ignore_errors=True)
    check("redundant body fields hidden 498", ok1 and ok2 and ok3, f"{ok1} {ok2} {ok3}")

# 198. blind derivation of expected results 501: the test-writing
# guide derives expected results and invariants from the spec
# items alone, before looking at the implementation, records
# ambiguity as open questions instead of bending to the code,
# and states the limit (blind to spec errors). The code review
# checks that expected results come from the spec, not copied
# from the implementation's current behaviour.
if True:
    _wt198 = (SKILLS / "tora-author/references/writing-test.md").read_text(encoding="utf-8")
    _cr198 = (SKILLS / "tora-review/references/code-review.md").read_text(encoding="utf-8")
    ok1 = "期待結果と不変条件は、対象の仕様項目と登録簿だけから導く" in _wt198
    ok2 = "実装コードを読んでから期待結果を決めない" in _wt198
    ok3 = "実装に寄せて埋めず、未決事項として記録する" in _wt198
    ok4 = "盲検導出は仕様自体の誤りには無力" in _wt198
    ok5 = "実装の現状を写しただけの期待結果になっていないか" in _cr198
    check("blind derivation of expected results 501", ok1 and ok2 and ok3 and ok4 and ok5,
          f"{ok1} {ok2} {ok3} {ok4} {ok5}")

# 199. state structure checks 503: transitions must stay inside
# the declared states and the initial state must be one of them
# (errors, as broken references); a state unreachable from the
# initial state draws a judgment warning. The pristine example
# stays clean.
if True:
    c = tmp / "state199"; shutil.copytree(EXAMPLE, c, ignore=shutil.ignore_patterns("__pycache__"))
    _stp199 = next((c / "specs/yaml").rglob("STATE-AUTH-001.yaml"))
    _orig199 = _stp199.read_text(encoding="utf-8")
    _d199 = _yaml.safe_load(_orig199)
    _d199["transitions"].append({"from": "通常", "to": "未定義の状態", "trigger": "x"})
    _stp199.write_text(_yaml.safe_dump(_d199, allow_unicode=True, sort_keys=False), encoding="utf-8")
    r = run(VAL / "validate.py", c / "specs")
    ok1 = r.returncode != 0 and r.stdout.count("transition to '未定義の状態' is not in states") == 1
    _d199 = _yaml.safe_load(_orig199)
    _d199["initial_state"] = "存在しない初期状態"
    _stp199.write_text(_yaml.safe_dump(_d199, allow_unicode=True, sort_keys=False), encoding="utf-8")
    r = run(VAL / "validate.py", c / "specs")
    ok2 = r.returncode != 0 and r.stdout.count("initial_state '存在しない初期状態' is not in states") == 1
    _d199 = _yaml.safe_load(_orig199)
    _d199["states"] = list(_d199["states"]) + ["孤立した状態"]
    _stp199.write_text(_yaml.safe_dump(_d199, allow_unicode=True, sort_keys=False), encoding="utf-8")
    r = run(VAL / "validate.py", c / "specs")
    ok3 = r.returncode == 0 and "WARN (judgment): STATE-AUTH-001: state '孤立した状態' is not reachable" in r.stdout
    _d199 = _yaml.safe_load(_orig199)
    _d199["states"] = list(_d199["states"]) + [_d199["states"][0]]
    _stp199.write_text(_yaml.safe_dump(_d199, allow_unicode=True, sort_keys=False), encoding="utf-8")
    r = run(VAL / "validate.py", c / "specs")
    ok4 = r.returncode != 0 and "duplicate state names in states" in r.stdout
    _d199 = _yaml.safe_load(_orig199)
    _d199["transitions"].append({"from": ["通常"], "to": "ロック中", "trigger": "x"})
    _stp199.write_text(_yaml.safe_dump(_d199, allow_unicode=True, sort_keys=False), encoding="utf-8")
    r = run(VAL / "validate.py", c / "specs")
    ok5 = r.returncode != 0 and "Traceback" not in (r.stdout + r.stderr)
    r = run(VAL / "validate.py", EXAMPLE / "specs")
    ok6 = r.returncode == 0 and "is not reachable" not in r.stdout and "is not in states" not in r.stdout
    shutil.rmtree(c, ignore_errors=True)
    check("state structure checks 503", ok1 and ok2 and ok3 and ok4 and ok5 and ok6, f"{ok1} {ok2} {ok3} {ok4} {ok5} {ok6}")

# 200. permission matrix completeness 504: the matrix is a
# decision table over (target, role). Missing cells and
# allow+deny overlap draw judgment warnings; an undeclared
# role, a nonexistent target ID and an effect other than
# allow/deny are errors. The pristine example stays clean.
if True:
    c = tmp / "perm200"; shutil.copytree(EXAMPLE, c, ignore=shutil.ignore_patterns("__pycache__"))
    _pp200 = next((c / "specs/yaml").rglob("PERM-AUTH-001.yaml"))
    _orig200 = _pp200.read_text(encoding="utf-8")
    _d200 = _yaml.safe_load(_orig200)
    _d200["matrix"] = _d200["matrix"][:-1]
    _pp200.write_text(_yaml.safe_dump(_d200, allow_unicode=True, sort_keys=False), encoding="utf-8")
    r = run(VAL / "validate.py", c / "specs")
    ok1 = r.returncode == 0 and "WARN (judgment): PERM-AUTH-001: matrix has no row for target SPEC-AUTH-002 and role 管理者" in r.stdout
    _d200 = _yaml.safe_load(_orig200)
    _d200["matrix"].append({"target": "SPEC-AUTH-001", "role": "一般ユーザー", "effect": "deny"})
    _pp200.write_text(_yaml.safe_dump(_d200, allow_unicode=True, sort_keys=False), encoding="utf-8")
    r = run(VAL / "validate.py", c / "specs")
    ok2 = r.returncode == 0 and "matrix has both allow and deny for target SPEC-AUTH-001 and role 一般ユーザー" in r.stdout
    _d200 = _yaml.safe_load(_orig200)
    _d200["matrix"][0]["role"] = "未定義ロール"
    _pp200.write_text(_yaml.safe_dump(_d200, allow_unicode=True, sort_keys=False), encoding="utf-8")
    r = run(VAL / "validate.py", c / "specs")
    ok3 = r.returncode != 0 and "matrix role '未定義ロール' is not in roles" in r.stdout
    _d200 = _yaml.safe_load(_orig200)
    _d200["matrix"][0]["target"] = "SPEC-AUTH-999"
    _pp200.write_text(_yaml.safe_dump(_d200, allow_unicode=True, sort_keys=False), encoding="utf-8")
    r = run(VAL / "validate.py", c / "specs")
    ok4 = r.returncode != 0 and "matrix target 'SPEC-AUTH-999' not found" in r.stdout
    _d200 = _yaml.safe_load(_orig200)
    _d200["matrix"][0]["effect"] = "maybe"
    _pp200.write_text(_yaml.safe_dump(_d200, allow_unicode=True, sort_keys=False), encoding="utf-8")
    r = run(VAL / "validate.py", c / "specs")
    ok5 = r.returncode != 0 and "matrix effect must be allow or deny" in r.stdout
    _d200 = _yaml.safe_load(_orig200)
    _d200["matrix"][0]["effect"] = ["allow"]
    _pp200.write_text(_yaml.safe_dump(_d200, allow_unicode=True, sort_keys=False), encoding="utf-8")
    r = run(VAL / "validate.py", c / "specs")
    ok6 = r.returncode != 0 and "Traceback" not in (r.stdout + r.stderr)
    _d200 = _yaml.safe_load(_orig200)
    _d200["roles"] = []
    _pp200.write_text(_yaml.safe_dump(_d200, allow_unicode=True, sort_keys=False), encoding="utf-8")
    r = run(VAL / "validate.py", c / "specs")
    ok7 = r.returncode == 0 and "matrix is present but roles is empty or missing" in r.stdout
    _d200 = _yaml.safe_load(_orig200)
    _d200["matrix"].append(dict(_d200["matrix"][0]))
    _pp200.write_text(_yaml.safe_dump(_d200, allow_unicode=True, sort_keys=False), encoding="utf-8")
    r = run(VAL / "validate.py", c / "specs")
    ok8 = r.returncode == 0 and "matrix has duplicate allow rows for target SPEC-AUTH-001 and role 一般ユーザー" in r.stdout
    r = run(VAL / "validate.py", EXAMPLE / "specs")
    ok9 = r.returncode == 0 and "matrix has no row" not in r.stdout and "both allow and deny" not in r.stdout
    shutil.rmtree(c, ignore_errors=True)
    check("permission matrix completeness 504", ok1 and ok2 and ok3 and ok4 and ok5 and ok6 and ok7 and ok8 and ok9,
          f"{ok1} {ok2} {ok3} {ok4} {ok5} {ok6} {ok7} {ok8} {ok9}")

# 201. parallel proposal conflicts 502: proposal_conflicts.py
# lists overlaps between active (proposed/approved) change
# proposals — the same item changed by both, or changed by one
# and declared unchanged in the other. Applied proposals are
# history and disjoint proposals pass.
if True:
    c = tmp / "conflict201"; shutil.copytree(EXAMPLE, c, ignore=shutil.ignore_patterns("__pycache__"))
    (c / "specs/yaml/_plans").mkdir(parents=True, exist_ok=True)
    def _prop201(name, status, changes, unchanged=""):
        return (f"change:\n  name: {name}\n  title: {name}\n  status: {status}\n"
                "  created: 2026-12-11\n  reason: |\n    テスト用の提案。\n"
                "  approved_by: null\n  approved_at: null\n"
                f"changes:\n{changes}{unchanged}")
    _ch201 = "  - item: SPEC-AUTH-001\n    kind: modify\n    summary: |\n      変える。\n"
    _plans201 = c / "specs/yaml/_plans"
    (_plans201 / "alpha.change.yaml").write_text(_prop201("alpha", "proposed", _ch201), encoding="utf-8")
    (_plans201 / "beta.change.yaml").write_text(_prop201("beta", "approved", _ch201), encoding="utf-8")
    r = run(VAL / "proposal_conflicts.py", c / "specs")
    ok1 = r.returncode == 1 and "CONFLICT: SPEC-AUTH-001: changed by both alpha and beta" in r.stdout
    (_plans201 / "beta.change.yaml").write_text(
        _prop201("beta", "proposed",
                 "  - item: SPEC-AUTH-002\n    kind: modify\n    summary: |\n      変える。\n",
                 "unchanged:\n  - item: SPEC-AUTH-001\n    criterion: ログインの振る舞いは保つ\n"),
        encoding="utf-8")
    r = run(VAL / "proposal_conflicts.py", c / "specs")
    ok2 = r.returncode == 1 and "CONFLICT: SPEC-AUTH-001: changed by alpha but declared unchanged in beta" in r.stdout
    (_plans201 / "beta.change.yaml").write_text(_prop201("beta", "applied", _ch201), encoding="utf-8")
    r = run(VAL / "proposal_conflicts.py", c / "specs")
    ok3 = r.returncode == 0 and "active proposals: 1" in r.stdout and "conflicts: 0" in r.stdout
    (_plans201 / "beta.change.yaml").write_text(_prop201("beta", "propose", _ch201), encoding="utf-8")
    r = run(VAL / "proposal_conflicts.py", c / "specs")
    ok4 = r.returncode == 1 and "unknown status 'propose'" in r.stdout
    (_plans201 / "beta.change.yaml").write_text(
        _prop201("beta", "proposed", _ch201,
                 "unchanged:\n  - item: SPEC-AUTH-001\n    criterion: ログインの振る舞いは保つ\n"),
        encoding="utf-8")
    r = run(VAL / "proposal_conflicts.py", c / "specs")
    ok5 = r.returncode == 1 and "changed and declared unchanged in the same proposal beta" in r.stdout
    (_plans201 / "beta.change.yaml").write_text(
        _prop201("beta", "proposed", "").replace("changes:\n", "changes:\n  item: SPEC-AUTH-001\n"),
        encoding="utf-8")
    r = run(VAL / "proposal_conflicts.py", c / "specs")
    ok6 = r.returncode == 1 and "changes is not a list" in r.stdout
    r = run(VAL / "proposal_conflicts.py", EXAMPLE / "specs")
    ok7 = r.returncode == 0 and "conflicts: 0" in r.stdout
    shutil.rmtree(c, ignore_errors=True)
    check("parallel proposal conflicts 502", ok1 and ok2 and ok3 and ok4 and ok5 and ok6 and ok7,
          f"{ok1} {ok2} {ok3} {ok4} {ok5} {ok6} {ok7}")

# 202. converge and drift classification 500: semantic-check.md
# defines the drift vocabulary (aligned / extending / modifying /
# contradicting) with mandatory evidence citation, the item-level
# 充足/未達/逸脱 summary, extending returned to a human decision
# queue, and undecidable cases split out as 要判断 with
# mechanical evidence. tora-implement SKILL.md mirrors it.
if True:
    sc202 = (SKILLS / "tora-implement/references/semantic-check.md").read_text(encoding="utf-8")
    ok1 = all(w in sc202 for w in ("仕様外の拡張（extending）", "仕様の変更（modifying）", "仕様への矛盾（contradicting）", "- 一致:"))
    ok2 = "項目ID × 充足／未達／逸脱" in sc202 and "引用を必須" in sc202
    ok3 = "人間が決めるキュー" in sc202 and "未決事項（open_questions）か変更提案" in sc202
    ok4 = "要判断" in sc202 and "機械証拠" in sc202
    si202 = (SKILLS / "tora-implement/SKILL.md").read_text(encoding="utf-8")
    ok5 = "ドリフト分類" in si202 and "仕様外の拡張" in si202
    check("converge and drift classification 500", ok1 and ok2 and ok3 and ok4 and ok5,
          f"{ok1} {ok2} {ok3} {ok4} {ok5}")

# 203. hearing summary gate 510: after hearing, the results are
# presented and confirmed before any item is created. The summary
# covers decided matters, matters decided by delegation
# (おまかせ), undecided/short matters, and requests not raised
# to requirements. Skipped hearing and source-based creation
# skip the gate too.
if True:
    as203 = (SKILLS / "tora-author/SKILL.md").read_text(encoding="utf-8")
    ok1 = "ヒアリング結果をまとめてユーザーへ提示し、確認を得る" in as203 and "確認が取れるまで、項目は作らない" in as203
    hr203 = (SKILLS / "tora-author/references/hearing.md").read_text(encoding="utf-8")
    ok2 = all(w in hr203 for w in ("## ヒアリング結果の提示", "決まったこと", "「おまかせ」で決めたこと", "未決定・不足", "要件に上げない要望"))
    ok3 = "ヒアリングを省略した場合と、既存の文書やコードから項目を起こす場合は、この提示も省略する" in as203
    cf203 = (SKILLS / "tora-router/references/change-flows.md").read_text(encoding="utf-8")
    ok4 = cf203.count("結果を提示して確認を得て") == 2
    check("hearing summary gate 510", ok1 and ok2 and ok3 and ok4, f"{ok1} {ok2} {ok3} {ok4}")

# 204. static HTML view 512: build_html.py renders the YAML
# source as one self-contained HTML file: project overview and
# type-grouped item cards on top, project-common pages, item
# pages with collapsed basic information above the description,
# diagrams drawn as inline SVG, and images embedded inline
# (no data: URIs for SVG, which embedded browsers may block).
if True:
    c = tmp / "html204"; shutil.copytree(EXAMPLE, c, ignore=shutil.ignore_patterns("__pycache__"))
    r = run(BLD / "build_html.py", c / "specs")
    html204 = (c / "specs/html/index.html").read_text(encoding="utf-8") if (c / "specs/html/index.html").is_file() else ""
    ok1 = r.returncode == 0 and "HTML: 29 items" in r.stdout and "サンプル認証システム" in html204
    ok2 = "プロジェクト共通" in html204 and "用語集" in html204 and "デザイントークン" in html204
    ok3 = "基本情報" in html204 and "<details>" in html204 and "diagramFor" in html204 and 0 <= html204.find("基本情報</summary>") < html204.find("図</h3>")
    ok4 = "<svg" in html204 and "data:image" not in html204
    bs204 = (SKILLS / "tora-build/SKILL.md").read_text(encoding="utf-8")
    ok5 = "build_html.py" in bs204 and "specs/html/index.html" in bs204
    shutil.rmtree(c, ignore_errors=True)
    check("static HTML view 512", ok1 and ok2 and ok3 and ok4 and ok5, f"{ok1} {ok2} {ok3} {ok4} {ok5}")

# 205. HTML auto-build 514: build.py regenerates the browsing
# HTML after a successful Markdown build so it never goes stale;
# --no-html skips it, a missing build_html.py skips with a note,
# and an HTML failure exits 1 after the Markdown swap.
if True:
    c = tmp / "html205"; shutil.copytree(EXAMPLE, c, ignore=shutil.ignore_patterns("__pycache__"))
    r = run(BLD / "build.py", c / "specs")
    ok1 = r.returncode == 0 and (c / "specs/html/index.html").is_file() and "HTML: 29 items" in r.stdout
    shutil.rmtree(c / "specs/html")
    r = run(BLD / "build.py", "--no-html", c / "specs")
    ok2 = r.returncode == 0 and not (c / "specs/html/index.html").exists() and "HTML VIEW: SKIPPED by --no-html" in r.stdout
    (c / "specs/yaml/tools/build_html.py").write_text("import sys; print('boom', file=sys.stderr); sys.exit(1)\n", encoding="utf-8")
    shutil.rmtree(c / "specs/markdown")
    r = run(BLD / "build.py", c / "specs")
    ok3 = r.returncode == 1 and "Markdown output was updated, but the browsing HTML could not be regenerated" in r.stdout \
        and "boom" in r.stderr and (c / "specs/markdown/index.md").is_file()
    (c / "specs/yaml/tools/build_html.py").unlink()
    iso = tmp / "iso205"; iso.mkdir()
    shutil.copy(BLD / "build.py", iso / "build.py")
    r = run(iso / "build.py", c / "specs", "--no-validate")
    ok4 = r.returncode == 0 and "HTML VIEW: SKIPPED (build_html.py not found)" in r.stdout
    bs205 = (SKILLS / "tora-build/SKILL.md").read_text(encoding="utf-8")
    ok5 = "自動で再生成される" in bs205 and "--no-html" in bs205
    shutil.copy(BLD / "build_html.py", c / "specs/yaml/tools/build_html.py")
    (c / "specs/yaml/_project/project.yaml").unlink()
    r = run(BLD / "build.py", c / "specs", "--no-validate")
    ok6 = r.returncode == 0 and (c / "specs/html/index.html").is_file()
    shutil.copy(EXAMPLE / "specs/yaml/_project/project.yaml", c / "specs/yaml/_project/project.yaml")
    (c / "specs/yaml/tools/build_html.py").write_text("import sys; print('boom', file=sys.stderr); sys.exit(1)\n", encoding="utf-8")
    r = run(SKILLS / "tora-author/scripts/finish_check.py", c / "specs")
    ok7 = r.returncode == 1 and "AUTHOR CHECK: NG" in r.stdout and "boom" in r.stderr
    shutil.rmtree(c, ignore_errors=True); shutil.rmtree(iso, ignore_errors=True)
    check("HTML auto-build 514", ok1 and ok2 and ok3 and ok4 and ok5 and ok6 and ok7, f"{ok1} {ok2} {ok3} {ok4} {ok5} {ok6} {ok7}")

# 206. converge separate agent 516: the semantic-check verdict
# is delegated to an agent other than the implementer, with the
# implementer's self-evaluation withheld; self-judging is only a
# fallback and must be declared in the report.
if True:
    sc206 = (SKILLS / "tora-implement/references/semantic-check.md").read_text(encoding="utf-8")
    ok1 = "判定は、実装したエージェントとは別のエージェントが行う" in sc206 and "自己採点" in sc206
    ok2 = "実装した側の自己評価と、判定の結論と、実装時の判断過程は渡さない" in sc206
    ok3 = "自己判定である旨をレポートと報告に明記する" in sc206 and "判定そのものを省略してはいけない" in sc206
    is206 = (SKILLS / "tora-implement/SKILL.md").read_text(encoding="utf-8")
    ok4 = "判定は、実装したエージェントとは別のエージェントへ委ねる" in is206
    rf206 = (SKILLS / "tora-implement/references/report-format.md").read_text(encoding="utf-8")
    ok5 = "自己判定の場合はその旨を明記する" in rf206
    ok6 = "材料は実装した側がそろえて渡す" in sc206 and "レポートは判定エージェントが書く" in sc206 \
        and "evidence_check はレポート作成後に判定エージェントが実行し" in sc206 \
        and "再チェック（収束ループと、コードレビュー修正後の再実行を含む）も、実装した側とは別のエージェントが行う" in sc206
    rv206 = (SKILLS / "tora-review/SKILL.md").read_text(encoding="utf-8")
    ok7 = "判定エージェントの所見であっても、コードレビューの独立性を保つため、材料に含めない" in rv206
    ip206 = (SKILLS / "tora-implement/templates/implement-spec.prompt.md").read_text(encoding="utf-8")
    ok8 = "判定は実装した側とは別のエージェントへ委ね、自己判定の場合はその旨を明記する" in ip206 \
        and "判定は別エージェント" in rf206 and "判定主体（別エージェント／自己判定）" in sc206
    check("converge separate agent 516", ok1 and ok2 and ok3 and ok4 and ok5 and ok6 and ok7 and ok8, f"{ok1} {ok2} {ok3} {ok4} {ok5} {ok6} {ok7} {ok8}")

# 207. blind derivation separate agent 517: when implementation
# already exists, expected results are derived by an agent that
# has not seen the implementation; self-derivation is only a
# fallback and must be declared.
if True:
    wt207 = (SKILLS / "tora-author/references/writing-test.md").read_text(encoding="utf-8")
    ok1 = "導出を実装を見ていない別のエージェントへ委ねる" in wt207 and "実装を見ようがない状態を物理的に作る" in wt207
    ok2 = "実装コードとテストコードと、実装した側の説明は渡さない" in wt207
    ok3 = "期待結果を実装に合わせて書き換えずに" in wt207 and "期待結果ではなく実装側の問題として扱う" in wt207
    ok4 = "自己導出である旨を報告に明記する" in wt207 and "導出主体（別エージェント／自己導出／TEST確定済み）は報告に明記する" in wt207
    is207 = (SKILLS / "tora-implement/SKILL.md").read_text(encoding="utf-8")
    ok5 = "導出を実装を見ていない別のエージェントへ委ねる" in is207 \
        and "テストコードを書く段階で期待結果を決める場合" in is207 \
        and "導出済みとしてそのまま使う" in is207
    ok6 = "導出エージェントへ渡すのは、対象の仕様項目と登録簿と受け入れ条件" in wt207 \
        and "承認済みのTESTで書き換えが必要な場合は、直接書き換えず、変更提案" in wt207 \
        and "仕様自体の誤りや曖昧さが疑われる場合は、実装を仕様へ寄せず、tora-author へ差し戻す" in wt207
    rf207 = (SKILLS / "tora-implement/references/report-format.md").read_text(encoding="utf-8")
    cr207 = (SKILLS / "tora-review/references/code-review.md").read_text(encoding="utf-8")
    ok7 = "テストの期待結果の導出主体（別エージェント／自己導出／TEST確定済み）" in rf207 \
        and "テスト期待結果の導出: 別エージェント" in rf207 \
        and "期待結果の導出主体が報告に明記されているか" in cr207
    check("blind derivation separate agent 517", ok1 and ok2 and ok3 and ok4 and ok5 and ok6 and ok7, f"{ok1} {ok2} {ok3} {ok4} {ok5} {ok6} {ok7}")

# 208. edge case catalog 521: a fixed viewpoint list for edge
# cases lives in writing-test.md and is referenced from the
# spec-review sufficiency lens and the TEST checklist.
if True:
    wt208 = (SKILLS / "tora-author/references/writing-test.md").read_text(encoding="utf-8")
    ok1 = "## エッジケースの観点" in wt208 and "未入力・空（null、空文字、空の集合、未設定）" in wt208
    ok2 = all(v in wt208 for v in ("境界の前後", "極端な値", "文字種と形式", "重複と順序", "状態の端",
                                    "同時実行と競合", "外部依存の失敗", "権限の端", "時間の端", "量の端"))
    ok3 = "全観点を全項目に一律に当てるのではなく" in wt208 \
        and "該当する観点で仕様に決まりが無い場合は、ケースを勝手に決めず、未決事項として記録する" in wt208
    sr208 = (SKILLS / "tora-review/references/spec-review.md").read_text(encoding="utf-8")
    cl208 = (SKILLS / "tora-review/references/checklists.md").read_text(encoding="utf-8")
    cl208b = (SKILLS / "tora-author/references/clarify.md").read_text(encoding="utf-8")
    qr208 = (SKILLS / "tora-author/references/quality-review.md").read_text(encoding="utf-8")
    ok4 = "エッジケースは、tora-author の `references/writing-test.md` の観点" in sr208 \
        and "エッジケースは `references/writing-test.md` の観点のうち該当するものを当てる" in cl208b \
        and "エッジケースは `references/writing-test.md` の観点のうち該当するものを当てる" in qr208
    ok5 = "エッジケースの観点（tora-author の `references/writing-test.md`）のうち該当するものが当てられているか" in cl208
    check("edge case catalog 521", ok1 and ok2 and ok3 and ok4 and ok5, f"{ok1} {ok2} {ok3} {ok4} {ok5}")

# 209. purity boundary lens 522: DES guide carries an optional
# lens separating the deterministic core from the effectful
# shell; not mandatory, no new fields.
if True:
    wd209 = (SKILLS / "tora-author/references/writing-design.md").read_text(encoding="utf-8")
    ok1 = "## 副作用の境界（任意のレンズ）" in wd209 and "全プロジェクトへの必須ではない" in wd209
    ok2 = "決定的な中核（入力から出力を決める計算・判定・状態遷移）と、副作用の殻" in wd209
    ok3 = "新しい欄は増やさず、既存の構成・レイヤ・責務の記述で表す" in wd209
    ok4 = "形式検証まで行うかどうかは、重要度に応じて別途判断する" in wd209
    cl209 = (SKILLS / "tora-review/references/checklists.md").read_text(encoding="utf-8")
    ok5 = "任意のレンズであり、引かない判断自体は指摘しない" in cl209
    check("purity boundary lens 522", ok1 and ok2 and ok3 and ok4 and ok5, f"{ok1} {ok2} {ok3} {ok4} {ok5}")

# 210. red gate starter policy 520: POL-0006 ships as a starter
# policy (opt-in per project), listed in project-init guidance.
if True:
    pol210 = SKILLS / "tora-project-init/assets/starter-policies/POL-0006.yaml"
    ok1 = pol210.is_file()
    t210 = pol210.read_text(encoding="utf-8") if ok1 else ""
    ok2 = "title: テストのRed確認" in t210 and "tags: [starter]" in t210
    ok3 = "新規テストは、実装を書く前に実行し、失敗すること（Red）を確認してから実装に入る" in t210 \
        and "実装が無いのに通ってしまうテストは、そのまま進めず" in t210
    pi210 = (SKILLS / "tora-project-init/SKILL.md").read_text(encoding="utf-8")
    ok4 = "基本方針6件（POL-0001からPOL-0006" in pi210 and "- POL-0006 テストのRed確認" in pi210 \
        and "まず、6件の一覧を示す" in pi210 and "基本方針のひな形が6件あります" in pi210 \
        and "既存テストへのケース追加では、追加したケースが現行実装で失敗することを確認する" in t210 \
        and "テストの性質上、実装前に失敗させられないもの" in t210
    init210 = (SKILLS / "tora-project-init/scripts/init.py").read_text(encoding="utf-8")
    ok5 = "POL-0001..0006" in init210
    check("red gate starter policy 520", ok1 and ok2 and ok3 and ok4 and ok5, f"{ok1} {ok2} {ok3} {ok4} {ok5}")

# 211. security threat viewpoints 524: STRIDE-lite list in
# context-viewpoints.md, referenced from clarify and the PERM
# checklist; applied only to relevant items.
if True:
    cv211 = (SKILLS / "tora-author/references/context-viewpoints.md").read_text(encoding="utf-8")
    ok1 = "## セキュリティ（共通）" in cv211 and "全項目への一律適用はしない" in cv211
    ok2 = all(v in cv211 for v in ("なりすまし", "改ざん", "否認", "情報漏洩", "サービス妨害", "権限昇格",
                                    "セッションやトークンの期限・失効・再発行", "ログやエラー応答への混入",
                                    "大量・高頻度の入力や重い処理に対する上限", "直接ID指定やパラメータ改変"))
    ok3 = "該当する観点で仕様に決まりが無い場合は、勝手に決めず、未決事項として記録する" in cv211
    cl211 = (SKILLS / "tora-author/references/clarify.md").read_text(encoding="utf-8")
    ok4 = "脅威の観点（`references/context-viewpoints.md` のセキュリティ節）のうち該当するものが当てられているか" in cl211
    ck211 = (SKILLS / "tora-review/references/checklists.md").read_text(encoding="utf-8")
    sr211 = (SKILLS / "tora-review/references/spec-review.md").read_text(encoding="utf-8")
    ok5 = "脅威の観点（tora-author の `references/context-viewpoints.md` のセキュリティ節）のうち該当するものが当てられているか" in ck211 \
        and "脅威の観点（tora-author の `references/context-viewpoints.md` のセキュリティ節）のうち該当するものが当てられているか" in sr211
    check("security threat viewpoints 524", ok1 and ok2 and ok3 and ok4 and ok5, f"{ok1} {ok2} {ok3} {ok4} {ok5}")

# 212. failure and recovery viewpoints 525: list in
# context-viewpoints.md, referenced from clarify and the
# spec-review sufficiency lens; edge cases stay in writing-test.
if True:
    cv212 = (SKILLS / "tora-author/references/context-viewpoints.md").read_text(encoding="utf-8")
    ok1 = "## 失敗と復旧（共通）" in cv212 and "全項目への一律適用はしない" in cv212
    ok2 = all(v in cv212 for v in ("部分的成功", "結果不明", "再実行と冪等性", "リトライの嵐", "毒メッセージ",
                                    "依存先の劣化", "時計のずれ", "復旧",
                                    "止めずに隔離して後続を進める", "切り離して縮退運転する条件",
                                    "復旧にかかる時間の目安", "置き場所は種別ごとのガイド"))
    ok3 = "入力の端はエッジケースの観点（`references/writing-test.md`）で扱い" in cv212
    cl212 = (SKILLS / "tora-author/references/clarify.md").read_text(encoding="utf-8")
    sr212 = (SKILLS / "tora-review/references/spec-review.md").read_text(encoding="utf-8")
    ok4 = "失敗と復旧の観点（`references/context-viewpoints.md` の失敗と復旧節）のうち該当するものが当てられているか" in cl212
    ok5 = "失敗と復旧の観点（tora-author の `references/context-viewpoints.md` の失敗と復旧節）のうち該当するものが当てられているか" in sr212
    check("failure recovery viewpoints 525", ok1 and ok2 and ok3 and ok4 and ok5, f"{ok1} {ok2} {ok3} {ok4} {ok5}")

# 213. Open questions and pending confirmations render as GitHub
# alerts in generated Markdown (issue #533): a coloured box where
# supported, a plain blockquote elsewhere.
if True:
    _b213 = (SKILLS / "tora-build" / "scripts" / "build.py").read_text(encoding="utf-8")
    ok213 = ('_alert("WARNING"' in _b213 and '_alert("IMPORTANT"' in _b213
             and "> [!{kind}]" in _b213
             and "決まっていない事項です。解決するまでこの項目は下書きのままになります。" in _b213
             and "仕様では決まっていますが、実環境でしか確認できない事項です。" in _b213)
    results.append(("213 alerts for open questions and pending confirmations", ok213, ""))

# 214. Print stylesheet for the viewing HTML (issue #532):
# navigation hidden, table headers repeated, headings kept with
# their body.
if True:
    _h214 = (SKILLS / "tora-build" / "scripts" / "build_html.py").read_text(encoding="utf-8")
    ok214 = all(x in _h214 for x in ("@media print", "@page", "display:table-header-group",
                                     "break-after:avoid", "header, nav, #menu-toggle", "<thead><tr>", "beforeprint"))
    results.append(("214 print stylesheet", ok214, ""))

# 215. Dark mode for the viewing HTML (issue #531): system
# preference plus a manual toggle, diagrams included.
if True:
    _h215 = (SKILLS / "tora-build" / "scripts" / "build_html.py").read_text(encoding="utf-8")
    ok215 = (all(x in _h215 for x in ("prefers-color-scheme:dark", 'data-theme="dark"',
                                     "theme-toggle", "tora-theme", 'fill="var(--ink)"',
                                     ':root[data-theme="dark"], :root:not([data-theme="light"]) { --bg:#fff'))
             and "color:var(--navy)" not in _h215)
    results.append(("215 dark mode", ok215, ""))

# 216. Traceability matrix page in the viewing HTML (issue
# #530): requirements with transitive downstream SPEC/TEST,
# coverage state and a gap-only filter.
if True:
    _h216 = (SKILLS / "tora-build" / "scripts" / "build_html.py").read_text(encoding="utf-8")
    ok216 = all(x in _h216 for x in ("function matrixPage()", "downstreamClosure",
                                     "gap-only", "承認済みあり", "下書きのみ",
                                     "廃止済みのみ", "TEST未接続", "#_matrix"))
    results.append(("216 traceability matrix", ok216, ""))

# 217. The viewing HTML menu can be hidden on wide screens too
# (issue #539), with the choice kept across reloads.
if True:
    _h217 = (SKILLS / "tora-build" / "scripts" / "build_html.py").read_text(encoding="utf-8")
    ok217 = all(x in _h217 for x in ("nav.closed { display:none; }", "tora-menu",
                                     'matchMedia("(max-width:760px)")'))
    results.append(("217 hideable menu", ok217, ""))

# 218. Traceability matrix counts only tests directly under a
# specification, with other downstream as expandable counts
# (issue #541).
if True:
    _h218 = (SKILLS / "tora-build" / "scripts" / "build_html.py").read_text(encoding="utf-8")
    ok218 = all(x in _h218 for x in ('["SPEC", "SCR", "FLOW"]', "その他の下流",
                                     "その直接の下流にあるテスト仕様"))
    results.append(("218 matrix spec-direct tests", ok218, ""))

# 219. Connection graph page with ancestor/descendant highlight
# (issue #543).
if True:
    _h219 = (SKILLS / "tora-build" / "scripts" / "build_html.py").read_text(encoding="utf-8")
    ok219 = all(x in _h219 for x in ("繋がり図", "すべての要件", "graphFocus",
                                     "直系の先祖"))
    results.append(("219 connection graph", ok219, ""))

# 220. Connection graph nodes are colored by layer with a legend
# (issue #545).
if True:
    _h220 = (SKILLS / "tora-build" / "scripts" / "build_html.py").read_text(encoding="utf-8")
    ok220 = all(x in _h220 for x in ("--g0:", "--g5-bg:", "仕様まわり",
                                     "var(--g${g}-bg)"))
    results.append(("220 graph colors", ok220, ""))

# 221. Confirmation digest page in the viewing HTML (issue
# #547): pending approvals (draft/review) and open questions
# gathered on one mechanically assembled page, linked from the
# project-common menu with counts, and an explicit empty state.
# The author approval step and the handback guide present the
# digest as the entry point, with delegated (おまかせ) points
# stated in the report because they are not in the source.
if True:
    _h221 = (SKILLS / "tora-build" / "scripts" / "build_html.py").read_text(encoding="utf-8")
    ok1 = all(x in _h221 for x in ("function digestPage()", "function digestData()",
                                     "#_digest", "確認ダイジェスト（承認待ち",
                                     "まずここだけ", "決まったこと", "おまかせで決めたこと",
                                     "承認対象と影響範囲", "承認するとどうなるか",
                                     "承認待ちの項目も未決事項も、承認後に変わった項目もありません",
                                     "承認後に変わった項目",
                                     "承認依頼の報告側で示されます",
                                     "カバーの欠け", "要再確認の印（suspect）が付いています"))
    c = tmp / "digest221"; shutil.copytree(EXAMPLE, c, ignore=shutil.ignore_patterns("__pycache__"))
    _req221 = c / "specs/yaml/requirements/auth/REQ-AUTH-002.yaml"
    _t221 = _req221.read_text(encoding="utf-8").replace("status: approved", "status: review")
    _req221.write_text(_t221, encoding="utf-8")
    _spec221 = c / "specs/yaml/specifications/common/auth/SPEC-AUTH-002.yaml"
    _t221 = _spec221.read_text(encoding="utf-8").replace("status: approved", "status: draft")
    _t221 += "open_questions:\n  - ロック中の通知方法はメール通知か画面表示のみか。推奨は画面表示のみ。\n"
    _spec221.write_text(_t221, encoding="utf-8")
    r = run(BLD / "build_html.py", c / "specs")
    html221 = (c / "specs/html/index.html").read_text(encoding="utf-8") if (c / "specs/html/index.html").is_file() else ""
    ok2 = (r.returncode == 0 and '"status": "review"' in html221
           and "ロック中の通知方法はメール通知か画面表示のみか" in html221
           and "function digestPage()" in html221)
    shutil.rmtree(c, ignore_errors=True)
    as221 = (SKILLS / "tora-author/SKILL.md").read_text(encoding="utf-8")
    hg221 = (SKILLS / "tora-router/references/handback-guide.md").read_text(encoding="utf-8")
    ok3 = ("確認ダイジェスト（`specs/html/index.html#_digest`）を入口として案内" in as221
           and "確認ダイジェスト（`specs/html/index.html#_digest`）を入口として案内" in hg221
           and "確認ポイントとして明示" in as221 and "確認ポイントとして明示" in hg221)
    bs221 = (SKILLS / "tora-build/SKILL.md").read_text(encoding="utf-8")
    ok4 = "確認ダイジェスト（`#_digest`）" in bs221
    check("confirmation digest 547", ok1 and ok2 and ok3 and ok4, f"{ok1} {ok2} {ok3} {ok4}")

# 222. Mobile layout of the viewing HTML (issue #549): the
# nested-dict grid (.kv) collapses to one column on narrow
# screens so an interface request table is not crushed into
# the right column, and value tables sit in a horizontally
# scrollable wrapper so wide tables (physical-data columns,
# traceability) scroll instead of overflowing. Print removes
# the scroll clipping. Common English field labels that show
# in the sample (content_type, required, ...) are Japanese.
if True:
    _h222 = (SKILLS / "tora-build" / "scripts" / "build_html.py").read_text(encoding="utf-8")
    ok1 = all(x in _h222 for x in (".table-wrap { overflow-x:auto; }",
                                     ".kv{grid-template-columns:1fr; gap:2px 0}",
                                     ".table-wrap { overflow-x:visible; }",
                                     '<div class="table-wrap"><table',
                                     'content_type:"コンテンツタイプ"',
                                     'required:"必須"', 'physical_type:"物理型"',
                                     'lifecycle:"ライフサイクル"'))
    c = tmp / "mobile222"; shutil.copytree(EXAMPLE, c, ignore=shutil.ignore_patterns("__pycache__"))
    r = run(BLD / "build_html.py", c / "specs")
    html222 = (c / "specs/html/index.html").read_text(encoding="utf-8") if (c / "specs/html/index.html").is_file() else ""
    ok2 = (r.returncode == 0 and ".kv{grid-template-columns:1fr" in html222
           and "table-wrap" in html222)
    shutil.rmtree(c, ignore_errors=True)
    check("mobile layout 549", ok1 and ok2, f"{ok1} {ok2}")

# 223. suspect suggest (issue #555): a flag whose upstream change,
# committed on the flag date, touched prose fields only is reported
# as a clearing candidate with the reason; a structural change, and
# a flag followed by a later upstream change, stay for
# re-confirmation. suggest never edits files.
if True:
    c = tmp / "suggest223"; shutil.copytree(EXAMPLE, c, ignore=shutil.ignore_patterns("__pycache__"))
    def _git223(*args, date=None):
        env = dict(os.environ)
        if date:
            env["GIT_AUTHOR_DATE"] = env["GIT_COMMITTER_DATE"] = f"{date}T10:00:00+09:00"
        return subprocess.run(["git", "-C", str(c), *args], capture_output=True, text=True, env=env)
    _git223("init", "-q"); _git223("config", "user.email", "t@example.com"); _git223("config", "user.name", "t")
    _git223("add", "-A"); _git223("commit", "-qm", "base", date="2026-12-01")
    spec223 = next((c / "specs/yaml").rglob("SPEC-AUTH-001.yaml"))
    s223 = spec223.read_text(encoding="utf-8")
    s223 = s223.replace("メールアドレスとパスワードを受け取り、認証結果を返す。",
                        "メールアドレスとパスワードを受け取り、認証の結果を返す。")
    s223 = s223.replace("version: 1.1", "version: 1.2").replace("updated: 2026-11-21", "updated: 2026-12-02")
    spec223.write_text(s223, encoding="utf-8")
    run(VAL / "suspect.py", c / "specs", "mark", "SPEC-AUTH-001", "--date", "2026-12-02", "--via", "prose-change")
    _git223("add", "-A"); _git223("commit", "-qm", "prose", date="2026-12-02")
    r = run(VAL / "suspect.py", c / "specs", "suggest")
    ok1 = (r.returncode == 0
           and "candidate: SCR-AUTH-001 (flagged for SPEC-AUTH-001): 上流ファイルの変更は文言のみ（description, updated, version" in r.stdout
           and "clear SCR-AUTH-001 --from SPEC-AUTH-001" in r.stdout
           and "keep: TEST-AUTH-001" in r.stdout)
    scr223 = next((c / "specs/yaml").rglob("SCR-AUTH-001.yaml")).read_text(encoding="utf-8")
    ok2 = "suspect:" in scr223  # suggest does not clear anything
    # an uncommitted upstream change blocks the candidate judgement
    _s223d = spec223.read_text(encoding="utf-8").replace(
        "ログインに失敗したとき、失敗回数が1増えていること",
        "ログインに失敗したとき、失敗回数が2増えていること")
    spec223.write_text(_s223d, encoding="utf-8")
    r = run(VAL / "suspect.py", c / "specs", "suggest")
    ok2 = ok2 and "keep: SCR-AUTH-001" in r.stdout and "未コミットの変更" in r.stdout
    _git223("checkout", "--", ".")
    run(VAL / "suspect.py", c / "specs", "clear", "SCR-AUTH-001")
    s223 = spec223.read_text(encoding="utf-8")
    s223 = s223.replace("ログインに失敗したとき、失敗回数が1増えていること",
                        "ログインに失敗したとき、失敗回数が2増えていること")
    s223 = s223.replace("version: 1.2", "version: 1.3").replace("updated: 2026-12-02", "updated: 2026-12-03")
    spec223.write_text(s223, encoding="utf-8")
    run(VAL / "suspect.py", c / "specs", "mark", "SPEC-AUTH-001", "--date", "2026-12-03", "--via", "structural")
    _git223("add", "-A"); _git223("commit", "-qm", "structural", date="2026-12-03")
    r = run(VAL / "suspect.py", c / "specs", "suggest")
    ok3 = (r.returncode == 0
           and "keep: SCR-AUTH-001 (flagged for SPEC-AUTH-001): 上流の構造欄が変わっている（postconditions）" in r.stdout
           and "candidate:" not in r.stdout)
    # a structural change merged in on the flag date must stay keep:
    # the baseline version must not come from the side branch
    c2 = tmp / "suggest223b"; shutil.copytree(EXAMPLE, c2, ignore=shutil.ignore_patterns("__pycache__"))
    def _git223b(*args, date=None):
        env = dict(os.environ)
        if date:
            env["GIT_AUTHOR_DATE"] = env["GIT_COMMITTER_DATE"] = f"{date}T10:00:00+09:00"
        return subprocess.run(["git", "-C", str(c2), *args], capture_output=True, text=True, env=env)
    _git223b("init", "-q"); _git223b("config", "user.email", "t@example.com"); _git223b("config", "user.name", "t")
    _git223b("add", "-A"); _git223b("commit", "-qm", "base", date="2026-12-01")
    _main223 = _git223b("branch", "--show-current").stdout.strip()
    spec223b = next((c2 / "specs/yaml").rglob("SPEC-AUTH-001.yaml"))
    _git223b("switch", "-qc", "feature")
    _sb = spec223b.read_text(encoding="utf-8").replace(
        "ログインに失敗したとき、失敗回数が1増えていること",
        "ログインに失敗したとき、失敗回数が2増えていること")
    spec223b.write_text(_sb, encoding="utf-8")
    _git223b("add", "-A"); _git223b("commit", "-qm", "structural", date="2026-12-02")
    _git223b("switch", "-q", _main223)
    _sb = spec223b.read_text(encoding="utf-8").replace(
        "メールアドレスとパスワードを受け取り、認証結果を返す。",
        "メールアドレスとパスワードを受け取り、認証の結果を返す。")
    spec223b.write_text(_sb, encoding="utf-8")
    run(VAL / "suspect.py", c2 / "specs", "mark", "SPEC-AUTH-001", "--date", "2026-12-03", "--via", "prose-change")
    _git223b("add", "-A"); _git223b("commit", "-qm", "prose", date="2026-12-03")
    _git223b("merge", "-q", "--no-edit", "feature", date="2026-12-03")
    r = run(VAL / "suspect.py", c2 / "specs", "suggest")
    ok5 = "keep: SCR-AUTH-001" in r.stdout and "candidate: SCR-AUTH-001" not in r.stdout
    shutil.rmtree(c2, ignore_errors=True)
    # a structural change committed early on the flag date in local
    # time but on the previous day in the committer timezone (GitHub
    # merges are UTC) must stay keep
    c3 = tmp / "suggest223c"; shutil.copytree(EXAMPLE, c3, ignore=shutil.ignore_patterns("__pycache__"))
    def _git223c(*args, date=None):
        env = dict(os.environ)
        if date:
            env["GIT_AUTHOR_DATE"] = env["GIT_COMMITTER_DATE"] = date
        return subprocess.run(["git", "-C", str(c3), *args], capture_output=True, text=True, env=env)
    _git223c("init", "-q"); _git223c("config", "user.email", "t@example.com"); _git223c("config", "user.name", "t")
    _git223c("add", "-A"); _git223c("commit", "-qm", "base", date="2026-12-01T10:00:00+09:00")
    spec223c = next((c3 / "specs/yaml").rglob("SPEC-AUTH-001.yaml"))
    _sc = spec223c.read_text(encoding="utf-8").replace(
        "ログインに失敗したとき、失敗回数が1増えていること",
        "ログインに失敗したとき、失敗回数が2増えていること")
    spec223c.write_text(_sc, encoding="utf-8")
    _git223c("add", "-A"); _git223c("commit", "-qm", "structural", date="2026-12-02T16:00:00+00:00")
    _sc = spec223c.read_text(encoding="utf-8").replace(
        "メールアドレスとパスワードを受け取り、認証結果を返す。",
        "メールアドレスとパスワードを受け取り、認証の結果を返す。")
    spec223c.write_text(_sc, encoding="utf-8")
    run(VAL / "suspect.py", c3 / "specs", "mark", "SPEC-AUTH-001", "--date", "2026-12-03", "--via", "prose-change")
    _git223c("add", "-A"); _git223c("commit", "-qm", "prose", date="2026-12-03T01:00:00+00:00")
    _env223 = dict(os.environ); _env223["TZ"] = "Asia/Tokyo"
    r = subprocess.run([sys.executable, str(VAL / "suspect.py"), str(c3 / "specs"), "suggest"],
                       capture_output=True, text=True, env=_env223)
    ok6 = "keep: SCR-AUTH-001" in r.stdout and "candidate: SCR-AUTH-001" not in r.stdout
    shutil.rmtree(c3, ignore_errors=True)
    vs223 = (SKILLS / "tora-validate/SKILL.md").read_text(encoding="utf-8")
    cf223 = (SKILLS / "tora-router/references/change-flows.md").read_text(encoding="utf-8")
    ok4 = "suspect.py" in vs223 and "suggest" in vs223 and "suspect.py suggest" in cf223
    shutil.rmtree(c, ignore_errors=True)
    check("suspect suggest 555", ok1 and ok2 and ok3 and ok4 and ok5 and ok6, f"{ok1} {ok2} {ok3} {ok4} {ok5} {ok6}")

# 224. Test execution records (issue #303): _plans/test-results.yaml
# ties results, evidence and acceptance to TEST items. Validate
# checks only the format (unknown TEST id, value domains, missing
# fields, acceptance without accepted_by); no record is not an
# error. Checkup lists the latest record per approved TEST with
# no-record / latest-fail / stale-version flags.
if True:
    c = tmp / "testresults224"; shutil.copytree(EXAMPLE, c, ignore=shutil.ignore_patterns("__pycache__"))
    _plans224 = c / "specs/yaml/_plans"; _plans224.mkdir(parents=True, exist_ok=True)
    _tr224 = _plans224 / "test-results.yaml"
    _tr224.write_text(
        "- test: TEST-AUTH-001\n  test_version: 1.0\n  executed_at: 2026-12-01\n"
        "  result: fail\n- test: TEST-AUTH-001\n  test_version: 1.0\n"
        "  executed_at: 2026-12-10\n  result: pass\n  evidence: [https://ci.example/runs/1]\n"
        "  acceptance: accepted\n  accepted_by: ai-reviewer\n"
        "- test: TEST-AUTH-002\n  test_version: 0.9\n  executed_at: 2026-12-10\n  result: fail\n",
        encoding="utf-8")
    r = run(VAL / "validate.py", c / "specs")
    ok1 = r.returncode == 0 and "RESULT: OK" in r.stdout
    r = run(VAL / "checkup.py", c / "specs")
    ok2 = ("## 実行記録の状態" in r.stdout
           and "| TEST-AUTH-001 |" in r.stdout and "accepted（ai-reviewer）" in r.stdout
           and "最新fail" in r.stdout and "版が古い" in r.stdout
           and "記録なし" in r.stdout)
    _tr224.write_text(
        "- test: TEST-AUTH-999\n  test_version: 1.0\n  executed_at: not-a-date\n"
        "  result: ok\n  acceptance: accepted\n  bogus: 1\n"
        "- test: SPEC-AUTH-001\n  executed_at: 2026-12-10\n  result: pass\n",
        encoding="utf-8")
    r = run(VAL / "validate.py", c / "specs")
    ok3 = (r.returncode == 1 and "test TEST-AUTH-999 not found" in r.stdout
           and "executed_at must be a date" in r.stdout
           and "result must be one of" in r.stdout
           and "acceptance requires accepted_by" in r.stdout
           and "unknown field 'bogus'" in r.stdout
           and "SPEC-AUTH-001 is not a test item" in r.stdout
           and "missing required field 'test_version'" in r.stdout)
    _tr224.write_text(
        "- test: TEST-AUTH-001\n  test_version: 10\n  executed_at: 2999-01-01\n"
        "  result: pass\n- test: TEST-AUTH-002\n  executed_at: ' 2026-12-12'\n"
        "  result: passed\n",
        encoding="utf-8")
    r = run(VAL / "validate.py", c / "specs")
    ok6 = r.returncode == 1 and "executed_at must be a date" in r.stdout
    r = run(VAL / "checkup.py", c / "specs")
    ok7 = ("実行日が未来" in r.stdout and "記録した版が現在の版より新しい" in r.stdout
           and "形式不正の記録" in r.stdout)
    _tr224.unlink()
    r = run(VAL / "validate.py", c / "specs")
    ok4 = r.returncode == 0 and ok6 and ok7
    shutil.rmtree(c, ignore_errors=True)
    _impl224 = (SKILLS / "tora-implement/SKILL.md").read_text(encoding="utf-8")
    _val224 = (SKILLS / "tora-validate/SKILL.md").read_text(encoding="utf-8")
    ok5 = ("test-results.yaml" in _impl224 and "accepted_by" in _impl224
           and "実行記録の状態" in _val224)
    check("test execution records 303", ok1 and ok2 and ok3 and ok4 and ok5,
          f"{ok1} {ok2} {ok3} {ok4} {ok5}")

# 225. Registry and project schemas (issue #558): the nine
# registries and project.yaml carry JSON schemas next to the item
# schemas (registry- prefix, so design does not collide with the
# design item schema), validate checks the _project files against
# them, and the example and a fresh init conform.
if True:
    import json as _json225
    from jsonschema import Draft202012Validator as _V225
    _pairs225 = {"glossary.yaml": "registry-glossary", "params.yaml": "registry-params",
                 "errors.yaml": "registry-errors", "logs.yaml": "registry-logs",
                 "systems.yaml": "registry-systems", "metrics.yaml": "registry-metrics",
                 "calendars.yaml": "registry-calendars", "design.yaml": "registry-design",
                 "notifications.yaml": "registry-notifications",
                 "project.yaml": "project"}
    _ex225 = EXAMPLE / "specs/yaml/_schemas"
    ok2 = True
    for _f225, _s225 in _pairs225.items():
        _v225 = _V225(_json225.loads((_ex225 / f"{_s225}.schema.json").read_text(encoding="utf-8")))
        _d225 = _yaml.safe_load((EXAMPLE / "specs/yaml/_project" / _f225).read_text(encoding="utf-8"))
        if list(_v225.iter_errors(_d225)):
            ok2 = False
    c = tmp / "regschema225"; shutil.copytree(EXAMPLE, c, ignore=shutil.ignore_patterns("__pycache__"))
    _g225 = c / "specs/yaml/_project/glossary.yaml"
    _d225 = _yaml.safe_load(_g225.read_text(encoding="utf-8")); del _d225["terms"][0]["definition"]
    _g225.write_text(_yaml.safe_dump(_d225, allow_unicode=True), encoding="utf-8")
    r = run(VAL / "validate.py", c / "specs")
    ok3 = r.returncode == 1 and "glossary.yaml: schema:" in r.stdout
    shutil.copytree(EXAMPLE, tmp / "regschema225b", ignore=shutil.ignore_patterns("__pycache__"))
    c = tmp / "regschema225b"
    _l225 = c / "specs/yaml/_project/logs.yaml"
    _d225 = _yaml.safe_load(_l225.read_text(encoding="utf-8")); _d225["logs"][0]["audit"] = "yes"
    _l225.write_text(_yaml.safe_dump(_d225, allow_unicode=True), encoding="utf-8")
    _p225 = c / "specs/yaml/_project/project.yaml"
    _d225 = _yaml.safe_load(_p225.read_text(encoding="utf-8")); _d225["components"] = [123]
    _p225.write_text(_yaml.safe_dump(_d225, allow_unicode=True), encoding="utf-8")
    r = run(VAL / "validate.py", c / "specs")
    ok4 = (r.returncode == 1 and "logs.yaml: schema:" in r.stdout
           and "project.yaml: schema:" in r.stdout)
    # a null section means empty (existing loaders accept it), and a
    # project.yaml that cannot be parsed is an error, not a warning
    shutil.copytree(EXAMPLE, tmp / "regschema225c", ignore=shutil.ignore_patterns("__pycache__"))
    c = tmp / "regschema225c"
    (c / "specs/yaml/_project/glossary.yaml").write_text("terms:\n", encoding="utf-8")
    _d225 = _yaml.safe_load((c / "specs/yaml/_project/logs.yaml").read_text(encoding="utf-8"))
    _d225["common_fields"] = None
    (c / "specs/yaml/_project/logs.yaml").write_text(
        _yaml.safe_dump(_d225, allow_unicode=True), encoding="utf-8")
    _d225 = _yaml.safe_load((c / "specs/yaml/_project/project.yaml").read_text(encoding="utf-8"))
    _d225["components"] = None; _d225["applicability"] = None
    (c / "specs/yaml/_project/project.yaml").write_text(
        _yaml.safe_dump(_d225, allow_unicode=True), encoding="utf-8")
    r = run(VAL / "validate.py", c / "specs")
    ok6 = r.returncode == 0
    (c / "specs/yaml/_project/project.yaml").write_text("project: [unclosed\n", encoding="utf-8")
    r = run(VAL / "validate.py", c / "specs")
    ok7 = r.returncode == 1 and "project.yaml: cannot be parsed" in r.stdout
    _init225 = tmp / "regschema225init"
    run(INIT, _init225, "--name", "demo225")
    r = run(VAL / "validate.py", _init225 / "specs")
    ok5 = r.returncode == 0 and "RESULT: OK" in r.stdout
    check("registry and project schemas 558", ok2 and ok3 and ok4 and ok5 and ok6 and ok7,
          f"{ok2} {ok3} {ok4} {ok5} {ok6} {ok7}")

# 226. Documentation contracts (issue #562): skill inputs match the
# router and CLI, and write commands belong to the change workflows.
routing562 = (SKILLS / "tora-router/references/routing-rules.md").read_text(encoding="utf-8")
for skill562, script562 in (("tora-validate", "validate.py"), ("tora-build", "build.py")):
    doc562 = (SKILLS / skill562 / "SKILL.md").read_text(encoding="utf-8")
    check(f"{skill562} specs path contract 562",
          f"{skill562} へは、specsフォルダのパス" in routing562
          and "**specsフォルダのパス**（必須）：プロジェクト直下の `specs/`" in section(doc562, "## 引数")
          and f"python3 specs/yaml/tools/{script562} <project>/specs" in doc562)

validate562 = (SKILLS / "tora-validate/SKILL.md").read_text(encoding="utf-8")
suspect562 = re.findall(r"^python3 .*?/suspect\.py <project>/specs (\w+)", validate562, re.M)
check("tora-validate read-only commands 562",
      suspect562 == ["list", "suggest"] and "proposal_impact.py" not in validate562,
      f"suspect commands: {suspect562}")

# 227. All distributed schemas stay in sync (issue #564).
scaffold_schemas227 = SKILLS / "tora-project-init/assets/scaffold/specs/yaml/_schemas"
example_schemas227 = EXAMPLE / "specs/yaml/_schemas"
scaffold_files227, example_files227 = [
    {p.relative_to(directory) for p in directory.rglob("*") if p.is_file()}
    for directory in (scaffold_schemas227, example_schemas227)
]
check("schema file sets in sync 564",
      scaffold_files227 == example_files227 and len(scaffold_files227) == 26,
      f"counts: scaffold={len(scaffold_files227)}, example={len(example_files227)}; "
      f"scaffold only: {sorted(map(str, scaffold_files227 - example_files227))}; "
      f"example only: {sorted(map(str, example_files227 - scaffold_files227))}")
different227 = [str(p) for p in sorted(scaffold_files227 & example_files227)
                if (scaffold_schemas227 / p).read_bytes() != (example_schemas227 / p).read_bytes()]
check("schema contents in sync 564", not different227, f"different files: {different227}")

# 228. Tool regressions from the Astra review (issue #563).
import runpy
from unittest.mock import patch

specs563 = tmp / "tools563/specs"
source563 = specs563 / "yaml"
plans563 = source563 / "_plans"
plans563.mkdir(parents=True)
req563 = source563 / "REQ-A-001.yaml"
req563.write_text("id: REQ-A-001\nlinks:\n  downstream: [SPEC-A-001]\n", encoding="utf-8")
spec563 = source563 / "SPEC-A-001.yaml"
spec563.write_text(
    'id: SPEC-A-001\nlinks:\n  upstream: [REQ-A-001]\n'
    'suspect:\n  - item: "REQ-A-001"\n    since: 2026-12-01\n'
    "  - item: 'REQ-A-002'\n    since: 2026-12-02\n", encoding="utf-8")

proposal563 = plans563 / "refresh.change.yaml"
proposal_base563 = "# Retain this comment\nchange: {name: refresh}\nchanges: [{item: REQ-A-001}]\n"
proposal563.write_text(
    proposal_base563 + "impacts:\n  - item: SPEC-A-001\n    disposition: follow\n"
    "    note: |\n      一行目\n\n      二行目: 補足\n", encoding="utf-8")
r = run(VAL / "proposal_impact.py", specs563, "refresh")
proposal_text563 = proposal563.read_text(encoding="utf-8")
try:
    impacts563 = _yaml.safe_load(proposal_text563)["impacts"]
except _yaml.YAMLError:
    impacts563 = []
check("563 proposal refresh preserves multiline notes",
      r.returncode == 0 and proposal_text563.startswith(proposal_base563)
      and impacts563 == [{"item": "SPEC-A-001", "direction": "downstream", "hops": 1,
                          "disposition": "follow", "note": "一行目\n\n二行目: 補足\n"}])

asset563 = source563 / "assets/figure.svg"
asset563.parent.mkdir()
svg563 = '<svg xmlns="http://www.w3.org/2000/svg"></svg>'
asset563.write_text(svg563, encoding="utf-8")
collect563 = runpy.run_path(str(BLD / "build_html.py"))["collect"]
relative_to563 = pathlib.Path.relative_to

def windows_asset_path563(path, *args):
    relative = relative_to563(path, *args)
    return pathlib.PureWindowsPath(*relative.parts) if path == asset563 else relative

with patch.object(pathlib.Path, "relative_to", windows_asset_path563):
    _, _, _, assets563, _, _ = collect563(source563)
check("563 HTML assets use slash keys on Windows", assets563 == {"assets/figure.svg": svg563})

r = run(VAL / "suspect.py", specs563, "clear", "SPEC-A-001", "--from", "REQ-A-001")
suspect563 = _yaml.safe_load(spec563.read_text(encoding="utf-8"))["suspect"]
check("563 suspect clears only the requested quoted ID",
      r.returncode == 0 and "cleared: SPEC-A-001" in r.stdout
      and [e["item"] for e in suspect563] == ["REQ-A-002"])

test563 = source563 / "TEST-A-001.yaml"
test563.write_text("id: TEST-A-001\nlinks: {upstream: [SPEC-A-001]}\n", encoding="utf-8")
plan563 = plans563 / "held.plan.yaml"
held_entries563 = [
    {"id": "REQ-A-001", "status": "blocked"},
    {"id": "TEST-A-001", "status": "pending"},
    {"id": "SPEC-A-001", "status": "pending"},
]
plan563.write_text(_yaml.safe_dump({"items": held_entries563 + [
    {"id": "SPEC-A-002", "status": "pending"},
]}), encoding="utf-8")
r = run(PLAN, "status", specs563, tmp, "held")
check("563 plan skips direct and transitive held items",
      r.returncode == 0 and "- HELD: TEST-A-001 (waits on SPEC-A-001)" in r.stdout
      and "NEXT: SPEC-A-002" in r.stdout)
plan563.write_text(_yaml.safe_dump({"items": held_entries563}), encoding="utf-8")
r = run(PLAN, "status", specs563, tmp, "held")
check("563 plan reports no next item when all pending items are held",
      r.returncode == 0 and "NEXT: (none" in r.stdout)

source_check563 = VAL / "source_check.py"
r = run(source_check563, specs563 / "missing")
check("563 source check rejects missing specs", r.returncode == 1 and "SOURCE CHECK: NG" in r.stdout)
source_map563 = plans563 / "broken.source-map.yaml"
source_map563.write_text("source: missing.txt\n", encoding="utf-8")
r = run(source_check563, specs563)
check("563 source check reports unreadable source as failure",
      r.returncode == 1 and "原典が読めません" in r.stdout and "SOURCE CHECK: NG" in r.stdout)
source_map563.write_bytes(b"source: \xff")
r = run(source_check563, specs563, "--record")
check("563 source check reports invalid UTF-8 map as failure",
      r.returncode == 1 and "対応表が読めません" in r.stdout and "SOURCE CHECK: NG" in r.stdout)

for index563, name563 in enumerate((
    'Customer: "Portal" # \\ {name}',
    "on",
    "日本語 🐯\n二行目",
    "a\x1bb\x7fc\x85d\u2028e\u2029f",
)):
    project563 = tmp / f"init563-{index563}"
    # Isolate the initializer from installed third-party packages.
    r = run("-I", "-S", INIT, project563, "--name", name563)
    try:
        project_yaml563 = _yaml.safe_load(
            (project563 / "specs/yaml/_project/project.yaml").read_text(encoding="utf-8"))
    except (OSError, _yaml.YAMLError):
        project_yaml563 = {"project": {}}
    check(f"563 init preserves project name {name563!r}",
          r.returncode == 0 and project_yaml563["project"].get("name") == name563)

# 229. Change proposal expiry (issue #561).
specs561 = tmp / "expiry561" / "specs"
shutil.copytree(EXAMPLE / "specs", specs561, ignore=shutil.ignore_patterns("__pycache__"))
plans561 = specs561 / "yaml/_plans"
today561 = datetime.date.today()
dates561 = {days: (today561 + datetime.timedelta(days=days)).isoformat()
            for days in (-1, 0, 14, 15)}
for name561, status561, expiry561 in (
    ("expired-waiver", "proposed", dates561[-1]),
    ("due-today", "approved", dates561[0]),
    ("due-soon", "approved", repr(dates561[14])),
    ("future-waiver", "proposed", dates561[15]),
    ("no-expiry", "proposed", None),
    ("applied-waiver", "applied", dates561[-1]),
    ("rejected-waiver", "rejected", dates561[-1]),
):
    proposal561 = f"change:\n  name: {name561}\n  status: {status561}\n"
    if expiry561 is not None:
        proposal561 += f"  expires_at: {expiry561}\n"
    (plans561 / f"{name561}.change.yaml").write_text(proposal561, encoding="utf-8")

r = run(VAL / "checkup.py", specs561)
check("561 checkup reports only active proposals due within 14 days",
      r.returncode == 0 and "## 変更提案の期限の状態" in r.stdout
      and f"| expired-waiver | {dates561[-1]} | -1 | 期限切れ |" in r.stdout
      and f"| due-today | {dates561[0]} | 0 | 期限間近 |" in r.stdout
      and f"| due-soon | {dates561[14]} | 14 | 期限間近 |" in r.stdout
      and f"| applied-waiver | {dates561[-1]} | -1 | 期限切れ |" in r.stdout
      and all(name not in r.stdout for name in
              ("future-waiver", "no-expiry", "rejected-waiver")))

r = run(VAL / "validate.py", specs561)
check("561 validate accepts date types, omitted dates and expired proposals",
      r.returncode == 0 and "RESULT: OK" in r.stdout and "expires_at" not in r.stdout,
      r.stdout if r.returncode != 0 else "")

for index561, invalid561 in enumerate(("not-a-date", "null", f"{dates561[0]}T00:00:00Z")):
    (plans561 / f"invalid-{index561}.change.yaml").write_text(
        f"change:\n  status: proposed\n  expires_at: {invalid561}\n", encoding="utf-8")
r = run(VAL / "validate.py", specs561)
check("561 validate rejects malformed expiry fields",
      r.returncode == 1 and all(
          f"invalid-{index}.change.yaml: change.expires_at must be a date (YYYY-MM-DD)" in r.stdout
          for index in range(3)))
r = run(VAL / "checkup.py", specs561)
check("561 malformed expiry does not abort checkup",
      r.returncode == 0 and "invalid-0.change.yaml（expires_at の形式が不正" in r.stdout
      and "| expired-waiver |" in r.stdout)
shutil.rmtree(specs561.parent)


# 230. Approval hash (issue #560): record/check, meaning changes vs
# bookkeeping changes, unrecorded items, and the validate warning,
# checkup section and confirmation digest that surface a mismatch.
c = tmp / "approval560"; shutil.copytree(EXAMPLE, c, ignore=shutil.ignore_patterns("__pycache__"))
r = run(VAL / "approval.py", c / "specs", "check")
ok1 = r.returncode == 0 and "changed 0, unrecorded 0" in r.stdout
req560 = c / "specs/yaml/requirements/auth/REQ-AUTH-001.yaml"
req560.write_text(re.sub(r"^approved_hash:.*\n", "", req560.read_text(encoding="utf-8"), flags=re.M), encoding="utf-8")
r = run(VAL / "approval.py", c / "specs", "check")
ok2 = r.returncode == 0 and "unrecorded: REQ-AUTH-001" in r.stdout and "changed 0, unrecorded 1" in r.stdout
r = run(VAL / "validate.py", c / "specs")
ok3 = r.returncode == 0 and "approved_hash" not in r.stdout
rc560 = run(VAL / "checkup.py", c / "specs")
seg560 = rc560.stdout.split("## 承認後の変更", 1)[-1].split("\n## ", 1)[0] if "## 承認後の変更" in rc560.stdout else ""
ok3b = "（該当なし）" in seg560 and "approved_hash が未記録の承認済み項目: 1件" in seg560
r = run(VAL / "approval.py", c / "specs", "record", "REQ-AUTH-001")
text560 = req560.read_text(encoding="utf-8")
ok4 = (r.returncode == 0 and "recorded: REQ-AUTH-001" in r.stdout
       and re.search(r'^approved_at:.*\napproved_hash: "[0-9a-f]{16}"$', text560, re.M) is not None)
r = run(VAL / "approval.py", c / "specs", "record", "REQ-AUTH-001")
ok5 = r.returncode == 0 and "unchanged: REQ-AUTH-001" in r.stdout and req560.read_text(encoding="utf-8") == text560
# bookkeeping fields do not count as a meaning change
req560.write_text(text560.replace("owner: sample-owner", "owner: someone-else")
                  .replace("tags: [auth]", "tags: [auth, login]")
                  .replace("version: 1.0", "version: 1.1")
                  .replace("updated: 2026-11-20", "updated: 2026-12-01")
                  .replace("approved_by: sample-reviewer", "approved_by: other-reviewer"),
                  encoding="utf-8")
r = run(VAL / "approval.py", c / "specs", "check")
ok6 = r.returncode == 0 and "changed 0, unrecorded 0" in r.stdout
# a meaning change is detected everywhere
req560.write_text(req560.read_text(encoding="utf-8").replace(
    "title: メールアドレスとパスワードでログインできる",
    "title: メールアドレスとパスワードでログインできる（改訂）"), encoding="utf-8")
r = run(VAL / "approval.py", c / "specs", "check")
ok7 = r.returncode == 1 and "changed: REQ-AUTH-001" in r.stdout and "changed 1, unrecorded 0" in r.stdout
r = run(VAL / "validate.py", c / "specs")
ok8 = (r.returncode == 0
       and "WARN (judgment): REQ-AUTH-001: meaning changed after approval (approved_hash mismatch)" in r.stdout)
rc560 = run(VAL / "checkup.py", c / "specs")
seg560 = rc560.stdout.split("## 承認後の変更", 1)[-1].split("\n## ", 1)[0]
ok9 = "| REQ-AUTH-001 |" in seg560 and "未記録" not in seg560
out560 = tmp / "approval560.html"
r = run(BLD / "build_html.py", c / "specs", out560)
html560 = out560.read_text(encoding="utf-8") if out560.exists() else ""
ok10 = (r.returncode == 0 and '"_approval_changed": true' in html560
        and "承認後に変わった項目" in html560 and "承認後変更" in html560)
# re-approval re-records: record with no IDs covers all approved items
r = run(VAL / "approval.py", c / "specs", "record")
r2 = run(VAL / "approval.py", c / "specs", "check")
ok11 = r.returncode == 0 and "recorded: REQ-AUTH-001" in r.stdout and r2.returncode == 0 and "changed 0" in r2.stdout
# recording a non-approved or unknown item is refused, writing nothing
dec560 = c / "specs/yaml/decisions/DEC-0001.yaml"
dec560.write_text(dec560.read_text(encoding="utf-8").replace("status: approved", "status: draft"), encoding="utf-8")
before560 = dec560.read_text(encoding="utf-8")
r = run(VAL / "approval.py", c / "specs", "record", "DEC-0001", "REQ-AUTH-999")
ok12 = (r.returncode == 1 and "DEC-0001 is not approved" in r.stdout
        and "unknown item REQ-AUTH-999" in r.stdout and dec560.read_text(encoding="utf-8") == before560)
# a malformed (non-string) hash is a validate error and a check mismatch
req560.write_text(re.sub(r"^approved_hash:.*$", "approved_hash: 123",
                         req560.read_text(encoding="utf-8"), flags=re.M), encoding="utf-8")
r = run(VAL / "validate.py", c / "specs")
r2 = run(VAL / "approval.py", c / "specs", "check")
ok13 = (r.returncode == 1 and "REQ-AUTH-001: approved_hash must be a string" in r.stdout
        and r2.returncode == 1 and "changed: REQ-AUTH-001" in r2.stdout)
# insertion never lands after a trailing suspect block
test560 = c / "specs/yaml/tests/auth/TEST-AUTH-001.yaml"
test560.write_text(re.sub(r"^(approved_by|approved_at|approved_hash):.*\n", "",
                          test560.read_text(encoding="utf-8"), flags=re.M), encoding="utf-8")
r = run(VAL / "approval.py", c / "specs", "record", "TEST-AUTH-001")
text560 = test560.read_text(encoding="utf-8")
ok14 = (r.returncode == 0
        and re.search(r'^approved_hash: "[0-9a-f]{16}"\nsuspect:$', text560, re.M) is not None)
check("approval hash 560", ok1 and ok2 and ok3 and ok3b and ok4 and ok5 and ok6 and ok7
      and ok8 and ok9 and ok10 and ok11 and ok12 and ok13 and ok14,
      f"{ok1} {ok2} {ok3} {ok3b} {ok4} {ok5} {ok6} {ok7} {ok8} {ok9} {ok10} {ok11} {ok12} {ok13} {ok14}")

# 248. Issue #570: numeric approval hashes, re-approval and suspect
# suggestions, applied waiver expiry, and unreadable proposal dates.
with tempfile.TemporaryDirectory(dir=tmp) as work570:
    work570 = pathlib.Path(work570)
    failures570 = []

    def verify570(condition, detail):
        if not condition:
            failures570.append(detail)

    # The title is chosen to give the real starter policy a digits-only hash.
    init_skill570 = work570 / "tora-project-init"
    shutil.copytree(INIT.parents[1], init_skill570, ignore=shutil.ignore_patterns("__pycache__"))
    template570 = init_skill570 / "assets/starter-policies/POL-0001.yaml"
    template570.write_text(re.sub(r"^title:.*$", "title: Numeric hash fixture 4050",
                                  template570.read_text(encoding="utf-8"), flags=re.M),
                           encoding="utf-8")
    project570 = work570 / "numeric"
    r = run(init_skill570 / "scripts/init.py", project570,
            "--starter-policies", "POL-0001", "--approved-by", "tester")
    verify570(r.returncode == 0, f"init: {r.stdout}{r.stderr}")
    specs570 = project570 / "specs"
    policy570 = specs570 / "yaml/policies/POL-0001.yaml"
    digest570 = "3436965590040902"
    if policy570.is_file():
        initialized570 = policy570.read_text(encoding="utf-8")
        for mode570 in ("init", "insert", "replace"):
            if mode570 != "init":
                hash_line570 = "" if mode570 == "insert" else "approved_hash: null  # approval note\n"
                policy570.write_text(re.sub(r"^approved_hash:.*\n", hash_line570,
                                            initialized570, flags=re.M), encoding="utf-8")
                r = run(VAL / "approval.py", specs570, "record", "POL-0001")
                verify570(r.returncode == 0 and "recorded: POL-0001" in r.stdout,
                          f"{mode570} record: {r.stdout}{r.stderr}")
            recorded570 = policy570.read_text(encoding="utf-8")
            suffix570 = "  # approval note" if mode570 == "replace" else ""
            verify570(f'approved_hash: "{digest570}"{suffix570}' in recorded570.splitlines()
                      and _yaml.safe_load(recorded570).get("approved_hash") == digest570,
                      f"{mode570} did not write the numeric hash as a string")
            r = run(VAL / "approval.py", specs570, "check")
            verify570(r.returncode == 0 and "changed 0, unrecorded 0" in r.stdout,
                      f"{mode570} check: {r.stdout}{r.stderr}")
    else:
        verify570(False, "numeric starter policy was not written")

    sample570 = work570 / "sample"
    shutil.copytree(EXAMPLE, sample570, ignore=shutil.ignore_patterns("__pycache__"))
    specs570 = sample570 / "specs"
    upstream570 = next((specs570 / "yaml").rglob("SPEC-AUTH-001.yaml"))
    before570 = upstream570.read_text(encoding="utf-8")

    def git570(*args, date=None):
        env = dict(os.environ)
        if date:
            env["GIT_AUTHOR_DATE"] = env["GIT_COMMITTER_DATE"] = f"{date}T12:00:00"
        return subprocess.run(
            ["git", "-C", str(sample570), "-c", "user.name=Test",
             "-c", "user.email=test@example.com", *args],
            capture_output=True, text=True, env=env, check=True)

    git570("init", "-q")
    git570("add", "-A")
    git570("commit", "-qm", "baseline", date="2026-12-01")
    upstream570.write_text(before570.replace("認証結果を返す。", "認証の結果を返す。"),
                           encoding="utf-8")
    r = run(VAL / "suspect.py", specs570, "mark", "SPEC-AUTH-001", "--date", "2026-12-02")
    verify570(r.returncode == 0, f"suspect mark: {r.stdout}{r.stderr}")
    r = run(VAL / "approval.py", specs570, "record", "SPEC-AUTH-001")
    after570 = _yaml.safe_load(upstream570.read_text(encoding="utf-8"))
    verify570(r.returncode == 0 and "recorded: SPEC-AUTH-001" in r.stdout
              and after570["approved_hash"] != _yaml.safe_load(before570)["approved_hash"],
              f"re-approval: {r.stdout}{r.stderr}")
    git570("add", "-A")
    git570("commit", "-qm", "prose and re-approval", date="2026-12-02")
    r = run(VAL / "suspect.py", specs570, "suggest")
    verify570(r.returncode == 0
              and "candidate: SCR-AUTH-001 (flagged for SPEC-AUTH-001)" in r.stdout,
              f"suspect suggest: {r.stdout}{r.stderr}")

    plans570 = specs570 / "yaml/_plans"
    def waiver570(name, days, closure=""):
        expiry = datetime.date.today() + datetime.timedelta(days=days)
        (plans570 / f"{name}.change.yaml").write_text(
            f"change:\n  name: {name}\n  status: applied\n  expires_at: {expiry}\n{closure}",
            encoding="utf-8")
        return expiry

    expired570 = waiver570("applied-expired", -1)
    soon570 = waiver570("applied-soon", 14)
    waiver570("applied-later", 15)
    waiver570("applied-closed", -1, f'  waiver_closed_at: "{today561}"\n')
    r = run(VAL / "checkup.py", specs570)
    verify570(r.returncode == 0
              and f"| applied-expired | {expired570} | -1 | 期限切れ |" in r.stdout
              and f"| applied-soon | {soon570} | 14 | 期限間近 |" in r.stdout
              and "applied-closed" not in r.stdout and "applied-later" not in r.stdout,
              f"waiver monitoring: {r.stdout.partition('## 変更提案の期限の状態')[2].split('## ', 1)[0]}{r.stderr}")
    r = run(VAL / "validate.py", specs570)
    verify570(r.returncode == 0, f"valid closure date: {r.stdout}{r.stderr}")

    waiver570("invalid-closure", -1, "  waiver_closed_at: not-a-date\n")
    (plans570 / "invalid-date.change.yaml").write_text(
        "change:\n  status: proposed\n  expires_at: 2026-02-30\n", encoding="utf-8")
    r = run(VAL / "validate.py", specs570)
    verify570(r.returncode == 1
              and "invalid-closure.change.yaml: change.waiver_closed_at must be a date (YYYY-MM-DD)" in r.stdout
              and "invalid-date.change.yaml: cannot read change proposal" in r.stdout,
              f"invalid proposal dates: {r.stdout}{r.stderr}")

    check("570 approval and waiver regressions", not failures570, "\n".join(failures570))

# 249. Issue #572: item names are title-first in generated navigation and links.
with tempfile.TemporaryDirectory(prefix="tora-display-names-") as tmp572:
    specs572 = pathlib.Path(tmp572) / "specs"
    shutil.copytree(EXAMPLE / "specs" / "yaml", specs572 / "yaml", ignore=shutil.ignore_patterns("__pycache__"))
    r = run(BLD / "build.py", specs572)
    check("572 build display-name fixture", r.returncode == 0, r.stderr if r.returncode else "")
    if r.returncode == 0:
        md572 = specs572 / "markdown"
        name572 = "ログイン処理の振る舞い（SPEC-AUTH-001）"
        index572 = (md572 / "index.md").read_text(encoding="utf-8")
        test572 = (md572 / "tests/auth/TEST-AUTH-001.md").read_text(encoding="utf-8")
        registry572 = (md572 / "_project/logs.md").read_text(encoding="utf-8")
        check("572 Markdown item links and prose reference",
              f"| [{name572}](specifications/common/auth/SPEC-AUTH-001.md)" in index572
              and f"[{name572}](../../specifications/common/auth/SPEC-AUTH-001.md)" in test572
              and f"[{name572}](../specifications/common/auth/SPEC-AUTH-001.md)" in registry572
              and "[SPEC-AUTH-001](../../specifications/common/auth/SPEC-AUTH-001.md) の正常系" in test572)
        html572 = (specs572 / "html/index.html").read_text(encoding="utf-8")
        check("572 HTML item labels in navigation, cards, links and graph",
              all(fragment in html572 for fragment in (
                  'return title ? `${title}（${id}）` : id;',
                  'data-id="${esc(i.id)}" title="${esc(itemName(i))}">${esc(itemTitle(i) || i.id)}</a>',
                  '<div class="t">${esc(itemName(i))}</div>',
                  '>${esc(itemName(item))}</a>',
                  'list.map(itemLink)',
                  'down.map(id => itemLink(byId[id]))',
                  '<option value="${esc(r.id)}">${esc(itemName(r))}</option>',
                  '<title>${esc(itemName(byId[id]))}</title>',
              )))

    for rel572 in ("specifications/common/auth/SPEC-AUTH-001.yaml", "tests/auth/TEST-AUTH-001.yaml"):
        item572 = specs572 / "yaml" / rel572
        item572.write_text(re.sub(r"(?m)^title: .+$", 'title: "[任意] | 出力（補足）"',
                                  item572.read_text(encoding="utf-8"), count=1), encoding="utf-8")
    r = run(BLD / "build.py", specs572, "--no-html")
    check("572 build special-character titles", r.returncode == 0, r.stdout + r.stderr if r.returncode else "")
    if r.returncode == 0:
        proposal572 = (specs572 / "markdown/_project/changes/2026-11-21-ears-pattern-introduction.md").read_text(encoding="utf-8")
        changes572, _, remaining572 = proposal572.partition("\n変えない範囲:\n")
        unchanged572, _, impacts572 = remaining572.partition("\n影響候補:\n")
        label572 = r"\[任意\] \| 出力（補足）"
        spec_link572 = f"| [{label572}（SPEC-AUTH-001）](../../specifications/common/auth/SPEC-AUTH-001.md) | "
        test_link572 = f"| [{label572}（TEST-AUTH-001）](../../tests/auth/TEST-AUTH-001.md) | "
        check("572 special-character links in all three change proposal tables",
              spec_link572 in changes572 and spec_link572 in unchanged572 and test_link572 in impacts572)

# 250. Issue #574: EARS pattern display names.
if True:
    _b574 = (BLD / "build.py").read_text(encoding="utf-8")
    _h574 = (BLD / "build_html.py").read_text(encoding="utf-8")
    _g574 = (SKILLS / "tora-author/references/writing-specification.md").read_text(encoding="utf-8")
    check("574 pattern labels in Markdown and HTML builders",
          '"ubiquitous": "常時適用"' in _b574 and '"unwanted": "異常対応"' in _b574
          and '"plain": "その他"' in _b574
          and '"ubiquitous":"常時適用"' in _h574 and '"optional":"任意機能"' in _h574
          and '"unwanted":"異常対応"' in _h574 and '"plain":"その他"' in _h574
          and "望ましくない場合" not in _h574 and "パターンなし" not in _b574)
    check("574 pattern names in authoring guide",
          "常時適用型" in _g574 and "異常対応型" in _g574
          and "上記5パターンに該当しない規則は、その他（plain）" in _g574
          and "望ましくない場合" not in _g574)

# 251. Issue #576: registry impact traces references and shortest downstream paths.
impact576 = VAL / "impact.py"
example_specs576 = EXAMPLE / "specs"
example_impact576 = example_specs576 / "yaml/tools/impact.py"
r576 = run(impact576, example_specs576, "--registry", "params", "auth.max_login_attempts")
direct576, _, downstream576 = r576.stdout.partition("downstream (transitive):\n")
check("576 params direct references and downstream shortest paths",
      r576.returncode == 0
      and direct576.splitlines()[:2] == ["registry: params auth.max_login_attempts",
                                         "direct references (via uses_params):"]
      and re.findall(r"^  (\S+) .+ \(via uses_params\)$", direct576, re.M)
      == ["FLOW-AUTH-001", "SPEC-AUTH-002", "STATE-AUTH-001"]
      and re.search(r"^  TEST-AUTH-002 .+ \(via FLOW-AUTH-001 links\.downstream, 1 hops\)$", downstream576, re.M)
      and re.search(r"^  DDES-AUTH-001 .+ \(via SPEC-AUTH-002 -> DES-AUTH-001 links\.downstream, 2 hops\)$",
                    downstream576, re.M)
      and re.search(r"^  TEST-AUTH-001 .+ \(via SPEC-AUTH-002 -> IF-AUTH-001 links\.downstream, 2 hops\)$",
                    downstream576, re.M)
      and not re.search(r"^  (FLOW-AUTH-001|SPEC-AUTH-002|STATE-AUTH-001) ", downstream576, re.M)
      and "SPEC-AUTH-001" not in r576.stdout and "REQ-AUTH-001" not in r576.stdout,
      r576.stderr)

for registry576, key576, field576, expected576 in (
    ("errors", "E-AUTH-001", "error_codes", ["SPEC-AUTH-001"]),
    ("logs", "auth.lock_released", "log_events", ["JOB-AUTH-001", "SPEC-AUTH-002"]),
    ("metrics", "auth.lock_screen_viewed", "metric_events", ["IF-AUTH-001"]),
):
    r576 = run(example_impact576, "--registry", registry576, key576)
    direct576 = r576.stdout.partition("downstream (transitive):\n")[0]
    check(f"576 {registry576} direct references using the default specs folder",
          r576.returncode == 0
          and direct576.startswith(f"registry: {registry576} {key576}\ndirect references (via {field576}):\n")
          and re.findall(rf"^  (\S+) .+ \(via {field576}\)$", direct576, re.M) == expected576,
          r576.stderr)

for registry576, key576, message576 in (
    ("glossary", "anything", "supported: params, errors, logs, metrics"),
    ("params", "auth.missing", "registry key 'auth.missing' not found"),
):
    r576 = run(impact576, example_specs576, "--registry", registry576, key576)
    check(f"576 unknown {registry576} input is an error",
          r576.returncode == 1 and r576.stdout.startswith("ERROR:") and message576 in r576.stdout,
          r576.stdout.strip() + r576.stderr)

for args576 in (
    (),
    ("--registry",),
    ("--registry", "params"),
    (example_specs576, "--registry", "params"),
    ("--registry", "params", "auth.max_login_attempts", "extra"),
    (example_specs576, "--registry", "params", "auth.max_login_attempts", "extra"),
):
    r576 = run(impact576, *args576)
    check(f"576 usage for {tuple(map(str, args576))}",
          r576.returncode == 2 and r576.stdout.startswith("usage:") and "--registry" in r576.stdout,
          r576.stderr)

with tempfile.TemporaryDirectory(prefix="tora-registry-impact-") as work576:
    specs576 = pathlib.Path(work576) / "specs"
    shutil.copytree(example_specs576 / "yaml", specs576 / "yaml", ignore=shutil.ignore_patterns("__pycache__"))
    registry_named_specs576 = pathlib.Path(work576) / "--registry"
    shutil.copytree(specs576 / "yaml", registry_named_specs576 / "yaml")
    expected_item576 = run(impact576, example_specs576, "REQ-AUTH-002")
    r576 = subprocess.run([sys.executable, str(impact576), "--registry", "REQ-AUTH-002"],
                          cwd=work576, capture_output=True, text=True)
    check("576 item impact accepts a specs folder named --registry",
          r576.returncode == expected_item576.returncode == 0
          and r576.stdout == expected_item576.stdout,
          r576.stdout.strip() + r576.stderr)

    project576 = specs576 / "yaml/_project"
    params576 = project576 / "params.yaml"
    with params576.open("a", encoding="utf-8") as file576:
        file576.write("\n  - { name: auth.unused, value: 0 }\n")
    errors576 = project576 / "errors.yaml"
    with errors576.open("a", encoding="utf-8") as file576:
        file576.write('\n  - { code: 401 }\n  - { code: "True" }\n  - { code: "None" }\n')

    # A small graph exercises numeric keys, malformed lists and targets, and a cycle.
    for id576, fields576 in (
        ("ROOT-576", "error_codes: [401]\nlinks: {downstream: [MID-576, MISSING-576, [bad]]}\n"),
        ("MID-576", "error_codes: '401'\nlinks: {downstream: [END-576, ROOT-576]}\n"),
        ("END-576", "links: {downstream: TEST-AUTH-001}\n"),
        ("INVALID-REFS-576", "error_codes: [true, null]\n"),
    ):
        (specs576 / "yaml" / f"{id576}.yaml").write_text(f"id: {id576}\ntitle: {id576}\n{fields576}",
                                                         encoding="utf-8")

    def yaml_bytes576():
        return {path.relative_to(specs576): path.read_bytes()
                for path in specs576.rglob("*") if path.suffix in {".yaml", ".yml"} and path.is_file()}

    before576 = yaml_bytes576()
    r576 = run(impact576, specs576, "--registry", "params", "auth.unused")
    check("576 unreferenced key returns two empty sections",
          r576.returncode == 0 and r576.stdout.splitlines() == [
              "registry: params auth.unused", "direct references (via uses_params):", "  (none)",
              "downstream (transitive):", "  (none)"], r576.stdout.strip() + r576.stderr)
    r576 = run(impact576, specs576, "--registry", "errors", "401")
    check("576 numeric key and downstream traversal with irregular links",
          r576.returncode == 0 and r576.stdout.splitlines() == [
              "registry: errors 401", "direct references (via error_codes):",
              "  ROOT-576 ROOT-576 (via error_codes)", "downstream (transitive):",
              "  MID-576 MID-576 (via ROOT-576 links.downstream, 1 hops)",
              "  END-576 END-576 (via ROOT-576 -> MID-576 links.downstream, 2 hops)"],
          r576.stdout.strip() + r576.stderr)
    for key576 in ("True", "None"):
        r576 = run(impact576, specs576, "--registry", "errors", key576)
        check(f"576 invalid reference does not match the string key {key576}",
              r576.returncode == 0 and r576.stdout.splitlines() == [
                  f"registry: errors {key576}", "direct references (via error_codes):", "  (none)",
                  "downstream (transitive):", "  (none)"], r576.stdout.strip() + r576.stderr)
    check("576 registry impact leaves all YAML bytes unchanged", before576 == yaml_bytes576())

    for row576, message576 in (
        ("{message: no code}", "missing 'code'"),
        ("{code: null}", "'code' must be a non-empty string or a number"),
        ("{code: true}", "'code' must be a non-empty string or a number"),
        ("{code: [401]}", "'code' must be a non-empty string or a number"),
        ("{code: {nested: 401}}", "'code' must be a non-empty string or a number"),
        ("{code: ''}", "'code' must be a non-empty string or a number"),
        ("401", "must be a mapping"),
    ):
        errors576.write_text(f"errors:\n  - {{code: 401}}\n  - {row576}\n", encoding="utf-8")
        r576 = run(impact576, specs576, "--registry", "errors", "401")
        check(f"576 malformed errors row {row576} is reported",
              r576.returncode == 1 and r576.stdout.startswith("ERROR:")
              and f"'errors' row 2: {message576}" in r576.stdout,
              r576.stdout.strip() + r576.stderr)

    for data576, message576 in (
        (b"parameters: [", "cannot read registry"),
        (b"parameters: [{name: !!int ''}]\n", "cannot read registry"),
        (b"parameters: {}\n", "'parameters' must be a list"),
        (b"parameters: []\nparameters: []\n", "duplicate key"),
        (b"parameters: [{name: duplicate}, {name: duplicate}]\n", "duplicate registry key"),
    ):
        params576.write_bytes(data576)
        r576 = run(impact576, specs576, "--registry", "params", "auth.unused")
        check(f"576 broken registry: {message576}",
              r576.returncode == 1 and r576.stdout.startswith("ERROR:") and message576 in r576.stdout,
              r576.stdout.strip() + r576.stderr)
    params576.unlink()
    r576 = run(impact576, specs576, "--registry", "params", "auth.unused")
    check("576 missing registry file is an error",
          r576.returncode == 1 and r576.stdout.startswith("ERROR:") and "registry file not found" in r576.stdout,
          r576.stdout.strip() + r576.stderr)

r576 = run(example_impact576, "REQ-AUTH-002")
check("576 item impact accepts the default specs folder",
      r576.returncode == 0
      and r576.stdout.startswith("target: REQ-AUTH-002 ")
      and "upstream:\n" in r576.stdout and "downstream:\n" in r576.stdout
      and "SPEC-AUTH-002" in r576.stdout and "TEST-AUTH-002" in r576.stdout,
      r576.stderr)
scaffold_impact576 = SKILLS / "tora-project-init/assets/scaffold/specs/yaml/tools/impact.py"
check("576 impact.py copies are byte-identical",
      impact576.read_bytes() == scaffold_impact576.read_bytes() == example_impact576.read_bytes())

# 252. Issue #577: record and safely update the distributed project files.
skill577 = SKILLS / "tora-project-init"
assets577 = skill577 / "assets"
scaffold_rel577 = "assets/scaffold/specs/yaml"
scaffold577 = skill577 / scaffold_rel577
manifest_rel577 = "tools/tora-distribution.json"
update577 = skill577 / "scripts/update_tools.py"

def digest577(path):
    return "sha256:" + hashlib.sha256(path.read_bytes()).hexdigest()

def snapshot577(root):
    return {path.relative_to(root): path.read_bytes() for path in root.rglob("*") if path.is_file()}

def section577(output, heading):
    return re.findall(r"^  - (.+)$", output.partition(f"\n{heading}\n")[2].split("\n\n", 1)[0], re.M)

project577 = tmp / "distribution"
yaml577 = project577 / "specs/yaml"
manifest577 = yaml577 / manifest_rel577
r = run(INIT, project577)
original577 = json.loads(manifest577.read_bytes()) if manifest577.is_file() else {}
expected577 = {path.relative_to(scaffold577).as_posix(): digest577(path)
               for pattern in ("_schemas/*.json", "_templates/*.yaml", "tools/*.py", "tools/requirements.txt")
               for path in scaffold577.glob(pattern) if path.is_file()}
version577 = (assets577 / "VERSION").read_text(encoding="utf-8").strip() if (assets577 / "VERSION").is_file() else None
check("577 init records exactly the distribution files and their hashes",
      r.returncode == 0 and "specs/yaml/tools/tora-distribution.json" in r.stdout
      and version577 is not None and "tools/requirements.txt" in expected577
      and original577 == {"format": 1, "version": version577, "files": expected577, "unrecorded": []}
      and manifest577.read_bytes()
      == (json.dumps(original577, ensure_ascii=False, sort_keys=True, indent=2) + "\n").encode("utf-8"),
      r.stderr)
r = run(yaml577 / "tools/validate.py", project577 / "specs")
check("577 initialized project validates", r.returncode == 0, r.stderr)
r = run(update577, project577)
check("577 all distribution files up to date", r.returncode == 0 and f"最新: {len(expected577)}件" in r.stdout,
      r.stdout + r.stderr if r.returncode else "")

new_skill577 = tmp / "tora-project-init-next"
shutil.copytree(skill577, new_skill577, ignore=shutil.ignore_patterns("__pycache__"))
new_scaffold577 = new_skill577 / scaffold_rel577
new_update577 = new_skill577 / "scripts/update_tools.py"
(new_skill577 / "assets/VERSION").write_text("2.7.0\n", encoding="utf-8")
updated577 = "tools/validate.py"
added577 = "tools/new_tool.py"
edited577 = "tools/build.py"
restored577 = "_templates/requirement.yaml"
retired577 = "tools/impact.py"
with (new_scaffold577 / updated577).open("ab") as file577:
    file577.write(b"\n# New upstream version\n")
(new_scaffold577 / added577).write_bytes(b"# New upstream tool\n")
(new_scaffold577 / retired577).unlink()
with (yaml577 / edited577).open("ab") as file577:
    file577.write(b"\n# Local change\n")
(yaml577 / restored577).unlink()
item577 = yaml577 / "requirements/auth/REQ-AUTH-001.yaml"
item577.parent.mkdir(parents=True)
shutil.copyfile(EXAMPLE / "specs/yaml/requirements/auth/REQ-AUTH-001.yaml", item577)
protected577 = (item577, yaml577 / "_project/glossary.yaml", yaml577 / "_project/project.yaml")
for path577 in protected577:
    with path577.open("ab") as file577:
        file577.write(b"\n# Preserve this project data\n")
before577 = snapshot577(project577)
r = run(new_update577, project577)
check("577 dry run reports updates, local changes, additions, missing and retired files",
      r.returncode == 1 and f"記録されている版: {version577}" in r.stdout and "現在の版: 2.7.0" in r.stdout
      and section577(r.stdout, "更新可能") == [updated577]
      and section577(r.stdout, "利用先で変更済み") == [edited577]
      and section577(r.stdout, "新規追加") == [added577]
      and section577(r.stdout, "欠落（利用先で削除済み）") == [restored577]
      and section577(r.stdout, "配布終了") == [retired577], r.stdout + r.stderr if r.stderr else "")
check("577 dry run leaves all project files unchanged", snapshot577(project577) == before577)

r = run(new_update577, project577, "--apply")
copied577 = (updated577, added577, restored577)
check("577 apply updates, adds and restores the reported files",
      r.returncode == 1 and set(section577(r.stdout, "適用したファイル")) == set(copied577)
      and all((yaml577 / rel).is_file() and (yaml577 / rel).read_bytes() == (new_scaffold577 / rel).read_bytes()
              for rel in copied577), r.stderr)
check("577 apply leaves the local edit, retired tool and project data unchanged",
      all(path.read_bytes() == before577[path.relative_to(project577)]
          for path in (*protected577, yaml577 / edited577, yaml577 / retired577)))
after577 = json.loads(manifest577.read_bytes()) if manifest577.is_file() else {}
new_expected577 = expected577.copy()
new_expected577.pop(retired577)
new_expected577.update({rel: digest577(new_scaffold577 / rel) for rel in copied577})
check("577 apply updates manifest version and hashes while retaining the local edit's recorded hash",
      after577 == {"format": 1, "version": "2.7.0", "files": new_expected577, "unrecorded": []})
r = run(new_update577, project577)
check("577 only the local edit remains after updating",
      r.returncode == 1 and section577(r.stdout, "利用先で変更済み") == [edited577]
      and not any(heading in r.stdout for heading in ("更新可能", "新規追加", "欠落", "配布終了")), r.stderr)
(yaml577 / edited577).write_bytes((new_scaffold577 / edited577).read_bytes())
r = run(new_update577, project577, "--apply")
check("577 apply exits successfully when no local edit remains", r.returncode == 0, r.stderr)

manifest577.unlink(missing_ok=True)
(yaml577 / updated577).write_bytes(b"# Old upstream version\n")
(yaml577 / restored577).unlink(missing_ok=True)
legacy577 = snapshot577(project577)
for args577 in ((), ("--apply",)):
    r = run(new_update577, project577, *args577)
    check(f"577 legacy project only shows differences {args577}",
          r.returncode == 1 and set(section577(r.stdout, "差分あり（配布時のハッシュ不明）"))
          == {updated577, restored577} and "書き込み" in r.stdout
          and snapshot577(project577) == legacy577 and not manifest577.exists(), r.stderr)
for bad_manifest577 in (b"\xff", b'{"format":true,"version":"2.6.0","files":{}}',
                        b'{"format":1,"version":"2.6.0","files":{"tools/validate.py":"invalid"}}'):
    manifest577.write_bytes(bad_manifest577)
    legacy577 = snapshot577(project577)
    r = run(new_update577, project577, "--apply")
    check(f"577 invalid manifest leaves the project unchanged {bad_manifest577!r}",
          r.returncode == 1 and "差分あり（配布時のハッシュ不明）" in r.stdout
          and snapshot577(project577) == legacy577, r.stderr)

existing577 = tmp / "distribution-existing"
existing_yaml577 = existing577 / "specs/yaml"
existing_tool577 = existing_yaml577 / edited577
existing_tool577.parent.mkdir(parents=True)
existing_tool577.write_bytes(b"# Tool customized before init\n")
shutil.copyfile(scaffold577 / updated577, existing_yaml577 / updated577)
r = run(INIT, existing577)
existing_manifest577 = existing_yaml577 / manifest_rel577
partial577 = json.loads(existing_manifest577.read_bytes()) if existing_manifest577.is_file() else {}
check("577 init omits a preexisting local edit from the manifest",
      r.returncode == 0 and existing_tool577.read_bytes() == b"# Tool customized before init\n"
      and partial577.get("files") == {rel: value for rel, value in expected577.items() if rel != edited577}
      and partial577.get("unrecorded") == [edited577], r.stderr)
if existing_manifest577.is_file():
    before_manifest577 = existing_manifest577.read_bytes()
    r = run(INIT, existing577)
    check("577 repeated init skips an existing manifest",
          r.returncode == 0 and existing_manifest577.read_bytes() == before_manifest577
          and "tools/tora-distribution.json" in r.stdout.partition("skipped (already exists):")[2], r.stderr)
    r = run(update577, existing577, "--apply")
    check("577 apply never establishes a baseline for a local edit with no recorded hash",
          r.returncode == 1 and section577(r.stdout, "利用先で変更済み") == [edited577]
          and existing_tool577.read_bytes() == b"# Tool customized before init\n"
          and existing_manifest577.read_bytes() == before_manifest577, r.stderr)
if existing_manifest577.is_file():
    existing_tool577.unlink()
    r = run(update577, existing577)
    check("577 deleted unrecorded file is not reported as an addition",
          r.returncode == 1 and section577(r.stdout, "新規追加") == []
          and section577(r.stdout, "記録なし（配布時の内容不明のため自動では触らない）") == [edited577],
          r.stdout + r.stderr)
    r = run(update577, existing577, "--apply")
    check("577 apply does not restore a deleted unrecorded file",
          r.returncode == 1 and not existing_tool577.exists()
          and json.loads(existing_manifest577.read_bytes()).get("unrecorded") == [edited577], r.stderr)
    retired_skill577 = tmp / "tora-project-init-retired"
    shutil.copytree(skill577, retired_skill577, ignore=shutil.ignore_patterns("__pycache__"))
    (retired_skill577 / scaffold_rel577 / edited577).unlink()
    r = run(retired_skill577 / "scripts/update_tools.py", existing577, "--apply")
    check("577 unrecorded record survives a version without the file",
          r.returncode == 0
          and json.loads(existing_manifest577.read_bytes()).get("unrecorded") == [edited577],
          r.stdout + r.stderr)
    r = run(update577, existing577, "--apply")
    check("577 re-distributed unrecorded file is still not restored",
          r.returncode == 1 and not existing_tool577.exists(), r.stdout + r.stderr)

# A project recorded at a newer version must not be rolled back by an older skill.
downgrade577 = tmp / "distribution-downgrade"
r = run(INIT, downgrade577)
down_yaml577 = downgrade577 / "specs/yaml"
down_manifest577 = down_yaml577 / manifest_rel577
down_record577 = json.loads(down_manifest577.read_bytes())
down_record577["version"] = "99.0.0"
old_tool577 = b"# Tool from the newer distribution\n"
(down_yaml577 / updated577).write_bytes(old_tool577)
down_record577["files"][updated577] = "sha256:" + hashlib.sha256(old_tool577).hexdigest()
down_manifest577.write_text(json.dumps(down_record577, ensure_ascii=False, sort_keys=True, indent=2) + "\n",
                            encoding="utf-8")
down_before577 = snapshot577(downgrade577)
r = run(update577, downgrade577)
check("577 newer recorded version warns on check",
      r.returncode == 1 and "記録されている版が現在の版より新しい" in r.stdout
      and snapshot577(downgrade577) == down_before577, r.stdout + r.stderr)
r = run(update577, downgrade577, "--apply")
check("577 apply from an older skill does not roll back the distribution",
      r.returncode == 1 and snapshot577(downgrade577) == down_before577, r.stdout + r.stderr)
check("577 skill document explains exit codes",
      "終了コード" in (skill577 / "SKILL.md").read_text(encoding="utf-8"))
r = run(update577, tmp / "distribution-missing")
check("577 missing project specs/yaml is an error", r.returncode == 2 and "specs/yaml" in r.stdout + r.stderr,
      r.stderr if r.returncode != 2 else "")

# 253. Issue #578: test coverage is classified by TEST status in
# validate, checkup and the viewing HTML with the same four-way
#判定 (承認済みあり / 下書きのみ / 廃止済みのみ / TEST未接続).
# Review counts as draft, a deprecated TEST never counts as
# reached, and the classification stays a warning/display so
# draft-phase generation is not stopped.
def _coverage578(name, mutate):
    c = tmp / name
    shutil.copytree(EXAMPLE, c, ignore=shutil.ignore_patterns("__pycache__"))
    mutate(c)
    v = run(VAL / "validate.py", c / "specs")
    cu = run(VAL / "checkup.py", c / "specs")
    sec = cu.stdout.split("## 承認済みテストに届いていない項目", 1)[-1].split("## ", 1)[0] \
        if "## 承認済みテストに届いていない項目" in cu.stdout else ""
    return c, v, cu, sec

def _set_test_status578(status):
    def mutate(c):
        for f in (c / "specs/yaml/tests").rglob("*.yaml"):
            text = f.read_text(encoding="utf-8").replace("status: approved", f"status: {status}")
            if status in ("draft", "review"):
                text = re.sub(r"^approved_(by|at|hash):.*\n", "", text, flags=re.M)
            f.write_text(text, encoding="utf-8")
    return mutate

for _status578, _label578 in (("approved", "承認済みあり"), ("draft", "下書きのみ"),
                              ("review", "下書きのみ"), ("deprecated", "廃止済みのみ")):
    _c578, _v578, _cu578, _sec578 = _coverage578(f"coverage578-{_status578}",
                                                 _set_test_status578(_status578))
    _spec_line578 = [line for line in _v578.stdout.splitlines()
                     if "SPEC-AUTH-002:" in line and "test coverage" in line]
    _spec_row578 = [line for line in _sec578.splitlines() if "SPEC-AUTH-002" in line]
    if _label578 == "承認済みあり":
        _ok578 = _v578.returncode == 0 and not _spec_line578 and not _spec_row578
    else:
        _ok578 = (_v578.returncode == 0 and len(_spec_line578) == 1
                  and f"test coverage: {_label578}" in _spec_line578[0]
                  and len(_spec_row578) == 1 and f"| {_label578} |" in _spec_row578[0])
    check(f"578 validate/checkup agree on {_status578} TEST coverage ({_label578})",
          _ok578, (_v578.stdout + _sec578)[-400:] if not _ok578 else "")

# Mixed statuses: draft+deprecated is 下書きのみ, approved+deprecated
# is 承認済みあり (the priority order shared by all three places).
def _link_test001578(c):
    spec = c / "specs/yaml/specifications/common/auth/SPEC-AUTH-002.yaml"
    spec.write_text(spec.read_text(encoding="utf-8").replace(
        "TEST-AUTH-002, PERM-AUTH-001", "TEST-AUTH-002, TEST-AUTH-001, PERM-AUTH-001"),
        encoding="utf-8")

def _mixed578(c):
    _set_test_status578("draft")(c)
    _link_test001578(c)
    f = c / "specs/yaml/tests/auth/TEST-AUTH-002.yaml"
    f.write_text(f.read_text(encoding="utf-8").replace("status: draft", "status: deprecated"),
                 encoding="utf-8")
_c578, _v578, _cu578, _sec578 = _coverage578("coverage578-mixed-draft", _mixed578)
check("578 draft+deprecated TESTs are 下書きのみ",
      _v578.returncode == 0
      and "SPEC-AUTH-002: approved specification has only draft/review downstream test(s) (test coverage: 下書きのみ" in _v578.stdout
      and any("SPEC-AUTH-002" in line and "| 下書きのみ |" in line for line in _sec578.splitlines()),
      _v578.stdout[-400:])
def _mixed_approved578(c):
    _link_test001578(c)
    f = c / "specs/yaml/tests/auth/TEST-AUTH-002.yaml"
    f.write_text(f.read_text(encoding="utf-8").replace("status: approved", "status: deprecated"),
                 encoding="utf-8")
_c578, _v578, _cu578, _sec578 = _coverage578("coverage578-mixed-approved", _mixed_approved578)
check("578 approved+deprecated TESTs are 承認済みあり",
      _v578.returncode == 0
      and not [line for line in _v578.stdout.splitlines()
               if "SPEC-AUTH-002:" in line and "test coverage" in line]
      and "SPEC-AUTH-002" not in _sec578,
      _v578.stdout[-400:])

# No TEST connected at all is TEST未接続 in validate and checkup.
def _unconnected578(c):
    dep = c / "specs/yaml/deployments/auth/DEP-AUTH-001.yaml"
    dep.write_text(dep.read_text(encoding="utf-8").replace("downstream: [TEST-AUTH-004]",
                                                           "downstream: []"), encoding="utf-8")
    test = c / "specs/yaml/tests/auth/TEST-AUTH-004.yaml"
    test.write_text(test.read_text(encoding="utf-8").replace("upstream: [DEP-AUTH-001]",
                                                             "upstream: []"), encoding="utf-8")
_c578, _v578, _cu578, _sec578 = _coverage578("coverage578-unconnected", _unconnected578)
check("578 unconnected TEST is TEST未接続",
      _v578.returncode == 0
      and "DEP-AUTH-001: approved specification has no downstream test (test coverage: TEST未接続" in _v578.stdout
      and any("DEP-AUTH-001" in line and "| TEST未接続 |" in line for line in _sec578.splitlines()),
      _v578.stdout[-400:])

# Deprecated-only also drops テスト仕様 from the behavior-coverage
# reached types in checkup.
_cu578 = run(VAL / "checkup.py", tmp / "coverage578-deprecated" / "specs")
_beh578 = _cu578.stdout.split("## 振る舞いの関係の網羅", 1)[-1].split("## ", 1)[0]
check("578 deprecated TEST is not a reached type in behavior coverage",
      any("SPEC-AUTH-002" in line and line.rstrip().endswith("テスト仕様 |")
          for line in _beh578.splitlines()),
      _beh578[-400:])

# The viewing HTML must agree on the same inputs: execute the
# generated page's JavaScript (matrixPage and digestPage) under
# node with a minimal DOM stub, and compare the rendered判定 for
# each fixture above. Without node, fall back to checking the
# classification function's priority order in the source.
_h578 = (BLD / "build_html.py").read_text(encoding="utf-8")
_fn578 = _h578.split("function testCoverage(tests) {", 1)[-1].split("\n}", 1)[0] \
    if "function testCoverage(tests) {" in _h578 else ""
_order578 = [_fn578.find(f'"{label}"') for label in
             ("承認済みあり", "下書きのみ", "廃止済みのみ", "TEST未接続")]
check("578 viewing HTML shares the four-way test coverage判定",
      _order578 == sorted(_order578) and all(pos >= 0 for pos in _order578)
      and 't.status === "approved"' in _fn578
      and 't.status !== "deprecated"' in _fn578
      and "const state = testCoverage(tests);" in _h578
      and _h578.count("testCoverage(tests)[1]") == 2
      and 'prefix(id) === "TEST" && byId[id].status !== "deprecated"' not in _h578
      and "承認済みTESTが無い承認済み要件だけ表示" in _h578)

_node578 = shutil.which("node")
_harness578 = tmp / "coverage578-harness.js"
_harness578.write_text(
    'const fs = require("fs");\n'
    'const el = () => ({addEventListener() {}, textContent: "", innerHTML: "", value: "",\n'
    '  dataset: {}, style: {},\n'
    '  classList: {add() {}, remove() {}, toggle() {}, contains: () => false}});\n'
    'const els = {};\n'
    'global.document = {documentElement: {dataset: {}},\n'
    '  getElementById: id => els[id] || (els[id] = el()), querySelectorAll: () => [], querySelector: () => null};\n'
    'global.localStorage = {getItem: () => null, setItem() {}};\n'
    'global.matchMedia = () => ({matches: false});\n'
    'global.location = {hash: ""};\n'
    'global.window = {addEventListener() {}, scrollTo() {}};\n'
    'global.addEventListener = () => {};\n'
    'const html = fs.readFileSync(process.argv[2], "utf-8");\n'
    'const script = html.split("<script>")[1].split("</script>")[0];\n'
    'console.log(eval(script + "\\n;JSON.stringify({matrix: matrixPage(), digest: digestPage()})"));\n',
    encoding="utf-8")

def _render578(specs_dir):
    """(matrix_html, digest_html) rendered by the generated page's JS,
    or None when node is unavailable or rendering fails."""
    if not _node578:
        return None
    r = run(BLD / "build_html.py", specs_dir)
    page = specs_dir / "html/index.html"
    if r.returncode != 0 or not page.is_file():
        return None
    r = subprocess.run([_node578, str(_harness578), str(page)],
                       capture_output=True, text=True)
    if r.returncode != 0:
        print("  node render failed:", r.stderr[-300:])
        return None
    try:
        rendered = json.loads(r.stdout)
    except ValueError:
        return None
    return rendered["matrix"], rendered["digest"]

def _row578(page_html, item_id):
    # Only table-row chunks (the page header chunk also mentions IDs
    # in lists, and must not be mistaken for the row).
    for row in page_html.split("<tr"):
        if (row.startswith(">") or row.startswith(" data-gap")) and item_id in row:
            return row
    return ""

for _status578, _label578 in (("approved", "承認済みあり"), ("draft", "下書きのみ"),
                              ("review", "下書きのみ"), ("deprecated", "廃止済みのみ")):
    _rendered578 = _render578(tmp / f"coverage578-{_status578}" / "specs")
    if _rendered578 is None:
        check(f"578 matrix判定 for {_status578} TESTs (node unavailable, structural only)",
              _node578 is None)
        continue
    _matrix_row578 = _row578(_rendered578[0], "REQ-AUTH-002")
    check(f"578 matrix判定 agrees for {_status578} TESTs ({_label578})",
          f">{_label578}</span>" in _matrix_row578, _matrix_row578[-300:])

# Mixed statuses in the matrix: draft+deprecated is 下書きのみ and
# approved+deprecated is 承認済みあり, as in validate/checkup above.
for _name578, _label578 in (("coverage578-mixed-draft", "下書きのみ"),
                            ("coverage578-mixed-approved", "承認済みあり")):
    _rendered578 = _render578(tmp / _name578 / "specs")
    if _rendered578 is None:
        check(f"578 matrix判定 for {_name578} (node unavailable, structural only)",
              _node578 is None)
        continue
    _matrix_row578 = _row578(_rendered578[0], "REQ-AUTH-002")
    check(f"578 matrix判定 agrees for {_name578} ({_label578})",
          f">{_label578}</span>" in _matrix_row578, _matrix_row578[-300:])

# No TEST connected anywhere: validate, checkup and the matrix all
# say TEST未接続 for the same input.
def _all_unconnected578(c):
    for f in (c / "specs/yaml").rglob("*.yaml"):
        lines = []
        for line in f.read_text(encoding="utf-8").splitlines():
            if "downstream:" in line:
                line = re.sub(r"TEST-[A-Z]+-\d+,?\s*", "", line).replace(",]", "]")
            lines.append(line)
        f.write_text("\n".join(lines) + "\n", encoding="utf-8")
_c578, _v578, _cu578, _sec578 = _coverage578("coverage578-all-unconnected",
                                             _all_unconnected578)
_rendered578 = _render578(_c578 / "specs")
_matrix_ok578 = (_node578 is None if _rendered578 is None
                 else ">TEST未接続</span>" in _row578(_rendered578[0], "REQ-AUTH-002"))
check("578 all-unconnected TESTs are TEST未接続 in validate/checkup/matrix",
      _v578.returncode == 0
      and "SPEC-AUTH-002: approved specification has no downstream test (test coverage: TEST未接続" in _v578.stdout
      and any("SPEC-AUTH-002" in line and "| TEST未接続 |" in line
              for line in _sec578.splitlines())
      and _matrix_ok578,
      _v578.stdout[-400:])

# The confirmation digest shows the same判定 for a pending
# specification, including a TEST reached only through design
# (transitive, like validate/checkup).
for _status578, _label578 in (("approved", "承認済みあり"), ("draft", "下書きのみ"),
                              ("deprecated", "廃止済みのみ")):
    _c578 = tmp / f"coverage578-digest-{_status578}"
    shutil.copytree(tmp / f"coverage578-{_status578}", _c578,
                    ignore=shutil.ignore_patterns("__pycache__", "html"))
    _spec578 = _c578 / "specs/yaml/specifications/common/auth/SPEC-AUTH-002.yaml"
    _text578 = _spec578.read_text(encoding="utf-8").replace("status: approved", "status: draft")
    _text578 = re.sub(r"^approved_(by|at|hash):.*\n", "", _text578, flags=re.M)
    # Drop the direct TEST link: coverage must still be found
    # through DES-AUTH-001, as validate/checkup would find it.
    _text578 = _text578.replace("TEST-AUTH-002, PERM-AUTH-001", "PERM-AUTH-001")
    _spec578.write_text(_text578, encoding="utf-8")
    _rendered578 = _render578(_c578 / "specs")
    if _rendered578 is None:
        check(f"578 digest判定 for {_status578} TESTs (node unavailable, structural only)",
              _node578 is None)
        continue
    _digest_row578 = _row578(_rendered578[1], "SPEC-AUTH-002")
    if _label578 == "承認済みあり":
        _ok578 = bool(_digest_row578) and "カバーの欠け" not in _digest_row578
    else:
        _ok578 = f"テスト到達は「{_label578}」です（カバーの欠け）" in _digest_row578
    check(f"578 digest判定 agrees for {_status578} TESTs ({_label578})",
          _ok578, _digest_row578[-300:])

# A malformed TEST status is a schema error, not a crash (#578
# review): validate must still print its result and exit 1.
def _bad_status578(c):
    f = c / "specs/yaml/tests/auth/TEST-AUTH-002.yaml"
    f.write_text(f.read_text(encoding="utf-8").replace("status: approved",
                                                       "status: [draft]"),
                 encoding="utf-8")
_c578, _v578, _cu578, _sec578 = _coverage578("coverage578-bad-status", _bad_status578)
check("578 malformed TEST status is a schema error, not a crash",
      _v578.returncode == 1 and "schema" in _v578.stdout
      and "Traceback" not in _v578.stdout + _v578.stderr,
      (_v578.stdout + _v578.stderr)[-400:])


# 254. Issue #579: generated pages open with the summary and read
# in a fixed per-type order. The Markdown contents list moves
# after 概要 and only long pages (eight or more sections) get
# one; the viewing HTML orders each item page by type instead of
# YAML key order, puts the diagram with the field it draws, and
# labels every heading in Japanese.
_sp579 = (EXAMPLE / "specs/markdown/specifications/common/auth/SPEC-AUTH-002.md").read_text(encoding="utf-8")
_ops579 = (EXAMPLE / "specs/markdown/operations/auth/OPS-AUTH-001.md").read_text(encoding="utf-8")
_req579 = (EXAMPLE / "specs/markdown/requirements/auth/REQ-AUTH-002.md").read_text(encoding="utf-8")
check("579 markdown toc after summary, omitted on short pages",
      0 <= _sp579.index("## 概要") < _sp579.index("## 目次") < _sp579.index("## 基本情報")
      and "## 目次" not in _ops579 and "## 目次" not in _req579,
      _sp579[:300])

_h579 = (BLD / "build_html.py").read_text(encoding="utf-8")
_label_seg579 = _h579.split("const FIELD_LABEL = {", 1)[-1].split("};", 1)[0]
_labels579 = dict(re.findall(r'(?:^|[,{\n])([a-z_0-9]+):"([^"]*)"', _label_seg579))
_schema_keys579 = set()
for _schema579 in (SKILLS / "tora-project-init/assets/scaffold/specs/yaml/_schemas").glob("*.json"):
    def _walk579(x):
        if isinstance(x, dict):
            if isinstance(x.get("properties"), dict):
                _schema_keys579.update(x["properties"])
            for _v in x.values():
                _walk579(_v)
        elif isinstance(x, list):
            for _v in x:
                _walk579(_v)
    _walk579(json.loads(_schema579.read_text(encoding="utf-8")))
import ast as _ast579
_known579 = set()
for _node579 in _ast579.parse((VAL / "validate.py").read_text(encoding="utf-8")).body:
    if isinstance(_node579, _ast579.Assign) and getattr(_node579.targets[0], "id", "") in ("_COMMON_FIELDS", "_KNOWN_FIELDS"):
        _val579 = _ast579.literal_eval(_node579.value)
        _known579 |= _val579 if isinstance(_val579, set) else set().union(*_val579.values())
check("579 html headings are Japanese for every schema field",
      _labels579.get("targets") == "対象"
      and _labels579.get("trigger_condition") == "開始・観測条件"
      and _labels579.get("action") == "行うこと"
      and _labels579.get("confirm") == "確認すること"
      and _labels579.get("contract") == "契約"
      and '"contract"' in _h579.split("IF:[", 1)[-1].split("]", 1)[0]
      and _schema_keys579 <= set(_labels579)
      and _known579 <= set(_labels579),
      str(sorted((_schema_keys579 | _known579) - set(_labels579))))

_node579 = shutil.which("node")
_harness579 = tmp / "reading-order579-harness.js"
_harness579.write_text(r'''
const fs = require("fs");
const el = () => ({addEventListener() {}, textContent: "", innerHTML: "", value: "",
  dataset: {}, style: {},
  classList: {add() {}, remove() {}, toggle() {}, contains: () => false}});
const els = {};
global.document = {documentElement: {dataset: {}},
  getElementById: id => els[id] || (els[id] = el()), querySelectorAll: () => [], querySelector: () => null};
global.localStorage = {getItem: () => null, setItem() {}};
global.matchMedia = () => ({matches: false});
global.location = {hash: ""};
global.window = {addEventListener() {}, scrollTo() {}};
global.addEventListener = () => {};
const html = fs.readFileSync(process.argv[2], "utf-8");
const script = html.split("<script>")[1].split("</script>")[0];
console.log(eval(script + "\n;JSON.stringify({headings: Object.fromEntries(items.map(i =>"
  + " [i.id, [...itemPage(i).matchAll(/<h3>([^<]+)<\\/h3>/g)].map(m => m[1])])),"
  + " english: [...items.map(i => itemPage(i)).join(\"\")"
  + ".matchAll(/<(?:h3|dt|th)>([a-z_]+)<\\/(?:h3|dt|th)>/g)].map(m => m[1]),"
  + " pages: Object.fromEntries(['DDES-AUTH-001','SCR-AUTH-001','IF-AUTH-001']"
  + ".map(id => [id, itemPage(byId[id])]))})"));
''', encoding="utf-8")

def _render579(specs_dir):
    """({item id: [section headings]}, [untranslated headings])
    rendered by the generated page's JS, or None without node."""
    if not _node579:
        return None
    r = run(BLD / "build_html.py", specs_dir)
    page = specs_dir / "html/index.html"
    if r.returncode != 0 or not page.is_file():
        return None
    r = subprocess.run([_node579, str(_harness579), str(page)],
                       capture_output=True, text=True)
    if r.returncode != 0:
        print("  node render failed:", r.stderr[-300:])
        return None
    try:
        rendered = json.loads(r.stdout)
    except ValueError:
        return None
    return rendered["headings"], rendered["english"], rendered["pages"]

def _subseq579(headings, wanted):
    pos = [headings.index(w) if w in headings else -1 for w in wanted]
    return all(p >= 0 for p in pos) and pos == sorted(pos)

_c579 = tmp / "reading-order579"
shutil.copytree(EXAMPLE, _c579, ignore=shutil.ignore_patterns("__pycache__", "html"))
_rendered579 = _render579(_c579 / "specs")
if _rendered579 is None:
    check("579 html reading order per type (node unavailable, structural only)",
          _node579 is None and "const FIELD_ORDER = {" in _h579
          and "DIAGRAM_FIELD" in _h579)
else:
    _heads579, _english579, _pages579 = _rendered579
    check("579 html reading order per type",
          _subseq579(_heads579["SPEC-AUTH-002"],
                     ["概要", "事前条件", "入力", "出力", "業務ルール", "例外処理", "共通パラメータ"])
          and _subseq579(_heads579["IF-AUTH-001"],
                         ["概要", "メソッド", "パス", "認証", "リクエスト", "レスポンス",
                          "図", "参加システム", "配送の保証", "ライフサイクル"])
          and _subseq579(_heads579["OPS-AUTH-001"],
                         ["概要", "対象", "開始・観測条件", "前提と必要権限", "手順",
                          "完了判定", "エスカレーション"])
          and _heads579["IF-AUTH-001"].index("図") > _heads579["IF-AUTH-001"].index("概要")
          and "関数" in _heads579["DDES-AUTH-001"]
          and _subseq579(re.findall(r"<th>([^<]+)</th>", _pages579["DDES-AUTH-001"]),
                         ["名前", "引数", "戻り値", "例外処理", "手順"])
          and _subseq579(re.findall(r"<th>([^<]+)</th>", _pages579["SCR-AUTH-001"]),
                         ["きっかけ", "遷移先"])
          and "<th>役割</th>" in _pages579["IF-AUTH-001"]
          and not _english579,
          str({k: _heads579[k] for k in ("SPEC-AUTH-002", "IF-AUTH-001", "OPS-AUTH-001")})
          + str(_english579))

    # Reversing the YAML key order must not change the page order.
    import yaml as _yaml579
    _c579b = tmp / "reading-order579-shuffled"
    shutil.copytree(EXAMPLE, _c579b, ignore=shutil.ignore_patterns("__pycache__", "html"))
    for _rel579 in ("specs/yaml/specifications/common/auth/SPEC-AUTH-002.yaml",
                    "specs/yaml/interfaces/IF-AUTH-001.yaml",
                    "specs/yaml/operations/auth/OPS-AUTH-001.yaml"):
        _f579 = _c579b / _rel579
        _data579 = _yaml579.safe_load(_f579.read_text(encoding="utf-8"))
        _reversed579 = {k: _data579[k] for k in reversed(list(_data579))}
        _f579.write_text(_yaml579.safe_dump(_reversed579, allow_unicode=True,
                                            sort_keys=False), encoding="utf-8")
    _c579c = tmp / "reading-order579-toc"
    shutil.copytree(EXAMPLE, _c579c, ignore=shutil.ignore_patterns("__pycache__", "html"))
    _spec579 = _c579c / "specs/yaml/specifications/common/auth/SPEC-AUTH-002.yaml"
    _text579 = _spec579.read_text(encoding="utf-8")
    _text579 = re.sub(r"^description:.*$", "description: |\n  概要の本文。\n\n  ## 補足\n\n  補足の本文。\n\n  #### 詳細\n\n  詳細の本文。\n\n  #### 目次\n\n  目次という見出しの本文。\n\n  ~~~\n  ## コード内の見出し\n  ~~~",
                      _text579, count=1, flags=re.M)
    _text579 = _text579.replace("status: approved", "status: draft")
    _text579 = re.sub(r"^approved_(by|at|hash):.*\n", "", _text579, flags=re.M)
    _spec579.write_text(_text579, encoding="utf-8")
    _r579 = run(BLD / "build.py", _c579c / "specs")
    _md579 = (_c579c / "specs/markdown/specifications/common/auth/SPEC-AUTH-002.md").read_text(encoding="utf-8") \
        if _r579.returncode == 0 else ""
    check("579 markdown toc after a structured summary",
          _r579.returncode == 0
          and 0 <= _md579.index("## 補足") < _md579.index("詳細の本文") < _md579.index("## 目次") < _md579.index("## 基本情報")
          and "- [コード内の見出し]" not in _md579
          and "- [目次](#目次)" in _md579,
          (_r579.stdout + _r579.stderr)[-300:] if _r579.returncode else _md579[:400])

    _shuffled579 = _render579(_c579b / "specs")
    check("579 html order does not depend on YAML key order",
          _shuffled579 is not None
          and all(_shuffled579[0][_id579] == _heads579[_id579]
                  for _id579 in ("SPEC-AUTH-002", "IF-AUTH-001", "OPS-AUTH-001")),
          str(_shuffled579[0].get("IF-AUTH-001") if _shuffled579 else None))

# 255. Issue #580: registry definitions carry stable anchors and
# references land on the definition itself; the viewing HTML
# expands referenced registry content (parameter values, error
# messages) from the registry, so changing a registry value and
# regenerating changes the expansion with no item edit.
_gen580 = EXAMPLE / "specs/markdown"
_params580 = (_gen580 / "_project/params.md").read_text(encoding="utf-8")
_gloss580 = (_gen580 / "_project/glossary.md").read_text(encoding="utf-8")
_spec580 = (_gen580 / "specifications/common/auth/SPEC-AUTH-002.md").read_text(encoding="utf-8")
_job580 = (_gen580 / "jobs/auth/JOB-AUTH-002.md").read_text(encoding="utf-8")
check("580 markdown registry anchors and definition links",
      '<a id="auth-lock_minutes"></a>auth.lock_minutes' in _params580
      and '<a id="アカウントロック"></a>アカウントロック' in _gloss580
      and all('<a id="' in (_gen580 / f"_project/{_n}.md").read_text(encoding="utf-8")
              for _n in ("glossary", "params", "errors", "logs", "systems",
                         "metrics", "calendars", "design"))
      and "| [auth.lock_minutes](../../../_project/params.md#auth-lock_minutes) | 30 | 分 | アカウントロックの継続時間 |" in _spec580
      and "[ロック](../../../_project/glossary.md#アカウントロック)" in _spec580
      and "[jp-business](../../_project/calendars.md#jp-business)（日本の営業日カレンダー（2026年））" in _job580,
      _params580[:300])

_node580 = shutil.which("node")
_harness580 = tmp / "registry-anchor580-harness.js"
tmp.mkdir(exist_ok=True)
_harness580.write_text(r'''
const fs = require("fs");
const el = () => ({addEventListener() {}, textContent: "", innerHTML: "", value: "",
  dataset: {}, style: {},
  classList: {add() {}, remove() {}, toggle() {}, contains: () => false}});
const els = {};
global.document = {documentElement: {dataset: {}},
  getElementById: id => (id === "gap-only" || id === "graph-req") ? null
    : (els[id] || (els[id] = el())),
  querySelectorAll: () => [], querySelector: () => null};
global.localStorage = {getItem: () => null, setItem() {}};
global.matchMedia = () => ({matches: false});
global.location = {hash: ""};
global.window = {addEventListener() {}, scrollTo() {}};
global.addEventListener = () => {};
const html = fs.readFileSync(process.argv[2], "utf-8");
const script = html.split("<script>")[1].split("</script>")[0];
console.log(eval(script + "\n;JSON.stringify({"
  + "spec: itemPage(byId['SPEC-AUTH-002']),"
  + "job: itemPage(byId['JOB-AUTH-002']),"
  + "params: registryPage('params', 'auth.lock_minutes'),"
  + "glossary: registryPage('glossary', 'アカウントロック'),"
  + "gloss: glossHtml('UUIDを発行し、IDを保存する。件数 < 5。', new Set()),"
  + "routed: (() => { location.hash = '#_registry/params/auth.lock_minutes';"
  + " route(); return els.main.innerHTML; })()})"));
''', encoding="utf-8")

def _render580(specs_dir):
    """Item and registry pages rendered by the generated page's
    JS, or None without node."""
    if not _node580:
        return None
    r = run(BLD / "build_html.py", specs_dir)
    page = specs_dir / "html/index.html"
    if r.returncode != 0 or not page.is_file():
        return None
    r = subprocess.run([_node580, str(_harness580), str(page)],
                       capture_output=True, text=True)
    if r.returncode != 0:
        print("  node render failed:", r.stderr[-300:])
        return None
    try:
        return json.loads(r.stdout)
    except ValueError:
        return None

_c580 = tmp / "registry-anchor580"
shutil.copytree(EXAMPLE, _c580, ignore=shutil.ignore_patterns("__pycache__", "html"))
_pages580 = _render580(_c580 / "specs")
if _pages580 is None:
    _h580 = (BLD / "build_html.py").read_text(encoding="utf-8")
    check("580 html expanded registry values (node unavailable, structural only)",
          _node580 is None and "function regRefHtml" in _h580
          and "registryHref" in _h580 and "reg-target" in _h580)
else:
    import urllib.parse as _url580
    _gloss_href580 = "#_registry/glossary/" + _url580.quote("アカウントロック")
    check("580 html expanded registry values and definition links",
          'href="#_registry/params/auth.lock_minutes"' in _pages580["spec"]
          and "<td data-label=\"値\">30</td><td data-label=\"単位\">分</td><td data-label=\"説明\">アカウントロックの継続時間</td>" in _pages580["spec"]
          and 'href="#_registry/errors/E-AUTH-003"' in _pages580["spec"]
          and "ロックを解除する権限がありません" in _pages580["spec"]
          and 'href="#_registry/logs/auth.lock_released"' in _pages580["spec"]
          and f'href="{_gloss_href580}"' in _pages580["spec"]
          and 'href="#_registry/calendars/jp-business"' in _pages580["job"]
          and "日本の営業日カレンダー（2026年）" in _pages580["job"]
          and 'data-reg-entry="auth.lock_minutes" class="reg-target"' in _pages580["params"]
          and 'data-reg-entry="アカウントロック" class="reg-target"' in _pages580["glossary"]
          and 'data-reg-entry="auth.lock_minutes" class="reg-target"' in _pages580["routed"],
          _pages580["spec"][-500:])

    # Changing the registry value alone must change both the
    # Markdown table and the HTML expansion on regeneration.
    _p580 = _c580 / "specs/yaml/_project/params.yaml"
    _p580.write_text(_p580.read_text(encoding="utf-8").replace("value: 30", "value: 45"),
                     encoding="utf-8")
    _r580 = run(BLD / "build.py", _c580 / "specs")
    _md580 = (_c580 / "specs/markdown/specifications/common/auth/SPEC-AUTH-002.md") \
        .read_text(encoding="utf-8") if _r580.returncode == 0 else ""
    _pages580b = _render580(_c580 / "specs") if _r580.returncode == 0 else None
    check("580 expanded value follows the registry",
          _r580.returncode == 0
          and "| [auth.lock_minutes](../../../_project/params.md#auth-lock_minutes) | 45 | 分 |" in _md580
          and _pages580b is not None
          and "<td data-label=\"値\">45</td><td data-label=\"単位\">分</td>" in _pages580b["spec"]
          and "<td data-label=\"値\">30</td>" not in _pages580b["spec"],
          (_r580.stdout + _r580.stderr)[-300:] if _r580.returncode else _md580[-400:])

# Keys that fold to the same anchor are numbered, and a reference
# to the second definition links to the numbered anchor.
_c580c = tmp / "registry-anchor580-collision"
shutil.copytree(EXAMPLE, _c580c, ignore=shutil.ignore_patterns("__pycache__", "html"))
_p580c = _c580c / "specs/yaml/_project/params.yaml"
_p580c.write_text(_p580c.read_text(encoding="utf-8")
                  + "  - { name: auth-lock_minutes, value: 99, unit: 分, description: アンカー衝突の確認用 }\n",
                  encoding="utf-8")
_j580c = _c580c / "specs/yaml/jobs/auth/JOB-AUTH-001.yaml"
_jt580c = _j580c.read_text(encoding="utf-8").replace(
    "uses_params: [auth.lock_minutes]",
    "uses_params: [auth.lock_minutes, auth-lock_minutes]")
_jt580c = _jt580c.replace("status: approved", "status: draft")
_jt580c = re.sub(r"^approved_(by|at|hash):.*\n", "", _jt580c, flags=re.M)
_j580c.write_text(_jt580c, encoding="utf-8")
_r580c = run(BLD / "build.py", _c580c / "specs")
_pm580c = (_c580c / "specs/markdown/_project/params.md").read_text(encoding="utf-8") \
    if _r580c.returncode == 0 else ""
_jm580c = (_c580c / "specs/markdown/jobs/auth/JOB-AUTH-001.md").read_text(encoding="utf-8") \
    if _r580c.returncode == 0 else ""
check("580 colliding anchors are numbered and linked",
      _r580c.returncode == 0
      and '<a id="auth-lock_minutes"></a>auth.lock_minutes' in _pm580c
      and '<a id="auth-lock_minutes-2"></a>auth-lock_minutes' in _pm580c
      and "[auth-lock_minutes](../../_project/params.md#auth-lock_minutes-2)" in _jm580c,
      (_r580c.stdout + _r580c.stderr)[-300:] if _r580c.returncode else _pm580c[:300])

# Review round 1: a boolean parameter value displays as a value
# (not as the log audit column's 対象/empty), glossary terms do
# not link inside a longer ASCII word or an HTML entity, and a
# calendar id with several versions shows every version with its
# period, each linked to its own definition.
_c580d = tmp / "registry-anchor580-review1"
shutil.copytree(EXAMPLE, _c580d, ignore=shutil.ignore_patterns("__pycache__", "html"))
_p580d = _c580d / "specs/yaml/_project/params.yaml"
_p580d.write_text(_p580d.read_text(encoding="utf-8").replace("value: 30", "value: false"),
                  encoding="utf-8")
_g580d = _c580d / "specs/yaml/_project/glossary.yaml"
_g580d.write_text(_g580d.read_text(encoding="utf-8")
                  + "  - { term: ID, aliases: [], definition: 識別子。 }\n"
                  + "  - { term: lt, aliases: [], definition: 比較演算子。 }\n",
                  encoding="utf-8")
_cal580d = _c580d / "specs/yaml/_project/calendars.yaml"
_cal580d.write_text(_cal580d.read_text(encoding="utf-8")
                    + '  - { calendar_id: jp-business, version: "2027", name: 日本の営業日カレンダー（2027年）, holidays: 土日と日本の祝日、年末年始（12月29日〜1月3日）, exceptions: なし, valid_from: 2027-01-01, valid_to: 2027-12-31 }\n',
                    encoding="utf-8")
_sp580d = _c580d / "specs/yaml/specifications/common/auth/SPEC-AUTH-002.yaml"
_st580d = _sp580d.read_text(encoding="utf-8").replace(
    "ログイン失敗が5回連続したら30分間アカウントをロックし、ロック中は正しいパスワードでも拒否する。",
    "UUIDを発行し、IDを保存する。")
_st580d = _st580d.replace("status: approved", "status: draft")
_st580d = re.sub(r"^approved_(by|at|hash):.*\n", "", _st580d, flags=re.M)
_sp580d.write_text(_st580d, encoding="utf-8")
_r580d = run(BLD / "build.py", _c580d / "specs")
_md580d = (_c580d / "specs/markdown/specifications/common/auth/SPEC-AUTH-002.md") \
    .read_text(encoding="utf-8") if _r580d.returncode == 0 else ""
_jm580d = (_c580d / "specs/markdown/jobs/auth/JOB-AUTH-002.md") \
    .read_text(encoding="utf-8") if _r580d.returncode == 0 else ""
_pages580d = _render580(_c580d / "specs") if _r580d.returncode == 0 else None
check("580 review1 boolean value, glossary word boundary, calendar versions",
      _r580d.returncode == 0
      and "UUIDを発行し、[ID](../../../_project/glossary.md#id)を保存する。" in _md580d
      and "[日本の営業日カレンダー（2026年）](../../_project/calendars.md#jp-business)（2026-01-01〜2026-12-31）" in _jm580d
      and "[日本の営業日カレンダー（2027年）](../../_project/calendars.md#jp-business-2)（2027-01-01〜2027-12-31）" in _jm580d
      and ((_pages580d is None and _node580 is None)
           or (_pages580d is not None
               and "<td data-label=\"値\">いいえ</td><td data-label=\"単位\">分</td>" in _pages580d["spec"]
               and _pages580d["gloss"].startswith("UUIDを発行し、")
               and '<a href="#_registry/glossary/ID">ID</a>を保存する。件数 &lt; 5。' in _pages580d["gloss"]
               and 'href="#_registry/calendars/jp-business/1"' in _pages580d["job"]
               and 'href="#_registry/calendars/jp-business/2"' in _pages580d["job"])),
      (_r580d.stdout + _r580d.stderr)[-300:] if _r580d.returncode
      else str(_pages580d and _pages580d["gloss"]) + _jm580d[:300])


# 256. Issue #581: land directly on the section you want. A long
# viewing-HTML page (eight or more sections, the Markdown line)
# gets a collapsible page contents list, every section carries a
# direct link (#<item id>/<field>), search results name the
# matched section with a highlighted excerpt and link to that
# section, and every generated Markdown file except the index
# itself links back to the table of contents.
_gen581 = EXAMPLE / "specs/markdown"
_back581 = []
for _md581 in sorted(_gen581.rglob("*.md")):
    if _md581 == _gen581 / "index.md":
        continue
    _m581 = re.search(r"\[← 仕様目次へ戻る\]\(([^)]+)\)",
                      _md581.read_text(encoding="utf-8"))
    _back581.append(bool(_m581)
                    and (_md581.parent / _m581.group(1)).resolve()
                    == (_gen581 / "index.md").resolve())
check("581 markdown files link back to the table of contents",
      len(_back581) >= 40 and all(_back581)
      and "[← 仕様目次へ戻る](../../../index.md)" in
          (_gen581 / "specifications/common/auth/SPEC-AUTH-002.md").read_text(encoding="utf-8")
      and "[← 仕様目次へ戻る](../index.md)" in
          (_gen581 / "_project/params.md").read_text(encoding="utf-8")
      and "[← 仕様目次へ戻る](../../index.md)" in
          (_gen581 / "_project/changes/2026-11-20-lock-policy-review.md").read_text(encoding="utf-8")
      and "仕様目次へ戻る" not in (_gen581 / "index.md").read_text(encoding="utf-8"),
      str(_back581))

_node581 = shutil.which("node")
_harness581 = tmp / "html-nav581-harness.js"
tmp.mkdir(exist_ok=True)
_harness581.write_text(r"""
const fs = require("fs");
const el = () => ({addEventListener() {}, textContent: "", innerHTML: "", value: "",
  dataset: {}, style: {},
  classList: {add() {}, remove() {}, toggle() {}, contains: () => false}});
const els = {};
const fakeDetails = {open: false};
let scrolled = false;
const fakeSection = {dataset: {section: "rules"},
  classList: {toggle() {}, add() {}, remove() {}},
  querySelectorAll: () => [fakeDetails],
  scrollIntoView() { scrolled = true; }};
global.document = {documentElement: {dataset: {}},
  getElementById: id => (id === "gap-only" || id === "graph-req") ? null
    : (els[id] || (els[id] = el())),
  querySelectorAll: sel => sel.includes("data-section") ? [fakeSection] : [],
  querySelector: () => null};
global.localStorage = {getItem: () => null, setItem() {}};
global.matchMedia = () => ({matches: false});
global.location = {hash: ""};
global.window = {addEventListener() {}, scrollTo() {}};
const handlers = {};
global.addEventListener = (name, fn) => { handlers[name] = fn; };
const html = fs.readFileSync(process.argv[2], "utf-8");
const script = html.split("<script>")[1].split("</script>")[0];
console.log(eval(script + "\n;JSON.stringify({"
  + "spec: itemPage(byId['SPEC-AUTH-002']),"
  + "req: itemPage(byId['REQ-AUTH-002']),"
  + "locked: searchMatches(byId['SPEC-AUTH-002'], 'locked_until'),"
  + "exception: searchMatches(byId['SPEC-AUTH-002'], '例外'),"
  + "errorMsg: searchMatches(byId['SPEC-AUTH-002'], 'ロックを解除する権限'),"
  + "fieldName: searchMatches(byId['DATA-AUTH-001'], 'required'),"
  + "columnName: searchMatches(byId['DATA-AUTH-001'], '必須'),"
  + "summary: searchMatches(byId['SPEC-AUTH-002'], 'ロックの自動解除の振る舞い'),"
  + "hidden: searchMatches(byId['SPEC-AUTH-002'], 'satisfies'),"
  + "calendarDate: searchMatches(byId['JOB-AUTH-002'], '2026-12-31'),"
  + "audit: searchMatches(byId['SPEC-AUTH-002'], '対象'),"
  + "role: searchMatches(byId['IF-AUTH-001'], '役割'),"
  + "roleWrong: searchMatches(byId['IF-AUTH-001'], 'ロール'),"
  + "auditCol: searchMatches(byId['SPEC-AUTH-002'], '監査'),"
  + "logFields: searchMatches(byId['SPEC-AUTH-002'], 'ユーザーID、日時'),"
  + "httpCol: searchMatches(byId['SPEC-AUTH-002'], 'HTTP状態'),"
  + "downstream: searchMatches(byId['SPEC-AUTH-002'], '下位'),"
  + "downstreamWrong: searchMatches(byId['SPEC-AUTH-002'], '下流'),"
  + "diagramLabel: searchMatches(byId['STATE-AUTH-001'], '通常（初期）'),"
  + "layoutLabel: searchMatches(byId['SCR-AUTH-001'], 'パスワード'),"
  + "layoutTspan: (() => { DATA.assets['tspan.svg'] ="
  + " '<svg><text>パス<tspan>ワード</tspan></text></svg>';"
  + " return searchMatches({id: 'SCR-X-001', title: 't', status: 'draft',"
  + " layout: {file: 'tspan.svg'}}, 'パスワード'); })(),"
  + "diagramEntity: searchMatches({id: 'STATE-X-001', title: 't',"
  + " status: 'draft', initial_state: '通常', states: ['通常', 'ロック'],"
  + " transitions: [{from: '通常', to: 'ロック',"
  + " trigger: '失敗回数 >= 5'}]}, '失敗回数 >= 5'),"
  + "calendarDisplay: searchMatches(byId['JOB-AUTH-002'],"
  + " 'jp-business（日本の営業日カレンダー（2026年））'),"
  + "menuLock: (() => { els.q.value = 'ロック'; renderMenu();"
  + " return els.menu.innerHTML; })(),"
  + "toc7: itemPage({id: 'SPEC-X-001', title: 't', status: 'draft',"
  + " description: 'd', a1: '1', a2: '2', a3: '3', a4: '4', a5: '5', a6: '6'})"
  + " .includes('page-toc'),"
  + "toc8: itemPage({id: 'SPEC-X-002', title: 't', status: 'draft',"
  + " description: 'd', a1: '1', a2: '2', a3: '3', a4: '4', a5: '5', a6: '6',"
  + " a7: '7'}).includes('page-toc'),"
  + "menu: (() => { els.q.value = 'locked_until'; renderMenu();"
  + " return els.menu.innerHTML; })(),"
  + "routed: (() => { location.hash = '#SPEC-AUTH-002/rules'; route();"
  + " return els.main.innerHTML; })(),"
  + "scrolledToSection: scrolled,"
  + "reclick: (() => { scrolled = false;"
  + " handlers.click({button: 0, target: {closest: () =>"
  + " ({getAttribute: () => '#SPEC-AUTH-002/rules'})}});"
  + " return scrolled; })(),"
  + "basicOpened: (() => { fakeSection.dataset.section = '_basic';"
  + " location.hash = '#SPEC-AUTH-002/_basic'; route();"
  + " return fakeDetails.open; })(),"
  + "ctrlClick: (() => { scrolled = false;"
  + " location.hash = '#SPEC-AUTH-002/_basic';"
  + " handlers.click({button: 0, ctrlKey: true, target: {closest: () =>"
  + " ({getAttribute: () => '#SPEC-AUTH-002/_basic'})}});"
  + " return scrolled; })(),"
  + "matrixKept: (() => { els.main.innerHTML = 'keep';"
  + " location.hash = '#_matrix';"
  + " handlers.click({button: 0, target: {closest: () =>"
  + " ({getAttribute: () => '#_matrix'})}});"
  + " return els.main.innerHTML; })()})"));
""", encoding="utf-8")

def _render581(specs_dir):
    """Pages, search matches and a routed section rendered by the
    generated page's JS, or None without node."""
    if not _node581:
        return None
    r = run(BLD / "build_html.py", specs_dir)
    page = specs_dir / "html/index.html"
    if r.returncode != 0 or not page.is_file():
        return None
    r = subprocess.run([_node581, str(_harness581), str(page)],
                       capture_output=True, text=True)
    if r.returncode != 0:
        print("  node render failed:", r.stderr[-300:])
        return None
    try:
        return json.loads(r.stdout)
    except ValueError:
        return None

_c581 = tmp / "html-nav581"
shutil.copytree(EXAMPLE, _c581, ignore=shutil.ignore_patterns("__pycache__", "html"))
_pages581 = _render581(_c581 / "specs")
if _pages581 is None:
    _h581 = (BLD / "build_html.py").read_text(encoding="utf-8")
    check("581 html page contents and section search (node unavailable, structural only)",
          _node581 is None and "function itemSections" in _h581
          and "function searchMatches" in _h581 and "page-toc" in _h581)
else:
    check("581 html page contents only on long pages, with section links",
          '<details class="page-toc"><summary>このページの目次</summary>' in _pages581["spec"]
          and '<a href="#SPEC-AUTH-002/rules">業務ルール</a>' in _pages581["spec"]
          and '<a href="#SPEC-AUTH-002/exceptions">例外処理</a>' in _pages581["spec"]
          and "page-toc" not in _pages581["req"]
          and '<section data-section="rules">' in _pages581["spec"]
          and 'class="section-anchor" href="#SPEC-AUTH-002/rules"' in _pages581["spec"]
          and '<section data-section="rules" class="section-target">' in _pages581["routed"]
          and _pages581["scrolledToSection"] and _pages581["reclick"]
          and _pages581["basicOpened"] and not _pages581["ctrlClick"]
          and _pages581["matrixKept"] == "keep"
          and '<p class="summary-lead">失敗回数によるアカウントロックと、ロックの自動解除の振る舞い。</p>' in _pages581["spec"]
          and not _pages581["toc7"] and _pages581["toc8"],
          _pages581["spec"][:400])
    check("581 html search names the matched section with an excerpt",
          [m["key"] for m in _pages581["locked"]] == ["rules"]
          and _pages581["locked"][0]["label"] == "業務ルール"
          and "<mark>locked_until</mark>" in _pages581["locked"][0]["excerpt"]
          and [m["key"] for m in _pages581["exception"]] == ["exceptions"]
          and _pages581["exception"][0]["label"] == "例外処理"
          and _pages581["exception"][0]["labelHtml"] == "<mark>例外</mark>処理"
          and [m["key"] for m in _pages581["errorMsg"]] == ["error_codes"]
          and 'class="search-hit" href="#SPEC-AUTH-002/rules"' in _pages581["menu"]
          and '<span class="hit-section">業務ルール</span>' in _pages581["menu"]
          and "<mark>locked_until</mark>" in _pages581["menu"]
          and "fields" in [m["key"] for m in _pages581["fieldName"]]
          and "fields" in [m["key"] for m in _pages581["columnName"]]
          and [(m["key"], m["label"]) for m in _pages581["summary"]] == [("", "要約")]
          and [(m["key"], m["label"]) for m in _pages581["hidden"]] == [("", "項目全体")]
          and "calendar_ref" not in [m["key"] for m in _pages581["calendarDate"]]
          and any(m["key"] == "log_events" and "<mark>対象</mark>" in m["excerpt"]
                  for m in _pages581["audit"])
          and "participants" in [m["key"] for m in _pages581["role"]]
          and "participants" not in [m["key"] for m in _pages581["roleWrong"]]
          and any("<mark>必須</mark>：" in m["excerpt"]
                  for m in _pages581["columnName"])
          and "log_events" in [m["key"] for m in _pages581["auditCol"]]
          and any(m["key"] == "log_events"
                  and "<mark>ユーザーID、日時</mark>" in m["excerpt"]
                  for m in _pages581["logFields"])
          and "error_codes" in [m["key"] for m in _pages581["httpCol"]]
          and "_relations" in [m["key"] for m in _pages581["downstream"]]
          and "_relations" not in [m["key"] for m in _pages581["downstreamWrong"]]
          and "_diagram" in [m["key"] for m in _pages581["diagramLabel"]]
          and "calendar_ref" in [m["key"] for m in _pages581["calendarDisplay"]]
          and "_diagram" in [m["key"] for m in _pages581["diagramEntity"]]
          and "layout" in [m["key"] for m in _pages581["layoutLabel"]]
          and "layout" in [m["key"] for m in _pages581["layoutTspan"]]
          and '<details class="hit-more"><summary>ほか' in _pages581["menuLock"]
          and 'href="#SPEC-AUTH-002/rules"' in _pages581["menuLock"],
          str(_pages581["locked"]) + str(_pages581["exception"])
          + str(_pages581["fieldName"]) + str(_pages581["summary"]))


# 257. Issue #582: on a phone width the viewing HTML reads
# instead of merely scrolling. The card padding shrinks,
# explanation-heavy tables (log/metric events, errors, steps)
# stack one row at a time with the column name above each cell,
# comparison tables (permission matrix, data definitions,
# traceability) stay tables and show a sideways-scroll hint
# only while they actually overflow, and diagrams and figures
# carry an enlarge control that keeps a readable width.
_h582 = (BLD / "build_html.py").read_text(encoding="utf-8")
check("582 mobile card padding and stacked-table CSS",
      ".card{padding:16px 14px}" in _h582
      and "main{padding:12px 8px 40px; width:100%}" in _h582
      and "table.table-stack > tbody > tr > td::before{content:attr(data-label)" in _h582
      and "table.table-stack > thead{display:none}" in _h582
      and ".table-scroll-hint.show{display:block}" in _h582
      and ".diagram-zoom { display:none;" in _h582
      and ".diagram-zoom{display:block}" in _h582
      and "min-width:max(760px, var(--diagram-w, 0px))" in _h582
      and "min-width:max(900px, var(--graph-w, 900px)) !important" in _h582
      and "--graph-w:${W}px" in _h582
      and "overflow-wrap:anywhere" in _h582
      and 'addEventListener("toggle", enhanceTables, true)' in _h582
      and "table.table-stack { display:table; }" in _h582
      and ".diagram-zoom, .table-scroll-hint, .home-switch, .prev-next { display:none !important; }" in _h582)

_node582 = shutil.which("node")
_harness582 = tmp / "html-mobile582-harness.js"
tmp.mkdir(exist_ok=True)
_harness582.write_text(r"""
const fs = require("fs");
const el = () => ({addEventListener() {}, textContent: "", innerHTML: "", value: "",
  dataset: {}, style: {},
  classList: {add() {}, remove() {}, toggle() { return false; },
    contains: () => false}});
const els = {};
const hint = () => ({shown: null,
  classList: {contains: c => c === "table-scroll-hint",
    toggle(c, force) { this.owner.shown = force; return force; }}});
const hint1 = hint(), hint2 = hint();
hint1.classList.owner = hint1; hint2.classList.owner = hint2;
const wraps = [
  {scrollWidth: 600, clientWidth: 320, previousElementSibling: hint1},
  {scrollWidth: 300, clientWidth: 320, previousElementSibling: hint2},
  {scrollWidth: 600, clientWidth: 320, previousElementSibling: null}];
global.document = {documentElement: {dataset: {}},
  getElementById: id => (id === "gap-only" || id === "graph-req") ? null
    : (els[id] || (els[id] = el())),
  querySelectorAll: sel => sel.includes("table-wrap") ? wraps : [],
  querySelector: () => null};
global.localStorage = {getItem: () => null, setItem() {}};
global.matchMedia = () => ({matches: false});
global.location = {hash: ""};
global.window = {addEventListener() {}, scrollTo() {}};
const handlers = {};
global.addEventListener = (name, fn) => { handlers[name] = fn; };
const html = fs.readFileSync(process.argv[2], "utf-8");
const script = html.split("<script>")[1].split("</script>")[0];
console.log(eval(script + "\n;JSON.stringify({"
  + "spec: itemPage(byId['SPEC-AUTH-002']),"
  + "perm: itemPage(byId['PERM-AUTH-001']),"
  + "data: itemPage(byId['DATA-AUTH-001']),"
  + "state: itemPage(byId['STATE-AUTH-001']),"
  + "logs: registryPage('logs'),"
  + "params: registryPage('params'),"
  + "matrix: matrixPage(),"
  + "kinds: [tableKind('matrix', ['target','role','effect','conditions']),"
  + " tableKind('fields', ['name','description']),"
  + " tableKind('exceptions', ['code','message']),"
  + " tableKind('steps', ['action','expected']),"
  + " tableKind('tech_stack', ['category','name','version']),"
  + " tableKind('transitions', ['from','to','trigger']),"
  + " tableKind('channels', ['name','platform','recovery'])],"
  + "searchZoom: searchMatches(byId['STATE-AUTH-001'], '拡大して見る'),"
  + "hints: (() => { const first = [hint1.shown, hint2.shown];"
  + " wraps[0].scrollWidth = 320; wraps[1].scrollWidth = 640;"
  + " enhanceTables(); return [first, [hint1.shown, hint2.shown]]; })(),"
  + "zoom: (() => { const block = {expanded: false,"
  + "   classList: {toggle() { block.expanded = !block.expanded;"
  + "     return block.expanded; }}};"
  + " const button = {textContent: '拡大して見る', attrs: {},"
  + "   classList: {contains: c => c === 'diagram-zoom'},"
  + "   setAttribute(k, v) { this.attrs[k] = v; },"
  + "   closest: sel => sel.includes('diagram-zoom') ? button : block};"
  + " const target = {closest: sel =>"
  + "   sel.includes('diagram-zoom') ? button : null};"
  + " handlers.click({button: 0, target});"
  + " const on = [block.expanded, button.textContent,"
  + "   button.attrs['aria-expanded']];"
  + " handlers.click({button: 0, target});"
  + " return [on, [block.expanded, button.textContent,"
  + "   button.attrs['aria-expanded']]]; })()})"));
""", encoding="utf-8")

def _render582(specs_dir):
    if not _node582:
        return None
    r = run(BLD / "build_html.py", specs_dir)
    page = specs_dir / "html/index.html"
    if r.returncode != 0 or not page.is_file():
        return None
    r = subprocess.run([_node582, str(_harness582), str(page)],
                       capture_output=True, text=True)
    if r.returncode != 0:
        print("  node render failed:", r.stderr[-300:])
        return None
    try:
        return json.loads(r.stdout)
    except ValueError:
        return None

_c582 = tmp / "html-mobile582"
shutil.copytree(EXAMPLE, _c582, ignore=shutil.ignore_patterns("__pycache__", "html"))
_pages582 = _render582(_c582 / "specs")
if _pages582 is None:
    check("582 mobile tables and diagram zoom (node unavailable, structural only)",
          _node582 is None and "function tableKind" in _h582
          and "function enhanceTables" in _h582
          and "拡大して見る" in _h582)
else:
    _log582 = re.search(r'<section data-section="log_events">.*?</section>',
                        _pages582["spec"], re.S)
    _log582 = _log582.group(0) if _log582 else ""
    check("582 explanation tables stack, comparison tables scroll with a hint",
          '<table class="table-stack">' in _log582
          and '<td data-label="説明">' in _log582
          and "table-scroll-hint" not in _log582
          and '<p class="table-scroll-hint">横にスクロールできます →</p>'
              '<div class="table-wrap"><table class="table-compare">'
              in _pages582["perm"]
          and '<td data-label="ロール">' in _pages582["perm"]
          and "table-stack" not in _pages582["perm"]
          and '<table class="table-compare">' in _pages582["data"]
          and "table-stack" not in _pages582["data"]
          and '<table class="table-stack">' in _pages582["logs"]
          and '<table class="table-compare">' in _pages582["params"]
          and '<table class="table-compare">' in _pages582["matrix"]
          and _pages582["kinds"] == ["table-compare", "table-compare",
                                     "table-stack", "table-stack",
                                     "", "table-compare", "table-stack"],
          _log582[:300] + str(_pages582["kinds"]))
    check("582 diagrams enlarge in place and the hint follows overflow",
          '<div class="figure-block"><button type="button" '
          'class="diagram-zoom" aria-expanded="false">拡大して見る</button>'
          '<div class="diagram">' in _pages582["state"]
          and 'class="diagram-zoom"' in _pages582["matrix"]
          and _pages582["searchZoom"] == []
          and _pages582["hints"] == [[True, False], [False, True]]
          and _pages582["zoom"] == [[True, "元の大きさに戻す", "true"],
                                    [False, "拡大して見る", "false"]],
          str(_pages582["hints"]) + str(_pages582["zoom"]))


# 258. Issue #583: purpose-based reading starts. A project may
# list up to five {label, target} entrances in project.yaml; they
# appear at the top of the generated index and the browsing HTML
# home, linking to existing items. Without the setting nothing
# changes, and a target that does not exist (or a duplicate, an
# empty label, more than five) fails validation and generation
# instead of leaving a dead link at the entrance.
_idx583 = (EXAMPLE / "specs/markdown/index.md").read_text(encoding="utf-8")
check("583 reading starts in the example index",
      "## 読み始め" in _idx583
      and "| ログインの振る舞いを知る | [ログイン処理の振る舞い（SPEC-AUTH-001）](specifications/common/auth/SPEC-AUTH-001.md) |" in _idx583
      and "| APIを接続する | [ログインAPI（IF-AUTH-001）](interfaces/IF-AUTH-001.md) |" in _idx583
      and "| 障害時の対応を確認する | [認証DBのポイントインタイム復元（OPS-AUTH-001）](operations/auth/OPS-AUTH-001.md) |" in _idx583
      and _idx583.index("## 読み始め") < _idx583.index("## プロジェクト共通"))

def _proj583(root, transform):
    p = root / "specs/yaml/_project/project.yaml"
    p.write_text(transform(p.read_text(encoding="utf-8")), encoding="utf-8")

_rs583 = """reading_start:
  - { label: ログインの振る舞いを知る, target: SPEC-AUTH-001 }
  - { label: APIを接続する, target: IF-AUTH-001 }
  - { label: 障害時の対応を確認する, target: OPS-AUTH-001 }
"""
_c583 = tmp / "reading583"
shutil.copytree(EXAMPLE, _c583, ignore=shutil.ignore_patterns("__pycache__", "html"))
_proj583(_c583, lambda t: t.replace(_rs583, ""))
_r583 = run(BLD / "build.py", _c583 / "specs")
check("583 no reading_start keeps the old index",
      _r583.returncode == 0
      and "読み始め" not in (_c583 / "specs/markdown/index.md").read_text(encoding="utf-8"),
      _r583.stdout[-200:] + _r583.stderr[-200:])

_node583 = shutil.which("node")
_harness583 = tmp / "html-home583-harness.js"
tmp.mkdir(exist_ok=True)
_harness583.write_text(r"""
const fs = require("fs");
const el = () => ({addEventListener() {}, textContent: "", innerHTML: "", value: "",
  dataset: {}, style: {},
  classList: {add() {}, remove() {}, toggle() { return false; },
    contains: () => false}});
const els = {};
global.document = {documentElement: {dataset: {}},
  getElementById: id => els[id] || (els[id] = el()),
  querySelectorAll: () => [], querySelector: () => null};
global.localStorage = {getItem: () => null, setItem() {}};
global.matchMedia = () => ({matches: false});
global.location = {hash: ""};
global.window = {addEventListener() {}, scrollTo() {}};
global.addEventListener = () => {};
const html = fs.readFileSync(process.argv[2], "utf-8");
const script = html.split("<script>")[1].split("</script>")[0];
console.log(eval(script + "\n;JSON.stringify({home: homePage()})"));
""", encoding="utf-8")

def _home583(specs_dir):
    if not _node583:
        return None
    r = run(BLD / "build_html.py", specs_dir)
    page = specs_dir / "html/index.html"
    if r.returncode != 0 or not page.is_file():
        return None
    r = subprocess.run([_node583, str(_harness583), str(page)],
                       capture_output=True, text=True)
    if r.returncode != 0:
        print("  node render failed:", r.stderr[-300:])
        return None
    try:
        return json.loads(r.stdout)["home"]
    except ValueError:
        return None

_h583 = _home583(_c583 / "specs")
_e583 = tmp / "reading583-example"
shutil.copytree(EXAMPLE, _e583, ignore=shutil.ignore_patterns("__pycache__", "html"))
_he583 = _home583(_e583 / "specs")
if _h583 is None or _he583 is None:
    check("583 reading starts on the HTML home (node unavailable, structural only)",
          _node583 is None
          and "読み始め" in (BLD / "build_html.py").read_text(encoding="utf-8"))
else:
    check("583 reading starts on the HTML home only when set",
          "読み始め" not in _h583
          and ">読み始め</h3>" in _he583
          and '<a class="tile" href="#SPEC-AUTH-001"><div class="t">ログインの振る舞いを知る</div>' in _he583
          and '<a class="tile" href="#IF-AUTH-001"><div class="t">APIを接続する</div>' in _he583
          and '<a class="tile" href="#OPS-AUTH-001"><div class="t">障害時の対応を確認する</div>' in _he583
          and _he583.index("読み始め") < _he583.index("要件（"),
          _he583[:300])

_b583 = tmp / "reading583-broken"
shutil.copytree(EXAMPLE, _b583, ignore=shutil.ignore_patterns("__pycache__", "html"))
_proj583(_b583, lambda t: t.replace("target: OPS-AUTH-001", "target: OPS-AUTH-999"))
_rv583 = run(VAL / "validate.py", _b583 / "specs")
_rb583 = run(BLD / "build.py", _b583 / "specs")
_rh583 = run(BLD / "build_html.py", _b583 / "specs")
check("583 missing target fails validate, build and build_html",
      _rv583.returncode == 1 and "reading_start[2] target 'OPS-AUTH-999' does not exist" in _rv583.stdout
      and _rb583.returncode == 1 and "OPS-AUTH-999" in _rb583.stdout + _rb583.stderr
      and _rh583.returncode == 1 and "OPS-AUTH-999" in _rh583.stdout + _rh583.stderr,
      (_rv583.stdout + _rb583.stdout + _rh583.stdout)[-300:])

def _validate583(name, transform, needle):
    c = tmp / name
    shutil.copytree(EXAMPLE, c, ignore=shutil.ignore_patterns("__pycache__", "html"))
    _proj583(c, transform)
    r = run(VAL / "validate.py", c / "specs")
    return r.returncode == 1 and needle in r.stdout, r.stdout[-200:]

_ok583, _d583 = _validate583(
    "reading583-dup",
    lambda t: t.replace("target: IF-AUTH-001", "target: SPEC-AUTH-001"),
    "reading_start has a duplicate entry for SPEC-AUTH-001")
_ok583b, _d583b = _validate583(
    "reading583-many",
    lambda t: t.replace(
        "  - { label: 障害時の対応を確認する, target: OPS-AUTH-001 }\n",
        "  - { label: 障害時の対応を確認する, target: OPS-AUTH-001 }\n"
        "  - { label: 要件を読む, target: REQ-AUTH-001 }\n"
        "  - { label: 状態を見る, target: STATE-AUTH-001 }\n"
        "  - { label: 設計を見る, target: DES-AUTH-001 }\n"),
    "reading_start has 6 entries")
_ok583c, _d583c = _validate583(
    "reading583-label",
    lambda t: t.replace("label: APIを接続する", "label: ''"),
    "reading_start[1] label must be a non-empty string")
check("583 duplicate, over-five and empty-label entries fail validation",
      _ok583 and _ok583b and _ok583c, _d583 + _d583b + _d583c)

# 259. Issue #584: procedures are numbered and conditional
# behaviour reads as a decision table. Steps tables (operation
# restore procedures, test steps) lead with a 番号 column in both
# the generated Markdown and the viewing HTML, so a step can be
# followed and named ("手順3") while it runs; on a phone the
# stacked HTML table reads 番号 -> 行うこと -> 確認すること.
# (The specification decision table added here was abolished in
# #624; section 274 pins its absence.)
_ops584 = (EXAMPLE / "specs/markdown/operations/auth/OPS-AUTH-001.md").read_text(encoding="utf-8")
_test584 = (EXAMPLE / "specs/markdown/tests/auth/TEST-AUTH-001.md").read_text(encoding="utf-8")
_spec584 = (EXAMPLE / "specs/markdown/specifications/common/auth/SPEC-AUTH-002.md").read_text(encoding="utf-8")
_spec584b = (EXAMPLE / "specs/markdown/specifications/common/auth/SPEC-AUTH-001.md").read_text(encoding="utf-8")
check("584 steps are numbered in the generated Markdown",
      "| 番号 | 行うこと | 確認すること |" in _ops584
      and "| 1 | 復元点を選択する |" in _ops584
      and "| 4 | 本番の向き先を復元したDBへ切り替える |" in _ops584
      and "| 番号 | 行うこと | 期待結果 |" in _test584
      and "| 1 | 正しいパスワードでログイン | result=ok |" in _test584
      and "| 2 | 誤ったパスワードでログイン |" in _test584)
check("584 specification decision table abolished in generated Markdown",
      "判断表" not in _spec584 and "判断表" not in _spec584b
      and "\n## 例\n" not in _spec584 and "\n## 例\n" not in _spec584b)

_c584 = tmp / "steps584-action-only"
shutil.copytree(EXAMPLE, _c584, ignore=shutil.ignore_patterns("__pycache__", "html"))
_ops584y = _c584 / "specs/yaml/operations/auth/OPS-AUTH-001.yaml"
_ops584y.write_text(re.sub(r", confirm: [^}]+ \}", " }",
                           _ops584y.read_text(encoding="utf-8")),
                    encoding="utf-8")
_r584 = run(BLD / "build.py", _c584 / "specs", "--no-html")
_ops584m = (_c584 / "specs/markdown/operations/auth/OPS-AUTH-001.md").read_text(encoding="utf-8") \
    if _r584.returncode == 0 else ""
check("584 action-only steps still table with numbers",
      _r584.returncode == 0
      and "| 番号 | 行うこと |" in _ops584m
      and "| 1 | 復元点を選択する |" in _ops584m
      and "確認すること" not in _ops584m,
      (_r584.stdout + _r584.stderr)[-300:])

# mixed rows (some with, some without expected/confirm) table too,
# so validate must not warn that they fall back to bullets
_m584 = tmp / "steps584-mixed"
shutil.copytree(EXAMPLE, _m584, ignore=shutil.ignore_patterns("__pycache__", "html"))
_t584y = _m584 / "specs/yaml/tests/auth/TEST-AUTH-001.yaml"
_t584y.write_text(_t584y.read_text(encoding="utf-8").replace(
    "- { action: 誤ったパスワードでログイン, expected: AUTH_FAILED、失敗回数が1増える }",
    "- { action: 誤ったパスワードでログイン }"), encoding="utf-8")
_rv584 = run(VAL / "validate.py", _m584 / "specs")
_rb584 = run(BLD / "build.py", _m584 / "specs", "--no-html")
_t584m = (_m584 / "specs/markdown/tests/auth/TEST-AUTH-001.md").read_text(encoding="utf-8") \
    if _rb584.returncode == 0 else ""
check("584 mixed steps table numbered without a validate warning",
      "row(s) without expected or confirm" not in _rv584.stdout
      and _rb584.returncode == 0
      and "| 2 | 誤ったパスワードでログイン |  |" in _t584m,
      (_rv584.stdout + _rb584.stdout)[-300:])

_node584 = shutil.which("node")
_harness584 = tmp / "html-steps584-harness.js"
tmp.mkdir(exist_ok=True)
_harness584.write_text(r"""
const fs = require("fs");
const el = () => ({addEventListener() {}, textContent: "", innerHTML: "", value: "",
  dataset: {}, style: {},
  classList: {add() {}, remove() {}, toggle() { return false; },
    contains: () => false}});
const els = {};
global.document = {documentElement: {dataset: {}},
  getElementById: id => (id === "gap-only" || id === "graph-req") ? null
    : (els[id] || (els[id] = el())),
  querySelectorAll: () => [], querySelector: () => null};
global.localStorage = {getItem: () => null, setItem() {}};
global.matchMedia = () => ({matches: false});
global.location = {hash: ""};
global.window = {addEventListener() {}, scrollTo() {}};
global.addEventListener = () => {};
const html = fs.readFileSync(process.argv[2], "utf-8");
const script = html.split("<script>")[1].split("</script>")[0];
console.log(eval(script + "\n;JSON.stringify({"
  + "ops: itemPage(byId['OPS-AUTH-001']),"
  + "test: itemPage(byId['TEST-AUTH-001']),"
  + "spec: itemPage(byId['SPEC-AUTH-002']),"
  + "searchNumber: searchMatches(byId['OPS-AUTH-001'], '番号').map(x => x.key),"
  + "searchDecision: searchMatches(byId['SPEC-AUTH-002'], '判断表').map(x => x.key)})"));
""", encoding="utf-8")

def _render584(specs_dir):
    if not _node584:
        return None
    r = run(BLD / "build_html.py", specs_dir)
    page = specs_dir / "html/index.html"
    if r.returncode != 0 or not page.is_file():
        return None
    r = subprocess.run([_node584, str(_harness584), str(page)],
                       capture_output=True, text=True)
    if r.returncode != 0:
        print("  node render failed:", r.stderr[-300:])
        return None
    try:
        return json.loads(r.stdout)
    except ValueError:
        return None

_e584 = tmp / "steps584-example"
shutil.copytree(EXAMPLE, _e584, ignore=shutil.ignore_patterns("__pycache__", "html"))
_pages584 = _render584(_e584 / "specs")
if _pages584 is None:
    check("584 numbered steps in HTML (node unavailable, structural only)",
          _node584 is None
          and 'data-label="番号"' in (BLD / "build_html.py").read_text(encoding="utf-8")
          and "判断表" not in (BLD / "build_html.py").read_text(encoding="utf-8"))
else:
    check("584 numbered steps in the viewing HTML, no decision table",
          "<th>番号</th>" in _pages584["ops"]
          and '<td data-label="番号">1</td>' in _pages584["ops"]
          and '<td data-label="番号">4</td>' in _pages584["ops"]
          and '<td data-label="番号">2</td>' in _pages584["test"]
          and "判断表" not in _pages584["spec"]
          and _pages584["searchNumber"] == ["steps"]
          and _pages584["searchDecision"] == [],
          _pages584["ops"][:300] + str(_pages584["searchNumber"]))

_ws584 = (SKILLS / "tora-author/references/writing-specification.md").read_text(encoding="utf-8")
_bk584 = (SKILLS / "tora-build/SKILL.md").read_text(encoding="utf-8")
check("584 author and build guidance cover numbering, no decision table",
      "判断表" not in _ws584 and "判断の境界" in _ws584
      and "推測で埋めず" in _ws584
      and "番号列" in _bk584 and "判断表" not in _bk584)


# 260. Issue #585: a printed or copied item identifies itself.
# Each generated Markdown item file and each viewing-HTML item
# page opens with an identification line (project name, item
# ID, version, updated date, status) in the body, not only in
# the frontmatter or the collapsed basic information, and says
# that it carries the current item only, not the whole spec
# (in the HTML that scope note is print-only).
_spec585 = (EXAMPLE / "specs/markdown/specifications/common/auth/SPEC-AUTH-001.md").read_text(encoding="utf-8")
_gen585 = EXAMPLE / "specs/markdown"
_items585 = [f for f in sorted(_gen585.rglob("*.md"))
             if f != _gen585 / "index.md" and "_project" not in f.parts]
check("585 identification line and scope note in generated Markdown",
      "> 識別: サンプル認証システム｜ID: SPEC-AUTH-001｜版: 1.1｜更新日: 2026-11-21｜状態: 承認済み（approved）" in _spec585
      and _spec585.index("> 識別:") < _spec585.index("[← 仕様目次へ戻る]")
      and "\n>\n> 生成物につき編集禁止" in _spec585
      and len(_items585) == 29
      and all("> 識別: サンプル認証システム｜ID: " in f.read_text(encoding="utf-8")
              and "> このファイルは現在の項目のみを載せており、全仕様ではない。" in f.read_text(encoding="utf-8")
              for f in _items585)
      and "> 識別:" not in (_gen585 / "index.md").read_text(encoding="utf-8")
      and "> 識別:" not in (_gen585 / "_project/project.md").read_text(encoding="utf-8"))

_c585 = tmp / "ident585-missing"
shutil.copytree(EXAMPLE, _c585, ignore=shutil.ignore_patterns("__pycache__", "html"))
_p585 = _c585 / "specs/yaml/_project/project.yaml"
_p585.write_text(_p585.read_text(encoding="utf-8").replace(
    "title: サンプル認証システム", 'title: "検証|用 [A]"'), encoding="utf-8")
_y585 = _c585 / "specs/yaml/specifications/common/auth/SPEC-AUTH-001.yaml"
_y585.write_text(re.sub(r"^(version|updated):.*\n", "",
                        _y585.read_text(encoding="utf-8"), flags=re.M),
                 encoding="utf-8")
_r585 = run(BLD / "build.py", _c585 / "specs", "--no-validate", "--no-html")
_m585 = (_c585 / "specs/markdown/specifications/common/auth/SPEC-AUTH-001.md").read_text(encoding="utf-8") \
    if _r585.returncode == 0 else ""
_line585 = next((ln for ln in _m585.splitlines() if ln.startswith("> 識別:")), "")
check("585 missing version and date are omitted, project name is escaped",
      _r585.returncode == 0
      and _line585 == r"> 識別: 検証\|用 \[A\]｜ID: SPEC-AUTH-001｜状態: 承認済み（approved）",
      _line585 + (_r585.stdout + _r585.stderr)[-200:])

_node585 = shutil.which("node")
_harness585 = tmp / "html-ident585-harness.js"
tmp.mkdir(exist_ok=True)
_harness585.write_text(r"""
const fs = require("fs");
const el = () => ({addEventListener() {}, textContent: "", innerHTML: "", value: "",
  dataset: {}, style: {},
  classList: {add() {}, remove() {}, toggle() { return false; },
    contains: () => false}});
const els = {};
global.document = {documentElement: {dataset: {}},
  getElementById: id => (id === "gap-only" || id === "graph-req") ? null
    : (els[id] || (els[id] = el())),
  querySelectorAll: () => [], querySelector: () => null};
global.localStorage = {getItem: () => null, setItem() {}};
global.matchMedia = () => ({matches: false});
global.location = {hash: ""};
global.window = {addEventListener() {}, scrollTo() {}};
global.addEventListener = () => {};
const html = fs.readFileSync(process.argv[2], "utf-8");
const script = html.split("<script>")[1].split("</script>")[0];
console.log(eval(script + "\n;JSON.stringify({"
  + "spec: itemPage(byId['SPEC-AUTH-001']),"
  + "req: itemPage(byId['REQ-AUTH-001']),"
  + "top: homePage()})"));
""", encoding="utf-8")

_e585 = tmp / "ident585-example"
shutil.copytree(EXAMPLE, _e585, ignore=shutil.ignore_patterns("__pycache__", "html"))
_pages585 = None
_html585 = ""
if _node585:
    _rh585 = run(BLD / "build_html.py", _e585 / "specs")
    _page585 = _e585 / "specs/html/index.html"
    if _rh585.returncode == 0 and _page585.is_file():
        _html585 = _page585.read_text(encoding="utf-8")
        _rn585 = subprocess.run([_node585, str(_harness585), str(_page585)],
                                capture_output=True, text=True)
        if _rn585.returncode == 0:
            try:
                _pages585 = json.loads(_rn585.stdout)
            except ValueError:
                _pages585 = None
        else:
            print("  node render failed:", _rn585.stderr[-300:])
if _pages585 is None:
    check("585 identification line in HTML (node unavailable, structural only)",
          _node585 is None
          and "item-ident" in (BLD / "build_html.py").read_text(encoding="utf-8")
          and "print-scope" in (BLD / "build_html.py").read_text(encoding="utf-8"))
else:
    check("585 identification line and print-only scope note in the viewing HTML",
          '<p class="item-ident">識別: サンプル認証システム｜ID: SPEC-AUTH-001｜版: 1.1｜更新日: 2026-11-21｜状態: 承認済み（approved）</p>' in _pages585["spec"]
          and '<p class="item-ident">識別: サンプル認証システム｜ID: REQ-AUTH-001｜版: 1.0｜更新日: 2026-11-20｜状態: 承認済み（approved）</p>' in _pages585["req"]
          and '<p class="print-scope">印刷対象は現在の項目のみで、全仕様ではありません。</p>' in _pages585["spec"]
          and "item-ident" not in _pages585["top"]
          and ".print-scope { display:none; }" in _html585
          and ".print-scope { display:block;" in _html585,
          _pages585["spec"][:400])

_bk585 = (SKILLS / "tora-build/SKILL.md").read_text(encoding="utf-8")
_bc585 = (SKILLS / "tora-build/references/book-composition.md").read_text(encoding="utf-8")
check("585 build guidance covers the identification line and print scope",
      "識別行" in _bk585 and "印刷対象は現在の項目のみ" in _bk585
      and "識別行" in _bc585 and "現在の項目のみ" in _bc585)

# 261. Issue #596: parallel edges in the viewing-HTML diagrams
# do not overlap. Edges between the same pair of nodes (either
# direction, e.g. STATE-AUTH-001's 通常->ロック中 and its two
# ロック中->通常 transitions) spread their bends and endpoints,
# and repeated self loops stack at different sizes, so arrows
# and labels stay readable.
_node596 = shutil.which("node")
_harness596 = tmp / "html-parallel596-harness.js"
tmp.mkdir(exist_ok=True)
_harness596.write_text(r"""
const fs = require("fs");
const el = () => ({addEventListener() {}, textContent: "", innerHTML: "", value: "",
  dataset: {}, style: {},
  classList: {add() {}, remove() {}, toggle() { return false; },
    contains: () => false}});
const els = {};
global.document = {documentElement: {dataset: {}},
  getElementById: id => (id === "gap-only" || id === "graph-req") ? null
    : (els[id] || (els[id] = el())),
  querySelectorAll: () => [], querySelector: () => null};
global.localStorage = {getItem: () => null, setItem() {}};
global.matchMedia = () => ({matches: false});
global.location = {hash: ""};
global.window = {addEventListener() {}, scrollTo() {}};
global.addEventListener = () => {};
const html = fs.readFileSync(process.argv[2], "utf-8");
const script = html.split("<script>")[1].split("</script>")[0];
console.log(eval(script + "\n;JSON.stringify({"
  + "state: itemPage(byId['STATE-AUTH-001']),"
  + "parallel: graphSvg(['A', 'B'], ["
  + "  {from: 0, to: 1, label: 'one'}, {from: 0, to: 1, label: 'two'},"
  + "  {from: 1, to: 0, label: 'back'}]),"
  + "loops: graphSvg(['A', 'B'], ["
  + "  {from: 0, to: 0, label: 'loop1'}, {from: 0, to: 0, label: 'loop2'}]),"
  + "loops4: graphSvg(['A', 'B', 'C', 'D'], ["
  + "  {from: 0, to: 0, label: 'top1'}, {from: 0, to: 0, label: 'top2'}]),"
  + "four: graphSvg(['A', 'B'], ["
  + "  {from: 0, to: 1, label: 'a'}, {from: 1, to: 0, label: 'b'},"
  + "  {from: 0, to: 1, label: 'c'}, {from: 1, to: 0, label: 'd'}]),"
  + "diag: graphSvg(['A', 'B', 'C', 'D'], ["
  + "  {from: 0, to: 1, label: 'a'}, {from: 1, to: 0, label: 'b'},"
  + "  {from: 0, to: 1, label: 'c'}, {from: 1, to: 0, label: 'd'}]),"
  + "vert: graphSvg(['A', 'B', 'C', 'D'], ["
  + "  {from: 0, to: 2, label: 'アクセス成功'},"
  + "  {from: 0, to: 2, label: '処理要求受信'}])"
  + "})"));
""", encoding="utf-8")

_e596 = tmp / "parallel596-example"
shutil.copytree(EXAMPLE, _e596, ignore=shutil.ignore_patterns("__pycache__", "html"))
_pages596 = None
if _node596:
    _rh596 = run(BLD / "build_html.py", _e596 / "specs")
    _page596 = _e596 / "specs/html/index.html"
    if _rh596.returncode == 0 and _page596.is_file():
        _rn596 = subprocess.run([_node596, str(_harness596), str(_page596)],
                                capture_output=True, text=True)
        if _rn596.returncode == 0:
            try:
                _pages596 = json.loads(_rn596.stdout)
            except ValueError:
                _pages596 = None
        else:
            print("  node render failed:", _rn596.stderr[-300:])
if _pages596 is None:
    check("596 parallel edges separated (node unavailable, structural only)",
          _node596 is None
          and "pairCount" in (BLD / "build_html.py").read_text(encoding="utf-8"))
else:
    def _paths596(page):
        return re.findall(r'<path d="([^"]+)" fill="none" stroke="#e8762d"', page)
    def _label_ys596(page, labels):
        return [re.search(r'<text x="[\d.-]+" y="([\d.-]+)"[^>]*>' + re.escape(t) + r'</text>', page)
                for t in labels]
    _state_paths = _paths596(_pages596["state"])
    _state_labels = _label_ys596(_pages596["state"],
                                 ["ログイン失敗が上限に達した", "ロック時間が経過した",
                                  "管理者がロックを解除した"])
    _par_paths = _paths596(_pages596["parallel"])
    _loop_paths = _paths596(_pages596["loops"])
    _loop_labels = _label_ys596(_pages596["loops"], ["loop1", "loop2"])
    _loop4_paths = _paths596(_pages596["loops4"])
    _loop4_labels = _label_ys596(_pages596["loops4"], ["top1", "top2"])
    _four_paths = _paths596(_pages596["four"])
    _diag_paths = _paths596(_pages596["diag"])
    _vert_labels = _label_ys596(_pages596["vert"],
                                ["アクセス成功", "処理要求受信"])
    def _endpoints596(paths):
        pts = []
        for p in paths:
            nums = [float(v) for v in re.findall(r"-?[\d.]+", p)]
            pts.append((nums[0], nums[1]))
            pts.append((nums[-2], nums[-1]))
        return pts
    check("596 parallel and reverse edges and self loops do not overlap",
          len(_state_paths) == 3 and len(set(_state_paths)) == 3
          and all(m for m in _state_labels)
          and len({m.group(1) for m in _state_labels}) == 3
          # labels do not overlap each other in the layered
          # layout (#642): any pair close in height is apart
          # in width (forward label left, return labels right)
          and all(abs(float(a.group(1)) - float(b.group(1))) >= 19
                  or abs(float(a.group(0).split('x="')[1].split('"')[0])
                         - float(b.group(0).split('x="')[1].split('"')[0])) > 40
                  for i, a in enumerate(_state_labels)
                  for b in _state_labels[i + 1:])
          and len(_par_paths) == 3 and len(set(_par_paths)) == 3
          and len(_loop_paths) == 2 and len(set(_loop_paths)) == 2
          and all(m for m in _loop_labels)
          and _loop_labels[0].group(1) != _loop_labels[1].group(1)
          # endpoints inside the viewBox (control points may
          # legitimately sit outside it)
          and all(x >= 0 and y >= 0
                  for x, y in _endpoints596(_loop_paths + _loop4_paths))
          and all(m and float(m.group(1)) >= 12 for m in _loop4_labels)
          # four parallel edges: endpoints stay on the node boxes
          # (centres y=95, half height 23)
          and len(_four_paths) == 4 and len(set(_four_paths)) == 4
          and all(72 <= y <= 118 for _, y in _endpoints596(_four_paths))
          # diagonal parallel edges land on the node frames too
          # (A centre (380,55), B centre (655,170), box 150x46)
          and len(_diag_paths) == 4 and len(set(_diag_paths)) == 4
          and all((304 <= x <= 456 and 31 <= y <= 79)
                  or (579 <= x <= 731 and 146 <= y <= 194)
                  for x, y in _endpoints596(_diag_paths))
          # parallel vertical edges stagger their labels along
          # the edge so long labels do not hide each other
          and all(m for m in _vert_labels)
          and abs(float(_vert_labels[0].group(1))
                  - float(_vert_labels[1].group(1))) >= 18,
          str(_state_paths) + str(_par_paths) + str(_loop_paths)
          + str(_loop4_paths) + str(_four_paths) + str(_diag_paths))

# 262. Issue #598: change proposals have pages in the viewing
# HTML. The menu lists them with a count, the list page mirrors
# the generated Markdown index, and each proposal's page shows
# reason, reason kind, status, expiry, changes, what stays
# unchanged and impact candidates, linking target items by
# display name. No proposals means no menu entry; a proposal
# file that does not parse is named, not fatal.
_node598 = shutil.which("node")
_harness598 = tmp / "html-changes598-harness.js"
tmp.mkdir(exist_ok=True)
_harness598.write_text(r"""
const fs = require("fs");
const el = () => ({addEventListener() {}, textContent: "", innerHTML: "", value: "",
  dataset: {}, style: {},
  classList: {add() {}, remove() {}, toggle() { return false; },
    contains: () => false}});
const els = {};
global.document = {documentElement: {dataset: {}},
  getElementById: id => (id === "gap-only" || id === "graph-req") ? null
    : (els[id] || (els[id] = el())),
  querySelectorAll: () => [], querySelector: () => null};
global.localStorage = {getItem: () => null, setItem() {}};
global.matchMedia = () => ({matches: false});
global.location = {hash: ""};
global.window = {addEventListener() {}, scrollTo() {}};
global.addEventListener = () => {};
const html = fs.readFileSync(process.argv[2], "utf-8");
const script = html.split("<script>")[1].split("</script>")[0];
console.log(eval(script + "\n;JSON.stringify({"
  + "menu: commonMenu(), list: changesPage(),"
  + "detail: changePage(process.argv[3] || '2026-11-20-lock-policy-review'),"
  + "missing: changePage('no-such-proposal'),"
  + "routed: (() => { location.hash = '#_changes/2026-11-20-lock-policy-review'; route();"
  + " return els.main.innerHTML; })()})"));
""", encoding="utf-8")

def _render598(example_dir, stem=None):
    if not _node598:
        return None
    _r = run(BLD / "build_html.py", example_dir / "specs")
    _page = example_dir / "specs/html/index.html"
    if _r.returncode != 0 or not _page.is_file():
        return None
    _rn = subprocess.run([_node598, str(_harness598), str(_page)]
                         + ([stem] if stem else []),
                         capture_output=True, text=True)
    if _rn.returncode != 0:
        print("  node render failed:", _rn.stderr[-300:])
        return None
    try:
        return json.loads(_rn.stdout)
    except ValueError:
        return None

_e598 = tmp / "changes598-example"
shutil.copytree(EXAMPLE, _e598, ignore=shutil.ignore_patterns("__pycache__", "html"))
_pages598 = _render598(_e598)
_e598b = tmp / "changes598-none"
shutil.copytree(EXAMPLE, _e598b, ignore=shutil.ignore_patterns("__pycache__", "html"))
for _p598 in (_e598b / "specs/yaml/_plans").rglob("*.change.yaml"):
    _p598.unlink()
_pages598b = _render598(_e598b)
_e598c = tmp / "changes598-broken"
shutil.copytree(EXAMPLE, _e598c, ignore=shutil.ignore_patterns("__pycache__", "html"))
(_e598c / "specs/yaml/_plans" / "broken.change.yaml").write_text(
    "change: [unclosed\n", encoding="utf-8")
(_e598c / "specs/yaml/_plans" / "waiver.change.yaml").write_text(
    "change:\n  name: waiver\n  title: '期限付き<b>例外</b> & 提案'\n  status: approved\n"
    "  created: 2026-12-01\n  reason: 例外を認める。\n"
    "  reason_kind: environment_change\n  expires_at: 2027-03-31\n"
    "changes:\n  - item: new:spec\n    kind: add\n    summary: |\n"
    "      新規項目を追加する。\n      2行目の説明。\n"
    "unchanged: [SPEC-AUTH-001, 文字列だけの説明, constructor]\n",
    encoding="utf-8")
(_e598c / "specs/yaml/_plans" / "datekey.change.yaml").write_text(
    "change:\n  name: datekey\n  title: 日付キーの提案\n  status: proposed\n"
    "  2026-01-01: 日付をキーにした行\n", encoding="utf-8")
_pages598c = _render598(_e598c, "waiver")
if _pages598 is None or _pages598b is None or _pages598c is None:
    check("598 change proposal pages (node unavailable, structural only)",
          _node598 is None
          and "changesPage" in (BLD / "build_html.py").read_text(encoding="utf-8"))
else:
    _d598 = _pages598["detail"]
    check("598 change proposals listed and readable in the viewing HTML",
          "変更提案（2件）" in _pages598["menu"]
          and 'href="#_changes/2026-11-20-lock-policy-review"' in _pages598["list"]
          and "アカウントロックの閾値と時間の見直し" in _pages598["list"]
          and "反映済み" in _pages598["list"]
          and "運用で得た知見" in _d598
          and "理由の種別" in _d598 and "<h3>理由</h3>" in _d598
          and "変更内容" in _d598 and "変えないもの" in _d598
          and "影響候補" in _d598 and "影響なし" in _d598 and "下流" in _d598
          and 'href="#SPEC-AUTH-002"' in _d598
          and "アカウントロックの振る舞い（SPEC-AUTH-002）" in _d598
          and "変更提案の一覧へ戻る" in _d598
          # an unknown stem falls back to the list, not a blank page
          and "生成時点の変更提案は 2件" in _pages598["missing"]
          # no proposals: no menu entry, and the list page still renders
          and "変更提案（" not in _pages598b["menu"]
          and "生成時点の変更提案は 0件" in _pages598b["list"]
          # a broken proposal file is named; the rest still render,
          # and expiry / reason kind / a new-item target show as text
          and "読み込めなかった提案ファイル" in _pages598c["list"]
          and "broken.change.yaml" in _pages598c["list"]
          and "datekey.change.yaml" in _pages598c["list"]
          and "期限付き&lt;b&gt;例外&lt;/b&gt; &amp; 提案" in _pages598c["list"]
          and "<b>例外</b>" not in _pages598c["list"]
          # the router itself lands on the proposal page
          and "アカウントロックの閾値と時間の見直し" in _pages598["routed"]
          and "変更提案の一覧へ戻る" in _pages598["routed"]
          and "変更提案（3件）" in _pages598c["menu"],
          _pages598["menu"][-200:] + _d598[:200])
    _w598 = _pages598c["detail"]
    check("598 expiry and new-item target render on the proposal page",
          "期限" in _w598 and "2027-03-31" in _w598
          and "環境変化" in _w598 and "承認済み" in _w598
          and "new:spec" in _w598 and "追加" in _w598
          and "2行目の説明。" in _w598 and "change-table" in _w598
          and 'href="#SPEC-AUTH-001"' in _w598
          and "文字列だけの説明" in _w598
          and "<li>constructor</li>" in _w598,
          _w598[:300])


# Issue #664: group the list by workflow status, keeping the file-name
# order within each group and showing unreadable files before the tables.
_e664 = tmp / "changes664-grouped"
shutil.copytree(EXAMPLE, _e664, ignore=shutil.ignore_patterns("__pycache__", "html"))
_plans664 = _e664 / "specs/yaml/_plans"
for _p664 in _plans664.rglob("*.change.yaml"):
    _p664.unlink()
for _stem664, _status664 in [
    ("a-rejected", "rejected"), ("b-proposed", "proposed"),
    ("c-unknown", "unexpected"), ("d-applied", "applied"),
    ("e-approved", "approved"), ("f-proposed", "proposed"),
    ("g-empty", "''"),
]:
    (_plans664 / f"{_stem664}.change.yaml").write_text(
        f"change:\n  name: {_stem664}\n  status: {_status664}\n"
        "  created: 2026-12-01\nchanges: []\n", encoding="utf-8")
(_plans664 / "broken.change.yaml").write_text("change: [unclosed\n", encoding="utf-8")
_expected664 = [
    ("提案中（2件）", ["b-proposed", "f-proposed"]),
    ("承認済み（1件）", ["e-approved"]),
    ("反映済み（1件）", ["d-applied"]),
    ("却下（1件）", ["a-rejected"]),
    ("不明な状態（2件）", ["c-unknown", "g-empty"]),
]
_r664 = run(BLD / "build.py", _e664 / "specs", "--no-validate")
_mdpath664 = _e664 / "specs/markdown/_project/changes.md"
_md664 = _mdpath664.read_text(encoding="utf-8") if _r664.returncode == 0 else ""
_mdparts664 = re.split(r"^## (.+)$", _md664, flags=re.M)
_mdgroups664 = [
    (heading, re.findall(r"\]\(changes/([^/]+)\.md\)", body))
    for heading, body in zip(_mdparts664[1::2], _mdparts664[2::2])
]
check("664 Markdown groups in workflow order with counts and stable row order",
      _r664.returncode == 0 and _mdgroups664 == _expected664
      and "読み込めなかった提案ファイル: broken.change.yaml" in _mdparts664[0]
      and "| unexpected |" in _mdparts664[-1]
      and "| [g-empty](changes/g-empty.md) |  |" in _mdparts664[-1],
      str(_mdgroups664))
check("664 Markdown omits empty status groups",
      re.findall(r"^## (.+)$", (EXAMPLE / "specs/markdown/_project/changes.md").read_text(
          encoding="utf-8"), re.M) == ["反映済み（2件）"])
if _node598:
    _pages664 = _render598(_e664)
    _html664 = _pages664["list"] if _pages664 else ""
    _htmlparts664 = re.split(r"<h3>([^<]+（\d+件）)</h3>", _html664)
    _htmlgroups664 = [
        (heading, re.findall(r'href="#_changes/([^"]+)"', body))
        for heading, body in zip(_htmlparts664[1::2], _htmlparts664[2::2])
    ]
    check("664 HTML groups in workflow order with counts and stable row order",
          _htmlgroups664 == _expected664
          and "<h3>読み込めなかった提案ファイル</h3>" in _htmlparts664[0]
          and "<li>broken.change.yaml</li>" in _htmlparts664[0]
          and '<td data-label="状態">unexpected</td>' in _htmlparts664[-1]
          and '<td data-label="状態"></td>' in _htmlparts664[-1],
          str(_htmlgroups664))
    check("664 HTML omits empty status groups",
          _pages598 is not None and _pages598b is not None
          and re.findall(r"<h3>([^<]+（\d+件）)</h3>", _pages598["list"]) == ["反映済み（2件）"]
          and not re.findall(r"<h3>([^<]+（\d+件）)</h3>", _pages598b["list"]))
else:
    check("664 HTML groups (node unavailable, structural only)",
          "groups.set(null, [])" in (BLD / "build_html.py").read_text(encoding="utf-8"))


# 263. Issue #600: display labels and values read in Japanese
# in both outputs. The project overview's applicability table
# says 項目の種類 / 作るかどうか with 要件（REQ） / 作る instead
# of 型 / 決定内容 / apply, the generated Markdown project page
# carries the same table, and the viewing HTML shows status,
# component, priority, category, kind, auth, effect and
# automation values in Japanese, mirroring the Markdown labels.
# IDs, registry keys and user-written values stay as written.
_node600 = shutil.which("node")
_harness600 = tmp / "html-japanese600-harness.js"
tmp.mkdir(exist_ok=True)
_harness600.write_text(r"""
const fs = require("fs");
const el = () => ({addEventListener() {}, textContent: "", innerHTML: "", value: "",
  dataset: {}, style: {},
  classList: {add() {}, remove() {}, toggle() { return false; },
    contains: () => false}});
const els = {};
global.document = {documentElement: {dataset: {}},
  getElementById: id => (id === "gap-only" || id === "graph-req") ? null
    : (els[id] || (els[id] = el())),
  querySelectorAll: () => [], querySelector: () => null};
global.localStorage = {getItem: () => null, setItem() {}};
global.matchMedia = () => ({matches: false});
global.location = {hash: ""};
global.window = {addEventListener() {}, scrollTo() {}};
global.addEventListener = () => {};
const html = fs.readFileSync(process.argv[2], "utf-8");
const script = html.split("<script>")[1].split("</script>")[0];
console.log(eval(script + "\n;JSON.stringify({"
  + "project: projectPage(), home: homePage(), matrix: matrixPage(),"
  + "req: itemPage(byId['REQ-AUTH-001']),"
  + "iface: itemPage(byId['IF-AUTH-001']),"
  + "perm: itemPage(byId['PERM-AUTH-001']),"
  + "test: itemPage(byId['TEST-AUTH-001']),"
  + "dec: itemPage(byId['DEC-0001']),"
  + "data: itemPage(byId['DATA-USER-001']),"
  + "searchJa: searchMatches(byId['REQ-AUTH-001'], '承認済み').length,"
  + "searchJa2: searchMatches(byId['REQ-AUTH-001'], '共通基盤').length,"
  + "searchRaw: searchMatches(byId['REQ-AUTH-001'], 'approved').length})"));
""", encoding="utf-8")

_e600 = tmp / "japanese600-example"
shutil.copytree(EXAMPLE, _e600, ignore=shutil.ignore_patterns("__pycache__", "html"))
# Scoping cases (#600 review): skip/undecided with a reason, a
# project-defined component name, a DEC whose decision prose is
# exactly "apply", and a data field whose type is DATA.
_proj600p = _e600 / "specs/yaml/_project/project.yaml"
_proj600t = _proj600p.read_text(encoding="utf-8")
_proj600t = _proj600t.replace(
    "  - { type: SPEC, decision: apply }",
    "  - { type: SPEC, decision: skip, reason: 画面仕様に集約する }")
_proj600t = _proj600t.replace(
    "  - { type: FLOW, decision: apply }",
    "  - { type: FLOW, decision: undecided }")
_proj600t = _proj600t.replace(
    "components: [common, frontend, backend]",
    "components: [{id: common, label: 旧共通名}, frontend, backend]")
_proj600t += "\ncomponent_labels: {common: 共通基盤}\n"
_proj600p.write_text(_proj600t, encoding="utf-8")
_dec600p = _e600 / "specs/yaml/decisions/DEC-0001.yaml"
_dec600p.write_text(_dec600p.read_text(encoding="utf-8").replace(
    "decision: bcrypt を採用する", "decision: apply"), encoding="utf-8")
_data600p = _e600 / "specs/yaml/data/logical/DATA-USER-001.yaml"
_data600p.write_text(_data600p.read_text(encoding="utf-8").replace(
    "type: string, required: true, unique: true",
    "type: DATA, required: true, unique: true", 1).replace(
    "type: integer", "type: state", 1), encoding="utf-8")
_pages600 = None
_md600 = ""
_rb600 = run(BLD / "build.py", _e600 / "specs")
_proj600 = _e600 / "specs/markdown/_project/project.md"
if _proj600.is_file():
    _md600 = _proj600.read_text(encoding="utf-8")
if _node600:
    _page600 = _e600 / "specs/html/index.html"
    if _rb600.returncode == 0 and _page600.is_file():
        _rn600 = subprocess.run([_node600, str(_harness600), str(_page600)],
                                capture_output=True, text=True)
        if _rn600.returncode == 0:
            try:
                _pages600 = json.loads(_rn600.stdout)
            except ValueError:
                _pages600 = None
        else:
            print("  node render failed:", _rn600.stderr[-300:])
if _pages600 is None:
    check("600 Japanese display labels (node unavailable, structural only)",
          _node600 is None
          and "VALUE_LABEL_JA" in (BLD / "build_html.py").read_text(encoding="utf-8")
          and "| 要件（REQ） | 作る |" in _md600)
else:
    _p600 = _pages600["project"]
    check("600 applicability and values read in Japanese in both outputs",
          # viewing HTML project overview
          "項目の種類" in _p600 and "作るかどうか" in _p600
          and "要件（REQ）" in _p600 and ">作る<" in _p600
          and "apply" not in _p600 and "決定内容" not in _p600
          and "Web構成（web）" in _p600 and "再利用しない" in _p600
          and "下書き" in _p600 and "共通基盤（common）" in _p600
          and "旧共通名" not in _p600
          # generated Markdown project page carries the same table
          and "## 適用方針" in _md600
          and "| 項目の種類 | 作るかどうか | 理由 |" in _md600
          and "| 要件（REQ） | 作る |" in _md600
          and "Web構成（web）" in _md600
          and "下書き、レビュー中、承認済み、廃止" in _md600
          and "- 共通基盤（common）" in _md600
          and "- IDの再利用: 再利用しない" in _md600
          # item pages, home tiles and the matrix: status and
          # enum values in Japanese, codes kept where they are ids
          and ">承認済み</span>" in _pages600["home"]
          and ">approved</span>" not in _pages600["home"]
          and ">承認済み</span>" in _pages600["matrix"]
          and "優先度</dt><dd>必須</dd>" in _pages600["req"]
          and "分類</dt><dd>機能</dd>" in _pages600["req"]
          and "検証方法</dt><dd>テスト</dd>" in _pages600["req"]
          and "認証なし" in _pages600["iface"]
          and ">許可<" in _pages600["perm"] and ">禁止<" in _pages600["perm"]
          and "allow" not in _pages600["perm"]
          and "受け入れ" in _pages600["test"]
          and "not_yet" not in _pages600["test"]
          # scoping: skip/undecided with reason in both outputs,
          # DEC prose and data types untouched, project component
          # name honoured, Japanese display values searchable
          and "| 機能仕様（SPEC） | 作らない | 画面仕様に集約する |" in _md600
          and "| 業務フロー（FLOW） | 未定 |" in _md600
          and "作らない" in _p600 and "未定" in _p600
          and "画面仕様に集約する" in _p600
          and "共通基盤（common）" in _p600
          and "担当区分</dt><dd>共通基盤</dd>" in _pages600["req"]
          and ">apply<" in _pages600["dec"]
          and ">作る<" not in _pages600["dec"]
          and ">DATA<" in _pages600["data"]
          and "データ（論理）（DATA）" not in _pages600["data"]
          and ">state<" in _pages600["data"]
          and ">状態遷移<" not in _pages600["data"]
          and _pages600["searchJa"] > 0 and _pages600["searchJa2"] > 0
          and _pages600["searchRaw"] > 0,
          _p600[:300] + _md600[:200])

# 264. Issue #602: the semantic check judges at a finer grain.
# A compound condition is decomposed and every part must hold,
# a value is traced to its final use or output, failure
# handling itself can fail and is checked part by part, a
# related spec from another plan stays in scope, skipping
# tests or builds does not skip the static check or the
# independent review, and code review looks for captured
# exceptions and held information that is never used.
_sc602 = (SKILLS / "tora-implement/references/semantic-check.md").read_text(
    encoding="utf-8")
_si602 = (SKILLS / "tora-implement/SKILL.md").read_text(encoding="utf-8")
_cr602 = (SKILLS / "tora-review/references/code-review.md").read_text(
    encoding="utf-8")
check("602 semantic-check criteria are concrete",
      "それぞれを独立した判定条件に分解して列挙する" in _sc602
      and "すべてを満たして初めて元の条件を充足とする" in _sc602
      and "取得・生成・保持の有無だけで充足としない" in _sc602
      and "最終的な利用・出力・副作用" in _sc602
      and "異常処理そのものの失敗まで確認する" in _sc602
      and "回復処理の失敗、後続処理の継続・中断" in _sc602
      and "別の計画に属する仕様を実現している場合は、その仕様の影響条件も判定対象に含める" in _sc602
      and "テスト・ビルドの省略は、実行による確認の省略であり、読み比べによる確認の省略ではない" in _sc602
      and "手順7の意味的チェックと手順9のコードレビューは省略しない" in _si602
      and "捕捉した例外や、保持した診断情報が、使われないまま捨てられていないか" in _cr602
      and "二次的な失敗が、元の失敗と区別できる形で残るか" in _cr602
      and "すべてを満たすことを求めるのは、同時に要求される条件に限る" in _sc602
      and "両方を必須としてはならない" in _sc602
      and "影響する仕様IDと最終利用箇所を判定材料に追加する" in _sc602
      and "省略の指示は、収束ループとコードレビュー修正後の再チェックにも引き継ぐ" in _sc602
      and "実装チェックと意味的チェックと再レビューは省略しない" in _si602
      and "実行証拠だけが不足して不明が残る場合は、追補実装を繰り返しても証拠は得られない" in _sc602
      and "追補計画の対象項目の note へ `plan.py mark --note` で転記する" in _sc602
      and "計画の作成直後に、対象項目の note へ `plan.py mark --note` で省略する工程を記録する" in _si602)

# 265. Issue #604: the three confirmations carry distinct roles
# (understanding of the request, scope in/out, final approval as
# the implementation baseline) and the presentation says which
# one it is. Small, clear requests may merge the first two into
# one round trip under stated conditions, the project-description
# revision rides along with the direction check instead of its
# own round trip, and already-requested scope continues without
# stopping at every step: stops are approval, undecided judgments
# only the user can make, and scope changes. Unrequested next
# actions still wait for a reply, and final approval is never
# merged or skipped.
_hb604 = (SKILLS / "tora-router/references/handback-guide.md").read_text(
    encoding="utf-8")
_as604 = (SKILLS / "tora-author/SKILL.md").read_text(encoding="utf-8")
_hr604 = (SKILLS / "tora-author/references/hearing.md").read_text(
    encoding="utf-8")
_cf604 = (SKILLS / "tora-router/references/change-flows.md").read_text(
    encoding="utf-8")
_rt604 = (SKILLS / "tora-router/SKILL.md").read_text(encoding="utf-8")
_sec2_604 = section(_as604, "### 2. ヒアリングする")
_sec4_604 = section(_as604, "### 4. 要件の方向性を確認する")
_sec8_604 = section(_as604, "### 8. 承認を依頼する")
check("604 confirmation roles and fewer duplicate confirmations",
      "## 3つの確認の役割" in _hb604
      and "依頼内容の理解が合っているかを確認する" in _hb604
      and "作る範囲と作らない範囲が合っているかを確認する" in _hb604
      and "この内容を実装の基準として確定してよいかを確認する" in _hb604
      and "まず理解の確認です" in _hb604
      and "次に範囲の確認です" in _hb604
      and "最後に承認のお願いです" in _hb604
      and "最終承認だけが承認であり、省略も前二つとの合体もしない" in _hb604
      and "依頼済みの範囲は、工程ごとに止まらずに継続する" in _hb604
      and "止まるのは、承認を求めるときと、ユーザーでなければ決められない未決の判断があるときと、依頼の範囲が変わるときだけである" in _hb604
      and "案内しただけの次のアクション（まだ依頼を受けていないもの）は、ユーザーの返事なしに実行しない" in _hb604
      and "プロジェクト説明の修正確認は、独立した往復にせず、方向性確認に同梱する" in _hb604
      and "依頼内容の理解が合っているかの確認であることを示す" in _sec2_604
      and "この確認と手順4の方向性確認を1回にまとめてよい" in _sec2_604
      and "対象が単一の機能に収まり、要件が少数で、既存の仕組みの範囲内で実現できる" in _sec2_604
      and "作る範囲と作らない範囲が、依頼の文面とヒアリング結果から一意に読める" in _sec2_604
      and "未決定・不足が残っておらず" in _sec2_604
      and "まとめずに通常の2回の確認に戻す" in _sec2_604
      and "条件を満たすか迷う場合は、まとめない" in _sec2_604
      and "作る範囲と作らない範囲が合っているかの確認であることを示す" in _sec4_604
      and "方向性の確認に同梱して、要件の確認とあわせて1回で示す" in _sec4_604
      and "プロジェクト説明の修正だけのために、別の確認の往復を増やさない" in _sec4_604
      and "ポスター案を現行のポスターとは別ファイルで作って方向性の確認に示し" in _sec4_604
      and "確認が取れるまで現行のポスターと project.yaml の `overview_image` は変えない" in _sec4_604
      and "要件の方向性とプロジェクト説明の修正案への回答を分けて求める" in _sec4_604
      and "ポスター案がある場合はその採用も揃えて反映し" in _sec4_604
      and "ポスターを作る・更新する場合に限ってポスターにも反映し" in _sec4_604
      and "既存の仕組みへ単一機能を追加する依頼でも、条件を満たせばまとめられる" in _sec2_604
      and "新規作成と機能追加でヒアリングを省略した場合は、この提示も省略し、方向性確認へ進む" in _hr604
      and "既存項目の改訂だけの場合は、方向性確認は行わず、改訂の手順へ進む" in _hr604
      and "ポスター案がある場合はそれも更新し" in _sec4_604
      and "更新前の説明案への回答は、更新後の案への同意として流用しない" in _sec4_604
      and "下流へ進む条件は、方向性が確認済みで、下流に影響する未決の判断がないことである" in _sec4_604
      and "説明案だけが差し戻し・未回答の場合は、現行の説明を維持し、ポスター案があるときは採用せずに残りの項目へ進み" in _sec4_604
      and "説明案への未回答は採用の同意として扱わず" in _sec4_604
      and "更新前の説明案への回答は流用しない" in section(_cf604, "## 新規作成")
      and "更新前の説明案への回答は流用しない" in section(_cf604, "## 機能追加")
      and "説明案だけが差し戻し・未回答の場合は、現行の説明を維持し、ポスター案があるときは採用せずに進む" in section(_cf604, "## 新規作成")
      and "説明案だけが差し戻し・未回答の場合は、現行の説明を維持し、ポスター案があるときは採用せずに進む" in section(_cf604, "## 機能追加")
      and "要件への指摘があれば" in section(_cf604, "## 新規作成")
      and "要件への指摘があれば" in section(_cf604, "## 機能追加")
      and "方向性が確認済みで、下流に影響する未決の判断がなければ、残りの項目へ進む" in section(_cf604, "## 新規作成")
      and "方向性が確認済みで、下流に影響する未決の判断がなければ、残りの項目へ進む" in section(_cf604, "## 機能追加")
      and _cf604.count("ヒアリングを省略した場合は、この確認も省略して方向性確認へ進む") == 2
      and _cf604.count("確認が取れてから説明の更新と揃えて採用する") == 2
      and "理解の確認と範囲の確認の両方であることを冒頭で示す" in _sec4_604
      and "この内容を実装の基準として確定してよいかの確認であることを示す" in _sec8_604
      and "最終承認は省略しない" in _sec8_604
      and "依頼内容の理解が合っているかの確認であることを示す" in _hr604
      and "この確認を要件の方向性確認と1回にまとめられる" in _hr604
      and _cf604.count("修正案を方向性の確認に同梱して示し") == 2
      and _cf604.count("ヒアリング結果の確認と要件の方向性確認を1回にまとめてよい") == 1
      and "最終承認。ヒアリング結果の確認と方向性確認をまとめた場合も、省略も合体もしない" in _cf604
      and "依頼済みの範囲は工程ごとに止まらずに継続し" in _cf604
      and "依頼済みの範囲は、段階ごとに返事を待って止まらずに継続する" in _rt604
      and "止まるのは、承認と、ユーザーでなければ決められない未決の判断と、依頼の範囲の変更のときだけである" in _rt604)

# 266. Issue #605: proposal approval is both permission to change
# and confirmation of the post-change spec for the presented diff.
# Reflecting within the approved scope needs no second approval
# (recording approver/date/hash is part of that reflection); only
# a change of content or scope needs re-approval. Every approval
# request shows the target, the behavior that changes, and the
# work that proceeds after approval, and a bare "approved" covers
# both confirming the spec and the presented follow-up work, but
# not work that was not presented.
_cp605 = (SKILLS / "tora-router/references/change-proposal.md").read_text(
    encoding="utf-8")
_hb605 = (SKILLS / "tora-router/references/handback-guide.md").read_text(
    encoding="utf-8")
_cf605 = (SKILLS / "tora-router/references/change-flows.md").read_text(
    encoding="utf-8")
_as605 = (SKILLS / "tora-author/SKILL.md").read_text(encoding="utf-8")
_va605 = (SKILLS / "tora-validate/SKILL.md").read_text(encoding="utf-8")
_dg605 = (SKILLS / "tora-router/references/delegation-guide.md").read_text(
    encoding="utf-8")
_pa605 = (SKILLS / "tora-author/references/policy-application.md").read_text(
    encoding="utf-8")
_ap605 = (SKILLS / "tora-author/templates/author-spec.prompt.md").read_text(
    encoding="utf-8")
_sec8_605 = section(_as605, "### 8. 承認を依頼する")
check("605 proposal approval and re-approval are unified",
      "## 提案承認と再承認の関係" in _cp605
      and "提案の承認は、変更する許可であると同時に、提示した差分のとおりに変更後の仕様を確定する承認である" in _cp605
      and "承認後にその範囲どおりに正本へ反映した場合は、反映後の仕様について重ねて承認を求めない" in _cp605
      and "提案承認に基づく反映であり、新たな承認ではない" in _cp605
      and "内容や範囲が変わった場合だけ、再承認を求める" in _cp605
      and "下流の改訂で意味の変更が提案の範囲を超える場合" in _cp605
      and "範囲内かどうか判断に迷う場合は、再承認を求める側に倒す" in _cp605
      and "再承認が済むまでは、範囲を超えた分について approved_hash を記録し直さない" in _cp605
      and "承認依頼では、「今回の対象」「変わる振る舞い」「承認後に進む作業」を一緒に示す" in _cp605
      and "提示していない作業は、その一言には含まれない" in _cp605
      and "この事後の記録は承認の代わりにはならず" in _cp605
      and "- 今回の対象:" in _hb605
      and "- 変わる振る舞い:" in _hb605
      and "- 承認後に進む作業:" in _hb605
      and "「承認します」という一言は、提示した対象と変わる振る舞いについて仕様を確定することと、提示した承認後に進む作業へ進むことの、両方を許可した扱いとする" in _hb605
      and "承認だけで実装を始めず" in _hb605
      and "改めて実装開始の許可を求めない" in _hb605
      and "範囲どおりに反映した場合は反映後に重ねて承認を求めない" in _hb605
      and "反映後の再承認は求めず、提案承認に基づいて記録と再生成まで済ませたことを報告する" in _hb605
      and "変更提案の承認がこの最終承認を兼ねる" in _cf605
      and "手順6で反映後の仕様レビューにより範囲内と確認してから行う" in _cf605
      and "この記録は新たな承認ではなく、ユーザーへ重ねて承認を求めない" in _cf605
      and "提案の内容や範囲を超えて意味欄が変わっている項目が見つかった場合は、勝手に記録し直さず、変更提案を更新する（まだ何も反映していないか、反映した分を戻した場合に限る）か、追加の差分は別の変更提案として承認を得るか、超過分を取り消す" in _cf605
      and "緊急修正の追いつかせで変わった項目は、事後承認を得てから承認者と承認日を更新し、記録し直す" in _cf605
      and "下流の改訂で意味の変更が提案の範囲を超える場合は、その分は反映せず、提案を更新して再承認を得てから反映する" in _cf605
      and "承認依頼で「承認後に進む作業」に実装開始を示していた場合は、改めて実装開始の許可を求めずに進める" in _cf605
      and "追いつかせた改訂項目は反映後に再承認を求め" in _cf605
      and "変更提案の承認に基づいて範囲どおりに反映した改訂項目は、この流れで重ねて承認を求めない" in _cf605
      and "承認依頼では、「今回の対象」「変わる振る舞い」「承認後に進む作業」を一緒に示す" in _sec8_605
      and "両方を許可した扱いとする" in _sec8_605
      and "提案承認が最終承認を兼ねる承認済み項目で、承認済みの変更提案の範囲どおりに反映した改訂項目だけを、承認の候補から除く" in _sec8_605
      and "提案に沿って追随改訂した下書きやレビュー中の項目は、候補から除かずに最終承認の対象として残す" in _sec8_605
      and "候補から除いた結果、承認対象が0件の場合にだけ" in _sec8_605
      and "単に状態が承認済み（approved）であることだけでは、候補から除かない" in _sec8_605
      and "これは最終承認の省略ではなく、変更提案の承認が最終承認を兼ねているためである" in _sec8_605
      and "仕様レビューの必須の指摘への対応で内容や範囲が提案を超えて変わる場合は、反映する前に変更提案を更新し、その差分について再承認を依頼する" in _sec8_605
      and "範囲どおりであれば再承認は求めず、反映後の仕様レビューで範囲内と確認してから、承認の流れで記録し直す" in _va605
      and "承認された差分の範囲どおりに反映した場合は、重ねて承認を求めない" in _dg605
      and "「今回の対象」（方針）と「変わる振る舞い」" in _pa605
      and "提案承認と再承認の関係は、tora-router の `references/change-proposal.md` の定義に従う" in _pa605
      and "「今回の対象」「変わる振る舞い」「承認後に進む作業」を一緒に示す" in _ap605
      and "対象がすでに承認済みの項目だけの場合は、この手順を省略し" not in _as605
      and "改訂した項目は、再承認のときに" not in _cf605)

# 605 follow-up from the independent review: the omission is
# per item (new items in the same round still need approval),
# out-of-scope review fixes are re-approved before they touch the
# canon, emergency catch-up is an approval target and part of its
# completion condition, a policy-adoption OK covers only the
# presented work, and tool messages for a hash mismatch ask to
# check against the approved diff instead of demanding re-approval.
_appr605 = (SKILLS / "tora-validate/scripts/approval.py").read_text(
    encoding="utf-8")
_val605 = (SKILLS / "tora-validate/scripts/validate.py").read_text(
    encoding="utf-8")
_chk605 = (SKILLS / "tora-validate/scripts/checkup.py").read_text(
    encoding="utf-8")
_bh605 = (SKILLS / "tora-build/scripts/build_html.py").read_text(
    encoding="utf-8")
_rv605 = (SKILLS / "tora-review/SKILL.md").read_text(encoding="utf-8")
_rq605 = (SKILLS
          / "tora-author/references/resolve-open-questions.md").read_text(
              encoding="utf-8")
_qr605 = (SKILLS / "tora-author/references/quality-review.md").read_text(
    encoding="utf-8")
check("605 mixed proposal keeps new-item approval",
      "新規項目が残っている場合は、それらについて承認を依頼する" in _sec8_605
      and "提案の内容や範囲を超えて変わった項目が残っている場合は、変更提案の更新と再承認へ戻す" in _sec8_605
      and "`add` で含めた新規項目は、提案承認では確定せず、作成と仕様レビューの後に最終承認を求める" in _cp605
      and "提案承認で確定する項目と、反映後の最終承認が必要な項目（新規項目と、下書き・レビュー中の追随項目）がある場合、`add` の有無にかかわらず分けて示す" in _hb605
      and "提案承認で確定する項目と、反映後の最終承認が必要な項目（新規項目と、下書き・レビュー中の追随項目）がある場合は、`add` の有無にかかわらず分けて示す" in _cp605
      and "それらに依存する実装はその最終承認後に進む" in _hb605
      and "新規項目と下書き・レビュー中の追随項目は、最終承認の対象として残す" in _ap605
      and "改訂案を提示し直すときは、提案の status を proposed に戻し、approved_by と approved_at を空に戻す" in _cp605
      and "反映と記録が終わったら、提案の status を applied にし、提案ファイルを削除せず _plans/archive/ へ移してから、最終の検証と再生成を行う" in _cp605
      and "提案の状態を applied にし、提案ファイルを _plans/archive/ へ移してから、最終の終了チェックで検証と再生成を行って" in _cf605
      and "提案で確定する対象に未決事項（open_questions）が残っている場合は、承認を依頼する前に解消するか、該当する差分を承認対象から外す" in _cp605
      and "内容や範囲が提案を超えて変わった場合は、項目単体の再承認で済ませず、変更提案を更新して再承認を得るか、超過分を取り消してから進める" in _cf605
      and "すでに一部を反映した場合は、同じ提案を proposed に戻さない" in _cp605
      and "追加の差分は別の変更提案として承認を求める" in _cp605
      and "変更提案の内容や範囲を超えて変わった項目は、この通常の承認依頼には含めない" in _sec8_605
      and "すでに一部を反映してその分を残す場合は、元の提案を更新せず、追加の差分は別の変更提案として再承認を得てから反映する" in _cp605
      and "未反映の差分を元の提案の changes から外して別の変更提案へ移し" in _cp605
      and "承認対象から外した差分は、提案の changes からも外して別の変更提案へ移し" in _cp605
      and "同一項目の中で一部の振る舞いだけを反映した場合は、元の提案の before・after・summary を実際に反映した範囲に書き直し" in _cp605
      and "新規項目だけの提案は作らず、元の提案から外して下書きの作成と最終承認の経路へ回す" in _cp605
      and "最終承認の対象として残した新規・下書き・レビュー中の項目がある場合は、仕様レビューの後にその最終承認を求める" in _cf605
      and "最終承認の対象として残した項目に依存する実装は、その最終承認が済んでから進める" in _cf605
      and "廃止の承認は提案に記録し、deprecated になった項目の approved_hash は記録し直さない" in _cp605
      and "廃止の承認は変更提案に記録し、deprecated になった項目の approved_hash は記録し直さない" in _cf605
      and "提案の before と after に、登録値の変更前後と、参照する項目の振る舞いの変化を示す" in _cf605)
check("605 approval hash is recorded after the reflection review",
      "反映後の仕様レビューで範囲内と確認してから、提案承認が最終承認を兼ねる承認済み項目についてだけ、承認者と承認日を更新し" in _cp605
      and "反映後の仕様レビューで反映が承認された範囲どおりであることを確認してから、提案承認が最終承認を兼ねる承認済み項目についてだけ、承認者と承認日を更新し" in _cf605
      and "一緒に改訂した下書き（draft）やレビュー中（review）の項目は記録の対象に含めず、最終承認の対象として残す" in _cf605
      and "一緒に改訂した下書きやレビュー中の項目は記録の対象に含めず、最終承認の対象として残す" in _sec8_605
      and "提案の範囲どおりに反映した改訂項目の承認情報と approved_hash の更新は、この仕様レビューで範囲内と確認してから、提案承認が最終承認を兼ねる承認済み項目についてだけ行う" in _sec8_605)
check("605 proposal diff is reviewed before proposal approval",
      "承認を依頼する前に、提案の差分について tora-review の仕様レビューを必須で実施し、必須の指摘を無くしてから承認を求める" in _cp605
      and "承認を依頼する前に、提案の差分について tora-review の仕様レビューを必須で実施し、必須の指摘を無くしてから承認を求める" in _cf605
      and "承認を依頼する前に提案の差分を仕様レビューする" in _rv605
      and "反映後の仕様レビューは、反映が承認された範囲どおりであるかの照合として実施する" in _cp605
      and "正本へ反映する前に修正案を正本の外でレビューし、提案を更新して再承認を得てから反映する" in _sec8_605
      and "修正案は正本の外でレビューし、再承認を得てから反映する" in _cp605)
check("605 open-question decisions do not bypass re-approval",
      "承認済みの変更提案の内容や範囲を超えるものは、その場で反映しない" in _rq605
      and "提案を更新して再承認を得てから、対象項目と影響先へ反映する" in _rq605
      and "承認済みの変更提案の内容や範囲を超えるものは、提案を更新して再承認を得てから反映する" in _qr605
      and "それを覆う承認済みの変更提案がない場合も、その場で反映しない" in _rq605
      and "新規に変更提案を作って承認を得てから、対象項目と影響先へ反映する" in _rq605
      and "それを覆う承認済みの変更提案がないものは、新規に変更提案を作って承認を得てから反映する" in _qr605)
check("605 emergency catch-up needs post-approval everywhere",
      "緊急修正で事前に承認された差分なく改訂した項目" in _sec8_605
      and "追いつかせた改訂項目の事後承認と approved_hash の記録し直しが済んでいること" in _cf605
      and "緊急修正で事前に承認された差分なく改訂した場合は、この流れで事後承認を求める" in _cf605
      and "緊急修正で事前に承認された差分なく改訂した場合は、事後承認を依頼する" in _ap605)
check("605 policy adoption OK covers only presented work",
      "OK という返答は、提示した方針の確定と、提示した承認後に進む作業の両方を許可した扱いとする" in _pa605
      and "提示していない作業（既存の仕様や実装の再確認など）は、その返答には含まれない" in _pa605
      and "提示していない作業は、その一言には含まれない" in _hb605
      and "示していなかった場合は、実装を次のアクションとして案内し、依頼を受けてから進める" in _cf605)
check("605 hash-mismatch messages ask to check the approved diff",
      "update approved_by/approved_at and re-record without re-approval after the post-reflection review confirms it is within scope" in _appr605
      and "update approved_by/approved_at and re-record with approval.py record without re-approval after the post-reflection review confirms it is within scope" in _val605
      and "反映後の仕様レビューで範囲内と確認してから、承認者と承認日を更新し、再承認なしで approval.py record で記録し直し" in _chk605
      and "反映後の仕様レビューで範囲内と確認してから、承認者と承認日を更新し、再承認なしで記録し直し" in _bh605
      and "承認済みの変更提案の差分どおりの反映か確認してください" in _bh605
      and "if this is an emergency-fix catch-up, get post-approval and then update approved_by/approved_at and re-record" in _appr605
      and "if this is an emergency-fix catch-up, get post-approval and then update approved_by/approved_at and re-record with approval.py record" in _val605
      and "update the change proposal (only if nothing has been reflected yet or the reflected part was reverted) or create a separate change proposal for the additional diff and get it approved, or revert the excess, before re-recording" in _appr605
      and "update the change proposal (only if nothing has been reflected yet or the reflected part was reverted) or create a separate change proposal for the additional diff and get it approved, or revert the excess, before re-recording" in _val605
      and "緊急修正の追いつかせであれば事後承認を得てから承認者と承認日を更新して記録し直し" in _chk605
      and "緊急修正の追いつかせであれば事後承認を得てから承認者と承認日を更新して記録し直し" in _bh605
      and "変更提案を更新する（まだ何も反映していないか、反映した分を戻した場合に限る）か、追加の差分は別の変更提案として承認を得るか、超過分を取り消してから記録し直す" in _chk605
      and "変更提案を更新する（まだ何も反映していないか、反映した分を戻した場合に限る）か、追加の差分は別の変更提案として承認を得るか、超過分を取り消してから記録し直してください" in _bh605
      and "緊急修正の追いつかせであれば、事後承認を得てから承認者と承認日を更新し、記録し直す" in _va605
      and "再承認が必要です" not in _bh605)
_im605 = (SKILLS / "tora-implement/SKILL.md").read_text(encoding="utf-8")
_ip605 = (SKILLS / "tora-implement/templates/implement-spec.prompt.md").read_text(
    encoding="utf-8")
check("605 hash-mismatched items are held from implementation",
      "対象範囲に承認ハッシュの不一致（tora-validate の approval.py check で changed）がある項目は、status が承認済み（approved）でも実装対象にしない" in _im605
      and "変更提案の（再）承認や緊急修正の事後承認が済んで記録が更新されるまで、その項目の実装は保留し" in _im605
      and "changed（承認ハッシュ不一致）の項目は status が approved でも実装せずに報告する" in _ip605
      and "緊急修正の事後承認と記録の更新が済むまで、その項目の実装は保留する" in _ip605)
check("605 emergency catch-up and partial split keep approval counts",
      "緊急修正の追いつかせで、先行実装の内容を open_questions に残して正本へ反映する場合は、この事前承認の条件は適用せず、反映後の事後承認の流れ" in _rq605
      and "緊急修正の追いつかせで、先行実装の内容を open_questions に残して正本へ反映する場合は、この事前承認の条件は適用せず、反映後の事後承認の流れ" in _qr605
      and "反映済みの範囲だけでは承認時に提示した振る舞いと制約を満たさない場合（互換対応だけが保留になった場合など）は、旧承認で確定しない" in _cp605
      and "分割後の差分について改めて承認を得てから、記録と再生成を済ませる" in _cp605
      and _cf605.count("示していなかった場合は、実装を次のアクションとして案内し、依頼を受けてから進める") >= 3
      and "提案承認で「承認後に進む作業」に実装の撤去を示していた場合は、改めて撤去の許可を求めずに進める" in _cf605
      and "示していなかった場合は、撤去を次のアクションとして案内し、依頼を受けてから進める" in _cf605)

# 267. Issue #606: hearing viewpoints are candidates to select
# from, not a list to ask in full. Start from the central three
# points (who uses it, what it solves, how far this round goes),
# skip unrelated viewpoints under stated criteria (but never
# high-impact ones without grounds), stop when the stated end
# criteria are met even if candidates remain, ask difficult
# judgments one at a time while grouping 2-3 simple fact checks,
# and state what stays on hold when something is left undecided.
_hr606 = (SKILLS / "tora-author/references/hearing.md").read_text(
    encoding="utf-8")
_as606 = (SKILLS / "tora-author/SKILL.md").read_text(encoding="utf-8")
_sec2_606 = section(_as606, "### 2. ヒアリングする")
check("606 hearing questions are selected, not asked in full",
      "## 質問の選び方と聞き終わり" in _hr606
      and "全部を順に聞く一覧ではなく、必要な質問を選ぶための候補である" in _hr606
      and "最初は中心3点、すなわち「誰が使う」「何を解決する」「今回どこまで作る（やらないことを含む）」を中心に聞く" in _hr606
      and "中心3点の回答から、今回の範囲と利用形態に関係する観点だけを選び、必要な質問だけを聞く" in _hr606
      and "その観点が今回の範囲・利用形態・扱うデータ・外部連携のいずれにも該当しないと分かる" in _hr606
      and "答えがどちらでも、作るものと作らない範囲が変わらず、今回作る・改訂する項目の振る舞い・制約・前提も変わらない" in _hr606
      and "後工程で決めても、要件と範囲と、今回作る・改訂する項目の振る舞い・制約・前提に手戻りが生じない" in _hr606
      and "法令・個人情報・安全・金銭など、見落とすと影響が大きい観点は、該当しないと分かる根拠がない限り省かない" in _hr606
      and "資料や既存の承認済み方針で確定している観点は、確認済みとして扱い、聞き直さない" in _hr606
      and "該当するかどうかや、適用される制約が不明な場合は、その点だけを短く確認する" in _hr606
      and "聞き終わりの目安は、次のすべてを満たしたときとする" in _hr606
      and "中心3点が決まっているか、「おまかせ」か、未定として保留になるものが明示されている" in _hr606
      and "未定にした事項に依存する質問は、その事項とあわせて保留として記録されている" in _hr606
      and "合意済みの範囲については、残りの候補を聞いても、要件と作る範囲と、今回作る・改訂する項目の振る舞い・制約・前提が変わらない" in _hr606
      and "候補が残っていても、この目安を満たせば聞き終える" in _hr606
      and "難しい判断は1つずつ聞く" in _hr606
      and "関連する単純な事実確認は、2〜3点までまとめて聞いてよい" in _hr606
      and "互いの答えで聞く内容が変わらず、答えても範囲が変わらない" in _hr606
      and "1点でも難しい判断が混ざる場合は、その判断を分けて1つずつ聞く" in _hr606
      and "「おまかせ」でも進められることに加え、未定にした場合に何が保留になるかを添える" in _hr606
      and "決まるまで作れない項目や判断と、その間でも進められる範囲と、決める契機を示す" in _hr606
      and "未定の事項には、決まるまで保留になるもの（作れない項目や判断）と、その間でも進められる範囲と、決める契機を添える" in _hr606
      and "下記は候補の観点であり、中心3点の回答から必要なものだけを選んで聞く" in _hr606
      and "最初は中心3点、すなわち「誰が使う」「何を解決する」「今回どこまで作る（やらないことを含む）」を中心に聞き、その回答から必要な質問だけを選ぶ" in _sec2_606
      and "関係のない観点は、`references/hearing.md` の省く基準に当てはまれば聞かない" in _sec2_606
      and "未定の事項に依存する質問は保留として記録され、合意済みの範囲については残りを聞いても要件と範囲と項目の振る舞い・制約・前提が変わらず" in _sec2_606
      and "候補が残っていても聞き終える" in _sec2_606
      and "未定にした場合に何が保留になるか（決まるまで作れない項目や判断と、その間でも進められる範囲と、決める契機）を添える" in _sec2_606
      and "難しい判断は1つずつ聞き、関連する単純な事実確認は2〜3点までまとめて聞いてよい" in _sec2_606
      and "未決定・不足（未定の事項は保留になるものを添える）" in _sec2_606
      and "一度に聞くのは1つだけとする" not in _as606)


# 268. Issue #607: spec authoring gets the same short resume
# guidance as implementation. The existing hearing work memo is
# given a concrete home and a four-point header (completed scope,
# why it is stopped, next answer/work needed, links to target
# documents and records), updated at every waiting point
# (hearing, direction, final approval, open questions, change
# proposal, policy candidates) and on interruption/completion.
# Returning to the user while waiting carries a one-line resume
# phrase, and resuming re-reads the memo, cross-checks the canon,
# and never re-asks what was decided, confirmed, or left to AI.
_hr607 = (SKILLS / "tora-author/references/hearing.md").read_text(
    encoding="utf-8")
_as607 = (SKILLS / "tora-author/SKILL.md").read_text(encoding="utf-8")
_hb607 = (SKILLS / "tora-router/references/handback-guide.md").read_text(
    encoding="utf-8")
_rr607 = (SKILLS / "tora-router/references/routing-rules.md").read_text(
    encoding="utf-8")
_rq607 = (SKILLS
          / "tora-author/references/resolve-open-questions.md").read_text(
              encoding="utf-8")
_ap607 = (SKILLS / "tora-author/templates/author-spec.prompt.md").read_text(
    encoding="utf-8")
_rt607 = (SKILLS / "tora-router/SKILL.md").read_text(encoding="utf-8")
_cp607 = (SKILLS / "tora-router/references/change-proposal.md").read_text(
    encoding="utf-8")
_pa607 = (SKILLS / "tora-author/references/policy-application.md").read_text(
    encoding="utf-8")
_dg607 = (SKILLS / "tora-router/references/delegation-guide.md").read_text(
    encoding="utf-8")
check("607 work memo has a concrete home and four points",
      "## 作業メモと中断・再開" in _hr607
      and "新しい進捗管理機構や状態ファイルは作らず、この既存の作業メモに再開に必要なことを残す" in _hr607
      and "置き場所は `specs/yaml/_plans/<YYYY-MM-DD>-<作業名>-hearing.md` とし、1つの作業に1つ置く" in _hr607
      and "同じ作業の再開では同じメモを更新し、別の作業では作業名を分ける" in _hr607
      and "既にあるメモが別の作業のものである場合は、上書きしない" in _hr607
      and "最初に回答待ちや中断で止まる時点で、同じ置き場所に同じ形で作業メモを作る" in _hr607
      and "回答待ちを一度も挟まずに完了した作業では、新たに作業メモを作らなくてよい" in _hr607
      and "- 完了した範囲:" in _hr607
      and "ヒアリング結果の確認済みか、要件の方向性確認済みか" in _hr607
      and "- 今止まっている理由:" in _hr607
      and "「方向性確認待ち」「最終承認待ち」「未決事項の判断待ち」" in _hr607
      and "確認済みの段階を、待ちとして書かない" in _hr607
      and "- 次に必要な回答・作業:" in _hr607
      and "- 対象文書と記録へのリンク:" in _hr607
      and "確認ダイジェスト（`specs/html/index.html#_digest`）" in _hr607
      and "変更提案・原典の対応表・実装計画がある場合は、それらへのリンクも示す" in _hr607
      and "対象プロジェクト内に置く" not in _hr607
      and "対象プロジェクト内に残す" not in _hr607)
check("607 memo is updated at waiting points and on completion",
      "4点は、ヒアリング結果を提示するとき、方向性確認・最終承認・未決事項の判断など回答待ちで止まるとき、中断するときに更新する" in _hr607
      and "回答を受けて進めた場合は、次に止まる時点か完了した時点で4点を最新に更新する" in _hr607
      and "作業が完了した場合は、完了した範囲に最終承認まで済んだことを書き" in _hr607
      and "作業メモは完了後も削除しない" in _hr607
      and "一部だけ承認された場合や、承認の保留・見送った未決事項・未回答のプロジェクト説明案など、回答や作業が残る場合は、完了とは書かず" in _hr607
      and "下記のまとめる例外では、提示で止まらずに要件まで作り、手順4の方向性確認の時点で、ヒアリング結果の要点を含めて作業メモに残し" in _as607
      and "4点の更新で、メモ本文のヒアリング結果" in _hr607
      and "項目の状態や未決事項と食い違う場合は正本を正とし、メモを直してから進める" in _hr607
      and "「ヒアリング結果の確認待ち」の状態で更新してから、短い再開案内を添えて確認を求める" in _as607
      and "作業メモの4点を「方向性確認待ち」の状態に更新し" in _as607
      and "作業メモの4点を「最終承認待ち」の状態に更新し" in _as607
      and "承認・保留・指摘への対応のいずれでも、作業メモの4点をその結果に合わせて更新する" in _as607
      and "承認依頼を省略して作業が終わる場合は、既にある作業メモの4点を完了または次の工程の状態に更新する" in _as607
      and "途中で中断する場合も、報告の前に作業メモの4点を中断時点の状態に更新し、同じ再開案内を出す" in _as607
      and "仕様作成の途中で中断する場合は、作業メモの4点も中断時点の状態に更新し、短い再開案内を出す" in _rq607
      and "作業メモ（`specs/yaml/_plans/<YYYY-MM-DD>-<作業名>-hearing.md`）の4点を「変更提案の承認待ち」の状態に更新し" in _cp607
      and "承認・却下・保留の結果が出たら、作業メモの4点をその結果に合わせて更新する" in _cp607
      and "完了した範囲に採用済み・見送り済みの候補を、次に必要な回答に次に確認する候補を残して、短い再開案内を添える" in _pa607)
check("607 resume guidance is one line and resuming does not re-ask",
      "回答待ちや中断でユーザーへ戻すときは、結果の報告に短い再開案内を1行添える" in _hr607
      and "次回は『" in _hr607 and "の続き』で再開できます" in _hr607
      and "完了して待ちが残らない場合は、再開案内は不要であり、次のアクションだけを案内する" in _hr607
      and "## 中断・回答待ちの再開案内" in _hb607
      and "報告に短い再開案内を1行添える" in _hb607
      and "再開案内では、作業メモの内容を繰り返さず" in _hb607
      and "実装の中断は実装計画ファイルが再開の正本であり、この再開案内とは分けて" in _hb607
      and "仕様作成が回答待ちや中断で止まった場合は、作業メモを更新したうえで、短い再開案内も添える" in _rt607
      and "再開するときは、まず該当する作業メモを読み直し、対象項目の状態と未決事項とリンク先の記録で、メモの4点が今も合っているかを照合してから始める" in _hr607
      and "決定済みのこと、確認済みの範囲、「おまかせ」で決めたことは、聞き直さない" in _hr607
      and "聞くのは、次に必要な回答として残っているものと、未決定の事項と、前提が変わった点だけにする" in _hr607
      and "ユーザーが再開時に決定を変えた場合は、新しい決定として扱い" in _hr607
      and "該当する作業メモが特定できない場合は、`specs/yaml/_plans/*-hearing.md` の候補を見出しの呼び名で示して、どれの続きかを1つだけ聞く" in _hr607
      and "作業メモが無い場合は、内容を推測で補わず、正本の項目と記録から現在地を確認し、足りない点だけを聞く" in _hr607
      and "新規のヒアリングから始めず、まず該当する作業メモ" in _as607
      and "作業メモの「次に必要な回答・作業」から進める" in _as607
      and "決まって反映済みの事項と、決定済みで反映待ちの事項を聞き直さない" in _rq607
      and "再開時は、採用・見送りが決まった候補を聞き直さない" in _pa607)
check("607 routing and prompt summary carry the resume path",
      "| 仕様作成の続きをしたい、「○○仕様の続き」で再開したい | tora-author（作業メモを読み直して再開） |" in _rr607
      and "仕様作成の再開では、新規のヒアリングから始めず、作業メモ" in _rr607
      and "決定済みのこと、確認済みの範囲、「おまかせ」で決めたことは聞き直さない" in _rr607
      and "該当する作業メモが特定できない場合は、候補を見出しの呼び名で示して、どれの続きかを1つだけ聞く（回答待ちや未完了の作業を優先する）" in _rr607
      and "仕様作成の途中経過を聞かれた場合は、作業メモの4点と対象項目の状態・未決事項を照合し" in _rr607
      and "照会だけでは作業メモも正本も書き換えない" in _rr607
      and "仕様作成の再開では、該当する作業メモのパスも渡す" in _rr607
      and "仕様作成の続き・再開では、まず作業メモ" in _ap607
      and "決定済みのこと、確認済みの範囲、「おまかせ」で決めたことは聞き直さない" in _ap607
      and "作業メモの冒頭に4点（完了した範囲／今止まっている理由／次に必要な回答・作業／対象文書と記録へのリンク）を最新の状態で残し、短い再開案内" in _ap607
      and "回答待ちや未完了の作業が残る場合は、作業メモのパスと、短い再開案内" in _as607
      and "仕様作成を委ねる場合は、作業メモのパスも渡し、回答待ちや中断で止まった場合は、メインが作業メモの4点を更新して" in _dg607)


# 607 follow-up from the independent review: multiple answers in
# one confirmation keep their answered/unanswered split, the memo
# records the presented version and gist so a changed target is
# re-presented only where it changed, open-question resolution
# resumes with its chosen mode and decided-but-unreflected items,
# policy/proposal end paths close the memo, and status queries
# use the record matching the thing asked about.
check("607 multiple answers and presented version are kept",
      "作業メモの見出しには、再開案内に使う呼び名" in _hr607
      and "提示した時点の項目の版（version）と更新日と、提示した内容の要旨" in _hr607
      and "同じ確認で複数の回答を求めた場合" in _hr607
      and "回答済みと未回答の内訳を残し、未回答のものをすべて次に必要な回答に残す" in _hr607
      and "確認・承認の対象が提示した時点から意味や範囲の面で変わっている場合は、変わった箇所だけを再提示し" in _hr607
      and "最終承認への回答は、提示した版と要旨に照合してから適用し" in _hr607
      and "候補は、回答待ちや未完了の作業を優先し、完了した作業のメモは候補から外す" in _hr607
      and "ユーザーが旧配置など別の場所のメモを指定した場合は、その記録を読んでから、不足分だけを確認する" in _hr607
      and "作業メモには、要件の範囲とプロジェクト説明の修正案への回答を分けて残し、提示した要件の版と要旨と、修正案への参照も残す" in _as607
      and "一方だけ回答があった場合は、回答済みと未回答の内訳を更新し、未回答の分だけを次に必要な回答に残す" in _as607
      and "作業メモには、承認対象の項目ごとの版と、提示した内容の要旨（変わる振る舞い）と、提示した「承認後に進む作業」を残す" in _as607)
check("607 open-question, policy and proposal ends close the memo",
      "仕様作成の途中の場合は、選んだ進め方と対象範囲を作業メモに残す。その回の再開では進め方を選び直さず、新しい回では改めて選ぶ" in _rq607
      and "作業メモには、その回の対象範囲と進め方と、決定済みで反映待ちの事項と、待っている変更提案と、今回見送った事項とその再検討する機会を残す" in _rq607
      and "再開時は、手順1の集め直しの前に作業メモを読み" in _rq607
      and "反映待ちの事項は、元の質問を再提示せず、待っている変更提案の状態を照合して進める" in _rq607
      and "この確認の回答待ちや中断で止まるときも、作業メモの4点を更新し、次に必要な回答にこの確認を残して" in _pa607
      and "作業メモがある場合は、4点を完了または残件の状態に更新する" in _pa607
      and "作業メモがある場合は、4点を完了または次の工程の状態に更新する。反映後の最終承認が残る場合は、完了とは書かず、最終承認待ちとして" in _cp607)
check("607 status queries use the matching record",
      "照会の対象に合う記録を優先する。仕様作成の途中経過を聞かれた場合は" in _rr607
      and "実装の途中経過を聞かれた場合は、実装計画の状態で完了した範囲を返して照会を閉じる" in _rr607
      and "照会の対象が仕様か実装か曖昧な場合だけ、どちらかを確認する" in _rr607
      and "再開の詳細は、tora-author の `references/hearing.md` の「作業メモと中断・再開」に従う" in _rr607
      and "照会の対象に合う記録（仕様作成は作業メモと正本、実装は計画の状態）だけで答える" in _rt607
      and "詳細は tora-author スキルの `references/hearing.md` の「作業メモと中断・再開」に従う" in _ap607
      and "作業メモが無い場合は推測で補わず、正本から現在地を確認して足りない点だけを聞く" in _ap607)


# 607 second follow-up: a direct approval reply in a new session
# is checked against the presented version in the memo (including
# the presented follow-up work), open-question items deferred in
# this round stay out of the same round's resume and pending
# proposals branch on their status, introduction resumes from
# the first source-choice question, and the router prompt uses
# the same status-query rule as the routing table.
_cf607 = (SKILLS / "tora-router/references/change-flows.md").read_text(
    encoding="utf-8")
_if607 = (SKILLS / "tora-router/references/introduction-flow.md").read_text(
    encoding="utf-8")
_rp607 = (SKILLS / "tora-router/templates/tora-router.prompt.md").read_text(
    encoding="utf-8")
check("607 direct approval is checked against the memo",
      "提示した内容の要旨（変わる振る舞い）と、提示した「承認後に進む作業」を残す" in _as607
      and "提示した差分の要旨と「承認後に進む作業」も残して" in _cp607
      and "作業メモの提示した版・要旨と照合してから進める" in _rr607
      and "既存の承認依頼への返答として承認する場合は、記録の前に該当する作業メモを読み、提示した版・要旨と現在の対象を照合する" in _cf607
      and "提示した「承認後に進む作業」は作業メモの記録で復元し、提示していない作業は承認に含めない" in _cf607)
check("607 deferred questions and proposal status branch on resume",
      "今回見送った事項とその再検討する機会を残す" in _rq607
      and "仕様作成の途中の場合は、見送った事項と次に扱う機会を作業メモにも残す" in _rq607
      and "今回見送った事項は、同じ回の再開では再提示せず、再検討する機会に扱う" in _rq607
      and "保留（proposed）なら提案の承認待ちへ戻り、承認済み（approved）なら反映へ進み、却下（rejected）ならその決定は終了として扱い" in _rq607)
check("607 introduction and router prompt resume the same way",
      "対応表がまだ無い時点でも、作業メモ（`specs/yaml/_plans/<YYYY-MM-DD>-<作業名>-hearing.md`）の4点を更新し" in _if607 and "対象文書と記録へのリンクに原典候補（文書とコード）を示して、短い再開案内を添える" in _if607
      and "対応表を作った後は、そのリンクも作業メモに示す" in _if607
      and "照会の対象に合う記録だけで答える。仕様作成なら該当の作業メモと正本、実装なら計画の状態を読み取り専用で参照する" in _rp607
      and "検証と計画の状態確認だけで答える" not in _rp607
      and "照会の対象に合う記録の確認（仕様作成は作業メモと正本、実装は計画の状態。変更なし）" in _rr607
      and "同じ領域で並行する未完了の作業がある場合は、呼び名で見分けられるようにする" in _hr607
      and "候補には、呼び名に加えて対象項目やメモのパスも添え" in _hr607)


# 607 third follow-up: approval replies are dispatched by the
# kind of approval waiting in the memo (final, change proposal,
# policy candidate) and checked against the presented content in
# each flow, introduction resumes from the stopped-reason wording
# before a source map exists, router-side final approval updates
# the memo, and applied proposals close out open questions.
check("607 approval replies dispatch by waiting kind",
      "作業メモで待っていた承認の種類に応じた流れ（最終承認はレビュー・承認、変更提案は変更提案の承認、方針候補は方針適用の確認" in _rr607
      and "承認の返答では、作業メモで待っていた承認の種類を特定してから進める" in _rr607
      and "項目の最終承認として一律に扱わない" in _rr607
      and "別セッションからの直接の返答で承認する場合は、記録の前に作業メモを読み、提案ファイルの差分と、提示した差分の要旨と「承認後に進む作業」を照合する" in _cp607
      and "別セッションからの直接の返答で候補を承認する場合は、項目を追加する前に作業メモを読み、提示した候補の内容と「承認後に進む作業」を照合する" in _pa607
      and "候補がまだ項目として作られていない場合も、提示内容と照合してから追加する" in _pa607)
check("607 introduction resumes before the source map exists",
      "今止まっている理由に「原典導入・原典の選択待ち」のように原典導入の段階を残し" in _if607
      and "対応表ができる前でも、今止まっている理由や次に必要な回答・作業に「原典導入」とあれば、原典導入の手順へ戻る" in _rr607
      and "対応表ができる前でも、今止まっている理由や次に必要な回答・作業に「原典導入」とあれば、原典導入の手順へ戻る" in _ap607)
check("607 router approval updates the memo and applied closes questions",
      "作業メモがある場合は、4点を承認の結果に合わせて更新する" in _cf607 and "残件が無ければ完了または次の工程を記録する" in _cf607
      and "反映済み（applied）なら、正本と決定記録で反映済みと確認して残りの事項へ進み、元の質問を再提示も再反映もしない" in _rq607)


# 607 fourth follow-up, as resume scenarios: a reflected proposal
# link with final approval waiting resumes at final approval, a
# policy candidate waiting for an answer keeps its presented
# content in the memo, full approval with an unanswered project
# description keeps that remnant, and a brand-new review/approval
# request uses the normal entry while replies check the memo.
check("607 scenario reflected proposal link resumes at final approval",
      "再開先の工程は、今止まっている理由と次に必要な回答・作業で決める。対象文書と記録へのリンクは、その工程の照合に使い、過去の工程のリンク（反映済みの変更提案など）が残っていることだけで、その手順へ戻らない" in _hr607
      and "たとえば、反映済みの変更提案へのリンクが残っていても最終承認待ちであれば、変更提案の手順ではなく最終承認へ進む" in _rr607
      and "再開先の工程は、今止まっている理由と次に必要な回答・作業で決め、リンクはその工程の照合に使う" in _ap607)
check("607 scenario policy candidate and approval remnants are kept",
      "回答待ちの候補については、候補の本文または復元できる記録と、適用範囲と、提示した「承認後に進む作業」を作業メモに残す" in _pa607
      and "承認の結果で作業メモを更新するときは、承認に関する残件だけを更新し、承認対象外の残件（未回答のプロジェクト説明案や見送った未決事項など）は消さない" in _hr607
      and "全件承認された場合も、承認対象外の残件（未回答のプロジェクト説明案や見送った未決事項など）が残っていれば完了とは書かず" in _cf607
      and "承認対象外の残件（未回答のプロジェクト説明案や見送った未決事項など）は、承認の結果で消さず、完了の判定に含める" in _as607)
check("607 scenario new approval request uses the normal entry",
      "| レビューして、承認できる状態にしたい（新たにレビュー・承認を始める） | レビュー・承認の流れ" in _rr607
      and "| 提示済みの承認依頼に回答する、承認したい | 作業メモで待っていた承認の種類に応じた流れ" in _rr607
      and "作業メモが無い提示済みの依頼（旧版で提示したものなど）は、提示記録から対象と範囲と「承認後に進む作業」を復元し、不明な点だけを確認する" in _cf607
      and "新たにレビュー・承認を始める依頼では、この照合は不要であり、通常のレビュー・承認の流れで進める" in _cf607)

# 608: validation/build/author reports lead with what can be done
# (artifact states, approvable vs held counts, decisions needed),
# then split details into AI-fix / user-decision / display notes,
# and RESULT: OK is distinguished from approval/implementation.
_hb608 = (SKILLS / "tora-router/references/handback-guide.md").read_text(encoding="utf-8")
_vs608 = (SKILLS / "tora-validate/SKILL.md").read_text(encoding="utf-8")
_bs608 = (SKILLS / "tora-build/SKILL.md").read_text(encoding="utf-8")
_as608 = (SKILLS / "tora-author/SKILL.md").read_text(encoding="utf-8")
_rs608 = (SKILLS / "tora-router/SKILL.md").read_text(encoding="utf-8")
_vp608 = (SKILLS / "tora-validate/templates/validate-spec.prompt.md").read_text(encoding="utf-8")
_bp608 = (SKILLS / "tora-build/templates/build-spec.prompt.md").read_text(encoding="utf-8")
_ap608 = (SKILLS / "tora-author/templates/author-spec.prompt.md").read_text(encoding="utf-8")
_rp608 = (SKILLS / "tora-router/templates/tora-router.prompt.md").read_text(encoding="utf-8")
check("608 report headline order is defined in handback guide",
      "## 検証・生成報告の冒頭と詳細の区分" in _hb608
      and "エラーや警告の件数やサマリ行の列挙から始めない" in _hb608
      and "文書生成は完了。承認を依頼できるのは8件、未決事項があるため保留するのは2件。今回必要な判断は保存期間の1点です" in _hb608
      and "無い場合は「今回必要な判断はありません」と伝える" in _hb608
      and "すでに承認済みの項目と今回の対象外の項目は、承認を依頼できる件数にも保留件数にも数えず" in _hb608
      and "独立レビューがまだの場合と、レビューの実施状況が分からない場合は、承認できる状態とは言わず、レビュー後に承認を依頼できる候補として件数を示す" in _hb608)
check("608 approvable count definition is pinned verbatim",
      "承認を依頼できる件数は、今回の対象のうち、検証エラーが無く、未解決の確認事項（open_questions）が空で、必須のレビュー指摘が残っておらず、状態が下書き（draft）またはレビュー中（review）の項目数とする" in _hb608)
check("608 counting covers proposal overflow hash mismatch deprecated emergency",
      "変更提案の内容や範囲を超えて変わった項目は、状態が下書き（draft）またはレビュー中（review）でも承認を依頼できる件数に入れず、保留に入れる" in _hb608
      and "提案承認が最終承認を兼ねる承認済み項目を提案の範囲どおりに反映した場合は、再承認が不要であるため、どちらの件数にも数えない" in _hb608
      and "提案の範囲どおりに反映して記録待ちのものは、再承認は不要であり、どちらの件数にも数えず「記録し直し待ち」として分けて示す" in _hb608
      and "緊急修正の追いつかせで事後承認が要るものは、下記の緊急修正の数え方で数える" in _hb608
      and "提案の範囲を超えているものと経緯が分からないものは、保留に入れる（理由は、再承認・変更提案の更新待ち、または変更の経緯の確認待ちであること）" in _hb608
      and "廃止済み（deprecated）の項目は承認の対象ではないため、承認を依頼できる件数にも保留件数にも数えず、今回の対象に含まれる場合は分けて示す" in _hb608
      and "緊急修正で事後承認が要る項目は、状態の条件だけを例外とし、状態が承認済み（approved）でも数える対象に含める" in _hb608
      and "検証エラーが無く、未解決の確認事項（open_questions）が空で、必須のレビュー指摘が残っていない場合だけ承認を依頼できる件数に入れ、満たさない場合は理由を添えて保留に入れる" in _hb608)
check("608 unconfirmed prerequisites are shown as candidates not approvable",
      "前提が未確認・未完了の項目は、現在承認を依頼できる件数に入れず、「候補」として分けて示す" in _hb608
      and "独立レビューをユーザーの明示の指示で省略した場合は、候補とはせず、省略した旨と理由を添えて数える" in _hb608
      and "生成前検証を省略した場合（`--no-validate` など）は、検証エラーが無いことが未確認であるため承認可否は未判定とし、他の条件を満たす項目は「検証後に承認を依頼できる候補」として示し、「承認を依頼できるのはN件」と言い切らない" in _hb608
      and "生成が失敗・未生成・スキップのままの場合は、生成物が最新でない段階では承認依頼へ進めないため、他の条件を満たす項目は「生成が直れば承認を依頼できる候補」として示し、保留の理由に生成失敗・未生成・スキップであることを添える" in _hb608
      and "承認依頼は終了チェックがOKになった後に行い、生成を後回しにした場合も承認依頼の前に生成する順序と、候補の表示を一致させる" in _hb608
      and "生成前検証は未実施のため承認可否は未判定です。検証後に承認を依頼できる候補は8件" in _hb608
      and "承認可否は未判定として、他の条件を満たす項目は「検証後に承認を依頼できる候補」として示す" in _bs608
      and "生成が失敗・未生成・スキップのままの場合は、現在承認を依頼できる件数と言い切らず、他の条件を満たす項目は「生成が直れば承認を依頼できる候補」として分け" in _bs608
      and "生成が失敗・未生成・スキップのままの報告では現在承認を依頼できる件数と言い切らず、他の条件を満たす項目は「生成が直れば承認を依頼できる候補」として分ける" in _as608
      and "単独実行で独立レビューの実施状況が分からない場合は、承認できる状態とは言わず、レビュー後に承認を依頼できる候補として件数を示す" in _vs608)
check("608 counting details and post-approval headline are pinned",
      "判断の件数は論点単位で数え、同じ未決事項が複数の項目に記録されている場合は1件とする" in _hb608
      and "理由別の件数の合計が保留件数を超えることがある旨を添える" in _hb608
      and "対象の総数を示す場合は、承認済み・廃止済み（deprecated）などの対象外の内訳を分けて示し" in _hb608
      and "承認が済んだ後の報告では、承認を依頼できる件数と保留件数が0件でもそれだけを並べず、承認済みで実装へ進める件数を冒頭に示す" in _hb608
      and "段階ごとの件数は合計せず、最終段階の件数を使う" in _rs608
      and "表示上の注意（display）でも、意味を変えずにAI側で直せるものは「AIが修正するもの」に入れ、「表示上の注意」には直せないものと今回直さないものの残件だけを残す" in _hb608
      and "「ユーザー判断が必要なもの」には、冒頭の承認自体と重複させず、承認以外の判断を並べる" in _hb608
      and "承認には、検証エラーが無いことと、未解決の確認事項が空であることと、必須のレビュー指摘が残っていないことと、独立レビュー（ユーザーの明示の指示で省略した場合を除く）と、ユーザーの承認が、それぞれ別に要る" in _hb608)
check("608 details split by who acts next and stay complete",
      "- AIが修正するもの:" in _hb608 and "- ユーザー判断が必要なもの:" in _hb608
      and "- 表示上の注意:" in _hb608
      and "区分は、警告の種類だけで決めず、次に動くのが誰かで決める" in _hb608
      and "同じ件を重複して列挙しない" in _hb608
      and "エラーと警告の全件は詳細として省略せずに残し、冒頭の件数で詳細を置き換えない" in _hb608)
check("608 RESULT OK is distinguished from approval and implementation",
      "`RESULT: OK` は、エラーが0件で機械検証に通ったことだけを意味し、警告が残っていても出る" in _hb608
      and "承認済みであること、承認を依頼できること、実装へ進めることを意味しない" in _hb608
      and "生成前検証を省略した場合は、冒頭に「生成前検証は未実施」と明記し、検証に通ったとは言わない" in _hb608
      and "`RESULT: OK` はエラーが0件で機械検証に通ったことだけを意味し、警告が残っていても出る。承認済み・承認を依頼できる・実装へ進めることとは区別して説明する" in _vs608)
check("608 failure states are shown per artifact first",
      "検証ゲートで止まった場合は、Markdownも閲覧用HTMLも未生成であり、前回の生成物が残っていても、正本が変わっていれば最新ではなく、変わったか確認できない場合は最新とは限らない" in _hb608
      and "「Markdownは更新済み、HTMLは生成失敗」と示し、前回のHTMLが残っていても最新ではない" in _hb608
      and "`POST-BUILD CHECK: NG` の場合は、新しいMarkdownは反映されず前回の生成物がそのまま残っており、閲覧用HTMLも再生成されていないことを示し、生成物の確認や実装を案内しない" in _hb608
      and "生成をスキップした成果物（`--no-html` やツールが無い場合の閲覧用HTMLなど）は、理由とともにスキップと示し、前回分が残っていても、正本が変わっていれば最新ではなく、変わったか確認できない場合は最新とは限らない" in _hb608
      and "検証エラーがある間は、エラーと無関係だと確認できた項目だけを数え、帰属がはっきりしない項目は保留に入れる" in _hb608
      and "HTML生成で失敗した場合は「Markdownは更新済み、HTMLは生成失敗」であることを、冒頭で示す" in _bs608)
check("608 validate build author router and prompts carry the headline",
      "冒頭で、検証の結果として何ができるか（承認を依頼できる件数と保留件数）と、今回必要な判断を先に伝える" in _vs608
      and "詳細は「AIが修正するもの」「ユーザー判断が必要なもの」「表示上の注意」に分け" in _vs608
      and "冒頭で、成果物ごとの状態（Markdown・閲覧用HTML・目次と _project が、更新済み・未生成・生成失敗・スキップのどれか）と、承認を依頼できる件数と保留件数（理由付き）と、今回必要な判断を先に伝える" in _bs608
      and "冒頭で、何ができたか（成果物ごとの状態を含む）と、承認を依頼できる件数と保留件数（理由付き）と、今回必要な判断を先に伝える" in _as608
      and "件数やサマリ行から始めず、`references/handback-guide.md` の「検証・生成報告の冒頭と詳細の区分」の冒頭" in _rs608
      and "報告は件数から始めず、冒頭で、承認を依頼できる件数と保留件数（理由付き）と、今回必要な判断を先に伝える" in _vp608
      and "成果物ごとの状態（Markdown・閲覧用HTML・目次と _project が更新済み・未生成・生成失敗・スキップのどれか）" in _bp608
      and "検証未実施・生成未完了の場合は承認を依頼できる件数と言い切らず、候補として分ける" in _bp608
      and "報告はリンク・レビュー・走査結果・サマリ行の列挙から始めず、冒頭で" in _ap608
      and "検証・生成の結果は件数やサマリ行から始めず、冒頭で成果物ごとの状態と、承認を依頼できる件数と保留件数（理由付き）と、今回必要な判断を先に伝え" in _rp608)

# 269. Issue #609: initial-setup questions use symmetric options
# in the user's words. Screen presence and folder separation are
# judged separately (a screen-bearing monolith may still merge
# folders without losing SCR), starter-policy recommendation
# follows consistency with existing rules instead of "take all",
# and terms are Japanese-first with the original as a supplement.
_pi609 = (SKILLS / "tora-project-init/SKILL.md").read_text(
    encoding="utf-8")
check("609 screen presence and folder separation are separate",
      "「画面の有無」と「仕様フォルダを分けるか」は、別の判断として分けて聞く" in _pi609
      and "画面を持つ一体型のアプリでも、フォルダをまとめる構成は選べる" in _pi609
      and "A. 分ける:" in _pi609 and "B. まとめる:" in _pi609
      and "分けない設定にしておきますか" not in _pi609
      and "画面がある場合は、フォルダをまとめる構成でも profile: web の既定のままにし、SCR を skip にしない" in _pi609
      and "画面が無い場合だけ profile を generic にし" in _pi609)
check("609 starter recommendation follows existing rules",
      "推奨は、既存のルールとの一致を見て出す" in _pi609
      and "一致するものは入れることをすすめ、食い違うもの" in _pi609
      and "既存ルールが無い場合は、全部を一括ですすめず" in _pi609
      and "迷う場合は全部がおすすめ" not in _pi609)
check("609 terms are Japanese-first",
      "用語は日本語を先にし、元の用語は補足に回す" in _pi609
      and "業務分類（ドメイン）" in _pi609
      and "仕様と実装の対応確認（意味的チェック）" in _pi609
      and "利用者が7スキルの名前を覚えなくても進められる" in _pi609
      and "FE/BE" not in _pi609
      and "入れることをおすすめとして聞く" not in _pi609
      and "判断材料が無くおまかせの場合は" in _pi609
      and "画面が無い場合は frontend 区分を残さず" in _pi609)

# 270. Issue #610: direction confirmation uses one surface and
# the overview poster is optional. Confirmation may use the
# viewing-HTML item page provided the latest generated content
# is readable (regenerated after the last change); generated
# Markdown is the alternative/distribution form. The poster is
# limited to new projects and large changes where sharing the
# overall picture is needed, not small feature additions.
_as610 = (SKILLS / "tora-author/SKILL.md").read_text(encoding="utf-8")
_hb610 = (SKILLS / "tora-router/references/handback-guide.md").read_text(
    encoding="utf-8")
_cf610 = (SKILLS / "tora-router/references/change-flows.md").read_text(
    encoding="utf-8")
check("610 direction confirmation may use HTML when latest",
      "確認は、最新の生成内容を読めることを条件に、閲覧HTMLの該当項目でも生成された Markdown でも行える" in _as610
      and "生成が失敗・未生成・古いままの面は案内せず、再生成してから案内する" in _as610
      and "生成された Markdown は代替・配布用としてあわせて示す" in _as610
      and "最新の生成内容を読めることを条件に、閲覧HTMLの要件項目を基本として案内し" in _hb610
      and _cf610.count("最新の生成内容を読めることを条件に閲覧HTMLの要件項目を基本として案内し") == 2)
check("610 poster is limited to overall-picture sharing",
      "プロジェクト概要ポスター（SVG の 1 枚絵）は、全体像の共有が必要な場合に限って作り" in _as610
      and "小さい機能追加では、新規作成も既存ポスターの更新も必須とせず" in _as610
      and "全体像の共有が必要な新規案件では" in _cf610
      and "全体像が変わる大きな変更の場合に限って" in _cf610
      and "小さい機能追加では更新も新規作成も必須としない" in _cf610
      and _cf610.count("生成された Markdown は代替・配布用") == 2
      and "生成された Markdown は代替・配布用としてあわせて示す" in _hb610
      and "ポスター案がある場合はその採用も揃えて反映し" in _as610)

# 271. Issue #618: reverse generation from an existing document
# confirms REQ granularity before creating items. The candidate
# list (title, source section, granularity reason) is presented
# after the target area is decided; the granularity tests and
# anti-patterns live in writing-requirement.md, heading structure
# is only an auxiliary yardstick, and the sample (REQ 2 / SPEC 3)
# is the reference example. REQ count itself is not fixed.
_if618 = (SKILLS / "tora-router/references/introduction-flow.md").read_text(
    encoding="utf-8")
_wr618 = (SKILLS / "tora-author/references/writing-requirement.md").read_text(
    encoding="utf-8")
_as618 = (SKILLS / "tora-author/SKILL.md").read_text(encoding="utf-8")
check("618 candidate list confirmed before creating REQ items",
      "項目を起こし始める前に、要件（REQ）の候補一覧をユーザーへ提示し、粒度の確認を得る" in _if618
      and "候補ごとの仮タイトルと、根拠になる原典の章・節" in _if618
      and "なぜその粒度にしたか" in _if618
      and "この確認は承認ではなく、粒度の確認である" in _if618
      and "確認が取れるまで、要件の項目は作らない" in _if618
      and "対象領域が決まったら、項目を起こし始める前に" in _if618
      and "粒度の判定は、tora-author の `references/writing-requirement.md` の「要件の粒度」に従う" in _if618
      and "確認を1回にまとめてよい" in _if618
      and "提示した候補一覧そのものを作業メモ" in _if618
      and "要件の項目を作る前に、同文書の手順で要件（REQ）の候補一覧を提示し、粒度の確認を得る" in _as618)
check("618 granularity tests and anti-patterns are stated",
      "独立に「やる／やらない」を決められるか" in _wr618
      and "優先度を他の要件と比べて付けられるか" in _wr618
      and "理由（なぜ必要か）が1文で言えるか" in _wr618
      and "機能仕様（SPEC）を3〜5個程度束ねる大きさか" in _wr618
      and "粗すぎる例は、システム全体を1つの要件にすることである" in _wr618
      and "細かすぎる例は、機能ごとに要件を作り、機能仕様と同じ粒度にすることである" in _wr618
      and "要件の数は固定しない" in _wr618)
check("618 heading structure is auxiliary and sample is yardstick",
      "章＝要件候補、節＝機能仕様候補" in _if618
      and "見出し構造だけで決めず、粒度の判定と併用する" in _if618
      and "サンプル認証システムは要件2個" in _wr618
      and "機能仕様2個と画面仕様1個で構成されている" in _wr618
      and "独立した目的であれば、束ねる機能仕様が少数でも要件として成立する" in _wr618
      and "原典導入・要件候補の粒度確認待ち" in _if618)

# 272. Issue #620: the traceability connection graph fits the
# column in the normal view on PC and phone alike. Its SVG carries
# no inline min-width floor (that floor kept it at 900px, wider
# than the column with the menu open and wider than any phone, so
# the right side was always cut off); width:100% shrinks it to
# fit, and only the enlarged phone view restores a readable width
# through the expanded CSS and --graph-w. Hiding the menu also
# widens the column, as the reader expects.
_h620 = (BLD / "build_html.py").read_text(encoding="utf-8")
check("620 graph svg has no inline min-width floor",
      'style="width:100%;height:auto;--graph-w:${W}px"' in _h620
      and "min-width:${Math.min(W, 900)}px" not in _h620)
check("620 enlarged graph keeps a readable width",
      ".figure-block.expanded #graph svg{min-width:max(900px, var(--graph-w, 900px)) !important}" in _h620
      and ".figure-block.expanded #graph svg { min-width:0 !important; }" in _h620)
# The enlarge control for the graph is not phone-only: above
# 760px a narrow window with the menu open shrinks the graph
# just as much, and it needs the same way back to readable.
check("620 graph enlarge control works above phone width",
      ".figure-block:has(#graph) .diagram-zoom { display:block; }" in _h620
      and ".figure-block.expanded #graph svg { min-width:max(900px, var(--graph-w, 900px)) !important; }" in _h620)
check("620 hiding the menu widens the column",
      ".layout:has(nav.closed) main { margin:0 auto; max-width:1200px; }" in _h620
      and "main { flex:1; min-width:0; padding:24px 28px 60px; max-width:920px; }" in _h620)

# 273. Issue #622: a type decided against (skip) in the
# applicability policy may still become necessary mid-work (DEC
# after open-question resolution is the typical case). Creating
# such an item must flip the policy to apply with the history in
# reason -- even for a one-off exception -- and checkup lists
# skip types that nevertheless have items as a contradiction
# instead of hiding them. Deprecated items alone do not count.
_as622 = (SKILLS / "tora-author/SKILL.md").read_text(encoding="utf-8")
_ro622 = (SKILLS / "tora-author/references/resolve-open-questions.md").read_text(encoding="utf-8")
_qr622 = (SKILLS / "tora-author/references/quality-review.md").read_text(encoding="utf-8")
check("622 skip type creation flips applicability to apply",
      "「作らない（skip）」と決まっている場合は、項目作成に合わせて適用方針を「作る（apply）」に直し、reason に経緯（当初作らないと決めた理由と、今回必要になった理由）を残す" in _as622
      and "単発の例外でも、適用方針は実態に合わせる" in _as622
      and "矛盾（「作らない」なのに項目が在る）" in _as622)
check("622 DEC creation entry points carry the flip rule",
      "DECの作成に合わせて適用方針を「作る（apply）」に直し、reason に経緯を残す（SKILL.md の手順3）" in _ro622
      and "DECの作成に合わせて適用方針を「作る（apply）」に直し、reason に経緯を残す（SKILL.md の手順3）" in _qr622
      and "追加に合わせて適用方針を「作る（apply）」に直し、reason に経緯を残す（SKILL.md の手順3）"
      in (SKILLS / "tora-author/references/policy-application.md").read_text(encoding="utf-8"))
_c622 = tmp / "applicability-skip"
shutil.copytree(EXAMPLE, _c622, ignore=shutil.ignore_patterns("__pycache__"))
_pf622 = _c622 / "specs/yaml/_project/project.yaml"
_pf622.write_text(_pf622.read_text(encoding="utf-8").replace(
    "- { type: DEC, decision: apply }",
    "- { type: DEC, decision: skip, reason: 決定は口頭で足りるため }"), encoding="utf-8")
_r622 = run(VAL / "checkup.py", _c622 / "specs")
check("622 checkup lists skip type with items as contradiction",
      _r622.returncode == 0
      and "| 決定記録 | DEC | 1 | 決定は口頭で足りるため |"
      in _r622.stdout.split("### 矛盾（「作らない」なのに項目が在る）")[1].split("### 未定の種別")[0])
_dec622 = next((_c622 / "specs/yaml/decisions").glob("DEC-*.yaml"))
_dec622.write_text(_dec622.read_text(encoding="utf-8").replace(
    "status: approved", "status: deprecated"), encoding="utf-8")
_r622 = run(VAL / "checkup.py", _c622 / "specs")
check("622 deprecated-only skip type is not a contradiction",
      _r622.returncode == 0
      and "| 決定記録 | DEC |" not in _r622.stdout.split("### 矛盾（「作らない」なのに項目が在る）")[1].split("### 未定の種別")[0])

# 274. Issue #624: specification examples (the decision table)
# are abolished. The template and guidance no longer ask for
# them, generated output has no decision table, and a leftover
# examples field on a specification draws a removal warning
# (not an error) and does not render. Requirement examples
# remain (section 169).
_tpl624 = (SKILLS / "tora-author/templates/specification.yaml").read_text(encoding="utf-8")
check("624 specification template has no examples field",
      "\nexamples:" not in _tpl624)
_c624 = tmp / "abolished-examples"
shutil.copytree(EXAMPLE, _c624, ignore=shutil.ignore_patterns("__pycache__", "html"))
_sp624 = _c624 / "specs/yaml/specifications/common/auth/SPEC-AUTH-002.yaml"
_sp624.write_text(_sp624.read_text(encoding="utf-8")
                  + "examples:\n  - { given: 失敗回数=4, when: 再度失敗, then: ロック開始 }\n",
                  encoding="utf-8")
_r624 = run(VAL / "validate.py", _c624 / "specs")
check("624 leftover specification examples warn for removal, not error",
      _r624.returncode == 0
      and "SPEC-AUTH-002: field 'examples' is abolished" in _r624.stdout
      and "not a known specification field" not in _r624.stdout,
      _r624.stdout[-400:])
_r624 = run(BLD / "build.py", _c624 / "specs", "--no-html")
_md624 = (_c624 / "specs/markdown/specifications/common/auth/SPEC-AUTH-002.md").read_text(encoding="utf-8") \
    if _r624.returncode == 0 else ""
check("624 leftover specification examples do not render",
      _r624.returncode == 0 and "判断表" not in _md624 and "ロック開始" not in _md624,
      (_r624.stdout + _r624.stderr)[-300:])
_sp624.write_text(_sp624.read_text(encoding="utf-8").replace(
    "then: ロック開始", "then: すぐに固有語彙624でロック開始, note: 旧形式"),
    encoding="utf-8")
_r624 = run(VAL / "validate.py", _c624 / "specs")
check("624 leftover examples draw only the removal warning",
      _r624.returncode == 0
      and _r624.stdout.count("field 'examples' is abolished") == 1
      and "possibly vague wording" not in _r624.stdout
      and "fall outside the table shape" not in _r624.stdout,
      _r624.stdout[-400:])
_r624 = run(BLD / "build_html.py", _c624 / "specs")
_html624 = (_c624 / "specs/html/index.html").read_text(encoding="utf-8") \
    if _r624.returncode == 0 else ""
check("624 leftover examples absent from viewing HTML and search data",
      _r624.returncode == 0 and "固有語彙624" not in _html624
      and "判断表" not in _html624,
      (_r624.stdout + _r624.stderr)[-300:])

# 275. Issue #626: an overview repeated across items of one type
# is boilerplate. The writing guidance and the test template ask
# for the target and the viewpoint, and validate warns once per
# duplicated description/summary text (never an error). The same
# text across types and deprecated items do not count.
_wt626 = (SKILLS / "tora-author/references/writing-test.md").read_text(encoding="utf-8")
check("626 test writing guidance asks for a concrete overview",
      "対象（どの仕様の何を）と確認の観点を具体的に書く" in _wt626
      and "定型文は書かない" in _wt626
      and "悪い例" in _wt626)
_tpl626 = (SKILLS / "tora-author/templates/test.yaml").read_text(encoding="utf-8")
check("626 test template asks for target and viewpoint, not boilerplate",
      "確認の観点を具体的に書く" in _tpl626
      and "定型文にしない" in _tpl626)
_c626 = tmp / "duplicate-overview"
shutil.copytree(EXAMPLE, _c626, ignore=shutil.ignore_patterns("__pycache__", "html"))
_boiler626 = "対象の仕様に対し、各手順の期待結果をすべて満たすことを確認する。"
for _name626, _old626 in (
        ("TEST-AUTH-001.yaml", "SPEC-AUTH-001 の正常系と異常系を確認する。"),
        ("TEST-AUTH-002.yaml", "SPEC-AUTH-002 のロック開始とロック中の拒否を確認する。")):
    _p626 = _c626 / "specs/yaml/tests/auth" / _name626
    _p626.write_text(_p626.read_text(encoding="utf-8").replace(_old626, _boiler626),
                     encoding="utf-8")
_r626 = run(VAL / "validate.py", _c626 / "specs")
check("626 duplicated test overview warns once, not an error",
      _r626.returncode == 0
      and _r626.stdout.count("duplicate overview text shared by 2 test items") == 1
      and "TEST-AUTH-001, TEST-AUTH-002" in _r626.stdout,
      _r626.stdout[-500:])
# The same text on a different type stays silent.
_sp626b = _c626 / "specs/yaml/specifications/common/auth/SPEC-AUTH-001.yaml"
_t626 = _sp626b.read_text(encoding="utf-8")
import re as _re626
_t626 = _re626.sub(r"(?m)^description: \|$\n(?:  .*\n)+",
                   "description: |\n  " + _boiler626 + "\n", _t626, count=1)
_sp626b.write_text(_t626, encoding="utf-8")
_r626 = run(VAL / "validate.py", _c626 / "specs")
check("626 same overview across types does not warn",
      _r626.returncode == 0
      and _r626.stdout.count("duplicate overview text") == 1
      and "shared by 2 test items" in _r626.stdout,
      _r626.stdout[-500:])
# The overview is summary when present, otherwise description
# (the list's choice): boilerplate split across the two fields
# still warns, and distinct summaries over a shared description
# do not.
_t1_626 = _c626 / "specs/yaml/tests/auth/TEST-AUTH-001.yaml"
_t2_626 = _c626 / "specs/yaml/tests/auth/TEST-AUTH-002.yaml"
_t2_626.write_text(_t2_626.read_text(encoding="utf-8")
                   + "summary: " + _boiler626 + "\n", encoding="utf-8")
_r626 = run(VAL / "validate.py", _c626 / "specs")
check("626 boilerplate split across summary and description warns",
      _r626.returncode == 0
      and _r626.stdout.count("duplicate overview text shared by 2 test items") == 1,
      _r626.stdout[-500:])
_t1_626.write_text(_t1_626.read_text(encoding="utf-8")
                   + "summary: ログインの正常系と異常系の受入確認。\n", encoding="utf-8")
_t2_626.write_text(_t2_626.read_text(encoding="utf-8").replace(
    "summary: " + _boiler626, "summary: アカウントロックの受入確認。"),
    encoding="utf-8")
_r626 = run(VAL / "validate.py", _c626 / "specs")
check("626 distinct summaries over a shared description do not warn",
      _r626.returncode == 0
      and "duplicate overview text" not in _r626.stdout,
      _r626.stdout[-500:])
# The Markdown index shows the same overview choice, so the
# shared description does not reappear there as the overview.
_r626 = run(BLD / "build.py", _c626 / "specs", "--no-html")
_idx626 = (_c626 / "specs/markdown/index.md").read_text(encoding="utf-8") \
    if _r626.returncode == 0 else ""
check("626 markdown index overview prefers summary like the warning",
      _r626.returncode == 0
      and "ログインの正常系と異常系の受入確認。" in _idx626
      and "アカウントロックの受入確認。" in _idx626
      and _idx626.count(_boiler626) == 1,  # the SPEC row only
      (_r626.stdout + _r626.stderr)[-300:])
# A pipe in the overview must not break the index table's columns.
_t1_626.write_text(_t1_626.read_text(encoding="utf-8").replace(
    "summary: ログインの正常系と異常系の受入確認。",
    "summary: 入力型は `string | number` とする受入確認。"), encoding="utf-8")
_r626 = run(BLD / "build.py", _c626 / "specs", "--no-html")
_idx626 = (_c626 / "specs/markdown/index.md").read_text(encoding="utf-8") \
    if _r626.returncode == 0 else ""
_row626 = [l for l in _idx626.splitlines() if "TEST-AUTH-001" in l]
check("626 pipe in the index overview does not break the table",
      _r626.returncode == 0 and len(_row626) == 1
      and "string ｜ number" in _row626[0]
      and _row626[0].count("|") == 5,
      (_r626.stdout + _r626.stderr)[-300:])
# A deprecated item with the same overview does not count.
_t1_626.write_text(_t1_626.read_text(encoding="utf-8").replace(
    "summary: 入力型は `string | number` とする受入確認。\n", ""), encoding="utf-8")
_t2_626.write_text(_t2_626.read_text(encoding="utf-8").replace(
    "summary: アカウントロックの受入確認。\n", "").replace(
    "status: approved", "status: deprecated"), encoding="utf-8")
_r626 = run(VAL / "validate.py", _c626 / "specs")
check("626 deprecated item with the same overview does not warn",
      "duplicate overview text" not in _r626.stdout,
      _r626.stdout[-500:])

# 276. Issue #628: feasibility that is unknown at spec time gets
# a fixed form. When the spec can be decided, the check lives in
# pending_confirmations with optional how / fallback / due; when
# the result can change the spec, it is an open question that
# stops approval. The guidance lives in feasibility-check.md and
# is reachable from the author SKILL.md.
_fc628 = (SKILLS / "tora-author/references/feasibility-check.md").read_text(encoding="utf-8")
check("628 feasibility guidance separates the two cases",
      "仕様は決められるが、実環境で確かめたい場合" in _fc628
      and "実現性次第で仕様そのものが変わる場合" in _fc628
      and "`how`: 検証方法" in _fc628
      and "`fallback`: 失敗時の扱い" in _fc628
      and "`due`: 期限" in _fc628
      and "決定記録（DEC）に残す" in _fc628)
_auth628 = (SKILLS / "tora-author/SKILL.md").read_text(encoding="utf-8")
check("628 author skill points at the feasibility guidance",
      "references/feasibility-check.md" in _auth628
      and "検証方法（how）・失敗時の扱い（fallback）・期限（due）" in _auth628)
_tpl628 = (SKILLS / "tora-author/templates/specification.yaml").read_text(encoding="utf-8")
check("628 template mentions the optional feasibility fields",
      "how（検証方法）・fallback（失敗時の扱い）・due（期限）" in _tpl628)
_c628 = tmp / "feasibility-check"
shutil.copytree(EXAMPLE, _c628, ignore=shutil.ignore_patterns("__pycache__", "html"))
_dep628 = _c628 / "specs/yaml/deployments/auth/DEP-AUTH-001.yaml"
_t628 = _dep628.read_text(encoding="utf-8").replace(
    "blocks: 本番リリースの完了判定}",
    "blocks: 本番リリースの完了判定, how: 本番相当環境で通知メールを送信して受信を確認する, "
    "fallback: 届かない場合は本番リリースを保留して再検証する, due: 2026-12-31}")
_dep628.write_text(_t628, encoding="utf-8")
_r628 = run(VAL / "validate.py", _c628 / "specs")
check("628 optional feasibility fields validate clean",
      _r628.returncode == 0 and "pending confirmation" not in _r628.stdout
      and "approved_hash" not in _r628.stdout,
      _r628.stdout[-500:])
_r628 = run(BLD / "build.py", _c628 / "specs", "--no-html")
_md628 = ""
for _f628 in (_c628 / "specs/markdown").rglob("DEP-AUTH-001.md"):
    _md628 = _f628.read_text(encoding="utf-8")
check("628 generated markdown labels the feasibility fields",
      _r628.returncode == 0
      and "| 確認すること | 担当者 | 必要な証跡 | 止めるもの | 検証方法 | 失敗時の扱い | 期限 |" in _md628,
      _md628[-500:])
_r628 = run(VAL / "checkup.py", _c628 / "specs")
check("628 checkup shows the due date of a pending confirmation",
      _r628.returncode == 0 and "（期限: 2026-12-31）" in _r628.stdout,
      _r628.stdout[-500:])
check("628 generated markdown shows the feasibility values",
      "本番相当環境で通知メールを送信して受信を確認する" in _md628
      and "届かない場合は本番リリースを保留して再検証する" in _md628
      and "2026-12-31" in _md628)
# A string due (a milestone name) is accepted and displayed.
_dep628.write_text(_t628.replace("due: 2026-12-31", "due: リリース判定まで"), encoding="utf-8")
_r628 = run(VAL / "validate.py", _c628 / "specs")
_r628b = run(VAL / "checkup.py", _c628 / "specs")
check("628 string due validates and shows in checkup",
      _r628.returncode == 0 and "pending confirmation" not in _r628.stdout
      and "（期限: リリース判定まで）" in _r628b.stdout,
      (_r628.stdout + _r628b.stdout)[-500:])
_html628 = (BLD / "build_html.py").read_text(encoding="utf-8")
check("628 html labels the feasibility fields",
      'how:"検証方法"' in _html628 and 'fallback:"失敗時の扱い"' in _html628
      and 'due:"期限"' in _html628)
# Clearing a pending confirmation after approval does not break
# the approval hash: it is operational tracking, not meaning.
_dep628.write_text(_t628.replace(
    "pending_confirmations:\n  - {what: 本番環境でアカウントロックの通知メールが実際に届くこと, owner: sample-owner, evidence: 本番環境での受信確認の記録, blocks: 本番リリースの完了判定, how: 本番相当環境で通知メールを送信して受信を確認する, fallback: 届かない場合は本番リリースを保留して再検証する, due: 2026-12-31}",
    "pending_confirmations: []"), encoding="utf-8")
_r628 = run(VAL / "validate.py", _c628 / "specs")
check("628 clearing a pending confirmation keeps the approval hash",
      _r628.returncode == 0 and "approved_hash" not in _r628.stdout,
      _r628.stdout[-500:])
_init628 = (SKILLS / "tora-project-init/SKILL.md").read_text(encoding="utf-8")
check("628 hash migration procedure is documented",
      "移行による不一致と実際の未承認変更を区別する" in _init628
      and "全項目を一括で再記録してはいけない" in _init628)
# A non-string optional field warns but does not error.
_dep628.write_text(_t628.replace("due: 2026-12-31", "due: 20261231"), encoding="utf-8")
_r628 = run(VAL / "validate.py", _c628 / "specs")
check("628 non-string due warns, not an error",
      _r628.returncode == 0
      and "pending confirmation due must be a date or non-empty string" in _r628.stdout,
      _r628.stdout[-500:])

# 277. Issue #632: a screen item can carry one layout figure per
# state. layout is a list of {state, file, binding}; the original
# single mapping form stays readable so existing projects keep
# working without a migration.
_c632 = tmp / "layout-multiple"
shutil.copytree(EXAMPLE, _c632, ignore=shutil.ignore_patterns("__pycache__", "html"))
_r632 = run(BLD / "build.py", _c632 / "specs")
_md632 = (_c632 / "specs/markdown/specifications/frontend/auth/SCR-AUTH-001.md").read_text(encoding="utf-8")
check("632 markdown shows every layout figure with its state",
      _r632.returncode == 0
      and "![レイアウト図（通常時）](../../../assets/layout-login.svg)" in _md632
      and "![レイアウト図（エラー時）](../../../assets/layout-login-error.svg)" in _md632
      and "拘束範囲（エラー時）: エラーメッセージの表示位置" in _md632
      and (_c632 / "specs/markdown/assets/layout-login.svg").exists()
      and (_c632 / "specs/markdown/assets/layout-login-error.svg").exists(),
      _r632.stdout[-500:])
_html632 = (_c632 / "specs/html/index.html").read_text(encoding="utf-8")
check("632 html carries every layout figure and state",
      "layoutEntries" in _html632 and "layout-login-error.svg" in _html632
      and "エラー時" in _html632 and 'state:"状態"' in _html632)
_scr632p = _c632 / "specs/yaml/specifications/frontend/auth/SCR-AUTH-001.yaml"
_scr632 = _scr632p.read_text(encoding="utf-8")
# A missing second figure is a validation error, like the first.
_scr632p.write_text(_scr632.replace("assets/layout-login-error.svg", "assets/no-such-error.svg"), encoding="utf-8")
_r632 = run(VAL / "validate.py", _c632 / "specs")
check("632 validate rejects a missing layout figure in the list",
      _r632.returncode != 0 and "layout file not found: assets/no-such-error.svg" in (_r632.stdout + _r632.stderr),
      (_r632.stdout + _r632.stderr)[-500:])
# An entry without a binding note warns, naming the figure.
_scr632p.write_text(_scr632.replace(
    "    binding: エラーメッセージの表示位置（入力欄の上）は仕様。色・間隔・縮尺は参考\n", ""), encoding="utf-8")
_r632 = run(VAL / "validate.py", _c632 / "specs")
check("632 validate warns on a layout figure without a binding note",
      "layout has no binding note" in _r632.stdout
      and "assets/layout-login-error.svg" in _r632.stdout,
      _r632.stdout[-500:])
# An empty list and a non-string state are errors.
_scr632p.write_text(_scr632.replace(
    "layout:\n  - state: 通常時\n    file: assets/layout-login.svg\n    binding: 項目の順序とグループ分けは仕様。色・間隔・縮尺は参考\n  - state: エラー時\n    file: assets/layout-login-error.svg\n    binding: エラーメッセージの表示位置（入力欄の上）は仕様。色・間隔・縮尺は参考",
    "layout: []"), encoding="utf-8")
_r632 = run(VAL / "validate.py", _c632 / "specs")
check("632 validate rejects an empty layout list",
      _r632.returncode != 0 and "non-empty list" in (_r632.stdout + _r632.stderr),
      (_r632.stdout + _r632.stderr)[-500:])
_scr632p.write_text(_scr632.replace("state: エラー時", "state: 123"), encoding="utf-8")
_r632 = run(VAL / "validate.py", _c632 / "specs")
check("632 validate rejects a non-string layout state",
      _r632.returncode != 0 and "layout state must be a string" in (_r632.stdout + _r632.stderr),
      (_r632.stdout + _r632.stderr)[-500:])
# The original single mapping form still validates and renders.
_scr632p.write_text(_scr632.replace(
    "layout:\n  - state: 通常時\n    file: assets/layout-login.svg\n    binding: 項目の順序とグループ分けは仕様。色・間隔・縮尺は参考\n  - state: エラー時\n    file: assets/layout-login-error.svg\n    binding: エラーメッセージの表示位置（入力欄の上）は仕様。色・間隔・縮尺は参考",
    "layout:\n  file: assets/layout-login.svg\n  binding: 項目の順序とグループ分けは仕様。色・間隔・縮尺は参考"), encoding="utf-8")
_r632 = run(BLD / "build.py", _c632 / "specs", "--no-html")
_md632 = (_c632 / "specs/markdown/specifications/frontend/auth/SCR-AUTH-001.md").read_text(encoding="utf-8")
check("632 the single mapping layout form still renders",
      _r632.returncode == 0
      and "![レイアウト図](../../../assets/layout-login.svg)" in _md632
      and "拘束範囲: 項目の順序とグループ分けは仕様" in _md632,
      _r632.stdout[-500:])
_guide632 = (SKILLS / "tora-author/references/writing-specification.md").read_text(encoding="utf-8")
_tpl632 = (SKILLS / "tora-author/templates/screen.yaml").read_text(encoding="utf-8")
_schema632 = (SKILLS / "tora-project-init/assets/scaffold/specs/yaml/_schemas/screen.schema.json").read_text(encoding="utf-8")
check("632 guide, template and schema describe the list form",
      "layout をリストにして状態ごとに図を置く" in _guide632
      and "状態ごとに複数枚置ける" in _tpl632
      and '"layout"' in _schema632 and '"state"' in _schema632)
# Review fixes: a state name with parentheses still gets its
# relative path rewritten; a ./-prefixed figure reaches the HTML;
# an unnamed list entry warns; layout: (null) stays valid; the
# template's layout example is commented out.
_scr632p.write_text(_scr632.replace("state: エラー時", "state: エラー時（再試行）")
                    .replace("file: assets/layout-login-error.svg", "file: ./assets/layout-login-error.svg"),
                    encoding="utf-8")
_r632 = run(BLD / "build.py", _c632 / "specs")
_md632 = (_c632 / "specs/markdown/specifications/frontend/auth/SCR-AUTH-001.md").read_text(encoding="utf-8")
_html632 = (_c632 / "specs/html/index.html").read_text(encoding="utf-8")
check("632 parenthesised state and ./ figure path still resolve",
      _r632.returncode == 0
      and "![レイアウト図（エラー時（再試行））](../../../assets/layout-login-error.svg)" in _md632
      and '"./assets/layout-login-error.svg"' in _html632
      and "namespaceSvg" in _html632,
      _r632.stdout[-500:])
_scr632p.write_text(_scr632.replace("  - state: エラー時\n", "  - file: assets/layout-login-error.svg\n")
                    .replace("    file: assets/layout-login-error.svg\n    binding: エラーメッセージ",
                             "    binding: エラーメッセージ"), encoding="utf-8")
_r632 = run(VAL / "validate.py", _c632 / "specs")
check("632 validate warns on a list figure without a state name",
      "layout figure has no state name" in _r632.stdout, _r632.stdout[-500:])
_scr632p.write_text(_scr632.replace(
    "layout:\n  - state: 通常時\n    file: assets/layout-login.svg\n    binding: 項目の順序とグループ分けは仕様。色・間隔・縮尺は参考\n  - state: エラー時\n    file: assets/layout-login-error.svg\n    binding: エラーメッセージの表示位置（入力欄の上）は仕様。色・間隔・縮尺は参考",
    "layout:"), encoding="utf-8")
_r632 = run(VAL / "validate.py", _c632 / "specs")
check("632 a blank layout stays valid",
      _r632.returncode == 0 and "layout" not in _r632.stdout, _r632.stdout[-500:])
check("632 template layout example is commented out",
      "# layout:" in _tpl632 and "\nlayout:" not in _tpl632)

# 278. Issue #633: menu item links (and search-result links)
# carry the full "title (ID)" name as a title attribute for
# hover; since #656 the menu label itself is the title only.
_html633 = (BLD / "build_html.py").read_text(encoding="utf-8")
check("633 menu and search links carry the full name as title",
      _html633.count('title="${esc(itemName(i))}"') == 3
      and 'data-id="${esc(i.id)}" title="${esc(itemName(i))}">${esc(itemTitle(i) || i.id)}</a>' in _html633
      and _html633.count('class="search-hit"') == 2)

# 279. Issue #635: a log event may carry an optional message
# template, so projects that fix the log wording in the spec have
# a place to write it. Events without a message keep working.
_c635 = tmp / "logs-message"
shutil.copytree(EXAMPLE, _c635, ignore=shutil.ignore_patterns("__pycache__", "html"))
_r635 = run(BLD / "build.py", _c635 / "specs")
_logs635 = (_c635 / "specs/markdown/_project/logs.md").read_text(encoding="utf-8")
_spec635 = (_c635 / "specs/markdown/specifications/common/auth/SPEC-AUTH-001.md").read_text(encoding="utf-8")
_html635 = (_c635 / "specs/html/index.html").read_text(encoding="utf-8")
check("635 markdown and html show the log message template",
      _r635.returncode == 0
      and "| イベント | 説明 | メッセージ | レベル |" in _logs635
      and "ログインに失敗しました（ユーザーID: {ユーザーID}、失敗回数: {失敗回数}）" in _logs635
      and "ログインに失敗しました（ユーザーID: {ユーザーID}、失敗回数: {失敗回数}）" in _spec635
      and '["message","メッセージ"]' in _html635
      and "ログインに失敗しました" in _html635,
      _r635.stdout[-500:])
_logs635p = _c635 / "specs/yaml/_project/logs.yaml"
_logs635y = _logs635p.read_text(encoding="utf-8")
# A placeholder outside fields/common_fields warns but does not fail.
_logs635p.write_text(_logs635y.replace("{失敗回数}", "{失敗回数X}"), encoding="utf-8")
_r635 = run(VAL / "validate.py", _c635 / "specs")
check("635 validate warns on a message placeholder outside fields",
      _r635.returncode == 0
      and "embeds {失敗回数X}" in _r635.stdout,
      _r635.stdout[-500:])
# A common_fields placeholder is fine, and a non-string message errors.
_logs635p.write_text(_logs635y.replace("{失敗回数}", "{実行ID}"), encoding="utf-8")
_r635 = run(VAL / "validate.py", _c635 / "specs")
check("635 a common_fields placeholder in the message is fine",
      _r635.returncode == 0 and "embeds" not in _r635.stdout,
      _r635.stdout[-500:])
_logs635p.write_text(_logs635y.replace(
    'message: "ログインに失敗しました（ユーザーID: {ユーザーID}、失敗回数: {失敗回数}）"',
    "message: 123"), encoding="utf-8")
_r635 = run(VAL / "validate.py", _c635 / "specs")
check("635 validate rejects a non-string log message",
      _r635.returncode != 0
      and "message of auth.login_failure must be a string" in (_r635.stdout + _r635.stderr),
      (_r635.stdout + _r635.stderr)[-500:])
# Without any message the registry still validates and builds.
_logs635p.write_text(_logs635y.replace(
    'message: "ログインに失敗しました（ユーザーID: {ユーザーID}、失敗回数: {失敗回数}）", ', ""),
    encoding="utf-8")
_r635 = run(BLD / "build.py", _c635 / "specs", "--no-html")
check("635 logs without a message still build",
      _r635.returncode == 0, _r635.stdout[-500:])
# Review fixes: a multi-line message stays inside its table cell,
# and a blank message: (null) is an error while omitting the key
# stays fine.
_logs635p.write_text(_logs635y.replace(
    'message: "ログインに失敗しました（ユーザーID: {ユーザーID}、失敗回数: {失敗回数}）"',
    'message: "ログインに失敗しました\\r\\n再試行してください（ユーザーID: {ユーザーID}）"'),
    encoding="utf-8")
_r635 = run(BLD / "build.py", _c635 / "specs", "--no-html")
_logs635b = (_c635 / "specs/markdown/_project/logs.md").read_text(encoding="utf-8")
check("635 a multi-line message stays in one table row",
      _r635.returncode == 0
      and "ログインに失敗しました  再試行してください（ユーザーID: {ユーザーID}） | 警告 |" in _logs635b,
      _r635.stdout[-500:])
_logs635p.write_text(_logs635y.replace(
    'message: "ログインに失敗しました（ユーザーID: {ユーザーID}、失敗回数: {失敗回数}）"',
    "message:"), encoding="utf-8")
_r635 = run(VAL / "validate.py", _c635 / "specs")
check("635 validate rejects a blank log message",
      _r635.returncode != 0
      and "message of auth.login_failure must be a string" in (_r635.stdout + _r635.stderr),
      (_r635.stdout + _r635.stderr)[-500:])
_guide635 = (SKILLS / "tora-author/references/writing-others.md").read_text(encoding="utf-8")
_schema635 = (SKILLS / "tora-project-init/assets/scaffold/specs/yaml/_schemas/registry-logs.schema.json").read_text(encoding="utf-8")
check("635 guide and schema describe the optional message",
      "任意で message に文面テンプレートを書く" in _guide635
      and '"message"' in _schema635)


# 280. Issue #636: a notifications registry holds mail / push /
# chat notification wording (channel, subject, message template,
# embedded fields), items reference it with notification_events,
# and a project without the file keeps working.
_c636 = tmp / "notifications"
shutil.copytree(EXAMPLE, _c636, ignore=shutil.ignore_patterns("__pycache__", "html"))
_r636 = run(BLD / "build.py", _c636 / "specs")
_ntf636p = _c636 / "specs/markdown/_project/notifications.md"
_ntf636 = _ntf636p.read_text(encoding="utf-8") if _ntf636p.exists() else ""
_spec636 = (_c636 / "specs/markdown/specifications/common/auth/SPEC-AUTH-002.md").read_text(encoding="utf-8")
_html636 = (_c636 / "specs/html/index.html").read_text(encoding="utf-8")
check("636 markdown and html show the notifications registry",
      _r636.returncode == 0
      and _ntf636.startswith("# 通知一覧\n")
      and "| イベント | 説明 | 送信先 | 件名 | 文面 | 埋め込み項目 | 使っている項目 |" in _ntf636
      and "auth.account_locked_mail" in _ntf636
      and "アカウントをロックしました" in _spec636
      and "## 通知イベント" in _spec636
      and "notification_events" in _html636
      and "auth.account_locked_mail" in _html636,
      _r636.stdout[-500:])
_sf636 = next((_c636 / "specs/yaml").rglob("SPEC-AUTH-002.yaml"))
_sf636y = _sf636.read_text(encoding="utf-8")
_sf636.write_text(_sf636y.replace("auth.account_locked_mail", "auth.unknown_mail"), encoding="utf-8")
_r636 = run(VAL / "validate.py", _c636 / "specs")
check("636 validate rejects an unknown notification reference",
      _r636.returncode == 1 and "unknown notification" in _r636.stdout,
      _r636.stdout[-500:])
_sf636.write_text(_sf636y, encoding="utf-8")
_nf636 = _c636 / "specs/yaml/_project/notifications.yaml"
_nf636y = _nf636.read_text(encoding="utf-8")
_nf636.write_text(_nf636y + "  - { event: auth.unused_mail, description: 使われていない通知, channel: メール, message: 未使用です, fields: [] }\n", encoding="utf-8")
_r636 = run(VAL / "checkup.py", _c636 / "specs")
check("636 checkup reports an unreferenced notification",
      _r636.returncode == 0
      and "auth.unused_mail" in _sections(_r636.stdout).get("参照されていない登録簿", ""),
      _r636.stdout[-500:])
_nf636.write_text(_nf636y.replace("{ロック解除予定日時}", "{解除日時X}"), encoding="utf-8")
_r636 = run(VAL / "validate.py", _c636 / "specs")
check("636 validate warns on a message placeholder outside fields",
      _r636.returncode == 0 and "embeds {解除日時X}" in _r636.stdout,
      _r636.stdout[-500:])
_nf636.write_text(_nf636y + "  - { event: auth.account_locked_mail, description: 重複, channel: メール, message: 重複です, fields: [] }\n", encoding="utf-8")
_r636 = run(VAL / "validate.py", _c636 / "specs")
check("636 validate rejects a duplicate notification event",
      _r636.returncode == 1 and "duplicate notification event" in _r636.stdout,
      _r636.stdout[-500:])
# Without the registry file (and without references) the project
# still validates and builds; init deploys the empty registry.
_nf636.unlink()
_sf636.write_text(_sf636y.replace("notification_events: [auth.account_locked_mail]\n", ""), encoding="utf-8")
_r636 = run(BLD / "build.py", _c636 / "specs", "--no-html")
check("636 a project without notifications.yaml still builds",
      _r636.returncode == 0
      and not (_c636 / "specs/markdown/_project/notifications.md").exists(),
      _r636.stdout[-500:])
_proj636 = tmp / "init636"; run(INIT, _proj636)
check("636 init deploys the notifications registry and schema",
      (_proj636 / "specs/yaml/_project/notifications.yaml").exists()
      and (_proj636 / "specs/yaml/_schemas/registry-notifications.schema.json").exists())
# Review fixes: references without the registry file are unknown,
# a pipe in the description does not shift the table columns, and
# the HTML keeps the subject label and multi-line message.
_c636b = tmp / "notifications-review"
shutil.copytree(EXAMPLE, _c636b, ignore=shutil.ignore_patterns("__pycache__", "html"))
(_c636b / "specs/yaml/_project/notifications.yaml").unlink()
_r636 = run(VAL / "validate.py", _c636b / "specs")
check("636 validate rejects notification references without the registry file",
      _r636.returncode == 1 and "unknown notification auth.account_locked_mail" in _r636.stdout,
      _r636.stdout[-500:])
_nf636b = _c636b / "specs/yaml/_project/notifications.yaml"
_nf636b.write_text(
    "notifications:\n"
    "  - event: auth.account_locked_mail\n"
    "    description: 管理者 | 本人に送信\n"
    "    channel: メール\n"
    "    subject: アカウントをロックしました\n"
    "    message: |\n"
    "      1行目です。\n"
    "      2行目です。\n"
    "    fields: []\n", encoding="utf-8")
_r636 = run(BLD / "build.py", _c636b / "specs")
_ntf636b = (_c636b / "specs/markdown/_project/notifications.md").read_text(encoding="utf-8")
_html636b = (_c636b / "specs/html/index.html").read_text(encoding="utf-8")
check("636 a pipe in the description stays in one table cell",
      _r636.returncode == 0
      and "| auth.account_locked_mail | 管理者 ｜ 本人に送信 | メール |" in _ntf636b.replace("<a id=\"auth-account_locked_mail\"></a>", "")
      and "1行目です。 2行目です。" in _ntf636b,
      _r636.stdout[-500:])
check("636 html labels the subject as 件名 and keeps message lines",
      'notifications:{event:"イベント",channel:"送信先",subject:"件名",message:"文面",fields:"埋め込み項目"}' in _html636b
      and 'class="multiline"' in _html636b
      and "td.multiline { white-space:pre-wrap; }" in _html636b)
_guide636 = (SKILLS / "tora-author/references/writing-others.md").read_text(encoding="utf-8")
check("636 guide describes the notifications registry",
      "## 通知登録簿" in _guide636 and "notification_events" in _guide636)

# 281. Issue #640: _plans filing convention. Active proposals sit in
# _plans/ with a date-prefixed name; applied and rejected ones move to
# _plans/archive/. Tools read both, the convention is a warning.
_c640 = tmp / "plans-archive"
shutil.copytree(EXAMPLE, _c640, ignore=shutil.ignore_patterns("__pycache__", "html"))
_plans640 = _c640 / "specs/yaml/_plans"
check("640 sample proposals are archived with date-prefixed names",
      sorted(x.name for x in (_plans640 / "archive").glob("*.change.yaml"))
      == ["2026-11-20-lock-policy-review.change.yaml",
          "2026-11-21-ears-pattern-introduction.change.yaml"]
      and not list(_plans640.glob("*.change.yaml")))
_r640 = run(BLD / "build.py", _c640 / "specs")
_ch640 = (_c640 / "specs/markdown/_project/changes.md").read_text(encoding="utf-8")
_html640 = (_c640 / "specs/html/index.html").read_text(encoding="utf-8")
check("640 archived proposals stay in the generated list and html",
      _r640.returncode == 0
      and "changes/2026-11-20-lock-policy-review.md" in _ch640
      and "_plans/archive/2026-11-20-lock-policy-review.change.yaml"
          in (_c640 / "specs/markdown/_project/changes/2026-11-20-lock-policy-review.md").read_text(encoding="utf-8")
      and '"_archived": true' in _html640,
      _r640.stdout[-500:])
# A finished proposal left in _plans and an undated name warn, not error.
(_plans640 / "old-style.change.yaml").write_text(
    "change:\n  name: old-style\n  title: 旧形式\n  status: applied\n"
    "  created: 2026-11-01\n  reason: 旧配置の互換確認\nchanges: []\n",
    encoding="utf-8")
_r640 = run(VAL / "validate.py", _c640 / "specs")
check("640 validate warns on undated name and unarchived finished proposal",
      _r640.returncode == 0
      and "old-style.change.yaml: change proposal file name has no date prefix" in _r640.stdout
      and "old-style.change.yaml: applied change proposal still in _plans" in _r640.stdout,
      _r640.stdout[-800:])
(_plans640 / "old-style.change.yaml").unlink()
# An active proposal filed in archive warns; expiry monitoring and
# impact lookup still reach archived proposals.
(_plans640 / "archive/2026-12-01-active.change.yaml").write_text(
    "change:\n  name: active\n  title: 進行中\n  status: proposed\n"
    "  created: 2026-12-01\n  expires_at: 2020-01-01\n  reason: 確認\n"
    "changes:\n  - { item: SPEC-AUTH-001, kind: modify, before: a, after: b, summary: c }\n",
    encoding="utf-8")
_r640 = run(VAL / "validate.py", _c640 / "specs")
check("640 validate warns on an active proposal in archive",
      _r640.returncode == 0
      and "archive/2026-12-01-active.change.yaml: proposed change proposal in _plans/archive" in _r640.stdout,
      _r640.stdout[-800:])
_r640 = run(VAL / "checkup.py", _c640 / "specs")
check("640 checkup expiry monitoring reaches archived proposals",
      _r640.returncode == 0 and "active" in _sections(_r640.stdout).get("変更提案の期限の状態", ""),
      _r640.stdout[-800:])
_r640 = run(VAL / "proposal_impact.py", _c640 / "specs", "2026-12-01-active")
check("640 proposal_impact finds an archived proposal",
      _r640.returncode == 0 and "2026-12-01-active:" in _r640.stdout
      and "impacts:" in (_plans640 / "archive/2026-12-01-active.change.yaml").read_text(encoding="utf-8"),
      _r640.stdout[-500:])
# The same stem in both folders is an error.
(_plans640 / "2026-12-01-active.change.yaml").write_text(
    "change:\n  name: active\n  title: 重複\n  status: proposed\n"
    "  created: 2026-12-01\n  reason: 確認\nchanges: []\n", encoding="utf-8")
_r640 = run(VAL / "validate.py", _c640 / "specs")
check("640 validate rejects a duplicate proposal name across folders",
      _r640.returncode == 1 and "duplicate change proposal name 2026-12-01-active" in _r640.stdout,
      _r640.stdout[-800:])
(_plans640 / "2026-12-01-active.change.yaml").unlink()
# The short change name resolves to the dated archived file, and a
# file-name date that is not real or differs from created warns.
_r640 = run(VAL / "proposal_impact.py", _c640 / "specs", "active")
check("640 proposal_impact resolves the short change name",
      _r640.returncode == 0 and "active: " in _r640.stdout and "impact candidates attached" in _r640.stdout,
      _r640.stdout[-500:])
(_plans640 / "2026-11-31-typo.change.yaml").write_text(
    "change:\n  name: typo\n  title: 日付誤り\n  status: proposed\n"
    "  created: 2026-12-02\n  reason: 確認\nchanges: []\n", encoding="utf-8")
_r640 = run(VAL / "validate.py", _c640 / "specs")
check("640 validate warns on an unreal file-name date",
      "2026-11-31-typo.change.yaml: change proposal file name date 2026-11-31 is not a real date" in _r640.stdout,
      _r640.stdout[-800:])
(_plans640 / "2026-11-31-typo.change.yaml").rename(_plans640 / "2026-12-01-typo.change.yaml")
_r640 = run(VAL / "validate.py", _c640 / "specs")
check("640 validate warns when the file-name date differs from created",
      "2026-12-01-typo.change.yaml: change proposal file name date 2026-12-01 differs from change.created 2026-12-02" in _r640.stdout,
      _r640.stdout[-800:])
_proj640 = tmp / "init640"; run(INIT, _proj640)
check("640 init creates the archive folder",
      (_proj640 / "specs/yaml/_plans/archive").is_dir())
_guide640 = (SKILLS / "tora-router/references/change-proposal.md").read_text(encoding="utf-8")
check("640 guide describes the filing convention",
      "_plans/archive/" in _guide640 and "<YYYY-MM-DD>-<change-name>.change.yaml" in _guide640)


# 282. Issue #642: the viewing-HTML state diagram uses a layered
# top-to-bottom layout instead of the circular graphSvg layout.
# Layers follow transitions from the initial state, same-layer
# edges go sideways, returns are dashed around the right in
# separate lanes, self loops stack above their box, and states
# the initial state cannot reach sit in one final layer.
_node642 = shutil.which("node")
_harness642 = tmp / "html-state642-harness.js"
tmp.mkdir(exist_ok=True)
_harness642.write_text(r"""
const fs = require("fs");
const el = () => ({addEventListener() {}, textContent: "", innerHTML: "", value: "",
  dataset: {}, style: {},
  classList: {add() {}, remove() {}, toggle() { return false; },
    contains: () => false}});
const els = {};
global.document = {documentElement: {dataset: {}},
  getElementById: id => (id === "gap-only" || id === "graph-req") ? null
    : (els[id] || (els[id] = el())),
  querySelectorAll: () => [], querySelector: () => null};
global.localStorage = {getItem: () => null, setItem() {}};
global.matchMedia = () => ({matches: false});
global.location = {hash: ""};
global.window = {addEventListener() {}, scrollTo() {}};
global.addEventListener = () => {};
const html = fs.readFileSync(process.argv[2], "utf-8");
const script = html.split("<script>")[1].split("</script>")[0];
console.log(eval(script + `
;(() => {
  const states = ["受付中（初期）","審査中","承認済み","発送準備中","発送済み","配達完了","キャンセル","返品受付"];
  const idx = Object.fromEntries(states.map((s,i)=>[s.replace("（初期）",""),i]));
  const trans = [["受付中","審査中","申込を受け付けた"],["審査中","承認済み","審査に合格した"],
    ["審査中","キャンセル","審査に不合格だった"],["承認済み","発送準備中","在庫を確保した"],
    ["発送準備中","発送済み","出荷した"],["発送済み","配達完了","配達が完了した"],
    ["受付中","キャンセル","顧客が取り消した"],["承認済み","キャンセル","顧客が取り消した"],
    ["配達完了","返品受付","返品を申し込んだ"],["返品受付","配達完了","返品を取り下げた"],
    ["発送準備中","承認済み","在庫不足で差し戻した"],["審査中","受付中","書類不備で差し戻した"]];
  return JSON.stringify({
    sample: stateSvg(states, trans.map(([f,t,l]) => ({from: idx[f], to: idx[t], label: l})), 0),
    self: stateSvg(["通常（初期）","ロック中"],
      [{from:0,to:0,label:"失敗を記録した"},{from:0,to:0,label:"再試行した"},
       {from:0,to:1,label:"上限に達した"},{from:1,to:0,label:"解除した"}], 0),
    unreached: stateSvg(["開始（初期）","処理中","完了","孤立A","孤立B"],
      [{from:0,to:1,label:"始めた"},{from:1,to:2,label:"終えた"},
       {from:3,to:4,label:"孤立遷移"}], 0),
    noinit: stateSvg(["A","B","C"],
      [{from:0,to:1,label:"ab"},{from:1,to:2,label:"bc"},{from:2,to:0,label:"ca"}], -1),
    reverse: stateSvg(["A（初期）","B","C","D"],
      [{from:0,to:1,label:"ab"},{from:0,to:2,label:"ac"},{from:0,to:3,label:"ad"},
       {from:1,to:2,label:"bc"},{from:2,to:1,label:"cb"},
       {from:1,to:3,label:"bd"},{from:3,to:1,label:"db"}], 0),
    parallel: stateSvg(["A（初期）","B"],
      [{from:0,to:1,label:"一つ目"},{from:0,to:1,label:"二つ目"},
       {from:0,to:1,label:"三つ目"}], 0),
    longself: stateSvg(["A（初期）"],
      [{from:0,to:0,label:"担当者が確認期限までに確認結果を登録した"}], 0),
    side4: stateSvg(["A（初期）","B","C"],
      [{from:0,to:1,label:"ab"},{from:0,to:2,label:"ac"},
       {from:1,to:2,label:"手動で進めた"},{from:1,to:2,label:"自動で進めた"},
       {from:2,to:1,label:"手動で戻した"},{from:2,to:1,label:"自動で戻した"}], 0),
    backarrow: stateSvg(["A（初期）","B"],
      [{from:0,to:1,label:"進んだ"},{from:1,to:0,label:"戻った"}], 0),
    longside: stateSvg(["A（初期）","B","C"],
      [{from:0,to:1,label:"ab"},{from:0,to:2,label:"ac"},
       {from:1,to:2,label:"担当者が以前に登録した内容を確認し、入力された申請情報に不足がある場合は申請者に差し戻す"}], 0),
    self4: stateSvg(["編集中（初期）"],
      [{from:0,to:0,label:"保存した"},{from:0,to:0,label:"自動保存した"},
       {from:0,to:0,label:"添付を追加した"},{from:0,to:0,label:"添付を削除した"}], 0),
    converge: stateSvg(["受付（初期）","審査","保留","承認"],
      [{from:0,to:1,label:"a"},{from:0,to:2,label:"b"},{from:0,to:3,label:"c"},
       {from:1,to:3,label:"審査を終えた"},{from:2,to:3,label:"保留を解いた"}], 0),
    hop4: stateSvg(["A（初期）","審査","保留","承認"],
      [{from:0,to:1,label:"a"},{from:0,to:2,label:"b"},{from:0,to:3,label:"c"},
       {from:1,to:3,label:"手動で進めた"},{from:1,to:3,label:"自動で進めた"},
       {from:3,to:1,label:"手動で戻した"},{from:3,to:1,label:"自動で戻した"}], 0),
  });
})()`));
""", encoding="utf-8")

_e642 = tmp / "state642-example"
shutil.copytree(EXAMPLE, _e642, ignore=shutil.ignore_patterns("__pycache__", "html"))
_pages642 = None
if _node642:
    _rh642 = run(BLD / "build_html.py", _e642 / "specs")
    _page642 = _e642 / "specs/html/index.html"
    if _rh642.returncode == 0 and _page642.is_file():
        _rn642 = subprocess.run([_node642, str(_harness642), str(_page642)],
                                capture_output=True, text=True)
        if _rn642.returncode == 0:
            try:
                _pages642 = json.loads(_rn642.stdout)
            except ValueError:
                _pages642 = None
        else:
            print("  node render failed:", _rn642.stderr[-300:])
if _pages642 is None:
    check("642 layered state diagram (node unavailable, structural only)",
          _node642 is None
          and "function stateSvg" in (BLD / "build_html.py").read_text(encoding="utf-8"))
else:
    def _boxes642(svg):
        return [(float(m.group(1)) + 75, float(m.group(2)) + 23)
                for m in re.finditer(
                    r'<rect x="([\d.-]+)" y="([\d.-]+)" width="150" height="46"', svg)]
    def _labels642(svg):
        out = []
        for m in re.finditer(
                r'<text x="([\d.-]+)" y="([\d.-]+)" text-anchor="(start|middle|end)"'
                r' font-size="11.5"[^>]*>([^<]*)</text>', svg):
            w = sum(11.5 if ord(c) > 0x2e7f else 6.5 for c in m.group(4))
            x = float(m.group(1))
            x0 = x if m.group(3) == "start" else x - w if m.group(3) == "end" else x - w / 2
            out.append((x0, x0 + w, float(m.group(2)), m.group(4)))
        return out
    def _clean642(svg):
        vb = re.search(r'viewBox="([\d.-]+) ([\d.-]+) ([\d.]+) ([\d.]+)"', svg)
        min_x, min_y = float(vb.group(1)), float(vb.group(2))
        width = min_x + float(vb.group(3))
        height = min_y + float(vb.group(4))
        boxes = _boxes642(svg)
        labels = _labels642(svg)
        for i, a in enumerate(labels):
            if a[0] < min_x or a[1] > width or a[2] < min_y + 11 or a[2] > height:
                return False
            for b in labels[i + 1:]:
                if a[0] < b[1] and b[0] < a[1] and abs(a[2] - b[2]) < 19:
                    return False
            for bx, by in boxes:
                if by - 19 < a[2] < by + 21 and a[0] < bx + 69 and a[1] > bx - 69:
                    return False
        if not all(min_x <= bx - 75 and bx + 75 <= width
                   and min_y <= by - 23 and by + 23 <= height for bx, by in boxes):
            return False
        # No drawn line passes through a box interior: sample
        # every path segment (lines, quadratic and cubic curves).
        for m in re.finditer(
                r'<line x1="([\d.-]+)" y1="([\d.-]+)"'
                r' x2="([\d.-]+)" y2="([\d.-]+)"', svg):
            x1, y1, x2, y2 = (float(v) for v in m.groups())
            for t in range(25):
                x = x1 + (x2 - x1) * t / 24
                y = y1 + (y2 - y1) * t / 24
                if any(bx - 74 < x < bx + 74 and by - 22 < y < by + 22
                       for bx, by in boxes):
                    return False
                if any(lx0 - 2 < x < lx1 + 2 and ly - 11 < y < ly + 3
                       for lx0, lx1, ly, _t in labels):
                    return False
            # both endpoints land on a box side
            for x, y in ((x1, y1), (x2, y2)):
                if not any(abs(abs(x - bx) - 75) < 1 and abs(y - by) <= 23
                           for bx, by in boxes):
                    return False
        for d in re.findall(r'<path d="([^"]+)" fill="none"', svg):
            tokens = re.findall(r"[MLQC]|-?[\d.]+", d)
            i, cur = 0, (0.0, 0.0)
            all_pts = []
            while i < len(tokens):
                cmd = tokens[i]; i += 1
                if cmd == "M":
                    cur = (float(tokens[i]), float(tokens[i + 1])); i += 2
                    pts = [cur]
                elif cmd == "L":
                    nxt = (float(tokens[i]), float(tokens[i + 1])); i += 2
                    pts = [(cur[0] + (nxt[0] - cur[0]) * t / 24,
                            cur[1] + (nxt[1] - cur[1]) * t / 24)
                           for t in range(25)]
                    cur = nxt
                elif cmd == "Q":
                    c = (float(tokens[i]), float(tokens[i + 1]))
                    nxt = (float(tokens[i + 2]), float(tokens[i + 3])); i += 4
                    pts = [((1 - t / 24) ** 2 * cur[0]
                            + 2 * (1 - t / 24) * (t / 24) * c[0]
                            + (t / 24) ** 2 * nxt[0],
                            (1 - t / 24) ** 2 * cur[1]
                            + 2 * (1 - t / 24) * (t / 24) * c[1]
                            + (t / 24) ** 2 * nxt[1]) for t in range(25)]
                    cur = nxt
                else:  # C
                    c1 = (float(tokens[i]), float(tokens[i + 1]))
                    c2 = (float(tokens[i + 2]), float(tokens[i + 3]))
                    nxt = (float(tokens[i + 4]), float(tokens[i + 5])); i += 6
                    pts = [((1 - t / 24) ** 3 * cur[0]
                            + 3 * (1 - t / 24) ** 2 * (t / 24) * c1[0]
                            + 3 * (1 - t / 24) * (t / 24) ** 2 * c2[0]
                            + (t / 24) ** 3 * nxt[0],
                            (1 - t / 24) ** 3 * cur[1]
                            + 3 * (1 - t / 24) ** 2 * (t / 24) * c1[1]
                            + 3 * (1 - t / 24) * (t / 24) ** 2 * c2[1]
                            + (t / 24) ** 3 * nxt[1]) for t in range(25)]
                    cur = nxt
                all_pts.extend(pts)
            # Arrow tips land just inside the frame; exempt the
            # few pixels at each end of the path.
            for x, y in all_pts:
                if min((x - all_pts[0][0]) ** 2 + (y - all_pts[0][1]) ** 2,
                       (x - all_pts[-1][0]) ** 2
                       + (y - all_pts[-1][1]) ** 2) < 49:
                    continue
                if any(bx - 74 < x < bx + 74 and by - 22 < y < by + 22
                       for bx, by in boxes):
                    return False
                # no line crosses a label's text box either
                if any(lx0 - 2 < x < lx1 + 2 and ly - 11 < y < ly + 3
                       for lx0, lx1, ly, _t in labels):
                    return False
        return True
    _sample642 = _pages642["sample"]
    _pos642 = _boxes642(_sample642)
    check("642 state diagram layers run top to bottom from the initial state",
          len(_pos642) == 8
          # main chain 受付中->審査中->承認済み->発送準備中->発送済み
          # ->配達完了->返品受付 stays in one column, descending
          and len({_pos642[i][0] for i in (0, 1, 2, 3, 4, 5, 7)}) == 1
          and [_pos642[i][1] for i in (0, 1, 2, 3, 4, 5, 7)]
              == sorted(_pos642[i][1] for i in (0, 1, 2, 3, 4, 5, 7))
          # キャンセル shares 審査中's layer, to its right, joined
          # by the one straight sideways arrow
          and _pos642[6][1] == _pos642[1][1] and _pos642[6][0] > _pos642[1][0]
          and _sample642.count("<line ") == 1
          # the four returns (審査->受付, 承認->キャンセル,
          # 発送準備->承認, 返品->配達) are dashed
          and _sample642.count("stroke-dasharray") == 4,
          str(_pos642))
    check("642 state diagram labels and boxes do not overlap",
          _clean642(_sample642) and len(_labels642(_sample642)) == 12)
    _self642 = _pages642["self"]
    _self_paths642 = re.findall(r'<path d="([^"]+)" fill="none"', _self642)
    check("642 self loops stack above their box in the layered layout",
          len(_self_paths642) == 4 and len(set(_self_paths642)) == 4
          and _clean642(_self642))
    _un642 = _boxes642(_pages642["unreached"])
    check("642 unreachable states sit in one final layer",
          len(_un642) == 5 and _un642[3][1] == _un642[4][1] > _un642[2][1]
          and _clean642(_pages642["unreached"]))
    _rev642 = _pages642["reverse"]
    _rev_lines642 = re.findall(r'<line x1="([\d.-]+)" y1="([\d.-]+)"', _rev642)
    check("642 same-layer there-and-back edges draw as two lines",
          len(_rev_lines642) == 2
          and _rev_lines642[0][1] != _rev_lines642[1][1]
          and _clean642(_rev642))
    _par642 = _pages642["parallel"]
    _par_labels642 = _labels642(_par642)
    _par_starts642 = [float(m.group(1)) for m in re.finditer(
        r'<path d="M ([\d.-]+) ', _par642)]
    check("642 parallel forward labels sit beside the rightmost line",
          len(_par_labels642) == 3 and len(_par_starts642) == 3
          and all(lab[0] > max(_par_starts642) for lab in _par_labels642)
          and _clean642(_par642))
    check("642 a long self-loop label is not cut off at the left edge",
          _clean642(_pages642["longself"]))
    _css642 = (BLD / "build_html.py").read_text(encoding="utf-8")
    check("642 tall state diagrams are capped by aspect in print and zoom",
          "svg.state-diagram { max-width:min(760px, var(--state-maxw, 760px)); }"
              in _css642
          and "svg.state-diagram{min-width:min(760px, var(--diagram-w, 0px));width:auto;max-height:90vh}"
              in _css642
          and "max-height:245mm" in _css642)
    check("642 four same-layer edges all connect to their boxes",
          _clean642(_pages642["side4"]))
    _back642 = re.findall(r'<path d="([^"]+)" fill="none"[^>]*stroke-dasharray',
                           _pages642["backarrow"])
    _back_nums642 = [float(v) for v in re.findall(r"-?[\d.]+", _back642[0])] \
        if _back642 else []
    check("642 the return arrow ends pointing into its box",
          len(_back642) == 1 and len(_back_nums642) >= 4
          and _back_nums642[-1] < _back_nums642[-3]
          and _clean642(_pages642["backarrow"]))
    check("642 hop-over edges clear the box in between",
          _clean642(_pages642["hop4"]))
    check("642 a long same-layer label is not cut off at the left edge",
          _clean642(_pages642["longside"]))
    check("642 four self loops keep their endpoints on the box",
          _clean642(_pages642["self4"]))
    check("642 converging same-layer arrows land at distinct points",
          _clean642(_pages642["converge"]))
    _no642 = _boxes642(_pages642["noinit"])
    check("642 a state item without an initial state still layers",
          len(_no642) == 3
          and _no642[0][1] < _no642[1][1] < _no642[2][1]
          and _pages642["noinit"].count("stroke-dasharray") == 1
          and _clean642(_pages642["noinit"]))


# 283. Issue #643: the viewing-HTML design component diagram
# uses the same layered top-to-bottom layout as the state
# diagram (#642) instead of the circular graphSvg layout.
# Layers follow the longest dependency chain, so the dependent
# side reads from the top and foundations sit at the bottom;
# a dependency cycle closes with one dashed return.
_node643 = shutil.which("node")
_harness643 = tmp / "html-design643-harness.js"
tmp.mkdir(exist_ok=True)
_harness643.write_text(r"""
const fs = require("fs");
const el = () => ({addEventListener() {}, textContent: "", innerHTML: "", value: "",
  dataset: {}, style: {},
  classList: {add() {}, remove() {}, toggle() { return false; },
    contains: () => false}});
const els = {};
global.document = {documentElement: {dataset: {}},
  getElementById: id => (id === "gap-only" || id === "graph-req") ? null
    : (els[id] || (els[id] = el())),
  querySelectorAll: () => [], querySelector: () => null};
global.localStorage = {getItem: () => null, setItem() {}};
global.matchMedia = () => ({matches: false});
global.location = {hash: ""};
global.window = {addEventListener() {}, scrollTo() {}};
global.addEventListener = () => {};
const html = fs.readFileSync(process.argv[2], "utf-8");
const script = html.split("<script>")[1].split("</script>")[0];
console.log(eval(script + `
;(() => {
  const names = ["ApiController","AuthService","OrderService","UserRepository",
    "OrderRepository","Mailer","Database","Cache"];
  const idx = Object.fromEntries(names.map((s,i)=>[s,i]));
  const deps = [["ApiController","AuthService"],["ApiController","OrderService"],
    ["AuthService","UserRepository"],["OrderService","OrderRepository"],
    ["OrderService","Mailer"],["OrderService","AuthService"],
    ["UserRepository","Database"],["OrderRepository","Database"],
    ["AuthService","Cache"],["Mailer","Cache"]];
  return JSON.stringify({
    sample: componentSvg(names,
      deps.map(([f,t]) => ({from: idx[f], to: idx[t], label: "依存"}))),
    cycle: componentSvg(["部品A","部品B","部品C","部品D"],
      [{from:0,to:1,label:"依存"},{from:1,to:2,label:"依存"},
       {from:2,to:0,label:"依存"},{from:3,to:0,label:"依存"}]),
    shared: componentSvg(["画面","業務","基盤"],
      [{from:0,to:2,label:"依存"},{from:0,to:1,label:"依存"},
       {from:1,to:2,label:"依存"}]),
    selfdep: componentSvg(["単独","補助"],
      [{from:0,to:0,label:"依存"},{from:0,to:1,label:"依存"}]),
    isolated: componentSvg(["甲","乙","丙"], []),
    chain: componentSvg(
      ["Controller","Service","Repository","Driver","Database"],
      [{from:0,to:1,label:"依存"},{from:1,to:2,label:"依存"},
       {from:2,to:3,label:"依存"},{from:3,to:4,label:"依存"},
       {from:0,to:4,label:"依存"}]),
    worker: componentSvg(["UI","Service","DB","Worker"],
      [{from:0,to:1,label:"依存"},{from:1,to:2,label:"依存"},
       {from:3,to:2,label:"依存"}]),
    workers: componentSvg(
      ["UI","Service","DB","Worker1","Worker2","Worker3","Worker4","Worker5"],
      [{from:0,to:1,label:"依存"},{from:1,to:2,label:"依存"},
       {from:3,to:2,label:"依存"},{from:4,to:2,label:"依存"},
       {from:5,to:2,label:"依存"},{from:6,to:2,label:"依存"},
       {from:7,to:2,label:"依存"}]),
    topcycle: componentSvg(["部品A","部品B","部品C"],
      [{from:0,to:1,label:"依存"},{from:1,to:2,label:"依存"},
       {from:2,to:0,label:"依存"}]),
    scc: componentSvg(["部品A","部品B","Database","独立"],
      [{from:0,to:1,label:"依存"},{from:1,to:0,label:"依存"},
       {from:1,to:2,label:"依存"}]),
  });
})()`));
""", encoding="utf-8")

_e643 = tmp / "design643-example"
shutil.copytree(EXAMPLE, _e643, ignore=shutil.ignore_patterns("__pycache__", "html"))
_pages643 = None
if _node643:
    _rh643 = run(BLD / "build_html.py", _e643 / "specs")
    _page643 = _e643 / "specs/html/index.html"
    if _rh643.returncode == 0 and _page643.is_file():
        _rn643 = subprocess.run([_node643, str(_harness643), str(_page643)],
                                capture_output=True, text=True)
        if _rn643.returncode == 0:
            try:
                _pages643 = json.loads(_rn643.stdout)
            except ValueError:
                _pages643 = None
        else:
            print("  node render failed:", _rn643.stderr[-300:])
if _pages643 is None:
    check("643 layered component diagram (node unavailable, structural only)",
          _node643 is None
          and "function componentSvg" in (BLD / "build_html.py").read_text(encoding="utf-8"))
else:
    def _boxes643(svg):
        return [(float(m.group(1)) + 75, float(m.group(2)) + 23)
                for m in re.finditer(
                    r'<rect x="([\d.-]+)" y="([\d.-]+)" width="150" height="46"', svg)]
    def _labels643(svg):
        out = []
        for m in re.finditer(
                r'<text x="([\d.-]+)" y="([\d.-]+)" text-anchor="(start|middle|end)"'
                r' font-size="11.5"[^>]*>([^<]*)</text>', svg):
            w = sum(11.5 if ord(c) > 0x2e7f else 6.5 for c in m.group(4))
            x = float(m.group(1))
            x0 = x if m.group(3) == "start" else x - w if m.group(3) == "end" else x - w / 2
            out.append((x0, x0 + w, float(m.group(2)), m.group(4)))
        return out
    def _clean643(svg):
        vb = re.search(r'viewBox="([\d.-]+) ([\d.-]+) ([\d.]+) ([\d.]+)"', svg)
        min_x, min_y = float(vb.group(1)), float(vb.group(2))
        width = min_x + float(vb.group(3))
        height = min_y + float(vb.group(4))
        boxes = _boxes643(svg)
        labels = _labels643(svg)
        for i, a in enumerate(labels):
            if a[0] < min_x or a[1] > width or a[2] < min_y + 11 or a[2] > height:
                return False
            for b in labels[i + 1:]:
                if a[0] < b[1] and b[0] < a[1] and abs(a[2] - b[2]) < 19:
                    return False
            for bx, by in boxes:
                if by - 19 < a[2] < by + 21 and a[0] < bx + 69 and a[1] > bx - 69:
                    return False
        if not all(min_x <= bx - 75 and bx + 75 <= width
                   and min_y <= by - 23 and by + 23 <= height for bx, by in boxes):
            return False
        for m in re.finditer(
                r'<line x1="([\d.-]+)" y1="([\d.-]+)"'
                r' x2="([\d.-]+)" y2="([\d.-]+)"', svg):
            x1, y1, x2, y2 = (float(v) for v in m.groups())
            for t in range(25):
                x = x1 + (x2 - x1) * t / 24
                y = y1 + (y2 - y1) * t / 24
                if any(bx - 74 < x < bx + 74 and by - 22 < y < by + 22
                       for bx, by in boxes):
                    return False
                if any(lx0 - 2 < x < lx1 + 2 and ly - 11 < y < ly + 3
                       for lx0, lx1, ly, _t in labels):
                    return False
        for d in re.findall(r'<path d="([^"]+)" fill="none"', svg):
            tokens = re.findall(r"[MLQC]|-?[\d.]+", d)
            i, cur = 0, (0.0, 0.0)
            all_pts = []
            while i < len(tokens):
                cmd = tokens[i]; i += 1
                if cmd == "M":
                    cur = (float(tokens[i]), float(tokens[i + 1])); i += 2
                    pts = [cur]
                elif cmd == "L":
                    nxt = (float(tokens[i]), float(tokens[i + 1])); i += 2
                    pts = [(cur[0] + (nxt[0] - cur[0]) * t / 24,
                            cur[1] + (nxt[1] - cur[1]) * t / 24)
                           for t in range(25)]
                    cur = nxt
                elif cmd == "Q":
                    c = (float(tokens[i]), float(tokens[i + 1]))
                    nxt = (float(tokens[i + 2]), float(tokens[i + 3])); i += 4
                    pts = [((1 - t / 24) ** 2 * cur[0]
                            + 2 * (1 - t / 24) * (t / 24) * c[0]
                            + (t / 24) ** 2 * nxt[0],
                            (1 - t / 24) ** 2 * cur[1]
                            + 2 * (1 - t / 24) * (t / 24) * c[1]
                            + (t / 24) ** 2 * nxt[1]) for t in range(25)]
                    cur = nxt
                else:  # C
                    c1 = (float(tokens[i]), float(tokens[i + 1]))
                    c2 = (float(tokens[i + 2]), float(tokens[i + 3]))
                    nxt = (float(tokens[i + 4]), float(tokens[i + 5])); i += 6
                    pts = [((1 - t / 24) ** 3 * cur[0]
                            + 3 * (1 - t / 24) ** 2 * (t / 24) * c1[0]
                            + 3 * (1 - t / 24) * (t / 24) ** 2 * c2[0]
                            + (t / 24) ** 3 * nxt[0],
                            (1 - t / 24) ** 3 * cur[1]
                            + 3 * (1 - t / 24) ** 2 * (t / 24) * c1[1]
                            + 3 * (1 - t / 24) * (t / 24) ** 2 * c2[1]
                            + (t / 24) ** 3 * nxt[1]) for t in range(25)]
                    cur = nxt
                all_pts.extend(pts)
            for x, y in all_pts:
                if min((x - all_pts[0][0]) ** 2 + (y - all_pts[0][1]) ** 2,
                       (x - all_pts[-1][0]) ** 2
                       + (y - all_pts[-1][1]) ** 2) < 49:
                    continue
                if any(bx - 74 < x < bx + 74 and by - 22 < y < by + 22
                       for bx, by in boxes):
                    return False
                if any(lx0 - 2 < x < lx1 + 2 and ly - 11 < y < ly + 3
                       for lx0, lx1, ly, _t in labels):
                    return False
        return True
    _sample643 = _pages643["sample"]
    _pos643 = _boxes643(_sample643)
    # ApiController, AuthService, OrderService, UserRepository,
    # OrderRepository, Mailer, Database, Cache: every part sits
    # below all of its users, foundations at the bottom.
    check("643 component diagram layers by longest dependency chain",
          len(_pos643) == 8
          and _pos643[0][1] < _pos643[2][1] < _pos643[1][1]
          and _pos643[1][1] == _pos643[4][1] == _pos643[5][1]
          and _pos643[3][1] == _pos643[7][1] < _pos643[6][1]
          and _sample643.count("stroke-dasharray") == 0,
          str(_pos643))
    check("643 component diagram labels and boxes do not overlap",
          _clean643(_sample643) and len(_labels643(_sample643)) == 10)
    _cyc643 = _boxes643(_pages643["cycle"])
    check("643 a dependency cycle shares one layer, drawn sideways",
          len(_cyc643) == 4
          and _cyc643[3][1] < _cyc643[0][1] == _cyc643[1][1] == _cyc643[2][1]
          and _pages643["cycle"].count("stroke-dasharray") == 0
          and _clean643(_pages643["cycle"]))
    _shr643 = _boxes643(_pages643["shared"])
    check("643 a shared foundation sits below all of its users",
          len(_shr643) == 3
          and _shr643[0][1] < _shr643[1][1] < _shr643[2][1]
          and _clean643(_pages643["shared"]))
    check("643 a self dependency draws as a loop above its box",
          _clean643(_pages643["selfdep"]))
    _iso643 = _boxes643(_pages643["isolated"])
    check("643 a layer-skipping dependency clears the parts between",
          _clean643(_pages643["chain"]) and _clean643(_pages643["worker"])
          and _clean643(_pages643["workers"]))
    _scc643 = _boxes643(_pages643["scc"])
    check("643 a cycle in the top layer keeps its label in view",
          _clean643(_pages643["topcycle"]))
    check("643 a cycle shares one layer and keeps its target below",
          len(_scc643) == 4
          and _scc643[0][1] == _scc643[1][1] < _scc643[2][1]
          and _pages643["scc"].count("stroke-dasharray") == 0
          and _clean643(_pages643["scc"]))
    _css643 = (BLD / "build_html.py").read_text(encoding="utf-8")
    check("643 enlarged component diagrams draw at natural size",
          ".figure-block:has(svg.layered-diagram) .diagram-zoom { display:block; }"
              in _css643
          and "svg.layered-diagram { min-width:var(--diagram-w, 0px); width:auto; max-width:none; max-height:none; }"
              in _css643
          and ".figure-block.expanded .diagram svg.layered-diagram { min-width:0; }"
              in _css643)
    check("643 parts without dependencies share the top layer",
          len(_iso643) == 3
          and len({p[1] for p in _iso643}) == 1
          and _clean643(_pages643["isolated"]))


# 284. Changed-after-approval items grouped by type (issue #646):
# the digest list and the checkup table split by type in menu
# order with per-type counts, shown even for a single type.
if True:
    c646 = tmp / "changed646"
    shutil.copytree(EXAMPLE, c646, ignore=shutil.ignore_patterns("__pycache__"))
    for _rel646 in ("requirements/auth/REQ-AUTH-001.yaml",
                    "requirements/auth/REQ-AUTH-002.yaml",
                    "specifications/common/auth/SPEC-AUTH-001.yaml",
                    "data/logical/DATA-AUTH-001.yaml",
                    "data/physical/PDATA-USER-001.yaml",
                    "tests/auth/TEST-AUTH-001.yaml"):
        _p646 = c646 / "specs/yaml" / _rel646
        _p646.write_text("".join(
            _l646.rstrip("\n") + "（改訂）\n" if _l646.startswith("title:") else _l646
            for _l646 in _p646.read_text(encoding="utf-8").splitlines(True)),
            encoding="utf-8")
    _rc646 = run(VAL / "checkup.py", c646 / "specs")
    _seg646 = _rc646.stdout.split("## 承認後の変更", 1)[-1].split("\n## ", 1)[0]
    check("646 checkup groups changed items by type with counts",
          _rc646.returncode == 0
          and "### 要件（2件）" in _seg646
          and "### 機能仕様（1件）" in _seg646
          and "### データ（論理）（1件）" in _seg646
          and "### データ（物理）（1件）" in _seg646
          and "### テスト仕様（1件）" in _seg646
          and _seg646.index("### 要件") < _seg646.index("### 機能仕様")
              < _seg646.index("### データ（論理）")
              < _seg646.index("### データ（物理）")
              < _seg646.index("### テスト仕様")
          and "| REQ-AUTH-001 |" in _seg646 and "| TEST-AUTH-001 |" in _seg646
          and "| 種類 |" not in _seg646)
    _out646 = tmp / "changed646.html"
    _r646 = run(BLD / "build_html.py", c646 / "specs", _out646)
    _html646 = _out646.read_text(encoding="utf-8") if _out646.exists() else ""
    check("646 digest groups changed items by type in menu order",
          _r646.returncode == 0
          and _html646.count('"_approval_changed": true') == 6
          and "digestGroupedList(changed" in _html646
          and "TYPE_ORDER.filter(t => groups[t])" in _html646
          and "（${countLabel(groups[t])}）</h4>" in _html646)
    # a single changed type still gets its subheading
    _c646b = tmp / "changed646b"
    shutil.copytree(EXAMPLE, _c646b, ignore=shutil.ignore_patterns("__pycache__"))
    _p646b = _c646b / "specs/yaml/requirements/auth/REQ-AUTH-001.yaml"
    _p646b.write_text("".join(
        _l646.rstrip("\n") + "（改訂）\n" if _l646.startswith("title:") else _l646
        for _l646 in _p646b.read_text(encoding="utf-8").splitlines(True)),
        encoding="utf-8")
    _rc646b = run(VAL / "checkup.py", _c646b / "specs")
    _seg646b = _rc646b.stdout.split("## 承認後の変更", 1)[-1].split("\n## ", 1)[0]
    check("646 a single changed type keeps its subheading",
          "### 要件（1件）" in _seg646b and "| REQ-AUTH-001 |" in _seg646b)
    shutil.rmtree(c646); shutil.rmtree(_c646b)


# 285. Home list view and card summary clamp (issue #647): the
# home item list switches between cards (default) and one row
# per item, remembered in localStorage; card summaries clamp
# to two lines so long summaries stop stretching the grid.
if True:
    _c647 = tmp / "home647"
    shutil.copytree(EXAMPLE, _c647, ignore=shutil.ignore_patterns("__pycache__", "html"))
    _out647 = tmp / "home647.html"
    _r647 = run(BLD / "build_html.py", _c647 / "specs", _out647)
    _html647 = _out647.read_text(encoding="utf-8") if _out647.exists() else ""
    check("647 card summary clamps to two lines and switch hides in print",
          _r647.returncode == 0
          and ".tile .s {" in _html647 and "-webkit-line-clamp:2" in _html647
          and ".home-switch button.on" in _html647
          and ".home-row .rs{grid-column:1 / -1" in _html647
          and ".table-scroll-hint, .home-switch, .prev-next { display:none !important; }" in _html647
          and 'localStorage.getItem("tora-home-view")' in _html647
          and 'localStorage.setItem("tora-home-view", homeView)' in _html647)
    _node647 = shutil.which("node")
    if not _node647:
        check("647 home card/list rendering (node unavailable, structural only)",
              "data-home-view" in _html647 and "home-row" in _html647)
    else:
        _harness647 = tmp / "html-home647-harness.js"
        _harness647.write_text(r"""
const fs = require("fs");
const el = () => ({addEventListener() {}, textContent: "", innerHTML: "", value: "",
  dataset: {}, style: {},
  classList: {add() {}, remove() {}, toggle() { return false; },
    contains: () => false}});
const els = {};
global.document = {documentElement: {dataset: {}},
  getElementById: id => els[id] || (els[id] = el()),
  querySelectorAll: () => [], querySelector: () => null};
global.localStorage = {getItem: () => null, setItem() {}};
global.matchMedia = () => ({matches: false});
global.location = {hash: ""};
global.window = {addEventListener() {}, scrollTo() {}};
global.addEventListener = () => {};
const html = fs.readFileSync(process.argv[2], "utf-8");
const script = html.split("<script>")[1].split("</script>")[0];
console.log(eval(script + "\n;const card647 = homePage(); homeView = 'list';"
  + "JSON.stringify({card: card647, list: homePage()})"));
""", encoding="utf-8")
        _rn647 = subprocess.run([_node647, str(_harness647), str(_out647)],
                                capture_output=True, text=True)
        try:
            _pages647 = json.loads(_rn647.stdout)
        except ValueError:
            _pages647 = {"card": "", "list": ""}
        _card647, _list647 = _pages647["card"], _pages647["list"]
        check("647 home defaults to cards with the switch above the groups",
              _rn647.returncode == 0
              and 'data-home-view="card" class="on" aria-pressed="true">カード</button>' in _card647
              and 'data-home-view="list" class="" aria-pressed="false">リスト</button>' in _card647
              and _card647.count('class="tile"') == 32
              and 'class="home-row"' not in _card647
              and _card647.index("home-switch") < _card647.index("要件（2件）"),
              _rn647.stderr[-300:])
        check("647 home list view is one row per item under the same group heads",
              _list647.count('class="home-row"') == 29
              and 'data-home-view="list" class="on" aria-pressed="true">リスト</button>' in _list647
              and "要件（2件）" in _list647 and "テスト仕様（7件）" in _list647
              and '<a class="home-row" href="#REQ-AUTH-001"><span class="badge approved">承認済み</span>'
                  '<span class="rt">メールアドレスとパスワードでログインできる</span>'
                  '<span class="rid">REQ-AUTH-001</span>' in _list647
              and _list647.count('class="tile"') == 3)
    shutil.rmtree(_c647)



# 286. Layout figure placement (issue #650): the guide names
# specs/yaml/assets/ as the place for layout figures, and validate
# warns (display kind, not an error) when a figure sits elsewhere,
# because older deployed tools only collect images from assets/.
if True:
    _guide650 = (SKILLS / "tora-author" / "references" / "writing-specification.md").read_text(encoding="utf-8")
    check("650 guide names assets as the layout figure place",
          "図のファイルは `specs/yaml/assets/` に置き" in _guide650
          and "assets 以外の場所に置くと" in _guide650)
    _c650 = tmp / "layout650"
    shutil.copytree(EXAMPLE, _c650, ignore=shutil.ignore_patterns("__pycache__", "html"))
    _r650 = run(VAL / "validate.py", _c650 / "specs")
    check("650 figures under assets draw no placement warning",
          _r650.returncode == 0 and "outside assets" not in (_r650.stdout + _r650.stderr))
    _fig650 = _c650 / "specs" / "yaml" / "figures"
    _fig650.mkdir()
    shutil.copyfile(_c650 / "specs" / "yaml" / "assets" / "layout-login.svg",
                    _fig650 / "layout-login.svg")
    _scr650 = _c650 / "specs" / "yaml" / "specifications" / "frontend" / "auth" / "SCR-AUTH-001.yaml"
    _scr650.write_text(_scr650.read_text(encoding="utf-8").replace(
        "assets/layout-login.svg", "figures/layout-login.svg"), encoding="utf-8")
    _r650 = run(VAL / "validate.py", _c650 / "specs")
    check("650 figure outside assets warns as display, not error",
          _r650.returncode == 0
          and "WARN (display): SCR-AUTH-001: layout figure is outside assets" in _r650.stdout
          and "specs/yaml/assets/" in _r650.stdout)
    _scr650.write_text(_scr650.read_text(encoding="utf-8").replace(
        "figures/layout-login.svg", "_project/assets/layout-login.svg"), encoding="utf-8")
    shutil.copyfile(_fig650 / "layout-login.svg",
                    _c650 / "specs" / "yaml" / "_project" / "assets" / "layout-login.svg")
    _r650 = run(VAL / "validate.py", _c650 / "specs")
    check("650 figure under _project/assets draws no placement warning",
          _r650.returncode == 0 and "outside assets" not in (_r650.stdout + _r650.stderr))
    shutil.rmtree(_c650)



# 287. Home list titles in full (issue #652): the list row title
# wraps instead of ellipsizing, because it identifies the item;
# only the summary stays ellipsized. Card titles were never
# clamped and gain overflow-wrap for unbroken long titles.
if True:
    _c652 = tmp / "home652"
    shutil.copytree(EXAMPLE, _c652, ignore=shutil.ignore_patterns("__pycache__", "html"))
    _long652 = ("メールアドレスとパスワードによるログインに加えて、"
                "二要素認証と端末確認を組み合わせた場合でも利用者が迷わず完了できること")
    _req652 = _c652 / "specs" / "yaml" / "requirements" / "auth" / "REQ-AUTH-001.yaml"
    _req652.write_text(_req652.read_text(encoding="utf-8").replace(
        "title: メールアドレスとパスワードでログインできる",
        f"title: {_long652}"), encoding="utf-8")
    _out652 = tmp / "home652.html"
    _r652 = run(BLD / "build_html.py", _c652 / "specs", _out652)
    _html652 = _out652.read_text(encoding="utf-8") if _out652.exists() else ""
    check("652 list title wraps in full while the summary ellipsizes",
          _r652.returncode == 0
          and ".home-row .rt { font-weight:700; line-height:1.5; "
              "min-width:0; overflow-wrap:anywhere; }" in _html652
          and ".home-row .rs { color:var(--muted); font-size:13px; white-space:nowrap; "
              "overflow:hidden; text-overflow:ellipsis;" in _html652
          and ".tile .t { font-weight:700; margin:5px 0; line-height:1.5; "
              "overflow-wrap:anywhere; }" in _html652)
    _node652 = shutil.which("node")
    if not _node652:
        check("652 long title rendering (node unavailable, structural only)",
              _long652 in _html652)
    else:
        _harness652 = tmp / "html-home652-harness.js"
        _harness652.write_text(r"""
const fs = require("fs");
const el = () => ({addEventListener() {}, textContent: "", innerHTML: "", value: "",
  dataset: {}, style: {},
  classList: {add() {}, remove() {}, toggle() { return false; },
    contains: () => false}});
const els = {};
global.document = {documentElement: {dataset: {}},
  getElementById: id => els[id] || (els[id] = el()),
  querySelectorAll: () => [], querySelector: () => null};
global.localStorage = {getItem: () => null, setItem() {}};
global.matchMedia = () => ({matches: false});
global.location = {hash: ""};
global.window = {addEventListener() {}, scrollTo() {}};
global.addEventListener = () => {};
const html = fs.readFileSync(process.argv[2], "utf-8");
const script = html.split("<script>")[1].split("</script>")[0];
console.log(eval(script + "\n;const card652 = homePage(); homeView = 'list';"
  + "JSON.stringify({card: card652, list: homePage()})"));
""", encoding="utf-8")
        _rn652 = subprocess.run([_node652, str(_harness652), str(_out652)],
                                capture_output=True, text=True)
        try:
            _pages652 = json.loads(_rn652.stdout)
        except ValueError:
            _pages652 = {"card": "", "list": ""}
        check("652 long title renders in full in list and card",
              _rn652.returncode == 0
              and f'<span class="rt">{_long652}</span>' in _pages652["list"]
              and f'<div class="t">{_long652}（REQ-AUTH-001）</div>' in _pages652["card"],
              _rn652.stderr[-300:])
    shutil.rmtree(_c652)


# 288. Digest decided list grouped by type (issue #654): the
# 決まったこと list splits by type in menu order with per-type
# counts, like the changed list (#646), keeping the summary
# suffix and the zero-pending wording.
if True:
    _c654 = tmp / "digest654"
    shutil.copytree(EXAMPLE, _c654, ignore=shutil.ignore_patterns("__pycache__", "html"))
    for _rel654 in ("requirements/auth/REQ-AUTH-001.yaml",
                    "requirements/auth/REQ-AUTH-002.yaml",
                    "specifications/common/auth/SPEC-AUTH-001.yaml",
                    "tests/auth/TEST-AUTH-001.yaml"):
        _p654 = _c654 / "specs/yaml" / _rel654
        _p654.write_text(_p654.read_text(encoding="utf-8").replace(
            "status: approved", "status: draft", 1), encoding="utf-8")
    _out654 = tmp / "digest654.html"
    _r654 = run(BLD / "build_html.py", _c654 / "specs", _out654)
    _html654 = _out654.read_text(encoding="utf-8") if _out654.exists() else ""
    check("654 decided list uses the shared grouping with zero wording kept",
          _r654.returncode == 0
          and "digestGroupedList(pending" in _html654
          and "digestGroupedList(changed" in _html654
          and "承認待ちの項目はありません。" in _html654)
    _node654 = shutil.which("node")
    if not _node654:
        check("654 decided grouping rendering (node unavailable, structural only)",
              "（${countLabel(groups[t])}）</h4>" in _html654)
    else:
        _harness654 = tmp / "html-digest654-harness.js"
        _harness654.write_text(r"""
const fs = require("fs");
const el = () => ({addEventListener() {}, textContent: "", innerHTML: "", value: "",
  dataset: {}, style: {},
  classList: {add() {}, remove() {}, toggle() { return false; },
    contains: () => false}});
const els = {};
global.document = {documentElement: {dataset: {}},
  getElementById: id => els[id] || (els[id] = el()),
  querySelectorAll: () => [], querySelector: () => null};
global.localStorage = {getItem: () => null, setItem() {}};
global.matchMedia = () => ({matches: false});
global.location = {hash: ""};
global.window = {addEventListener() {}, scrollTo() {}};
global.addEventListener = () => {};
const html = fs.readFileSync(process.argv[2], "utf-8");
const script = html.split("<script>")[1].split("</script>")[0];
console.log(eval(script + "\n;digestPage()"));
""", encoding="utf-8")
        _rn654 = subprocess.run([_node654, str(_harness654), str(_out654)],
                                capture_output=True, text=True)
        _seg654 = _rn654.stdout.split("<h3>決まったこと</h3>", 1)[-1] \
            .split("<h3>おまかせで決めたこと</h3>", 1)[0]
        check("654 decided list groups by type in menu order with counts",
              _rn654.returncode == 0
              and "<h4>要件（2件）</h4>" in _seg654
              and "<h4>機能仕様（1件）</h4>" in _seg654
              and "<h4>テスト仕様（1件）</h4>" in _seg654
              and _seg654.index("要件（2件）") < _seg654.index("機能仕様（1件）")
                  < _seg654.index("テスト仕様（1件）")
              and " — 登録済みの利用者がメールアドレスとパスワードでログインできること。" in _seg654,
              _rn654.stderr[-300:])
    shutil.rmtree(_c654)

# 289. Menu labels title-only (issue #656): the nav item link
# shows the title alone, the ID stays reachable on hover via the
# title attribute, and a title-less item falls back to its ID.
if True:
    _c656 = tmp / "menu656"
    shutil.copytree(EXAMPLE, _c656, ignore=shutil.ignore_patterns("__pycache__", "html"))
    _p656 = _c656 / "specs/yaml/requirements/auth/REQ-AUTH-002.yaml"
    _p656.write_text(re.sub(r"(?m)^title: .+$", 'title: ""',
                            _p656.read_text(encoding="utf-8"), count=1),
                     encoding="utf-8")
    _out656 = tmp / "menu656.html"
    _r656 = run(BLD / "build_html.py", _c656 / "specs", _out656)
    _html656 = _out656.read_text(encoding="utf-8") if _out656.exists() else ""
    check("656 menu label is title only with ID fallback",
          _r656.returncode == 0
          and 'title="${esc(itemName(i))}">${esc(itemTitle(i) || i.id)}</a>' in _html656
          and "searchMatches" in _html656)
    _node656 = shutil.which("node")
    if not _node656:
        check("656 menu rendering (node unavailable, structural only)",
              '>${esc(itemTitle(i) || i.id)}</a>' in _html656)
    else:
        _harness656 = tmp / "html-menu656-harness.js"
        _harness656.write_text(r"""
const fs = require("fs");
const el = () => ({addEventListener() {}, textContent: "", innerHTML: "", value: "",
  dataset: {}, style: {},
  classList: {add() {}, remove() {}, toggle() { return false; },
    contains: () => false}});
const els = {};
global.document = {documentElement: {dataset: {}},
  getElementById: id => els[id] || (els[id] = el()),
  querySelectorAll: () => [], querySelector: () => null};
global.localStorage = {getItem: () => null, setItem() {}};
global.matchMedia = () => ({matches: false});
global.location = {hash: ""};
global.window = {addEventListener() {}, scrollTo() {}};
global.addEventListener = () => {};
const html = fs.readFileSync(process.argv[2], "utf-8");
const script = html.split("<script>")[1].split("</script>")[0];
eval(script + "\n;renderMenu()");
console.log(els.menu.innerHTML);
""", encoding="utf-8")
        _rn656 = subprocess.run([_node656, str(_harness656), str(_out656)],
                                capture_output=True, text=True)
        _menu656 = _rn656.stdout
        check("656 menu shows title only, ID on hover, fallback for no title",
              _rn656.returncode == 0
              and 'title="メールアドレスとパスワードでログインできる（REQ-AUTH-001）">メールアドレスとパスワードでログインできる</a>' in _menu656
              and 'title="REQ-AUTH-002">REQ-AUTH-002</a>' in _menu656
              and "（REQ-AUTH-001）</a>" not in _menu656,
              _rn656.stderr[-300:])
    shutil.rmtree(_c656)

# 290. Issue #658: the viewing-HTML screen transition diagram
# uses the layered top-to-bottom layout (#642) instead of the
# circular graphSvg layout, and the whole-system diagram gets
# its own page (it existed only in the generated Markdown).
# Entry screens (no incoming transition) form the top layer,
# returns are dashed, and a component no entrance reaches sits
# in one final layer.
_node658 = shutil.which("node")
_harness658 = tmp / "html-screen658-harness.js"
tmp.mkdir(exist_ok=True)
_harness658.write_text(r"""
const fs = require("fs");
const el = () => ({addEventListener() {}, textContent: "", innerHTML: "", value: "",
  dataset: {}, style: {},
  classList: {add() {}, remove() {}, toggle() { return false; },
    contains: () => false}});
const els = {};
global.document = {documentElement: {dataset: {}},
  getElementById: id => (id === "gap-only" || id === "graph-req") ? null
    : (els[id] || (els[id] = el())),
  querySelectorAll: () => [], querySelector: () => null};
global.localStorage = {getItem: () => null, setItem() {}};
global.matchMedia = () => ({matches: false});
global.location = {hash: ""};
global.window = {addEventListener() {}, scrollTo() {}};
global.addEventListener = () => {};
const html = fs.readFileSync(process.argv[2], "utf-8");
const script = html.split("<script>")[1].split("</script>")[0];
console.log(eval(script + `
;(() => {
  const names = ["ログイン画面","ホーム画面","一覧画面","詳細画面","編集画面",
    "確認画面","完了画面","設定画面","ヘルプ画面","管理画面","監査ログ画面"];
  const idx = Object.fromEntries(names.map((s, i) => [s, i]));
  const trans = [["ログイン画面","ホーム画面","ログイン"],
    ["ホーム画面","一覧画面","メニュー"],["ホーム画面","設定画面","メニュー"],
    ["ホーム画面","ヘルプ画面","ヘルプ"],["一覧画面","詳細画面","選択"],
    ["詳細画面","編集画面","編集"],["詳細画面","一覧画面","戻る"],
    ["編集画面","確認画面","確認"],["編集画面","詳細画面","キャンセル"],
    ["確認画面","完了画面","登録"],["確認画面","編集画面","修正"],
    ["完了画面","ホーム画面","トップへ"],["設定画面","ホーム画面","戻る"],
    ["ヘルプ画面","ヘルプ画面","再読み込み"],
    ["管理画面","監査ログ画面","監査"],["監査ログ画面","管理画面","戻る"]];
  const scr = items.find(i => prefix(i.id) === "SCR");
  const saved = scr.transitions;
  scr.transitions = [];
  const menuWithout = commonMenu();
  scr.transitions = saved;
  // Review cases (#658): a completion screen with only incoming
  // transitions, and a mutual transition written by title one
  // way and by ID the other.
  const fake = [
    {id: "SCR-X-000", title: "入口画面", transitions: [{on: "進む", to: "一覧画面"}]},
    {id: "SCR-X-001", title: "一覧画面", transitions: [{on: "選択", to: "詳細画面"}]},
    {id: "SCR-X-002", title: "詳細画面",
     transitions: [{on: "戻る", to: "SCR-X-001"}, {on: "登録", to: "完了画面"}]},
    {id: "SCR-X-003", title: "完了画面", transitions: []}];
  items.push(...fake);
  const mutual = diagramFor(fake[1]);
  const incomingOnly = diagramFor(fake[3]);
  items.splice(items.length - fake.length, fake.length);
  // Two screens sharing one title, addressed by ID, stay two
  // nodes with the ID in their labels.
  const dup = [
    {id: "SCR-Y-001", title: "注文内容確認および配送先変更画面", transitions: [{on: "進む", to: "SCR-Y-002"}]},
    {id: "SCR-Y-002", title: "注文内容確認および配送先変更画面", transitions: [{on: "戻る", to: "SCR-Y-001"}]}];
  items.push(...dup);
  const dupDiagram = diagramFor(dup[0]);
  const dupGraph = screenGraph();
  items.splice(items.length - dup.length, dup.length);
  return JSON.stringify({
    sample: screenSvg(names,
      trans.map(([f, t, l]) => ({from: idx[f], to: idx[t], label: l}))),
    page: screensPage(),
    menu: commonMenu(),
    menuWithout,
    graph: screenGraph(),
    item: diagramFor(scr),
    mutual, incomingOnly, dupDiagram, dupGraph,
  });
})()`));
""", encoding="utf-8")

_e658 = tmp / "screen658-example"
shutil.copytree(EXAMPLE, _e658, ignore=shutil.ignore_patterns("__pycache__", "html"))
_pages658 = None
if _node658:
    _rh658 = run(BLD / "build_html.py", _e658 / "specs")
    _page658 = _e658 / "specs/html/index.html"
    if _rh658.returncode == 0 and _page658.is_file():
        _rn658 = subprocess.run([_node658, str(_harness658), str(_page658)],
                               capture_output=True, text=True)
        if _rn658.returncode == 0:
            try:
                _pages658 = json.loads(_rn658.stdout)
            except ValueError:
                _pages658 = None
        else:
            print("  node render failed:", _rn658.stderr[-300:])
if _pages658 is None or _pages642 is None:
    check("658 layered screen diagram (node unavailable, structural only)",
          _node658 is None
          and "function screenSvg" in (BLD / "build_html.py").read_text(encoding="utf-8"))
else:
    _sample658 = _pages658["sample"]
    _pos658 = _boxes658 = _boxes642(_sample658)
    check("658 screen diagram layers run top to bottom from the entry screen",
          len(_pos658) == 11
          # main chain ログイン->ホーム->一覧->詳細->編集->確認->完了
          # descends layer by layer
          and [_pos658[i][1] for i in (0, 1, 2, 3, 4, 5, 6)]
              == sorted(_pos658[i][1] for i in (0, 1, 2, 3, 4, 5, 6))
          and len({_pos658[i][1] for i in (0, 1, 2, 3, 4, 5, 6)}) == 7
          # 設定 and ヘルプ share 一覧's layer; the unreachable
          # 管理<->監査ログ cycle sits in one final layer
          and _pos658[7][1] == _pos658[2][1] and _pos658[8][1] == _pos658[2][1]
          and _pos658[9][1] == _pos658[10][1] > _pos658[6][1]
          # the five returns （詳細->一覧, 編集->詳細, 確認->編集,
          # 完了->ホーム, 設定->ホーム) are dashed
          and _sample658.count("stroke-dasharray") == 5
          and "layered-diagram" in _sample658,
          str(_pos658))
    check("658 screen diagram labels and boxes do not overlap",
          _clean642(_sample658) and len(_labels642(_sample658)) == 16)
    check("658 whole-system screen page and menu entry exist",
          "画面遷移図" in _pages658["page"]
          and "layered-diagram" in _pages658["page"]
          and 'href="#_screens"' in _pages658["menu"]
          and 'href="#_screens"' not in _pages658["menuWithout"]
          and _pages658["graph"]["nodes"][0].startswith("ログイン画面")
          and "SCR-AUTH-001" in _pages658["graph"]["nodes"][0]
          and len(_pages658["graph"]["edges"]) == 3)
    check("658 per-screen diagram is layered with its destinations below",
          "layered-diagram" in _pages658["item"]
          and len(_boxes642(_pages658["item"])) == 4
          and _clean642(_pages658["item"]))
    _mut658 = _boxes642(_pages658["mutual"])
    check("658 mutual transition keeps the overview order on the item page",
          # 入口 above, then 一覧 (this screen), then 詳細 below;
          # 詳細->一覧 written by ID joins the same node and is
          # the one dashed return
          len(_mut658) == 3
          and _mut658[0][1] < _mut658[1][1] < _mut658[2][1]
          and _pages658["mutual"].count("stroke-dasharray") == 1
          and _clean642(_pages658["mutual"]),
          str(_mut658))
    _inc658 = _boxes642(_pages658["incomingOnly"])
    check("658 a screen with only incoming transitions still gets a diagram",
          len(_inc658) == 2 and _inc658[0][1] < _inc658[1][1]
          and _clean642(_pages658["incomingOnly"]),
          str(_inc658))
    check("658 screens sharing a title stay separate nodes",
          len(_boxes642(_pages658["dupDiagram"])) == 2
          and "（SCR-Y-001）" in _pages658["dupDiagram"]
          and "（SCR-Y-002）" in _pages658["dupDiagram"]
          and sum("SCR-Y-001" in n for n in _pages658["dupGraph"]["nodes"]) == 1
          and sum("SCR-Y-002" in n for n in _pages658["dupGraph"]["nodes"]) == 1
          and _clean642(_pages658["dupDiagram"]))

# 291. Issue #660: job diagrams use the longest dependency
# chain across all jobs, but show only the immediate neighbours
# on each item page. Shortcuts must keep the global layer gap.
_node660 = shutil.which("node")
_harness660 = tmp / "html-job660-harness.js"
_harness660.write_text(
    _harness658.read_text(encoding="utf-8").split("console.log(eval", 1)[0] + r"""
console.log(eval(script + `
;(() => {
  const dep = (job_ref, wait_for) => ({job_ref, wait_for});
  const job = (name, job_dependencies) =>
    ({id: "JOB-X-" + name, title: "ジョブ" + name, job_dependencies});
  const fake = [
    job("A", []),
    job("B", [dep("JOB-X-A", "A完了")]),
    job("C", [dep("JOB-X-B", "B完了")]),
    job("D", [dep("JOB-X-C", "C完了"), dep("JOB-X-A", "A完了")]),
    job("E", [dep("JOB-X-B", "分岐")]),
    job("F", [dep("JOB-X-G", "循環"), dep("JOB-X-999", "先行")]),
    job("G", [dep("JOB-X-F", "戻り")]),
    job("H", [dep("JOB-X-H", "再実行"), dep("JOB-X-H", "再実行"),
      null, {}, "invalid", {job_ref: []}, {job_ref: ""}]),
    job("I", []),
    job("J", {job_ref: "JOB-X-A"}),
  ];
  items.push(...fake);
  return JSON.stringify(Object.fromEntries(fake.map(i =>
    [i.id, diagramFor(i)])));
})()`));
""", encoding="utf-8")
_pages660 = None
if _node660 and _page658.is_file():
    _rn660 = subprocess.run([_node660, str(_harness660), str(_page658)],
                            capture_output=True, text=True)
    if _rn660.returncode == 0:
        try:
            _pages660 = json.loads(_rn660.stdout)
        except ValueError:
            _pages660 = None
    else:
        print("  node render failed:", _rn660.stderr[-300:])
if _pages660 is None or _pages642 is None:
    _src660 = (BLD / "build_html.py").read_text(encoding="utf-8")
    check("660 layered job diagram (node unavailable, structural only)",
          _node660 is None
          and "function jobGraph()" in _src660
          and "layeredLayers(graph.nodes, graph.edges, -1, true)" in _src660
          and "indices.map(i => layer[i])" in _src660)
else:
    def _positions660(name):
        svg = _pages660["JOB-X-" + name]
        ids = re.findall(r'<g><title>[^<]*(JOB-X-[A-Z0-9]+)[^<]*</title>', svg)
        return dict(zip(ids, _boxes642(svg)))

    _a660, _b660, _c660, _d660, _e660 = (
        _positions660(name) for name in "ABCDE")
    check("660 job chain and branch use global top-to-bottom layers",
          set(_b660) == {"JOB-X-" + name for name in "ABCE"}
          and _b660["JOB-X-A"][1] < _b660["JOB-X-B"][1]
          < _b660["JOB-X-C"][1] == _b660["JOB-X-E"][1]
          and set(_c660) == {"JOB-X-" + name for name in "BCD"}
          and _c660["JOB-X-B"][1] < _c660["JOB-X-C"][1] < _c660["JOB-X-D"][1]
          and set(_d660) == {"JOB-X-" + name for name in "ACD"}
          and _d660["JOB-X-A"][1] < _d660["JOB-X-C"][1] < _d660["JOB-X-D"][1]
          and _d660["JOB-X-C"][1] - _d660["JOB-X-A"][1]
          == 2 * (_d660["JOB-X-D"][1] - _d660["JOB-X-C"][1]))
    check("660 job with only successors has a diagram",
          set(_a660) == {"JOB-X-" + name for name in "ABD"}
          and _a660["JOB-X-A"][1] < _a660["JOB-X-B"][1] < _a660["JOB-X-D"][1]
          and "layered-diagram" in _pages660["JOB-X-A"])
    check("660 cyclic dependencies share a layer and missing IDs are drawn",
          all(set(_positions660(name)) == {"JOB-X-F", "JOB-X-G", "JOB-X-999"}
              if name == "F" else set(_positions660(name)) == {"JOB-X-F", "JOB-X-G"}
              for name in "FG")
          and _positions660("F")["JOB-X-999"][1] < _positions660("F")["JOB-X-F"][1]
          and all(_positions660(name)["JOB-X-F"][1] == _positions660(name)["JOB-X-G"][1]
                  for name in "FG"))
    check("660 self dependency, duplicate and malformed rows are safe",
          set(_positions660("H")) == {"JOB-X-H"}
          and len(_labels642(_pages660["JOB-X-H"])) == 1
          and not _pages660["JOB-X-I"] and not _pages660["JOB-X-J"])
    check("660 job diagram labels and boxes do not overlap",
          all(_clean642(svg) for svg in _pages660.values() if svg))

# 292. Digest open questions and approval tables grouped by type
# (issue #662): count questions separately from items and retain
# each item's links, status and coverage notes in its own group.
if True:
    _out662 = tmp / "digest662.html"
    _r662 = run(BLD / "build_html.py", EXAMPLE / "specs", _out662)
    _html662 = _out662.read_text(encoding="utf-8") if _out662.exists() else ""
    check("662 digest shares type grouping and preserves table styling",
          _r662.returncode == 0
          and "digestGrouped(questioned" in _html662
          and "digestGrouped(pending, group => tableHtml" in _html662
          and "TYPE_ORDER.filter(t => groups[t])" in _html662
          and 'group.map(renderRow).join("")' in _html662
          and ".table-scroll-hint.show{display:block}" in _html662
          and ".table-wrap { overflow-x:visible; }" in _html662)
    _node662 = shutil.which("node")
    if not _node662:
        check("662 grouped digest rendering (node unavailable, structural only)",
              "未決事項${group.reduce((n, i) => n + i.open_questions.length, 0)}件" in _html662
              and '<td data-label="確認ポイント">' in _html662
              and "検証エラー・警告の件数は" in _html662)
    else:
        _harness662 = tmp / "html-digest662-harness.js"
        _harness662.write_text(r"""
const fs = require("fs");
const el = () => ({addEventListener() {}, textContent: "", innerHTML: "", value: "",
  dataset: {}, style: {},
  classList: {add() {}, remove() {}, toggle() { return false; },
    contains: () => false}});
const els = {};
global.document = {documentElement: {dataset: {}},
  getElementById: id => els[id] || (els[id] = el()),
  querySelectorAll: () => [], querySelector: () => null};
global.localStorage = {getItem: () => null, setItem() {}};
global.matchMedia = () => ({matches: false});
global.location = {hash: ""};
global.window = {addEventListener() {}, scrollTo() {}};
global.addEventListener = () => {};
const html = fs.readFileSync(process.argv[2], "utf-8");
const script = html.split("<script>")[1].split("</script>")[0];
console.log(eval(script + `
;(() => {
  const fake = [
    {id: "ZZZ-X-001", title: "未知の種類", status: "draft", open_questions: ["未知の質問"]},
    {id: "TEST-X-001", title: "テスト", status: "review", suspect: ["SPEC-X-001"]},
    {id: "SPEC-X-001", title: "仕様", status: "review", open_questions: ["仕様の質問"],
      links: {downstream: ["TEST-X-001"]}},
    {id: "REQ-X-002", title: "要件2", status: "draft", open_questions: ["質問3"]},
    {id: "REQ-X-001", title: "要件1", status: "draft",
      open_questions: ["質問1", "質問2 <確認>"], links: {downstream: ["SPEC-X-001"]}},
  ];
  items.splice(0, items.length, ...fake);
  for (const i of fake) byId[i.id] = i;
  const multiple = digestPage();
  items.splice(0, items.length, fake[4]);
  const single = digestPage();
  items.length = 0;
  return JSON.stringify({multiple, single, empty: digestPage()});
})()`));
""", encoding="utf-8")
        _rn662 = subprocess.run([_node662, str(_harness662), str(_out662)],
                                capture_output=True, text=True)
        try:
            _pages662 = json.loads(_rn662.stdout)
        except ValueError:
            _pages662 = {"multiple": "", "single": "", "empty": ""}
        _q662 = _pages662["multiple"].split("<h3>⚠ 未決事項（5件）</h3>", 1)[-1].split("</section>", 1)[0]
        check("662 open question groups count questions and retain item lists",
              _rn662.returncode == 0
              and re.findall(r"<h4>(.*?)</h4>", _q662) ==
                  ["要件（未決事項3件）", "機能仕様（未決事項1件）", "ZZZ（未決事項1件）"]
              and '<a href="#REQ-X-001">要件1（REQ-X-001）</a></p><ul><li>質問1</li><li>質問2 &lt;確認&gt;</li></ul>' in _q662
              and '<a href="#REQ-X-002">要件2（REQ-X-002）</a></p><ul><li>質問3</li></ul>' in _q662
              and '<a href="#SPEC-X-001">仕様（SPEC-X-001）</a></p><ul><li>仕様の質問</li></ul>' in _q662
              and '<a href="#ZZZ-X-001">未知の種類（ZZZ-X-001）</a></p><ul><li>未知の質問</li></ul>' in _q662,
              _rn662.stderr[-300:])
        _a662 = _pages662["multiple"].split("<h3>承認対象と影響範囲</h3>", 1)[-1].split("</section>", 1)[0]
        _tables662 = re.findall(r'<h4>(.*?)</h4>.*?<table class="table-compare">(.*?)</table>', _a662)
        check("662 approval tables split by type in menu order with counts",
              [heading for heading, table in _tables662] ==
                  ["要件（2件）", "機能仕様（1件）", "テスト仕様（1件）", "ZZZ（1件）"]
              and [table.count("<tr><td") for heading, table in _tables662] == [2, 1, 1, 1]
              and all("<th>項目</th><th>状態</th><th>下流</th><th>確認ポイント</th>" in table
                      for heading, table in _tables662)
              and [re.findall(r'<td data-label="項目"><a href="#([^"]+)"', table)
                   for heading, table in _tables662] ==
                  [["REQ-X-001", "REQ-X-002"], ["SPEC-X-001"], ["TEST-X-001"], ["ZZZ-X-001"]])
        check("662 approval tables keep downstream, statuses, notes and footer",
              '<td data-label="下流"><a href="#SPEC-X-001">仕様（SPEC-X-001）</a></td>' in _a662
              and '<td data-label="状態"><span class="badge draft">' in _a662
              and '<td data-label="状態"><span class="badge review">' in _a662
              and "要再確認の印（suspect）が付いています" in _a662
              and "未決事項が残っているため承認対象から外れます" in _a662
              and "仕様直下のテスト到達は「下書きのみ」です（カバーの欠け）" in _a662
              and "未決事項が残っているため承認対象から外れます<br>テスト到達は「下書きのみ」です（カバーの欠け）" in _a662
              and _a662.count("検証エラー・警告の件数は") == 1
              and _a662.rindex("</table>") < _a662.index("検証エラー・警告の件数は"))
        check("662 single groups keep headings and empty digest stays unchanged",
              "<h4>要件（未決事項2件）</h4>" in _pages662["single"]
              and '<h3>承認対象と影響範囲</h3><h4>要件（1件）</h4>' in _pages662["single"]
              and "確認が必要なものは今のところありません。" in _pages662["empty"]
              and "<h4>" not in _pages662["empty"])


# 293. Issue #666: make essential requirement hearing viewpoints,
# provisional assumptions and the implementation session explicit.
_as666 = (SKILLS / "tora-author/SKILL.md").read_text(encoding="utf-8")
_hr666 = (SKILLS / "tora-author/references/hearing.md").read_text(encoding="utf-8")
_sec2_666 = section(_as666, "### 2. ヒアリングする")
_common666 = section(_hr666, "## 共通")
_nfr666 = section(_hr666, "## 非機能要件")
_summary666 = section(_hr666, "## ヒアリング結果の提示")
check("666 hearing questions and options",
      "質問は一度に3問程度までとし、難しい判断は1つずつ聞く" in _hr666
      and "関連する単純な事実確認は、2〜3点までまとめて聞いてよい" in _hr666
      and "選択肢がある場合は、選ぶと何が変わるかを添えて示す" in _hr666
      and "選択肢がある場合は、それぞれを示す" in _sec2_666)
check("666 essential requirement hearing viewpoints",
      "扱う情報と例外時の扱いを必ず確認し、非機能要件の要否も確認する" in _sec2_666
      and "対象ユーザー・扱う情報・例外時の扱い・対象外とする範囲を必ず確認する" in _common666
      and "資料や既に得た回答から分かる点は聞き直さない" in _common666
      and "利用者が避けたいこと" in _common666
      and "要件のヒアリングでも非機能要件の要否を確認する" in _nfr666
      and "性能・可用性・セキュリティ・アクセシビリティ・運用保守・移行" in _nfr666)
check("666 hearing summary and implementation handoff",
      "回答をもとに要件の案と未決事項を整理する" in _summary666
      and "仮の前提: 判断できない点について" in _summary666
      and "確定事項と区別して明記し、未決定・不足にも判断が必要な点を残す" in _summary666
      and "判断できない点に置く仮の前提" in _sec2_666
      and "手順2のヒアリング結果の要点も含め" in _as666
      and "未決定・不足、仮の前提、要件に上げない要望）と、質問と回答、矛盾点検の結果を消さない" in _hr666
      and "要件の確定はユーザーの承認（手順8）を経て行い、実装へ進む場合は新しいセッションで承認済みの要件をもとに始める" in section(_as666, "### 9. 報告する"))


# 294. Previous/next item links (issue #668): reading order is
# the menu/home type order with ID order within a type, across
# all items, in both the generated Markdown and the viewing
# HTML; the first/last item lacks that side, and the neighbour's
# type is named so a type boundary is visible.
if True:
    _md668 = EXAMPLE / "specs" / "markdown"
    _first668 = (_md668 / "requirements/auth/REQ-AUTH-001.md").read_text(encoding="utf-8")
    _last668 = (_md668 / "policies/POL-0001.md").read_text(encoding="utf-8")
    _bound668 = (_md668 / "specifications/common/auth/SPEC-AUTH-002.md").read_text(encoding="utf-8")
    check("668 markdown prev/next at the ends and across a type boundary",
          _first668.count("→ 次の仕様書（要件）: [連続失敗したアカウントを一時的にロックする（REQ-AUTH-002）](REQ-AUTH-002.md)") == 2
          and "前の仕様書" not in _first668
          and _last668.count("← 前の仕様書（テスト仕様）:") == 2
          and "次の仕様書" not in _last668
          and "← 前の仕様書（機能仕様）: [ログイン処理の振る舞い（SPEC-AUTH-001）](SPEC-AUTH-001.md)"
              "　｜　→ 次の仕様書（業務フロー）: [アカウントロック対応フロー（FLOW-AUTH-001）](../../../flows/auth/FLOW-AUTH-001.md)" in _bound668)
    _links668 = re.findall(r"\]\(([^)]+\.md)\)", _bound668)
    check("668 markdown prev/next relative links resolve",
          all((_md668 / "specifications/common/auth" / _l).resolve().exists()
              for _l in _links668 if "flows/auth" in _l or _l == "SPEC-AUTH-001.md"))
    _out668 = tmp / "prev-next668.html"
    _r668 = run(BLD / "build_html.py", EXAMPLE / "specs", _out668)
    _html668 = _out668.read_text(encoding="utf-8") if _out668.exists() else ""
    check("668 html prev/next structure and print hiding",
          _r668.returncode == 0
          and "function prevNextNav(item, foot)" in _html668
          and ".home-switch, .prev-next { display:none !important; }" in _html668)
    _node668 = shutil.which("node")
    if not _node668:
        check("668 html prev/next rendering (node unavailable, structural only)",
              "readingOrder.indexOf(item)" in _html668
              and 'aria-label="前後の仕様書"' in _html668)
    else:
        _harness668 = tmp / "html-prev-next668-harness.js"
        _harness668.write_text(r"""
const fs = require("fs");
const el = () => ({addEventListener() {}, textContent: "", innerHTML: "", value: "",
  dataset: {}, style: {},
  classList: {add() {}, remove() {}, toggle() { return false; },
    contains: () => false}});
const els = {};
global.document = {documentElement: {dataset: {}},
  getElementById: id => els[id] || (els[id] = el()),
  querySelectorAll: () => [], querySelector: () => null};
global.localStorage = {getItem: () => null, setItem() {}};
global.matchMedia = () => ({matches: false});
global.location = {hash: ""};
global.window = {addEventListener() {}, scrollTo() {}};
global.addEventListener = () => {};
const html = fs.readFileSync(process.argv[2], "utf-8");
const script = html.split("<script>")[1].split("</script>")[0];
console.log(eval(script + `
;(() => JSON.stringify({
  order: readingOrder.map(i => i.id),
  first: itemPage(readingOrder[0]),
  last: itemPage(readingOrder[readingOrder.length - 1]),
  bound: itemPage(byId["SPEC-AUTH-002"]),
  menu: (renderMenu(), document.getElementById("menu").innerHTML),
}))()`));
""", encoding="utf-8")
        _rn668 = subprocess.run([_node668, str(_harness668), str(_out668)],
                                capture_output=True, text=True)
        try:
            _pages668 = json.loads(_rn668.stdout)
        except ValueError:
            _pages668 = {"order": [], "first": "", "last": "", "bound": ""}
        check("668 html reading order matches menu type order, ID within type",
              _rn668.returncode == 0
              and _pages668["order"][:3] == ["REQ-AUTH-001", "REQ-AUTH-002", "SPEC-AUTH-001"]
              and _pages668["order"][-1] == "POL-0001"
              and len(_pages668["order"]) == 29,
              _rn668.stderr[-300:])
        check("668 menu order matches the prev/next reading order",
              [i for i in re.findall(r'data-id="([^"]+)"', _pages668.get("menu", ""))
               if i and not i.startswith("_")] == _pages668["order"])
        check("668 html prev/next at the ends and across a type boundary",
              _pages668["first"].count('class="pn-next" href="#REQ-AUTH-002"') == 2
              and "pn-prev" not in _pages668["first"]
              and _pages668["last"].count('class="pn-prev"') == 2
              and "pn-next" not in _pages668["last"]
              and 'class="pn-prev" href="#SPEC-AUTH-001"' in _pages668["bound"]
              and 'class="pn-next" href="#FLOW-AUTH-001"' in _pages668["bound"]
              and "← 前の仕様書（機能仕様）" in _pages668["bound"]
              and "→ 次の仕様書（業務フロー）" in _pages668["bound"])

# 295. Design rules on the frontend basic design (issue #670):
# DES design_rules carry target/rule plus optional token references
# and rationale; unknown tokens are a validation error, the field
# is optional for existing items, and Markdown/HTML/context/
# impact/semantic-prep all surface the rules and their tokens.
if True:
    _md670 = (EXAMPLE / "specs/markdown/designs/frontend/DES-AUTH-002.md").read_text(encoding="utf-8")
    check("670 markdown design rules table",
          "## デザインの決まり\n| 対象 | 決まり | 参照トークン | 理由 |" in _md670
          and "| エラー表示 | 入力欄の直上にエラーメッセージを出し、エラー表示色だけに頼らず文言でも誤りを示す | エラー表示色 |" in _md670)
    _c670 = tmp / "design-rules670"
    shutil.copytree(EXAMPLE, _c670, ignore=shutil.ignore_patterns("__pycache__"))
    _f670 = _c670 / "specs/yaml/designs/frontend/DES-AUTH-002.yaml"
    _orig670 = _f670.read_text(encoding="utf-8")
    _f670.write_text(_orig670.replace("tokens: [エラー表示色]", "tokens: [未知の色]"), encoding="utf-8")
    _r670 = run(VAL / "validate.py", _c670 / "specs")
    check("670 unknown design token is a validation error",
          _r670.returncode == 1
          and "DES-AUTH-002: design_rules references unknown design token 未知の色" in _r670.stdout,
          _r670.stdout[-300:])
    _f670.write_text(_orig670.replace("    rule: 入力欄の直上に", "    xrule: 入力欄の直上に", 1), encoding="utf-8")
    _r670 = run(VAL / "validate.py", _c670 / "specs")
    check("670 design rule without rule is a schema error",
          _r670.returncode == 1 and "schema" in _r670.stdout and "design_rules" in _r670.stdout,
          _r670.stdout[-300:])
    _start670 = _orig670.index("design_rules:\n")
    _end670 = _orig670.index("decisions: []")
    _f670.write_text(_orig670[:_start670] + _orig670[_end670:], encoding="utf-8")
    _r670 = run(VAL / "validate.py", _c670 / "specs")
    check("670 design_rules is optional for existing items",
          _r670.returncode == 0 and "0 errors" in _r670.stdout,
          _r670.stdout[-300:])
    _ctx670 = run(BLD / "context.py", EXAMPLE / "specs", "SCR-AUTH-001")
    _imp670 = run(VAL / "impact.py", EXAMPLE / "specs", "--registry", "design", "エラー表示色")
    _sem670 = run(SKILLS / "tora-implement/scripts/semantic_prep.py",
                  EXAMPLE / "specs", EXAMPLE, "DES-AUTH-002")
    check("670 context, impact and semantic prep surface design tokens",
          _ctx670.returncode == 0 and "### デザイントークン" in _ctx670.stdout
          and "- エラー表示色: kind: 色、value: #B3261E" in _ctx670.stdout
          and _imp670.returncode == 0
          and "direct references (via design_rules):" in _imp670.stdout
          and "DES-AUTH-002" in _imp670.stdout
          and _sem670.returncode == 0
          and "- [design] エラー表示色:" in _sem670.stdout
          and "references 3 [design] values" not in _sem670.stdout)
    _guide670 = (SKILLS / "tora-author/references/writing-design.md").read_text(encoding="utf-8")
    _tmpl670 = (SKILLS / "tora-author/templates/design.yaml").read_text(encoding="utf-8")
    _schema670 = json.loads((SKILLS / "tora-project-init/assets/scaffold/specs/yaml/_schemas/design.schema.json").read_text(encoding="utf-8"))
    check("670 guide, template and schema carry design_rules",
          "## デザインの決まり" in _guide670 and "design_rules" in _guide670
          and "# design_rules:" in _tmpl670
          and _schema670["properties"]["design_rules"]["items"]["required"] == ["target", "rule"])
    _out670 = tmp / "design-rules670.html"
    _r670 = run(BLD / "build_html.py", EXAMPLE / "specs", _out670)
    _html670 = _out670.read_text(encoding="utf-8") if _out670.exists() else ""
    _node670 = shutil.which("node")
    if not _node670:
        check("670 html design rules rendering (node unavailable, structural only)",
              _r670.returncode == 0 and 'design_rules:"デザインの決まり"' in _html670
              and 'design_rules:{target:"対象",rule:"決まり",tokens:"参照トークン",rationale:"理由"}' in _html670)
    else:
        _harness670 = tmp / "html-design-rules670-harness.js"
        _harness670.write_text(r"""
const fs = require("fs");
const el = () => ({addEventListener() {}, textContent: "", innerHTML: "", value: "",
  dataset: {}, style: {},
  classList: {add() {}, remove() {}, toggle() { return false; },
    contains: () => false}});
const els = {};
global.document = {documentElement: {dataset: {}},
  getElementById: id => els[id] || (els[id] = el()),
  querySelectorAll: () => [], querySelector: () => null};
global.localStorage = {getItem: () => null, setItem() {}};
global.matchMedia = () => ({matches: false});
global.location = {hash: ""};
global.window = {addEventListener() {}, scrollTo() {}};
global.addEventListener = () => {};
const html = fs.readFileSync(process.argv[2], "utf-8");
const script = html.split("<script>")[1].split("</script>")[0];
console.log(eval(script + `;itemPage(byId["DES-AUTH-002"])`));
""", encoding="utf-8")
        _rn670 = subprocess.run([_node670, str(_harness670), str(_out670)],
                                capture_output=True, text=True)
        check("670 html design rules table rendering",
              _r670.returncode == 0 and _rn670.returncode == 0
              and "デザインの決まり" in _rn670.stdout
              and '<th>対象</th><th>決まり</th><th>参照トークン</th><th>理由</th>' in _rn670.stdout
              and "エラー表示色" in _rn670.stdout,
              _rn670.stderr[-300:])

# 296. Screen rules (issue #672): SCR screen_rules group screen-
# specific operation/display/appearance/state rules with per-
# category ids, so the overview can stay purpose-only. The field
# is optional, bad categories/ids/text are validation errors,
# and Markdown/HTML/context/semantic-prep surface the rules.
if True:
    _md672 = (EXAMPLE / "specs/markdown/specifications/frontend/auth/SCR-AUTH-001.md").read_text(encoding="utf-8")
    check("672 markdown screen rules grouped by category",
          "## 概要\n\nメールアドレスとパスワードを入力し、ログインを実行する画面。\n" in _md672
          and "## 画面の決まり\n### 操作\n- **OP1**:" in _md672
          and "### 表示\n- **DP1**:" in _md672
          and "### 見た目\n- **AP1**:" in _md672
          and "### 状態\n- **ST1**:" in _md672)
    _c672 = tmp / "screen-rules672"
    shutil.copytree(EXAMPLE, _c672, ignore=shutil.ignore_patterns("__pycache__"))
    _f672 = _c672 / "specs/yaml/specifications/frontend/auth/SCR-AUTH-001.yaml"
    _orig672 = _f672.read_text(encoding="utf-8")
    _cases672 = [
        ("unknown category", _orig672.replace("  operation:\n", "  layout:\n", 1),
         "screen_rules category 'layout' must be one of"),
        ("wrong id sequence", _orig672.replace("id: ST1", "id: ST2", 1),
         "screen_rules ST2: id must be ST1"),
        ("explicit null", _orig672[:_orig672.index("screen_rules:\n")]
         + "screen_rules: null\n"
         + _orig672[_orig672.index("transitions:\n"):],
         "screen_rules must be a mapping"),
        ("missing text", _orig672.replace("text: メールアドレスとパスワードの両方が", "xtext: メールアドレスとパスワードの両方が", 1),
         "screen_rules"),
        ("flat list", _orig672[:_orig672.index("screen_rules:\n")]
         + "screen_rules:\n  - { id: OP1, text: 平たい規則 }\n"
         + _orig672[_orig672.index("transitions:\n"):],
         "screen_rules must be grouped by category"),
    ]
    for _name672, _txt672, _needle672 in _cases672:
        _f672.write_text(_txt672, encoding="utf-8")
        _r672 = run(VAL / "validate.py", _c672 / "specs")
        check(f"672 screen_rules {_name672} is a validation error",
              _r672.returncode == 1 and _needle672 in _r672.stdout,
              _r672.stdout[-300:])
    _start672 = _orig672.index("screen_rules:\n")
    _end672 = _orig672.index("transitions:\n")
    _f672.write_text(_orig672[:_start672] + _orig672[_end672:], encoding="utf-8")
    _r672 = run(VAL / "validate.py", _c672 / "specs")
    check("672 screen_rules is optional for existing items",
          _r672.returncode == 0 and "0 errors" in _r672.stdout,
          _r672.stdout[-300:])
    _ctx672 = run(BLD / "context.py", EXAMPLE / "specs", "SCR-AUTH-001")
    _sem672 = run(SKILLS / "tora-implement/scripts/semantic_prep.py",
                  EXAMPLE / "specs", EXAMPLE, "SCR-AUTH-001")
    check("672 context and semantic prep surface screen rules",
          _ctx672.returncode == 0 and "screen_rules:" in _ctx672.stdout
          and "id: OP1" in _ctx672.stdout
          and _sem672.returncode == 0 and "screen_rules:" in _sem672.stdout
          and "id: DP1" in _sem672.stdout)
    _guide672 = (SKILLS / "tora-author/references/writing-specification.md").read_text(encoding="utf-8")
    _tmpl672 = (SKILLS / "tora-author/templates/screen.yaml").read_text(encoding="utf-8")
    _schema672 = json.loads((SKILLS / "tora-project-init/assets/scaffold/specs/yaml/_schemas/screen.schema.json").read_text(encoding="utf-8"))
    check("672 guide, template and schema carry screen_rules",
          "概要（description）には、何のための画面かだけ" in _guide672
          and "配置は独立した分類にしない" in _guide672
          and "# screen_rules:" in _tmpl672
          and list(_schema672["properties"]["screen_rules"]["properties"])
              == ["operation", "display", "appearance", "state"]
          and _schema672["properties"]["screen_rules"]["additionalProperties"] is False)
    _out672 = tmp / "screen-rules672.html"
    _r672 = run(BLD / "build_html.py", EXAMPLE / "specs", _out672)
    _html672 = _out672.read_text(encoding="utf-8") if _out672.exists() else ""
    _node672 = shutil.which("node")
    if not _node672:
        check("672 html screen rules rendering (node unavailable, structural only)",
              _r672.returncode == 0 and 'screen_rules:"画面の決まり"' in _html672
              and 'SCREEN_RULE_GROUP = {operation:"操作",display:"表示",appearance:"見た目",state:"状態"}' in _html672)
    else:
        _harness672 = tmp / "html-screen-rules672-harness.js"
        _harness672.write_text(r"""
const fs = require("fs");
const el = () => ({addEventListener() {}, textContent: "", innerHTML: "", value: "",
  dataset: {}, style: {},
  classList: {add() {}, remove() {}, toggle() { return false; },
    contains: () => false}});
const els = {};
global.document = {documentElement: {dataset: {}},
  getElementById: id => els[id] || (els[id] = el()),
  querySelectorAll: () => [], querySelector: () => null};
global.localStorage = {getItem: () => null, setItem() {}};
global.matchMedia = () => ({matches: false});
global.location = {hash: ""};
global.window = {addEventListener() {}, scrollTo() {}};
global.addEventListener = () => {};
const html = fs.readFileSync(process.argv[2], "utf-8");
const script = html.split("<script>")[1].split("</script>")[0];
console.log(eval(script + `;itemPage(byId["SCR-AUTH-001"])`));
""", encoding="utf-8")
        _rn672 = subprocess.run([_node672, str(_harness672), str(_out672)],
                                capture_output=True, text=True)
        check("672 html screen rules grouped rendering",
              _r672.returncode == 0 and _rn672.returncode == 0
              and "画面の決まり" in _rn672.stdout
              and "<h4>操作</h4>" in _rn672.stdout
              and "<h4>表示</h4>" in _rn672.stdout
              and "<h4>見た目</h4>" in _rn672.stdout
              and "<h4>状態</h4>" in _rn672.stdout
              and "OP1" in _rn672.stdout and "DP1" in _rn672.stdout
              and "AP1" in _rn672.stdout and "ST1" in _rn672.stdout,
              _rn672.stderr[-300:])

# 297. Poster as a concept diagram (issue #674): the project
# overview poster guide tells authors to draw actors/system/
# outside as a scene with flow, keep text to names and short
# labels, and avoid slide-like title/frame/bullet layouts.
# change-flows carries the same short form in both flows.
if True:
    _as674 = (SKILLS / "tora-author" / "SKILL.md").read_text(encoding="utf-8")
    _cf674 = (SKILLS / "tora-router" / "references" / "change-flows.md").read_text(encoding="utf-8")
    _new674 = _cf674.split("## 新規作成", 1)[1].split("\n## ", 1)[0]
    _add674 = _cf674.split("## 機能追加", 1)[1].split("\n## ", 1)[0]
    check("674 poster concept diagram guide",
          "ポスターは概念図として描き、要件に登場する利用者・システム・外部がどう関わるかを場面と流れの絵で見せる" in _as674
          and "絵の中心は「誰が、何をして、何が返ってくるか」とし、矢印と配置で関係が読めるようにする" in _as674
          and "文字は最小限とし、名前と短いラベルだけを載せ、説明文や箇条書きは載せない" in _as674
          and "タイトルと枠と箇条書きを並べたスライド風の構成にはしない" in _as674
          and "対象外や制約は、絵の脇に小さく添える程度にする" in _as674
          and "概念図として描き" in _new674
          and "概念図として描き" in _add674)

# 298. Review policy by audience (issue #676): project.yaml
# review_policy records who uses the system (personal / limited /
# public) and review strictness follows it. Optional for existing
# projects; checkup guides the decision when unset; generated
# Markdown/HTML show it next to applicability.
if True:
    _pmd676 = (EXAMPLE / "specs/markdown/_project/project.md").read_text(encoding="utf-8")
    check("676 markdown review policy section",
          "## レビュー方針\n\n- 利用者範囲: 社内・限定利用（limited）\n"
          "- 判定の目安: 権限とデータの取り違えを重く見る。\n"
          "- 例外: 個人情報・認証情報・金銭・法規制に関わる指摘は、方針を理由に水準を下げない。\n" in _pmd676)
    _c676 = tmp / "review-policy676"
    shutil.copytree(EXAMPLE, _c676, ignore=shutil.ignore_patterns("__pycache__"))
    _f676 = _c676 / "specs/yaml/_project/project.yaml"
    _orig676 = _f676.read_text(encoding="utf-8")
    _rp_block676 = ("review_policy:\n  audience: limited\n"
                    "  reason: 社内利用の認証基盤として、権限とアカウントの取り違えを重く見るため。\n")
    assert _rp_block676 in _orig676
    _cases676 = [
        ("unknown audience", _orig676.replace("audience: limited", "audience: everyone", 1),
         "review_policy audience 'everyone' must be one of"),
        ("not a mapping", _orig676.replace(_rp_block676, "review_policy: limited\n", 1),
         "review_policy must be a mapping with audience"),
        ("missing audience", _orig676.replace("  audience: limited\n", "", 1),
         "review_policy audience None must be one of"),
        ("non-string reason", _orig676.replace(
            "reason: 社内利用の認証基盤として、権限とアカウントの取り違えを重く見るため。",
            "reason: 42", 1),
         "review_policy reason must be a string"),
    ]
    for _name676, _txt676, _needle676 in _cases676:
        _f676.write_text(_txt676, encoding="utf-8")
        _r676 = run(VAL / "validate.py", _c676 / "specs")
        check(f"676 review_policy {_name676} is a validation error",
              _r676.returncode == 1 and _needle676 in _r676.stdout,
              _r676.stdout[-300:])
    _f676.write_text(_orig676.replace(_rp_block676, "", 1), encoding="utf-8")
    _r676 = run(VAL / "validate.py", _c676 / "specs")
    _cu676 = run(VAL / "checkup.py", _c676 / "specs")
    check("676 review_policy unset is optional and checkup guides it",
          _r676.returncode == 0 and "0 errors" in _r676.stdout
          and "## レビュー方針" in _cu676.stdout
          and "レビュー方針は未設定です" in _cu676.stdout
          and "方針を根拠に指摘を見送らないでください" in _cu676.stdout,
          (_r676.stdout + _cu676.stdout)[-300:])
    _f676.write_text(_orig676, encoding="utf-8")
    _cu676 = run(VAL / "checkup.py", _c676 / "specs")
    check("676 checkup shows the recorded review policy",
          "- 利用者範囲: 社内・限定利用（limited）" in _cu676.stdout
          and "レビュー方針は未設定です" not in _cu676.stdout)
    for _aud676, _label676 in [("personal", "ローカル・個人向け（personal）"),
                               ("public", "不特定多数向け（public）")]:
        _f676.write_text(_orig676.replace("audience: limited", f"audience: {_aud676}", 1),
                         encoding="utf-8")
        _r676 = run(VAL / "validate.py", _c676 / "specs")
        _cu676 = run(VAL / "checkup.py", _c676 / "specs")
        check(f"676 review_policy {_aud676} validates and shows in checkup",
              _r676.returncode == 0 and "0 errors" in _r676.stdout
              and f"- 利用者範囲: {_label676}" in _cu676.stdout,
              (_r676.stdout + _cu676.stdout)[-300:])
    _f676.write_text(_orig676.replace("audience: limited", "audience: [limited]", 1),
                     encoding="utf-8")
    _cu676 = run(VAL / "checkup.py", _c676 / "specs")
    check("676 checkup survives a non-string audience",
          _cu676.returncode == 0 and "review_policy の形式が不正です" in _cu676.stdout,
          _cu676.stdout[-300:])
    _f676.write_text(_orig676, encoding="utf-8")
    _schema676 = json.loads((SKILLS / "tora-project-init/assets/scaffold/specs/yaml/_schemas/project.schema.json").read_text(encoding="utf-8"))
    _review676 = (SKILLS / "tora-review/SKILL.md").read_text(encoding="utf-8")
    _hearing676 = (SKILLS / "tora-author/references/hearing.md").read_text(encoding="utf-8")
    _init676 = (SKILLS / "tora-project-init/scripts/init.py").read_text(encoding="utf-8")
    check("676 schema and guides carry review_policy",
          _schema676["properties"]["review_policy"]["properties"]["audience"]["enum"]
              == ["personal", "limited", "public"]
          and "public（不特定多数向け）: 個人情報・課金・公開範囲・悪用されうる入力については、意図的に作らないと生じない状態でも必須にする" in _review676
          and "レビュー方針に照らして過剰な指摘は、必須から提案へ再分類して見送ってよい" in _review676
          and "根拠を示せない指摘は必須のまま直す" in _review676
          and "個人情報・認証情報・金銭・法規制に関わる指摘は、方針を理由に再分類しない" in _review676
          and "review_policy が未設定の場合は、方針を根拠に指摘を必須から外さない" in _review676
          and "利用者範囲（ローカル・個人向け／社内・限定利用／不特定多数向け）を確認し、レビュー方針として project.yaml の review_policy に記録する" in _hearing676
          and "# review_policy:" in _init676)
    for _aud676, _note676 in [
            ("personal", "判定の目安: 通常利用で起こる問題だけを必須とし、セキュリティ・異常系は自分のデータが壊れるものを重く見る。"),
            ("public", "判定の目安: 個人情報・課金・公開範囲・悪用されうる入力は、意図的に作る攻撃でも必須として見る。")]:
        _f676.write_text(_orig676.replace("audience: limited", f"audience: {_aud676}", 1),
                         encoding="utf-8")
        _r676 = run(BLD / "build.py", _c676 / "specs", "--no-html")
        _pmd676b = (_c676 / "specs/markdown/_project/project.md").read_text(encoding="utf-8") \
            if (_c676 / "specs/markdown/_project/project.md").exists() else ""
        check(f"676 markdown review policy note for {_aud676}",
              _r676.returncode == 0 and _note676 in _pmd676b
              and "例外: 個人情報・認証情報・金銭・法規制に関わる指摘は、方針を理由に水準を下げない。" in _pmd676b,
              _r676.stdout[-300:])
    _f676.write_text(_orig676, encoding="utf-8")
    _cp676 = (SKILLS / "tora-router/references/change-proposal.md").read_text(encoding="utf-8")
    _impl676 = (SKILLS / "tora-implement/SKILL.md").read_text(encoding="utf-8")
    _sem676 = (SKILLS / "tora-implement/references/semantic-check.md").read_text(encoding="utf-8")
    _flows676 = (SKILLS / "tora-router/references/change-flows.md").read_text(encoding="utf-8")
    check("676 review record location and dated _plans naming",
          "`specs/yaml/_plans/<YYYY-MM-DD>-<範囲>-spec-review.md`" in _review676
          and "`specs/yaml/_plans/<YYYY-MM-DD>-<範囲>-code-review.md`" in _review676
          and "対応と報告が済んだら `specs/yaml/_plans/archive/` へ移す" in _review676
          and "`_plans/` の記録ファイル名は、変更提案・実装計画・意味確認レポート・レビューレポート・作業メモ・振り返りのいずれも、日付と名前の形" in _cp676
          and "`test-results.yaml` と原典対応表（`*.source-map.yaml`）は追記・固定ファイルのため対象外" in _cp676
          and "日付の無い既存ファイルもツールはそのまま読めるため、移行は不要" in _cp676
          and "計画名は作成日と名前で作る（例: `2026-12-18-auth`）" in _impl676
          and "`specs/yaml/_plans/<YYYY-MM-DD>-<範囲>-semantic-check.md`" in _sem676
          and "`specs/yaml/_plans/<YYYY-MM-DD>-<作業名>-hearing.md`" in _hearing676
          and "`specs/yaml/_plans/<YYYY-MM-DD>-<name>-retro.md`" in _flows676)
    _out676 = tmp / "review-policy676.html"
    _r676 = run(BLD / "build_html.py", EXAMPLE / "specs", _out676)
    _html676 = _out676.read_text(encoding="utf-8") if _out676.exists() else ""
    _node676 = shutil.which("node")
    if not _node676:
        check("676 html review policy rendering (node unavailable, structural only)",
              _r676.returncode == 0 and 'review_policy:"レビュー方針"' in _html676
              and 'audience:{personal:"ローカル・個人向け",limited:"社内・限定利用",public:"不特定多数向け"}' in _html676)
    else:
        _harness676 = tmp / "html-review-policy676-harness.js"
        _harness676.write_text(r"""
const fs = require("fs");
const el = () => ({addEventListener() {}, textContent: "", innerHTML: "", value: "",
  dataset: {}, style: {},
  classList: {add() {}, remove() {}, toggle() { return false; },
    contains: () => false}});
const els = {};
global.document = {documentElement: {dataset: {}},
  getElementById: id => els[id] || (els[id] = el()),
  querySelectorAll: () => [], querySelector: () => null};
global.localStorage = {getItem: () => null, setItem() {}};
global.matchMedia = () => ({matches: false});
global.location = {hash: ""};
global.window = {addEventListener() {}, scrollTo() {}};
global.addEventListener = () => {};
const html = fs.readFileSync(process.argv[2], "utf-8");
const script = html.split("<script>")[1].split("</script>")[0];
console.log(eval(script + `;projectPage()`));
""", encoding="utf-8")
        _rn676 = subprocess.run([_node676, str(_harness676), str(_out676)],
                                capture_output=True, text=True)
        check("676 html review policy rendering",
              _r676.returncode == 0 and _rn676.returncode == 0
              and "<h3>レビュー方針</h3>" in _rn676.stdout
              and "社内・限定利用" in _rn676.stdout
              and "判定の目安: 権限とデータの取り違えを重く見る。" in _rn676.stdout
              and "例外: 個人情報・認証情報・金銭・法規制に関わる指摘は、方針を理由に水準を下げない。" in _rn676.stdout
              and _rn676.stdout.index("<h3>適用方針</h3>")
                  < _rn676.stdout.index("<h3>レビュー方針</h3>"),
              _rn676.stderr[-300:])


# Issue #678: use disposable prototypes to clarify requirements before specifying them.
_hr678 = (SKILLS / "tora-author/references/hearing.md").read_text(encoding="utf-8")
_fc678 = (SKILLS / "tora-author/references/feasibility-check.md").read_text(encoding="utf-8")
check("678 hearing offers a prototype before specification",
      "言葉だけでは決めきれない要件がある場合は、試作（PoC）で確認してから仕様化する選択肢をユーザーに示す" in _hr678
      and "`references/feasibility-check.md` の「試作で要件を確かめてから仕様化する場合」" in _hr678)
check("678 prototype guidance clarifies requirements and keeps prototypes disposable",
      "## 試作で要件を確かめてから仕様化する場合" in _fc678
      and "事前検証は実現性の確認が目的" in _fc678
      and "要件そのものを動くもので確かめる" in _fc678
      and "試作は捨てる前提とし、確かめたい仮説を1つか2つに絞る" in _fc678
      and "要件と変えてはいけない決まりだけを渡し、実装の細部は自由に決めてよい" in _fc678
      and "試作で分かったことは要件のヒアリングの材料にし" in _fc678
      and "本物のコードは試作から育てず、確定した仕様に従って作り直す" in _fc678
      and "AIが勝手に決めた部分が残るため" in _fc678
      and "試作がよくできていても、そのまま本物にしない（個人向けの小規模なものは例外としてよい）" in _fc678)
check("678 specification is authoritative and prototype findings must be recorded",
      "試作は仕様書の材料であり、仕様書そのものではない" in _fc678
      and "仕様書を正本とし、試作は確認のための使い捨てとする" in _fc678
      and "試作で分かったことは要件や決定記録（DEC）に書き戻して初めて正式な内容になる" in _fc678
      and "書き戻していない試作の挙動は、決まったこととして扱わない" in _fc678
      and "試作のコードや画面が仕様と食い違う場合は、仕様を優先する" in _fc678
      and "変更提案の手順に従って仕様を直し、承認を取り直す" in _fc678
      and "試作は仕様書のフォルダには入れず" in _fc678
      and "確認が終わったら試作のフォルダごと削除しても困らない形にする" in _fc678)

# Issue #680: keep prototypes in dated, named folders under poc/.
check("680 prototype location is under the project root",
      "プロジェクト直下の `poc/` フォルダに分けて置く" in _fc678)
check("680 prototype folder uses a date and name",
      "日付と名前を付けたフォルダ（例 `poc/2026-12-18-login-flow/`）" in _fc678)
check("680 prototype is minimal for the hypothesis",
      "確かめたい仮説を確かめられる最小のレベルで作る" in _fc678
      and "見た目と画面遷移だけを作り、データはダミーにする" in _fc678
      and "画面を作らず処理だけを作る" in _fc678
      and "接続だけを作り、周りの機能は作らない" in _fc678)
check("680 prototype avoids overbuilding and narrows the hypothesis when needed",
      "認証、エラー処理、テスト、きれいなコード構造は試作では作り込まない" in _fc678
      and "作り込むと捨てる前提が崩れ、そのまま本物のコードに育てたくなる" in _fc678
      and "数時間から1日で作れて、見て判断できるレベルを目安とする" in _fc678
      and "それ以上かかる場合は、確かめたい仮説を絞り直す" in _fc678)


# Issue #682: autonomous mode is scoped to a declared task.
_am682 = (SKILLS / "tora-router/references/autonomous-mode.md").read_text(encoding="utf-8")
check("682 autonomous mode declaration and decisions",
      all(w in _am682 for w in ("要件の方向性確認", "ユーザーが今回の作業について自律モードを宣言",
                                 "project.yaml に設定せず", "_plans/", "対象範囲", "宣言日",
                                 "過去の作業", "決定記録（DEC）", "選ばなかった選択肢",
                                 "推奨の理由", "後から覆せるか")))
check("682 autonomous mode approval gates and stop conditions",
      all(w in _am682 for w in ("draft または review", "approved_by", "approved_at", "approved_hash",
                                 "一括承認", "検証、仕様レビュー、コードレビュー、意味的チェック、テスト",
                                 "要件の範囲変更", "対象外", "費用・公開範囲", "要件同士の矛盾",
                                 "変更提案の承認", "推奨を付けられない", "原典・資料との矛盾",
                                 "個人情報・認証情報・金銭・法規制", "外部送信・公開・本番操作",
                                 "取り返しのつかない操作", "再開地点", "テスト結果", "見送った事項")))
check("682 autonomous mode referenced from router author implement and open questions",
      all("references/autonomous-mode.md" in (SKILLS / rel).read_text(encoding="utf-8")
          for rel in ("tora-router/SKILL.md", "tora-author/SKILL.md", "tora-implement/SKILL.md",
                      "tora-author/references/resolve-open-questions.md")))

_flows682 = (SKILLS / "tora-router/references/change-flows.md").read_text(encoding="utf-8")
check("682 new creation and feature addition reference autonomous approval exception",
      all("ユーザーの承認で approved にする。\n"
          "自律モードの宣言がある場合は、承認と実装の順序について `references/autonomous-mode.md` の例外に従う。"
          in _flows682.split(f"## {heading}\n", 1)[1].split("\n## ", 1)[0]
          for heading in ("新規作成", "機能追加")))
check("682 handback implementation gate references autonomous approval exception",
      "実装には承認済み（approved）であることと承認後の変更が無いことが、別に要る。\n"
      "自律モードの宣言がある場合は、実装対象の承認状態について `references/autonomous-mode.md` の例外に従う。"
      in (SKILLS / "tora-router/references/handback-guide.md").read_text(encoding="utf-8"))

with tempfile.TemporaryDirectory(dir=REPO / "tests") as _tmp682:
    _root682 = pathlib.Path(_tmp682)
    _spec682 = _root682 / "specs"
    _yaml682 = _spec682 / "yaml"
    _yaml682.mkdir(parents=True)
    _code682 = _root682 / "impl"
    _code682.mkdir()
    for _id682, _type682, _status682 in (
        ("SPEC-001", "specification", "draft"),
        ("SPEC-002", "specification", "review"),
        ("SPEC-003", "specification", "deprecated"),
        ("REQ-001", "requirement", "draft"),
    ):
        (_yaml682 / f"{_id682}.yaml").write_text(
            f"id: {_id682}\ntype: {_type682}\nstatus: {_status682}\n", encoding="utf-8")
    _plan682 = SKILLS / "tora-implement/scripts/plan.py"
    _impl682 = SKILLS / "tora-implement/scripts/impl_check.py"
    _plan_args682 = ("create", _spec682, _code682, "auto")
    _pf682 = _yaml682 / "_plans/auto.plan.yaml"

    def _read_plan682():
        _data = _yaml.safe_load(_pf682.read_text(encoding="utf-8"))
        return _data["plan"]["autonomous"], {e["id"]: e["status"] for e in _data["items"]}

    _r682 = run(_plan682, *_plan_args682)
    check("682 normal plan blocks unapproved items",
          _r682.returncode == 0 and _read_plan682() == (False, {
              "SPEC-001": "blocked", "SPEC-002": "blocked", "SPEC-003": "blocked", "REQ-001": "blocked"}))
    _r682 = run(_plan682, *_plan_args682, "--autonomous")
    _expected682 = (True, {"SPEC-001": "pending", "SPEC-002": "pending",
                           "SPEC-003": "blocked", "REQ-001": "context"})
    check("682 autonomous draft and review pending deprecated blocked context preserved",
          _r682.returncode == 0 and _read_plan682() == _expected682)
    _r682 = run(_plan682, *_plan_args682)
    _status_result682 = run(_plan682, "status", _spec682, _code682, "auto")
    check("682 autonomous mode survives refresh and appears in plan reports",
          _r682.returncode == 0 and _read_plan682() == _expected682
          and "自律モード（承認待ち項目を含む）" in _status_result682.stdout
          and "自律モード（承認待ち項目を含む）" in _pf682.with_suffix(".md").read_text(encoding="utf-8"))
    _r682 = run(_plan682, *_plan_args682, "--no-autonomous")
    check("682 no-autonomous restores approval blocking",
          _r682.returncode == 0 and _read_plan682() == (False, {
              "SPEC-001": "blocked", "SPEC-002": "blocked", "SPEC-003": "blocked", "REQ-001": "blocked"}))
    (_code682 / "code.py").write_text("# SPEC-001 SPEC-002\n", encoding="utf-8")
    _r682 = run(_impl682, _spec682, _code682, "--autonomous", "SPEC-001", "SPEC-002", "REQ-001")
    check("682 autonomous implementation check reports approval pending without failing",
          _r682.returncode == 0 and _r682.stdout.count("承認待ち (autonomous):") == 3
          and "FOUND: SPEC-001" in _r682.stdout and "context (no reference required): REQ-001" in _r682.stdout)
    _r682 = run(_impl682, _spec682, _code682, "--autonomous")
    check("682 autonomous implementation check still blocks deprecated",
          _r682.returncode == 1 and "BLOCKED (not approved): SPEC-003" in _r682.stdout)
    (_code682 / "code.py").write_text("", encoding="utf-8")
    _r682 = run(_impl682, _spec682, _code682, "--autonomous", "SPEC-001")
    check("682 autonomous implementation check still fails missing code references",
          _r682.returncode == 1 and "MISSING (no code reference): SPEC-001" in _r682.stdout)
    _r682 = run(_impl682, _spec682, _code682, "SPEC-001")
    check("682 normal implementation check still blocks draft",
          _r682.returncode == 1 and "BLOCKED (not approved): SPEC-001" in _r682.stdout)

    for _id682 in ("SPEC-001", "SPEC-002", "REQ-001"):
        _item682 = _yaml682 / f"{_id682}.yaml"
        _data682 = _yaml.safe_load(_item682.read_text(encoding="utf-8"))
        _data682["status"] = "approved"
        _item682.write_text(_yaml.safe_dump(_data682), encoding="utf-8")
    _r682 = run(_plan682, *_plan_args682)
    check("682 approval after no-autonomous clears approval blocking",
          _r682.returncode == 0 and _read_plan682() == (False, {
              "SPEC-001": "pending", "SPEC-002": "pending", "SPEC-003": "blocked", "REQ-001": "context"}))

# Issue #684: unresolved open questions block implementation in either mode.
_resume684 = (SKILLS / "tora-implement/SKILL.md").read_text(encoding="utf-8").split("## 中断と再開\n", 1)[1].split("\n## ", 1)[0]
check("684 resume refreshes plan before checking status",
      "再開時は、まず同じ計画名で `plan.py create <specs-folder> <code> <plan-name>` を実行し、既存の範囲・自律モード・進捗を引き継いで、未決事項と承認状態に基づくブロック判定を更新する。\n"
      "更新後に `plan.py status` を実行する。" in _resume684)

with tempfile.TemporaryDirectory(dir=REPO / "tests") as _tmp684:
    _root684 = pathlib.Path(_tmp684)
    _spec684 = _root684 / "specs"
    _yaml684 = _spec684 / "yaml"
    _yaml684.mkdir(parents=True)
    _code684 = _root684 / "impl"
    _code684.mkdir()
    _items684 = {
        "SPEC-001": ("specification", "draft", ["確認中"]),
        "SPEC-002": ("specification", "draft", []),
        "SPEC-003": ("specification", "review", ["確認中"]),
        "SPEC-004": ("specification", "approved", ["確認中"]),
        "REQ-001": ("requirement", "draft", ["確認中"]),
    }
    for _id684, (_type684, _status684, _questions684) in _items684.items():
        (_yaml684 / f"{_id684}.yaml").write_text(_yaml.safe_dump({
            "id": _id684, "type": _type684, "status": _status684,
            "open_questions": _questions684,
        }), encoding="utf-8")
    (_code684 / "code.py").write_text("# SPEC-001 SPEC-002 SPEC-003 SPEC-004\n", encoding="utf-8")
    _plan684 = SKILLS / "tora-implement/scripts/plan.py"
    _impl684 = SKILLS / "tora-implement/scripts/impl_check.py"
    _args684 = ("create", _spec684, _code684, "questions")
    _pf684 = _yaml684 / "_plans/questions.plan.yaml"
    _blocked684 = [i for i, (_, _, questions) in _items684.items() if questions]

    def _read_plan684():
        return {e["id"]: e for e in _yaml.safe_load(_pf684.read_text(encoding="utf-8"))["items"]}

    for _mode684 in ("--no-autonomous", "--autonomous"):
        _r684 = run(_plan684, *_args684, _mode684)
        _entries684 = _read_plan684()
        check(f"684 plan blocks unresolved open questions ({_mode684})",
              _r684.returncode == 0 and all(
                  _entries684[i]["status"] == "blocked" and "open_questions" in _entries684[i]["blocked_reason"]
                  for i in _blocked684)
              and _entries684["SPEC-002"]["status"] == ("pending" if _mode684 == "--autonomous" else "blocked"))
        _r684 = run(_impl684, _spec684, _code684, *([_mode684] if _mode684 == "--autonomous" else []), *_blocked684)
        check(f"684 implementation check blocks unresolved open questions ({_mode684})",
              _r684.returncode == 1 and all(f"BLOCKED (unresolved open_questions): {i}" in _r684.stdout for i in _blocked684)
              and "承認待ち (autonomous):" not in _r684.stdout)

    _r684 = run(_impl684, _spec684, _code684, "--autonomous", "SPEC-002")
    check("684 autonomous draft without open questions remains eligible",
          _r684.returncode == 0 and "承認待ち (autonomous): SPEC-002" in _r684.stdout)

    for _id684 in _blocked684:
        _item684 = _yaml684 / f"{_id684}.yaml"
        _data684 = _yaml.safe_load(_item684.read_text(encoding="utf-8"))
        _data684["open_questions"] = []
        _item684.write_text(_yaml.safe_dump(_data684), encoding="utf-8")
    _r684 = run(_plan684, *_args684)
    _entries684 = _read_plan684()
    check("684 resolved open questions unblock pending and context on refresh",
          _r684.returncode == 0 and all(
              _entries684[i]["status"] == ("context" if i == "REQ-001" else "pending")
              and not _entries684[i]["blocked_reason"] for i in _blocked684))
    _r684 = run(_impl684, _spec684, _code684, "--autonomous", *_blocked684)
    check("684 resolved open questions pass implementation check",
          _r684.returncode == 0 and "承認待ち (autonomous): SPEC-001" in _r684.stdout)

# 299. Home list column alignment (issue #686): identical grid tracks
# keep the title, ID and summary starts independent of their content.
# On phones the first three tracks stay above the full-width summary.
if True:
    _c686 = tmp / "home686"
    shutil.copytree(EXAMPLE, _c686, ignore=shutil.ignore_patterns("__pycache__", "html"))
    _out686 = tmp / "home686.html"
    _r686 = run(BLD / "build_html.py", _c686 / "specs", _out686)
    _html686 = _out686.read_text(encoding="utf-8") if _out686.exists() else ""
    _pc686, _media686, _phone686 = _html686.partition("@media (max-width:760px) {")
    check("686 desktop rows share fixed badge and ID tracks and proportional title and summary tracks",
          _r686.returncode == 0
          and ".home-row { display:grid; grid-template-columns:84px minmax(0, 3fr) "
              "160px minmax(0, 2fr);" in _pc686
          and ".home-row .badge { margin-right:0; text-align:center; }" in _pc686)
    check("686 long IDs wrap inside their fixed track",
          ".home-row .rid { color:var(--muted); font-size:12.5px; min-width:0; "
          "overflow-wrap:anywhere; font-family:ui-monospace,monospace; }" in _pc686)
    _phone686, _, _print686 = _phone686.partition("@media print {")
    check("686 phone rows keep three tracks and put the summary below",
          bool(_media686)
          and ".home-row{grid-template-columns:84px minmax(0, 1fr) min(160px, 40%);" in _phone686
          and ".home-row .rs{grid-column:1 / -1; white-space:normal; display:-webkit-box; "
              "-webkit-line-clamp:2; -webkit-box-orient:vertical}" in _phone686)
    check("686 print keeps rows together and shows the full summary",
          ".home-row { break-inside:avoid; }" in _print686
          and ".home-row .rs { display:block; white-space:normal; overflow:visible; "
              "overflow-wrap:anywhere; }" in _print686)
    shutil.rmtree(_c686)

# 300. Domain headings in the menu and generated index (issue #687).
# Count only visible hits in the menu and keep domainless and single-domain
# types flat. Unregistered domains and legacy domain lists use the ID token.
with tempfile.TemporaryDirectory(dir=REPO / "tests") as _tmp687:
    _c687 = pathlib.Path(_tmp687) / "sample"
    shutil.copytree(EXAMPLE, _c687, ignore=shutil.ignore_patterns("__pycache__", "html"))
    _spec687 = _c687 / "specs"
    _yaml687 = _spec687 / "yaml"
    _project687 = _yaml687 / "_project/project.yaml"
    _cfg687 = _yaml.safe_load(_project687.read_text(encoding="utf-8"))
    _cfg687["domains"].append({"id": "billing", "title": "請求"})
    _req687 = _yaml687 / "requirements/auth/REQ-AUTH-001.yaml"
    _template687 = _yaml.safe_load(_req687.read_text(encoding="utf-8"))
    for _domain687, _num687 in [("OTHER", "001"), ("BILLING", "002"), ("BILLING", "001")]:
        _id687 = f"REQ-{_domain687}-{_num687}"
        _item687 = dict(_template687, id=_id687, domain=_domain687.lower(),
                        title=f"追加要件 {_id687}", status="draft",
                        summary=f"追加検索 {_id687}",
                        description=f"追加検索 {_id687}" + (" 共通絞込" if _num687 == "001" else ""),
                        links={"upstream": [], "downstream": []}, acceptance_refs=[])
        for _key687 in ("approved_by", "approved_at", "approved_hash"):
            _item687.pop(_key687, None)
        _path687 = _yaml687 / "requirements" / _domain687.lower() / f"{_id687}.yaml"
        _path687.parent.mkdir(parents=True, exist_ok=True)
        _path687.write_text(_yaml.safe_dump(_item687, allow_unicode=True), encoding="utf-8")

    _html687 = pathlib.Path(_tmp687) / "menu.html"
    _node687 = shutil.which("node")
    if _node687:
        _harness687 = pathlib.Path(_tmp687) / "menu.js"
        _harness687.write_text(_harness656.read_text(encoding="utf-8").split(
            'eval(script +', 1)[0] + r"""
console.log(eval(script + `
;(() => {
  const menu = (q, status) => {
    document.getElementById("q").value = q;
    document.getElementById("status").value = status;
    renderMenu();
    return document.getElementById("menu").innerHTML;
  };
  return JSON.stringify({
    all: menu("", ""), approved: menu("", "approved"),
    draft: menu("", "draft"), search: menu("追加検索", ""),
    one: menu("REQ-BILLING-001", ""), partial: menu("共通絞込", ""),
  });
})()`));
""", encoding="utf-8")

    for _malformed687 in (None, ["auth", "billing"], 42):
        if _malformed687 is not None:
            _cfg687["domains"] = _malformed687
        _project687.write_text(_yaml.safe_dump(_cfg687, allow_unicode=True), encoding="utf-8")
        # A scalar domains value is rejected by validation; exercise the
        # renderer fallback through the existing bypass for that fixture.
        _flags687 = ["--no-validate"] if _malformed687 == 42 else []
        _r687 = run(BLD / "build.py", _spec687, "--no-html", *_flags687)
        _rh687 = run(BLD / "build_html.py", _spec687, _html687)
        _suffix687 = f" (malformed domains: {_malformed687!r})" if _malformed687 is not None else ""
        check("687 build fixture" + _suffix687, _r687.returncode == 0 and _rh687.returncode == 0,
              (_r687.stdout + _r687.stderr)[-300:] if _r687.returncode else _rh687.stderr[-300:])
        _index687 = (_spec687 / "markdown/index.md").read_text(encoding="utf-8")
        _req_index687 = _index687.split("## 要件\n", 1)[1].split("\n## ", 1)[0]
        _auth687 = "AUTH" if _malformed687 else "認証"
        _billing687 = "BILLING" if _malformed687 else "請求"
        check("687 Markdown groups domains in ID order with per-domain tables" + _suffix687,
              re.findall(r"(?m)^### (.+)$", _req_index687) ==
              [f"{_auth687}（2件）", f"{_billing687}（2件）", "OTHER（1件）"]
              and _req_index687.count("| 項目 | 状態 | 概要 | 印 |") == 3
              and re.findall(r"\((?:[^)]*/)?(REQ-[A-Z]+-\d+)\.md\)", _req_index687) ==
              ["REQ-AUTH-001", "REQ-AUTH-002", "REQ-BILLING-001", "REQ-BILLING-002", "REQ-OTHER-001"])
        _sample_index687 = (EXAMPLE / "specs/markdown/index.md").read_text(encoding="utf-8")
        check("687 Markdown keeps single-domain and domainless sections flat" + _suffix687,
              all("### " not in _index687.split(f"## {_type687}\n", 1)[1].split("\n## ", 1)[0]
                  and _index687.split(f"## {_type687}\n", 1)[1].split("\n## ", 1)[0] ==
                  _sample_index687.split(f"## {_type687}\n", 1)[1].split("\n## ", 1)[0]
                  for _type687 in ("機能仕様", "決定記録", "方針")))
        if _node687:
            _rn687 = subprocess.run([_node687, str(_harness687), str(_html687)],
                                    capture_output=True, text=True)
            try:
                _menus687 = json.loads(_rn687.stdout)
            except ValueError:
                _menus687 = {}
            check("687 HTML renders fixture" + _suffix687, _rn687.returncode == 0, _rn687.stderr[-300:])
            _req_menus687 = {k: v.split("<h3>要件", 1)[1].split("<h3>", 1)[0]
                            if "<h3>要件" in v else "" for k, v in _menus687.items()}
            _all687 = _req_menus687.get("all", "")
            check("687 HTML groups domains in ID order" + _suffix687,
                  re.findall(r"<h4>(.*?)</h4>", _all687) ==
                  [f"{_auth687}（2）", f"{_billing687}（2）", "OTHER（1）"]
                  and re.findall(r'data-id="(REQ-[^"]+)"', _all687) ==
                  ["REQ-AUTH-001", "REQ-AUTH-002", "REQ-BILLING-001", "REQ-BILLING-002", "REQ-OTHER-001"])
            check("687 HTML filters domain headings and counts" + _suffix687,
                  "<h4>" not in _req_menus687.get("approved", "")
                  and "REQ-AUTH-001" in _req_menus687.get("approved", "")
                  and "<h4>" not in _req_menus687.get("one", "")
                  and "REQ-BILLING-001" in _req_menus687.get("one", "")
                  and all(re.findall(r"<h4>(.*?)</h4>", _req_menus687.get(k, "")) ==
                          [f"{_billing687}（2）", "OTHER（1）"] for k in ("draft", "search"))
                  and re.findall(r"<h4>(.*?)</h4>", _req_menus687.get("partial", "")) ==
                      [f"{_billing687}（1）", "OTHER（1）"]
                  and 'class="search-hit"' in _req_menus687.get("search", ""))
            check("687 HTML keeps single-domain and domainless sections flat" + _suffix687,
                  all(f"<h3>{_type687}" in _menus687.get("all", "")
                      and "<h4>" not in _menus687["all"].split(f"<h3>{_type687}", 1)[1].split("<h3>", 1)[0]
                      for _type687 in ("機能仕様", "決定記録", "方針")))
        else:
            check("687 HTML domain grouping (node unavailable, structural only)" + _suffix687,
                  "const multi = [...domains.keys()].filter(Boolean).length > 1" in
                  _html687.read_text(encoding="utf-8"))

# 301. Previous/next navigation alignment (issue #690).
# Equal tracks preserve the side of a lone link; phones stack full-width
# links with left-aligned text, and long titles wrap without truncation.
if True:
    _out690 = tmp / "prev-next690.html"
    _r690 = run(BLD / "build_html.py", EXAMPLE / "specs", _out690)
    _html690 = _out690.read_text(encoding="utf-8") if _out690.exists() else ""
    _pc690, _media690, _phone690 = _html690.partition("@media (max-width:760px) {")
    _phone690, _print_media690, _print690 = _phone690.partition("@media print {")
    check("690 desktop prev/next use equal tracks and keep the next link on the right",
          _r690.returncode == 0
          and ".prev-next { display:grid; grid-template-columns:repeat(2, minmax(0, 1fr));" in _pc690
          and ".prev-next .pn-next { grid-column:2; text-align:right; }" in _pc690)
    check("690 phone prev/next stack at full width and align left",
          bool(_media690)
          and ".prev-next{grid-template-columns:minmax(0, 1fr)}" in _phone690
          and ".prev-next .pn-next{grid-column:1; text-align:left}" in _phone690)
    _link690 = re.search(r"\.prev-next a \{([^}]+)\}", _pc690)
    check("690 prev/next titles wrap without truncation",
          _link690 is not None
          and "overflow-wrap:anywhere" in _link690[1]
          and "white-space:nowrap" not in _link690[1]
          and "overflow:hidden" not in _link690[1]
          and "text-overflow:" not in _link690[1])
    check("690 print hides prev/next navigation",
          bool(_print_media690)
          and ".home-switch, .prev-next { display:none !important; }" in _print690)

# 302. Offer an early screen prototype during requirements hearing (issue #691).
_hr691 = (SKILLS / "tora-author/references/hearing.md").read_text(encoding="utf-8")
check("691 hearing offers an early screen sample with dummy data",
      "画面のあるシステムだと分かった時点で" in _hr691
      and "画面サンプル（見た目と画面遷移だけで、データはダミー）を先に作り、それを見ながら要件を詰めるかをユーザーに提案する" in _hr691)
check("691 screen sample proposal explains benefits and scope",
      "画面の流れ、項目の過不足、操作のしやすさを確かめられること" in _hr691
      and "作る範囲の目安" in _hr691)
check("691 hearing respects rejection without repeating the proposal",
      "画面サンプルを提案したこととユーザーの回答は、作業メモに残す" in _hr691
      and "提案の前と再開時には、アーカイブ済みも含めて過去の作業メモを確認し、断られたことがある場合は言葉によるヒアリングで進め、同じプロジェクトで繰り返し提案しない" in _hr691)
check("691 hearing skips the proposal when a screen sample is unnecessary",
      "画面のないシステムや、小さな変更で画面の流れが既に決まっている場合は、画面サンプルを提案しない" in _hr691)
check("691 hearing refers to existing prototype guidance",
      "試作の進め方は `references/feasibility-check.md` の「試作で要件を確かめてから仕様化する場合」に従う" in _hr691)

# 303. Distinguish user choices from delegated hearing decisions (issue #694).
_hr694 = (SKILLS / "tora-author/references/hearing.md").read_text(encoding="utf-8")
_result694 = _hr694.split("## ヒアリング結果の提示\n", 1)[1].split("\n## ", 1)[0]
_decided694 = _result694.split("- 決まったこと: ", 1)[1].split("\n- ", 1)[0]
_delegated694 = _result694.split("- 「おまかせ」で決めたこと: ", 1)[1].split("\n- ", 1)[0]
check("694 hearing records user choices including recommended options as decided",
      "AIが提示した選択肢からユーザーが選んだ内容も含める（おすすめの選択肢を選んだ場合も含む）" in _decided694)
check("694 hearing limits delegated decisions to explicit delegation or autonomous mode",
      "ユーザーが「おまかせ」「おすすめで」と判断自体を任せた場合、または自律モードで推奨案を選んだものとして進めた場合に限り" in _delegated694
      and "その内容と理由を示す" in _delegated694)

# 304. Choose layout figure formats by purpose (issue #696).
_guide696 = (SKILLS / "tora-author/references/writing-specification.md").read_text(encoding="utf-8")
_layout696 = _guide696.split("レイアウト図を付ける場合は", 1)[1].split("帳票の寸法は", 1)[0]
check("696 PNG captures record agreed appearance and are refreshed",
      "合意した見た目の記録には、HTML の画面サンプルを状態ごとに PNG でキャプチャ" in _layout696
      and "binding には見た目の参考であることを書く" in _layout696
      and "画面サンプルを直したらキャプチャを撮り直す" in _layout696)
check("696 SVG specifies placement and retains existing drawing rules",
      "配置そのものを仕様として維持し、拘束したい画面は SVG で描き起こす" in _layout696
      and "`assets/<図のファイル>.svg`" in _layout696
      and "外部フォントや外部画像には依存しない" in _layout696
      and "id は二重引用符で書き、style 要素の id セレクタは使わない" in _layout696)
check("696 prototypes can remain in poc without a layout figure",
      "図を付けず、HTML の画面サンプルを `poc/` に置いて検討の材料として参照" in _layout696
      and "画面仕様（SCR）の文字の欄と決定記録（DEC）に書き戻す" in _layout696
      and "HTML ファイル自体は layout に置けない" in _layout696)
check("696 images use assets and large data URI images increase HTML size",
      "図のファイルは `specs/yaml/assets/` に置き" in _layout696
      and "`assets/<図のファイル>.png`" in _layout696
      and "PNG などの画像は閲覧HTMLへデータURIで埋め込むため、大きい画像を使うと HTML が重くなる" in _layout696)

# 305. Code bindings and pre-edit contract (issue #698).
with tempfile.TemporaryDirectory() as _tmp698:
    _code698 = pathlib.Path(_tmp698)
    _file698 = _code698 / "login.py"
    _specs698 = EXAMPLE / "specs"
    _impl698 = SKILLS / "tora-implement/scripts/impl_check.py"
    _contract698 = _impl698.with_name("contract.py")
    _id698 = "SPEC-AUTH-001"
    _file698.write_text("# Implements: SPEC-AUTH-001 @login\ndef login(): pass\n", encoding="utf-8")
    r = run(_impl698, _specs698, _code698, _id698)
    check("698 valid anchored binding", r.returncode == 0 and "IMPL CHECK: OK" in r.stdout)
    for _skill_dir698 in (".agents/skills", ".claude/skills"):
        _doc698 = _code698 / _skill_dir698 / "example" / "references" / "bindings.md"
        _doc698.parent.mkdir(parents=True)
        _doc698.write_text("```python\n# Implements: SPEC-UNKNOWN-999\n```\n", encoding="utf-8")
        r = run(_impl698, _specs698, _code698, _id698)
        check(f"698 installed skill binding example ignored ({_skill_dir698})",
              r.returncode == 0 and "IMPL CHECK: OK" in r.stdout)
    _agent_file698 = _code698 / ".agents" / "other.py"
    _agent_file698.write_text("# Implements: SPEC-UNKNOWN-999\n", encoding="utf-8")
    r = run(_impl698, _specs698, _code698, _id698)
    check("698 binding outside installed skills under .agents remains an error",
          r.returncode == 1 and f"未知の束縛: SPEC-UNKNOWN-999 -> {_agent_file698.relative_to(_code698)}" in r.stdout)
    _agent_file698.unlink()
    _file698.write_text("# Implements: SPEC-AUTH-001 @login\nlogin()\n", encoding="utf-8")
    r = run(_impl698, _specs698, _code698, _id698)
    check("698 missing anchor definition", r.returncode == 1 and "IMPL CHECK: NG" in r.stdout
          and any(all(x in line for x in (_id698, "login.py", "@login", "アンカー"))
                  for line in r.stdout.splitlines()))
    _file698.write_text("# Implements: SPEC-AUTH-001 / SPEC-UNKNOWN-999\n", encoding="utf-8")
    r = run(_impl698, _specs698, _code698, _id698)
    check("698 unknown binding", r.returncode == 1 and "未知の束縛: SPEC-UNKNOWN-999 -> login.py" in r.stdout)
    _file698.write_text("# SPEC-AUTH-001\n", encoding="utf-8")
    r = run(_impl698, _specs698, _code698, _id698)
    check("698 reference without binding remains FOUND", r.returncode == 0
          and "FOUND: SPEC-AUTH-001" in r.stdout and "束縛なし" in r.stdout)
    r = run(_contract698, _specs698, _code698, "login.py")
    check("698 contract without binding shows references", r.returncode == 0
          and "束縛なし" in r.stdout and _id698 in r.stdout)
    r = run(_contract698, _specs698, _code698, "missing.py")
    check("698 contract missing file", r.returncode == 1 and "エラー" in r.stdout)
    r = run(_contract698, _specs698, EXAMPLE / "impl", "src/auth/login.py")
    check("698 sample contract lists bound items and linked context", r.returncode == 0
          and all(x in r.stdout for x in ("SPEC-AUTH-001 ログイン処理の振る舞い（機能仕様）",
                                          "DEC-0001", "POL-0001", "REQ-AUTH-001", "NFR-AUTH-001")))

    # Regression tests for the first independent review.
    _file698.write_text("# Implements: RFC-9110 / SPEC-AUTH-001 / ISO-8601\n", encoding="utf-8")
    r = run(_impl698, _specs698, _code698, _id698)
    check("698 external IDs are ignored", r.returncode == 0 and "束縛なし" not in r.stdout)
    r = run(_contract698, _specs698, _code698, "login.py")
    check("698 contract ignores external IDs", r.returncode == 0 and _id698 in r.stdout
          and "RFC-9110" not in r.stdout and "ISO-8601" not in r.stdout)
    _prefixes698 = "REQ SPEC FLOW SCR IF DATA PDATA NFR PERM STATE JOB DEP OPS DES DDES DEC TEST POL".split()
    _unknown698 = [f"{prefix}-UNKNOWN-999" for prefix in _prefixes698]
    _file698.write_text("# Implements: SPEC-AUTH-001 / " + " / ".join(_unknown698) + "\n", encoding="utf-8")
    r = run(_impl698, _specs698, _code698, _id698)
    check("698 unknown TORA IDs remain errors for all item prefixes", r.returncode == 1
          and all(f"未知の束縛: {iid}" in r.stdout for iid in _unknown698))

    _file698.write_text("# Implements: SPEC-AUTH-001 @login\ndef login(): pass\n", encoding="utf-8-sig")
    r = run(_impl698, _specs698, _code698, _id698)
    check("698 BOM binding is parsed by impl_check", r.returncode == 0 and "束縛なし" not in r.stdout)
    r = run(_contract698, _specs698, _code698, "login.py")
    check("698 BOM binding is parsed by contract", r.returncode == 0 and "束縛された項目:" in r.stdout
          and _id698 in r.stdout)
    _file698.write_text("# Implements: SPEC-AUTH-001 @login\nlogin()\n", encoding="utf-8-sig")
    r = run(_impl698, _specs698, _code698, _id698)
    check("698 BOM binding with missing anchor is rejected", r.returncode == 1 and "アンカーの定義なし" in r.stdout)
    _file698.unlink()

    _ts698 = _code698 / "login.ts"
    _ts698.write_text("// Implements: SPEC-AUTH-001 @login\n"
                      "export const login = async (\n  user: string,\n  password: string,\n): Promise<void> => {};\n",
                      encoding="utf-8")
    r = run(_impl698, _specs698, _code698, _id698)
    check("698 multiline TypeScript arrow definition", r.returncode == 0 and "束縛なし" not in r.stdout)
    _ts698.write_text("/// Implements: SPEC-AUTH-001 @login\nfunction login() {}\n", encoding="utf-8")
    r = run(_impl698, _specs698, _code698, _id698)
    check("698 triple slash binding", r.returncode == 0 and "束縛なし" not in r.stdout)
    r = run(_contract698, _specs698, _code698, "login.ts")
    check("698 contract parses triple slash binding", r.returncode == 0 and "束縛された項目:" in r.stdout)

    for _comment698 in ("/*\nfunction login() {}\n*/", "// function login() {}"):
        _ts698.write_text("// Implements: SPEC-AUTH-001 @login\n" + _comment698 + "\n", encoding="utf-8")
        r = run(_impl698, _specs698, _code698, _id698)
        check(f"698 commented TypeScript definition rejected ({_comment698[:2]})",
              r.returncode == 1 and "アンカーの定義なし" in r.stdout)
    _ts698.unlink()
    _file698.write_text("# Implements: SPEC-AUTH-001 @login\n# def login(): pass\n", encoding="utf-8")
    r = run(_impl698, _specs698, _code698, _id698)
    check("698 commented Python definition rejected", r.returncode == 1 and "アンカーの定義なし" in r.stdout)
    _file698.unlink()

    _sql698 = _code698 / "users.sql"
    for _table698 in ('"users"', 'public."users"', '"public"."users"', '`public`.`users`', '[public].[users]'):
        _sql698.write_text(f"-- Implements: SPEC-AUTH-001 @users\nCREATE TABLE IF NOT EXISTS {_table698} (id INT);\n",
                           encoding="utf-8")
        r = run(_impl698, _specs698, _code698, _id698)
        check(f"698 quoted SQL table definition ({_table698})", r.returncode == 0 and "束縛なし" not in r.stdout)
    _sql698.write_text("-- Implements: SPEC-AUTH-001 @users\n-- CREATE TABLE users (id INT);\n", encoding="utf-8")
    r = run(_impl698, _specs698, _code698, _id698)
    check("698 commented SQL definition rejected", r.returncode == 1 and "アンカーの定義なし" in r.stdout)
    _sql698.write_text('/*\nCREATE TABLE "users" (id INT);\n*/\n-- Implements: SPEC-AUTH-001 @users\n', encoding="utf-8")
    r = run(_impl698, _specs698, _code698, _id698)
    check("698 block commented SQL definition rejected", r.returncode == 1 and "アンカーの定義なし" in r.stdout)
    _sql698.unlink()

    _file698.write_text("# Implements: SPEC-AUTH-001\n", encoding="utf-8")
    _reverse698 = _code698 / "specs" / "yaml"
    _reverse698.mkdir(parents=True)
    (_reverse698 / "SPEC-AUTH-001.yaml").write_text("id: SPEC-AUTH-001\ntype: specification\n", encoding="utf-8")
    (_reverse698 / "REQ-AUTH-001.yaml").write_text(
        "id: REQ-AUTH-001\ntype: requirement\nlinks:\n  downstream: [SPEC-AUTH-001]\n", encoding="utf-8")
    (_reverse698 / "DEC-0001.yaml").write_text(
        "id: DEC-0001\ntype: decision\nlinks:\n  upstream: [REQ-AUTH-001]\n", encoding="utf-8")
    r = run(_contract698, _reverse698.parent, _code698, "login.py")
    check("698 contract follows reverse upstream and downstream links transitively", r.returncode == 0
          and all(x in r.stdout for x in ("REQ-AUTH-001", "DEC-0001")))

    # Regression tests for the second independent review.
    _external698 = ("TEST-123", "SPEC-AUTH-1234", "SPEC-AUTH-12", "SPEC-AUTH2-123",
                    "SPEC-AUTH-123-extra", "DEC-12345")
    _file698.write_text("# Implements: SPEC-AUTH-001 / " + " / ".join(_external698) + "\n", encoding="utf-8")
    r = run(_impl698, _specs698, _code698, _id698)
    check("698 malformed TORA IDs are ignored", r.returncode == 0 and "束縛なし" not in r.stdout)
    r = run(_contract698, _specs698, _code698, "login.py")
    check("698 contract ignores malformed TORA IDs", r.returncode == 0 and _id698 in r.stdout
          and all(iid not in r.stdout for iid in _external698))
    _file698.write_text("# Implements: SPEC-AUTH-001 / DEC-9999\n", encoding="utf-8")
    r = run(_impl698, _specs698, _code698, _id698)
    check("698 unknown domainless TORA ID is rejected", r.returncode == 1 and "未知の束縛: DEC-9999" in r.stdout)

    for _quote698 in ('"""', "'''"):
        _file698.write_text(f"# Implements: SPEC-AUTH-001 @login\n{_quote698}\n/*\n{_quote698}\ndef login(): pass\n",
                            encoding="utf-8")
        r = run(_impl698, _specs698, _code698, _id698)
        check(f"698 docstring comment marker preserves real definition ({_quote698})",
              r.returncode == 0 and "束縛なし" not in r.stdout)
        _file698.write_text(f"# Implements: SPEC-AUTH-001 @login\n{_quote698}\ndef login(): pass\n{_quote698}\n",
                            encoding="utf-8")
        r = run(_impl698, _specs698, _code698, _id698)
        check(f"698 docstring example is not a definition ({_quote698})",
              r.returncode == 1 and "アンカーの定義なし" in r.stdout)
    _file698.unlink()

    for _arrow698 in ("const login: (user: string) => void = (user) => {}",
                      "const login = <T>(user: T): T => user"):
        _ts698.write_text("// Implements: SPEC-AUTH-001 @login\n" + _arrow698 + "\n", encoding="utf-8")
        r = run(_impl698, _specs698, _code698, _id698)
        check(f"698 TypeScript arrow definition ({_arrow698})",
              r.returncode == 0 and "束縛なし" not in r.stdout)

    for _label698, _definition698 in (
        ("multiline function type", "export const login: (\n  user: string,\n) => void = (user) => {};"),
        ("nested generic", "const login = <T extends Map<string, Array<string>>>(user: T): T => user;"),
        ("typed let", "export let login: string = 'login';"),
        ("var definition", "var login = 1;"),
        ("declare const", "export declare const login: string;"),
    ):
        _ts698.write_text("// Implements: SPEC-AUTH-001 @login\n" + _definition698 + "\n", encoding="utf-8")
        r = run(_impl698, _specs698, _code698, _id698)
        check(f"698 TypeScript symbol definition ({_label698})",
              r.returncode == 0 and "束縛なし" not in r.stdout)

    for _definition698 in ("const loginOther = 1;", "// const login = 1;", "login = 1;"):
        _ts698.write_text("// Implements: SPEC-AUTH-001 @login\n" + _definition698 + "\n", encoding="utf-8")
        r = run(_impl698, _specs698, _code698, _id698)
        check(f"698 TypeScript missing symbol definition ({_definition698})",
              r.returncode == 1 and "アンカーの定義なし" in r.stdout)

    _ts698.unlink()
    for _suffix698, _definition698 in (
        ("ts", "login() {}"),
        ("ts", "async login() {}"),
        ("ts", "public async login(user: string): Promise<boolean> {}"),
        ("java", "public void login() {}"),
        ("cs", "public async Task<bool> login() {}"),
    ):
        _method698 = _code698 / f"Login.{_suffix698}"
        _method698.write_text("// Implements: SPEC-AUTH-001 @login\nclass Login {\n  "
                              + _definition698 + "\n}\n", encoding="utf-8")
        r = run(_impl698, _specs698, _code698, _id698)
        check(f"698 class method definition ({_definition698})",
              r.returncode == 0 and "IMPL CHECK: OK" in r.stdout)
        _method698.unlink()

    for _call698 in ("login();", "await login()", "obj.login()", "return login();",
                    "loginOther() {}", "// async login() {}"):
        _ts698.write_text("// Implements: SPEC-AUTH-001 @login\n" + _call698 + "\n", encoding="utf-8")
        r = run(_impl698, _specs698, _code698, _id698)
        check(f"698 missing method definition ({_call698})",
              r.returncode == 1 and "アンカーの定義なし" in r.stdout)


# 306. Issue #700: scenario-based E2E TESTs, evidence and blocked results.
with tempfile.TemporaryDirectory(dir=REPO / "tests") as _tmp700:
    _c700 = pathlib.Path(_tmp700) / "example"
    shutil.copytree(EXAMPLE, _c700)
    _specs700 = _c700 / "specs"
    _yaml700 = _specs700 / "yaml"
    _test700 = _yaml.safe_load((_yaml700 / "tests/auth/TEST-AUTH-007.yaml").read_text(encoding="utf-8"))
    _flow700 = _yaml.safe_load((_yaml700 / "flows/auth/FLOW-AUTH-001.yaml").read_text(encoding="utf-8"))
    _id700 = _test700["id"]
    check("700 E2E sample is a FLOW scenario with reciprocal links",
          _test700["kind"] == "e2e" and _test700["target"] == _flow700["id"]
          and _flow700["id"] in _test700["links"]["upstream"]
          and _id700 in _flow700["links"]["downstream"]
          and _test700["preconditions"] and len(_test700["steps"]) >= 3
          and all(step["action"] and step["expected"] for step in _test700["steps"])
          and _test700["automation"] == "not_yet")
    r = run(VAL / "validate.py", _specs700)
    check("700 E2E sample validates without execution records",
          r.returncode == 0 and "0 errors, 0 warnings" in r.stdout, r.stdout[-300:])
    r = run(BLD / "build.py", _specs700)
    _md700 = (_specs700 / "markdown/tests/auth/TEST-AUTH-007.md").read_text(encoding="utf-8")
    _html700 = (_specs700 / "html/index.html").read_text(encoding="utf-8")
    check("700 E2E labels in generated Markdown and HTML",
          r.returncode == 0 and "| 種別 | E2E |" in _md700 and 'e2e:"E2E"' in _html700
          and _id700 in _html700)
    if _node584:
        _harness700 = pathlib.Path(_tmp700) / "e2e-label.js"
        _harness700.write_text(_harness584.read_text(encoding="utf-8").replace(
            "TEST-AUTH-001", _id700), encoding="utf-8")
        _render700 = subprocess.run([_node584, str(_harness700), str(_specs700 / "html/index.html")],
                                    capture_output=True, text=True)
        check("700 E2E label renders on the HTML item page",
              _render700.returncode == 0 and ">E2E<" in json.loads(_render700.stdout)["test"],
              _render700.stderr[-300:])
    for _script700 in ("build.py", "build_html.py"):
        _source700 = (BLD / _script700).read_bytes()
        check(f"700 {_script700} copies match",
              all((base / _script700).read_bytes() == _source700 for base in (
                  SKILLS / "tora-project-init/assets/scaffold/specs/yaml/tools",
                  EXAMPLE / "specs/yaml/tools")))
    _results700 = _yaml700 / "_plans/test-results.yaml"
    _pass700 = {"test": _id700, "test_version": _test700["version"],
                "executed_at": "2026-11-20", "result": "pass",
                "environment": "Chromium / test",
                "evidence": ["screenshots/login.png", "https://ci.example/runs/700"],
                "note": "ログイン失敗、ロック、自動解除、再ログイン"}
    _blocked700 = {"test": _id700, "test_version": _test700["version"],
                   "executed_at": "2026-11-21", "result": "blocked",
                   "note": "検証環境が利用できず未実施"}
    for _records700, _status700 in (([_pass700], "問題なし"),
                                     ([_pass700, _blocked700], "最新blocked")):
        _results700.write_text(_yaml.safe_dump(_records700, allow_unicode=True), encoding="utf-8")
        r = run(VAL / "validate.py", _specs700)
        check(f"700 {_records700[-1]['result']} execution record validates",
              r.returncode == 0, r.stdout[-300:])
        r = run(VAL / "checkup.py", _specs700)
        _row700 = next((line for line in r.stdout.splitlines()
                        if line.startswith(f"| {_id700} |") and _status700 in line), "")
        check(f"700 checkup reports {_status700} for E2E",
              r.returncode == 0 and bool(_row700), _row700)
    # A legacy project without an E2E item still validates.
    _results700.unlink()
    (_yaml700 / "tests/auth/TEST-AUTH-007.yaml").unlink()
    _flow700["links"]["downstream"].remove(_id700)
    (_yaml700 / "flows/auth/FLOW-AUTH-001.yaml").write_text(
        _yaml.safe_dump(_flow700, allow_unicode=True, sort_keys=False), encoding="utf-8")
    r = run(VAL / "validate.py", _specs700)
    check("700 existing project without E2E validates", r.returncode == 0, r.stdout[-300:])
for _path700, _words700 in (
    ("tora-author/references/writing-test.md", ("仕様単位TEST", "フロー単位TEST", "画面単位スモーク",
      "1対1原則", "kind: e2e", "target", "links", "シナリオ形式", "全画面", "validate", "#691",
      "検証用データを基本", "認証情報・個人情報", "伏せる")),
    ("tora-author/SKILL.md", ("主要フロー", "kind: e2e")),
    ("tora-author/references/frontend-backend.md", ("主要フロー", "kind: e2e")),
    ("tora-implement/SKILL.md", ("実ブラウザ", "実データ", "実API", "test-results.yaml",
      "environment", "evidence", "note", "result: blocked", "自律モード", "捏造",
      "仕様の穴", "実装不具合", "tora-author", "書き戻し", "再実行", "手動", "ブラウザ操作",
      "手順5のE2Eが成功するまで done の記録を保留", "in_progress に戻す", "既存プロジェクトの改修時も",
      "E2E実行前に tora-author へ差し戻して作成", "実アプリ・実端末", "検証用データを基本", "認証情報・個人情報", "伏せる")),
    ("tora-implement/templates/implement-spec.prompt.md", ("実ブラウザ", "result: blocked", "完了扱いにしない",
      "E2Eが成功するまで done の記録を保留", "in_progress に戻す", "既存プロジェクトの改修時も",
      "E2E実行前に tora-author へ差し戻して作成", "実アプリ・実端末", "検証用データを基本", "認証情報・個人情報", "伏せる")),
    ("tora-implement/references/traceability-in-code.md", ("手動E2E", "手動実施記録", "TEST IDを残す")),
):
    _doc700 = (SKILLS / _path700).read_text(encoding="utf-8")
    check(f"700 procedure keywords in {_path700}", all(word in _doc700 for word in _words700))


# 307. Issue #702: single code scan preserves traceability results.
with tempfile.TemporaryDirectory(dir=REPO / "tests") as _tmp702:
    _root702 = pathlib.Path(_tmp702)
    _specs702 = _root702 / "specs"
    _yaml702 = _specs702 / "yaml"
    _yaml702.mkdir(parents=True)
    _code702 = _root702 / "code"
    _code702.mkdir()
    _scripts702 = SKILLS / "tora-implement" / "scripts"
    _id702 = "SPEC-AUTH-001"
    _design702 = "DES-AUTH-001"
    _special702 = "SPEC.special"
    for _item702 in (
        {"id": _id702, "type": "specification"},
        {"id": _design702, "type": "design",
         "functions": [{"name": "login"}, {"name": "obj.run"}]},
        {"id": _special702, "type": "specification"},
        {"id": "TEST-AUTH-001", "type": "test", "target": _id702},
        {"id": "TEST-AUTH-002", "type": "test", "target": _id702},
    ):
        (_yaml702 / (_item702["id"] + ".yaml")).write_text(
            json.dumps(dict(_item702, status="approved")), encoding="utf-8")
    _file702 = _code702 / "a.py"
    for _prefix702, _suffix702, _expected702 in (
        ("A", "", False), ("1", "", False), ("-", "", False),
        ("", "A", False), ("", "1", False), ("", "-", False),
        ("x", "", True), ("", "x", True), ("", "", True),
    ):
        _file702.write_text(_prefix702 + _id702 + _suffix702, encoding="utf-8")
        r = run(_scripts702 / "impl_check.py", _specs702, _code702, _id702)
        check(f"702 ID boundary {_prefix702!r}/{_suffix702!r}",
              r.returncode == (0 if _expected702 else 1)
              and ("FOUND:" in r.stdout) == _expected702)
    _file702.write_text(f"{_design702} xlogin login_ 1login login2 obj.run", encoding="utf-8")
    r = run(_scripts702 / "impl_check.py", _specs702, _code702, _design702)
    check("702 name boundaries and special name fallback", r.returncode == 1
          and "MISSING NAME (not in code): login (function" in r.stdout
          and "MISSING NAME (not in code): obj.run" not in r.stdout)
    _file702.write_text(f"{_design702} login obj.run {_special702}", encoding="utf-8")
    r = run(_scripts702 / "impl_check.py", _specs702, _code702, _design702, _special702)
    check("702 special ID and name references", r.returncode == 0)
    r = run(_scripts702 / "contract.py", _specs702, _code702, "a.py")
    check("702 contract reference order", r.returncode == 0
          and r.stdout.splitlines()[1:] == ["束縛なし", "ID参照:",
              f"  {_design702} （設計）", f"  {_special702} （機能仕様）"])
    _file702.write_text(f"# Implements: {_id702} @login / {_id702} @missing / DEC-9999\n"
                        "def login(): pass\n# def missing(): pass\n", encoding="utf-8")
    r = run(_scripts702 / "impl_check.py", _specs702, _code702, _id702)
    check("702 anchor and unknown binding order", r.returncode == 1
          and r.stdout.splitlines() == [
              f"アンカーの定義なし: {_id702} -> a.py @missing",
              "未知の束縛: DEC-9999 -> a.py",
              f"FOUND: {_id702} -> a.py",
              "IMPL CHECK: NG (0 blocked, 0 missing, 0 missing names, 2 binding errors)",
          ])
    r = run(_scripts702 / "impl_check.py", _specs702, _code702, "unknown")
    check("702 unknown requested ID", r.returncode == 1
          and r.stdout == "UNKNOWN: unknown (not in specs)\nIMPL CHECK: NG\n")
    for _name702 in ("a.py", "b.py", "c.py", "d.py"):
        (_code702 / _name702).write_text(_id702, encoding="utf-8")
    r = run(_scripts702 / "impl_check.py", _specs702, _code702, _id702)
    check("702 first three files and warning", r.returncode == 0
          and r.stdout.splitlines() == [f"警告 (束縛なし): {_id702}",
              f"FOUND: {_id702} -> a.py, b.py, c.py",
              "IMPL CHECK: OK (1 targets referenced, 0 context items)"])
    _file702.write_text(f"A{_id702}9 TEST-AUTH-0011 TEST-AUTH-002", encoding="utf-8")
    (_code702 / "b.py").write_text("TEST-AUTH-002 TEST-AUTH-001", encoding="utf-8")
    (_code702 / "generated").mkdir()
    (_code702 / "generated" / "skip.py").write_text("TEST-AUTH-001", encoding="utf-8")
    (_code702 / "invalid.py").write_bytes(b"TEST-AUTH-002\xff")
    r = run(_scripts702 / "semantic_prep.py", _specs702, _code702, _id702)
    check("702 semantic substring mentions for multiple tests", r.returncode == 0
          and r.stdout.split("## Code files mentioning ", 1)[1] ==
          f"{_id702}\n- a.py\n- c.py\n- d.py\n\n"
          "## Code files mentioning TEST-AUTH-001\n- a.py\n- b.py\n\n"
          "## Code files mentioning TEST-AUTH-002\n- a.py\n- b.py\n")

with tempfile.TemporaryDirectory(dir=REPO / "tests") as _tmp702:
    _root702 = pathlib.Path(_tmp702)
    _specs702 = _root702 / "specs"
    _yaml702 = _specs702 / "yaml"
    _yaml702.mkdir(parents=True)
    _code702 = _root702 / "code"
    _code702.mkdir()
    (_yaml702 / "123.yaml").write_text(
        "id: 123\ntype: specification\nstatus: approved\n", encoding="utf-8")
    r = run(_scripts702 / "impl_check.py", _specs702, _code702)
    check("702 numeric ID with no code files", r.returncode == 1
          and "MISSING (no code reference): 123" in r.stdout)


# 308. Issue #705: reconcile approval summaries with actual review records.
_hb705 = (SKILLS / "tora-router/references/handback-guide.md").read_text(encoding="utf-8")
_gate705 = section(_hb705, "## レビュー結果の照合")
check("705 approval gate checks review records including archived rounds",
      all(w in _gate705 for w in ("承認を依頼する前に", "レビューレポート",
          "specs/yaml/_plans/", "archive/", "そのものを開く", "再レビュー前の指摘の対応状況",
          "未解決の必須と提案の件数・内容を承認依頼の要約と照合する",
          "サマリ行だけで判断せず", "記録と要約が一致することを確認する")))
check("705 unresolved findings cannot be hidden at approval",
      "未解決の必須の指摘が残っている場合や、実施すべきレビューの記録を照合できない場合は、承認を依頼しない" in _gate705
      and "未解決の提案が残る場合は、件数と内容と、各提案の実施／見送りの扱い" in _gate705
      and "要約で「指摘なし」とは書かない" in _gate705)
_format705 = section(_hb705, "## 承認依頼の型")
check("705 approval format reports mandatory zero and remaining proposals",
      "参照した記録、未解決の必須0件、残る提案の件数・一覧と実施／見送りの扱い" in _format705
      and "残る提案が無い場合は提案0件と示す" in _format705
      and "レビューを省略した場合は、省略した旨と理由を示す" in _format705)
check("705 pre-review confirmations are outside reconciliation",
      "レビュー記録の作成前に行う確認（方針候補の確認や変更提案の承認など）は、この照合の対象にしない" in _gate705)
_change705 = section(
    (SKILLS / "tora-router/references/change-proposal.md").read_text(encoding="utf-8"),
    "## 手順")
check("705 change proposal flow reaches reconciliation rules",
      "承認を依頼する前に、提案の差分について tora-review の仕様レビューを必須で実施" in _change705
      and "`handback-guide.md` の「承認依頼の型」" in _change705
      and "仕様レビューを経た承認依頼では、依頼の前に「レビュー結果の照合」を行い" in _format705)
for _path705, _heading705, _words705 in (
    ("tora-author/SKILL.md", "### 8. 承認を依頼する", ("承認依頼の前に",)),
    ("tora-implement/SKILL.md", "### 9. コードレビューをする",
     ("完了報告の前に", "未解決の必須の指摘が残っている場合は完了として報告しない")),
    ("tora-implement/references/report-format.md", "## 必須の内容", ("記録との照合結果も含める",)),
    ("tora-router/references/delegation-guide.md", "## ゲートでの確認", ("仕様レビューを経た承認依頼の前には、メインが",)),
    ("tora-router/references/autonomous-mode.md", "## 完成時の報告",
     ("完成時の一括承認依頼の前にも、仕様レビューとコードレビューについて", "照合結果を承認依頼に含める")),
):
    _doc705 = section((SKILLS / _path705).read_text(encoding="utf-8"), _heading705)
    check(f"705 review reconciliation referenced in {_path705}",
          "handback-guide.md` の「レビュー結果の照合」" in _doc705
          and all(w in _doc705 for w in _words705))


# 309. Issue #706: hearing question format, consistency checks and work memo.
_hr706 = (SKILLS / "tora-author/references/hearing.md").read_text(encoding="utf-8")
_questions706 = _hr706.split("## 質問の選び方と聞き終わり\n", 1)[1].split("\n## ", 1)[0]
_result706 = _hr706.split("## ヒアリング結果の提示\n", 1)[1].split("\n## ", 1)[0]
_memo706 = _hr706.split("## 作業メモと中断・再開\n", 1)[1].split("\n## ", 1)[0]
check("706 judgment questions offer choices and free text, fact checks can be open-ended",
      "判断が要る質問は、選択肢と自由記述の形で示し" in _questions706
      and "提示した案以外の回答も受け付ける" in _questions706
      and "選ぶと何が変わるかを添えて示す" in _questions706
      and "選択肢で答えるのが適さない質問は、自由記述など答えやすい形で聞く" in _questions706)
check("706 hearing ends only after answer contradictions are resolved",
      "集まった回答どうしの矛盾や食い違いが解消済みである" in _questions706)
check("706 hearing choices avoid overlap and incomplete decisions",
      "選択肢同士の意味や適用範囲が重ならない" in _questions706
      and "どの選択肢を選んでも聞きたい判断に漏れが残らないかを確認する" in _questions706)
check("706 inconsistent answers return to the relevant questions before item creation",
      "項目を作る前に、回答どうしに矛盾や食い違いがないかを点検する" in _result706
      and "該当する質問に戻り、どの回答がどう食い違うかを示してユーザーに確認する" in _result706
      and "回答が変わったら改めて点検し、矛盾や食い違いが解消するまで項目を作らない" in _result706
      and "点検済みの回答をもとに結果をまとめてユーザーへ提示し、確認を得る" in _result706)
check("706 checked answers feed the existing hearing result categories",
      "矛盾点検後の回答に従って、決まったこと、「おまかせ」で決めたこと、未決定・不足に反映する" in _result706
      and "おすすめの選択肢を選んだ場合も含む" in _result706)
check("706 existing work memo preserves questions, answers and consistency checks for resume",
      "置き場所は `specs/yaml/_plans/<YYYY-MM-DD>-<作業名>-hearing.md`" in _memo706
      and "質問内容、提示した選択肢（選ぶと何が変わるかを含む）、回答（未回答の場合はその旨）をメモ本文に残す" in _memo706
      and "未実施、矛盾なし、食い違った質問と回答、確認の結果と未解消の点" in _memo706
      and "質問を提示した時点と回答を受けた時点、矛盾点検をした時点で更新する" in _memo706
      and "確認し直す質問は、次に必要な回答・作業に残し" in _memo706
      and "再開時はメモ本文の質問と回答、矛盾点検の結果を読み直して続きから進める" in _memo706)


# 310. Issue #707: record rejected alternatives and avoid repeated proposals.
_dec707 = (SKILLS / "tora-author/references/writing-others.md").read_text(encoding="utf-8")
_dec707 = _dec707.split("## 決定記録\n", 1)[1].split("\n## ", 1)[0]
check("707 DEC records alternatives even when none were considered",
      all(word in _dec707 for word in ("検討した代替案とそれぞれの却下理由は省略しない",
                                     "代替案が無い場合", "alternatives", "option", "rejected_reason")))
check("707 DEC recording threshold",
      all(word in _dec707 for word in ("再提案されそうな判断", "影響が残る判断",
                                     "細かな判断のすべてに DEC を作る必要はない")))
check("707 non-DEC rejection record and decision maker",
      all(word in _dec707 for word in ("要件に上げない要望", "ヒアリング中に見送った案",
                                     "作業メモ", "レビューレポート", "見送った案とその理由",
                                     "誰の判断か", "ユーザーの選択", "「おまかせ」や自律モード",
                                     "再検討する条件")))
check("707 avoid repeated proposals unless conditions change",
      all(word in _dec707 for word in ("再レビューや作業の再開時には、既存の見送り記録を確認してから進める",
                                     "同じ作業では、見送った案を再提案しない",
                                     "新しい情報によって前提や条件が変わった場合",
                                     "何が変わったかを示して見直す", "未決事項として扱う")))
for _path707, _link707 in (
    ("tora-author/references/hearing.md", "writing-others.md#決定記録"),
    ("tora-review/SKILL.md", "../tora-author/references/writing-others.md#決定記録"),
    ("tora-review/references/checklists.md", "../../tora-author/references/writing-others.md#決定記録"),
):
    _doc707 = (SKILLS / _path707).read_text(encoding="utf-8")
    check(f"707 canonical decision guidance in {_path707}", f"]({_link707})" in _doc707)


# 311. Issue #711: item impact groups candidates by shortest distance in both directions.
with tempfile.TemporaryDirectory() as work711:
    specs711 = pathlib.Path(work711) / "specs"
    source711 = specs711 / "yaml"
    project711 = source711 / "_project"
    project711.mkdir(parents=True)
    (project711 / "errors.yaml").write_text("errors: [{code: E1}]\n", encoding="utf-8")
    for id711, type711, title711, links711 in (
        ("SPEC", "specification", "起点", {
            "upstream": ["REQ-Z", "REQ-A", "MISSING", {"bad": 1}],
            "downstream": ["STATE", "FLOW", "MISSING", ["bad"]],
        }),
        ("REQ-Z", "requirement", "要件Z", {"upstream": ["GOAL"]}),
        ("REQ-A", "requirement", "要件A", {"upstream": ["GOAL"]}),
        ("GOAL", "goal", "目標", ["invalid"]),
        ("STATE", "state", "状態", {"downstream": ["TEST", "DES"]}),
        ("FLOW", "flow", "フロー", {"downstream": ["TEST", "STATE"]}),
        ("TEST", "test", "試験", {"downstream": "REQ-Z"}),
        ("DES", "design", "設計", {"downstream": ["API"]}),
        ("API", "interface", "連携", {"downstream": 42}),
    ):
        item711 = {"id": id711, "type": type711, "title": title711, "links": links711}
        if id711 == "SPEC":
            item711["error_codes"] = ["E1"]
        (source711 / f"{id711}.yaml").write_text(json.dumps(item711, ensure_ascii=False),
                                                  encoding="utf-8")

    r711 = run(VAL / "impact.py", specs711, "SPEC")
    check("711 item candidates use ID-ordered shortest paths through FLOW and STATE",
          r711.returncode == 0 and r711.stdout.splitlines() == [
              "target: SPEC 起点",
              "impact candidates (review required):",
              "upstream:",
              "  direct:",
              "    REQ-A [requirement] 要件A (1 hop, via SPEC -> REQ-A)",
              "    REQ-Z [requirement] 要件Z (1 hop, via SPEC -> REQ-Z)",
              "  indirect:",
              "    GOAL [goal] 目標 (2 hops, via SPEC -> REQ-A -> GOAL)",
              "downstream:",
              "  direct:",
              "    FLOW [flow] フロー (1 hop, via SPEC -> FLOW)",
              "    STATE [state] 状態 (1 hop, via SPEC -> STATE)",
              "  indirect:",
              "    DES [design] 設計 (2 hops, via SPEC -> STATE -> DES)",
              "    TEST [test] 試験 (2 hops, via SPEC -> FLOW -> TEST)",
              "    API [interface] 連携 (3 hops, via SPEC -> STATE -> DES -> API)",
          ], r711.stderr)

    r711 = run(VAL / "impact.py", specs711, "--registry", "errors", "E1")
    check("711 registry impact retains link order for equal paths and the existing format",
          r711.returncode == 0 and r711.stdout.splitlines() == [
              "registry: errors E1",
              "direct references (via error_codes):",
              "  SPEC 起点 (via error_codes)",
              "downstream (transitive):",
              "  FLOW フロー (via SPEC links.downstream, 1 hops)",
              "  STATE 状態 (via SPEC links.downstream, 1 hops)",
              "  DES 設計 (via SPEC -> STATE links.downstream, 2 hops)",
              "  TEST 試験 (via SPEC -> STATE links.downstream, 2 hops)",
              "  API 連携 (via SPEC -> STATE -> DES links.downstream, 3 hops)",
          ], r711.stderr)


failed = [n for n, ok, _ in results if not ok]
print(f"\n{len(results) - len(failed)}/{len(results)} passed")
sys.exit(1 if failed else 0)
