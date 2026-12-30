from copy import deepcopy
import hashlib
import shutil

import yaml

from test_workflow import ProjectTest, ROOT, SKILL, REQ, SPEC, TEST, R1, R2, copy_sample
from tora_lib.bindings import read_bindings
from tora_lib.intake import source_digest
from tora_lib.revision import candidate_digest


SAMPLE = ROOT / "examples/sample-intake"
MAP = "specs/intake/count.source-map.yaml"
DEC = "DEC-COUNT-001"


class IntakeTest(ProjectTest):
    def setUp(self):
        super().setUp()
        copy_sample(SAMPLE / "specs", self.specs)
        shutil.copytree(SAMPLE / "docs", self.root / "docs")
        for name in ("spec.md", "spec.html", "markdown", ".tora"):
            self.assertFalse((self.specs / name).exists(), name)
        self.map = self.root / MAP
        self.source = self.root / "docs/legacy-count.md"
        self.data = self.read(self.map)
        self.candidate = self.data["candidates"][0]
        self.entry = self.data["entries"][0]
        self.unit = self.read(self.change)

    def record(self, mode, *args, expected=0):
        return self.run_cli("import", "count", mode, "--actor", "担当者", "--evidence", "候補一覧",
                            *args, expected=expected)

    def check_error(self, category="structure"):
        result = self.run_cli("validate", expected=1)
        self.assertIn(category, [err["category"] for err in result["errors"]])

    def blocked(self, message, phase="作成"):
        result = self.run_cli("next")
        self.assertEqual(result["phase"], phase)
        self.assertIn(message, " ".join(result["stop_reasons"]))
        self.assertIn(message, " ".join(result["human_decisions"]))
        self.assertIn("references/intake.md", result["references"])
        self.assertNotIn("can_request", result)
        self.assertNotIn("can_approve", result)
        self.assertNotIn("can_implement", result)
        self.assertNotIn("completion_template", result)
        self.run_cli("request", "count", expected=1)

    def test_sample(self):
        for cmd in ("validate", "build", "status", "next", "import"):
            args = [cmd, "count"] if cmd == "import" else [cmd]
            result = self.run_cli(*args)
            self.assertEqual(result["phase"], "レビュー")
            self.assertEqual(result["warnings"], [])
            if cmd == "validate":
                self.assertNotIn("intake", result["changes"][0])
                continue
            self.assertIn("references/intake.md", result["references"])
            if cmd == "next":
                self.assertNotIn("intake", result)
                self.assertNotIn("intake", result["changes"][0])
                continue
            summary = result["changes"][0]["intake"][0]
            self.assertEqual(summary["path"], MAP)
            self.assertEqual(summary["digest"], candidate_digest(self.data))
            self.assertTrue(summary["confirmed"])
            self.assertEqual(summary["candidates"], [self.candidate])
            self.assertEqual(summary["counts"], {"mapped": 1, "pending": 0, "unconfirmed": 0, "out_of_scope": 0})
            self.assertEqual(summary["judgments"], [])
            self.assertEqual(summary["stop_reasons"], [])
        for name in ("spec.html", "spec.md"):
            self.assertIn(REQ, (self.specs / name).read_text())
        self.assertEqual([r["type"] for r in self.read(self.change)["records"]],
                         ["interview", "intake_presentation", "intake_confirmation"])
        self.assertIn("import", self.run_cli("help", human=True))
        help_text = self.run_cli("help", "import", human=True)
        for term in ("--present", "--confirm", "粒度確認は承認ではありません", "specs/intake/", "仕様レビュー",
                     "判断事項digest", "常時有効", "登録簿の行", "現在以前", "プロジェクトルート",
                     "specs/.tora/"):
            self.assertIn(term, help_text)
        # 変更IDなしの import は、使い方を示して止まる
        result = self.run_cli("import", expected=2)
        self.assertIn("変更IDを指定してください", result["message"])
        self.assertIn("変更IDを指定してください", self.run_cli("import", human=True, expected=2))

    def test_generated_state_tracks_full_maps_and_actual_sources(self):
        self.data["entries"].append(
            {"id": "other", "locator": "付録", "status": "out_of_scope", "reason": "別の領域"})
        self.write(self.map, self.data)
        self.record("--present")
        self.record("--confirm")

        def state():
            return self.run_cli("next")["changes"][0]["generated_state"]

        self.run_cli("build")
        self.assertEqual(state(), "current")
        self.data["entries"].reverse()
        self.write(self.map, self.data)
        self.assertEqual(state(), "stale")
        self.run_cli("build")
        self.assertEqual(state(), "current")
        self.data["entries"][0]["reason"] = "対象外の付録"
        self.write(self.map, self.data)
        self.assertEqual(state(), "stale")
        self.run_cli("build")
        self.assertEqual(state(), "current")
        self.source.write_text("原典を変更")
        self.assertEqual(state(), "stale")

    def test_change_and_map_paths(self):
        for maps in (None, [], [MAP, MAP], ["../count.source-map.yaml"], ["specs/intake/../count.source-map.yaml"],
                     ["specs/intake/./count.source-map.yaml"], ["specs//intake/count.source-map.yaml"],
                     ["specs/intake/sub/count.source-map.yaml"], ["specs/intake/count.yaml"], [str(self.map)]):
            with self.subTest(maps=maps):
                change = {**self.unit, "records": [], "source_maps": maps}
                if maps is None:
                    del change["source_maps"]
                self.write(self.change, change)
                self.check_error()
        for maps in ([], [MAP]):
            self.write(self.change, {**self.unit, "kind": "change", "records": [], "source_maps": maps})
            self.check_error()
        self.write(self.change, self.unit)
        self.map.unlink()
        self.check_error("reference")
        self.map.symlink_to(self.source)
        self.check_error()

    def test_minimal_source_map_in_guide(self):
        guide = (SKILL / "references/intake.md").read_text()
        example = guide.split("## 原典対応表の最小例", 1)[1].split("```yaml\n", 1)[1].split("```", 1)[0]
        path = "specs/intake/search.source-map.yaml"
        self.write(self.change, {**self.unit, "records": [], "source_maps": [path]})
        mapping = self.root / path
        mapping.write_text(example)
        result = self.run_cli("validate")
        self.assertEqual(result["errors"], [])
        self.assertEqual(result["phase"], "聞き取り")
        for group, field in ((None, "id"), ("candidates", "id"), ("candidates", "rationale")):
            with self.subTest(group=group, field=field):
                data = yaml.safe_load(example)
                row = data[group][0] if group else data
                del row[field]
                self.write(mapping, data)
                self.check_error()

    def test_structure(self):
        for field, value in (("unknown", True), ("candidates", []), ("entries", []),
                             ("entries", [self.entry, {**self.entry, "locator": "別の節"}]),
                             ("candidates", [self.candidate, {**self.candidate, "id": "other"}]),
                             ("candidates", [self.candidate, {**self.candidate, "title": "別の候補"}]),
                             ("source", {"locator": "文書", "path": "docs/legacy-count.md"})):
            with self.subTest(field=field, value=value):
                self.write(self.map, {**self.data, field: value})
                self.check_error()
        for changes in ({"order": 0}, {"order": True}, {"items": []}, {"items": [SPEC, SPEC]},
                        {"verified_by": ""}, {"verified_at": "2026-02-30"}, {"status": "pending"},
                        {"decision": DEC}, {"divergence": "文字の単位"}, {"unknown": "欄"}):
            with self.subTest(changes=changes):
                self.write(self.map, {**self.data, "entries": [{**self.entry, **changes}]})
                self.check_error()
        for status in ("out_of_scope", "unconfirmed"):
            self.write(self.map, {**self.data, "entries": [{"id": "result", "locator": "節", "status": status}]})
            self.check_error()

    def test_references(self):
        judgment = {"kind": "conflict", "topic": "単位", "reason": "定義が異なる"}
        for field, row in (("candidates", {**self.candidate, "entries": ["missing"]}),
                           ("candidates", {**self.candidate, "item": SPEC}),
                           ("candidates", {**self.candidate, "item": "REQ-COUNT-999"}),
                           ("entries", {**self.entry, "items": ["TEST-COUNT-999"]}),
                           ("entries", {**self.entry, "divergence": "変更", "decision": REQ}),
                           ("entries", {**self.entry, "divergence": "変更", "decision": DEC}),
                           ("judgments", {**judgment, "items": ["REQ-COUNT-999"]}),
                           ("judgments", {**judgment, "entries": ["missing"]})):
            with self.subTest(row=row):
                self.write(self.map, {**self.data, field: [row]})
                self.check_error("reference")
        path = "yaml/items/NFR-BOOK-001.yaml"
        shutil.copyfile(ROOT / "examples/sample-packs/specs" / path, self.specs / path)
        self.write(self.map, {**self.data, "judgments": [{**judgment, "items": ["NFR-BOOK-001"]}]})
        result = self.run_cli("validate", expected=1)
        self.assertTrue(any(e["category"] == "pack" and MAP in e["message"] for e in result["errors"]))

    def test_initial_display_groups_unmapped_rows(self):
        self.write(self.change, {**self.unit, "records": []})
        self.data["entries"] = [
            {"id": "result", "locator": "送信結果", "status": "pending", "order": 1},
            {"id": "later", "locator": "後続", "status": "pending"},
            {"id": "appendix", "locator": "付録", "status": "pending"},
            {"id": "unknown", "locator": "例外", "status": "unconfirmed", "order": 2, "reason": "条件が不明"},
            {"id": "deferred", "locator": "補足", "status": "unconfirmed", "reason": "出典が不明"},
        ]
        self.data["judgments"] = [{"kind": "unresolved", "topic": "空入力", "reason": "許可するか",
                                   "entries": ["result"]}]
        self.write(self.map, self.data)
        output = self.run_cli("import", "count", human=True)
        self.assertIn("未対応 3件（今回の対象 1件、後回し 2件）", output)
        self.assertIn("粒度確認が必要", output)
        self.assertIn("判断待ち 空入力", output)
        self.assertEqual(output.count("許可するか"), 1)
        self.assertEqual(output.count("条件が不明"), 1)
        self.assertIn("未確認（今回の対象） unknown 例外", output)
        self.assertIn("未確認（後回し） deferred 補足", output)
        self.assertNotIn("項目への対応付けがありません", output)
        result = self.run_cli("import", "count")
        self.assertEqual(result["intake"][0]["entries"], self.data["entries"])
        self.assertIn("送信結果", str(result["stop_reasons"]))
        self.assertIn("後続", str(result["warnings"]))
        self.assertIn("例外", str(result["stop_reasons"]))
        self.assertIn("補足", str(result["warnings"]))
        check = result["review_prep"]["mechanical_check"]
        self.assertFalse(check["passed"])
        self.assertEqual(check["unresolved_count"], 1)

    def test_intake_questions_count_topics_once(self):
        self.data["judgments"] = [
            {"kind": "unresolved", "topic": "空入力", "reason": "許可するか",
             "questions": ["空文字を保存するか", "空文字を検索するか"]},
            {"kind": "unresolved", "topic": "表示位置", "reason": "どこに出すか"},
        ]
        self.write(self.map, self.data)
        self.write(self.req, {**self.read(self.req), "open_questions": [
            "空文字を保存するか", "表示位置", "別の論点"]})
        spec = self.req.with_name(SPEC + ".yaml")
        self.write(spec, {**self.read(spec), "open_questions": ["空文字を検索するか", "別の論点"]})
        self.append({"type": "question", "topic": "空入力"}, {"type": "question", "topic": "表示位置"})
        result = self.run_cli("build")
        self.assertEqual(result["review_prep"]["mechanical_check"]["unresolved_count"], 3)
        self.assertIn("決まっていないこと（3件）", (self.specs / "spec.md").read_text())
        questions = (self.specs / "markdown/_project/open-questions.md").read_text()
        for topic in ("空入力", "表示位置", "別の論点"):
            self.assertEqual(questions.count(topic), 1)
        self.assertIn("空文字を検索するか", (self.specs / f"markdown/items/{SPEC}.md").read_text())

    def test_duplicate_title_across_maps_shows_pending_judgment_count(self):
        other = "specs/intake/other.source-map.yaml"
        data = deepcopy(self.data)
        data["id"] = "second"
        data["candidates"][0].pop("item")
        self.write(self.root / other, data)
        self.write(self.change, {**self.unit, "source_maps": [MAP, other]})
        self.record("--present")
        self.record("--confirm")
        topic = self.candidate["title"]
        output = self.run_cli("import", "count", human=True)
        self.assertEqual(output.count(f"判断待ち {topic}"), 2)
        result = self.run_cli("build")
        judgments = [j for summary in result["changes"][0]["intake"] for j in summary["judgments"]]
        self.assertEqual(len({j["digest"] for j in judgments}), 2)
        self.assertEqual(result["review_prep"]["mechanical_check"]["question_count"], 1)
        self.assertIn("決まっていないこと（1件）", (self.specs / "spec.md").read_text())
        for name in ("markdown/_project/open-questions.md", "markdown/_project/digest.md", "spec.html"):
            self.assertIn(f"{topic}（判断事項2件）", (self.specs / name).read_text())

        self.append({"type": "decision", "topic": topic, "outcome": "resolved",
                     "actor": "依頼者", "reason": "同じ要件にまとめる", "judgment": judgments[0]["digest"]})
        self.run_cli("build")
        listing = (self.specs / "markdown/_project/open-questions.md").read_text()
        self.assertIn(topic, listing)
        self.assertNotIn("判断事項2件", listing)

    def test_withdrawn_intake_keeps_item_questions_visible(self):
        shown = self.request()["record"]
        self.run_cli("withdraw", "count", "--request-id", shown["request_id"],
                     "--actor", "依頼者", "--reason", "取り込み範囲を見直す")
        question = "空文字を保存するか"
        self.data["judgments"] = [{"kind": "unresolved", "topic": "空入力", "reason": "許可するか",
                                   "questions": [question]}]
        self.write(self.map, self.data)
        self.write(self.req, {**self.read(self.req), "open_questions": [question]})
        self.run_cli("build")
        self.assertIn("決まっていないこと（1件）", (self.specs / "spec.md").read_text())
        questions = (self.specs / "markdown/_project/open-questions.md").read_text()
        self.assertIn(question, questions)
        self.assertIn(REQ, questions)

    def test_recorded_confirmation_is_separate_from_intake_questions(self):
        self.append({"type": "confirmation", "topic": "表示位置", "owner": "担当者", "evidence": "画面確認"})
        for count in (0, 1):
            if count:
                self.append({"type": "question", "topic": "表示位置"})
            check = self.run_cli("build")["review_prep"]["mechanical_check"]
            self.assertEqual((check["question_count"], check["confirmation_count"]), (count, 1 - count))
            index = (self.specs / "spec.md").read_text()
            listing = (self.specs / "markdown/_project/open-questions.md").read_text()
            for content in (index, listing):
                self.assertIn(f"決まっていないこと（{count}件）", content)
            self.assertIn(f"確認待ちの論点（{1 - count}件・レビュー以前）", index)
            self.assertEqual("確認待ちの論点（1件）" in listing, not count)
            self.assertEqual(listing.count("表示位置"), 1)
            heading = "## 一覧" if count else "## 確認待ちの論点（1件）"
            self.assertIn("表示位置", listing.split(heading)[1])

    def test_mechanical_check_shows_questions_and_confirmations(self):
        self.data["judgments"] = [{"kind": "unresolved", "topic": "空入力", "reason": "許可するか",
                                   "questions": ["空文字を保存するか"]}]
        self.write(self.map, self.data)
        self.write(self.req, {**self.read(self.req), "pending_confirmations": [
            {"what": text, "owner": "担当者", "evidence": "回答", "blocks": stage}
            for text, stage in (("空文字を保存するか", "レビュー"), ("表示位置", "作成"), ("動作", "実装"))
        ]})
        result = self.run_cli("status")
        check = result["review_prep"]["mechanical_check"]
        self.assertEqual(check["unresolved_count"], 2)
        self.assertEqual(check["question_count"], 1)
        self.assertEqual(check["confirmation_count"], 1)
        for command in (("status",), ("import", "count")):
            self.assertIn("未決事項1件、確認待ち1件", self.run_cli(*command, human=True))

    def test_presentation_before_items(self):
        change = {**self.unit, "records": [], "targets": {"add": [], "update": [], "delete": []}}
        self.write(self.change, change)
        self.candidate.pop("item")
        self.data["entries"] = [{"id": "result", "locator": "送信結果", "status": "pending", "order": 1}]
        self.write(self.map, self.data)
        shutil.rmtree(self.sources / "items")
        self.blocked("粒度確認", "聞き取り")
        self.assertIsNone(self.run_cli("status")["revision"])
        self.record("--confirm", expected=1)
        self.assertEqual(self.read(self.change)["records"], [])
        self.record("--present")
        self.record("--confirm", "--at", "2026-12-25T00:00:00", expected=2)
        # 未来の粒度確認日時は記録できない
        result = self.record("--confirm", "--at", "2999-01-01T00:00:00Z", expected=2)
        self.assertIn("現在以前", result["message"])
        self.assertEqual(len(self.read(self.change)["records"]), 1)
        self.record("--confirm", "--at", "2026-12-25T00:00:00Z")
        self.assertTrue(self.run_cli("status")["intake"][0]["confirmed"])
        self.assertEqual([row["type"] for row in self.read(self.change)["records"]],
                         ["intake_presentation", "intake_confirmation"])
        self.write(self.change, {**change, "records": self.read(self.change)["records"][1:]})
        self.check_error()

    def test_stale_confirmation_blocks_request_and_approval(self):
        shown = self.request()["record"]
        self.candidate["rationale"] = "異なる粒度"
        self.write(self.map, self.data)
        self.blocked("粒度確認", "聞き取り")
        before = self.change.read_bytes()
        self.approve(shown, expected=1)
        self.record("--confirm", expected=1)
        self.assertEqual(self.change.read_bytes(), before)
        self.record("--present")
        self.record("--confirm")
        self.assertIn("再レビュー", self.run_cli("status")["stop_reasons"][0])
        self.assertFalse(any(r["type"] == "approval" for r in self.read(self.change)["records"]))
        self.record("--present")
        self.blocked("粒度確認", "聞き取り")

    def test_multiple_maps_are_confirmed_together(self):
        other = "specs/intake/other.source-map.yaml"
        data = deepcopy(self.data)
        data["id"] = "second"
        data["candidates"][0].update(title="別の候補")
        data["candidates"][0].pop("item")
        self.write(self.root / other, data)
        self.write(self.change, {**self.unit, "source_maps": [MAP, other]})
        self.blocked("粒度確認", "聞き取り")
        self.record("--present")
        data["entries"][0]["locator"] = "別の節"
        self.write(self.root / other, data)
        before = self.change.read_bytes()
        self.record("--confirm", expected=1)
        self.assertEqual(self.change.read_bytes(), before)
        self.record("--present")
        result = self.record("--confirm")
        self.assertEqual([r["source_map"] for r in result["records"]], [MAP, other])
        self.assertTrue(all(row["confirmed"] for row in result["intake"]))
        self.blocked("未記入")
        data["candidates"][0]["item"] = REQ
        self.write(self.root / other, data)
        self.check_error()

    def test_scope_and_mapping(self):
        self.candidate.pop("item")
        self.write(self.map, self.data)
        self.blocked("未記入")
        self.candidate["item"] = REQ
        self.entry["items"] = [SPEC, TEST]
        self.write(self.map, self.data)
        self.unit["targets"]["add"].remove(REQ)
        self.write(self.change, self.unit)
        self.blocked(REQ)
        self.unit["targets"]["delete"].append(REQ)
        self.write(self.change, self.unit)
        self.check_error()
        self.unit["targets"]["delete"].clear()
        self.unit["targets"]["add"].append(REQ)
        self.unit["targets"]["add"].remove(TEST)
        self.write(self.change, self.unit)
        self.blocked("変更対象外")
        reasons = " ".join(self.run_cli("status")["stop_reasons"])
        self.assertIn("add/update に加えて承認範囲に含める", reasons)
        self.assertNotIn("judgments に重複を記録", reasons)
        self.unit["targets"]["add"].append(TEST)
        self.write(self.change, self.unit)
        self.assertEqual(self.run_cli("status")["phase"], "レビュー")
        self.write(self.req.with_name("REQ-COUNT-002.yaml"), {**self.read(self.req), "id": "REQ-COUNT-002", "title": "別件"})
        self.unit["targets"]["add"].append("REQ-COUNT-002")
        self.write(self.change, self.unit)
        self.blocked("未確認の粒度")

    def test_progress_and_display(self):
        self.entry.pop("verified_at")
        self.entry.pop("verified_by")
        self.data["entries"].extend([
            {"id": "later", "locator": "後続", "status": "pending"},
            {"id": "question", "locator": "例外", "status": "unconfirmed", "reason": "仕様が不明"},
            {"id": "other", "locator": "付録", "status": "out_of_scope", "reason": "別の領域"},
        ])
        self.write(self.map, self.data)
        self.record("--present")
        self.record("--confirm")
        self.assertEqual(self.run_cli("status")["phase"], "レビュー")
        self.data["judgments"] = [{"kind": "unresolved", "topic": "例外の扱い", "reason": "担当者に確認"}]
        self.write(self.map, self.data)
        result = self.run_cli("import", "count")
        summary = result["intake"][0]
        self.assertEqual(summary["counts"], dict.fromkeys(("pending", "mapped", "unconfirmed", "out_of_scope"), 1))
        self.assertFalse(summary["judgments"][0]["resolved"])
        self.assertTrue(summary["confirmed"])
        human = self.run_cli("import", "count", human=True)
        for term in ("突き合わせ未確認", "後続", "例外", "付録", "判断事項", "粒度確認 確認済み", "入力の長さ", "対応済み 1件",
                     "判断事項digest", summary["judgments"][0]["digest"], "原典", "対象範囲"):
            self.assertIn(term, human)
        warnings = str(self.run_cli("status")["warnings"])
        self.assertIn("verified_by と verified_at を記してください", warnings)
        self.assertIn("order がないため今回は後回しです", warnings)
        self.blocked("例外の扱い")
        self.data.pop("judgments")
        for row in self.data["entries"][1:3]:
            row["order"] = 2
            self.write(self.map, self.data)
            self.blocked("粒度確認", phase="聞き取り")
            self.record("--present")
            self.record("--confirm")
            self.blocked(row["locator"])
            row.pop("order")
            self.write(self.map, self.data)
            self.blocked("粒度確認", phase="聞き取り")
            self.record("--present")
            self.record("--confirm")
        self.assertEqual(self.run_cli("status")["phase"], "レビュー")
        # 確認後に根拠行を対象外化しても再確認なしには進めない
        self.entry.update(status="out_of_scope", reason="対象から外す")
        self.entry.pop("order")
        self.entry.pop("items")
        self.write(self.map, self.data)
        self.blocked("粒度確認", phase="聞き取り")

    def test_duplicate_judgment_requires_resolution(self):
        other = "REQ-COUNT-002"
        self.write(self.req.with_name(other + ".yaml"), {**self.read(self.req), "id": other, "title": "　入力の 長さを確認できる "})
        self.blocked("重複")
        self.data["judgments"] = [{"kind": "duplicate", "topic": "既存要件との違い", "reason": "別の画面",
                                   "entries": ["result"], "items": [other]}]
        self.write(self.map, self.data)
        decision = {"type": "decision", "topic": "既存要件との違い", "actor": "依頼者", "reason": "別の画面"}
        # 過去の同名 topic の解決記録では、新しい判断事項は解決済みにならない
        self.append({**decision, "outcome": "resolved"})
        self.blocked("既存要件との違い")
        judgments = self.run_cli("status")["changes"][0]["intake"][0]["judgments"]
        digest = next(row["digest"] for row in judgments if row["topic"] == "既存要件との違い")
        for outcome in ("deferred", "delegated"):
            self.append({**decision, "outcome": outcome, "judgment": digest})
            self.blocked("既存要件との違い")
        self.append({**decision, "outcome": "resolved", "judgment": digest})
        self.assertEqual(self.run_cli("status")["phase"], "レビュー")
        # 判断事項の内容を書き換えると解決は失効する
        self.data["judgments"][0]["reason"] = "別の理由"
        self.write(self.map, self.data)
        self.blocked("既存要件との違い")

    def test_same_topic_judgments_resolve_independently(self):
        self.data["judgments"] = [
            {"kind": "unresolved", "topic": "例外の扱い", "reason": "空入力の扱い"},
            {"kind": "unresolved", "topic": "例外の扱い", "reason": "空入力の扱い"},
            {"kind": "unresolved", "topic": "例外の扱い", "reason": "上限超過の扱い"}]
        self.write(self.map, self.data)
        judgments = self.run_cli("build")["changes"][0]["intake"][0]["judgments"]
        self.assertEqual([row["resolved"] for row in judgments], [False, False, False])
        self.assertEqual(judgments[0]["digest"], judgments[1]["digest"])
        listing = self.specs / "markdown/_project/open-questions.md"
        self.assertIn("例外の扱い（判断事項2件）", listing.read_text())
        for row in (judgments[0], judgments[2]):
            self.append({"type": "decision", "topic": "例外の扱い", "outcome": "resolved",
                         "actor": "依頼者", "reason": "確認済み", "judgment": row["digest"]})
            current = self.run_cli("build")["changes"][0]["intake"][0]["judgments"]
            # 先に解決した判断事項が、後続の解決記録で未解決に戻らない
            self.assertTrue(all(r["resolved"] for r in current if r["digest"] == row["digest"]))
            self.assertNotIn("判断事項2件", (self.specs / "markdown/_project/digest.md").read_text())
        self.assertEqual([row["resolved"] for row in current], [True, True, True])
        self.assertEqual(self.run_cli("status")["phase"], "レビュー")

    def test_new_duplicate_after_resolved_judgment_blocks(self):
        req = self.read(self.req)
        for other in ("REQ-COUNT-002",):
            self.write(self.req.with_name(other + ".yaml"),
                       {**req, "id": other, "title": "　入力の 長さを確認できる "})
        self.data["judgments"] = [{"kind": "duplicate", "topic": self.candidate["title"],
                                   "reason": "別の画面", "entries": self.candidate["entries"],
                                   "items": ["REQ-COUNT-002"]}]
        self.write(self.map, self.data)
        judgments = self.run_cli("status")["changes"][0]["intake"][0]["judgments"]
        self.append({"type": "decision", "topic": self.candidate["title"], "outcome": "resolved",
                     "actor": "依頼者", "reason": "別の画面", "judgment": judgments[0]["digest"]})
        self.assertEqual(self.run_cli("status")["phase"], "レビュー")
        # 解決後に同じタイトルのREQが増えたら、過去の判断では覆えず未解決に戻る
        self.write(self.req.with_name("REQ-COUNT-003.yaml"),
                   {**req, "id": "REQ-COUNT-003", "title": self.candidate["title"]})
        self.blocked("重複")

    def test_duplicate_candidates_and_shared_entry(self):
        self.data["candidates"].append({**self.candidate, "id": "other", "title": "入力の 長さを確認できる"})
        self.data["candidates"][1].pop("item")
        self.write(self.map, self.data)
        self.record("--present")
        self.record("--confirm")
        self.blocked("重複")
        # 同一対応表内の候補群では検出判断が1件にまとまる
        judgments = self.run_cli("status")["changes"][0]["intake"][0]["judgments"]
        self.assertEqual(len([row for row in judgments if row.get("detected")]), 1)
        reasons = self.run_cli("status")["stop_reasons"]
        self.assertEqual(len([row for row in reasons if "REQタイトルの重複" in row]), 1)
        self.assertIn("共有", str(self.run_cli("validate")["warnings"]))
        self.assertIn("粒度が重なっていないか", str(self.run_cli("validate")["warnings"]))

    def test_unrelated_judgment_does_not_suppress_candidate_duplicate(self):
        # 同じ節を指す別件の重複判断が解決済みでも、候補同士の重複は未解決のまま残る
        self.data["candidates"].append({**self.candidate, "id": "other", "title": "入力の 長さを確認できる"})
        self.data["candidates"][1].pop("item")
        self.data["judgments"] = [{"kind": "duplicate", "topic": "別件の重複", "reason": "別の画面",
                                   "entries": ["result"], "items": [REQ]}]
        self.write(self.map, self.data)
        self.record("--present")
        self.record("--confirm")
        judgments = self.run_cli("status")["changes"][0]["intake"][0]["judgments"]
        digest = next(row["digest"] for row in judgments if row["topic"] == "別件の重複")
        self.append({"type": "decision", "topic": "別件の重複", "outcome": "resolved",
                     "actor": "依頼者", "reason": "別の画面", "judgment": digest})
        self.blocked("重複")
        # 候補群のREQを items が全部覆う判断なら、その重複への判断として抑止できる
        other = "REQ-COUNT-002"
        self.write(self.req.with_name(other + ".yaml"),
                   {**self.read(self.req), "id": other, "title": self.candidate["title"]})
        self.data["candidates"][1]["item"] = other
        self.data["judgments"] = [{"kind": "duplicate", "topic": self.candidate["title"],
                                   "reason": "別の画面", "entries": ["result"], "items": [REQ, other]}]
        self.write(self.map, self.data)
        self.unit["targets"]["add"].append(other)
        self.write(self.change, self.unit)
        self.record("--present")
        self.record("--confirm")
        judgments = self.run_cli("status")["changes"][0]["intake"][0]["judgments"]
        self.assertEqual([row["topic"] for row in judgments], [self.candidate["title"]])
        self.append({"type": "decision", "topic": self.candidate["title"], "outcome": "resolved",
                     "actor": "依頼者", "reason": "別の画面", "judgment": judgments[0]["digest"]})
        self.assertEqual(self.run_cli("status")["phase"], "レビュー")

    def test_import_code_add_bindings_and_complete(self):
        code = self.root / "code.py"
        original = "def count(text):\n    return len(text)\n"
        code.write_text(original)
        fingerprint = source_digest(self.root, code.name)
        self.data["source"] = {"locator": "count", "path": code.name, "digest": fingerprint}
        self.write(self.map, self.data)
        self.record("--present")
        confirmed = self.record("--confirm")
        self.assertEqual(confirmed["phase"], "レビュー")
        shown = self.request()["record"]
        self.approve(shown)
        self.run_cli("check", "count", "--before", "--file", code.name, "--author", "作成者")
        code.write_text(f"# Implements: {SPEC} @count\n" + original)
        unit = self.run_cli("check", "count", "--after")
        self.assertEqual(unit["phase"], "検証")
        self.assertEqual(unit["revision"], shown["revision"])
        self.assertEqual(unit["intake"][0]["source_digest"], fingerprint)
        self.assertTrue(unit["intake"][0]["confirmed"])
        code.write_text(f"# Implements: {SPEC} @count / {REQ}\n" + original)
        self.assertNotEqual(self.run_cli("status")["implementation_version"], unit["implementation_version"])
        self.run_cli("check", "count", "--after")
        code.write_text(code.read_text().replace("len(text)", "0"))
        self.blocked("digest")
        self.run_cli("check", "count", "--after", expected=1)
        code.write_text(f"# Implements: {SPEC} @count / {REQ}\n" + original)
        semantic = self.record_verification(shown["revision"])
        self.append({**semantic, "target": R1}, {**semantic, "target": R2})
        self.complete(at=None)
        self.assertEqual(self.run_cli("validate")["phase"], "完了")

    def test_source_digest_excludes_only_complete_binding_comments(self):
        code = self.root / "docs/code.py"
        original = b"def count(text):\r\n    return len(text)\r\n"
        code.write_bytes(original)
        for path in ("docs/code.py", "docs"):
            fingerprint = source_digest(self.root, path)
            code.write_bytes(f"# Verifies: {TEST}\r\n# Implements: {SPEC} @count\r\n".encode() + original)
            self.assertEqual(source_digest(self.root, path), fingerprint)
            for line in ("# Implements: invalid", f"# Implements: {SPEC} / invalid",
                         f"# Implements: {SPEC} @count return 0", "# regular comment"):
                code.write_bytes(line.encode() + b"\r\n" + original)
                self.assertNotEqual(source_digest(self.root, path), fingerprint)
            code.write_bytes(original)
        code.write_text('value = """\n# Implements: SPEC-COUNT-001\n"""\n')
        fingerprint = source_digest(self.root, "docs")
        code.write_text('value = """\n# Implements: SPEC-COUNT-002\n"""\n')
        self.assertNotEqual(source_digest(self.root, "docs"), fingerprint)

    def test_approved_template_change_blocks_implementation(self):
        code = self.root / "code.ts"
        original = 'const message = `\n// Implements: SPEC-COUNT-001\n`;\n'
        code.write_text(original)
        self.data["source"] = {"locator": "message", "path": code.name,
                               "digest": source_digest(self.root, code.name)}
        self.write(self.map, self.data)
        self.record("--present")
        self.record("--confirm")
        self.approve(self.request()["record"])
        self.run_cli("check", "count", "--before", "--file", code.name, "--author", "作成者")
        binding = f"// Implements: {SPEC}\n"
        code.write_text(binding + original.replace(SPEC, "SPEC-COUNT-002"))
        self.blocked("digest")
        self.run_cli("check", "count", "--after", expected=1)
        code.write_text(binding + original)
        self.assertEqual(self.run_cli("check", "count", "--after")["phase"], "検証")

    def test_binding_like_text_is_content_in_both_checks(self):
        for name, content, comment in (
                ("code.py", 'value = """\n# Implements: SPEC-COUNT-001\n"""\n', "#"),
                ("code.js", 'const value = `escaped \\`\n// Implements: SPEC-COUNT-001\n`;\n', "//"),
                ("code.ts", 'const value = `\n// Implements: SPEC-COUNT-001\n`;\n', "//"),
                ("code.js", 'if (ready) /[//]/.test(value); const message = `\n// Implements: SPEC-COUNT-001\n`;\n', "//"),
                ("code.ts", 'const value = `outer ${`inner\n// Implements: SPEC-COUNT-001\n`}`;\n', "//"),
                ("code.ts", 'const value = "continued\\\n// Implements: SPEC-COUNT-001\\\nend";\n', "//"),
                ("code.ts", 'const value = `\n/* Implements: SPEC-COUNT-001 */\n`;\n', "//"),
                ("code.yaml", "value: |\n  # Implements: SPEC-COUNT-001\n", "#"),
                ("code.yml", "value: >-\n  // Implements: SPEC-COUNT-001\n", "#"),
                ("code.yaml", 'value: "first\n  # Implements: SPEC-COUNT-001\n  last"\n', "#"),
                ("code.yaml", "value: first\n  // Implements:SPEC-COUNT-001\n", "#"),
                ("code.sql", "SELECT 'first\n-- Implements: SPEC-COUNT-001\nlast';\n", "--"),
                ("code.html", '<div title="first\n<!-- Implements: SPEC-COUNT-001 -->\nlast"></div>\n', None)):
            with self.subTest(name=name, content=content):
                code = self.root / name
                code.write_text(content)
                fingerprint = source_digest(self.root, name)
                self.assertEqual(fingerprint, hashlib.sha256(code.read_bytes()).hexdigest())
                self.assertEqual(read_bindings(self.root, [name]), ([], []))
                code.write_text(content.replace(SPEC, "SPEC-COUNT-002"))
                self.assertNotEqual(source_digest(self.root, name), fingerprint)
                if comment:
                    code.write_text(f"{comment} Implements: {SPEC}\n" + content)
                    self.assertEqual(source_digest(self.root, name), fingerprint)
                    self.assertEqual(read_bindings(self.root, [name]),
                                     ([{"path": name, "kind": "Implements", "id": SPEC}], []))

    def test_anchor_definition_must_be_in_code(self):
        for name, comment, fake, real in (
                ("code.py", "#", 'value = """\ndef count(): pass\n"""', "async def count(): pass"),
                ("code.js", "//", "const value = `\nfunction count() {}\n`", "function count() {}"),
                ("code.ts", "//", "/*\nexport function count() {}\n*/", "export function count() {}"),
                ("code.tsx", "//", "const view = <div>\nexport function count() {}\n</div>;",
                 "export function count() {}"),
                ("code.tsx", "//", "const view = <span />;\nconst value = `\nfunction count() {}\n`",
                 "function count() {}"),
                ("code.tsx", "//", "const view = <div>{ok && <span />}</div>;\n/*\nfunction count() {}\n*/",
                 "function count() {}"),
                ("code.tsx", "//", "const small = (index) < 3;\nconst value = `\nfunction count() {}\n`",
                 "function count() {}"),
                ("code.tsx", "//", "const identity = <T,>(item: T) => item;\nconst value = `\nfunction count() {}\n`",
                 "function count() {}"),
                ("code.tsx", "//", "const identity = <T extends /*\nfunction count() {}\n*/ string>(item: T) => item;",
                 "function count() {}"),
                ("code.go", "//", "const value = `\nvar count = 1\n`", "var count = 3"),
                ("code.java", "//", "/*\nclass count {}\n*/", "class count {}"),
                ("code.sql", "--", "SELECT $$\nCREATE TABLE count (n int);\n$$;", "CREATE TABLE count (n int);")):
            with self.subTest(name=name, fake=fake):
                code = self.root / name
                code.write_text(f"{comment} Implements: {SPEC} @count\n{fake}\n")
                _, problems = read_bindings(self.root, [name])
                self.assertEqual(problems, [f"{name} のアンカー @count の定義がありません。"])
                code.write_text(code.read_text() + real + "\n")
                self.assertEqual(read_bindings(self.root, [name])[1], [])

    def test_tsx_binding_after_comparison_generic_or_jsx(self):
        name = "code.tsx"
        for statement in (
                'const small = "a" < "b";',
                "const small = 'a' < 'b';",
                "const identity = <T extends object>(x: T) => x;",
                "const pair = <T, U>(a: T, b: U) => [a, b];",
                "const record = <T extends Record<string, unknown>>(x: T) => x;",
                "const fallback = <T = string>(x: T) => x;",
                "const union = <T extends string | number>(x: T) => x;",
                "const keyed = <T, K extends keyof T>(x: T, k: K) => x[k];",
                "const shaped = <T extends { id: string }>(x: T) => x;",
                'const view = <Select<string> value="ok" />;',
                'const nested = <Select<Array<string>> value={[]} />;',
                'const either = <Select<string | number> value="ok" />;',
                "const multi = <\n  T extends string\n>(x: T) => x;",
                "const callback = <T extends (...args: any[]) => any>(x: T) => x;",
                "const handler = <Select<() => void> />;",
                "const fixed = <const T extends string>(x: T) => x;",
                "const shifted = flags << 1;",
                "flags <<= 2;",
                "const before = i++ < n;",
                "const asserted = value! < 10;",
                "const compared = `a` < `b`;",
                "type F = <T>(x: T) => T;",
                "interface F { <T>(x: T): T; }",
                "interface Props { render: <T>(item: T) => ReactNode; }",
                "const bare = <const T>(x: T) => x;",
                "const noted = <T /* note */ extends string>(x: T) => x;",
                "const view = <T>hello</T>;",
                "const label = <div>(hello)</div>;"):
            with self.subTest(statement=statement):
                (self.root / name).write_text(f"{statement}\n// Implements: {SPEC} @count\nconst count = 1;\n")
                self.assertEqual(read_bindings(self.root, [name]),
                                 ([{"path": name, "kind": "Implements", "id": SPEC, "anchor": "count"}], []))

    def test_signature_like_jsx_text_is_not_code(self):
        name = "code.tsx"
        for content in (
                "const view = (\n  <pre>\n    (x: T) => T\n"
                f"// Implements: {SPEC}\n  </pre>\n);\n",
                f"// Implements: {SPEC} @count\n"
                "const view = <pre>(x: T) => T\nconst count = 1;\n</pre>;\n",
                "const view = (\n  <p>(count: number) => don't forget</p>\n);\n"
                f"// Implements: {SPEC} @count\nconst count = 1;\n",
                "const view = <Code>(x: T) => T\n"
                f"// Implements: {SPEC}\n</Code>;\n"):
            with self.subTest(content=content):
                (self.root / name).write_text(content)
                bindings, problems = read_bindings(self.root, [name])
                if "@count" in content and "don't" not in content:
                    self.assertEqual(problems,
                                     [f"{name} のアンカー @count の定義がありません。"])
                elif "don't" in content:
                    self.assertEqual(problems, [])
                    self.assertEqual(len(bindings), 1)
                else:
                    self.assertEqual((bindings, problems), ([], []))

    def test_binding_inside_jsx_and_template_expressions(self):
        for name, start, end in (
                ("code.tsx", "const view = <div>{items.map(item => {", "})}</div>;"),
                ("code.ts", "const value = `${(() => {", "})()}`;")):
            with self.subTest(name=name):
                code = self.root / name
                comment = f"  // Implements: {SPEC} @count\n"
                binding = {"path": name, "kind": "Implements", "id": SPEC, "anchor": "count"}
                for fake in ("const label = `\n  const count = 1;\n`;", "/*\n  const count = 1;\n*/"):
                    code.write_text(f"{start}\n{comment}{fake}\n{end}\n")
                    self.assertEqual(read_bindings(self.root, [name]),
                                     ([binding], [f"{name} のアンカー @count の定義がありません。"]))
                code.write_text(f"{start}\n{comment}  const count = 1;\n  return count;\n{end}\n")
                self.assertEqual(read_bindings(self.root, [name]), ([binding], []))

    def test_unclosed_jsx_and_go_raw_strings_hide_definitions_and_bindings(self):
        for name, start, definition in (
                ("code.tsx", "const view = <div>", "export function count() {}"),
                ("code.go", "const value = `", "var count = 3")):
            with self.subTest(name=name):
                code = self.root / name
                content = f"{start}\n{definition}\n// Verifies: {TEST}\n"
                code.write_text(content)
                self.assertEqual(source_digest(self.root, name), hashlib.sha256(content.encode()).hexdigest())
                code.write_text(f"// Implements: {SPEC} @count\n" + content)
                bindings, problems = read_bindings(self.root, [name])
                self.assertEqual(bindings, [{"path": name, "kind": "Implements", "id": SPEC, "anchor": "count"}])
                self.assertEqual(problems, [f"{name} のアンカー @count の定義がありません。"])

    def test_javascript_division_before_line_comment_preserves_following_binding(self):
        for name, expression in (
                ("code.js", "a / b"), ("code.ts", "total / 2"),
                ("code.js", "getTotal() / count"), ("code.ts", "(a + b) / 2"),
                ("code.js", "values[0] / count")):
            with self.subTest(name=name, expression=expression):
                code = self.root / name
                original = f"const ratio = {expression}; // average\n"
                code.write_text(original + f"// Implements: {SPEC}\n")
                self.assertEqual(read_bindings(self.root, [name]),
                                 ([{"path": name, "kind": "Implements", "id": SPEC}], []))
                self.assertEqual(source_digest(self.root, name), hashlib.sha256(original.encode()).hexdigest())

    def test_ambiguous_lines_are_kept_and_do_not_bind(self):
        for name, content in (
                ("code.py", 'value = """\n# Implements: SPEC-COUNT-001\n'),
                ("code.js", "const value = `\n// Implements: SPEC-COUNT-001\n"),
                ("code.ts", "const value = /*\n// Implements: SPEC-COUNT-001\n*/ 1;\n"),
                ("code.tsx", "const value = <p>\n// Implements: SPEC-COUNT-001\n</p>;\n"),
                ("code.go", "const value = `\n// Implements: SPEC-COUNT-001\n`\n"),
                ("code.sh", "cat <<EOF\n# Implements: SPEC-COUNT-001\nEOF\n"),
                ("code.toml", 'value = """\n# Implements: SPEC-COUNT-001\n"""\n'),
                ("code.yaml", 'value: "first\n# Implements: SPEC-COUNT-001\n'),
                ("code.yaml", "// Implements: SPEC-COUNT-001\n"),
                ("code.txt", "# Implements: SPEC-COUNT-001\n"),
                ("code.ts", "* Implements: SPEC-COUNT-001\n")):
            with self.subTest(name=name, content=content):
                code = self.root / name
                code.write_text(content)
                self.assertEqual(source_digest(self.root, name), hashlib.sha256(code.read_bytes()).hexdigest())
                self.assertEqual(read_bindings(self.root, [name]), ([], []))

    def test_standalone_binding_comments(self):
        for name, line in (("code.py", f"# Verifies: {TEST}"), ("code.ts", f"// Verifies: {TEST}"),
                           ("code.js", f"/* Verifies: {TEST} */"), ("code.yaml", f"# Verifies: {TEST}"),
                           ("code.sh", f"# Verifies: {TEST}"), ("code.toml", f"# Verifies: {TEST}"),
                           ("code.go", f"// Verifies: {TEST}"), ("code.java", f"/* Verifies: {TEST} */"),
                           ("code.sql", f"-- Verifies: {TEST}"), ("code.ini", f"; Verifies: {TEST}"),
                           ("code.html", f"<!-- Verifies: {TEST} -->")):
            with self.subTest(name=name, line=line):
                code = self.root / name
                code.write_text(f"  {line}\n")
                self.assertEqual(source_digest(self.root, name), hashlib.sha256(b"").hexdigest())
                self.assertEqual(read_bindings(self.root, [name]),
                                 ([{"path": name, "kind": "Verifies", "id": TEST}], []))

    def test_source_digest(self):
        self.source.write_text("更新")
        self.blocked("digest")
        self.data["source"]["digest"] = hashlib.sha256(self.source.read_bytes()).hexdigest()
        self.write(self.map, self.data)
        # 原典の版が変われば再提示と粒度再確認が必要
        self.blocked("粒度確認", phase="聞き取り")
        self.record("--present")
        self.record("--confirm")
        self.assertEqual(self.run_cli("status")["phase"], "レビュー")
        self.data["source"].pop("path")
        self.write(self.map, self.data)
        self.record("--present")
        self.record("--confirm")
        result = self.run_cli("status")
        self.assertIn("版を固定", str(result["warnings"]))
        self.assertIn("source.revision", str(result["warnings"]))
        self.assertEqual(result["phase"], "レビュー")
        # 外部原典は revision で版を示せば、固定できないという警告は出ない
        self.data["source"]["revision"] = "2026-12-25版"
        self.write(self.map, self.data)
        self.record("--present")
        self.record("--confirm")
        result = self.run_cli("status")
        self.assertEqual(result["warnings"], [])
        self.assertIn("2026-12-25版", self.run_cli("import", "count", human=True))
        self.data["source"].pop("revision")
        self.data["source"]["path"] = "docs"
        (self.root / "docs/sub").mkdir()
        second = self.root / "docs/sub/second.md"
        second.write_text("付録")
        fingerprint = source_digest(self.root, "docs")
        self.assertEqual(fingerprint, source_digest(self.root, "docs"))
        self.data["source"]["digest"] = fingerprint
        self.write(self.map, self.data)
        self.record("--present")
        self.record("--confirm")
        self.assertEqual(self.run_cli("status")["phase"], "レビュー")
        second.rename(second.with_name("other.md"))
        self.blocked("digest")
        second.symlink_to(ROOT / "README.md")
        self.check_error("reference")
        for path in ("../other", "missing", str(self.source)):
            self.data["source"]["path"] = path
            self.write(self.map, self.data)
            self.check_error("reference")

    def test_divergence_and_ordinary_gates(self):
        shutil.copyfile(ROOT / "examples/sample/specs/yaml/items" / (DEC + ".yaml"), self.sources / "items" / (DEC + ".yaml"))
        self.entry.update(divergence="単位を変更", decision=DEC)
        self.write(self.map, self.data)
        result = self.run_cli("import", "count", human=True)
        self.assertIn("原典との差異", result)
        # DEC が変更対象と上流のどちらにも無ければ、差異の判断が承認に含まれないため止まる
        self.blocked("変更対象と上流")
        reasons = " ".join(self.run_cli("status")["stop_reasons"])
        self.assertIn("based_on", reasons)
        self.unit["targets"]["add"].append(DEC)
        self.write(self.change, self.unit)
        self.assertEqual(self.run_cli("status")["phase"], "レビュー")
        self.append({"type": "question", "topic": "単位"})
        self.assertEqual(self.run_cli("status")["phase"], "聞き取り")
        self.append({"type": "decision", "topic": "単位", "outcome": "resolved", "actor": "依頼者", "reason": "文書の通り"})
        self.write(self.req, {**self.read(self.req), "open_questions": ["表示位置"]})
        self.assertEqual(self.run_cli("status")["phase"], "聞き取り")
        self.write(self.req, {**self.read(self.req), "open_questions": [], "pending_confirmations": [
            {"what": "表示位置", "owner": "担当者", "evidence": "画面", "blocks": "作成"}]})
        self.blocked("表示位置")

    def test_divergence_on_unadopted_rows_only_warns(self):
        # 対象外・後回しの行の差異は、DECが承認範囲に無くても警告に留まる
        shutil.copyfile(ROOT / "examples/sample/specs/yaml/items" / (DEC + ".yaml"), self.sources / "items" / (DEC + ".yaml"))
        self.data["entries"].extend([
            {"id": "appendix", "locator": "付録", "status": "out_of_scope", "reason": "別の領域",
             "divergence": "単位を変更", "decision": DEC},
            {"id": "later", "locator": "後続", "status": "pending",
             "divergence": "単位を変更", "decision": DEC},
        ])
        self.write(self.map, self.data)
        self.record("--present")
        self.record("--confirm")
        result = self.run_cli("status")
        self.assertEqual(result["phase"], "レビュー")
        self.assertNotIn("変更対象と上流", " ".join(result["stop_reasons"]))
        warnings = str(result["warnings"])
        self.assertIn("付録", warnings)
        self.assertIn("後続", warnings)
        self.assertIn(DEC, warnings)
        # レビューを経て提示・承認まで進める
        shown = self.request()["record"]
        self.approve(shown)
        self.assertEqual(self.run_cli("status")["phase"], "実装")

    def test_completed_intake_is_frozen(self):
        revision = self.run_cli("status")["revision"]
        semantic = self.start_verification(revision)
        self.append({**semantic, "target": R1}, {**semantic, "target": R2})
        self.complete()
        self.source.write_text("変更後")
        self.data["entries"] = [{"id": "result", "locator": "新しい節", "status": "pending", "order": 1}]
        self.write(self.map, self.data)
        self.assertEqual(self.run_cli("status")["phase"], "完了")
        self.map.unlink()
        result = self.run_cli("validate")
        self.assertEqual(result["phase"], "完了")
        self.assertIn(MAP, str(result["warnings"]))
        # 完了後の対応表の参照切れ・構造破損も警告に留まり、凍結を壊さない
        self.data["entries"] = [{"id": "result", "locator": "節", "status": "mapped",
                                 "items": ["TEST-COUNT-999"]}]
        self.write(self.map, self.data)
        result = self.run_cli("validate")
        self.assertEqual(result["phase"], "完了")
        self.assertEqual(result["errors"], [])
        self.data["candidates"] = []
        self.write(self.map, self.data)
        result = self.run_cli("validate")
        self.assertEqual(result["phase"], "完了")
        self.assertEqual(result["errors"], [])
        self.record("--present", expected=1)
        # 参照切れ（対応表自体は読める）の警告も、記録追記コマンドの最終出力に残る
        self.data["candidates"] = [self.candidate]
        self.data["entries"] = [{"id": "result", "locator": "節", "status": "mapped",
                                 "items": ["TEST-COUNT-999"]}]
        self.write(self.map, self.data)
        result = self.run_cli("validate")
        self.assertEqual(result["phase"], "完了")
        self.assertIn("TEST-COUNT-999", str(result["warnings"]))
        # 完了済み対応表の警告は、記録追記コマンドの最終出力にも残る
        other = "specs/intake/other.source-map.yaml"
        data = {"id": "other", "source": {"locator": "別の文書", "revision": "1版"},
                "candidates": [{"id": "other", "title": "別の候補", "rationale": "別の目的",
                                "entries": ["result"]}],
                "entries": [{"id": "result", "locator": "節", "status": "pending", "order": 1}]}
        self.write(self.root / other, data)
        self.write(self.specs / "changes/other.yaml",
                   {"id": "other", "kind": "import", "proposal": "別の取り込み", "base_revision": "empty",
                    "targets": {"add": [], "update": [], "delete": []}, "references": [], "records": [],
                    "source_maps": [other]})
        result = self.run_cli("import", "other", "--present", "--actor", "担当者", "--evidence", "候補一覧")
        self.assertIn(MAP, str(result["warnings"]))
        self.assertIn("TEST-COUNT-999", str(result["warnings"]))
        self.assertEqual(result["records"][0]["type"], "intake_presentation")

    def test_candidate_title_mismatch_blocks(self):
        req = self.read(self.req)
        self.write(self.req, {**req, "title": "別のタイトル"})
        self.blocked("食い違っています")
        reasons = " ".join(self.run_cli("status")["stop_reasons"])
        self.assertIn(self.candidate["title"], reasons)
        self.assertIn("別のタイトル", reasons)
        self.write(self.req, req)
        self.assertEqual(self.run_cli("status")["phase"], "レビュー")

    def test_registry_row_mapping(self):
        glossary = self.sources / "glossary.yaml"
        self.write(glossary, {"terms": [{"term": "文字数", "definition": "Unicodeコードポイントの数。"}]})
        self.entry["items"] = [*self.entry["items"], "glossary:文字数"]
        self.write(self.map, self.data)
        # 登録簿の行も変更対象に含めれば対応付けられる
        self.blocked("glossary:文字数")
        self.unit["targets"]["add"].append("glossary:文字数")
        self.write(self.change, self.unit)
        result = self.run_cli("status")
        self.assertEqual(result["phase"], "レビュー")
        self.assertEqual(result["errors"], [])
        # 無い登録簿の行は、実態に合うエラーになる
        self.entry["items"] = [*self.entry["items"], "glossary:無い語"]
        self.write(self.map, self.data)
        result = self.run_cli("validate", expected=1)
        self.assertIn("登録簿 glossary にありません", str(result["errors"]))
        # 削除対象の登録簿の行には対応付けられない
        self.entry["items"].remove("glossary:無い語")
        self.write(self.map, self.data)
        self.unit["targets"]["add"].remove("glossary:文字数")
        self.unit["targets"]["delete"].append("glossary:文字数")
        self.write(self.change, self.unit)
        result = self.run_cli("validate", expected=1)
        self.assertIn("削除対象にできません", str(result["errors"]))

    def assert_source_survives_build_and_request(self, path, source_file):
        # build（spec.md・spec.html・markdown/・.tora の版保存）と request（.tora/requests と
        # 記録追記）の後も digest が変わらず、承認まで進める
        fingerprint = source_digest(self.root, path)
        self.data["source"] = {"locator": path, "path": path, "digest": fingerprint}
        self.write(self.map, self.data)
        self.record("--present")
        self.record("--confirm")
        self.assertEqual(self.run_cli("status")["phase"], "レビュー")
        self.run_cli("build")
        for name in ("spec.md", "spec.html"):
            self.assertTrue((self.specs / name).is_file())
        self.assertTrue((self.specs / ".tora").is_dir())
        self.assertEqual(source_digest(self.root, path), fingerprint)
        self.assertEqual(self.run_cli("next")["changes"][0]["generated_state"], "current")
        shown = self.request()["record"]
        self.assertEqual(source_digest(self.root, path), fingerprint)
        self.assertEqual(self.run_cli("next")["changes"][0]["generated_state"], "current")
        self.assertEqual(self.run_cli("status")["phase"], "承認")
        self.approve(shown)
        self.assertEqual(source_digest(self.root, path), fingerprint)
        self.assertEqual(self.run_cli("status")["phase"], "実装")
        # 項目化で増える正本や設定の変更でも原典の版は変わらない
        (self.sources / "items/added-by-intake.txt").write_text("項目化で増えた正本")
        with (self.specs / "tora.yaml").open("a") as config:
            config.write("# 設定の変更\n")
        self.assertEqual(source_digest(self.root, path), fingerprint)
        # 原典ファイル自体の変更は検出する
        source_file.write_text("原典の更新")
        self.assertNotEqual(source_digest(self.root, path), fingerprint)

    def test_intake_exclude_paths_and_approval(self):
        config = self.specs / "tora.yaml"
        settings = self.read(config)
        cache = self.source.parent / "cache"
        cache.mkdir()
        (cache / "index").write_text("generated")
        (cache / "link").symlink_to("missing")
        (self.source.parent / "alias").symlink_to(cache, target_is_directory=True)
        generated = self.source.parent / "output.json"
        generated.write_text("generated")
        kept = self.source.parent / "cache-notes.md"
        kept.write_text("original")
        excluded = ["docs/cache", "docs/output.json"]
        self.write(config, {**settings, "intake_exclude": excluded})
        fingerprint = source_digest(self.root, "docs", excluded)
        self.data["source"] = {"locator": "docs", "path": "docs", "digest": fingerprint}
        self.write(self.map, self.data)
        self.record("--present")
        self.record("--confirm")
        shown = self.request()["record"]
        self.approve(shown)
        generated.write_text("new output")
        (cache / "index").write_text("new cache")
        self.write(config, {**settings, "intake_exclude": [*excluded, "dist"]})
        state = self.run_cli("next")
        self.assertTrue(state["can_implement"])
        self.assertNotIn("revision", state)
        shown_state = self.run_cli("status")
        self.assertEqual(shown_state["revision"], shown["revision"])
        self.assertTrue(shown_state["intake"][0]["confirmed"])
        self.assertEqual(shown_state["intake"][0]["source_digest"], fingerprint)
        self.write(config, {**settings, "intake_exclude": [*excluded, "docs/cache-notes.md"]})
        self.blocked("digest が一致しません")
        changed = self.run_cli("status")
        self.assertEqual(changed["revision"], shown["revision"])
        self.data["source"]["digest"] = changed["intake"][0]["source_digest"]
        self.write(self.map, self.data)
        self.blocked("粒度確認", "聞き取り")
        self.record("--confirm", expected=1)
        self.record("--present")
        self.record("--confirm")
        updated = self.run_cli("next")
        self.assertNotEqual(self.run_cli("status")["revision"], shown["revision"])
        self.assertNotIn("can_implement", updated)

    def test_intake_exclude_rejects_excluded_sources(self):
        config = self.specs / "tora.yaml"
        self.write(config, {**self.read(config), "intake_exclude": ["docs/legacy-count.md"]})
        for path in ("docs/legacy-count.md", "docs"):
            with self.subTest(path=path):
                self.data["source"]["path"] = path
                self.write(self.map, self.data)
                result = self.run_cli("validate", expected=1)
                self.assertIn("intake_exclude", result["errors"][0]["message"])

    def test_source_directory_including_generated_files(self):
        # specs 自体を原典にしても、進行で生まれる生成物・管理ファイルは除かれる
        with self.assertRaisesRegex(ValueError, "以外のファイルがありません"):
            source_digest(self.root, "specs")
        legacy = self.specs / "legacy-count.md"
        legacy.write_text("既存の仕様書")
        self.assert_source_survives_build_and_request("specs", legacy)
        # 正本・生成物・管理ファイルそのものや、それしか無い範囲は原典にできない
        for path in (MAP, "specs/intake", "specs/changes/count.yaml", "specs/yaml",
                     "specs/yaml/items/REQ-COUNT-001.yaml", "specs/tora.yaml",
                     "specs/spec.md", "specs/spec.html", "specs/markdown",
                     f"specs/markdown/items/{REQ}.md", "specs/.tora"):
            with self.subTest(path=path):
                self.data["source"]["path"] = path
                self.write(self.map, self.data)
                result = self.run_cli("validate", expected=1)
                self.assertIn("原典", str(result["errors"]))

    def test_project_root_as_source(self):
        # プロジェクトルートを原典にしても、specs 配下の進行では digest が変わらない
        self.assert_source_survives_build_and_request(".", self.source)

    def test_vcs_metadata_excluded_from_source_digest(self):
        # .git（ディレクトリ形式と worktree のファイル形式）・.svn・.hg と
        # 入れ子リポジトリの管理領域は、add・コミット等で変わっても版に影響しない
        git = self.root / ".git"
        git.mkdir()
        index = git / "index"
        index.write_text("index v1")
        (git / "HEAD").write_text("ref: refs/heads/main")
        for name in (".svn", ".hg"):
            folder = self.root / name
            folder.mkdir()
            (folder / "state").write_text("v1")
        nested = self.root / "vendor/lib"
        nested.mkdir(parents=True)
        (nested / "code.py").write_text("code")
        nested_git = nested / ".git"
        nested_git.mkdir()
        (nested_git / "index").write_text("v1")
        worktree = self.root / "worktree"
        worktree.mkdir()
        (worktree / "code.py").write_text("code")
        (worktree / ".git").write_text("gitdir: ../.git/worktrees/wt")
        # 管理領域へのシンボリックリンク経由でも版に入らない
        (self.root / "docs/git-index-link").symlink_to(index)
        fingerprint = source_digest(self.root, ".")
        # git add・コミットや svn・hg の操作に相当する変化
        index.write_text("index v2")
        (git / "HEAD").write_text("ref: refs/heads/other")
        (git / "COMMIT_EDITMSG").write_text("message")
        for name in (".svn", ".hg"):
            (self.root / name / "state").write_text("v2")
        (nested_git / "index").write_text("v2")
        (worktree / ".git").write_text("gitdir: ../.git/worktrees/other")
        self.assertEqual(source_digest(self.root, "."), fingerprint)
        # 入れ子リポジトリの作業ツリー自体の変更は検出する
        (nested / "code.py").write_text("code v2")
        self.assertNotEqual(source_digest(self.root, "."), fingerprint)
        # 管理領域そのものや配下は原典にできない（ファイル形式の .git も含む）
        (self.root / "git-link").symlink_to(git, target_is_directory=True)
        for path in (".git", ".git/index", ".svn", ".hg/state",
                     "vendor/lib/.git", "worktree/.git", "git-link", "git-link/index"):
            with self.subTest(path=path):
                with self.assertRaisesRegex(ValueError, "原典にできません"):
                    source_digest(self.root, path)
        # 対応表の source.path 経由でもエラーになる
        self.data["source"] = {"locator": ".git", "path": ".git", "digest": "0" * 64}
        self.write(self.map, self.data)
        result = self.run_cli("validate", expected=1)
        self.assertIn("原典にできません", str(result["errors"]))

    def test_incomplete_manual_duplicate_judgment_shows_both(self):
        other = "REQ-COUNT-002"
        self.write(self.req.with_name(other + ".yaml"),
                   {**self.read(self.req), "id": other, "title": self.candidate["title"]})
        # entries を欠く手書き判断では自動検出を抑止できず、両方出る
        self.data["judgments"] = [{"kind": "duplicate", "topic": "既存要件との違い", "reason": "別の画面",
                                   "items": [other]}]
        self.write(self.map, self.data)
        judgments = self.run_cli("status")["changes"][0]["intake"][0]["judgments"]
        self.assertEqual(len(judgments), 2)
        self.assertEqual(len([row for row in judgments if row.get("detected")]), 1)
