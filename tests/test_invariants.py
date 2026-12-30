"""同じ変更を異なる承認範囲・入力状態・時点で照合する。"""

from datetime import datetime
from itertools import product
import json
from unittest.mock import patch

from test_workflow import R1, R2, REQ, SPEC, TEST, ProjectTest
from tora_lib.approval import differences
from tora_lib.project import Project
from tora_lib.report import display_rows
from tora_lib.revision import BUILD_RECORD, build_inputs, digest, snapshot, specification
from tora_lib.workflow import frozen_completion, load_changes, workflow


class InvariantTest(ProjectTest):
    def load_project(self):
        project = Project(self.root)
        project.configure()
        project.load()
        self.assertEqual(project.errors, [])
        return project

    def test_approval_scope_by_role_and_operation(self):
        self.sample()
        spec_path = self.req.with_name(f"{SPEC}.yaml")
        test_path = self.req.with_name(f"{TEST}.yaml")
        params_path = self.sources / "params.yaml"
        spec, test, req = map(self.read, (spec_path, test_path, self.req))
        param = self.read(params_path)["parameters"][0]
        change = {**self.read(self.change), "kind": "change"}

        def write_item(role, value):
            if role in ("対象", "下流"):
                if value is None:
                    test_path.unlink(missing_ok=True)
                else:
                    self.write(test_path, {**test, "title": f"テスト{value}"})
            else:
                rows = [] if value is None else [{**param, "value": value}]
                self.write(params_path, {"parameters": rows})
                refs = [param["name"]] if role == "上流" and rows else []
                self.write(self.req, {**req, "uses_params": refs})

        # SPEC の更新を固定し、同じ TEST を対象に含めるか下流に残すかを切り替える。
        # パラメータは REQ を経由する間接上流と、参照のない項目の両方で試す。
        operations = {
            "add": (None, 2, "追加", "依存追加"),
            "update": (1, 2, "更新", "依存変更"),
            "delete": (1, None, "削除", "依存解除"),
        }
        for role, operation in product(("対象", "上流", "下流", "無関係"), operations):
            with self.subTest(role=role, operation=operation):
                old, new, target_action, upstream_action = operations[operation]
                self.write(spec_path, spec)
                self.write(test_path, test)
                self.write(params_path, {"parameters": [param]})
                self.write(self.req, req)
                write_item(role, old)
                before = self.load_project()
                base = snapshot(before)
                self.write(spec_path, {**spec, "title": "変更後の仕様"})
                control = self.load_project()
                write_item(role, new)
                after = self.load_project()
                self.assertNotEqual(specification(control), specification(after))

                targets = {"add": [], "update": [SPEC], "delete": []}
                expected = [(SPEC, "更新")]
                if role == "対象":
                    targets[operation].append(TEST)
                    expected.append((TEST, target_action))
                elif role == "上流":
                    expected.append((f"params:{param['name']}", upstream_action))
                    if operation != "update":
                        expected.append((REQ, "依存変更"))
                scoped = {**change, "base_revision": specification(before), "targets": targets}
                rows = differences(base, snapshot(after, scoped))
                self.assertCountEqual([(row["id"], row["action"]) for row in rows], expected)
                for row in rows:
                    self.assertEqual(row["before"], before.nodes.get(row["id"]))
                    self.assertEqual(row["after"], after.nodes.get(row["id"]))
                if role in ("下流", "無関係"):
                    self.assertEqual(specification(control, scoped), specification(after, scoped))
                    self.assertEqual(rows, differences(base, snapshot(control, scoped)))
                else:
                    self.assertNotEqual(specification(control, scoped), specification(after, scoped))

    def test_typed_values_in_differences_and_revisions(self):
        self.sample()
        path = self.sources / "params.yaml"
        param = self.read(path)["parameters"][0]
        key = f"params:{param['name']}"
        change = self.read(self.change)
        change["targets"] = {"add": [], "update": [key], "delete": []}

        def load_value(value, scope):
            self.write(path, {"parameters": [{**param, "value": value}]})
            project = self.load_project()
            self.assertEqual(json.dumps(project.nodes[key]["value"]), json.dumps(value))
            return snapshot(project, scope), specification(project, change)

        # Python の == では False、0、0.0 が同値になる。入れ子でも型を区別する。
        values = {"bool": False, "int": 0, "float": 0.0, "str": "0", "null": None, "list": [], "dict": {}}
        shapes = {
            "scalar": values,
            "mapping": {name: {"limits": [value]} for name, value in values.items()},
            "list": {name: [{"limit": value}] for name, value in values.items()},
        }
        for shape, cases in shapes.items():
            # 同値の再掲も独立した正本から読み、全体版と承認範囲の版を比較する。
            bases = {name: load_value(value, None) for name, value in cases.items()}
            currents = {name: load_value(value, change) for name, value in cases.items()}
            for left, right in product(cases, repeat=2):
                with self.subTest(shape=shape, before=left, after=right):
                    base, old_version = bases[left]
                    current, new_version = currents[right]
                    old, new = base["content"][key]["value"], current["content"][key]["value"]
                    rows = differences(base, current)
                    self.assertEqual(digest(old) == digest(new), left == right)
                    self.assertEqual(old_version == new_version, left == right)
                    if left == right:
                        self.assertEqual(rows, [])
                    else:
                        self.assertEqual([(row["id"], row["action"]) for row in rows], [(key, "更新")])
                        for side, expected in (("before", cases[left]), ("after", cases[right])):
                            self.assertEqual(json.dumps(rows[0][side]["value"]), json.dumps(expected))

    def test_build_inputs_include_display_rows(self):
        self.sample()
        self.append({"type": "question", "topic": "表示位置"},
                    {"type": "confirmation", "topic": "上限", "owner": "依頼者", "evidence": "回答"})
        project = self.load_project()
        load_changes(project)
        units = workflow(project, building=True)["changes"]
        revision = specification(project)
        original = build_inputs(project, revision, units)
        for section in ("questions", "confirmations", "decisions"):
            with self.subTest(section=section):
                rows = display_rows(project, units)
                selected = rows[section]["agreed"] if section == "decisions" else rows[section]
                selected[0]["text"] = "表示行だけを変更"
                with patch("tora_lib.report.display_rows", return_value=rows):
                    changed = build_inputs(project, revision, units)
                self.assertNotEqual(changed["rendering"], original["rendering"])

    def test_generated_state_by_record_file_and_rendering(self):
        revision = self.sample()["revision"]
        self.append({"type": "confirmation", "topic": "上限", "owner": "依頼者", "evidence": "回答"},
                    self.exception(revision, "上限"))
        record = self.root / BUILD_RECORD
        output = self.specs / "spec.html"
        with patch("tora_lib.workflow.datetime") as clock:
            clock.now.return_value = datetime(2099, 1, 1, 12)
            built = self.run_cli("build")
            saved, rendered = record.read_bytes(), output.read_bytes()
            damaged = {**json.loads(saved), "checksum": "0" * 64}
            # 期限をまたぐと正本の版と変更記録を保ったまま描画する工程が変わる。
            for record_state, file_state, input_matches in product(
                    ("missing", "damaged", "valid"), ("matching", "modified", "missing"), (True, False)):
                with self.subTest(record=record_state, file=file_state, rendering=input_matches):
                    if record_state == "missing":
                        record.unlink(missing_ok=True)
                    elif record_state == "damaged":
                        record.write_text(json.dumps(damaged), encoding="utf-8")
                    else:
                        record.write_bytes(saved)
                    if file_state == "missing":
                        output.unlink(missing_ok=True)
                    else:
                        output.write_bytes(rendered if file_state == "matching" else rendered + b"\n")
                    clock.now.return_value = datetime(2099, 1, 1 if input_matches else 2, 12)
                    state = self.run_cli("status")
                    self.assertEqual(state["project_revision"], built["project_revision"])
                    self.assertEqual(state["phase"], "レビュー" if input_matches else "作成")
                    expected = "missing" if record_state == "missing" else "stale"
                    if record_state == "valid" and file_state == "matching" and input_matches:
                        expected = "current"
                    self.assertEqual(state["generated_state"], expected)
                    self.assertEqual(state["review_prep"]["generated_state"], expected)

    def test_completion_evidence_before_and_after_changes(self):
        revision = self.sample()["revision"]
        semantic = self.start_verification(revision)
        waiver = {**self.exception(revision, R1), "implementation": semantic["implementation"],
                  "expires": "2026-01-10"}
        self.append({**semantic, "target": R1, "result": "partial"}, {**semantic, "target": R2}, waiver)
        original = self.read(self.req)
        edited = {**original, "title": "変更後の要件"}
        code = self.root / "code.py"
        original_code = code.read_bytes()
        self.addCleanup(code.write_bytes, original_code)
        with patch("tora_lib.workflow.datetime") as clock:
            clock.now.return_value = datetime(2026, 1, 10, 12)
            verified = self.run_cli("status")
            for completed in (False, True):
                if completed:
                    self.write(self.req, original)
                    code.write_bytes(original_code)
                    clock.now.return_value = datetime(2026, 1, 10, 12)
                    completed_at = "2026-01-10T12:00:00+09:00"
                    completion = self.complete(at=completed_at)
                    history = self.change.read_bytes()
                    self.assertEqual(self.read(self.change)["records"][-1], completion)
                    self.assertTrue(completion["completion_digest"])
                    expected = {**verified["completion_template"], "actor": "担当者",
                                "at": completed_at, "evidence": "完了確認"}
                    for field, value in expected.items():
                        self.assertEqual(completion[field], value)
                for edit, expired, code_changed in product((False, True), repeat=3):
                    with self.subTest(completed=completed, edit=edit, expired=expired, code_changed=code_changed):
                        self.write(self.req, edited if edit else original)
                        code.write_bytes(original_code + b"pass\n" if code_changed else original_code)
                        clock.now.return_value = datetime(2026, 1, 11 if expired else 10, 12)
                        state = self.run_cli("status")
                        self.assertEqual(state["project_revision"] != verified["project_revision"], edit)
                        if not completed:
                            self.assertEqual(state["revision"] != revision, edit)
                            self.assertEqual("completion_template" in state, not edit and not expired and not code_changed)
                            if not edit and not expired:
                                self.assertEqual(state["implementation_version"] != semantic["implementation"], code_changed)
                            continue
                        self.assertEqual(state["phase"], "完了")
                        self.assertEqual(state["revision"], completion["revision"])
                        self.assertEqual(state["implementation_version"], completion["implementation"])
                        self.assertEqual(state["implementation_files"], completion["implementation_files"])
                        self.assertEqual(state["test_plan_version"], completion["test_plan_version"])
                        self.assertEqual(self.change.read_bytes(), history)
                        change = self.read(self.change)
                        self.assertEqual(frozen_completion(change, change["records"]), completion)
