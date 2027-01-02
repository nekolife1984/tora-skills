from contextlib import redirect_stdout
import hashlib
from io import StringIO
from itertools import permutations, product
import json
import os
from datetime import date, datetime, timedelta
from pathlib import Path
import shutil
import subprocess
import sys
import tempfile
import unittest
from unittest.mock import patch

import yaml


ROOT = Path(__file__).resolve().parents[1]
SKILL = ROOT / "skills/tora"
CLI = SKILL / "scripts/tora.py"
sys.path.insert(0, str(CLI.parent))
import tora
from tora_lib.approval import present
from tora_lib.bindings import scan_bindings
from tora_lib.project import Project
from tora_lib.records import validate_record
from tora_lib.revision import implementation, snapshot, specification
from tora_lib.testing import make_plan
from tora_lib.workflow import collect_pending_sources, confirmation_rows, load_changes, review_topics, unchanged_bugfix
from tora_lib.workflow import completion_digest, completion_problem, handover_cycles, review_problem, serialize, stage

REQ = "REQ-COUNT-001"
SPEC = "SPEC-COUNT-001"
TEST = "TEST-COUNT-001"
R1 = f"{SPEC}/R1"
R2 = f"{SPEC}/R2"


PROTECTED_URL_CASES = (
    "https://example.org/guide#予約の手順 を参照する。",
    "https://example.org/guide#予約の手順-1 を参照する。",
    "https://example.org/guide#予約を確認する を参照する。",
    "https://example.org/guide#予約の手順-1",
    "https://example.org/guide#予約を確認する。",
    "https://example.org/guide#予約の手順-1、次の資料も参照する。",
    "https://example.org/guide#予約を確認する\n次の資料も参照する。",
    "https://example.org/search?q=予約を確認する を参照する。",
    "[資料](https://example.org/spec_(v1)/SQL.pdf)",
    "HTTPS://example.org/guide#APIキー を参照する。",
    "Http://example.org/guide#予約の手順 を参照する。",
    "https://example.org/guide#APIキー を参照する。",
    "https://example.org/search?q=予約を確認する",
    "https://example.org/search?q=予約を確認する。",
    "https://example.org/予約を確認する を参照する。",
    "https://example.org/guide#予約を確認してから登録。",
)


def copy_sample(src, dst, **kwargs):
    # 公開用サンプルに同梱した生成物やローカルのビルド生成物を除き、生成前の状態から検証する。
    generated = {"spec.md", "spec.html", "markdown", ".tora"}

    def ignore_generated(directory, names):
        if Path(directory) == Path(src):
            return generated.intersection(names)
        return set()

    shutil.copytree(src, dst, ignore=ignore_generated, **kwargs)


class ProjectTest(unittest.TestCase):
    subprocess_cli = False

    def setUp(self):
        temp = tempfile.TemporaryDirectory()
        self.addCleanup(temp.cleanup)
        self.root = Path(temp.name)
        self.specs = self.root / "specs"
        self.sources = self.specs / "yaml"
        self.change = self.specs / "changes/count.yaml"
        self.req = self.sources / "items/REQ-COUNT-001.yaml"

    def run_cli(self, *args, expected=0, human=False, cli=CLI):
        command = list(args)
        if not human:
            command.append("--json")
        if self.subprocess_cli or cli != CLI:
            result = subprocess.run([sys.executable, "-B", cli, *command],
                                    cwd=self.root, capture_output=True, text=True)
            code, output = result.returncode, result.stdout
            self.assertEqual(code, expected, output + result.stderr)
        else:
            # 多数のCLI呼び出しでPythonと依存モジュールの起動を繰り返さない。
            previous = Path.cwd()
            with StringIO() as stdout, redirect_stdout(stdout):
                try:
                    os.chdir(self.root)
                    code = tora.main(command)
                finally:
                    os.chdir(previous)
                output = stdout.getvalue()
            self.assertEqual(code, expected, output)
        if human:
            return output
        data = json.loads(output)
        self.assertEqual(data["ok"], expected == 0)
        self.assertEqual(data["output_version"], 1)
        if data["command"] == "validate":
            keys = {"output_version", "command", "ok", "errors", "warnings", "error_count", "warning_count",
                    "phase", "stop_reasons", "changes"}
            self.assertEqual(set(data) - {"message"}, keys)
            self.assertEqual(data["error_count"], len(data["errors"]))
            self.assertEqual(data["warning_count"], len(data["warnings"]))
            for unit in data["changes"]:
                self.assertEqual(set(unit), {"id", "phase", "stop_reasons"})
            return data
        for key in ("phase", "next_actions", "stop_reasons", "human_decisions",
                    "references", "changes", "warnings", "errors", "command", "return_to"):
            self.assertIn(key, data)
        if data["command"] != "next":
            self.assertIn("revision", data)
        return data

    def sample(self):
        copy_sample(ROOT / "examples/sample/specs", self.specs)
        return self.run_cli("init")

    def read(self, path):
        return yaml.safe_load(path.read_text(encoding="utf-8"))

    def write(self, path, data):
        path.write_text(yaml.safe_dump(data, allow_unicode=True), encoding="utf-8")

    def append(self, *records):
        data = self.read(self.change)
        data["records"].extend(records)
        self.write(self.change, data)

    def append_completion_record(self, record):
        change = self.read(self.change)
        checksum = completion_digest(change["id"], change["records"], record)
        self.append({**record, "completion_digest": checksum})

    def defer_impacts(self, unit):
        self.append(*({"type": "impact", "actor": "依頼者", "target": key, "revision": unit["revision"],
                       "basis": basis, "action": "defer", "reason": "影響なし"}
                      for key, basis in unit["impact_basis"].items()))

    def review(self, revision, impact_basis=None):
        impact_basis = impact_basis or {}
        return {"type": "review", "revision": revision, "author": "作成者", "reviewer": "担当者",
                "evidence": "レビュー記録", "findings": [], "assessment": [],
                "impact_candidates": list(impact_basis), "impact_basis": impact_basis}

    def implementation_review(self, current):
        return {**current, "type": "implementation_review", "author": "作成者", "reviewer": "担当者",
                "evidence": "レビュー記録", "findings": [], "assessment": []}

    def approval(self, revision, at="2026-01-01T00:00:00Z", ident=None):
        project = Project(self.root)
        project.configure()
        project.load()
        load_changes(project)
        change = next(c for c in project.changes.values()
                      if (not ident or c["id"] == ident) and specification(project, c) == revision)
        shown, _ = present(project, change, revision, [], False)
        return shown, {**shown, "type": "approval", "actor": "依頼者", "at": at}

    def exception(self, revision, topic):
        return {"type": "exception", "topic": topic, "actor": "依頼者", "reason": "試用期間",
                "impact": "長文の入力", "revision": revision, "expires": "2099-01-01"}

    def boundary(self, revision):
        return {"type": "boundary", "revision": revision, "author": "作成者", "files": ["code.py"], "bindings": []}

    def bindings(self, key=SPEC):
        return [{"path": "code.py", "id": key, "kind": "Implements"}]

    def plan(self, unit):
        targets = unit["test_targets"]
        regression = set(unit["tests"]) - set(targets)
        excluded = {key: "影響なし" for key in unit["test_inputs"] if key not in unit["tests"]}
        return make_plan(unit["id"], unit["revision"], targets, unit["test_inputs"], regression,
                         excluded, "確認者", "網羅性の確認")

    def start_verification(self, revision, targets=(R1, R2), at="2026-01-01T00:00:00Z", impact_basis=None):
        binding = SPEC if R1 in targets else "POL-COUNT-001"
        (self.root / "code.py").write_text(f"# Implements: {binding}\n")
        self.append(self.review(revision, impact_basis), *self.approval(revision, at),
                    self.boundary(revision),
                    {"type": "implementation", "revision": revision, "files": ["code.py"], "tests": [TEST],
                     "bindings": self.bindings(binding), "semantic_targets": list(targets)})
        return self.record_verification(revision)

    def record_verification(self, revision):
        ident = self.read(self.change)["id"]
        result = next(unit for unit in self.run_cli("status")["changes"] if unit["id"] == ident)
        self.assertEqual(result["phase"], "検証")
        current = {"revision": revision, "implementation": result["implementation_version"]}
        outcome = {**current, "actor": "確認者", "result": "pass", "evidence": "結果"}
        self.append(self.plan(result),
                    {**outcome, "type": "test", "target": TEST, "acceptance": "pass", "input": result["test_inputs"][TEST]},
                    self.implementation_review(current))
        return {**outcome, "type": "semantic"}

    def ready(self, index=0):
        unit = self.run_cli("status")["changes"][index]
        self.assertEqual(unit["phase"], "検証")
        self.assertIn("completion", unit["stop_reasons"][0])
        self.assertIn("completion", unit["next_actions"][0])
        return {**unit["completion_template"], "actor": "担当者",
                "at": "2026-01-10T12:00:00+09:00", "evidence": "完了確認"}

    def complete(self, ident=None, at="2026-01-10T12:00:00+09:00", expected=0):
        ident = ident or self.read(self.change)["id"]
        before = self.change.read_bytes()
        args = ["complete", ident, "--actor", "担当者", "--evidence", "完了確認"]
        if at:
            args.extend(["--at", at])
        result = self.run_cli(*args, expected=expected)
        if expected:
            self.assertEqual(before, self.change.read_bytes())
            self.assertTrue(result["stop_reasons"])
            return result
        unit = next(u for u in result["changes"] if u["id"] == ident)
        self.assertEqual(unit["phase"], "完了")
        return result["completion"]

    def request(self, *args):
        unit = self.run_cli("status")
        self.append(self.review(unit["revision"], unit["impact_basis"]))
        return self.run_cli("request", "count", *args)

    def approve(self, record, expected=0):
        return self.run_cli("approve", "count", "--request-id", record["request_id"],
                            "--actor", "依頼者", expected=expected)


class ConfirmationAggregationTest(unittest.TestCase):
    def test_unit_scope_exceptions_and_stages(self):
        today = date(2026, 1, 1)

        def collect(ident, targets, scope, impacts, records):
            change = {"id": ident, "targets": {"add": targets}}
            unit = {"revision": ident, "impact_candidates": impacts}
            if ident in exceptions:
                records = [*records, {"type": "exception", "topic": topic,
                                      "revision": ident, "expires": today.isoformat()}]
            return collect_pending_sources(nodes, change, unit, records, today, scope, scope | set(impacts))

        for relation, assigned, same, exceptions, blocks in product(
                ("target", "upstream", "record"), (False, True), (False, True),
                ((), ("parent",), ("child",), ("parent", "child")),
                ("聞き取り", "作成", "レビュー", "承認", "実装", "検証", "完了")):
            with self.subTest(relation=relation, assigned=assigned, same=same, exceptions=exceptions, blocks=blocks):
                topic = "共通" if same else "下流"
                nodes = {
                    "base": {"pending_confirmations": [{"what": "共通", "blocks": "レビュー"}]},
                    "test": {"pending_confirmations": [{"what": topic, "blocks": blocks}]},
                }
                targets = ["base"] if relation == "target" else ["target"]
                scope = set(targets)
                records = []
                if relation == "upstream":
                    scope.add("base")
                if relation == "record":
                    records.append({"type": "confirmation", "topic": "共通"})

                sources = {"parent": collect("parent", targets, scope, ["test"], records)}
                if assigned:
                    sources["child"] = collect("child", ["test"], {"test"}, [], [])
                impact = next(s for s in sources["parent"] if s.relation == "impact")
                self.assertEqual((impact.source_id, impact.blocks, impact.waived),
                                 ("test", blocks, "parent" in exceptions))
                rows, approval = confirmation_rows(sources)
                reversed_sources = {key: tuple(reversed(group)) for key, group in reversed(sources.items())}
                self.assertEqual(confirmation_rows(reversed_sources), (rows, approval))

                early = blocks in ("聞き取り", "作成", "レビュー")
                parent_scope = not (same and "parent" in exceptions)
                parent_impact = early and "parent" not in exceptions
                child_scope = assigned and early and "child" not in exceptions
                expected = {"共通"} if parent_scope else set()
                if parent_impact:
                    expected.add(topic)
                self.assertEqual(set(review_topics(sources["parent"])[1]), expected)
                self.assertEqual([row.topic for row in approval["parent"]], ["共通"] if parent_scope else [])
                if assigned:
                    self.assertEqual(set(review_topics(sources["child"])[1]), {topic} if child_scope else set())
                    self.assertEqual([row.topic for row in approval["child"]], [topic] if child_scope else [])

                displayed = []
                if parent_scope:
                    displayed.append(("change", "parent", "共通"))
                if child_scope:
                    displayed.append(("change", "child", topic))
                elif parent_impact and not same:
                    displayed.append(("item", "test", topic))
                self.assertCountEqual([row[:3] for row in rows], displayed)
                represented = [(s.unit, s.relation, s.source_id, s.text) for row in rows for s in row.sources]
                required = []
                if parent_scope:
                    required.append(("parent", relation, "parent" if relation == "record" else "base", "共通"))
                if parent_impact:
                    required.append(("parent", "impact", "test", topic))
                if child_scope:
                    required.append(("child", "target", "test", topic))
                self.assertCountEqual(represented, required)

    def test_shared_impact_and_unrelated_same_text(self):
        nodes = {key: {"pending_confirmations": [{"what": "表示位置", "blocks": "レビュー"}]}
                 for key in ("test", "other")}
        sources = {}
        for ident, scope, impacts in (("a", set(), ["test"]), ("b", set(), ["test"]),
                                      ("c", {"other"}, [])):
            change = {"id": ident, "targets": {"add": list(scope)}}
            unit = {"impact_candidates": impacts}
            sources[ident] = collect_pending_sources(nodes, change, unit, [], date.today(),
                                                     scope, scope | set(impacts))
        rows, approval = confirmation_rows(sources)
        self.assertEqual([row[:3] for row in rows], [("change", "c", "表示位置"), ("item", "test", "表示位置")])
        self.assertEqual([s.unit for s in rows[1].sources], ["a", "b"])
        self.assertEqual([len(approval[key]) for key in ("a", "b", "c")], [0, 0, 1])

    def test_shared_nonrepresentative_impact_confirmation(self):
        nodes = {key: {"pending_confirmations": [{"what": "期待値", "blocks": "レビュー"}]}
                 for key in ("TEST-001", "TEST-002")}
        sources = {}
        for ident, impacts in (("a", ["TEST-001", "TEST-002"]), ("b", ["TEST-002"])):
            change = {"id": ident, "targets": {"add": []}}
            unit = {"impact_candidates": impacts}
            sources[ident] = collect_pending_sources(nodes, change, unit, [], date.today(), set(), set(impacts))
            self.assertEqual(set(review_topics(sources[ident])[1]), {"期待値"})

        rows, approval = confirmation_rows(sources)
        self.assertEqual(approval, {"a": [], "b": []})
        self.assertEqual([row[:3] for row in rows], [("item", "TEST-001", "期待値")])
        self.assertEqual([(s.unit, s.source_id) for s in rows[0].sources],
                         [("a", "TEST-001"), ("a", "TEST-002"), ("b", "TEST-002")])

    def test_impact_confirmation_bridges_existing_rows(self):
        first, second = "TEST-001", "TEST-002"
        nodes = {key: {"pending_confirmations": [{"what": "期待値", "blocks": "レビュー"}]}
                 for key in (first, second)}

        def collect(ident, keys):
            change = {"id": ident, "targets": {"add": []}}
            unit = {"impact_candidates": keys}
            return collect_pending_sources(nodes, change, unit, [], date.today(), set(), set(keys))

        sources = {"a": collect("a", [first]), "b": collect("b", [second]), "c": collect("c", [first, second])}
        for order in permutations(sources):
            with self.subTest(order=order):
                ordered = {ident: sources[ident] for ident in order}
                rows, approval = confirmation_rows(ordered)
                self.assertEqual(approval, {"a": [], "b": [], "c": []})
                self.assertEqual([row[:3] for row in rows], [("item", first, "期待値")])
                self.assertEqual([(s.unit, s.source_id) for s in rows[0].sources],
                                 [("a", first), ("b", second), ("c", first), ("c", second)])

        # 統合で消えた行の項目を後続の変更が参照しても、同じ行に加わる。
        rows, _ = confirmation_rows({**sources, "d": collect("d", [second])})
        self.assertEqual(len(rows), 1)
        self.assertEqual([s.unit for s in rows[0].sources], ["a", "b", "c", "c", "d"])

    def test_intake_alias_and_exception_use_original_text(self):
        change = {"id": "count", "targets": {"add": ["req"]}}
        judgment = {"topic": "入力", "questions": ["空文字", "空白"], "resolved": False, "digest": "judgment"}
        unit = {"revision": "rev", "impact_candidates": [], "intake": [{"judgments": [judgment]}]}
        nodes = {"req": {"pending_confirmations": [{"what": text, "blocks": "作成"} for text in ("空文字", "空白")]}}
        records = [{"type": "exception", "topic": "空文字", "revision": "rev", "expires": "2026-01-01"}]
        sources = collect_pending_sources(nodes, change, unit, records, date(2026, 1, 1), {"req"}, {"req"})
        self.assertEqual({s.text: s.waived for s in sources}, {"入力": False, "空文字": True, "空白": False})
        questions, confirmations = review_topics(sources)
        self.assertEqual(set(questions), {"入力"})
        self.assertEqual({s.source_id for s in questions["入力"]}, {"judgment", "req"})
        self.assertFalse(confirmations)
        self.assertEqual(confirmation_rows({"count": sources}), ([], {"count": []}))


class WorkflowTest(ProjectTest):
    def test_copy_sample_excludes_generated_files(self):
        sample = self.root / "sample"
        source = self.req.relative_to(self.specs)
        generated = ("spec.md", "spec.html", "markdown/req.md", ".tora/revisions/snapshot.json")
        sources = (source, "docs/spec.md", "docs/markdown/req.md")
        for name in (*sources, *generated):
            path = sample / name
            path.parent.mkdir(parents=True, exist_ok=True)
            path.write_text("id: REQ-COUNT-001", encoding="utf-8")

        copy_sample(sample, self.specs)

        for name in sources:
            self.assertEqual((self.specs / name).read_bytes(), (sample / name).read_bytes(), name)
        for name in ("spec.md", "spec.html", "markdown", ".tora"):
            self.assertFalse((self.specs / name).exists(), name)

    def test_review_examples_in_references(self):
        examples = {}
        for name in ("review", "verification"):
            guide = (SKILL / "references" / f"{name}.md").read_text()
            for block in guide.split("```yaml\n")[1:]:
                for record in yaml.safe_load(block.split("```")[0]):
                    validate_record(record, {})
                    examples[record["type"]] = record
        review = examples["review"]
        self.assertTrue(review["impact_candidates"])
        self.assertTrue(review["findings"])
        self.assertTrue(review["assessment"])
        self.assertIn(review["findings"][0], review_problem(review, "personal"))
        self.assertIn(review["assessment"][0]["finding"], review_problem(review, "public"))

        implementation_review = examples["implementation_review"]
        self.assertIsNone(review_problem(implementation_review, "public"))
        semantic = self.start_verification(self.sample()["revision"])
        self.append({**implementation_review, "revision": semantic["revision"],
                     "implementation": semantic["implementation"]})
        self.append({**semantic, "target": R1}, {**semantic, "target": R2})
        self.ready()

    def test_help(self):
        root = self.run_cli("help", human=True)
        for term in ("Python 3.10", "PyYAML", "jsonschema"):
            self.assertIn(term, root)
        topics = {
            "init": ("--packs", "--purpose", "失効", "review_policy", "核のみ",
                     "review_limit は help status または help next", "intake_exclude は help import",
                     "forbidden_terms は help validate"),
            "pack": ("screen", "核のみ", "後から追加", "合意してから有効化"),
            "next": ("review_limit", "review_continue", "implementation_review", "generated_state", "generated_outputs"),
            "import": ("intake_exclude", "粒度確認", "specs/markdown/", "--present は候補の提示者、--confirm は粒度を確認した人"),
            "build": ("specs/markdown/items/", "確認ダイジェスト", "未承認のみ"),
            "request": ("承認対象と影響範囲",),
            "status": ("仕様リビジョン", "実装の版", "impact_basis", "impact_candidates", "completion_template",
                       "generated_state", "generated_outputs", "計画が無効または未計画の間は再計画後に確定する暫定集合",
                       "スキルルート（SKILL.md のあるディレクトリ）からの相対パス", "対象IDが未定"),
            "validate": ("error_count", "warning_count", "旧形式の記録は現行形式で書き直してください",
                         "forbidden_terms には項目種別ごとに語の一覧", "forbidden_terms: {REQ: [SQL]}",
                         "IHDR、IDAT、IEND、PLTE、tRNS、gAMA、pHYs、sRGB",
                         "許可されていないチャンクを除去したPNGを再登録"),
            "check": ("対象と上流のすべてのSPECに Implements: の束縛が必要です", "Verifies:", "対象外",
                      "実装範囲を分ける場合は変更単位を分けてください",
                      "承認依頼の提示前なら対象を分けてください", "withdraw で取り下げて新しい変更単位に分け直す",
                      "check --after を再実行して完了まで進めてください",
                      "--move で指定した束縛の移動を認めた人"),
            "approve": ("差分と詳細を確認して正式承認した人（承認者）", "最新の提示の request_id", "承認日時"),
            "record-test": ("test_inputs", "--acceptance", "--plan では --revision と --implementation を外し",
                            "check <変更ID> --before --author <実装者> --file <既存の全ファイル> --file <code_ref>",
                            "check <変更ID> --after --test <TEST-ID>", "record-test <変更ID> --plan を再実行",
                            "tests の全件",
                            "--plan は網羅性と除外理由の確認者、結果記録はテストの実行者"),
            "semantic": ("SPEC-ID/規則ID", "別の担当者", "実装者と別に意味的チェックを行った判定者"),
            "complete": ("completion_template", "completion_digest", "検証の証拠を確認して完了記録を残す担当者"),
            "withdraw": ("--request-id", "--actor", "--reason", "取り下げを決めた依頼者または承認者",
                         "取り下げ時点の対象 targets",
                         "取り下げ後に現在の対象が記録した targets と異なると検証エラーになる"),
        }
        for cmd in ("init", "pack", "import", "status", "next", "validate", "complete", "build", "context", "impact", "help",
                    "request", "approve", "withdraw", "check", "record-test", "semantic"):
            help_text = self.run_cli("help", cmd, human=True)
            self.assertEqual(help_text, self.run_cli(cmd, "--help", human=True))
            self.assertEqual(help_text, self.run_cli(cmd, "--help")["help"])
            for term in topics.get(cmd, ()):
                self.assertIn(term, help_text)
            if cmd in ("status", "next", "impact", "complete"):
                self.assertIn("画面が下流の影響候補", help_text)
                self.assertIn("画像だけの差し替えでも現在の impact_basis で影響を判断し直します", help_text)
            if cmd in ("request", "approve"):
                self.assertIn("同じパスで差し替えても再レビュー、再提示、再承認", help_text)
            if cmd == "validate":
                self.assertNotIn("未リリース", help_text)
            if cmd == "approve":
                source = "AIが最新の提示記録から取得した依頼ID"
                self.assertIn(f"{source}と現在の版、提示内容を照合", help_text)
                self.assertIn(source, help_text.split("--request-id REQUEST_ID")[-1].split("--actor")[0])
                self.assertNotIn("人が確認した依頼ID", help_text)
                for term in ("specs/.tora/requests/", "digest.json", "承認対象と影響範囲", "changes[].image_change"):
                    self.assertNotIn(term, help_text)
            if cmd == "init":
                self.assertLess(len(help_text.splitlines()), 30)
                for term in ("completion_template", "SPEC-ID/規則ID", "impact_basis", "check --after"):
                    self.assertNotIn(term, help_text)
        self.run_cli("context", expected=2)
        self.run_cli("help", "unknown", expected=2)

    def test_next_is_the_skill_entry_point(self):
        entry = (SKILL / "SKILL.md").read_text().split("## 入口")[1].split("## 役割")[0]
        self.assertIn("既存プロジェクトは `next` で次の行動を確認し、全体像や仕様リビジョン・実装の版の確認は `status` で行う", entry)
        self.sample()
        status = self.run_cli("status")
        nxt = self.run_cli("next")
        self.assertEqual(nxt["packs"], status["packs"])
        self.assertEqual(set(nxt), {"output_version", "command", "ok", "errors", "warnings", "packs",
                                    "phase", "return_to", "next_actions", "stop_reasons", "human_decisions",
                                    "references", "route", "changes", "generated_state", "generated_outputs",
                                    "handover_confirmations"})
        for key in ("phase", "next_actions", "stop_reasons", "human_decisions", "references"):
            self.assertEqual(nxt[key], status[key])
        for key in ("project_revision", "revision", "implementation_version", "review_policy",
                    "semantic_targets", "impact_candidates", "impact_basis", "intake"):
            self.assertIn(key, status)
        for key in ("project_revision", "revision", "implementation_version", "review_policy",
                    "semantic_targets", "test_inputs", "impact_candidates", "impact_basis",
                    "completion_template", "intake"):
            self.assertNotIn(key, nxt)
            self.assertNotIn(key, nxt["changes"][0])
        self.assertEqual(set(nxt["changes"][0]),
                         {"id", "phase", "return_to", "next_actions", "stop_reasons",
                          "human_decisions", "references", "route", "generated_state"})
        human = self.run_cli("next", human=True)
        self.assertIn("次の行動", human)
        self.assertNotIn(status["revision"], human)
        self.assertNotIn(status["project_revision"], human)
        output = self.run_cli("status", human=True)
        for key in ("project_revision", "revision"):
            self.assertIn(status[key][:12] + "…", output)
            self.assertNotIn(status[key], output)
        self.assertEqual(output.count("版の全文は status --json"), 1)

    def test_status_shows_version_hint_once_on_validation_error(self):
        self.sample()
        other = "REQ-OTHER-001"
        self.write(self.req.with_name(f"{other}.yaml"), {**self.read(self.req), "id": other, "title": ""})
        status = self.run_cli("status", expected=1)
        self.assertTrue(status["errors"])
        self.assertIsNone(status["project_revision"])
        output = self.run_cli("status", human=True, expected=1)
        revision = status["changes"][0]["revision"]
        self.assertIn(f"仕様リビジョン {revision[:12]}…", output)
        self.assertNotIn(revision, output)
        self.assertEqual(output.count("版の全文は status --json で確認できます。"), 1)

    def test_next_stays_slim_with_multiple_changes_and_errors(self):
        self.sample()
        self.add_child_test()
        nxt = self.run_cli("next")
        self.assertEqual(nxt["phase"], "変更単位別")
        self.assertEqual(len(nxt["changes"]), 2)
        for unit in nxt["changes"]:
            self.assertLessEqual(set(unit), {"id", "phase", "return_to", "next_actions", "stop_reasons",
                                             "human_decisions", "references", "can_request",
                                             "can_approve", "can_implement", "can_withdraw",
                                             "confirmation_block", "route", "generated_state"})
        self.assertNotIn("revision", nxt)
        human = self.run_cli("next", human=True)
        self.assertEqual(human.count("工程　"), 2)
        for command in ("status", "next"):
            output = self.run_cli(command, human=True)
            self.assertEqual(output.count("参照文書（パスはスキルフォルダ基準）"), 1)
            for path in self.run_cli(command)["references"]:
                self.assertEqual(output.count(path), 1)
        self.assertNotIn("仕様リビジョン", human)
        # 検証エラー時も next は軽い形で、エラーと次の行動を示す
        self.write(self.req, {**self.read(self.req), "title": ""})
        blocked = self.run_cli("next", expected=1)
        self.assertTrue(blocked["errors"])
        self.assertNotIn("revision", blocked)
        self.assertNotIn("project_revision", blocked)
        for unit in blocked["changes"]:
            self.assertNotIn("revision", unit)
        output = self.run_cli("next", expected=1, human=True)
        self.assertIn("エラー", output)
        self.assertIn("次の行動", output)
        self.assertNotIn("仕様リビジョン", output)

    def test_next_groups_pending_additions_but_keeps_other_errors(self):
        self.sample()
        change = self.read(self.change)
        added = [f"REQ-COUNT-{number:03d}" for number in range(2, 30)]
        change["targets"]["add"] = added
        self.write(self.change, change)
        output = self.run_cli("next", expected=1, human=True)
        self.assertIn("28件の正本が未作成", output)
        self.assertIn("項目・登録簿の行を作成", output)
        self.assertIn("IDの書き間違い・作成漏れ", output)
        self.assertNotIn("変更対象 REQ-COUNT-", output)
        for command in ("next", "validate"):
            result = self.run_cli(command, expected=1)
            self.assertEqual([error["message"] for error in result["errors"]],
                             [f"変更対象 {key} がありません。" for key in added])
        change["targets"]["update"] = ["REQ-COUNT-030"]
        self.write(self.change, change)
        output = self.run_cli("next", expected=1, human=True)
        self.assertIn("28件の正本が未作成", output)
        self.assertIn("変更対象 REQ-COUNT-030 がありません。", output)

    def test_interview_steps_and_reference_priority(self):
        self.run_cli("init", "--packs", "design,operations")
        interview = (SKILL / "references/interview.md").read_text()
        self.assertIn("既存設定を確認し、未決事項だけを聞く", interview)
        self.assertIn("利用者範囲や概要の各項目、題名、ドメイン名が決まっていれば", interview)
        for command in ("status", "next"):
            output = self.run_cli(command, human=True)
            guidance = output.split("次の行動\n")[1].split("停止理由")[0].splitlines()
            self.assertEqual(guidance[0], "既存設定を確認し、未決事項だけを聞く")
            steps = [line for line in guidance if line[0].isdigit()]
            self.assertEqual(len(steps), 6)
            for number, (line, subject) in enumerate(zip(steps, (
                "利用者範囲を聞く", "背景、目的、対象利用者、ゴール、やらないことを聞く", "パックを提案", "ドメイン名",
                "review_policy", "変更提案を specs/changes/ に記録",
            )), 1):
                self.assertTrue(line.startswith(f"{number}. "))
                self.assertIn(subject, line)
            self.assertIn("init の既定値 public だけでは確認済みと扱わず、依頼者に確認してから設定する", steps[0])
            self.assertIn("未定の項目は省略できる", steps[1])
            self.assertIn("1つの成果に収まり、削除や広い更新を含まない場合", guidance[5])
            self.assertIn("承認依頼の提示時に確認する", guidance[5])
            self.assertIn("それ以外は項目作成前に変更単位の分け方と対象範囲を確認する", guidance[6])
            self.assertIn("purpose", steps[4])
            self.assertIn("未決事項", steps[5])
            paths = self.run_cli(command)["references"]
            self.assertEqual(paths[:2], ["references/interview.md", "references/core.md"])
            self.assertTrue(any("combinations/" in path for path in paths))
            self.assertEqual(output.split("参照文書（パスはスキルフォルダ基準）\n")[1].splitlines(),
                             [f"工程 {paths[0]}", f"核 {paths[1]}", *(f"必要に応じて {path}" for path in paths[2:])])

    def test_approval_guidance_and_withdrawal_label(self):
        revision = self.sample()["revision"]
        self.append(self.review(revision))
        for presented in (False, True):
            if presented:
                shown = self.run_cli("request", "count")["record"]
            for command in ("status", "next"):
                state = self.run_cli(command)
                self.assertEqual(state["phase"], "承認")
                action = state["next_actions"][0]
                self.assertIn("references/review.md の定型", action)
                self.assertIn("返信に依頼IDを含めるよう求めない", action)
                output = self.run_cli(command, human=True)
                self.assertIn("工程 references/review.md\n核 references/core.md\n", output)
                self.assertNotIn("必要に応じて references/core.md", output)
                self.assertIn(f"次の行動 {action}", output)
                self.assertNotIn("次の行動 人が中止", output)
                if presented:
                    self.assertIn("中止する場合 tora withdraw count --request-id", output)
                    self.assertIn(f"--request-id {shown['request_id']}", output)
                    self.assertIn("AIが最新の提示と照合するために依頼IDを使用します", output)
                    self.assertIn("依頼者の入力は不要です", output)
                    self.assertIn("取り下げを記録する", state["next_actions"][1])
                else:
                    self.assertNotIn("中止する場合", output)

    def test_pack_selection_guidance(self):
        root = Path(__file__).resolve().parents[1] / "skills/tora"
        interview = (root / "references/interview.md").read_text()
        for term in ("## パックの選択", "画面", "データベース", "性能・可用性などの条件", "定期実行や配備手順",
                     "提案し、合意してから有効化", "核のみで足りる", "後から追加",
                     "依存先のパックは自動で有効化", "追加のみで外せない", "核のみで進めることにした",
                     "| 核 | 要件・仕様・テスト・決定記録・方針、用語集・パラメータ |",
                     "| 画面 | 画面・フロー・状態遷移、デザイン登録簿 |",
                     "データと運用も一緒に有効になる",
                     "| データ | インターフェース・論理データ・物理データ・権限、エラー登録簿 |",
                     "運用も一緒に有効になる",
                     "| 運用 | ジョブ・配備・運用、外部システム・ログ・指標・カレンダー・通知の各登録簿 |",
                     "要らない場合", "`pack list` の出力を一覧の正本として使う",
                     "提案するパックごとに、選ぶ理由と、選ぶと書けるようになる項目種別（仕様書の種類）・登録簿の一覧を示す",
                     "依頼者にはパック、項目種別、登録簿を日本語名だけで示す",
                     "正式な日本語名を残し、専門用語の初出に平易な言い換えを添える",
                     "登録簿は「共通の決まりや設定をまとめた一覧」", "フロー（操作の流れ）",
                     "インターフェース（外部とのやり取りの約束）", "論理データ（何を記録するか）",
                     "物理データ（どこにどう保存するか）", "配備（使う場所にプログラムを設置する手順）",
                     "AIは選ばれたパックの日本語名を `pack list` のコードに変換して有効化する",
                     "同時に有効になるパックの名前を伝え、「依存込みで書けるもの」の一覧を示す",
                     "常に有効な核で書けるものは共通の一覧として一度示す",
                     "質問ツールでパックを選ばせる際は、各選択肢の説明に、パックが要る場合と依存先を含めて書ける仕様書・登録簿の一覧を含める",
                     "一覧を要約する場合は、質問の直前か直後に、依存先を含む仕様書・登録簿の全文一覧を添える"):
            self.assertIn(term, interview)
        self.assertIn(
            "| 設計 | 設計・詳細設計・非機能要件 | 作り方の判断や性能・可用性などの条件を記録する場合 | "
            "設計・詳細設計・非機能要件のいずれも記録しない場合 | なし |",
            interview.splitlines())
        choices = interview.split("次の表はパック単体")[1].split("質問ツールでパック")[0]
        self.assertNotIn("`", choices)
        for path in ("SKILL.md", "references/authoring.md"):
            self.assertIn("合意してから", (root / path).read_text())

    def test_authoring_guidance_by_material(self):
        authoring = (SKILL / "references/authoring.md").read_text()
        for term in ("## 材料別の確認項目", "有効なパック", "関係する材料がある場合だけ",
                     "関係ない項目は確認不要", "未定の点だけを依頼者に確認",
                     "SPECの規則（`rules`）", "対象と上流にSPECがない場合は、受入条件となる `proposal`"):
            self.assertIn(term, authoring)
        rows = {
            "ファイル・CLI": ("核のみ", "文字コード", "BOM", "改行", "ファイル更新順序", "終了コード", "空入力"),
            "画面": ("`screen`", "空状態", "権限"),
            "データ": ("`data`", "重複", "削除"),
            "運用": ("`operations`", "失敗時の通知先", "再実行"),
        }
        for material, terms in rows.items():
            row = next(line for line in authoring.splitlines() if line.startswith(f"| {material}（"))
            for term in terms:
                self.assertIn(term, row)

    def test_req_examples_guidance(self):
        authoring = (SKILL / "references/authoring.md").read_text()
        for term in ("REQの具体例（`examples`）は、正常系1件と、境界または例外1件を目安に書く",
                     "前提（`given`）、契機（`when`）、結果（`then`）の3点をそろえる",
                     "具体例は必須ではなく", "単純な要件では無理に作らない"):
            self.assertIn(term, authoring)
        review = (SKILL / "references/review.md").read_text()
        for term in ("REQの具体例がある場合は、正常系と境界・例外を押さえているかを確認する",
                     "目安に届かないことだけでは必須指摘にしない"):
            self.assertIn(term, review)

    def test_normal_use_review_guidance(self):
        review = (SKILL / "references/review.md").read_text()
        self.assertIn("通常利用（`normal`）では", review)
        self.assertIn("他の必須条件にも影響がない場合の任意の改善", review)
        self.assertIn("| 確認点 | 必須になる例 | 推奨に留まる例 |", review)
        for topic, required, recommended in (
                ("本文のない入力", "本文が必須の追加操作", "本文のない入力を拒否"),
                ("新規ファイルの権限", "作成者以外の担当者が通常の手順で読めない", "想定どおりに読み書きできる")):
            row = next(line for line in review.splitlines() if line.startswith(f"| {topic} |"))
            _, _, mandatory, optional, _ = row.split("|")
            self.assertIn(required, mandatory)
            self.assertIn(recommended, optional)

    def test_review_recommendations_in_requester_report(self):
        review = (SKILL / "references/review.md").read_text()
        verification = (SKILL / "references/verification.md").read_text()
        self.assertNotIn("レビューのコメント", review)
        for text in (
            "`records` の `review` や `implementation_review` に書かず、依頼者へのレビュー結果の報告文に「推奨」",
            "利用者範囲の分類で判定する指摘は `assessment` に判断根拠とともに記録する",
            "その利用者範囲で必須にならない指摘は推奨として扱い、報告文でも「推奨」として示す",
            "`previous_findings` は前回レビューの必須指摘だけであり、推奨指摘は含まない。"
            "推奨指摘は再レビューで解消確認の対象にしない",
        ):
            self.assertIn(text, review)
        record = review.split("## 仕様レビューの記録")[1].split("## レビューの継続判断")[0]
        self.assertIn("必須指摘、利用者範囲による判定のための `assessment`、確認の証拠 `evidence` を書き、推奨指摘は書かない", record)
        self.assertIn("ただし、利用者範囲による判定は、推奨となる場合も `assessment` に残す。", record.splitlines())
        self.assertIn("推奨指摘は仕様レビューと同じく依頼者へのレビュー結果の報告文に「推奨」", verification)
        cycle = review.split("## 推奨指摘の実施と巡回")[1].split("## ")[0]
        for text in (
            "必須指摘が0件になったら",
            "依頼者に採用するか確認してから修正する",
            "採用・見送りの判断は報告文に残す",
            "採用した推奨だけをまとめて修正し、再レビューするまでを1巡",
            "仕様レビューと実装レビューで別々に数え、既定ではそれぞれ1巡まで",
            "必須指摘は推奨の上限の対象外",
            "必須指摘を解消しても推奨の巡回数は戻さない",
            "当該変更単位で実施せず",
            "識別子を報告文と完了報告に残す",
            "見送る場合は理由を報告文に残す",
            "指定された回数を超えて続ける前に、改めて依頼者に確認する",
            "追加する巡回数、対象の推奨の件数と内容、差分の規模、再レビューの範囲、後続に送る場合との違いを示して依頼者に確認する",
            "追加の巡回ごとに確認するか、まとめて上限回数を指定してもらう",
            "自律モードでも上限は同じ",
            "採否の判断と理由は [変更記録の `decision`](interview.md#変更提案と判断の記録) に残す",
            "回数の明示がない場合や指定回数を超える場合は、止めて依頼者に確認する",
            "推奨の巡回中も [停止条件](../SKILL.md#停止条件) に従う",
            "委任範囲に推奨の採否が明示されている場合に限り",
            "委任範囲に巡回数が明示されている場合に限り",
            "全体レビューに戻す条件に当たる場合は対象範囲全体を確認する",
        ):
            self.assertIn(text, cycle)
        self.assertIn("review.md#推奨指摘の実施と巡回", verification)

    def test_user_confirmation_guidance(self):
        root = Path(__file__).resolve().parents[1] / "skills/tora"
        interview = (root / "references/interview.md").read_text()
        choices, mapping = interview.split("## 利用者範囲とレビュー方針")[1].split("AIは回答を")
        self.assertNotIn("`", choices)
        for label, code in (("個人", "personal"), ("限定", "limited"), ("公開", "public")):
            self.assertIn(f"- {label}（", choices)
            self.assertIn(f"{label}なら `{code}`", mapping)
        for term in ("プロジェクトの題名と、仕様書の分類名はそれぞれ何にしますか？",
                     "一度に承認・実装するまとまり", "## 題名とドメイン名", "AIが勝手に名前を決めない", "## 変更単位の切り方と対象範囲",
                     "## 運用設定", "既定値（2回、除外なし）でよい"):
            self.assertIn(term, interview)
        scope = interview.split("## 変更単位の切り方と対象範囲")[1].split("## 運用設定")[0]
        self.assertIn("依頼の範囲が明らかで1つの成果に収まり、削除や広い更新を含まない場合は、"
                      "AIが変更単位を決めて提案文に対象範囲を残し、承認依頼の提示時に確認してもらえばよい。", scope)
        self.assertIn("範囲が曖昧な場合、独立した成果が複数ある場合、削除や広い更新を含む場合は、"
                      "項目を作る前に依頼者に変更単位の分け方と対象範囲を提案して確認する。", scope)
        verification = (root / "references/verification.md").read_text()
        self.assertIn("依頼者または承認者に示して確認", verification)
        self.assertIn("自分で受け入れを決めない", verification)
        review = (root / "references/review.md").read_text()
        self.assertIn("自分で継続を決めない", review)
        self.assertIn("あなたの判断が必要です。", review)
        self.assertIn("修正を続けますか、止めますか？", review)
        self.assertIn("「止める」なら作業を保留します。", review)
        for term in ("同じ領域で必須指摘が2回以上続けて出ること",
                     "修正のたびに新しい組み合わせで必須指摘が出ること",
                     "判定や集計が複数箇所に散っている疑いがあること",
                     "根本原因と根本解決を聞く選択肢を、上位モデルがその時点で利用できるかどうかにかかわらず必ず提示する",
                     "相談文をファイルに残して保存先を示し、回復後に再試行するか、個別修正へ戻るか",
                     "代替のモデルや相談先へ勝手に切り替えない",
                     "対策の範囲と優先順を依頼者に示して確認を取る"):
            self.assertIn(term, review)
        self.assertIn("今回の作業を完了してよいですか？", verification)
        self.assertIn("「この状態で完了する」か「追加で確認する」", verification)
        self.assertIn("〈実際の結果〉のため、満たせていません。", verification)
        self.assertIn("修正して再確認する", verification)
        self.assertIn("確認なしに取り下げない", review)
        intake = (root / "references/intake.md").read_text()
        for prompt in ("どちらに合わせますか？", "要件のまとめ方はこの分け方でよいですか？",
                       "〈推測した動作〉という理解でよいですか？", "要件の分け方をもう一度確認してください。"):
            self.assertIn(prompt, intake)

    def test_poc_first_guidance(self):
        interview = (SKILL / "references/interview.md").read_text()
        poc = interview.split("## PoC先行の認識合わせ")[1].split("## プロジェクトの概要")[0]
        for term in ("聞き取りの早い段階で", "先に小さな試作（PoC）で認識合わせしてから仕様化するか、文章で仕様を固めてから作るかを選択肢として依頼者に提案",
                     "触ってみないと好みや使いにくさが分からない", "選択肢を言葉で並べても選べない",
                     "技術的にできるかどうか自体が未確認", "完成形のイメージが依頼者とAIで共有できていない",
                     "各案で何が変わるかと推奨を示し、質問・選択肢提示ツールがあればそれを使う",
                     "入出力や規則が言葉で決められる小さいCLIやバッチ", "既存仕様の変更で差分が明確",
                     "PoCを作る時間の方が仕様を書いて直すより高くつくものでは提案しない",
                     "提案条件と提案しない条件の両方に当たる場合は、PoCを作る時間の方が明らかに高くつき、確かめたい点を仕様作成や実装中の確認で代替できる場合だけ提案せず、それ以外は規模が小さくても差分が明確でも提案を優先する",
                     "依頼者が既に「まずPoCを作って」「文章で仕様を固めて」のように進め方を指定している場合は、選択肢を提案せずその指定に従う",
                     "提案の前に過去の変更記録を確認し、同じ目的で既に提案して断られた記録があれば再提案しない",
                     "再提案の禁止は断られた目的と同じ目的に限り、別の目的や無関係な新しい変更では改めて提案できる",
                     "提案と回答は、変更単位の聞き取り記録（`records` の `interview`）の `agreed` に残す",
                     "依頼者が進め方を指定した場合も、指定内容を同じ `agreed` に残す",
                     "文章で仕様を固める指定はPoC先行を断られた場合と同様に扱い、同じ目的で画面サンプルも再提案しない",
                     "PoCを作る指定の場合も、後段の作り方と書き戻しを適用する",
                     "その目的と同じ目的で画面サンプルを再提案しない。別の目的や無関係な新しい変更では改めて提案できる",
                     "確かめたい仮説を絞り、捨てる前提で最小限に作る", "プロジェクト直下の `poc/` に日付と名前で分けて置く",
                     "PoCは仕様書の材料で仕様書そのものではなく、決まったことを要件や決定記録（DEC）に書き戻して初めて正式な仕様とする",
                     "正式ルート（仕様作成 → 仕様レビュー → 正式承認 → 実装）に戻り、決まらなかった点は未決事項として残す",
                     "PoCの挙動が仕様と食い違ったら仕様が勝ち、変えたければ仕様を直して承認を取り直す",
                     "本物のコードは仕様化後に作り直す前提とし、PoCのコードをそのまま本物に育てない",
                     "画面サンプルはPoCの一形態"):
            self.assertIn(term, poc)
        self.assertIn("提案の条件と進め方は[聞き取り](interview.md#poc先行の認識合わせ)に沿う",
                      (SKILL / "references/authoring.md").read_text())
        self.assertIn("文章だけでは認識を合わせにくい場合は、先に小さな試作（PoC）を触って確認してから仕様化する選択肢を提案することがある",
                      interview.split("## 全体の流れと依頼者の出番")[1].split("## 途中で判断を求めることがある場面")[0])
        screen = (SKILL / "references/screen.md").read_text()
        self.assertIn("画面サンプルはPoCの一形態で、聞き取りのPoC先行の認識合わせで選んだ場合のほか、仕様作成中に決めにくさが分かった場合も提案できます。",
                      screen)
        self.assertIn("ただし、聞き取りでPoC先行を断られた場合、または文章で仕様を固めるよう指定された場合は、その目的と同じ目的で画面サンプルを再提案しません。別の目的や無関係な新しい変更では改めて提案できます。", screen)

    def test_implementation_interview_guidance(self):
        interview = (SKILL / "references/interview.md").read_text()
        guidance = interview.split("## 実装とテストの取り決め")[1].split("## パックの選択")[0]
        before, coding, environment, testing, errors = guidance.split("\n- ")
        for section, terms in (
            (before, ("AGENTS.md", "pyproject.toml", "設定ファイル", "先に読む", "聞き直さない",
                      "関係する範囲", "決まっていないことだけ", "まとめて確認",
                      "推奨案と理由をまとめて示し", "この案でよいですか？", "一度だけ聞く",
                      "そのまま合意できたら", "変更したい項目だけを個別に聞き")),
            (coding, ("コーディング規約", "docstring", "型ヒント", "命名", "コメントの言語")),
            (environment, ("言語と実行環境", "言語の版", "対応OS", "動かす場所")),
            (testing, ("テストの方針", "枠組み", "主要な流れ", "条件ごと", "境界値", "異常系",
                       "画面操作", "自動化", "手動", "実行方法", "CI", "テストデータ", "実データ",
                       "作成したデータ", "個人情報を含めない")),
            (errors, ("エラー処理とログ", "利用者", "メッセージ", "再試行", "ログの置き場所",
                      "残す内容", "個人情報を含めない")),
        ):
            for term in terms:
                self.assertIn(term, section)
        self.assertRegex(guidance, r"コーディング規約.*方針（POL）")
        self.assertRegex(guidance, r"言語・実行環境.*テストの枠組み.*決定記録（DEC）")

    def test_autonomous_mode_and_roles_guidance(self):
        entry = (SKILL / "SKILL.md").read_text()
        roles = entry.split("## 役割")[1].split("## 自律モード")[0]
        for term in ("| 依頼者 | 変更を依頼し、正式承認を行い、依頼者による確認が必要な条件について実装後の受入確認を行う人",
                     "| 承認者 |", "| 仕様作成者 |", "| レビュー担当 |", "| 実装者 |", "| 確認者 |",
                     "| 実行者 | テストを実行し、実行結果と受入判定を記録する担当者（`test.actor`）",
                     "| 判定者 | 実装者と別に、受入条件ごとの意味的チェックを行う担当者（`semantic.actor`）",
                     "| 完了者 | 検証の証拠を確認して `complete` を実行する担当者"):
            self.assertIn(term, roles)
        for term in ("依頼者が「自律モードで進めてください」と明示した場合に限り",
                     "「あとはお任せ」だけでは自律モードに入らず", "何を委任するのかを依頼者に確認",
                     "追加指定がないという回答だけで委任を推定しない",
                     "委任範囲と理由、委任を受けて決めたこと", "決定記録（DEC）", "`delegation` に委任範囲を書く",
                     "自律モードでも正式承認は依頼者が行い、受入確認は依頼者による確認が必要な条件に限って依頼者が行う",
                     "依頼者の確認自体が不要な場合は結果の報告だけを行い、依頼者の返信を待たない",
                     "AIは承認を捏造せず",
                     "自律モードでも、要件に影響する問題、個人情報、認証情報、金銭、法規制、外部送信、公開、本番、不可逆操作では止まり"):
            self.assertIn(term, entry)
        interview = (SKILL / "references/interview.md").read_text()
        for term in ("追加指定がないという回答だけで委任を推定しない", "依頼者の明示宣言を待つ",
                     "委任を受けて決めたことは、判断した担当者、内容、理由を `decision` に残す"):
            self.assertIn(term, interview)

    def test_decision_preview_guidance(self):
        interview = (SKILL / "references/interview.md").read_text()
        preview = interview.split("## 途中で判断を求めることがある場面")[1].split("## 質問の出し方")[0]
        self.assertIn("対象の題名や内容、判断材料、選択肢ごとに何が変わるか、推奨と理由を一度に示す", preview)
        self.assertIn("記録用のIDが必要な場合は、題名や内容の後に小さく添える", preview)
        for scene, link, material, proceed, alternative in (
                ("影響を受ける可能性がある項目（画面・仕様・テストなど）", "authoring.md#影響候補の判断",
                 "各項目の題名と内容の要約", "提示後は別の変更として引き継ぐ", "見送るなら理由を記録"),
                ("指摘が続いたときに修正を続けるか", "review.md#レビューの継続判断",
                 "直さないと進められない問題と修正案", "修正して再度レビュー", "止めるなら作業を保留して判断を待つ"),
                ("変更の取り下げ", "review.md#提示済みの変更の取り下げ",
                 "直近に提示した変更の要約", "待っていた作業を進められるか確認", "中断したところから再開"),
                ("満たせていない条件や未確認の条件があるまま完了するか", "verification.md#意味的チェックの例外",
                 "条件の番号と内容", "期限付きの例外を記録", "追加確認の後に再判定"),
                ("既存の機能が引き続き動くかを確かめるテストの省略", "verification.md#テストの対応付けと記録",
                 "変更範囲にも実装時に指定したテストにも含まれない", "確認するテストに加える", "判断と理由を変更記録とテスト計画に残す"),
                ("編集してよいファイルの範囲", "implementation.md",
                 "範囲外のファイル", "編集前に新しい範囲を記録", "範囲内で実装案を見直す"),
                ("仕様とコードの対応付けの付け替え", "implementation.md#束縛の移動",
                 "仕様の題名と内容", "編集後に対応と判断を記録", "元の対応付けを保つ"),
                ("元の文書・コードの食い違い", "intake.md",
                 "文書とコードの該当箇所", "対象範囲と理由を記録", "仕様書に起こす作業を止める"),
                ("要件のまとめ方の確認", "intake.md#req候補の粒度確認",
                 "元の文書・コードすべてから拾った要件案", "確認結果を記録して仕様書に起こす", "修正した要件案を再提示")):
            with self.subTest(scene=scene):
                row = next(line for line in preview.splitlines() if line.startswith(f"| [{scene}]({link})"))
                self.assertNotIn("ID", row)
                _, _, evidence, first, second, _ = row.split("|")
                self.assertIn(material, evidence)
                self.assertIn(proceed, first)
                self.assertIn(alternative, second)
        authoring = (SKILL / "references/authoring.md").read_text()
        self.assertIn("影響を受ける可能性がある項目（画面・仕様・テストなど）", authoring)
        self.assertIn("候補ごとに題名と内容の要約を先に示す", authoring)
        self.assertIn("参照経路で到達できる範囲", authoring)
        self.assertIn("データ定義（DATA）と登録簿（通知・エラーなど）", authoring)
        self.assertIn("候補ごとに `status --json` から", authoring)
        self.assertIn("変更との関係、含めると何が変わるか、見送る場合の影響", authoring)
        self.assertIn("候補IDは題名と内容の要約の後に小さく添える", authoring)
        verification = (SKILL / "references/verification.md").read_text()
        for line in ("変更範囲にも実装記録の `tests` にも含まれない下流のTESTは回帰として実行するか、影響を確認して除外理由を記録する。",
                     "変更対象のTESTと実装で指定したTESTは除外できない。",
                     "変更範囲にも実装記録の `tests` にも含まれない下流TESTのうち、回帰の中核を担うTESTを除外する場合は、"
                     "除外する範囲と影響を依頼者または承認者に示して確認し、判断を `test_plan` の除外理由と変更記録の `decision` に残す。"):
            self.assertIn(line, verification.splitlines())

    def test_workflow_overview_guidance(self):
        flow = ("聞き取り → 仕様作成 → 仕様レビュー → 正式承認 → 実装 → テスト（自動・手動） → "
                "実装レビュー・意味的チェック → 収束チェック → 完了")
        entry = (SKILL / "SKILL.md").read_text().split("## 目的")[0]
        self.assertIn(flow, entry)
        self.assertIn("依頼者の主な出番は正式承認と実装後の受入確認", entry)
        self.assertIn("作成過程を見ていない独立したサブエージェント", entry)
        self.assertIn("依頼者を既定の担当にしない", entry)
        self.assertIn("実装レビューと意味的チェックも、実装過程を見ていない独立したサブエージェントが既定の担当", entry)
        self.assertIn("質問・選択肢提示ツールがあればそれを使い", entry)
        self.assertIn("各案で何が変わるかと推奨を示して自由記述も受け付ける", entry)
        self.assertIn("番号付き選択肢", entry)
        interview = (SKILL / "references/interview.md").read_text().split("## プロジェクトの概要")[0]
        self.assertIn(flow.replace("実装レビュー・意味的チェック", "実装レビューと、仕様どおりにできているかの確認")
                      .replace("収束チェック", "仕様と実装のズレが残っていないかの最終確認"),
                      interview)
        for term in ("聞き取りの最初に", "各段階で依頼者に必要な行動", "未決事項は依頼者に判断を求める",
                     "全体の流れの予告は、各段階と依頼者の出番の説明に留める",
                     "承認依頼の文面は、[レビューと承認](review.md) に沿って実際に差分と詳細を提示するときに示す",
                     "承認、修正点の指摘、保留、取り下げ", "確認用の資料を示して", "AIが確認結果と使い方、残っている課題を依頼者に報告",
                     "作成過程を見ていない独立したサブエージェント", "依頼者は既定の担当にしない",
                     "必ず確認するものは手動テストで確かめる",
                     "手動テストの担当、試す操作、期待する結果を事前に示し",
                     "実装過程を見ていない独立したサブエージェントが実装レビューと、仕様どおりにできているかの確認を行い、仕様と実装のズレが残っていないかの最終確認をしてから完了する",
                     "別のセッションやエージェントに実装レビューと、仕様どおりにできているかの確認を依頼",
                     "サブエージェントが仕様レビューを行います",
                     "実際の担当に合わせて予告を差し替える",
                     "実装後はサブエージェントが実装レビューを行い、仕様どおりにできているかを確認します",
                     "各工程で実際に依頼する別のセッションの識別名やエージェント名を示す",
                     "依頼者には日本語の選択肢だけを示し、記録やCLIに必要なコードへの変換はAIが行う",
                     "質問・選択肢提示ツールがあればそれを使う", "各案で何が変わるかと推奨を示し",
                     "自由記述も受け付ける", "本文で番号付き選択肢を示す"):
            self.assertIn(term, interview)

    def test_skill_entry_sections_and_terms(self):
        entry = (SKILL / "SKILL.md").read_text().split("## 入口")[1].split("## 役割")[0]
        headings = [line for line in entry.splitlines() if line.startswith("### ")]
        self.assertEqual(headings, ["### 工程の流れ", "### 始め方", "### 依頼者への案内"])
        self.assertIn("依頼者が提示された仕様を正式承認する", entry)
        self.assertNotIn("提示された依頼を正式承認", entry)

    def test_requester_explanation_guidance(self):
        entry = (SKILL / "SKILL.md").read_text().split("## 入口")[1].split("## 役割")[0]
        for term in ("依頼者への説明では、スキル名や内部の決まり・手順書の文言を根拠として引用しない",
                     "仕様レビュー、実装レビュー、意味的チェックを予告するときは、既定の担当を「サブエージェント」と明示する",
                     "実際の担当に合わせて予告を差し替える",
                     "サブエージェントを使えない環境では、実際に依頼する別のセッションの識別名やエージェント名を示す",
                     "作業を止めるときも、確認や承認を求めるときも", "依頼者にとっての意味が伝わるように",
                     "何を確認してほしいか、回答や承認の後に何が起きるか",
                     "依頼者が理由や仕組みを尋ねた場合は、内部用語を平易な言葉に言い換えて説明してよい"):
            self.assertIn(term, entry)

    def test_requester_report_guidance(self):
        entry = (SKILL / "SKILL.md").read_text()
        self.assertIn("[依頼者への報告](#依頼者への報告)", entry.split("## 役割")[0])
        interview = (SKILL / "references/interview.md").read_text()
        self.assertIn("[依頼者への報告](../SKILL.md#依頼者への報告)", interview)
        report = entry.split("## 依頼者への報告\n")[1].split("\n## ")[0]
        self.assertIn("完了記録が成立し、全体が完了・取り下げで閉じたら、次の定型で冒頭に結論を示す", report)
        self.assertIn("他の変更単位が残る間は定型の完了報告をせず", report)
        self.assertIn("「完了記録」などの内部用語を冒頭に置かず、依頼者にとっての意味", report)
        template = [line for line in report.splitlines() if line.startswith("> ")]
        self.assertEqual(template, [
            "> 完了しました。",
            "> 〈成果物〉です。",
            "> - できることは〈依頼者ができる操作や得られる結果〉です。",
            "> - 成果物は〈ファイルの場所やリンク〉にあります。",
            "> - 使い方は〈実行コマンドや操作手順〉です。",
            "> - 自動テストの結果は〈対象と結果〉です。",
            "> - レビューの結果は〈確認した範囲と結果〉です。",
            "> - 残っている課題は〈課題〉です。",
            "> - 未確認の範囲は〈未確認の内容と理由〉です。",
            "> - 注意点は〈利用時の注意点〉です。",
        ])
        self.assertIn("未実施の検証はその旨と理由を示す", report)
        self.assertIn("完了記録は報告の末尾に添える", report)
        self.assertIn("途中の報告では、冒頭で状態とその理由を具体的に伝える", report)
        for state in ("進行中", "確認待ち", "停止中"):
            self.assertIn(f"- {state}です。\n  ", report)
        self.assertIn("〈停止した理由〉", report)

    def test_review_request_guidance(self):
        review = (SKILL / "references/review.md").read_text()
        for term in ("仕様レビューは担当者が生成物を確認", "必須指摘と判断根拠を記録",
                     "正式承認は仕様レビューの後に", "承認は人間だけが行う",
                     "仕様レビューの既定担当は作成過程を見ていない独立したサブエージェント",
                     "実装レビューの既定担当は実装過程を見ていない独立したサブエージェント",
                     "サブエージェントを使えない環境では、別のセッションやエージェントに依頼",
                     "既定の担当で仕様レビューを予告するときは「サブエージェントが仕様レビューを行います」と伝える",
                     "仕様レビューの担当が決まった後は、予告と修正後の再レビューの案内を実際の担当に合わせて差し替える",
                     "依頼者本人が仕様レビューを引き受けた場合は「仕様レビューをお願いします」と伝え、"
                     "修正後は「修正した仕様をもう一度ご確認ください」と依頼する",
                     "サブエージェントを使えない環境では、実際に依頼する別のセッションの識別名やエージェント名を示す",
                     "依頼者は既定の担当にしない",
                     "依頼者本人に確認をお願いする場合は、確認してほしい内容を具体的に示す", "依頼者は既定の担当ではないが",
                     "誰が担当できるか、読む資料、確認する観点、指摘の返し方、確認後の次の操作を一度に示す",
                     "確認ダイジェストと対象・上流の詳細へのリンク", "想定する操作と結果",
                     "項目の題名や内容と具体的な問題を返してもらい、AIが該当する項目IDを特定",
                     "指摘がない場合も、確認した資料と範囲を平易な言葉で返してもらう",
                     "返信に項目IDは求めない",
                     "> 差分と詳細を確認しました。\n> 問題ありませんでした。",
                     "> 確認ダイジェストと、詳細のうち空文字を送信したときの表示を確認しました。\n"
                     "> 問題ありませんでした。",
                     "「問題ありませんでした」だけの返信など、確認範囲が不明な場合は、"
                     "レビュー結果を記録する前にどの資料をどこまで読んだか依頼者に確かめる",
                     "依頼者がレビューを担当した場合は、依頼者が実際に確認したと答えた範囲だけを記録する",
                     "該当する条件の番号か内容、再現手順、実際の結果を返してもらう",
                     "AIが資料と照合して条件IDを特定",
                     "解消したら `request` で承認依頼を提示",
                     "`reviewer` は独立してレビューを実施した担当者とする"):
            self.assertIn(term, review)
        approval = review.split("## 仕様リビジョンと承認")[1].split("## 提示済みの変更の取り下げ")[0]
        for term in ("承認依頼の提示時に、実装後はサブエージェントが実装レビューと意味的チェックを行うと予告する",
                     "受入確認で見てもらう条件、必要な操作、想定される所要時間",
                     "サブエージェントを使えない環境では、次の案内と返信例の「サブエージェント」を"
                     "実際に依頼する別のセッションの識別名やエージェント名に置き換える"):
            self.assertIn(term, approval)

        self.assertIn("承認を求めるときは、スキル名や内部の決まり・手順書の文言を根拠として引用せず、"
                      "依頼者に確認してほしい仕様の差分と詳細、承認後の流れを示す", approval)

        request = approval.split("次の定型")[1].split("AIが依頼IDを管理")[0]
        self.assertEqual(request.count("ID"), 1)
        self.assertNotIn("依頼IDを指定", (SKILL / "references/interview.md").read_text())
        instructions, template = request.strip().rsplit("\n\n", 1)
        self.assertNotIn(">", instructions)
        self.assertIn("対象や依存先が重なる先行の変更がある場合だけ", instructions)
        self.assertIn("〈先行する変更の要約〉が完了するか取り下げられるまで待ちます。", instructions)
        self.assertIn("待っている間は承認を記録しません。", instructions)
        self.assertIn("最新の差分と詳細への返信であることを確認してから", instructions)
        self.assertNotIn("待ちます", template)
        self.assertIn("〈実装後の案内〉には、依頼者に必要な確認に応じて次の3案から1つだけ選んで差し込む。", instructions)
        for line in ("- 操作をお願いする場合は「実装後はサブエージェントが実装レビューを行い、仕様どおりにできているかを確認します。\n"
                     "  〈条件の番号と内容〉について〈操作〉をお願いします（所要時間の目安は〈時間〉）。」",
                     "  資料で確認する条件もある場合は、同じ案内に次の一文を続ける。",
                     "  「〈条件の番号と内容〉については、〈確認資料〉の〈確認箇所〉で実際に確認した状態も返信してください。」",
                     "  所要時間には両方の確認にかかる時間を含める。",
                     "- 資料の確認だけの場合は「実装後はサブエージェントが実装レビューを行い、仕様どおりにできているかを確認します。\n"
                     "  〈条件の番号と内容〉について、〈確認資料〉の〈確認箇所〉で実際に確認した状態を返信してください（所要時間の目安は〈時間〉）。」",
                     "- 依頼者の確認自体が不要で結果の報告だけの場合は「実装後はサブエージェントが実装レビューを行い、"
                     "仕様どおりにできているかを確認します。\n  AIが確認結果と使い方、残っている課題をご報告します。\n"
                     "  あなたにお願いする操作や返信はありません。」"):
            self.assertIn(line, instructions)
        self.assertEqual([line for line in template.splitlines() if "実装後" in line or "受入確認" in line],
                         ["> 〈実装後の案内〉"])
        self.assertNotIn("〈実際の担当〉", template)
        self.assertNotIn("置き換え", template)
        for line in ("> 〈変更の要約〉について、差分（〈差分へのリンク〉）と詳細（〈詳細へのリンク〉）を読み、"
                     "〈確認してほしい操作や結果〉がご希望どおりかご確認ください。",
                     "> 返信にIDは不要です。",
                     "> - 承認「差分と詳細を確認し、承認します」 → 〈承認後の流れ〉",
                     "> - 修正点「〈項目〉を〈修正内容〉に直してください」 → 今回の範囲内であれば、"
                     "仕様を直し、サブエージェントの再レビュー後に差分と詳細をお見せします。",
                     ">   対象の追加だけなら、承認前は同じ変更単位で追加分と影響先の再レビュー後に差分と詳細をお見せします。",
                     ">   対象を外す、区分を変える、差し替える場合は、今の依頼を取り下げて範囲を変えるか、"
                     "当初の範囲で進めるかをお聞きします。",
                     ">   範囲を変える場合は、外す項目ごとに仕様の変更を残すか、元に戻すかをお聞きします。",
                     ">   ご回答に沿って仕様を整え、新しい範囲で差分と詳細をお見せします。",
                     "> - 保留「保留します。",
                     ">   〈確認したい点〉を教えてください」 → ご質問にお答えし、改めてご判断をお願いします。",
                     "> - 取り下げ「取り下げます（理由は〈理由〉です）」 → 理由を記録して今回の作業を終了します。",
                     ">   この変更を待っていた作業は、進められるかを確認します。"):
            self.assertIn(line, template.splitlines())
        for term in ("AIが依頼IDを管理し、依頼者には返信に依頼IDを含めるよう求めない",
                     "依頼IDは内部記録にだけ保持し、依頼者向けの提示文には載せない",
                     "通常は直近に提示した依頼への返信として扱う",
                     "依頼が複数ある場合、古い提示への返信の可能性がある場合、対象が曖昧な場合に限り、"
                     "提示内容の要約や日時を示してどの提示への返信かを確認する",
                     "確認の際もハッシュ値の入力は求めない",
                     "古い提示への返信だった場合は、最新の差分と詳細を示して改めて判断を求める",
                     "確認範囲が不明な場合は、承認を記録する前に依頼者が差分と詳細の両方を確認したか確かめる",
                     "AIは対象の変更の最新の提示記録から依頼IDを取得し、`approve` と `withdraw` に `--request-id` で渡す",
                     "その完了または取り下げを待ち、工程と依頼IDを再確認してから承認を記録する",
                     "AIは項目の題名や内容から修正対象の項目IDを特定する",
                     "元の依頼を取り下げる判断と理由を記録し、新しい変更単位で仕様レビューと承認依頼を行う"):
            self.assertIn(term, approval)
        for line in ("対象を差し替えるとき、`withdraw` は正本を元に戻さないため、取り下げ直後の正本を基準にすると引き継いだ変更が差分に出ない。",
                     "変更を引き継ぐ場合は、元の編集前の全体版、または元の変更単位の基準版から、差し替え後の全対象について追加対象のIDがなく、更新・削除対象のIDがある保存済みの版を選び、新しい変更単位の `base_revision` に指定する。",
                     "元の基準版が変更単位の版で、別の既存項目を更新・削除対象に加えるためにそのIDが基準版にない場合は、元の編集前の全体版で全対象の区分と引き継ぐ変更を確認する。",
                     "全体版は、編集前の `build --json` が出力した `project_revision` の値で特定し、保存先は `specs/.tora/revisions/<版>.json` である。",
                     "元の基準が `empty` で、差し替え後の対象がすべて追加対象の場合は、`empty` を新しい変更単位の `base_revision` に引き継ぐ。",
                     "適合する保存済みの版がなく、`empty` も引き継げない場合は、提示を止め、対象を分けるか当初の範囲で進めるかを依頼者に相談する。",
                     "提示前に、引き継ぐ変更が差分に含まれていることを確認する。"):
            self.assertIn(line, approval.splitlines())

    def test_acceptance_evidence_guidance(self):
        verification = (SKILL / "references/verification.md").read_text()
        template = verification.split("次の定型の〈 〉内")[1].split("判定者は条件ごと")[0]
        for term in ("〈確認資料へのリンク〉", "所要時間の目安", "1. 〈条件の本文〉",
                     "〈操作手順または資料の確認箇所〉", "期待する結果", "条件ごとに番号か内容",
                     "返信にIDは不要です。", "一致「", "相違「", "未確認「"):
            self.assertIn(term, template)
        for name in ("interview", "review", "verification", "authoring"):
            reference = (SKILL / "references" / f"{name}.md").read_text()
            self.assertNotIn("未リリース", reference)
        overview = verification.split("## テストの対応付けと記録")[0]
        for term in ("| 受入確認 | 依頼者 |", "| 受入判定 | テストの実行者 |", "`record-test --acceptance`",
                     "| 意味的チェック | 判定者 |", "実装者とは別の担当者", "実装過程を見ていない独立したサブエージェント",
                     "依頼者による確認が必要な範囲に絞る", "条件の番号と内容、実行手順、期待する結果、所要時間の目安",
                     "返信は条件の番号か内容で受け、AIが提示した資料と照合して条件IDに対応付ける",
                     "一致「1番は『あい』を入力して送信し、2文字と表示されました」 → サブエージェントが確認できた範囲を証拠に加えて判定",
                     "一致（資料だけで確認）「画面イメージの入力欄の下に"
                     "『最大100文字』と表示されていることを確認しました」 → サブエージェントが確認できた範囲を証拠に加えて判定",
                     "相違「1番は『あい』を入力して送信したところ、1文字と表示されました」 → 再現手順を記録し、修正後に再テストと再判定",
                     "未確認「1番は送信ボタンが表示されず、結果を確認できませんでした」 → 未確認の操作と理由を記録",
                     "依頼者を実行者としてAIが報告に基づく実行結果と受入判定を記録"):
            self.assertIn(term, overview)
        for term in ("実装レビューと意味的チェックの既定担当は、実装過程を見ていない独立したサブエージェント",
                     "機械で照合できるのは担当者名の違いだけ", "別名を使っていても同一人物かどうか",
                     "記録の `evidence` と依頼者への報告の両方に、対象と「自己判定」であることを明記",
                     "別の担当者による確認を依頼する",
                     "生成物が古くても、現在の正本、実装、検証記録を直接照合して完了条件を満たしていれば",
                     "サブエージェントを使えない環境では、別のセッションやエージェントに依頼",
                     "依頼者を既定の担当にしない",
                     "AIは受入確認の資料を準備", "受入条件ごとに仕様、実装箇所、テスト結果（自動・手動）、未確認範囲を対応付ける",
                     "実行手順と期待する結果は原則として必ず添える",
                     "操作を伴わず、提示済みの資料だけで確認できる条件に限り、実行手順を省略できる",
                     "番号か内容を添えて試した操作と観察した結果",
                     "条件ごとに番号と規則の本文を先に示し",
                     "条件ID（提案の場合は変更ID）とTEST IDは資料に小さく併記する",
                     "自動テストの成功と人による個別確認を区別", "意味的チェックの判定根拠は条件ごとに `evidence` に残す",
                     "実際に確認できた範囲だけを記録", "一括した肯定回答を全条件の合格証拠にしない",
                     "対象の条件と未確認の操作に絞って確認し直す",
                     "ご回答をもとにサブエージェントが仕様どおりにできているかを確認し、結果を記録します。",
                     "確認できない点が残った場合は、追加の確認をお願いします。",
                     "検証の証拠がそろったらAIが完了記録を残す",
                     "承認済みの提案本文を条件として示す", "TESTなしと明記",
                     "自動化の対象外または未実施の必須TESTは、手動テストの担当、試す操作、期待する結果、実施結果を示し",
                     "未実施のまま合格として記録しない"):
            self.assertIn(term, verification)

    def test_unresolved_recorded_when_asked_guidance(self):
        root = Path(__file__).resolve().parents[1] / "skills/tora"
        interview = (root / "references/interview.md").read_text()
        for term in ("未決は、依頼者に質問した時点で記録する", "質問と報告だけで終わらせず",
                     "変更単位がまだ無い場合は、先に変更単位を作る",
                     "`question` か `interview` の `unresolved`",
                     "完了済みの変更単位には追記せず、新しい変更単位を作って記録する"):
            self.assertIn(term, interview)
        self.assertIn("未決は質問した時点で変更単位に記録し", (root / "SKILL.md").read_text())
        workflow = (root / "scripts/tora_lib/workflow.py").read_text()
        self.assertIn("追加依頼や未決が出たら新しい変更単位を作り、未決を質問した時点で記録する", workflow)

    def test_init_title_and_domains(self):
        config = self.specs / "tora.yaml"
        self.run_cli("init", "--title", " 文字数表示 ", "--domain", "COUNT=文字数")
        data = self.read(config)
        self.assertEqual(data["title"], "文字数表示")
        self.assertEqual(data["domains"], {"COUNT": "文字数"})
        self.run_cli("init", "--title", "")
        self.assertNotIn("title", self.read(config))
        self.assertEqual(self.read(config)["domains"], {"COUNT": "文字数"})
        error = self.run_cli("init", "--domain", "COUNT2=文字数", expected=2)
        self.assertIn("コード=題名", error["message"])
        error = self.run_cli("init", "--domain", "count=文字数", expected=2)
        self.assertIn("コード=題名", error["message"])

    def test_init_and_updates(self):
        result = self.run_cli("init")
        self.assertEqual(result["phase"], "聞き取り")
        self.assertIn("変更提案", result["next_actions"][0])
        self.assertIn("利用者範囲", result["next_actions"][0])
        self.assertIn("specs/tora.yaml の review_policy", result["next_actions"][0])
        self.assertIn("specs/tora.yaml の purpose", result["next_actions"][0])
        self.assertIn("パックを提案し、合意してから有効化", result["next_actions"][0])
        self.assertEqual(result["versions"]["format_version"], 4)
        self.assertEqual(result["versions"]["cli_version"], "3.6.0")
        for sample in ("sample", "sample-packs", "sample-intake"):
            config = yaml.safe_load(
                (ROOT / "examples" / sample / "specs/tora.yaml").read_text())
            self.assertEqual(config["cli_version"], "3.6.0", sample)
        self.assertIn("examples/*/specs/.tora/",
                      (ROOT / ".gitignore").read_text().splitlines())
        config = self.specs / "tora.yaml"
        original = self.read(config)
        template = self.sources / "_templates/REQ.yaml"
        template.write_text("旧版")
        self.run_cli("init")
        self.assertIn("項目ID", template.read_text())
        for key in ("format_version", "definitions_version", "cli_version"):
            self.write(config, {**original, key: "旧版"})
            for command in ("init", "status", "build"):
                error = self.run_cli(command, expected=2)
                self.assertIn("対応するスキルに戻して", error["message"])
                self.assertIsNone(error["phase"])
        self.write(config, {**original, "cli_version": "3.0.0"})
        self.run_cli("status")
        self.run_cli("init")
        self.assertEqual(self.read(config)["cli_version"], "3.6.0")
        self.write(config, original)
        other = self.root / "updated"
        shutil.copytree(SKILL, other)
        definition = other / "definitions/items.yaml"
        definition.write_text(definition.read_text().replace("発生源", "出典"))
        result = self.run_cli("next", expected=2, cli=other / "scripts/tora.py")
        self.assertIn("definitions_version", result["message"])
        self.assertFalse((self.specs / "spec.html").exists())

    def test_init_migrates_glossary_definition_and_rechecks_approval(self):
        old = self.root / "old"
        shutil.copytree(SKILL, old)
        items = old / "definitions/items.yaml"
        source = items.read_text()
        start = source.index("          verification_method:", source.index("      rules:"))
        source = source[:start] + source[source.index("      exceptions:", start):]
        items.write_text("".join(line for line in source.splitlines(keepends=True)
                                 if "target: {label: 対象ID" not in line))
        definition = old / "definitions/registries.yaml"
        definition.write_text("".join(line for line in definition.read_text().splitlines(keepends=True)
                                      if "deprecated_synonyms:" not in line))
        subprocess.run([sys.executable, "-B", old / "scripts/generate.py"], check=True, capture_output=True)
        self.sample()
        spec = self.sources / "items" / f"{SPEC}.yaml"
        item = self.read(spec)
        for rule in item["rules"]:
            rule.pop("verification_method")
            rule.pop("verification_note", None)
        self.write(spec, item)
        config = self.specs / "tora.yaml"
        current = self.read(config)
        self.write(config, {**current, "definitions_version": "7c68a670276ed278cf69b69562ae6f1c063a16175cc48fbc5f352ac419c47daa"})
        cli = old / "scripts/tora.py"
        state = self.run_cli("init", cli=cli)
        self.append(self.review(state["revision"], state["impact_basis"]))
        shown = self.run_cli("request", "count", cli=cli)["record"]
        approved = self.run_cli("approve", "count", "--request-id", shown["request_id"], "--actor", "依頼者", cli=cli)
        self.assertEqual(approved["phase"], "実装")
        records = self.change.read_bytes()
        glossary = (self.sources / "glossary.yaml").read_bytes()
        self.assertIn("init", self.run_cli("validate", expected=2)["message"])
        self.run_cli("init")
        self.assertEqual(self.read(config), current)
        for path in ("_schemas/glossary.schema.json", "_templates/glossary.yaml"):
            self.assertIn("deprecated_synonyms", (self.sources / path).read_text())
        self.assertEqual(self.change.read_bytes(), records)
        self.assertEqual((self.sources / "glossary.yaml").read_bytes(), glossary)
        state = self.run_cli("status")
        self.assertEqual(state["warnings"], [])
        self.assertNotEqual(state["revision"], approved["revision"])
        self.assertIn("失効", state["stop_reasons"][0])
        self.assertEqual(self.approve(self.request()["record"])["phase"], "実装")

    def test_init_migrates_both_prior_definitions_without_editing_rules(self):
        self.sample()
        config = self.specs / "tora.yaml"
        current = self.read(config)
        spec = self.sources / "items" / f"{SPEC}.yaml"
        item = self.read(spec)
        item["rules"] = [{k: rule[k] for k in ("id", "pattern", "text")} for rule in item["rules"]]
        self.write(spec, item)
        original = spec.read_bytes()
        for previous in ("7c68a670276ed278cf69b69562ae6f1c063a16175cc48fbc5f352ac419c47daa",
                         "68f1d44e84c2e86deea302f28eda41dc653988cd47f7cc449f65ff394f30f80a"):
            with self.subTest(previous=previous):
                self.write(config, {**current, "definitions_version": previous})
                self.assertIn("init", self.run_cli("validate", expected=2)["message"])
                self.run_cli("init")
                self.assertEqual(self.read(config), current)
                self.assertEqual(spec.read_bytes(), original)
                self.assertEqual(self.run_cli("validate")["warnings"], [])
                self.assertIn("verification_method", (self.sources / "_schemas/SPEC.schema.json").read_text())
                self.assertIn("verification_note", (self.sources / "_templates/SPEC.yaml").read_text())

    def test_unverifiable_without_note_warns(self):
        self.sample()
        spec = self.sources / "items" / f"{SPEC}.yaml"
        item = self.read(spec)
        rule = item["rules"][1]
        rule["verification_method"] = "unverifiable"
        for note in (None, "", "　 "):
            with self.subTest(note=note):
                if note is not None:
                    rule["verification_note"] = note
                self.write(spec, item)
                result = self.run_cli("validate")
                self.assertEqual(result["errors"], [])
                self.assertEqual(result["warning_count"], 1)
                warning = result["warnings"][0]
                self.assertEqual((warning["category"], warning["target"]), ("judgment", SPEC))
                self.assertIn("R2", warning["message"])
                self.assertIn("理由と影響", warning["message"])
        rule["verification_note"] = "現地の機器を使えないため表示を確認できない。"
        self.write(spec, item)
        self.assertEqual(self.run_cli("validate")["warnings"], [])

    def test_semantic_verification_methods_and_unverifiable_exception(self):
        self.sample()
        spec = self.sources / "items" / f"{SPEC}.yaml"
        item = self.read(spec)
        item["verification_method"] = "analysis"
        del item["rules"][0]["verification_method"]
        item["rules"][1].update(verification_method="unverifiable", verification_note="実機がなく表示を確認できない。")
        self.write(spec, item)
        revision = self.run_cli("status")["revision"]
        semantic = self.start_verification(revision)
        conditions = self.run_cli("semantic", "count")["material"]["conditions"]
        self.assertEqual(conditions[R1]["verification_method"], "analysis")
        self.assertEqual(conditions[R2], item["rules"][1])
        self.assertEqual(self.read(spec), item)
        self.append({**semantic, "target": R1}, {**semantic, "target": R2, "result": "unknown"})
        self.assertIn(R2, self.run_cli("status")["stop_reasons"][0])
        self.append({**self.exception(revision, R2), "implementation": semantic["implementation"]})
        self.ready()

    def test_init_purpose(self):
        config = self.specs / "tora.yaml"
        self.run_cli("init", "--purpose", "  入力の長さを確認する。　")
        self.assertEqual(self.read(config)["purpose"], "入力の長さを確認する。")
        self.run_cli("init")
        self.assertEqual(self.read(config)["purpose"], "入力の長さを確認する。")
        self.run_cli("init", "--purpose", "図書を予約する。")
        self.assertEqual(self.read(config)["purpose"], "図書を予約する。")
        self.run_cli("init", "--purpose", "")
        self.assertNotIn("purpose", self.read(config))

    def test_init_overview_settings(self):
        config = self.specs / "tora.yaml"
        for key in ("background", "audience", "goal", "out_of_scope"):
            with self.subTest(key=key):
                option = "--" + key.replace("_", "-")
                self.run_cli("init", option, "  図書予約　")
                self.run_cli("init", "--purpose", "予約する。")
                self.assertEqual(self.read(config)[key], "図書予約")
                for empty in ("", "　 "):
                    self.run_cli("init", option, "変更")
                    self.assertEqual(self.read(config)[key], "変更")
                    self.run_cli("init", option, empty)
                    self.assertNotIn(key, self.read(config))
                original = self.read(config)
                for value in (None, 42, False, [], {}):
                    self.write(config, {**original, key: value})
                    error = self.run_cli("validate", expected=2)
                    self.assertIn(f"specs/tora.yaml の {key} は文字列", error["message"])
                self.write(config, original)

    def test_overview_revision_and_approval(self):
        original = self.sample()
        shown = self.request()["record"]
        self.approve(shown)
        config = self.specs / "tora.yaml"
        settings = self.read(config)
        keys = ("background", "audience", "goal", "out_of_scope")
        revisions = ("revision", "project_revision")
        for empty in ("", "　"):
            self.write(config, {**settings, **dict.fromkeys(keys, empty)})
            state = self.run_cli("status")
            for key in revisions:
                self.assertEqual(state[key], original[key])
            self.assertEqual(state["phase"], "実装")
        for key in keys:
            with self.subTest(key=key):
                self.write(config, {**settings, key: "初稿"})
                first = self.run_cli("status")
                self.write(config, {**settings, key: "改稿"})
                second = self.run_cli("status")
                for revision in revisions:
                    if key == "background":
                        self.assertEqual(first[revision], original[revision])
                        self.assertEqual(second[revision], original[revision])
                    else:
                        self.assertNotEqual(first[revision], original[revision])
                        self.assertNotEqual(second[revision], first[revision])
                self.assertEqual(second["phase"], "実装" if key == "background" else "作成")
        self.write(config, settings)
        self.assertEqual(self.run_cli("status")["phase"], "実装")

    def test_overview_setting_changes(self):
        self.sample()
        self.run_cli("init", "--purpose", "", "--title", "")
        config = self.specs / "tora.yaml"
        self.write(config, {**self.read(config), "domains": {}})
        self.run_cli("init", "--background", "経緯", "--audience", "利用者",
                     "--goal", "達成条件", "--out-of-scope", "対象外の機能")
        delta = self.request()["delta"]
        self.assertEqual(delta["setting_changes"], [
            {"label": "対象利用者", "before": None, "after": "利用者"},
            {"label": "ゴール", "before": None, "after": "達成条件"},
            {"label": "やらないこと", "before": None, "after": "対象外の機能"},
        ])

    def test_purpose_requires_string(self):
        self.run_cli("init")
        config = self.specs / "tora.yaml"
        for value in (None, 1, False, [], {}):
            with self.subTest(value=value):
                self.write(config, {**self.read(config), "purpose": value})
                error = self.run_cli("validate", expected=2)
                self.assertIn("specs/tora.yaml の purpose は文字列", error["message"])

    def test_purpose_revision_and_approval(self):
        self.sample()
        original = self.run_cli("init", "--purpose", "")
        project = Project(self.root)
        project.configure()
        project.load()
        load_changes(project)
        for change in (None, project.changes["count"]):
            self.assertNotIn("purpose", snapshot(project, change))
        config = self.specs / "tora.yaml"
        for value in ("", " \t\n　"):
            self.write(config, {**self.read(config), "purpose": value})
            state = self.run_cli("status")
            for key in ("revision", "project_revision"):
                self.assertEqual(state[key], original[key])

        previous = original
        for purpose in ("入力の長さを確認する。", "文字数を確認する。", ""):
            shown = self.request()["record"]
            self.assertEqual(self.approve(shown)["phase"], "実装")
            self.run_cli("init", "--purpose", purpose)
            state = self.run_cli("status")
            for key in ("revision", "project_revision"):
                self.assertNotEqual(state[key], previous[key])
            self.assertEqual(state["phase"], "作成")
            self.assertIn("失効", state["stop_reasons"][0])
            previous = state
        for key in ("revision", "project_revision"):
            self.assertEqual(state[key], original[key])

    def test_purpose_restores_presentation_and_approval(self):
        self.sample()
        self.run_cli("init", "--purpose", "")
        shown = self.request()["record"]
        self.run_cli("init", "--purpose", "A*B*C を計算する。")
        self.approve(shown, expected=1)
        self.run_cli("init", "--purpose", "")
        self.assertEqual(self.approve(shown)["phase"], "実装")

        self.run_cli("init", "--purpose", "A*B*C を計算する。")
        self.assertEqual(self.run_cli("status")["phase"], "作成")
        self.run_cli("init", "--purpose", "")
        self.assertEqual(self.run_cli("status")["phase"], "実装")

    def test_request_markdown_escapes_project_purpose(self):
        self.sample()
        self.run_cli("init", "--purpose", "A*B*C を計算する。")
        shown = self.request()["record"]
        markdown = (self.root / shown["detail"][0]["path"]).read_text()
        self.assertIn(r"目的: A\*B\*C を計算する。", markdown)
        self.assertIn(r"| 目的 | A\*B\*C を計算する。 |", markdown)

    def test_control_characters_in_yaml_values_and_keys(self):
        self.sample()
        cases = [
            (self.req, "description", r'description: "本文\0"'),
            (self.req, "title", r'title: "題名\x1b"'),
            (self.sources / "glossary.yaml", "terms.0.definition", r'terms: [{term: 文字数, definition: "\x7f"}]'),
            (self.sources / "params.yaml", "parameters.0.value.例.0", r'parameters: [{value: {例: ["\u0085"]}}]'),
            (self.sources / "params.yaml", "parameters.0.value", r'parameters: [{value: {"例\u009f": 1}}]'),
            (self.change, "records.0.agreed.0", r'records: [{agreed: ["\f"]}]'),
            (self.change, "proposal", r'proposal: "提案\r"'),
            (self.req, "位置", 'description: "本文\x01"'),
        ]
        for path, location, source in cases:
            with self.subTest(location=location, source=source):
                original = path.read_bytes()
                path.write_text(source, encoding="utf-8")
                result = self.run_cli("validate", expected=1)
                message = result["errors"][0]["message"]
                self.assertIn(path.name, message)
                self.assertIn(location, message)
                self.assertIn("制御文字", message)
                self.assertIn("単引用符", message)
                self.assertIn("二重引用符", message)
                self.assertIn("U+", message)
                self.run_cli("build", expected=1)
                self.assertFalse((self.specs / "spec.html").exists())
                path.write_bytes(original)

    def test_literal_control_notation_in_build_and_request(self):
        self.sample()
        self.write(self.req, {**self.read(self.req), "description": "1行目\n2行目\t文字列"})
        with self.req.open("a", encoding="utf-8") as stream:
            stream.write(r"""tags: ['\u0000', "\\u001B"]""" + "\n")
        self.run_cli("validate")
        request = self.request()
        files = request["files"] + [ref["path"] for ref in request["record"]["detail"]]
        for path in files:
            content = (self.root / path).read_bytes().decode()
            self.assertNotRegex(content, r"[\x00-\x08\x0b-\x1f\x7f-\x9f]", path)
        for path in (f"specs/markdown/items/{REQ}.md", "specs/spec.html",
                     *(ref["path"] for ref in request["record"]["detail"])):
            content = (self.root / path).read_text()
            self.assertIn(r"\u0000", content)
            self.assertIn(r"\u001B", content)

    def test_spec_output_required_guidance(self):
        self.sample()
        path = self.sources / "items" / f"{SPEC}.yaml"
        item = self.read(path)
        item["inputs"] = [{"name": "入力", "type": "文字列", "required": True}]
        item["outputs"] = [{"name": "文字数", "type": "整数"},
                           {"name": "結果", "type": "文字列", "required": False}]
        self.write(path, item)
        output = self.run_cli("validate", expected=1, human=True)
        for text in (SPEC, "outputs.1", "required", "削除", "name", "type"):
            self.assertIn(text, output)
        self.assertNotIn("Additional properties", output)
        del item["outputs"][1]["required"]
        self.write(path, item)
        self.run_cli("validate")
        self.assertIn("required は省いて", (self.sources / "_templates/SPEC.yaml").read_text())
        self.assertIn("required は省いて", (SKILL / "references/core.md").read_text())

    def test_sample_build(self):
        result = self.sample()
        self.assertEqual(result["phase"], "レビュー")
        self.assertEqual(self.run_cli("validate")["errors"], [])
        for command in ("status", "next"):
            data = self.run_cli(command)
            if command == "status":
                self.assertEqual(data["revision"], result["revision"])
            else:
                self.assertNotIn("revision", data)
            for path in data["references"]:
                self.assertTrue((SKILL / path).is_file())
            self.assertIn("レビュー", self.run_cli(command, human=True))
        build = self.run_cli("build")
        for path in build["files"]:
            content = (self.root / path).read_text()
            self.assertNotIn(result["project_revision"], content)
        index = (self.specs / "spec.md").read_text()
        for term in ("トレーサビリティ", "繋がり図", "確認ダイジェスト"):
            self.assertIn(term, index)
        items = self.specs / "markdown/items"
        self.assertIn("見送り理由", (items / "DEC-COUNT-001.md").read_text())
        for term in ("上流", "下流"):
            self.assertIn(term, (items / f"{SPEC}.md").read_text())
        self.assertNotIn(result["revision"], (self.specs / "markdown/_project/changes.md").read_text())
        html = (self.specs / "spec.html").read_text()
        self.assertIn('lang="ja"', html)
        self.assertIn('type="search"', html)
        self.assertNotIn("<script src", html)

    def test_build_human_summary_and_errors(self):
        self.sample()
        build = self.run_cli("build")
        output = self.run_cli("build", human=True)
        self.assertIn(f"生成成功 生成物 current エラー0件 警告0件 生成ファイル{len(build['files'])}件", output)
        self.assertIn("工程　count　レビュー", output)
        self.assertIn(build["changes"][0]["stop_reasons"][0], output)
        for detail in ("仕様リビジョン", "レビュー範囲", "次の行動", "受入条件", *build["files"]):
            self.assertNotIn(detail, output)
        self.write(self.req, {**self.read(self.req), "uses_terms": ["未登録"]})
        failure = self.run_cli("build", expected=1)
        output = self.run_cli("build", expected=1, human=True)
        self.assertIn("生成失敗 生成物 stale エラー1件", output)
        self.assertIn(failure["errors"][0]["message"], output)
        self.assertNotIn("次の行動", output)

    def test_generated_output_details(self):
        self.sample()
        req = self.read(self.req)
        self.write(self.req, {**req, "open_questions": ["上限はいつ決めるか"]})
        self.append(
            {"type": "decision", "topic": "表示の単位", "outcome": "delegated",
             "actor": "依頼者", "reason": "表示だけ委任"},
            {"type": "decision", "topic": "後で決めること", "outcome": "resolved",
             "actor": "依頼者", "reason": "確定"},
            {"type": "decision", "topic": "後で決めること", "outcome": "deferred",
             "actor": "依頼者", "reason": "今回の対象外"})
        build = self.run_cli("build")
        for path in ("specs/spec.md", "specs/spec.html",
                     f"specs/markdown/items/{REQ}.md",
                     "specs/markdown/_project/project.md",
                     "specs/markdown/_project/digest.md",
                     "specs/markdown/_project/open-questions.md",
                     "specs/markdown/_project/changes.md",
                     "specs/markdown/changes/change-count.md",
                     "specs/markdown/_project/matrix.md",
                     "specs/markdown/_project/registry-params.md"):
            self.assertIn(path, build["files"])
        index = (self.specs / "spec.md").read_text()
        self.assertLess(index.index("## まず読むページ"), index.index("決まっていないこと（1件）"))
        self.assertLess(index.index("決まっていないこと（1件）"), index.index("## 仕様項目"))
        self.assertIn("| 項目 | 概要 |", index)
        digest = (self.specs / "markdown/_project/digest.md").read_text()
        order = [digest.index(title) for title in
                 ("## 承認待ちの変更", "## 決まっていないこと", "## 承認後の再確認項目",
                  "<summary>決まったこと", "<summary>おまかせで決めたこと",
                  "<summary>承認対象と影響範囲", "## 承認するとどうなるか")]
        self.assertEqual(order, sorted(order))
        self.assertEqual(digest.count("Unicodeコードポイントを数える。"), 1)
        self.assertIn("表示の単位", digest)
        self.assertNotIn("後で決めること", digest)
        item = (self.specs / f"markdown/items/{REQ}.md").read_text()
        self.assertIn("registry-glossary.md#文字数", item)
        self.assertIn("空文字の結果", item)
        self.assertIn("registry-params.md#空文字の結果", item)
        matrix = (self.specs / "markdown/_project/matrix.md").read_text()
        self.assertIn("未承認のみ", matrix)
        html = (self.specs / "spec.html").read_text()
        for term in ('id="q"', 'id="status"', "カード", "リスト",
                     "localStorage", "line-clamp:2", "<mark>",
                     "@media screen and (max-width:760px)", "table-compare",
                     "拡大して見る", "ページ内目次"):
            self.assertIn(term, html)
        # 消えた生成ページだけを取り除き、手書きファイルは残す
        stale = self.specs / "markdown/items/REQ-OLD-001.md"
        stale.write_text("<!-- TORA build -->\n# 旧項目\n")
        hand = self.specs / "markdown/items/hand.md"
        hand.write_text("# 手書き\n")
        self.run_cli("build")
        self.assertEqual((self.specs / f"markdown/items/{REQ}.md").read_text(), item)
        self.assertFalse(stale.exists())
        self.assertEqual(hand.read_text(), "# 手書き\n")

    def test_build_rejects_symlinked_output(self):
        self.sample()
        outside = self.root / "outside"
        outside.mkdir()
        (self.specs / "markdown").symlink_to(outside, target_is_directory=True)
        result = self.run_cli("build", expected=2)
        self.assertIn("シンボリックリンク", result["message"])
        self.assertEqual(list(outside.iterdir()), [])

    def test_graph(self):
        self.sample()
        result = self.run_cli("impact", "glossary:文字数")
        self.assertEqual([row["kind"] for row in result["downstream"]], ["直接", "間接", "間接"])
        self.assertEqual(result["downstream"][-1]["path"], ["glossary:文字数", REQ, SPEC, TEST])
        context = self.run_cli("context", SPEC)
        self.assertEqual(len(context["items"]), 7)
        self.assertEqual(len(context["relations"]), 6)
        self.assertEqual(context["downstream"][0]["id"], TEST)
        self.assertIn("params:空文字の結果", context["items"])
        self.assertEqual(context["proposals"][0]["id"], "count")
        self.assertIn("間接", self.run_cli("impact", REQ, human=True))
        self.run_cli("impact", "missing", expected=2)

    def test_validate_summary_and_stop_reasons(self):
        failed = self.run_cli("validate", expected=2)
        human = self.run_cli("validate", expected=2, human=True)
        self.assertIn("検証不合格 エラー0件 警告0件", human)
        self.assertIn(failed["message"], human)
        self.sample()
        self.assertIn("検証合格 エラー0件 警告0件", self.run_cli("validate", human=True))
        self.write(self.req, {**self.read(self.req), "open_questions": ["上限はいつ決めるか"]})
        result = self.run_cli("validate")
        human = self.run_cli("validate", human=True)
        self.assertIn("検証合格 エラー0件 警告1件", human)
        self.assertIn(result["warnings"][0]["message"], human)
        self.assertIn("工程　count　聞き取り", human)
        for reason in result["changes"][0]["stop_reasons"]:
            self.assertIn(reason, human)
        for detail in ("仕様リビジョン", "レビュー範囲", "受入条件", "次の行動", "人の判断"):
            self.assertNotIn(detail, human)
        self.write(self.req, {**self.read(self.req), "uses_terms": ["未登録"]})
        self.assertIn("検証不合格 エラー1件 警告1件", self.run_cli("validate", expected=1, human=True))

    def test_validate_limits_human_stop_reasons_only(self):
        self.sample()
        self.append(*({"type": "recheck", "topic": f"確認{i}"} for i in range(23)))
        result = self.run_cli("validate")
        reasons = result["changes"][0]["stop_reasons"]
        self.assertEqual(len(reasons), 23)
        self.assertEqual(result["stop_reasons"], reasons)
        output = self.run_cli("validate", human=True)
        self.assertTrue(output.startswith("検証合格"))
        self.assertIn("停止理由 23件", output)
        self.assertIn("next または status", output)
        for reason in reasons[:3]:
            self.assertIn(reason, output)
        for reason in reasons[3:]:
            self.assertNotIn(reason, output)
        for command in ("next", "status"):
            self.assertEqual(self.run_cli(command)["changes"][0]["stop_reasons"], reasons)

    def test_errors_and_warnings(self):
        self.sample()
        item = self.read(self.req)
        self.write(self.req, {**item, "open_questions": ["上限はいつ決めるか"]})
        data = self.run_cli("validate")
        self.assertEqual(data["warnings"][0]["category"], "judgment")
        self.assertEqual(data["phase"], "聞き取り")
        self.assertTrue(self.run_cli("status")["human_decisions"])
        self.write(self.req, {**item, "uses_terms": ["未登録"]})
        self.assertEqual(self.run_cli("validate", expected=1)["errors"][0]["category"], "reference")
        self.write(self.req, {**item, "priority": "unknown"})
        self.assertEqual(self.run_cli("build", expected=1)["errors"][0]["category"], "structure")
        self.assertFalse((self.specs / "spec.html").exists())
        self.write(self.req, item)
        self.append({"type": "approval", "actor": "依頼者"})
        self.assertEqual(self.run_cli("validate", expected=1)["errors"][0]["category"], "approval")

    def test_revision_scope_and_normalization(self):
        self.sample()
        change = self.read(self.change)
        change["targets"]["add"] = [REQ]
        self.write(self.change, change)
        original = self.run_cli("status")
        self.assertEqual(original["impact_candidates"], [SPEC, TEST])
        req = self.read(self.req)
        self.write(self.req, req)
        with self.req.open("a") as stream:
            stream.write("# コメント\n")
        self.append({"type": "impact", "actor": "依頼者", "action": "defer", "target": SPEC,
                     "revision": original["revision"], "basis": original["impact_basis"][SPEC],
                     "reason": "変更なし"})
        self.assertEqual(self.run_cli("status")["revision"], original["revision"])
        params = self.sources / "params.yaml"
        data = self.read(params)
        data["parameters"].append({"name": "別の値", "value": 3})
        self.write(params, data)
        result = self.run_cli("build")
        self.assertEqual(result["revision"], original["revision"])
        self.assertNotEqual(result["project_revision"], original["project_revision"])
        self.write(self.req, {**req, "upstream": req["upstream"][::-1]})
        self.assertNotEqual(self.run_cli("status")["revision"], original["revision"])
        self.write(self.req, req)
        data["parameters"][0]["value"] = 1
        self.write(params, data)
        self.assertNotEqual(self.run_cli("status")["revision"], original["revision"])

    def test_canonical_term_takes_priority_over_deprecated_synonym(self):
        self.sample()
        glossary = self.sources / "glossary.yaml"
        terms = [
            self.read(glossary)["terms"][0],
            {"term": "入力長", "definition": "入力の長さ。", "deprecated_synonyms": ["文字数"]},
        ]
        self.write(self.req, {**self.read(self.req), "description": "文字数を表示する。"})
        for rows in (terms, terms[::-1]):
            with self.subTest(first=rows[0]["term"]):
                self.write(glossary, {"terms": rows})
                result = self.run_cli("validate")
                self.assertEqual(result["errors"], [])
                self.assertEqual(result["warnings"], [])

    def test_alias_and_deprecated_synonym_overlap_warns_once_per_term(self):
        self.sample()
        glossary = self.sources / "glossary.yaml"
        self.write(glossary, {"terms": [{
            **self.read(glossary)["terms"][0],
            "aliases": ["字数"], "deprecated_synonyms": ["字数", "字数"],
        }]})
        self.write(self.req, {**self.read(self.req), "description": "字数を表示する。"})
        result = self.run_cli("validate")
        self.assertEqual(result["errors"], [])
        self.assertEqual(len(result["warnings"]), 1)
        warning = result["warnings"][0]
        self.assertEqual((warning["category"], warning["target"]), ("judgment", "glossary"))
        self.assertIn("用語「文字数」の「字数」が別名と非推奨同義語の両方にあります", warning["message"])

    def test_alias_and_deprecated_synonym_overlap_across_terms(self):
        self.sample()
        glossary = self.sources / "glossary.yaml"
        terms = [
            {**self.read(glossary)["terms"][0], "aliases": ["字数"]},
            {"term": "入力長", "definition": "入力の長さ。", "deprecated_synonyms": ["字数", "字数"]},
        ]
        self.write(self.req, {**self.read(self.req), "description": "字数を表示する。"})
        for rows in (terms, terms[::-1]):
            with self.subTest(first=rows[0]["term"]):
                self.write(glossary, {"terms": rows})
                result = self.run_cli("validate")
                self.assertEqual(result["errors"], [])
                warning, = result["warnings"]
                self.assertEqual((warning["category"], warning["target"]), ("judgment", "glossary"))
                self.assertIn("「字数」が用語「文字数」の別名と用語「入力長」の非推奨同義語", warning["message"])
                self.assertIn("置き換え先を確認してください", warning["message"])

    def test_deprecated_synonym_conflicts_across_terms(self):
        self.sample()
        glossary = self.sources / "glossary.yaml"
        terms = [
            {**self.read(glossary)["terms"][0], "deprecated_synonyms": ["字数"]},
            {"term": "入力長", "definition": "入力の長さ。", "deprecated_synonyms": ["字数", "字数"]},
        ]
        self.write(self.req, {**self.read(self.req), "description": "字数を表示する。"})
        for rows in (terms, terms[::-1]):
            with self.subTest(first=rows[0]["term"]):
                self.write(glossary, {"terms": rows})
                result = self.run_cli("validate")
                self.assertEqual(result["errors"], [])
                warning, body = result["warnings"]
                self.assertEqual((warning["category"], warning["target"]), ("judgment", "glossary"))
                for word in ("字数", "文字数", "入力長", "置き換え先を確認してください"):
                    self.assertIn(word, warning["message"])
                self.assertEqual(body["target"], REQ)
                self.assertIn(f"「{rows[-1]['term']}」を使ってください", body["message"])

    def test_shared_deprecated_synonym_registered_as_alias_warns_only_in_glossary(self):
        self.sample()
        glossary = self.sources / "glossary.yaml"
        self.write(glossary, {"terms": [
            {**self.read(glossary)["terms"][0], "aliases": ["字数"]},
            {"term": "入力長", "definition": "入力の長さ。", "deprecated_synonyms": ["字数"]},
            {"term": "表示幅", "definition": "表示に使う幅。", "deprecated_synonyms": ["字数"]},
        ]})
        self.write(self.req, {**self.read(self.req), "description": "字数を表示する。"})
        result = self.run_cli("validate")
        self.assertEqual(result["errors"], [])
        warnings = result["warnings"]
        self.assertEqual(len(warnings), 3)
        for warning in warnings:
            self.assertEqual((warning["category"], warning["target"]), ("judgment", "glossary"))
        messages = [warning["message"] for warning in warnings]
        for term in ("入力長", "表示幅"):
            overlap = f"「字数」が用語「文字数」の別名と用語「{term}」の非推奨同義語"
            self.assertTrue(any(overlap in message for message in messages))
        conflict = "非推奨同義語「字数」が用語「入力長」と用語「表示幅」の両方にあります"
        self.assertTrue(any(conflict in message for message in messages))

    def test_distinct_aliases_and_deprecated_synonyms_across_terms(self):
        self.sample()
        glossary = self.sources / "glossary.yaml"
        self.write(glossary, {"terms": [
            {**self.read(glossary)["terms"][0], "aliases": ["字数"], "deprecated_synonyms": ["文字量"]},
            {"term": "入力長", "definition": "入力の長さ。", "deprecated_synonyms": ["入力サイズ"]},
        ]})
        result = self.run_cli("validate")
        self.assertEqual(result["errors"], [])
        self.assertEqual(result["warnings"], [])

    def test_term_warnings_allow_approval(self):
        self.sample()
        glossary = self.sources / "glossary.yaml"
        self.write(glossary, {"terms": [{
            **self.read(glossary)["terms"][0],
            "aliases": ["字数"], "deprecated_synonyms": ["文字量"],
        }]})
        self.write(self.req, {**self.read(self.req), "description": "字数と文字量を表示する。文字量を確認する。",
                              "constraints": ["SQLを使う。"]})
        config = self.specs / "tora.yaml"
        self.write(config, {**self.read(config), "forbidden_terms": {"REQ": ["SQL"], "SPEC": ["予約"]}})
        result = self.run_cli("validate")
        self.assertEqual(result["errors"], [])
        self.assertEqual(len(result["warnings"]), 2)
        for warning in result["warnings"]:
            self.assertEqual((warning["category"], warning["target"]), ("judgment", REQ))
        messages = [w["message"] for w in result["warnings"]]
        self.assertTrue(any("description" in m and "非推奨同義語「文字量」" in m and "文字数" in m
                            for m in messages))
        self.assertTrue(any("constraints[0]" in m and "禁止語「SQL」" in m for m in messages))
        shown = self.request()["record"]
        self.assertTrue(self.approve(shown)["can_implement"])

    def test_term_scan_excludes_quotes_code_and_external_references(self):
        self.sample()
        config = self.specs / "tora.yaml"
        self.write(config, {**self.read(config), "forbidden_terms": {"REQ": ["SQL", "取り除く"], "POL": ["SQL"]}})
        glossary = self.sources / "glossary.yaml"
        self.write(glossary, {"terms": [{**self.read(glossary)["terms"][0],
                                        "deprecated_synonyms": ["旧称"], "aliases": ["字数"]}]})
        policy = self.sources / "items/POL-COUNT-001.yaml"
        self.write(policy, {**self.read(policy), "reference": "SQLと旧称の仕様書"})
        text = ("字数を表示する。SQLiteを扱う。\n"
                "「旧称とSQL」『旧称とSQL』\n> 旧称とSQL\n"
                "`旧称とSQL` と ``旧称とSQL``\n"
                "```sql\nSQLと旧称\n```\n~~~\n旧称とSQL\n~~~\n"
                "[旧称とSQL](https://example.org/SQL) と https://example.org/旧称\n"
                "[資料](https://example.org/spec_(v1)/SQL.pdf)")
        self.write(self.req, {**self.read(self.req), "description": text})
        self.assertEqual(self.run_cli("validate")["warnings"], [])
        self.write(self.req, {**self.read(self.req), "description": text + "旧称とSQLクエリを使う。"})
        warnings = self.run_cli("validate")["warnings"]
        self.assertEqual(len(warnings), 2)
        self.assertTrue(any("禁止語「SQL」" in warning["message"] for warning in warnings))

    def test_term_scan_excludes_test_code_ref(self):
        self.sample()
        config = self.specs / "tora.yaml"
        self.write(config, {**self.read(config), "forbidden_terms": {"TEST": ["SQL"]}})
        test = self.sources / f"items/{TEST}.yaml"
        item = {**self.read(test), "automation": "automated", "code_ref": "tests/SQL/test_count.py"}
        self.write(test, item)
        self.assertEqual(self.run_cli("validate")["warnings"], [])
        self.write(test, {**item, "description": "SQLを実行する。"})
        warnings = self.run_cli("validate")["warnings"]
        self.assertEqual(len(warnings), 1)
        self.assertIn("description に TEST の禁止語「SQL」", warnings[0]["message"])

    def test_term_scan_excludes_endpoint_and_deployment_artifact(self):
        copy_sample(ROOT / "examples/sample-packs/specs", self.specs)
        self.run_cli("init")
        config = self.specs / "tora.yaml"
        self.write(config, {**self.read(config), "forbidden_terms": {"IF": ["SQL"], "DEP": ["SQL"]}})
        interface = self.sources / "items/IF-BOOK-001.yaml"
        self.write(interface, {**self.read(interface), "endpoint": "/SQL/messages"})
        deployment = self.sources / "items/DEP-BOOK-001.yaml"
        item = self.read(deployment)
        item["components"][0]["artifact"] = "SQL/notify.py"
        self.write(deployment, item)
        self.assertEqual(self.run_cli("validate")["warnings"], [])
        item["components"][0]["name"] = "SQLの通知ジョブ"
        self.write(deployment, item)
        warnings = self.run_cli("validate")["warnings"]
        self.assertEqual(len(warnings), 1)
        self.assertIn("components[0].name に DEP の禁止語「SQL」", warnings[0]["message"])

    def test_term_scan_limits_multiline_inline_code_to_one_paragraph(self):
        self.sample()
        config = self.specs / "tora.yaml"
        self.write(config, {**self.read(config), "forbidden_terms": {"REQ": ["SELECT", "SQL"]}})
        for description, expected in (
            ("例は `SELECT id\nFROM books` です。", []),
            ("例は ``SELECT id\nFROM `books```\nWHERE id = 1`` です。SQLを使う。", ["SQL"]),
            ("例は `SELECT id\n\nFROM books` です。", ["SELECT"]),
            ("例は `SELECT id\n \t\nFROM books` です。", ["SELECT"]),
            ("例は `SELECT id\nFROM books`` です。SQLを使う。", ["SELECT", "SQL"]),
        ):
            with self.subTest(description=description):
                self.write(self.req, {**self.read(self.req), "description": description})
                warnings = self.run_cli("validate")["warnings"]
                self.assertEqual(len(warnings), len(expected))
                for warning, word in zip(warnings, expected):
                    self.assertIn(f"description に REQ の禁止語「{word}」", warning["message"])

    def test_term_scan_resumes_after_nested_quotes(self):
        self.sample()
        glossary = self.sources / "glossary.yaml"
        self.write(glossary, {"terms": [{**self.read(glossary)["terms"][0], "deprecated_synonyms": ["字数"]}]})
        config = self.specs / "tora.yaml"
        self.write(config, {**self.read(config), "forbidden_terms": {"REQ": ["SQL"]}})
        for quote in ("「利用者が「確認」を押すと字数を表示する」", "『操作は『確認』の後に字数を表示する』"):
            with self.subTest(quote=quote):
                self.write(self.req, {**self.read(self.req), "description": quote + "と原典に記載されている。"})
                self.assertEqual(self.run_cli("validate")["warnings"], [])
                self.write(self.req, {**self.read(self.req), "description": quote + "SQLを使う。"})
                warnings = self.run_cli("validate")["warnings"]
                self.assertEqual(len(warnings), 1)
                self.assertIn("description に REQ の禁止語「SQL」", warnings[0]["message"])

    def test_term_scan_resumes_after_bare_url_and_longer_closing_fence(self):
        self.sample()
        config = self.specs / "tora.yaml"
        self.write(config, {**self.read(config), "forbidden_terms": {"REQ": ["API", "SQL"]}})
        self.write(self.req, {
            **self.read(self.req),
            "description": "詳細はhttps://example.org/API/guideを参照してSQLを使う。",
            "constraints": ["```sql\nSELECT SQL\n````\nAPIを使う。"],
        })
        warnings = self.run_cli("validate")["warnings"]
        self.assertEqual(len(warnings), 2)
        messages = [warning["message"] for warning in warnings]
        self.assertTrue(any("description" in m and "禁止語「SQL」" in m for m in messages))
        self.assertTrue(any("constraints[0]" in m and "禁止語「API」" in m for m in messages))

    def test_term_scan_excludes_forbidden_terms_in_urls(self):
        self.sample()
        config = self.specs / "tora.yaml"
        self.write(config, {**self.read(config), "forbidden_terms": {"REQ": ["手順", "確認", "API", "SQL"]}})
        for description in PROTECTED_URL_CASES:
            with self.subTest(description=description):
                self.write(self.req, {**self.read(self.req), "description": description, "rationale": "文字数を把握するため。"})
                self.assertEqual(self.run_cli("validate")["warnings"], [])

    def test_term_scan_resumes_when_prose_follows_url_without_space(self):
        self.sample()
        config = self.specs / "tora.yaml"
        self.write(config, {**self.read(config), "forbidden_terms": {"REQ": ["API", "SQL"]}})
        for description in ("詳細はhttps://example.org/API/を参照してSQLを使う。",
                            "詳細はhttps://example.org/API/の手順に従ってSQLを使う。",
                            "https://example.org/guide?q=旧称を参照してSQLを使う。",
                            "https://example.org/guide#予約を確認する\nSQLを使う。"):
            with self.subTest(description=description):
                self.write(self.req, {**self.read(self.req), "description": description})
                warnings = self.run_cli("validate")["warnings"]
                self.assertEqual(len(warnings), 1)
                self.assertIn("description に REQ の禁止語「SQL」", warnings[0]["message"])

    def test_term_scan_resumes_at_particle_before_japanese_terms(self):
        self.sample()
        config = self.specs / "tora.yaml"
        self.write(config, {**self.read(config), "forbidden_terms": {"REQ": ["API", "テーブル名"]}})
        glossary = self.sources / "glossary.yaml"
        self.write(glossary, {"terms": [{**self.read(glossary)["terms"][0], "deprecated_synonyms": ["旧称"]}]})
        for description, expected in (
            ("詳細はhttps://example.org/API/guideを参照してテーブル名を決める。", "禁止語「テーブル名」"),
            ("https://example.org/guideを参照して旧称を使う。", "非推奨同義語「旧称」"),
        ):
            with self.subTest(description=description):
                self.write(self.req, {**self.read(self.req), "description": description})
                warnings = self.run_cli("validate")["warnings"]
                self.assertEqual(len(warnings), 1)
                self.assertIn(expected, warnings[0]["message"])

    def test_term_scan_excludes_deprecated_synonyms_in_url_query_and_fragment(self):
        self.sample()
        glossary = self.sources / "glossary.yaml"
        self.write(glossary, {"terms": [{**self.read(glossary)["terms"][0], "deprecated_synonyms": ["旧称"]}]})
        for description in ("https://example.org/guide?q=旧称 を参照する。",
                            "https://example.org/guide#旧称 を参照する。",
                            "https://example.org/search?q=book-旧称 を参照する。",
                            "https://example.org/search?q=book-旧称&page=1 を参照する。",
                            "https://example.org/guide#section-旧称 を参照する。",
                            "https://example.org/guide#section-旧称-1 を参照する。",
                            "https://example.org/guide#section-旧称、次の資料も参照する。"):
            with self.subTest(description=description):
                self.write(self.req, {**self.read(self.req), "description": description})
                self.assertEqual(self.run_cli("validate")["warnings"], [])

    def test_validate_warns_only_for_open_topics(self):
        revision = self.sample()["revision"]
        self.append({"type": "interview", "agreed": [], "unresolved": ["対象"]},
                    {"type": "question", "topic": "単位"},
                    {"type": "confirmation", "topic": "上限", "owner": "依頼者", "evidence": "回答"},
                    {"type": "recheck", "topic": "記号"})
        warnings = self.run_cli("validate")["warnings"]
        self.assertCountEqual([w["message"] for w in warnings],
                              [f"判断事項（{topic}）" for topic in ("対象", "単位", "上限", "記号")])
        self.append(*({"type": "decision", "topic": topic, "actor": "依頼者", "outcome": "resolved", "reason": "確定"}
                      for topic in ("対象", "単位", "上限")), self.exception(revision, "記号"))
        self.assertEqual(self.run_cli("validate")["warnings"], [])
        self.append({"type": "recheck", "topic": "記号"}, {"type": "question", "topic": "単位"})
        self.assertCountEqual([w["message"] for w in self.run_cli("validate")["warnings"]],
                              ["判断事項（単位）", "判断事項（記号）"])

    def test_interview_before_target_selection(self):
        self.sample()
        original = self.read(self.change)
        draft = {**original, "targets": {"add": [], "update": [], "delete": []}, "records": []}
        self.write(self.change, draft)
        for command in ("status", "next", "validate"):
            unit = self.run_cli(command)["changes"][0]
            self.assertEqual(unit["phase"], "聞き取り")
            self.assertIn("変更対象のIDが未定です。", unit["stop_reasons"])
            if command == "validate":
                continue
            if command == "next":
                self.assertNotIn("revision", unit)
            else:
                self.assertIsNone(unit["revision"])
            self.assertTrue(unit["next_actions"][0].startswith("既存設定を確認し、未決事項だけを聞く\n"))
            self.assertIn("変更対象", unit["next_actions"][0])
            self.assertIn("利用者範囲", unit["next_actions"][0])
            self.assertIn("specs/tora.yaml の review_policy", unit["next_actions"][0])
            if command == "next":
                self.assertNotIn("semantic_targets", unit)
            else:
                self.assertEqual(unit["semantic_targets"], [])
            self.assertNotIn("completion_template", unit)
        self.write(self.change, {**draft, "targets": original["targets"]})
        for command in ("status", "next"):
            output = self.run_cli(command, human=True)
            self.assertIn("利用者範囲", output)
            self.assertIn("specs/tora.yaml の review_policy", output)
        self.write(self.change, draft)
        self.append({"type": "interview", "agreed": [], "unresolved": ["範囲"]})
        self.assertEqual(self.run_cli("status")["human_decisions"], ["範囲"])
        self.append({"type": "decision", "topic": "範囲", "actor": "依頼者", "outcome": "resolved", "reason": "確定"})
        for command in ("status", "next"):
            output = self.run_cli(command, human=True)
            self.assertIn("変更対象のIDが未定", output)
            self.assertIn("targets", output)
            self.assertNotIn("承認を求める", output)
        self.run_cli("build")
        self.assertIn("対象ID未定", (self.specs / "markdown/_project/changes.md").read_text())
        self.write(self.change, {**self.read(self.change), "targets": original["targets"]})
        self.assertEqual(self.run_cli("next")["phase"], "レビュー")
        self.write(self.change, {**draft, "records": [self.review("a" * 64)]})
        self.run_cli("validate", expected=1)
        self.write(self.change, {**draft, "targets": {**draft["targets"], "add": [REQ], "update": [REQ]}})
        self.run_cli("validate", expected=1)

    def test_implementation_tests_must_reference_test_items(self):
        revision = self.sample()["revision"]
        self.start_verification(revision)
        change = self.read(self.change)
        impl = next(record for record in change["records"] if record["type"] == "implementation")
        impl["tests"] = [TEST, "TEST-COUNT-999", REQ]
        self.write(self.change, change)
        result = self.run_cli("validate", expected=1)
        self.assertEqual(len(result["errors"]), 2)
        for error, key in zip(result["errors"], (REQ, "TEST-COUNT-999")):
            self.assertEqual(error["category"], "reference")
            self.assertIn("implementation.tests", error["message"])
            self.assertIn(key, error["message"])
        self.assertNotIn("completion_template", result["changes"][0])

    def test_deleted_test_is_only_allowed_in_past_implementation(self):
        self.sample()
        replacement = "TEST-COUNT-002"
        old_path = self.req.with_name(f"{TEST}.yaml")
        self.write(old_path.with_name(f"{replacement}.yaml"), {**self.read(old_path), "id": replacement})
        change = self.read(self.change)
        change["targets"]["add"].remove(TEST)
        change["targets"]["add"].append(replacement)
        self.write(self.change, change)
        first = self.run_cli("status")
        previous = first["revision"]
        self.append({"type": "impact", "target": TEST, "actor": "依頼者", "action": "defer",
                     "reason": "別の変更で削除", "revision": previous, "basis": first["impact_basis"][TEST]})
        self.start_verification(previous, impact_basis=first["impact_basis"])
        removal = {**change, "id": "remove", "targets": {"add": [], "update": [], "delete": [TEST]}}
        self.write(self.change.with_name("remove.yaml"), removal)
        old_path.unlink()
        self.write(self.req, {**self.read(self.req), "title": "要件の変更"})
        revision = self.run_cli("status")["changes"][0]["revision"]
        self.assertNotEqual(revision, previous)
        self.append(self.review(revision), *self.approval(revision, "2026-01-02T00:00:00Z"))
        impl = {"type": "implementation", "revision": revision, "files": ["code.py"], "bindings": self.bindings(),
                "tests": [replacement], "semantic_targets": [R1, R2]}
        self.append(self.boundary(revision), impl)
        unit = self.run_cli("status")["changes"][0]
        current = {"revision": revision, "implementation": unit["implementation_version"]}
        outcome = {**current, "actor": "確認者", "result": "pass", "evidence": "結果"}
        self.append(self.plan(unit),
                    {**outcome, "type": "test", "target": replacement, "acceptance": "pass",
                     "input": unit["test_inputs"][replacement]},
                    {**outcome, "type": "semantic", "target": R1},
                    {**outcome, "type": "semantic", "target": R2},
                    self.implementation_review(current))
        self.assertEqual(self.ready()["tests"], [replacement])

        self.append({**impl, "tests": [replacement, TEST]},
                    {**outcome, "type": "test", "target": TEST, "acceptance": "pass", "input": "0" * 64})
        for command in ("validate", "status", "next"):
            result = self.run_cli(command, expected=1)
            self.assertEqual(result["errors"][0]["category"], "reference")
            self.assertIn(f"implementation.tests の参照先 TEST {TEST}", result["errors"][0]["message"])
            self.assertNotIn("completion_template", result["changes"][0])

    def test_pending_and_decisions(self):
        revision = self.sample()["revision"]
        self.append({"type": "question", "topic": "単位"})
        self.assertEqual(self.run_cli("next")["phase"], "聞き取り")
        self.append({"type": "decision", "topic": "単位", "outcome": "delegated",
                     "actor": "依頼者", "reason": "表示の単位だけ委任"},
                    {"type": "confirmation", "topic": "上限", "owner": "依頼者", "evidence": "回答"},
                    {"type": "recheck", "topic": "記号"})
        self.assertEqual(self.run_cli("status")["phase"], "作成")
        self.append({"type": "decision", "topic": "記号", "outcome": "deferred",
                     "actor": "依頼者", "reason": "今回の対象外"})
        exception = {**self.exception(revision, "上限"), "expires": "2000-01-01"}
        self.append(exception)
        self.assertIn("期限", self.run_cli("status")["stop_reasons"][0])
        self.append({**exception, "expires": "2099-01-01"})
        self.assertEqual(self.run_cli("status")["phase"], "レビュー")

    def test_implementation_paths(self):
        project = self.root / "project"
        project.mkdir()
        link = self.root / "link"
        link.symlink_to(project, target_is_directory=True)
        code = project / "code.py"
        code.write_text("pass\n")
        self.assertEqual(implementation(link, ["code.py"]), implementation(project, ["code.py"]))

        outside = self.root / "outside.py"
        outside.touch()
        (project / "escape.py").symlink_to(outside)
        for name in (str(code), "../outside.py", "escape.py"):
            with self.subTest(name=name), self.assertRaises(ValueError):
                implementation(link, [name])

    def test_workflow_and_expiration(self):
        revision = self.sample()["revision"]
        review = self.review(revision)
        self.append({**review, "findings": ["期待結果の不足"]})
        self.assertEqual(self.run_cli("status")["phase"], "作成")
        self.append(review)
        self.assertEqual(self.run_cli("status")["phase"], "承認")
        self.append(*self.approval(revision))
        result = self.run_cli("status")
        self.assertEqual(result["revision"], revision)
        self.assertEqual(result["phase"], "実装")
        code = self.root / "code.py"
        code.write_text("# Implements: SPEC-COUNT-001\n")
        self.append(self.boundary(revision),
                    {"type": "implementation", "revision": revision, "files": ["code.py"], "tests": [TEST],
                     "bindings": self.bindings(), "semantic_targets": [R1, R2]})
        data = self.run_cli("status")
        self.assertEqual(data["phase"], "検証")
        current = {"revision": revision, "implementation": data["implementation_version"]}
        outcome = {**current, "actor": "確認者", "result": "pass", "evidence": "結果"}
        self.append(self.plan(data["changes"][0]),
                    {**outcome, "type": "test", "target": TEST, "acceptance": "pass", "input": data["test_inputs"][TEST]},
                    {**outcome, "type": "semantic", "target": R1},
                    {**outcome, "type": "semantic", "target": R2},
                    self.implementation_review(current))
        self.ready()
        code.write_text("# Implements: SPEC-COUNT-002\n")
        data = self.run_cli("status")
        self.assertEqual(data["phase"], "検証")
        self.assertNotEqual(data["implementation_version"], current["implementation"])
        self.assertEqual(data["revision"], revision)
        self.write(self.req, {**self.read(self.req), "title": "変更"})
        data = self.run_cli("status")
        self.assertEqual(data["phase"], "作成")
        self.assertIn("失効", data["stop_reasons"][0])
        self.append(self.review(data["revision"]))
        renewed = self.run_cli("next")
        self.assertEqual(renewed["phase"], "承認")
        self.assertIn("再提示", renewed["next_actions"][0])
        self.assertIn("references/review.md の定型", renewed["next_actions"][0])
        self.assertIn("返信に依頼IDを含めるよう求めない", renewed["next_actions"][0])
        self.append(*self.approval(data["revision"]))
        self.assertEqual(self.run_cli("status")["phase"], "実装")

    def test_completion_template_is_preview_and_read_only(self):
        revision = self.sample()["revision"]
        semantic = self.start_verification(revision)
        self.append({**semantic, "target": R1}, {**semantic, "target": R2})
        before = self.change.read_bytes()
        template = self.run_cli("status")["completion_template"]
        self.assertEqual(template, self.run_cli("status")["changes"][0]["completion_template"])
        self.assertNotIn("completion_template", self.run_cli("next")["changes"][0])
        self.assertNotIn("completion_template", self.run_cli("validate"))
        self.assertEqual(template["tests"], [TEST])
        self.assertEqual(template["semantic_targets"], [R1, R2])
        self.assertEqual(template["revision"], revision)
        self.assertEqual(template["implementation"], semantic["implementation"])
        self.assertEqual(template["implementation_files"], [{
            "path": "code.py", "hash": hashlib.sha256((self.root / "code.py").read_bytes()).hexdigest()
        }])
        self.assertNotIn("completion_digest", template)
        self.assertEqual(template["exceptions"], [])
        self.assertEqual(template["pending_confirmations"], [])
        self.assertEqual(template["unresolved"], [])
        human = self.run_cli("status", human=True)
        version_hint = "版の全文は status --json で確認できます。"
        template_heading = "完了記録の雛形（確認用）\n"
        references_heading = "参照文書（"
        self.assertEqual(human.count(version_hint), 1)
        self.assertLess(human.index(version_hint), human.index(template_heading))
        self.assertLess(human.index(template_heading), human.index(references_heading))
        template_text = human.split(template_heading)[1].split(references_heading)[0]
        self.assertEqual(yaml.safe_load(template_text), [template])
        self.assertNotIn("完了記録の雛形", self.run_cli("next", human=True))
        self.assertEqual(before, self.change.read_bytes())
        self.assertFalse((self.change.parent / ".tora").exists())
        record = self.complete(at=None)
        self.assertEqual(self.read(self.change)["records"][-1], record)
        self.assertEqual(record["implementation_files"], template["implementation_files"])
        self.complete(expected=1)
        (self.root / "code.py").write_text("pass\n")
        self.write(self.req, {**self.read(self.req), "title": "仕様変更", "open_questions": ["新しい未決"]})
        self.append({"type": "question", "topic": "完了後の質問"}, {**semantic, "target": R1, "result": "error"})
        unit = self.run_cli("status")
        self.assertEqual(unit["phase"], "完了")
        self.assertEqual(unit["revision"], revision)
        self.assertEqual(unit["implementation_version"], semantic["implementation"])
        self.assertFalse((self.change.parent / ".tora").exists())

    def bugfix(self):
        self.sample()
        return self.write_bugfix(self.read(self.change))

    def write_bugfix(self, template):
        base = self.run_cli("build")["project_revision"]
        change = {**template, "kind": "bugfix", "base_revision": base,
                  "targets": {"add": [], "update": [SPEC], "delete": []},
                  "proposal": "空文字なら0と表示する。",
                  "symptom": "空文字で表示が消える。",
                  "reproduction": {"steps": "空文字を送信する。", "test": "空文字の送信テスト",
                                   "actual": "表示が消えて失敗した。"},
                  "preserved_behaviors": ["一文字なら1と表示する。"]}
        self.write(self.change, change)
        unit = next(u for u in self.run_cli("status")["changes"] if u["id"] == change["id"])
        self.defer_impacts(unit)
        return self.read(self.change)

    def test_bugfix_presentation_and_revision(self):
        change = self.bugfix()
        requested = self.request()
        delta = requested["delta"]
        self.assertEqual(delta["changes"], [])
        for key in ("kind", "proposal", "symptom", "reproduction", "preserved_behaviors"):
            self.assertEqual(delta[key], change[key])
        for ref in requested["record"]["detail"]:
            content = (self.root / ref["path"]).read_text()
            for value in ("バグ修正", "症状", "再現手順", "再現テスト", "修正前の結果",
                          "修正後の動作", "変えない振る舞い", change["proposal"], change["symptom"],
                          *change["reproduction"].values(), *change["preserved_behaviors"]):
                self.assertIn(value, content)
            self.assertNotIn("（提案内容なし）", content)
            self.assertNotIn(requested["record"]["request_id"], content)
            self.assertNotIn(delta["revision"], content)
            self.assertNotIn(delta["base_revision"], content)
            self.assertIn("仕様の差分は0件です。", content)
        for key, value in (("proposal", "修正後の動作を変更"), ("symptom", "別の症状"),
                           ("reproduction", {"steps": "再現手順を変更"})):
            self.write(self.change, {**self.read(self.change), key: value})
            self.assertNotEqual(self.run_cli("status")["revision"], delta["revision"])
            self.approve(requested["record"], expected=1)
        for key, value in (("symptom", " "), ("reproduction", {"steps": " "}),
                           ("kind", "change"), ("proposal", " ")):
            self.write(self.change, {**change, key: value})
            self.run_cli("validate", expected=1)

    def test_bugfix_presentation_excludes_other_change_confirmation(self):
        self.bugfix()
        topic = "別画面の表示位置"
        self.write(self.change.with_name("another.yaml"), {
            "id": "another", "kind": "change", "proposal": "別画面を変更する。", "base_revision": "empty",
            "targets": {"add": [], "update": [], "delete": []}, "references": [],
            "records": [{"type": "confirmation", "topic": topic, "owner": "担当者", "evidence": "画面確認"}],
        })
        units = self.run_cli("status")["changes"]
        count = next(unit for unit in units if unit["id"] == "count")
        self.append(self.review(count["revision"], count["impact_basis"]))
        requested = self.run_cli("request", "count")
        self.assertEqual(requested["delta"]["changes"], [])
        for ref in requested["record"]["detail"]:
            path = self.root / ref["path"]
            content = path.read_text()
            if path.suffix == ".html":
                payload, _ = json.JSONDecoder().raw_decode(content.split("const DATA = ", 1)[1])
                self.assertEqual(payload["digest"]["confirmations"], [])
            else:
                self.assertNotIn("another", content)
                self.assertNotIn(topic, content)

        self.run_cli("build")
        self.assertIn("確認待ちの論点（1件・レビュー以前）", (self.specs / "spec.md").read_text())
        for name in ("markdown/_project/open-questions.md", "markdown/_project/digest.md", "spec.html"):
            content = (self.specs / name).read_text()
            self.assertIn("another", content)
            self.assertIn(topic, content)

    def test_build_lists_unassigned_downstream_test_confirmation(self):
        self.sample()
        change = self.read(self.change)
        change["targets"]["add"].remove(TEST)
        self.write(self.change, change)
        topic = "絵文字の数え方"
        test = self.req.with_name(f"{TEST}.yaml")
        self.write(test, {**self.read(test), "pending_confirmations": [
            {"what": topic, "owner": "依頼者", "evidence": "回答", "blocks": "レビュー"},
        ]})
        unit = self.run_cli("status")
        self.assertIn(TEST, unit["impact_candidates"])
        self.defer_impacts(unit)
        check = self.run_cli("build")["review_prep"]["mechanical_check"]
        self.assertFalse(check["passed"])
        self.assertEqual(check["unresolved_count"], 1)
        self.assertIn("確認待ちの論点（1件・レビュー以前）", (self.specs / "spec.md").read_text())
        for name in ("digest.md", "open-questions.md"):
            listing = (self.specs / "markdown/_project" / name).read_text()
            self.assertEqual(listing.count(topic), 1)
            self.assertIn(f"](../items/{TEST}.md)", next(line for line in listing.splitlines() if topic in line))
        html = (self.specs / "spec.html").read_text()
        payload, _ = json.JSONDecoder().raw_decode(html.split("const DATA = ", 1)[1])
        self.assertEqual([(row["kind"], row["id"], row["text"]) for row in payload["digest"]["confirmations"]],
                         [("item", TEST, topic)])

    def test_other_change_exception_keeps_parent_impact_confirmation(self):
        self.sample()
        change = self.read(self.change)
        change["targets"]["add"].remove(TEST)
        self.write(self.change, change)
        topic = "追加テストの期待値"
        test = self.req.with_name(f"{TEST}.yaml")
        self.write(test, {**self.read(test), "pending_confirmations": [
            {"what": topic, "owner": "依頼者", "evidence": "回答", "blocks": "レビュー"},
        ]})
        self.defer_impacts(self.run_cli("status"))
        extra = self.change.with_name("extra.yaml")
        self.write(extra, {
            "id": "extra", "kind": "new", "base_revision": "empty", "proposal": "検証を追加する。",
            "targets": {"add": [TEST], "update": [], "delete": []},
            "references": change["references"], "records": change["records"][:1],
        })
        parent, child = self.run_cli("status")["changes"]
        self.assertIn(TEST, parent["impact_candidates"])
        self.write(extra, {**self.read(extra), "records": [
            *change["records"][:1], self.exception(child["revision"], topic),
        ]})
        parent, child = self.run_cli("build")["changes"]
        self.assertEqual(parent["review_prep"]["mechanical_check"]["unresolved_count"], 1)
        self.assertEqual(child["review_prep"]["mechanical_check"]["unresolved_count"], 0)
        listing = (self.specs / "markdown/_project/open-questions.md").read_text()
        self.assertIn("確認待ちの論点（1件）", listing)
        self.assertEqual(listing.count(topic), 1)
        self.assertIn(f"](../items/{TEST}.md)", next(line for line in listing.splitlines() if topic in line))

    def test_same_confirmation_on_target_or_record_and_impact_is_listed_once(self):
        self.sample()
        change = self.read(self.change)
        change["targets"]["add"].remove(TEST)
        self.write(self.change, change)
        topic = "絵文字の数え方"
        pending = {"what": topic, "owner": "依頼者", "evidence": "回答", "blocks": "レビュー"}
        test = self.req.with_name(f"{TEST}.yaml")
        self.write(test, {**self.read(test), "pending_confirmations": [pending]})
        spec = self.req.with_name(f"{SPEC}.yaml")
        original = self.read(spec)
        for source in ("target", "record"):
            with self.subTest(source=source):
                if source == "target":
                    self.write(spec, {**original, "pending_confirmations": [pending]})
                else:
                    self.write(spec, original)
                    self.append({"type": "confirmation", "topic": topic, "owner": "依頼者", "evidence": "回答"})
                self.defer_impacts(self.run_cli("status"))
                check = self.run_cli("build")["review_prep"]["mechanical_check"]
                self.assertEqual(check["unresolved_count"], 1)
                listing = (self.specs / "markdown/_project/open-questions.md").read_text()
                self.assertIn("確認待ちの論点（1件）", listing)
                self.assertEqual(listing.count(topic), 1)
                self.assertIn("count", next(line for line in listing.splitlines() if topic in line))

    def test_approval_excludes_downstream_test_confirmation_from_other_change(self):
        unit = self.sample()
        change = self.read(self.change)
        self.append(self.review(unit["revision"], unit["impact_basis"]))
        topic = "追加テストの期待値"
        child = "TEST-COUNT-002"
        test = self.req.with_name(f"{TEST}.yaml")
        self.write(test.with_name(f"{child}.yaml"), {
            **self.read(test), "id": child,
            "pending_confirmations": [{"what": topic, "owner": "依頼者", "evidence": "回答", "blocks": "レビュー"}],
        })
        self.write(self.change.with_name("extra.yaml"), {
            "id": "extra", "kind": "new", "base_revision": "empty", "proposal": "検証を追加する。",
            "targets": {"add": [child], "update": [], "delete": []},
            "references": change["references"], "records": change["records"][:1],
        })
        parent, extra = self.run_cli("status")["changes"]
        self.assertIn(child, parent["impact_candidates"])
        for current in (parent, extra):
            self.assertFalse(current["review_prep"]["mechanical_check"]["passed"])
        requested = self.run_cli("request", "count")
        for ref in requested["record"]["detail"]:
            self.assertNotIn(topic, (self.root / ref["path"]).read_text())
        self.run_cli("build")
        for name in ("markdown/_project/open-questions.md", "markdown/_project/digest.md"):
            listing = (self.specs / name).read_text()
            self.assertEqual(listing.count(topic), 1)
            self.assertIn("extra", next(line for line in listing.splitlines() if topic in line))
        html = (self.specs / "spec.html").read_text()
        payload, _ = json.JSONDecoder().raw_decode(html.split("const DATA = ", 1)[1])
        self.assertEqual([(row["id"], row["text"]) for row in payload["digest"]["confirmations"]],
                         [("extra", topic)])

    def test_bugfix_review_policy_change_in_approval(self):
        self.bugfix()
        self.run_cli("init", "--review-policy", "personal")
        self.defer_impacts(self.run_cli("status"))
        project = Project(self.root)
        project.configure()
        project.load()
        load_changes(project)
        self.assertFalse(unchanged_bugfix(project, project.changes["count"]))

        requested = self.request()
        self.assertEqual(requested["delta"]["changes"], [])
        self.assertEqual(requested["delta"].get("setting_changes"), [
            {"label": "レビュー方針", "before": "public", "after": "personal"}])
        for ref in requested["record"]["detail"]:
            path = self.root / ref["path"]
            content = path.read_text()
            if path.suffix == ".html":
                payload, _ = json.JSONDecoder().raw_decode(content.split("const DATA = ", 1)[1])
                digest = payload["digest"]
                self.assertTrue(digest["bugfix"])
                self.assertEqual(digest["changes"], [])
                self.assertEqual(digest["setting_changes"], requested["delta"]["setting_changes"])
                self.assertRegex(content, r"if \(d\.bugfix && !changeRows && !settingChanges\.length\)"
                                          r'\s+h \+= `<p class="body">仕様の差分は0件です。</p>`;')
            else:
                self.assertNotIn("仕様の差分は0件です。", content)
                for value in ("レビュー方針", "public", "personal"):
                    self.assertIn(value, content)

    def test_bugfix_markdown_preserves_code_and_escapes_html_in_both_sections(self):
        change = self.bugfix()
        change["symptom"] = "入力 <b> と `<b>` と [送信](submit) が消える。"
        change["reproduction"].update(steps="入力に <br> と `<br>` と [送信](submit) を使う。",
                                      actual="<b>空文字</b> & `&lt;br&gt;` [結果](result.md)")
        change["proposal"] = "<br> と `<br>` と [仕様](../items/SPEC-COUNT-001.md) を表示する。"
        change["preserved_behaviors"] = ["<b> と ``a`<b>&`` と [送信](submit) を維持する。"]
        self.write(self.change, change)
        self.defer_impacts(self.run_cli("status"))
        requested = self.request()
        self.assertEqual(requested["delta"]["reproduction"], change["reproduction"])
        detail = next(ref for ref in requested["record"]["detail"] if ref["path"].endswith(".md"))
        content = (self.root / detail["path"]).read_text()
        for title, expected in (("症状", "入力 &lt;b&gt; と `<b>` と [送信](submit) が消える。"),
                                ("再現手順", "入力に &lt;br&gt; と `<br>` と [送信](submit) を使う。"),
                                ("修正前の結果", "&lt;b&gt;空文字&lt;/b&gt; &amp; `&lt;br&gt;` [結果](result.md)"),
                                ("修正後の動作", "&lt;br&gt; と `<br>` と [仕様](../items/SPEC-COUNT-001.md) を表示する。"),
                                ("変えない振る舞い", "- &lt;b&gt; と ``a`<b>&`` と [送信](submit) を維持する。")):
            self.assertEqual(content.count(f"## {title}\n\n{expected}"), 2)

    def test_bugfix_while_waiting_for_approval(self):
        change = self.bugfix()
        earlier = self.change.with_name("earlier.yaml")
        prior = {**change, "id": "earlier", "kind": "change"}
        del prior["symptom"], prior["reproduction"]
        self.write(earlier, prior)
        self.change = earlier
        unit = next(u for u in self.run_cli("status")["changes"] if u["id"] == "earlier")
        self.defer_impacts(unit)
        self.append(self.review(unit["revision"], unit["impact_basis"]))
        shown = self.run_cli("request", "earlier")["record"]
        self.change = earlier.with_name("count.yaml")
        for missing in ("preserved_behaviors", "test", "actual", "base_revision", "missing_base"):
            candidate = self.read(self.change)
            if missing == "missing_base":
                candidate["base_revision"] = "0" * 64
            elif missing == "base_revision":
                candidate[missing] = "empty"
            elif missing == "preserved_behaviors":
                del candidate[missing]
            else:
                del candidate["reproduction"][missing]
            self.write(self.change, candidate)
            current = self.run_cli("status")["changes"][0]
            self.defer_impacts(current)
            self.append(self.review(current["revision"], current["impact_basis"]))
            blocked = self.run_cli("request", "count", expected=1)
            self.assertIn("完了待ち（earlier）", " ".join(blocked["stop_reasons"]))
            self.write(self.change, change)

        def assert_no_wait(phase):
            for command in ("status", "next"):
                bugfix, prior = self.run_cli(command)["changes"]
                self.assertEqual(bugfix["phase"], phase)
                self.assertEqual(bugfix.get("can_request", False), phase == "承認")
                self.assertTrue(prior["can_approve"])
                for unit in (bugfix, prior):
                    self.assertNotIn("predecessor_guidance", unit)
                    self.assertNotIn("完了待ち", "".join(unit["stop_reasons"]))
                self.assertNotIn("引き継ぎ元", self.run_cli(command, human=True))

        assert_no_wait("レビュー")
        current = self.run_cli("status")["changes"][0]
        self.append(self.review(current["revision"], current["impact_basis"]))
        assert_no_wait("承認")
        requested = self.run_cli("request", "count")
        self.assertTrue(requested["changes"][0]["can_approve"])
        self.assertTrue(requested["changes"][1]["can_approve"])
        for unit in requested["changes"]:
            self.assertNotIn("predecessor_guidance", unit)
        self.assertEqual(self.approve(requested["record"])["changes"][0]["phase"], "実装")
        self.run_cli("approve", "earlier", "--request-id", shown["request_id"],
                     "--actor", "依頼者", expected=1)

    def test_bugfix_waits_for_presentation_not_completion_of_test_change(self):
        change = self.bugfix()
        test = self.req.with_name(f"{TEST}.yaml")
        self.write(test, {**self.read(test), "title": "先行単位のテスト変更"})
        prior = {**change, "id": "earlier", "kind": "change", "proposal": "テストの題名を変更する。",
                 "targets": {"add": [], "update": [TEST], "delete": []},
                 "records": change["records"][:1]}
        del prior["symptom"], prior["reproduction"], prior["preserved_behaviors"]
        path = self.change.with_name("earlier.yaml")
        self.write(path, prior)
        units = {unit["id"]: unit for unit in self.run_cli("status")["changes"]}
        self.defer_impacts(units["count"])
        self.append(self.review(units["count"]["revision"], units["count"]["impact_basis"]))
        prior["records"].extend(
            {"type": "impact", "actor": "依頼者", "target": key,
             "revision": units["earlier"]["revision"], "basis": basis,
             "action": "defer", "reason": "影響なし"}
            for key, basis in units["earlier"]["impact_basis"].items())
        prior["records"].append(self.review(units["earlier"]["revision"],
                                            units["earlier"]["impact_basis"]))
        self.write(path, prior)
        for command in ("status", "next"):
            units = {unit["id"]: unit for unit in self.run_cli(command)["changes"]}
            self.assertTrue(units["earlier"]["can_request"])
            self.assertNotIn("can_request", units["count"])
            self.assertIn("提示待ち（earlier）", " ".join(units["count"]["stop_reasons"]))
            self.assertNotIn("完了待ち", "".join(units["count"]["stop_reasons"]
                                                 + units["count"]["next_actions"]))
            guidance, = units["count"]["predecessor_guidance"]
            self.assertEqual(guidance["order"], ["earlierの提示", "countの工程を再確認"])
            self.assertNotIn("predecessor_guidance", units["earlier"])
        self.run_cli("request", "count", expected=1)
        self.run_cli("request", "earlier")
        units = {unit["id"]: unit for unit in self.run_cli("status")["changes"]}
        self.assertTrue(units["earlier"]["can_approve"])
        self.assertTrue(units["count"]["can_request"])
        self.assertNotIn("predecessor_guidance", units["count"])
        self.run_cli("request", "count")

    def test_bugfix_predecessor_guidance_for_handoff_and_approved_overlap(self):
        change = self.bugfix()
        prior = {**change, "id": "earlier", "kind": "change",
                 "targets": {"add": [], "update": [REQ], "delete": []},
                 "records": change["records"][:1]}
        del prior["symptom"], prior["reproduction"]
        path = self.change.with_name("earlier.yaml")
        self.write(path, prior)
        bugfix, earlier = self.run_cli("status")["changes"]
        self.append(self.review(bugfix["revision"], bugfix["impact_basis"]))
        impact = {"type": "impact", "target": SPEC, "revision": earlier["revision"],
                  "basis": earlier["impact_basis"][SPEC], "actor": "依頼者"}
        handoff = {**impact, "action": "include", "reason": "仕様の修正を引き継ぐ", "successor": "count"}
        defer = {**impact, "action": "defer", "reason": "別件"}
        review = self.review(earlier["revision"], earlier["impact_basis"])
        shown, approval = self.approval(earlier["revision"], ident="earlier")
        for decision, history, expected in ((handoff, [shown], "none"),
                                            (defer, [shown, approval], "valid")):
            self.write(path, {**prior, "records": prior["records"] + [decision, review, *history]})
            for command in ("status", "next"):
                bugfix, earlier = self.run_cli(command)["changes"]
                guidance, = bugfix["predecessor_guidance"]
                self.assertEqual((guidance["change"], guidance["approval"]), ("earlier", expected))
                self.assertIn("完了待ち（earlier）", " ".join(bugfix["stop_reasons"]))
                self.assertNotIn("predecessor_guidance", earlier)

    def test_bugfix_handoff_to_added_test_only_guides_successor(self):
        self.bugfix()
        path, child = self.add_child_test()
        child.update(kind="new", base_revision="empty")
        del child["symptom"], child["reproduction"], child["preserved_behaviors"]
        self.write(path, child)
        target = child["targets"]["add"][0]
        bugfix, _ = self.run_cli("status")["changes"]
        self.append({"type": "impact", "target": target, "revision": bugfix["revision"],
                     "basis": bugfix["impact_basis"][target], "action": "include",
                     "actor": "依頼者", "reason": "追加テストを引き継ぐ", "successor": "extra"})
        for command in ("status", "next"):
            bugfix, extra = self.run_cli(command)["changes"]
            self.assertEqual((bugfix["phase"], extra["phase"]), ("レビュー", "レビュー"))
            self.assertNotIn("predecessor_guidance", bugfix)
            guidance, = extra["predecessor_guidance"]
            self.assertEqual(guidance["change"], "count")

    def test_presented_bugfix_defers_to_reviewed_added_test(self):
        self.bugfix()
        self.assertEqual(self.request()["delta"]["changes"], [])
        path, child = self.add_child_test()
        child.update(kind="new", base_revision="empty")
        del child["symptom"], child["reproduction"], child["preserved_behaviors"]
        self.write(path, child)
        bugfix, extra = self.run_cli("status")["changes"]
        self.defer_impacts(bugfix)
        child["records"].append(self.review(extra["revision"], extra["impact_basis"]))
        self.write(path, child)

        for command in ("status", "next"):
            bugfix, extra = self.run_cli(command)["changes"]
            self.assertNotIn("can_request", bugfix)
            self.assertTrue(extra["can_request"])
            guidance, = bugfix["predecessor_guidance"]
            self.assertEqual(guidance["change"], "extra")
            self.assertIn(guidance["message"], bugfix["next_actions"])
            self.assertNotIn("predecessor_guidance", extra)
            self.assertNotIn("countの完了", "".join(extra["next_actions"]))

    def test_approved_bugfix_keeps_priority_over_added_test(self):
        change = self.bugfix()
        requested = self.request()
        self.assertEqual(requested["delta"]["changes"], [])
        self.assertTrue(self.approve(requested["record"])["can_implement"])

        child_id = "TEST-COUNT-002"
        test = self.req.with_name(f"{TEST}.yaml")
        self.write(test.with_name(f"{child_id}.yaml"), {**self.read(test), "id": child_id})
        child = {"id": "extra", "kind": "new", "base_revision": "empty",
                 "proposal": "既存仕様の検証を追加する。",
                 "targets": {"add": [child_id], "update": [], "delete": []},
                 "references": change["references"], "records": change["records"][:1]}
        path = self.change.with_name("extra.yaml")
        self.write(path, child)
        _, extra = self.run_cli("status")["changes"]
        child["records"].append(self.review(extra["revision"], extra["impact_basis"]))
        self.write(path, child)

        bugfix, extra = self.run_cli("status")["changes"]
        self.assertEqual(bugfix["phase"], "実装")
        self.assertTrue(bugfix["can_implement"])
        self.assertEqual(extra["phase"], "承認")
        self.assertIn("完了待ち（count）", extra["stop_reasons"][0])
        self.assertNotIn("can_approve", extra)

    def test_bugfix_cannot_approve_pending_spec(self):
        self.assert_pending_change_blocks_bugfix(SPEC)

    def test_bugfix_cannot_approve_pending_dependency(self):
        self.assert_pending_change_blocks_bugfix(REQ)

    def test_bugfix_cannot_approve_pending_purpose(self):
        self.assert_pending_change_blocks_bugfix(SPEC, purpose_only=True)

    def test_bugfix_cannot_approve_spec_waiting_on_shared_dependency(self):
        self.assert_pending_change_blocks_bugfix(SPEC, shared_dependency=True)

    def assert_pending_change_blocks_bugfix(self, key, shared_dependency=False, purpose_only=False):
        revision = self.sample()["revision"]
        semantic = self.start_verification(revision)
        self.append({**semantic, "target": R1}, {**semantic, "target": R2})
        self.complete()
        if shared_dependency:
            second = self.add_second_spec()["id"]
        base = self.run_cli("build")["project_revision"]
        template = self.read(self.change)

        def review_change(ident, target):
            self.change = self.change.with_name(f"{ident}.yaml")
            self.write(self.change, {**template, "id": ident, "kind": "change", "base_revision": base,
                                     "targets": {"add": [], "update": [target], "delete": []},
                                     "records": template["records"][:1]})
            unit = next(u for u in self.run_cli("status")["changes"] if u["id"] == ident)
            self.defer_impacts(unit)
            self.append(self.review(unit["revision"], unit["impact_basis"]))

        if shared_dependency:
            review_change("first", second)
            self.run_cli("request", "first")
        item = self.req.with_name(f"{key}.yaml")
        if purpose_only:
            config = self.specs / "tora.yaml"
            self.write(config, {**self.read(config), "purpose": "先行単位の未承認変更"})
        else:
            self.write(item, {**self.read(item), "title": "先行単位の未承認変更"})
        review_change("earlier", key)
        if shared_dependency:
            blocked = self.run_cli("request", "earlier", expected=1)
            self.assertIn("完了待ち（first）", " ".join(blocked["stop_reasons"]))
        else:
            self.run_cli("request", "earlier")
        self.change = self.change.with_name("bugfix.yaml")
        self.write_bugfix({**template, "id": "bugfix", "records": template["records"][:1]})
        unit = next(u for u in self.run_cli("status")["changes"] if u["id"] == "bugfix")
        self.append(self.review(unit["revision"], unit["impact_basis"]))
        blocked = self.run_cli("request", "bugfix", expected=1)
        self.assertIn("完了待ち（earlier）", " ".join(blocked["stop_reasons"]))
        for command in ("status", "next"):
            bugfix = next(u for u in self.run_cli(command)["changes"] if u["id"] == "bugfix")
            origins = {entry["change"] for entry in bugfix["predecessor_guidance"]}
            self.assertIn("earlier", origins)
            if shared_dependency:
                self.assertNotIn("first", origins)
        self.run_cli("build")
        if not purpose_only:
            self.assertIn("承認後に変更", (self.specs / f"markdown/items/{key}.md").read_text())

    def test_bugfix_param_type_change_is_a_difference(self):
        self.sample()
        params = self.sources / "params.yaml"
        data = self.read(params)
        for before, after in ((0, False), (1, True), (1, 1.0)):
            with self.subTest(before=before, after=after):
                data["parameters"][0]["value"] = before
                self.write(params, data)
                change = self.write_bugfix(self.read(self.change))
                original = self.run_cli("status")["revision"]
                data["parameters"][0]["value"] = after
                self.write(params, data)
                unit = self.run_cli("status")
                self.assertNotEqual(unit["revision"], original)
                self.defer_impacts(unit)
                project = Project(self.root)
                project.configure()
                project.load()
                load_changes(project)
                self.assertFalse(unchanged_bugfix(project, project.changes["count"]))
                delta = self.request()["delta"]
                self.assertEqual([entry["id"] for entry in delta["changes"]], ["params:空文字の結果"])
                entry = delta["changes"][0]
                self.assertIs(type(entry["before"]["value"]), type(before))
                self.assertIs(type(entry["after"]["value"]), type(after))
                self.write(self.change, {**change, "records": change["records"][:1]})

    def test_param_type_change_in_approval_report(self):
        self.bugfix()
        self.approve(self.request()["record"])
        params = self.sources / "params.yaml"
        data = self.read(params)
        data["parameters"][0]["value"] = False
        self.write(params, data)
        self.run_cli("build")
        digest = (self.specs / "markdown/_project/digest.md").read_text()
        self.assertIn("承認後の再確認項目（1件：変更を確認1件）", digest)
        self.assertIn("空文字の結果", digest)

    def test_param_type_change_in_review_prep_and_presentation(self):
        self.sample()
        self.write_bugfix(self.read(self.change))
        self.request()
        params = self.sources / "params.yaml"
        data = self.read(params)
        data["parameters"][0]["value"] = False
        self.write(params, data)
        unit = self.run_cli("status")
        prep = unit["changes"][0]["review_prep"]
        self.assertEqual(prep["mode"], "diff")
        self.assertEqual(prep["changed_items"], ["params:空文字の結果"])
        self.defer_impacts(unit)
        requested = self.request()
        for ref in requested["record"]["detail"]:
            path = self.root / ref["path"]
            content = path.read_text()
            if path.suffix == ".html":
                payload, _ = json.JSONDecoder().raw_decode(content.split("const DATA = ", 1)[1])
                change = payload["digest"]["changes"][0]
                self.assertEqual(change["key"], "params:空文字の結果")
                self.assertEqual(change["fields"], ["値"])
            else:
                self.assertRegex(content, r"空文字の結果.*\| 値 \|")

    def test_preserved_behaviors_revision_semantic_and_completion(self):
        baseline = self.sample()
        self.assertEqual(baseline["semantic_targets"], [R1, R2])
        self.assertEqual(baseline["preserved_behaviors"], [])
        behaviors = ["空文字を送信したときは、文字数0と表示する。",
                     "絵文字を1つ入力したときは、文字数1と表示する。"]
        change = self.read(self.change)
        self.write(self.change, {**change, "preserved_behaviors": behaviors})
        unit = self.run_cli("status")
        self.assertNotEqual(unit["revision"], baseline["revision"])
        self.assertEqual(unit["preserved_behaviors"], behaviors)
        targets = [R1, R2, "count/preserved-1", "count/preserved-2"]
        self.assertEqual(unit["semantic_targets"], targets)
        for invalid in ([], [behaviors[0], behaviors[0]], ["  "]):
            with self.subTest(invalid=invalid):
                self.write(self.change, {**change, "preserved_behaviors": invalid})
                result = self.run_cli("validate", expected=1)
                self.assertTrue(result["errors"])
        self.write(self.change, {**change, "preserved_behaviors": behaviors})
        revision = self.run_cli("status")["revision"]
        requested = self.request()
        self.assertEqual(requested["delta"]["preserved_behaviors"], behaviors)
        for ref in requested["record"]["detail"]:
            detail = (self.root / ref["path"]).read_text()
            self.assertIn("変えない振る舞い", detail)
            for behavior in behaviors:
                self.assertIn(behavior, detail)
        semantic = self.start_verification(revision, targets=tuple(targets))
        material = self.run_cli("semantic", "count")["material"]
        self.assertEqual(material["conditions"]["count/preserved-1"],
                         {"preserved_behavior": behaviors[0]})
        self.assertEqual(material["conditions"]["count/preserved-2"],
                         {"preserved_behavior": behaviors[1]})
        self.append(*({**semantic, "target": target} for target in targets))
        self.ready()
        self.complete()
        self.write(self.change, {**self.read(self.change),
                                 "preserved_behaviors": ["完了後に書き換えた振る舞い。"]})
        unit = self.run_cli("status")
        self.assertEqual(unit["phase"], "完了")
        self.assertEqual(unit["preserved_behaviors"], behaviors)
        self.run_cli("build")
        detail = (self.specs / "markdown/changes/change-count.md").read_text()
        self.assertIn("## 変えない振る舞い", detail)
        for behavior in behaviors:
            self.assertIn(behavior, detail)
        self.assertNotIn("完了後に書き換えた振る舞い。", detail)

    def test_preserved_behaviors_without_spec(self):
        self.sample()
        change = self.read(self.change)
        change["targets"]["add"] = ["POL-COUNT-001"]
        change["preserved_behaviors"] = ["空文字を送信したときは、文字数0と表示する。"]
        self.write(self.change, change)
        unit = self.run_cli("status")
        self.assertEqual(unit["semantic_targets"], ["count", "count/preserved-1"])
        self.assertEqual(unit["proposal"], change["proposal"])

    def test_route_light_revision_status_next_and_completion(self):
        baseline = self.sample()
        self.assertEqual(baseline["route"], {"mode": "standard"})
        route = {"mode": "light", "actor": "依頼者",
                 "reason": "対象が1項目で、表示文言だけの変更のため"}
        change = self.read(self.change)
        self.write(self.change, {**change, "route": route})
        unit = self.run_cli("status")
        self.assertNotEqual(unit["revision"], baseline["revision"])
        self.assertEqual(unit["route"], route)
        self.assertEqual(self.run_cli("next")["route"], route)
        self.assertEqual(self.run_cli("next")["changes"][0]["route"], route)
        self.assertIn("工程の重さ　軽量ルート", self.run_cli("status", human=True))
        for invalid in ({"mode": "fast", "actor": "依頼者", "reason": "小さいため"},
                        {"mode": "light", "reason": "小さいため"},
                        {"mode": "light", "actor": "  ", "reason": "小さいため"},
                        {"mode": "light", "actor": "依頼者", "reason": "小さいため", "extra": 1}):
            with self.subTest(invalid=invalid):
                self.write(self.change, {**change, "route": invalid})
                result = self.run_cli("validate", expected=1)
                self.assertTrue(result["errors"])
        self.write(self.change, {**change, "route": route})
        revision = self.run_cli("status")["revision"]
        requested = self.request()
        self.assertEqual(requested["delta"]["route"], route)
        for ref in requested["record"]["detail"]:
            detail = (self.root / ref["path"]).read_text()
            self.assertIn("工程の重さ", detail)
            self.assertIn("軽量", detail)
            self.assertIn(route["reason"], detail)
        semantic = self.start_verification(revision)
        self.append(*({**semantic, "target": target} for target in (R1, R2)))
        self.ready()
        self.complete()
        self.write(self.change, {**self.read(self.change),
                                 "route": {"mode": "standard", "actor": "依頼者",
                                           "reason": "完了後に書き換えた"}})
        unit = self.run_cli("status")
        self.assertEqual(unit["phase"], "完了")
        self.assertEqual(unit["route"], route)
        self.run_cli("build")
        detail = (self.specs / "markdown/changes/change-count.md").read_text()
        self.assertIn("## 工程の重さ", detail)
        self.assertIn(route["reason"], detail)
        self.assertNotIn("完了後に書き換えた", detail)

    def test_cli_output_is_utf8_under_shift_jis_console(self):
        self.sample()
        env = {**os.environ, "PYTHONIOENCODING": "shift_jis"}
        result = subprocess.run([sys.executable, "-B", CLI, "status"],
                                cwd=self.root, capture_output=True, env=env)
        self.assertEqual(result.returncode, 0, result.stderr)
        output = result.stdout.decode("utf-8")
        self.assertIn("工程", output)
        self.assertIn("工程の重さ　通常ルート", output)
        # stderrもUTF-8に固定される（入口が増えたときの取りこぼし防止）。
        script = ("import sys; sys.path.insert(0, sys.argv[1]); import tora; "
                  "tora.configure_utf8(); print('標準エラーも日本語', file=sys.stderr)")
        result = subprocess.run([sys.executable, "-B", "-c", script, str(CLI.parent)],
                                cwd=self.root, capture_output=True, env=env)
        self.assertEqual(result.returncode, 0, result.stderr)
        self.assertIn("標準エラーも日本語", result.stderr.decode("utf-8"))
        # 差し替えられたストリーム（StringIO等）でも壊れない。
        with StringIO() as stdout, redirect_stdout(stdout):
            tora.configure_utf8()
            print("日本語")
            self.assertEqual(stdout.getvalue(), "日本語\n")

    def test_complete_appends_to_flow_records(self):
        revision = self.sample()["revision"]
        semantic = self.start_verification(revision)
        self.append({**semantic, "target": R1}, {**semantic, "target": R2})
        change = self.read(self.change)
        records = change.pop("records")
        prefix = yaml.safe_dump(change, allow_unicode=True)
        items = yaml.safe_dump(records, allow_unicode=True, default_flow_style=True).rstrip()
        for ending in ("]", ",]", ", # 末尾コメント\n]", " # コメント内のカンマ,\n]"):
            with self.subTest(ending=ending):
                source = prefix + "records: " + items[:-1] + ending + "\n"
                self.change.write_text(source, encoding="utf-8")
                completion = self.complete()
                self.assertEqual(self.read(self.change)["records"], [*records, completion])
                self.assertTrue(self.change.read_text(encoding="utf-8").startswith(source[:-2]))
                self.assertEqual(self.run_cli("status")["phase"], "完了")
        for command in ("status", "next"):
            action = self.run_cli(command)["next_actions"][0]
            self.assertIn("SKILL.md の定型で報告する", action)
            self.assertIn("冒頭に結論を示す", action)
            self.assertIn(f"次の行動 {action}", self.run_cli(command, human=True))

    def test_completion_rejects_missing_or_inconsistent_evidence(self):
        revision = self.sample()["revision"]
        semantic = self.start_verification(revision)
        self.append({**semantic, "target": R1}, {**semantic, "target": R2})
        completion = self.ready()
        verified = self.read(self.change)
        for field, value in (("revision", "0" * 64), ("implementation", "0" * 64),
                             ("tests", [TEST, "未実行"]), ("semantic_targets", [R1]),
                             ("unresolved", ["未決"]), ("impact_candidates", [TEST])):
            with self.subTest(field=field):
                self.write(self.change, verified)
                self.append_completion_record({**completion, field: value})
                self.ready()
        for field, value in (("actor", " "), ("evidence", ""), ("at", "2026-01-10T12:00:00"),
                             ("pending_confirmations", [{"what": "確認"}])):
            with self.subTest(field=field):
                self.write(self.change, verified)
                self.append_completion_record({**completion, field: value})
                error = self.run_cli("validate", expected=1)["errors"][0]
                self.assertEqual(error["category"], "structure")
                self.assertIn("不正な完了記録を取り除き、完了条件を確認して complete で追記してください", error["message"])
                self.assertNotIn("旧形式", error["message"])
        self.write(self.change, verified)
        self.append({**semantic, "target": R2, "result": "fail"})
        self.append_completion_record(completion)
        self.append({**semantic, "target": R2})
        self.ready()
        self.complete()
        self.assertEqual(self.run_cli("status")["phase"], "完了")

    def test_stale_template_cannot_bypass_current_sources(self):
        revision = self.sample()["revision"]
        semantic = self.start_verification(revision)
        self.append({**semantic, "target": R1}, {**semantic, "target": R2})
        preview = self.ready()
        verified = self.read(self.change)
        req = self.read(self.req)
        test = self.req.with_name(f"{TEST}.yaml")
        original = self.read(test)
        child = test.with_name("TEST-COUNT-002.yaml")
        for case, reason in (("question", "未決事項"), ("impact", "TEST-COUNT-002"),
                             ("deleted", "検証エラー"), ("verification", "未充足")):
            with self.subTest(case=case):
                self.write(self.change, verified)
                self.write(self.req, req)
                self.write(test, original)
                child.unlink(missing_ok=True)
                if case == "question":
                    self.write(self.req, {**req, "open_questions": ["追加の質問"]})
                elif case == "impact":
                    self.write(child, {**original, "id": child.stem})
                elif case == "deleted":
                    test.unlink()
                else:
                    self.append({**semantic, "target": R1, "result": "fail"})
                blocked = self.complete(expected=1)
                self.assertIn(reason, blocked["stop_reasons"][0])
                self.append({**preview, "completion_digest": "0" * 64})
                unit = self.run_cli("status", expected=int(case == "deleted"))
                self.assertNotEqual(unit["phase"], "完了")
                self.assertNotIn("completion_template", unit)

    def test_completion_binds_implementation_paths_and_contents(self):
        revision = self.sample()["revision"]
        semantic = self.start_verification(revision)
        self.append({**semantic, "target": R1}, {**semantic, "target": R2})
        preview = self.ready()
        verified = self.read(self.change)
        (self.root / "other.py").write_bytes((self.root / "code.py").read_bytes())
        impl = next(r for r in verified["records"] if r["type"] == "implementation")
        impl["files"] = ["other.py"]
        impl["bindings"][0]["path"] = "other.py"
        next(r for r in verified["records"] if r["type"] == "boundary")["files"] = ["other.py"]
        self.write(self.change, verified)
        self.complete(expected=1)
        self.assertNotEqual(self.run_cli("status")["implementation_version"], preview["implementation"])
        for files in ([{"path": "other.py", "hash": preview["implementation_files"][0]["hash"]}],
                      preview["implementation_files"]):
            with self.subTest(files=files):
                record = {**preview, "implementation_files": files}
                record["completion_digest"] = completion_digest("count", verified["records"], record)
                self.write(self.change, verified)
                self.append(record)
                self.assertEqual(self.run_cli("next")["phase"], "検証")

    def test_completion_requires_order_and_approval_time(self):
        revision = self.sample()["revision"]
        semantic = self.start_verification(revision)
        self.append({**semantic, "target": R1}, {**semantic, "target": R2})
        preview = self.ready()
        change = self.read(self.change)
        interview, review, shown, approval, boundary, impl, *checks = change["records"]
        for sequence, phase in (([shown, approval, review, impl], "承認"),
                                ([review, impl, shown, approval], "実装"),
                                ([review, approval, shown, impl], "作成")):
            with self.subTest(phase=phase):
                records = [interview, *sequence, *checks]
                record = {**preview, "completion_digest": completion_digest("count", records, preview)}
                self.write(self.change, {**change, "records": [*records, record]})
                unit = self.run_cli("status", expected=int(phase == "作成"))
                self.assertEqual(unit["phase"], phase)
                self.assertNotIn("completion_template", unit)
                self.complete(expected=1)
        self.write(self.change, change)
        early = "2026-01-01T08:59:59+09:00"
        blocked = self.complete(at=early, expected=1)
        self.assertIn("承認日時", blocked["stop_reasons"][0])
        record = {**preview, "at": early}
        record["completion_digest"] = completion_digest("count", change["records"], record)
        self.append(record)
        self.assertEqual(self.run_cli("status")["phase"], "検証")
        self.complete(at="2026-01-01T09:00:00+09:00")

    def test_reapproval_preserves_first_approval_priority(self):
        revision = self.sample()["revision"]
        self.append(self.review(revision), *self.approval(revision))
        path, child = self.add_child_test()
        extra = self.run_cli("status")["changes"][1]
        child["records"].extend([self.review(extra["revision"]),
                                 *self.approval(extra["revision"], "2026-01-02T00:00:00Z")])
        self.write(path, child)
        self.assertIn("完了待ち（count）", self.run_cli("next")["changes"][1]["stop_reasons"][0])
        self.write(self.req, {**self.read(self.req), "title": "再承認"})
        parent, extra = self.run_cli("status")["changes"]
        self.assertEqual(parent["phase"], "作成")
        child["records"].extend([self.review(extra["revision"]),
                                 *self.approval(extra["revision"], "2026-01-03T00:00:00Z")])
        self.write(path, child)
        self.append(*({"type": "impact", "target": key, "revision": parent["revision"],
                       "basis": basis, "actor": "依頼者",
                       "action": "defer", "reason": "別の変更で扱う"} for key, basis in parent["impact_basis"].items()),
                    self.review(parent["revision"], parent["impact_basis"]),
                    *self.approval(parent["revision"], "2026-01-04T00:00:00Z"))
        parent, extra = self.run_cli("next")["changes"]
        self.assertEqual((parent["phase"], extra["phase"]), ("実装", "承認"))
        self.assertIn("完了待ち（count）", extra["stop_reasons"][0])
        before = path.read_bytes()
        blocked = self.complete("extra", expected=1)
        self.assertIn("完了待ち（count）", blocked["stop_reasons"][0])
        self.assertEqual(before, path.read_bytes())

    def test_unreserved_overlap_does_not_block_presentation_or_reverse_guidance(self):
        self.sample()
        base = self.read(self.change)
        self.change.unlink()
        first, last = "POL-COUNT-001", "POL-COUNT-002"
        policy = self.req.with_name(f"{first}.yaml")
        self.write(policy.with_name(f"{last}.yaml"), {**self.read(policy), "id": last})
        req = self.read(self.req)
        req["upstream"].append({"relation": "governed_by", "id": last})
        self.write(self.req, req)
        base["base_revision"] = self.run_cli("build")["project_revision"]
        for key in (first, REQ, last):
            path = self.req.with_name(f"{key}.yaml")
            self.write(path, {**self.read(path), "title": f"{key}の更新"})
        for ident, target in (("first", first), ("middle", REQ), ("z", last)):
            self.change = self.change.with_name(f"{ident}.yaml")
            self.write(self.change, {**base, "id": ident, "kind": "change",
                                     "targets": {"add": [], "update": [target], "delete": []}})
            unit = next(u for u in self.run_cli("status")["changes"] if u["id"] == ident)
            self.defer_impacts(unit)
            self.append(self.review(unit["revision"], unit["impact_basis"]))
            if ident == "first":
                self.run_cli("request", ident)

        for expected in (["first"], ["first", "z"]):
            for command in ("status", "next"):
                first_unit, middle, z = self.run_cli(command)["changes"]
                self.assertTrue(first_unit["can_approve"])
                self.assertNotIn("can_request", middle)
                self.assertTrue(z["can_request"])
                for unit in (first_unit, z):
                    self.assertNotIn("predecessor_guidance", unit)
                    self.assertNotIn("完了待ち", "".join(unit["stop_reasons"]))
                names = "、".join(expected)
                self.assertIn(f"完了待ち（{names}）", middle["stop_reasons"][0])
                self.assertIn(f"{names} の完了を待ち", middle["next_actions"][0])
                entries = middle["predecessor_guidance"]
                self.assertEqual([entry["change"] for entry in entries], expected)
                for entry in entries:
                    self.assertEqual(entry["order"][-2:], [f"{entry['change']}の実装・検証・完了記録",
                                                          "middleの提示・承認"])
            if expected == ["first"]:
                self.run_cli("request", "z")

    def test_overlap_waits_follow_reservations_for_every_id_order(self):
        project = Project(self.root)
        scopes = (["P1"], ["P1", "P2"], ["P2", "P3"], ["P3"])
        for ids in permutations("abcd"):
            with self.subTest(ids=ids):
                units = {}
                for ident, scope in zip(ids, scopes):
                    project.changes[ident] = {"id": ident, "kind": "change",
                                              "targets": {"add": [], "update": scope, "delete": []}}
                    units[ident] = {**stage("承認"), "id": ident, "revision": ident,
                                    "can_request": True, "impact_decisions": {}}
                waits = serialize(project, list(units.values()), {ident: [] for ident in ids})
                for ident, unit in units.items():
                    origins = set(waits[ident])
                    self.assertEqual(unit.get("can_request", False), not origins)
                    if origins:
                        self.assertIn(f"完了待ち（{'、'.join(sorted(origins))}）", unit["stop_reasons"][0])
                    for other, wait in waits[ident].items():
                        self.assertEqual(wait.release, "完了")
                        self.assertLess(other, ident)
                        self.assertTrue(units[other]["can_request"])
                        self.assertFalse(waits[other])

    def test_overlap_wait_drops_partial_summary_when_returning_to_approval(self):
        project = Project(self.root)
        units = {}
        for ident in ("first", "second"):
            project.changes[ident] = {"id": ident, "kind": "change",
                                      "targets": {"add": [], "update": ["P1"], "delete": []}}
            units[ident] = {**stage("検証"), "id": ident, "revision": ident, "impact_decisions": {},
                            "partial_summary": [{"reason": "evidence_gap"}]}
        serialize(project, list(units.values()), {ident: [] for ident in units})
        self.assertEqual(units["second"]["phase"], "承認")
        self.assertNotIn("partial_summary", units["second"])
        self.assertIn("partial_summary", units["first"])

    def test_waiting_approval_reserves_its_entire_scope(self):
        self.sample()
        base = self.read(self.change)
        self.change.unlink()
        policy = self.req.with_name("POL-COUNT-001.yaml")
        extra = "POL-COUNT-002"
        self.write(policy.with_name(f"{extra}.yaml"), {**self.read(policy), "id": extra})
        for day, (ident, targets) in enumerate((("first", [TEST]), ("middle", [TEST, extra]),
                                                ("last", [extra])), 1):
            self.change = self.change.with_name(f"{ident}.yaml")
            self.write(self.change, {**base, "id": ident, "targets": {**base["targets"], "add": targets}})
            unit = next(u for u in self.run_cli("status")["changes"] if u["id"] == ident)
            self.append(self.review(unit["revision"]), *self.approval(unit["revision"], at=f"2026-01-0{day}T00:00:00Z", ident=ident))
        for phase in ("承認", "聞き取り"):
            units = {u["id"]: u for u in self.run_cli("next")["changes"]}
            self.assertEqual(units["first"]["phase"], "実装")
            self.assertEqual(units["middle"]["phase"], phase)
            self.assertEqual(units["last"]["phase"], "承認")
            self.assertIn("完了待ち（middle）", units["last"]["stop_reasons"][0])
            self.assertEqual([g["change"] for g in units["last"]["predecessor_guidance"]], ["middle"])
            if phase == "承認":
                self.assertIn("完了待ち（first）", units["middle"]["stop_reasons"][0])
                self.assertEqual([g["change"] for g in units["middle"]["predecessor_guidance"]], ["first"])
                self.change = self.change.with_name("middle.yaml")
                self.append({"type": "question", "topic": "追加の確認"})

    def test_semantic_requires_independent_actor_in_live_and_frozen_verification(self):
        revision = self.sample()["revision"]
        semantic = self.start_verification(revision)
        self.append({**semantic, "target": R1}, {**semantic, "target": R2})
        preview = self.ready()
        self.append({**semantic, "target": R2, "actor": "作成者"})
        self.append_completion_record(preview)
        for result in (self.run_cli("status"), self.complete(expected=1)):
            self.assertEqual(result["phase"], "検証")
            self.assertIn(R2, result["stop_reasons"][0])
            self.assertIn("別の判定者", result["stop_reasons"][0])
            self.assertNotIn("completion_template", result)
        self.append({**semantic, "target": R2})
        self.complete()

    def test_semantic_coverage_and_exceptions(self):
        change = self.sample()
        self.assertEqual(change["semantic_targets"], [R1, R2])
        output = self.run_cli("status", human=True)
        self.assertIn("意味的チェックの受入条件 2件", output)
        self.assertNotIn(R1, output)
        self.assertNotIn(R2, output)
        self.assertEqual(self.run_cli("status")["changes"][0]["semantic_targets"], [R1, R2])
        self.assertNotIn("意味的チェックの受入条件", self.run_cli("next", human=True))
        self.assertNotIn("semantic_targets", self.run_cli("next")["changes"][0])
        revision = change["revision"]
        semantic = self.start_verification(revision)
        output = self.run_cli("status", human=True)
        self.assertIn("意味的チェックの受入条件 2件", output)
        self.assertIn(R1, output)
        self.assertIn(R2, output)
        self.assertNotIn("意味的チェックの受入条件", self.run_cli("next", human=True))
        waiver = {**self.exception(revision, R2), "implementation": semantic["implementation"]}
        self.append({**semantic, "target": R1}, {**semantic, "target": "空文字"}, waiver)
        result = self.run_cli("status")
        self.assertEqual(result["phase"], "検証")
        self.assertIn(R2, result["stop_reasons"][0])
        for outcome in ("partial", "fail", "unknown"):
            with self.subTest(outcome=outcome):
                self.append({**semantic, "target": R2, "result": outcome})
                self.ready()
        for invalid in ({"expires": "2000-01-01"}, {"revision": "0" * 64}):
            self.append({**waiver, **invalid})
            self.assertEqual(self.run_cli("status")["phase"], "検証")
        self.append(waiver, {**semantic, "target": R2, "result": "error"})
        self.assertEqual(self.run_cli("status")["phase"], "検証")
        self.append({**semantic, "target": R2}, {**semantic, "target": R1, "result": "fail"})
        self.assertEqual(self.run_cli("status")["phase"], "検証")

    def test_partial_reason_recorded_and_summarized_by_kind(self):
        revision = self.sample()["revision"]
        semantic = self.start_verification(revision)
        common = ("count", "--revision", revision, "--implementation", semantic["implementation"],
                  "--target", R1, "--actor", "判定者", "--evidence", "確認結果")
        before = len(self.read(self.change)["records"])
        rejected = self.run_cli("semantic", *common, "--result", "partial", expected=2)
        self.assertIn("--partial-reason", rejected["message"])
        rejected = self.run_cli("semantic", *common, "--result", "pass",
                                "--partial-reason", "evidence_gap", expected=2)
        self.assertIn("partial のときだけ", rejected["message"])
        self.assertEqual(len(self.read(self.change)["records"]), before)

        recorded = self.run_cli("semantic", *common, "--result", "partial",
                                "--partial-reason", "evidence_gap")
        self.assertEqual(recorded["record"]["partial_reason"], "evidence_gap")
        # 種類が無い既存記録も読め、種類未記録として数える。
        self.append({**semantic, "target": R2, "result": "partial"})
        result = self.run_cli("status")
        self.assertEqual(result["phase"], "検証")
        summary = result["changes"][0]["partial_summary"]
        self.assertEqual(
            [(entry["reason"], entry["label"], entry["count"], entry["pending_targets"],
              entry["accepted_targets"]) for entry in summary],
            [("evidence_gap", "証拠不足", 1, [R1], []), (None, "種類未記録", 1, [R2], [])])
        self.assertEqual(self.run_cli("next")["changes"][0]["partial_summary"], summary)
        self.assertTrue(any("partialが2件残っています（証拠不足1件、種類未記録1件）" in reason
                            for reason in result["stop_reasons"]))
        self.assertTrue(any(R1 in reason and "partial、証拠不足" in reason
                            for reason in result["stop_reasons"]))
        self.assertTrue(any("partial（証拠不足1件）" in action and "追加確認" in action
                            for action in result["next_actions"]))
        self.assertTrue(any("partial（種類未記録1件）" in action and "--partial-reason" in action
                            for action in result["next_actions"]))
        human = self.run_cli("status", human=True)
        self.assertIn(f"partial内訳　証拠不足1件（残り1件 {R1}）", human)
        self.assertIn(f"partial内訳　種類未記録1件（残り1件 {R2}）", human)

        for reason, label, action in (("implementation_gap", "実装未達", "実装を修正"),
                                      ("rejudgeable", "再判定可能", "証拠を読み直し")):
            with self.subTest(reason=reason):
                self.append({**semantic, "target": R1, "result": "partial", "partial_reason": reason})
                entry = self.run_cli("status")["changes"][0]["partial_summary"][0]
                self.assertEqual((entry["reason"], entry["label"]), (reason, label))
                self.assertIn(action, entry["next_action"])
        self.append({**semantic, "target": R1, "result": "partial", "partial_reason": "evidence_gap"})

        waiver = {**self.exception(revision, R1), "implementation": semantic["implementation"]}
        self.append(waiver)
        result = self.run_cli("status")
        summary = result["changes"][0]["partial_summary"]
        self.assertEqual(summary[0]["accepted_targets"], [R1])
        self.assertEqual(summary[0]["pending_targets"], [])
        # 収束前は受け入れ済みの種類でも完了記録を促さない。
        self.assertIn("検証が収束してから", summary[0]["next_action"])
        self.assertTrue(any("partialが1件残っています（種類未記録1件）" in reason
                            for reason in result["stop_reasons"]))
        self.assertFalse(any("partial（証拠不足" in action for action in result["next_actions"]))
        # 同じ種類で例外の適用が分かれる場合、人向け内訳で対象を区別できる。
        self.append({**semantic, "target": R2, "result": "partial", "partial_reason": "evidence_gap"})
        human = self.run_cli("status", human=True)
        self.assertIn(f"partial内訳　証拠不足2件（残り1件 {R2}、例外で受け入れ済み1件 {R1}）", human)
        self.append({**semantic, "target": R2, "result": "partial"})

        self.append({**self.exception(revision, R2), "implementation": semantic["implementation"]})
        result = self.run_cli("status")
        self.assertIn("completion_template", result["changes"][0])
        self.assertTrue(any("例外として残すpartial（証拠不足1件、種類未記録1件）" in action
                            for action in result["next_actions"]))
        self.assertFalse(any("partialが" in reason and "残っています" in reason
                             for reason in result["stop_reasons"]))
        self.assertTrue(all("完了記録を残す" in entry["next_action"]
                            and "収束してから" not in entry["next_action"]
                            for entry in result["changes"][0]["partial_summary"]))
        # 別の変更単位の検証エラーで収束が崩れたら、完了記録を促さない。
        broken = self.change.with_name("broken.yaml")
        self.write(broken, {"id": "broken"})
        unit = self.run_cli("status", expected=1)["changes"][0]
        self.assertFalse(unit["converge"]["ready"])
        self.assertEqual(
            [(entry["reason"], entry["count"], entry["targets"], entry["accepted_targets"],
              entry["pending_targets"]) for entry in unit["partial_summary"]],
            [("evidence_gap", 1, [R1], [R1], []), (None, 1, [R2], [R2], [])])
        self.assertTrue(all("検証が収束してから" in entry["next_action"]
                            for entry in unit["partial_summary"]))
        broken.unlink()
        self.complete()

        base = {**semantic, "target": R1, "result": "partial"}
        validate_record(base, {})
        validate_record({**base, "partial_reason": "evidence_gap"}, {})
        with self.assertRaises(ValueError):
            validate_record({**base, "result": "pass", "partial_reason": "evidence_gap"}, {})
        with self.assertRaises(ValueError):
            validate_record({**base, "partial_reason": "unknown_reason"}, {})

    def test_exception_candidates_listed_and_accepted_together(self):
        self.sample()
        pending = {"what": "実機確認", "owner": "依頼者", "evidence": "操作結果",
                   "blocks": "完了", "due": "2099-01-01", "target": R2}
        self.write(self.req, {**self.read(self.req), "pending_confirmations": [pending]})
        revision = self.run_cli("status")["revision"]
        semantic = self.start_verification(revision)
        self.append({**semantic, "target": R1, "result": "partial",
                     "partial_reason": "evidence_gap", "evidence": "境界値が未確認"},
                    {**semantic, "target": R2, "result": "unknown", "evidence": "実機で未確認"})
        result = self.run_cli("status")
        candidates = result["changes"][0]["exception_candidates"]
        self.assertEqual(
            [(c["target"], c["result"], c["partial_reason"], c["label"], c["evidence"],
              c["impact"], c["expires_proposal"]) for c in candidates],
            [(R1, "partial", "evidence_gap", "証拠不足", "境界値が未確認", "要記入", None),
             (R2, "unknown", None, "不明", "実機で未確認", "要記入", "2099-01-01")])
        self.assertIn("依頼者または承認者と決める", candidates[0]["expires_note"])
        self.assertEqual(self.run_cli("next")["changes"][0]["exception_candidates"], candidates)
        self.assertTrue(any("例外候補2件" in action and "受け入れを見送って修正・追加確認に戻す" in action
                            and "判断がない間はexception記録を作らない" in action
                            for action in result["next_actions"]))
        self.assertTrue(all("handover_note" not in c for c in candidates))
        self.assertTrue(all("confirmation_due_missing" not in c for c in candidates))
        self.assertIn("対応する確認待ちの期限 2099-01-01 を案とする", candidates[1]["expires_note"])
        human = self.run_cli("status", human=True)
        self.assertIn(f"例外候補　{R1}　証拠不足　未確認内容 境界値が未確認　影響 要記入"
                      "　期限の案 依頼者または承認者と決める", human)
        self.assertIn(f"例外候補　{R2}　不明　未確認内容 実機で未確認　影響 要記入"
                      "　期限の案 2099-01-01", human)
        # 判断がない間は受け入れを捏造せず、記録を作らない。
        self.assertFalse(any(r["type"] == "exception" for r in self.read(self.change)["records"]))
        # まとめて受け入れる場合は、同じ受入者・理由・影響・期限で topic ごとに記録する。
        shared = {"actor": "依頼者", "reason": "未確認範囲を受け入れる", "impact": "境界値と実機の未確認",
                  "revision": revision, "implementation": semantic["implementation"],
                  "expires": "2099-01-01"}
        self.append({"type": "exception", "topic": R1, **shared},
                    {"type": "exception", "topic": R2, **shared})
        result = self.run_cli("status")
        self.assertNotIn("exception_candidates", result["changes"][0])
        completion = self.ready()
        self.assertCountEqual([e["topic"] for e in completion["exceptions"]], [R1, R2])
        recorded = [r for r in self.read(self.change)["records"] if r["type"] == "exception"]
        self.assertTrue(all(r["actor"] == "依頼者" and r["reason"] == "未確認範囲を受け入れる"
                            and r["impact"] == "境界値と実機の未確認"
                            and r["expires"] == "2099-01-01" for r in recorded))
        self.complete()

    def test_exception_candidates_accepted_individually(self):
        revision = self.sample()["revision"]
        semantic = self.start_verification(revision)
        self.append({**semantic, "target": R1, "result": "partial",
                     "partial_reason": "evidence_gap", "evidence": "境界値が未確認"},
                    {**semantic, "target": R2, "result": "fail", "evidence": "上限を拒否する"})
        candidates = self.run_cli("status")["changes"][0]["exception_candidates"]
        self.assertEqual([(c["target"], c["label"]) for c in candidates],
                         [(R1, "証拠不足"), (R2, "未充足")])
        # 個別に分ける場合は、topic ごとに理由・影響・期限を分けて記録する。
        self.append({**self.exception(revision, R1), "implementation": semantic["implementation"],
                     "reason": "証拠不足を受け入れる", "impact": "境界値の未確認", "expires": "2099-01-01"},
                    {**self.exception(revision, R2), "implementation": semantic["implementation"],
                     "reason": "未達を受け入れる", "impact": "上限の拒否", "expires": "2099-06-01"})
        completion = self.ready()
        self.assertCountEqual([e["topic"] for e in completion["exceptions"]], [R1, R2])
        by_topic = {r["topic"]: r for r in self.read(self.change)["records"]
                    if r["type"] == "exception"}
        self.assertEqual(by_topic[R1]["impact"], "境界値の未確認")
        self.assertEqual(by_topic[R2]["impact"], "上限の拒否")
        self.assertEqual(by_topic[R1]["expires"], "2099-01-01")
        self.assertEqual(by_topic[R2]["expires"], "2099-06-01")
        self.complete()

    def test_exception_candidate_handover_note_for_implementation_gap(self):
        self.sample()
        pending = {"what": "実機確認", "owner": "依頼者", "evidence": "操作結果",
                   "blocks": "完了", "due": "2099-01-01", "target": R2}
        self.write(self.req, {**self.read(self.req), "pending_confirmations": [pending]})
        revision = self.run_cli("status")["revision"]
        semantic = self.start_verification(revision)
        self.append({**semantic, "target": R1},
                    {**semantic, "target": R2, "result": "partial",
                     "partial_reason": "implementation_gap", "evidence": "上限を拒否する"})
        result = self.run_cli("status")
        candidates = result["changes"][0]["exception_candidates"]
        self.assertEqual([c["target"] for c in candidates], [R2])
        self.assertIn("実機確認待ちとして引き継げない", candidates[0]["handover_note"])
        self.assertIn("期限の案をそのまま使って受け入れを記録しても完了できない",
                      candidates[0]["handover_note"])
        self.assertEqual(self.run_cli("next")["changes"][0]["exception_candidates"], candidates)
        self.assertTrue(any("実機確認待ちとして引き継げない" in action
                            and "受け入れを見送って" in action
                            for action in result["next_actions"]))
        human = self.run_cli("status", human=True)
        self.assertIn("受け入れを見送って修正・追加確認に戻す選択肢もある", human)
        self.assertIn("実機確認待ちとして引き継げない", human)

    def test_exception_candidate_due_missing_guidance(self):
        self.sample()
        pending = {"what": "実機確認", "owner": "依頼者", "evidence": "操作結果",
                   "blocks": "完了", "target": R2}
        self.write(self.req, {**self.read(self.req), "pending_confirmations": [pending]})
        revision = self.run_cli("status")["revision"]
        semantic = self.start_verification(revision)
        self.append({**semantic, "target": R1, "result": "partial",
                     "partial_reason": "evidence_gap", "evidence": "境界値が未確認"},
                    {**semantic, "target": R2, "result": "unknown", "evidence": "実機で未確認"})
        result = self.run_cli("status")
        candidates = result["changes"][0]["exception_candidates"]
        by_target = {c["target"]: c for c in candidates}
        # 対応する確認待ちがない候補の案内は従来どおりで、印も付かない。
        self.assertEqual(by_target[R1]["expires_note"], "期限は依頼者または承認者と決める")
        self.assertNotIn("confirmation_due_missing", by_target[R1])
        # 対象ID付き確認待ちで due がない候補は、記入先まで案内する。
        self.assertTrue(by_target[R2]["confirmation_due_missing"])
        self.assertIsNone(by_target[R2]["expires_proposal"])
        self.assertIn("決めた期限は確認待ちの due にも記入し、例外の expires と同日にする",
                      by_target[R2]["expires_note"])
        self.assertIn("expires にだけ記録すると完了判定で止まる", by_target[R2]["expires_note"])
        self.assertEqual(self.run_cli("next")["changes"][0]["exception_candidates"], candidates)
        self.assertTrue(any("うち1件は確認待ちに期限 due がないため" in action
                            and "決めた期限は確認待ちの due にも記入し" in action
                            and "例外の expires と同日にする" in action
                            for action in result["next_actions"]))
        human = self.run_cli("status", human=True)
        candidate_lines = [line for line in human.splitlines()
                           if line.startswith("例外候補　SPEC-")]
        by_line = {line.split("　")[1]: line for line in candidate_lines}
        self.assertIn("決めた期限は確認待ちの due にも記入し、例外の expires と同日にする",
                      by_line[R2])
        self.assertNotIn("決めた期限は確認待ちの due にも記入し", by_line[R1])
        # ヘルプと検証の文書にも同じ扱いが書かれている。
        for command in ("status", "next"):
            self.assertIn("confirmation_due_missing", self.run_cli("help", command, human=True))
        guide = (SKILL / "references" / "verification.md").read_text()
        self.assertIn("confirmation_due_missing", guide)
        self.assertIn("決めた期限を確認待ちの `due` にも記入し、例外の `expires` と同日にする", guide)

    def test_ready_with_stale_outputs_only_needs_completion_record(self):
        revision = self.sample()["revision"]
        self.run_cli("build")
        semantic = self.start_verification(revision)
        self.append({**semantic, "target": R1}, {**semantic, "target": R2})
        for command in ("status", "next"):
            result = self.run_cli(command)
            self.assertTrue(result["converge"]["ready"])
            self.assertEqual(result["generated_state"], "stale")
            self.assertEqual(result["stop_reasons"], ["完了記録（completion）がありません。"])
            output = self.run_cli(command, human=True)
            self.assertIn("収束チェック　完了可能（complete で完了記録を残してください）", output)
            self.assertNotIn("停止理由", output)
            self.assertIn("生成物 stale", output)
            self.assertIn("現在の正本・実装・検証記録を直接照合", output)
            self.assertIn("生成物が古くても完了できます", output)
        self.complete()

    def test_ready_shows_completion_evidence_mismatch(self):
        revision = self.sample()["revision"]
        semantic = self.start_verification(revision)
        self.append({**semantic, "target": R1}, {**semantic, "target": R2})
        self.append_completion_record({**self.ready(), "tests": [TEST, "未実行"]})
        for command in ("status", "next"):
            with self.subTest(command=command):
                output = self.run_cli(command, human=True)
                self.assertIn("収束チェック　完了可能", output)
                self.assertIn("停止理由 完了記録（completion）と証拠が一致しません。", output)

    def test_converge_check_bundles_blockers_and_exceptions(self):
        revision = self.sample()["revision"]
        semantic = self.start_verification(revision)
        self.append({**semantic, "target": R1}, {**semantic, "target": R2, "result": "partial"})
        result = self.run_cli("status")
        self.assertEqual(result["phase"], "検証")
        self.assertFalse(result["converge"]["ready"])
        self.assertTrue(any(R2 in blocker and "未充足" in blocker
                            for blocker in result["converge"]["blockers"]))
        self.assertEqual(result["converge"]["exceptions"], [])
        self.assertEqual(self.run_cli("next")["changes"][0]["converge"], result["converge"])
        human = self.run_cli("status", human=True)
        self.assertIn("収束チェック　ズレ1件", human)
        self.complete(expected=1)

        waiver = {**self.exception(revision, R2), "implementation": semantic["implementation"]}
        self.append(waiver)
        result = self.run_cli("status")
        self.assertEqual(result["converge"], {"ready": True, "blockers": [], "exceptions": [R2]})
        self.assertEqual(self.run_cli("next")["changes"][0]["converge"], result["converge"])
        human = self.run_cli("status", human=True)
        for command in ("status", "next"):
            output = self.run_cli(command, human=True)
            self.assertIn("収束チェック　完了可能（complete で完了記録を残してください）", output)
        self.assertIn(f"例外として残すズレ {R2}", human)
        completion = self.complete()
        self.assertEqual([item["topic"] for item in completion["exceptions"]], [R2])

        guide = (SKILL / "references" / "verification.md").read_text()
        for term in ("完了前の収束チェック（converge）", "仕様側のズレ", "実装側の未追随", "証拠不足",
                     "判断・確認の残り", "例外として残す", "再承認", "check --after", "expires",
                     "実装で決めた境界条件を洗い出し、仕様へ戻すべきものが仕様文に書かれていること",
                     "入力の解決基準", "拒否する条件", "例外として扱う条件",
                     "仕様へ戻す", "戻さない", "分け方に迷う境界条件は、実装詳細として落とさず",
                     "依頼者の回答を待つ間は、機械判定が `ready` でも完了を保留し、「判断・確認の残り」として扱う",
                     "隠しファイルやシンボリックリンク経由の画像を対象にするか拒否するかは",
                     "作成へ戻して仕様文へ追記し、生成物を再生成する",
                     "洗い出した一覧と振り分けの結果は、戻さないと判断した理由も含めて、検証の証拠に残す"):
            self.assertIn(term, guide)
        skill = (SKILL / "SKILL.md").read_text()
        self.assertIn("実装レビュー・意味的チェック → 収束チェック → 完了", skill)
        self.assertIn("仕様と実装のズレが残っていないかの最終確認", skill)

    def test_semantic_exception_after_code_change(self):
        revision = self.sample()["revision"]
        semantic = self.start_verification(revision)
        waiver = self.exception(revision, R2)
        self.append({**semantic, "target": R1}, {**semantic, "target": R2, "result": "fail"}, waiver)
        self.assertEqual(self.run_cli("status")["phase"], "検証")
        self.append({**waiver, "implementation": semantic["implementation"]})
        self.ready()

        (self.root / "code.py").write_text("# Implements: SPEC-COUNT-001\npass\n")
        new = self.record_verification(revision)
        self.assertNotEqual(new["implementation"], semantic["implementation"])
        self.append({**new, "target": R1}, {**new, "target": R2, "result": "partial"})
        result = self.run_cli("status")
        self.assertEqual(result["phase"], "検証")
        self.assertIn(R2, result["stop_reasons"][0])
        self.append({**waiver, "implementation": new["implementation"]})
        self.ready()

    def test_semantic_scope_and_fallback(self):
        self.sample()
        data = self.read(self.change)
        data["targets"]["add"] = [TEST]
        self.write(self.change, data)
        with_spec = self.run_cli("status")
        self.assertEqual(with_spec["semantic_targets"], [R1, R2])
        self.write(self.change, {**data, "proposal": "提案の変更"})
        self.assertEqual(self.run_cli("status")["revision"], with_spec["revision"])
        data["targets"]["add"] = ["POL-COUNT-001"]
        self.write(self.change, data)
        result = self.run_cli("status")
        self.assertEqual(result["semantic_targets"], ["count"])
        self.defer_impacts(result)
        semantic = self.start_verification(result["revision"], result["semantic_targets"], impact_basis=result["impact_basis"])
        self.append({**semantic, "target": R1})
        self.assertEqual(self.run_cli("status")["phase"], "検証")
        self.append({**semantic, "target": "count"})
        self.complete()

    def test_proposal_change_requires_new_approval_and_semantic_pass_without_spec(self):
        self.sample()
        change = self.read(self.change)
        change["targets"]["add"] = ["POL-COUNT-001"]
        self.write(self.change, change)
        original = self.run_cli("status")
        self.defer_impacts(original)
        passed = self.start_verification(original["revision"], ["count"], impact_basis=original["impact_basis"])
        self.append({**passed, "target": "count"})
        self.ready()
        inputs = self.run_cli("status")["test_inputs"]

        proposal = "空文字の入力を拒否する。"
        self.write(self.change, {**self.read(self.change), "proposal": proposal})
        changed = self.run_cli("status")
        self.assertNotEqual(changed["revision"], original["revision"])
        self.defer_impacts(changed)
        self.assertIn("再レビュー", self.run_cli("status")["stop_reasons"][0])
        self.run_cli("request", "count", expected=1)
        self.complete(expected=1)

        request = self.request()
        shown = request["record"]
        self.assertEqual(request["delta"]["proposal"], proposal)
        for ref in [shown["digest"], *shown["detail"]]:
            self.assertIn(proposal, (self.root / ref["path"]).read_text(encoding="utf-8"))
        self.assertEqual(self.run_cli("status")["phase"], "承認")
        self.complete(at=None, expected=1)
        self.approve(shown)
        revision = changed["revision"]
        self.append(self.boundary(revision),
                    {"type": "implementation", "revision": revision, "files": ["code.py"], "tests": [TEST],
                     "bindings": self.bindings("POL-COUNT-001"), "semantic_targets": ["count"]})
        renewed = self.record_verification(revision)
        self.assertEqual(renewed["implementation"], passed["implementation"])
        self.assertEqual(self.run_cli("status")["test_inputs"], inputs)
        material = self.run_cli("semantic", "count")["material"]
        self.assertEqual(material["conditions"], {"count": {"proposal": proposal}})
        self.assertIn("count の意味的チェック", self.complete(at=None, expected=1)["stop_reasons"][0])
        self.append({**renewed, "target": "count"})
        self.complete(at=None)
        self.write(self.change, {**self.read(self.change), "proposal": "完了後の変更"})
        self.run_cli("build")
        for path in [self.specs / "spec.html", *self.specs.glob("markdown/changes/*.md")]:
            content = path.read_text(encoding="utf-8")
            self.assertIn("受入条件（変更提案）", content)
            self.assertIn(proposal, content)
            self.assertNotIn("完了後の変更", content)

    def test_duplicate_rule_ids(self):
        self.sample()
        path = self.req.with_name(f"{SPEC}.yaml")
        item = self.read(path)
        item["rules"][1]["id"] = item["rules"][0]["id"]
        self.write(path, item)
        result = self.run_cli("validate", expected=1)
        self.assertEqual(result["phase"], "作成")
        self.assertIn("規則ID", result["errors"][0]["message"])

    def test_exception_keeps_questions_open(self):
        revision = self.sample()["revision"]
        self.append({"type": "interview", "agreed": [], "unresolved": ["対象"]},
                    {"type": "question", "topic": "単位"},
                    self.exception(revision, "対象"), self.exception(revision, "単位"))
        result = self.run_cli("status")
        self.assertEqual(result["phase"], "聞き取り")
        self.assertCountEqual(result["human_decisions"], ["対象", "単位"])
        self.append(*({"type": "decision", "topic": topic, "actor": "依頼者",
                       "outcome": "resolved", "reason": "確定"} for topic in ("対象", "単位")),
                    {"type": "recheck", "topic": "上限"})
        self.assertEqual(self.run_cli("status")["phase"], "作成")
        self.append(self.exception(revision, "上限"))
        self.assertEqual(self.run_cli("status")["phase"], "レビュー")
        self.append({"type": "recheck", "topic": "上限"})
        self.assertEqual(self.run_cli("status")["phase"], "作成")

    def test_impact_basis(self):
        self.sample()
        change = self.read(self.change)
        change["targets"]["add"] = [REQ]
        self.write(self.change, change)
        result = self.run_cli("status")
        self.assertNotIn("impact_basis", self.run_cli("next"))
        self.assertIn(result["impact_basis"][SPEC], self.run_cli("status", human=True))
        self.assertNotIn(result["impact_basis"][SPEC], self.run_cli("next", human=True))
        output = self.run_cli("status", human=True)
        for key in (SPEC, TEST):
            self.assertIn(f"影響候補 {key}", output)
        for command in ("status", "next"):
            self.assertIn("次の行動 停止理由にある確認・判断", self.run_cli(command, human=True))
        decisions = [{"type": "impact", "actor": "依頼者", "target": key, "action": "defer",
                      "revision": result["revision"], "reason": "変更なし", "basis": basis} for key, basis in result["impact_basis"].items()]
        self.append(*decisions)
        self.assertEqual(self.run_cli("status")["phase"], "レビュー")
        spec = self.req.with_name(f"{SPEC}.yaml")
        self.write(spec, {**self.read(spec), "title": "候補の変更"})
        changed = self.run_cli("status")
        self.assertEqual(changed["revision"], result["revision"])
        self.assertEqual(changed["phase"], "作成")
        self.assertIn("要再確認", changed["stop_reasons"][0])
        self.assertEqual(changed["impact_basis"][TEST], result["impact_basis"][TEST])
        self.append({**decisions[0], "basis": changed["impact_basis"][SPEC]})
        self.assertEqual(self.run_cli("status")["phase"], "レビュー")
        self.write(self.req, {**self.read(self.req), "title": "対象の変更"})
        changed = self.run_cli("status")
        self.assertEqual(changed["phase"], "作成")
        self.assertEqual(len(changed["stop_reasons"]), 2)
        self.assertTrue(all("要再確認" in reason for reason in changed["stop_reasons"]))

    def test_review_does_not_waive_existing_impact_decisions(self):
        self.sample()
        change = self.read(self.change)
        change["targets"]["add"] = [REQ]
        self.write(self.change, change)
        unit = self.run_cli("status")
        review = self.review(unit["revision"], unit["impact_basis"])
        self.append(review, *self.approval(unit["revision"]))
        blocked = self.run_cli("next")
        self.assertEqual(blocked["phase"], "作成")
        for key in (SPEC, TEST):
            self.assertTrue(any(key in reason for reason in blocked["human_decisions"]))
        self.req.with_name(f"{TEST}.yaml").unlink()
        blocked = self.run_cli("status")
        self.assertIn(TEST, blocked["impact_candidates"])
        self.assertTrue(any(TEST in reason for reason in blocked["human_decisions"]))
        decisions = {key: {"type": "impact", "target": key, "basis": basis, "actor": "依頼者",
                           "revision": unit["revision"], "action": "defer", "reason": "影響なし"}
                     for key, basis in unit["impact_basis"].items()}
        self.append(*decisions.values())
        self.assertEqual(self.run_cli("status")["phase"], "作成")
        self.append({**decisions[TEST], "basis": blocked["impact_basis"][TEST]})
        self.assertEqual(self.run_cli("status")["phase"], "実装")

    def test_removed_impact_basis_through_completion(self):
        completion = self.check_removed_impact(after_review=False)
        change = self.read(self.change)
        incomplete = {**completion, "impact_candidates": [], "impact_basis": {}}
        self.assertIn("影響候補", completion_problem(change["records"][:-1], incomplete, change))

    def test_removed_impact_decided_after_review(self):
        self.check_removed_impact(after_review=True)

    def test_legacy_impact_rejected_even_after_child_deletion(self):
        self.sample()
        revision = self.run_cli("status")["revision"]
        semantic = self.start_verification(revision)
        self.append({**semantic, "target": R1}, {**semantic, "target": R2})
        child = "TEST-COUNT-002"
        path = self.req.with_name(f"{child}.yaml")
        self.write(path, {**self.read(self.req.with_name(f"{TEST}.yaml")), "id": child})
        unit = self.run_cli("status")
        self.assertEqual(unit["revision"], revision)
        decision = {"type": "impact", "target": child, "actor": "依頼者", "action": "defer",
                    "reason": "影響なし", "revision": revision, "basis": unit["impact_basis"][child]}
        verified = self.read(self.change)
        for missing in (("revision",), ("basis",), ("revision", "basis")):
            with self.subTest(missing=missing):
                self.write(self.change, verified)
                self.append({key: value for key, value in decision.items() if key not in missing})
                error = self.run_cli("validate", expected=1)["errors"][0]
                self.assertEqual(error["category"], "structure")
                self.assertIn(missing[0], error["message"])
                self.assertIn("現行形式", error["message"])
        self.write(self.change, verified)
        self.append({key: value for key, value in decision.items() if key != "revision"})
        path.unlink()
        for result in (self.run_cli("status", expected=1), self.run_cli("next", expected=1),
                       self.complete(expected=1)):
            self.assertIn("revision", result["errors"][0]["message"])
            self.assertNotIn("completion_template", result["changes"][0])

    def test_legacy_impact_decisions_rejected_inside_completion(self):
        self.sample()
        change = self.read(self.change)
        change["targets"]["add"] = [SPEC]
        self.write(self.change, change)
        unit = self.run_cli("status")
        decision = {"type": "impact", "target": TEST, "actor": "依頼者", "action": "defer",
                    "reason": "影響なし", "revision": unit["revision"], "basis": unit["impact_basis"][TEST]}
        self.append(decision)
        semantic = self.start_verification(unit["revision"], impact_basis=unit["impact_basis"])
        self.append({**semantic, "target": R1}, {**semantic, "target": R2})
        completion = self.ready()
        change = self.read(self.change)
        for field in ("basis", "revision"):
            with self.subTest(field=field):
                self.write(self.change, change)
                incomplete = decision.copy()
                del incomplete[field]
                self.append_completion_record({**completion, "impact_decisions": {TEST: incomplete}})
                error = self.run_cli("validate", expected=1)["errors"][0]
                self.assertIn(f"impact_decisions.{TEST}", error["message"])
                self.assertIn(field, error["message"])
                self.assertIn("complete", error["message"])

    def check_removed_impact(self, *, after_review):
        self.sample()
        change = self.read(self.change)
        change["targets"]["add"] = [SPEC, TEST]
        self.write(self.change, change)
        child = "TEST-COUNT-002"
        path = self.req.with_name(f"{child}.yaml")
        item = {**self.read(self.req.with_name(f"{TEST}.yaml")), "id": child}
        if after_review:
            revision = self.run_cli("status")["revision"]
            semantic = self.start_verification(revision)
            self.append({**semantic, "target": R1}, {**semantic, "target": R2})
            self.ready()
        self.write(path, item)
        unit = self.run_cli("status")
        decision = {"type": "impact", "target": child, "revision": unit["revision"],
                    "basis": unit["impact_basis"][child],
                    "actor": "依頼者", "action": "defer", "reason": "影響なし"}
        if after_review:
            self.assertEqual(unit["revision"], revision)
        self.append(decision)
        if after_review:
            self.append(self.plan(self.run_cli("status")["changes"][0]))
        if not after_review:
            semantic = self.start_verification(unit["revision"], impact_basis=unit["impact_basis"])
            self.append({**semantic, "target": R1}, {**semantic, "target": R2})
        self.ready()
        self.write(path, {**item, "upstream": [{"relation": "verifies", "id": REQ}]})
        for state in ("リンク解除", "削除"):
            if state == "削除":
                path.unlink()
            blocked = self.run_cli("status")
            self.assertEqual(blocked["phase"], "作成")
            self.assertEqual(blocked["revision"], unit["revision"])
            self.assertIn(child, blocked["impact_candidates"])
            basis = blocked["impact_basis"][child]
            self.assertNotEqual(basis, decision["basis"])
            self.assertEqual(blocked["impact_removed"][child], state)
            self.assertIn(state, blocked["stop_reasons"][0])
            next_unit = self.run_cli("next")["changes"][0]
            self.assertNotIn("impact_basis", next_unit)
            self.assertIn(basis, self.run_cli("status", human=True))
            self.assertNotIn(basis, self.run_cli("next", human=True))
            self.complete(expected=1)
            decision = {**decision, "basis": basis}
            self.append(decision)
            self.append(self.plan(self.run_cli("status")["changes"][0]))
            self.assertEqual(self.ready()["impact_basis"][child], basis)
        completion = self.complete()
        self.assertEqual(completion["impact_basis"][child], basis)
        self.assertEqual(completion["impact_decisions"][child], decision)
        completed = self.run_cli("status")["changes"][0]
        self.assertEqual(completed["phase"], "完了")
        self.assertEqual(completed["impact_decisions"][child], decision)
        return completion

    def test_include_through_completion(self):
        self.sample()
        change = self.read(self.change)
        change["targets"]["add"] = [SPEC]
        self.write(self.change, change)
        unit = self.run_cli("status")
        self.append(self.review(unit["revision"], unit["impact_basis"]))
        decision = {"type": "impact", "target": TEST, "actor": "依頼者", "action": "include",
                    "revision": unit["revision"], "basis": unit["impact_basis"][TEST], "reason": "対象に追加"}
        self.append(decision)
        self.assertIn("今回の変更対象に加えるか", self.run_cli("status")["stop_reasons"][0])
        change = self.read(self.change)
        change["targets"]["add"].append(TEST)
        self.write(self.change, change)
        revision = self.run_cli("status")["revision"]
        self.assertNotEqual(revision, unit["revision"])
        semantic = self.start_verification(revision)
        self.append({**semantic, "target": R1}, {**semantic, "target": R2})
        preview = self.ready()
        self.assertEqual(preview["impact_candidates"], [])
        self.assertEqual(preview["impact_decisions"], {TEST: decision})
        self.complete()
        completed = self.run_cli("status")["changes"][0]
        self.assertEqual(completed["phase"], "完了")
        self.assertEqual(completed["impact_decisions"], {TEST: decision})

    def test_legacy_records_rejected_even_in_completed_history(self):
        revision = self.sample()["revision"]
        semantic = self.start_verification(revision)
        self.append({**semantic, "target": R1}, {**semantic, "target": R2})
        self.complete()
        change = self.read(self.change)
        for kind, fields in (("review", ("impact_candidates", "impact_basis")),
                             ("implementation", ("semantic_targets", "bindings")),
                             ("test_plan", ("version", "inputs")), ("test", ("input",)),
                             ("completion", ("test_plan_version",)),
                             ("completion", ("implementation_files", "implementation_bindings",
                                             "completion_digest", "revision"))):
            for field in fields:
                with self.subTest(kind=kind, field=field):
                    records = [record.copy() for record in change["records"]]
                    record = next(r for r in records if r["type"] == kind)
                    del record[field]
                    self.write(self.change, {**change, "records": records})
                    error = self.run_cli("validate", expected=1)["errors"][0]
                    self.assertEqual(error["category"], "structure")
                    self.assertIn(field, error["message"])
                    if kind == "completion":
                        self.assertIn("不正な完了記録を取り除き、完了条件を確認して complete で追記してください", error["message"])
                        self.assertNotIn("旧形式", error["message"])
                    else:
                        self.assertIn("現行形式", error["message"])

    def test_review_rejects_inconsistent_candidate_snapshot(self):
        revision = self.sample()["revision"]
        self.append({**self.review(revision), "impact_candidates": [TEST]})
        error = self.run_cli("validate", expected=1)["errors"][0]
        self.assertIn("影響候補", error["message"])

    def test_changed_impact_after_review(self):
        self.sample()
        change = self.read(self.change)
        change["targets"]["add"] = [REQ]
        self.write(self.change, change)
        result = self.run_cli("status")
        decisions = {key: {"type": "impact", "actor": "依頼者", "target": key, "action": "defer",
                           "revision": result["revision"], "reason": "影響なし", "basis": basis}
                     for key, basis in result["impact_basis"].items()}
        self.append(*decisions.values(), self.review(result["revision"], result["impact_basis"]))
        self.assertEqual(self.run_cli("next")["phase"], "承認")
        test = self.req.with_name(f"{TEST}.yaml")
        child = "TEST-COUNT-002"
        self.write(test.with_name(f"{child}.yaml"), {**self.read(test), "id": child})
        self.assertEqual(self.run_cli("next")["phase"], "承認")

        self.write(test, {**self.read(test), "title": "既存のテストを変更"})
        changed = self.run_cli("status")
        self.assertEqual(changed["revision"], result["revision"])
        self.assertNotEqual(changed["impact_basis"][TEST], decisions[TEST]["basis"])
        self.assertEqual(changed["phase"], "作成")
        self.assertEqual(len(changed["stop_reasons"]), 1)
        self.assertIn(TEST, changed["stop_reasons"][0])
        self.assertIn("要再確認", changed["stop_reasons"][0])
        self.append({**decisions[TEST], "basis": changed["impact_basis"][TEST]})
        self.assertEqual(self.run_cli("next")["phase"], "承認")

    def test_deleted_target_history(self):
        revision = self.sample()["revision"]
        self.append(self.review(revision), *self.approval(revision))
        change = self.read(self.change)
        draft = {**change, "id": "draft", "targets": {"add": [], "update": [TEST], "delete": []},
                 "records": change["records"][:1]}
        self.write(self.change.with_name("draft.yaml"), draft)
        self.req.with_name(f"{TEST}.yaml").unlink()
        self.run_cli("build", expected=1)
        deletion = {**draft, "id": "remove", "targets": {"add": [], "update": [], "delete": [TEST]}}
        self.write(self.change.with_name("remove.yaml"), deletion)
        result = self.run_cli("build")
        units = {unit["id"]: unit for unit in result["changes"]}
        self.assertEqual(units["count"]["phase"], "作成")
        self.assertIn(TEST, units["count"]["stop_reasons"][0])
        self.assertIn("完了記録", units["count"]["stop_reasons"][0])
        self.assertEqual(units["draft"]["phase"], "作成")
        self.assertIn(TEST, units["draft"]["stop_reasons"][0])
        self.assertEqual(units["remove"]["phase"], "レビュー")
        self.assertFalse((self.specs / f"markdown/items/{TEST}.md").exists())
        for path in ("spec.html", "markdown/_project/changes.md"):
            content = (self.specs / path).read_text()
            self.assertIn(TEST, content)
            self.assertIn("レビュー", content)
            self.assertNotIn("仕様リビジョン", content)

    def test_completed_history_after_deletion(self):
        revision = self.sample()["revision"]
        semantic = self.start_verification(revision)
        self.append({**semantic, "target": R1}, {**semantic, "target": R2, "result": "partial"},
                    {**self.exception(revision, R2), "implementation": semantic["implementation"]})
        self.complete()
        change = self.read(self.change)
        removal = {**change, "id": "remove", "targets": {"add": [], "update": [], "delete": [TEST, SPEC]},
                   "records": change["records"][:1]}
        self.write(self.change.with_name("remove.yaml"), removal)
        for key in (TEST, SPEC):
            self.req.with_name(f"{key}.yaml").unlink()
        (self.root / "code.py").unlink()
        result = self.run_cli("build")
        old, deletion = result["changes"]
        self.assertEqual(old["phase"], "完了")
        self.assertEqual(old["revision"], revision)
        self.assertEqual(old["semantic_targets"], [R1, R2])
        self.assertEqual(deletion["phase"], "レビュー")
        for kind in ("review", "implementation", "test", "semantic", "implementation_review", "exception"):
            with self.subTest(missing=kind):
                records = [r for r in change["records"] if r["type"] != kind]
                self.write(self.change, {**change, "records": records})
                self.assertEqual(self.run_cli("status")["changes"][0]["phase"], "作成")

    def test_completed_history_after_update(self):
        revision = self.sample()["revision"]
        semantic = self.start_verification(revision)
        self.append({**semantic, "target": R1}, {**semantic, "target": R2})
        self.complete()
        change = self.read(self.change)
        update = {**change, "id": "update", "targets": {"add": [], "update": [SPEC], "delete": []},
                  "records": change["records"][:1]}
        self.write(self.change.with_name("update.yaml"), update)
        spec = self.req.with_name(f"{SPEC}.yaml")
        item = self.read(spec)
        item["rules"].append({**item["rules"][0], "id": "R3"})
        self.write(spec, item)
        (self.root / "code.py").write_text("pass\n")
        old, new = self.run_cli("status")["changes"]
        self.assertEqual(old["phase"], "完了")
        self.assertEqual(old["revision"], revision)
        self.assertEqual(old["semantic_targets"], [R1, R2])
        self.assertIn(f"{SPEC}/R3", new["semantic_targets"])
        self.assertIn(TEST, new["impact_basis"])

    def test_successor_approval_clears_changed_until_unapproved_edit(self):
        revision = self.sample()["revision"]
        semantic = self.start_verification(revision)
        self.append({**semantic, "target": R1}, {**semantic, "target": R2})
        self.complete()
        base = self.run_cli("build")["project_revision"]
        change = self.read(self.change)
        self.change = self.change.with_name("update.yaml")
        self.write(self.change, {**change, "id": "update", "kind": "change", "base_revision": base,
                                 "targets": {"add": [], "update": [TEST], "delete": []},
                                 "records": change["records"][:1]})
        test = self.req.with_name(f"{TEST}.yaml")
        self.write(test, {**self.read(test), "title": "後続で承認するテスト"})
        unit = next(u for u in self.run_cli("status")["changes"] if u["id"] == "update")
        semantic = self.start_verification(unit["revision"], at="2026-01-02T00:00:00Z")

        def assert_current_approved():
            self.run_cli("build")
            digest = (self.specs / "markdown/_project/digest.md").read_text()
            self.assertIn("承認後の再確認項目（0件）", digest)
            matrix = (self.specs / "markdown/_project/matrix.md").read_text()
            self.assertIn("| 承認済みあり |", matrix)
            self.assertNotIn("| 未承認のみ |", matrix)
            item = (self.specs / f"markdown/items/{TEST}.md").read_text()
            self.assertNotIn("承認後に変更", item)

        # 完了→後続承認、完了→後続完了のどちらでも「承認後の再確認項目」に残らない。
        assert_current_approved()
        self.append({**semantic, "target": R1}, {**semantic, "target": R2})
        self.complete()
        assert_current_approved()
        # 完了後の未承認編集への警告は残る。
        self.write(test, {**self.read(test), "title": "未承認の編集"})
        self.run_cli("build")
        digest = (self.specs / "markdown/_project/digest.md").read_text()
        self.assertIn("承認後の再確認項目（1件：変更を確認1件）", digest)
        self.assertIn(TEST, digest)
        matrix = (self.specs / "markdown/_project/matrix.md").read_text()
        self.assertIn("未承認のみ", matrix)
        item = (self.specs / f"markdown/items/{TEST}.md").read_text()
        self.assertIn("承認後に変更", item)

    def test_pending_history_blocks_update(self):
        revision = self.sample()["revision"]
        semantic = self.start_verification(revision)
        self.append({**semantic, "target": R1}, {**semantic, "target": R2})
        completion = self.ready()
        verified = self.read(self.change)
        path = self.change.with_name("update.yaml")
        update = {**verified, "id": "update", "kind": "change", "base_revision": revision,
                  "targets": {"add": [], "update": [TEST], "delete": []}, "records": verified["records"][:1]}
        test = self.req.with_name(f"{TEST}.yaml")
        original = self.read(test)
        for kind, phase in (("question", "聞き取り"), ("confirmation", "作成"), ("recheck", "作成")):
            with self.subTest(kind=kind):
                self.write(self.change, verified)
                self.write(test, original)
                path.unlink(missing_ok=True)
                pending = {"type": kind, "topic": "境界値"}
                if kind == "confirmation":
                    pending.update(owner="依頼者", evidence="回答")
                self.append(pending)
                self.append_completion_record(completion)
                self.assertEqual(self.run_cli("status")["phase"], phase)
                self.write(path, update)
                self.write(test, {**original, "title": "境界値の確認"})
                new = self.run_cli("status")["changes"][1]
                self.write(path, {**update, "records": update["records"] + [self.review(new["revision"])]})
                parent, successor = self.run_cli("status")["changes"]
                self.assertEqual(parent["phase"], phase)
                self.assertNotEqual(parent["revision"], revision)
                self.assertIn("境界値", parent["human_decisions"][0])
                self.assertIn("完了待ち（count）", successor["stop_reasons"][0])
                self.assertIn("完了を待ち", successor["next_actions"][0])
                self.write(self.change, verified)
                self.write(test, original)
                self.complete()
                self.append(pending)
                self.write(test, {**original, "title": "境界値の確認"})
                parent, successor = self.run_cli("status")["changes"]
                self.assertEqual(parent["phase"], "完了")
                self.assertEqual(parent["revision"], revision)
                self.assertIn("提示", successor["next_actions"][0])

    def test_latest_of_two_updates_checks_current_state(self):
        self.sample()
        base = self.run_cli("build")["revision"]
        change = self.read(self.change)
        self.change.unlink()
        spec = self.req.with_name(f"{SPEC}.yaml")
        for ident, day in (("z-first", 1), ("a-second", 2)):
            self.change = self.change.with_name(f"{ident}.yaml")
            self.write(self.change, {**change, "id": ident, "kind": "change", "base_revision": base,
                                     "targets": {"add": [], "update": [SPEC], "delete": []}})
            self.write(spec, {**self.read(spec), "title": ident})
            unit = next(u for u in self.run_cli("status")["changes"] if u["id"] == ident)
            base = unit["revision"]
            self.append({"type": "impact", "target": TEST, "revision": base, "basis": unit["impact_basis"][TEST],
                         "actor": "依頼者", "action": "defer", "reason": "影響なし"})
            semantic = self.start_verification(base, at=f"2026-01-0{day}T00:00:00Z", impact_basis=unit["impact_basis"])
            self.append({**semantic, "target": R1}, {**semantic, "target": R2})
            if day == 1:
                self.complete()

        def current():
            units = {u["id"]: u for u in self.run_cli("status")["changes"]}
            self.assertEqual(units["z-first"]["phase"], "完了")
            return units["a-second"]

        self.assertIn("completion_template", current())
        verified = self.read(self.change)
        (self.root / "code.py").write_text("pass\n")
        latest = current()
        self.assertEqual(latest["phase"], "検証")
        self.assertNotEqual(latest["implementation_version"], semantic["implementation"])
        self.append({"type": "question", "topic": "追加の仕様"})
        self.assertEqual(current()["phase"], "聞き取り")
        self.append({"type": "decision", "topic": "追加の仕様", "actor": "依頼者",
                     "outcome": "resolved", "reason": "確定"},
                    {"type": "confirmation", "topic": "動作確認", "owner": "依頼者", "evidence": "結果"})
        self.assertIn("動作確認", current()["stop_reasons"][0])
        self.write(self.change, verified)
        self.complete(expected=1)
        (self.root / "code.py").write_text("# Implements: SPEC-COUNT-001\n")
        self.complete()
        self.assertEqual(current()["phase"], "完了")

    def test_completed_history_after_dependency_update(self):
        self.sample()
        change = self.read(self.change)
        change["targets"]["add"] = [TEST]
        self.write(self.change, change)
        revision = self.run_cli("status")["revision"]
        semantic = self.start_verification(revision)
        self.append({**semantic, "target": R1}, {**semantic, "target": R2})
        self.complete()
        update = {**change, "id": "update", "targets": {"add": [], "update": [REQ], "delete": []}}
        self.write(self.change.with_name("update.yaml"), update)
        self.write(self.req, {**self.read(self.req), "title": "要件の変更"})
        old = self.run_cli("status")["changes"][0]
        self.assertEqual(old["phase"], "完了")
        self.assertEqual(old["revision"], revision)

    def add_child_test(self, ident="extra"):
        child_id = "TEST-COUNT-002"
        test = self.read(self.req.with_name(f"{TEST}.yaml"))
        self.write(self.req.with_name(f"{child_id}.yaml"), {**test, "id": child_id})
        change = self.read(self.change)
        child = {**change, "id": ident, "targets": {"add": [child_id], "update": [], "delete": []},
                 "records": change["records"][:1]}
        path = self.change.with_name(f"{ident}.yaml")
        self.write(path, child)
        return path, child

    def test_include_after_approval_hands_off_to_child(self):
        revision = self.sample()["revision"]
        semantic = self.start_verification(revision)
        self.append({**semantic, "target": R1}, {**semantic, "target": R2})
        path, child = self.add_child_test("child")
        target = child["targets"]["add"][0]
        next_unit, parent = self.run_cli("status")["changes"]
        decision = {"type": "impact", "target": target, "revision": revision,
                    "basis": parent["impact_basis"][target], "action": "include",
                    "actor": "依頼者", "reason": "追加テストを引き継ぐ", "successor": "child"}
        self.append(decision, self.plan(parent))
        child["records"].append(self.review(next_unit["revision"]))
        self.write(path, child)
        next_unit, parent = self.run_cli("status")["changes"]
        self.assertEqual(parent["revision"], revision)
        self.assertEqual(parent["completion_template"]["impact_decisions"][target], decision)
        self.assertIn("完了待ち（count）", next_unit["stop_reasons"][0])
        self.run_cli("request", "child", expected=1)
        completion = self.complete()
        self.assertEqual(completion["impact_decisions"][target], decision)
        self.run_cli("request", "child")
        path.unlink()
        parent = self.run_cli("status")
        self.assertEqual(parent["phase"], "完了")
        self.assertEqual(parent["impact_decisions"][target], decision)

    def test_build_with_uncreated_successor(self):
        self.sample()
        self.request()
        _, child = self.add_child_test("child")
        target = child["targets"]["add"][0]
        parent = self.run_cli("status")["changes"][1]
        self.append({"type": "impact", "target": target, "revision": parent["revision"],
                     "basis": parent["impact_basis"][target], "action": "include",
                     "actor": "依頼者", "reason": "追加テストを引き継ぐ", "successor": "missing"})
        self.run_cli("build")
        page = (self.specs / "markdown/changes/change-count.md").read_text()
        self.assertIn("| missing |", page)
        self.assertNotIn("change-missing", page)
        self.assertNotIn("#change-missing", (self.specs / "spec.html").read_text())

    def test_build_after_completed_successor_deleted(self):
        revision = self.sample()["revision"]
        semantic = self.start_verification(revision)
        self.append({**semantic, "target": R1}, {**semantic, "target": R2})
        path, child = self.add_child_test("child")
        target = child["targets"]["add"][0]
        next_unit, parent = self.run_cli("status")["changes"]
        decision = {"type": "impact", "target": target, "revision": revision,
                    "basis": parent["impact_basis"][target], "action": "include",
                    "actor": "依頼者", "reason": "追加テストを引き継ぐ", "successor": "child"}
        self.append(decision, self.plan(parent))
        child["records"].append(self.review(next_unit["revision"]))
        self.write(path, child)
        self.complete()
        path.unlink()
        self.run_cli("build")
        page = (self.specs / "markdown/changes/change-count.md").read_text()
        self.assertIn("| child |", page)
        self.assertNotIn("change-child", page)
        self.assertNotIn("#change-child", (self.specs / "spec.html").read_text())

    def test_include_after_presentation_requires_matching_successor(self):
        self.sample()
        self.request()
        path, child = self.add_child_test("child")
        target = child["targets"]["add"][0]
        parent = self.run_cli("status")["changes"][1]
        decision = {"type": "impact", "target": target, "revision": parent["revision"],
                    "basis": parent["impact_basis"][target], "action": "include",
                    "actor": "依頼者", "reason": "追加テストを引き継ぐ"}
        self.append(decision)
        self.assertIn("successor", self.run_cli("status")["changes"][1]["stop_reasons"][0])
        for ident in ("count", "missing"):
            self.append({**decision, "successor": ident})
            self.assertIn(ident, self.run_cli("status")["changes"][1]["stop_reasons"][0])
        self.append({**decision, "successor": "child"})
        self.assertTrue(self.run_cli("status")["changes"][1]["can_approve"])
        child["targets"]["add"].clear()
        self.write(path, child)
        blocked = self.run_cli("status")["changes"][1]
        self.assertIn(target, blocked["stop_reasons"][0])
        self.assertNotIn("can_approve", blocked)

    def test_include_before_presentation_hands_off_to_child(self):
        # 提示前でも、後続単位へ回す意図は defer ではなく include と successor で記録できる。
        self.sample()
        path, child = self.add_child_test("child")
        target = child["targets"]["add"][0]
        parent = self.run_cli("status")["changes"][1]
        self.assertIn(target, parent["impact_candidates"])
        decision = {"type": "impact", "target": target, "revision": parent["revision"],
                    "basis": parent["impact_basis"][target], "action": "include",
                    "actor": "依頼者", "reason": "追加テストは後続の child で扱う"}
        self.append(decision)
        reason = self.run_cli("status")["changes"][1]["stop_reasons"][0]
        self.assertIn("今回の変更対象に加えるか", reason)
        self.assertIn("impact.successor", reason)
        self.append({**decision, "successor": "missing"})
        self.assertIn("引き継ぎ先の変更 missing がありません",
                      self.run_cli("status")["changes"][1]["stop_reasons"][0])
        child["targets"]["add"].clear()
        self.write(path, child)
        self.append({**decision, "successor": "child"})
        self.assertIn(f"child の変更対象に {target} を加えてください",
                      self.run_cli("status")["changes"][1]["stop_reasons"][0])
        child["targets"]["add"] = [target]
        self.write(path, child)
        parent = self.run_cli("status")["changes"][1]
        self.assertEqual(parent["phase"], "レビュー")
        self.assertEqual(parent["impact_decisions"][target]["successor"], "child")
        # 提示前の引き継ぎでも、引き継ぎ先は元の完了まで提示に進めない。
        self.append(self.review(parent["revision"], parent["impact_basis"]))
        self.run_cli("request", "count")
        child_unit = self.run_cli("status")["changes"][0]
        child["records"].append(self.review(child_unit["revision"]))
        self.write(path, child)
        child_unit, parent = self.run_cli("status")["changes"]
        self.assertTrue(parent["can_approve"])
        self.assertIn("完了待ち（count）", child_unit["stop_reasons"][0])
        self.run_cli("request", "child", expected=1)

    def test_completed_unit_guidance_only_when_all_units_closed(self):
        revision = self.sample()["revision"]
        semantic = self.start_verification(revision)
        self.append({**semantic, "target": R1}, {**semantic, "target": R2})
        self.complete()
        path, _child = self.add_child_test("child")
        self.run_cli("build")
        for command in ("next", "status"):
            result = self.run_cli(command)
            self.assertEqual(result["generated_state"], "current")
            completed = next(unit for unit in result["changes"] if unit["id"] == "count")
            self.assertEqual(completed["phase"], "完了")
            self.assertEqual(completed["next_actions"], [])
            self.assertEqual(completed["references"], [])
            self.assertFalse(any("定型で報告" in action for action in result["next_actions"]))
            self.assertNotIn("定型で報告", self.run_cli(command, human=True))
        # 全体が閉じたら報告案内を出す。
        path.unlink()
        for command in ("next", "status"):
            result = self.run_cli(command)
            self.assertEqual(result["phase"], "完了")
            self.assertIn("SKILL.md の定型で報告する", result["next_actions"][0])
            self.assertIn("定型で報告", self.run_cli(command, human=True))

    def test_status_human_output_folds_impact_basis(self):
        self.sample()
        change = self.read(self.change)
        change["targets"]["add"] = [REQ]
        self.write(self.change, change)
        result = self.run_cli("status")
        hashes = list(result["impact_basis"].values())
        output = self.run_cli("status", human=True)
        for digest in hashes:
            self.assertIn(digest, output)
        self.defer_impacts(result)
        output = self.run_cli("status", human=True)
        for digest in hashes:
            self.assertNotIn(digest, output)
            self.assertIn(digest, self.run_cli("status")["impact_basis"].values())
        self.assertIn("判断済み: defer", output)
        self.assertIn("status --json の impact_basis", output)

    def test_status_human_output_marks_stale_impact_decision_for_recheck(self):
        self.sample()
        change = self.read(self.change)
        change["targets"]["add"] = [REQ]
        self.write(self.change, change)
        result = self.run_cli("status")
        self.defer_impacts(result)
        spec = self.req.with_name(f"{SPEC}.yaml")
        self.write(spec, {**self.read(spec), "title": "候補の変更"})
        changed = self.run_cli("status")
        self.assertNotEqual(changed["impact_basis"][SPEC], result["impact_basis"][SPEC])
        self.assertEqual(changed["impact_basis"][TEST], result["impact_basis"][TEST])
        output = self.run_cli("status", human=True)
        self.assertIn(f"影響候補 {SPEC}（要再確認: defer）", output)
        self.assertNotIn(f"影響候補 {SPEC}（判断済み", output)
        self.assertIn(f"影響候補 {TEST}（判断済み: defer）", output)
        self.assertIn(f"{SPEC} の影響判断は要再確認です", output)
        self.assertIn(changed["impact_basis"][SPEC], output)
        self.assertNotIn(changed["impact_basis"][TEST], output)

    def test_status_human_output_folds_completed_impact_candidates(self):
        revision = self.sample()["revision"]
        semantic = self.start_verification(revision)
        self.append({**semantic, "target": R1}, {**semantic, "target": R2})
        _path, child = self.add_child_test("child")
        target = child["targets"]["add"][0]
        parent = self.run_cli("status")["changes"][1]
        basis = parent["impact_basis"][target]
        self.append({"type": "impact", "target": target, "revision": revision, "basis": basis,
                     "action": "include", "actor": "依頼者", "reason": "追加テストを引き継ぐ",
                     "successor": "child"}, self.plan(parent))
        self.complete()
        output = self.run_cli("status", human=True)
        self.assertIn("影響候補 1件（判断済み", output)
        self.assertIn("status --json の impact_candidates、impact_basis、impact_decisions", output)
        self.assertNotIn(f"影響候補 {target}", output)
        self.assertNotIn(basis, output)
        parent = self.run_cli("status")["changes"][1]
        self.assertEqual(parent["impact_candidates"], [target])
        self.assertEqual(parent["impact_basis"][target], basis)
        self.assertEqual(parent["impact_decisions"][target]["successor"], "child")

    def test_withdrawn_unit_guidance_only_when_all_units_closed(self):
        self.sample()
        shown = self.request()["record"]
        self.run_cli("withdraw", "count", "--request-id", shown["request_id"],
                     "--actor", "依頼者", "--reason", "対象範囲を見直す")
        path, _child = self.add_child_test("child")
        self.run_cli("build")
        for command in ("next", "status"):
            result = self.run_cli(command)
            self.assertEqual(result["generated_state"], "current")
            withdrawn = next(unit for unit in result["changes"] if unit["id"] == "count")
            self.assertEqual(withdrawn["phase"], "取り下げ")
            self.assertEqual(withdrawn["next_actions"], [])
            self.assertEqual(withdrawn["references"], [])
            self.assertNotIn("取り下げの判断と履歴を確認する", self.run_cli(command, human=True))
        path.unlink()
        result = self.run_cli("next")
        self.assertIn("取り下げの判断と履歴を確認する", result["next_actions"][0])

    def test_completed_and_withdrawn_units_show_report_guidance(self):
        revision = self.sample()["revision"]
        semantic = self.start_verification(revision)
        self.append({**semantic, "target": R1}, {**semantic, "target": R2})
        self.complete()
        path, child = self.add_child_test("child")
        child_unit = next(unit for unit in self.run_cli("status")["changes"] if unit["id"] == "child")
        child["records"].append(self.review(child_unit["revision"], child_unit["impact_basis"]))
        self.write(path, child)
        shown = self.run_cli("request", "child")["record"]
        self.run_cli("withdraw", "child", "--request-id", shown["request_id"],
                     "--actor", "依頼者", "--reason", "後続を見送る")
        result = self.run_cli("next")
        self.assertEqual({unit["phase"] for unit in result["changes"]}, {"完了", "取り下げ"})
        self.assertTrue(any("SKILL.md の定型で報告する" in action
                            for action in result["next_actions"]))

    def test_predecessor_guidance_for_expired_approval_before_review(self):
        revision = self.sample()["revision"]
        self.append(self.review(revision), *self.approval(revision))
        self.write(self.req, {**self.read(self.req), "title": "文字数の再確認"})
        self.add_child_test("child")
        for command in ("status", "next"):
            child, parent = self.run_cli(command)["changes"]
            self.assertEqual((parent["phase"], child["phase"]), ("作成", "レビュー"))
            self.assertNotIn("predecessor_guidance", parent)
            guidance, = child["predecessor_guidance"]
            self.assertEqual(guidance["change"], "count")
            self.assertEqual(guidance["phase"], "作成")
            self.assertEqual(guidance["approval"], "expired")
            self.assertEqual(guidance["completion"], "missing")
            # 追加テストの影響判断も引き継ぎ元に残っているため、順序の先頭に置く。
            self.assertEqual(guidance["order"], ["countの確認・判断", "countの再レビュー・再提示・再承認",
                                                 "countの実装・検証・完了記録", "childの提示・承認"])
            message = guidance["message"]
            self.assertIn("承認は失効", message)
            self.assertIn("完了記録は未記録", message)
            self.assertIn("childの作成とレビューは進められます", message)
            self.assertIn(" → ".join(guidance["order"]), message)
            self.assertIn(message, child["next_actions"])
            self.assertEqual(self.run_cli(command, human=True).count(message), 1)

    def test_predecessor_guidance_for_expired_approval_after_rereview(self):
        revision = self.sample()["revision"]
        self.append(self.review(revision), *self.approval(revision))
        self.write(self.req, {**self.read(self.req), "title": "文字数の再確認"})
        self.add_child_test("child")
        parent = self.run_cli("status")["changes"][1]
        self.defer_impacts(parent)
        self.append(self.review(parent["revision"], parent["impact_basis"]))
        for command in ("status", "next"):
            child, parent = self.run_cli(command)["changes"]
            self.assertTrue(parent["can_request"])
            self.assertNotIn("can_approve", parent)
            guidance, = child["predecessor_guidance"]
            self.assertEqual(guidance["approval"], "expired")
            self.assertEqual(guidance["order"], ["countの再提示・再承認", "countの実装・検証・完了記録",
                                                 "childの提示・承認"])
            self.assertNotIn("再レビュー", guidance["message"])

    def test_approval_expiry_limits_recheck_to_changed_and_affected(self):
        revision = self.sample()["revision"]
        self.append(self.review(revision), *self.approval(revision))
        self.write(self.req, {**self.read(self.req), "title": "文字数の再確認"})
        for command in ("status", "next"):
            unit = self.run_cli(command)["changes"][0]
            expiry = unit["approval_expiry"]
            self.assertEqual(expiry["scope"], "limited")
            self.assertEqual(expiry["changed_items"], [REQ])
            self.assertEqual(expiry["added_items"], [])
            self.assertIn(SPEC, expiry["affected_items"])
            self.assertIn("POL-COUNT-001", expiry["unchanged_items"])
            self.assertNotIn("POL-COUNT-001", expiry["recheck_items"])
            self.assertTrue(set(expiry["unchanged_items"]).isdisjoint(expiry["recheck_items"]))
            self.assertTrue(any("再確認は" in action and "に限ります" in action
                                and "個人情報・認証情報・金銭・法規制" in action
                                for action in unit["next_actions"]))
        unit = self.run_cli("status")["changes"][0]
        self.assertEqual(unit["review_prep"]["mode"], "diff")
        self.defer_impacts(unit)
        self.append(self.review(unit["revision"], unit["impact_basis"]))
        delta = self.run_cli("request", "count")["delta"]
        self.assertEqual([entry["id"] for entry in delta["since_approval"]["changes"]], [REQ])
        self.assertEqual(delta["since_approval"]["expiry"]["scope"], "limited")
        self.assertNotIn("POL-COUNT-001",
                         delta["since_approval"]["expiry"]["recheck_items"])

    def test_target_addition_after_presentation_keeps_diff_review(self):
        # 承認後の対象追加は既存規則で禁止されるため、提示後・承認前の追加で確認する。
        revision = self.sample()["revision"]
        shown, _ = self.approval(revision)
        self.append(self.review(revision), shown)
        test = self.req.with_name(f"{TEST}.yaml")
        self.write(test.with_name("TEST-COUNT-002.yaml"),
                   {**self.read(test), "id": "TEST-COUNT-002"})
        change = self.read(self.change)
        change["targets"]["add"].append("TEST-COUNT-002")
        self.write(self.change, change)
        unit = self.run_cli("status")["changes"][0]
        self.assertNotIn("approval_expiry", unit)
        self.assertEqual(unit["review_prep"]["mode"], "diff")
        self.assertEqual(unit["review_prep"]["settings_changed"], [])
        self.assertEqual(unit["review_prep"]["added_items"], ["TEST-COUNT-002"])
        self.assertEqual(unit["review_prep"]["targets_added"], ["TEST-COUNT-002"])
        self.assertEqual(unit["review_prep"]["changed_items"], ["TEST-COUNT-002"])

    def test_added_upstream_and_relation_only_change_limit_expiry(self):
        revision = self.sample()["revision"]
        self.append(self.review(revision), *self.approval(revision))
        dec = self.req.with_name("DEC-COUNT-001.yaml")
        self.write(dec.with_name("DEC-COUNT-002.yaml"),
                   {**self.read(dec), "id": "DEC-COUNT-002"})
        req = self.read(self.req)
        req["upstream"].append({"relation": "based_on", "id": "DEC-COUNT-002"})
        self.write(self.req, req)
        expiry = self.run_cli("status")["changes"][0]["approval_expiry"]
        self.assertEqual(expiry["scope"], "limited")
        self.assertEqual(expiry["added_items"], ["DEC-COUNT-002"])
        self.assertEqual(expiry["relation_only_items"], [REQ])
        self.assertEqual(expiry["modified_items"], [])
        self.assertEqual(expiry["changed_items"], ["DEC-COUNT-002", REQ])
        self.assertIn("DEC-COUNT-001", expiry["unchanged_items"])
        self.assertNotIn("DEC-COUNT-001", expiry["recheck_items"])
        config_path = self.specs / "tora.yaml"
        config = self.read(config_path)
        config["purpose"] = "目的を変更する。"
        self.write(config_path, config)
        unit = self.run_cli("status")["changes"][0]
        self.assertEqual(unit["approval_expiry"]["scope"], "full")
        self.assertIn("目的", unit["approval_expiry"]["settings_changed"])
        self.assertTrue(set(unit["review_prep"]["scope_items"])
                        <= set(unit["approval_expiry"]["recheck_items"]))
        self.assertTrue(set(unit["approval_expiry"]["recheck_items"]).isdisjoint(
            unit["approval_expiry"]["outside_items"]))
        self.assertEqual(unit["review_prep"]["mode"], "full")
        self.assertTrue(any("全体を行います" in action
                            for action in unit["next_actions"]))

    def test_relation_to_existing_item_rechecks_relation_target(self):
        self.sample()
        req = self.read(self.req)
        req["upstream"] = [link for link in req["upstream"]
                           if link["id"] != "DEC-COUNT-001"]
        self.write(self.req, req)
        revision = self.run_cli("status")["revision"]
        self.append(self.review(revision), *self.approval(revision))
        req["upstream"].append({"relation": "based_on", "id": "DEC-COUNT-001"})
        self.write(self.req, req)
        expiry = self.run_cli("status")["changes"][0]["approval_expiry"]
        self.assertEqual(expiry["scope"], "limited")
        self.assertEqual(expiry["relation_only_items"], [REQ])
        self.assertIn("DEC-COUNT-001", expiry["recheck_items"])
        self.assertNotIn("DEC-COUNT-001", expiry["unchanged_items"])

    def test_removing_last_dependency_of_kind_stays_limited(self):
        self.sample()
        change = self.read(self.change)
        change["targets"]["add"].remove("DEC-COUNT-001")
        self.write(self.change, change)
        revision = self.run_cli("status")["revision"]
        self.append(self.review(revision), *self.approval(revision))
        req = self.read(self.req)
        req["upstream"] = [link for link in req["upstream"]
                           if link["id"] != "DEC-COUNT-001"]
        self.write(self.req, req)
        unit = self.run_cli("status")["changes"][0]
        expiry = unit["approval_expiry"]
        self.assertEqual(expiry["scope"], "limited")
        self.assertEqual(expiry["settings_changed"], [])
        self.assertEqual(expiry["deleted_items"], [])
        self.assertEqual(expiry["scope_exit_items"], ["DEC-COUNT-001"])
        self.assertEqual(unit["review_prep"]["mode"], "diff")

    def test_adding_existing_upstream_target_reviews_target_and_affected(self):
        self.sample()
        change = self.read(self.change)
        change["targets"] = {"add": [SPEC], "update": [], "delete": []}
        self.write(self.change, change)
        revision = self.run_cli("status")["revision"]
        shown, _ = self.approval(revision)
        self.append(self.review(revision), shown)
        change = self.read(self.change)
        change["targets"]["add"].append(REQ)
        self.write(self.change, change)
        prep = self.run_cli("status")["changes"][0]["review_prep"]
        self.assertEqual(prep["mode"], "diff")
        self.assertEqual(prep["targets_added"], [REQ])
        self.assertIn(REQ, prep["changed_items"])
        self.assertIn(SPEC, prep["affected_items"])
        self.assertNotIn(REQ, prep["context_items"])

    def test_missing_approved_snapshot_forces_full_review_and_builds(self):
        revision = self.sample()["revision"]
        self.append(self.review(revision), *self.approval(revision))
        self.write(self.req, {**self.read(self.req), "title": "文字数の再確認"})
        (self.specs / ".tora/revisions" / f"{revision}.json").unlink()
        unit = self.run_cli("status")["changes"][0]
        self.assertEqual(unit["approval_expiry"]["scope"], "full")
        self.assertEqual(unit["review_prep"]["mode"], "full")
        self.assertTrue(any("全体を行います" in action
                            for action in unit["next_actions"]))
        self.run_cli("build")
        self.defer_impacts(unit)
        self.append(self.review(unit["revision"], unit["impact_basis"]))
        delta = self.run_cli("request", "count")["delta"]
        expiry = delta["since_approval"]["expiry"]
        self.assertEqual(expiry["scope"], "full")
        self.assertEqual(expiry["evidence_state"], "比較不能")
        self.assertEqual(set(expiry), set(unit["approval_expiry"]) - {"approved_revision"})
        self.assertEqual(expiry["recheck_items"], unit["approval_expiry"]["recheck_items"])
        self.assertEqual(expiry["unknown_items"], expiry["recheck_items"])
        self.assertEqual(expiry["outside_items"], [])

    def test_same_relation_target_with_new_relation_kind_rechecks_target(self):
        self.sample()
        dec = self.req.with_name("DEC-COUNT-001.yaml")
        self.write(dec.with_name("DEC-COUNT-002.yaml"),
                   {**self.read(dec), "id": "DEC-COUNT-002"})
        change = self.read(self.change)
        change["targets"]["add"].append("DEC-COUNT-002")
        self.write(self.change, change)
        self.write(dec, {**self.read(dec),
                         "upstream": [{"relation": "based_on", "id": "DEC-COUNT-002"}]})
        revision = self.run_cli("status")["revision"]
        self.append(self.review(revision), *self.approval(revision))
        data = self.read(dec)
        data["upstream"].append({"relation": "supersedes", "id": "DEC-COUNT-002"})
        self.write(dec, data)
        expiry = self.run_cli("status")["changes"][0]["approval_expiry"]
        self.assertEqual(expiry["scope"], "limited")
        self.assertIn("DEC-COUNT-002", expiry["recheck_items"])
        self.assertNotIn("DEC-COUNT-002", expiry["unchanged_items"])

    def test_missing_approved_snapshot_keeps_previous_findings(self):
        revision = self.sample()["revision"]
        self.append(self.review(revision), *self.approval(revision))
        self.write(self.req, {**self.read(self.req), "title": "文字数の再確認"})
        unit = self.run_cli("status")["changes"][0]
        self.defer_impacts(unit)
        review = self.review(unit["revision"], unit["impact_basis"])
        review["findings"] = ["空文字の扱いを明記する。"]
        self.append(review)
        (self.specs / ".tora/revisions" / f"{revision}.json").unlink()
        self.write(self.req, {**self.read(self.req), "title": "文字数の再々確認"})
        unit = self.run_cli("status")["changes"][0]
        self.assertEqual(unit["review_prep"]["mode"], "full")
        self.assertEqual(unit["review_prep"]["previous_findings"],
                         ["空文字の扱いを明記する。"])
        self.defer_impacts(unit)
        self.append(self.review(unit["revision"], unit["impact_basis"]))
        unit = self.run_cli("status")["changes"][0]
        self.assertEqual(unit["review_prep"]["mode"], "current")
        self.assertTrue(unit["can_request"])

    def test_missing_completed_snapshot_does_not_show_approved(self):
        revision = self.sample()["revision"]
        semantic = self.start_verification(revision)
        self.append({**semantic, "target": R1}, {**semantic, "target": R2})
        self.complete()
        (self.specs / ".tora/revisions" / f"{revision}.json").unlink()
        test = self.req.with_name(f"{TEST}.yaml")
        self.write(test, {**self.read(test), "title": "未承認の編集"})
        self.run_cli("build")
        digest = (self.specs / "markdown/_project/digest.md").read_text()
        self.assertIn(TEST, digest)
        self.assertIn("承認後の再確認項目", digest)
        self.assertIn("比較不能", digest)
        self.assertNotIn("承認後の再確認項目（0件）", digest)
        html = (self.specs / "spec.html").read_text()
        self.assertIn("承認後再確認", html)
        self.assertIn("changedBreakdown", html)
        self.assertNotIn("承認後に変わった項目", html)
        matrix = (self.specs / "markdown/_project/matrix.md").read_text()
        self.assertNotIn("| 承認済みあり |", matrix)
        item = (self.specs / f"markdown/items/{TEST}.md").read_text()
        self.assertIn("承認履歴と比較不能", item)
        self.assertNotIn("承認後に変更", item)
        self.assertNotIn("承認時の内容から変わったため", item)

    def test_adding_delete_target_after_presentation_keeps_diff_review(self):
        self.sample()
        base = self.run_cli("build")["project_revision"]
        change = self.read(self.change)
        change.update(base_revision=base,
                      targets={"add": [], "update": [SPEC], "delete": []})
        self.write(self.change, change)
        revision = self.run_cli("status")["revision"]
        shown, _ = self.approval(revision)
        self.append(self.review(revision), shown)
        change = self.read(self.change)
        change["targets"]["delete"].append(TEST)
        self.write(self.change, change)
        (self.req.with_name(f"{TEST}.yaml")).unlink()
        unit = self.run_cli("status")["changes"][0]
        prep = unit["review_prep"]
        self.assertEqual(prep["mode"], "diff")
        self.assertEqual(prep["targets_added"], [TEST])
        self.assertIn(TEST, prep["changed_items"])
        self.assertEqual(prep["deleted_items"], [TEST])
        self.assertIn(SPEC, prep["affected_items"])
        self.assertEqual(prep["deleted_evidence"], {TEST: base})
        self.assertEqual(prep["evidence_sources"], {TEST: base})
        self.assertTrue(any(base in action and "削除前の内容" in action
                            for action in unit["next_actions"]))

    def test_new_decision_superseding_existing_rechecks_old_decision(self):
        revision = self.sample()["revision"]
        self.append(self.review(revision), *self.approval(revision))
        dec = self.req.with_name("DEC-COUNT-001.yaml")
        self.write(dec.with_name("DEC-COUNT-002.yaml"),
                   {**self.read(dec), "id": "DEC-COUNT-002",
                    "upstream": [{"relation": "supersedes", "id": "DEC-COUNT-001"}]})
        req = self.read(self.req)
        req["upstream"].append({"relation": "based_on", "id": "DEC-COUNT-002"})
        self.write(self.req, req)
        self.write(self.req.with_name("REQ-COUNT-002.yaml"),
                   {**req, "id": "REQ-COUNT-002",
                    "upstream": [{"relation": "based_on", "id": "DEC-COUNT-001"}]})
        unit = self.run_cli("status")["changes"][0]
        expiry = unit["approval_expiry"]
        self.assertEqual(expiry["scope"], "limited")
        self.assertIn("DEC-COUNT-001", expiry["affected_items"])
        self.assertIn("DEC-COUNT-001", expiry["recheck_items"])
        self.assertIn("REQ-COUNT-002", expiry["affected_items"])
        self.assertNotIn("DEC-COUNT-001", expiry["unchanged_items"])
        self.assertTrue(any(row["relation"] == "supersedes"
                            and row["source"] == "DEC-COUNT-002"
                            and row["target"] == "DEC-COUNT-001"
                            for row in expiry["relation_changes"]))
        self.assertTrue(set(expiry["recheck_items"]).isdisjoint(expiry["outside_items"]))
        self.assertEqual(unit["review_prep"]["changed_items"], expiry["changed_items"])
        self.assertEqual(unit["review_prep"]["affected_items"], expiry["affected_items"])

    def test_representation_uses_same_impact_candidates_as_status(self):
        self.sample()
        change = self.read(self.change)
        change["targets"] = {"add": [REQ, "DEC-COUNT-001"], "update": [], "delete": []}
        self.write(self.change, change)
        revision = self.run_cli("status")["revision"]
        self.append(self.review(revision), *self.approval(revision))
        req = self.read(self.req)
        self.write(self.req.with_name("REQ-COUNT-002.yaml"),
                   {**req, "id": "REQ-COUNT-002",
                    "upstream": [{"relation": "based_on", "id": "DEC-COUNT-001"}]})
        self.write(self.req, {**req, "title": "文字数の再確認"})
        unit = self.run_cli("status")["changes"][0]
        self.assertIn("REQ-COUNT-002", unit["approval_expiry"]["recheck_items"])
        self.defer_impacts(unit)
        self.append(self.review(unit["revision"], unit["impact_basis"]))
        delta = self.run_cli("request", "count")["delta"]
        expiry = delta["since_approval"]["expiry"]
        self.assertEqual(expiry["recheck_items"], unit["approval_expiry"]["recheck_items"])
        self.assertEqual(expiry["affected_items"], unit["approval_expiry"]["affected_items"])

    def test_scope_exit_does_not_report_existing_relations_as_removed(self):
        self.sample()
        spec = self.req.with_name(f"{SPEC}.yaml")
        self.write(spec.with_name("SPEC-COUNT-002.yaml"),
                   {**self.read(spec), "id": "SPEC-COUNT-002"})
        change = self.read(self.change)
        change["targets"] = {"add": [SPEC], "update": [], "delete": []}
        self.write(self.change, change)
        data = self.read(spec)
        data["upstream"].append({"relation": "based_on", "id": "DEC-COUNT-001"})
        self.write(spec, data)
        revision = self.run_cli("status")["revision"]
        self.append(self.review(revision), *self.approval(revision))
        data = self.read(spec)
        data["upstream"] = [link for link in data["upstream"] if link["id"] != REQ]
        self.write(spec, data)
        expiry = self.run_cli("status")["changes"][0]["approval_expiry"]
        removed = [(row["source"], row["relation"], row["target"])
                   for row in expiry["relation_changes"] if row["change"] == "removed"]
        self.assertEqual(removed, [(SPEC, "satisfies", REQ)])
        self.assertIn(REQ, expiry["scope_exit_items"])
        self.assertNotIn("SPEC-COUNT-002", expiry["recheck_items"])

    def test_delete_target_without_evidence_forces_full_review(self):
        self.sample()
        base = self.run_cli("build")["project_revision"]
        change = self.read(self.change)
        change.update(base_revision=base,
                      targets={"add": [], "update": [SPEC], "delete": []})
        self.write(self.change, change)
        revision = self.run_cli("status")["revision"]
        shown, _ = self.approval(revision)
        self.append(self.review(revision), shown)
        (self.specs / ".tora/revisions" / f"{base}.json").unlink()
        change = self.read(self.change)
        change["targets"]["delete"].append(TEST)
        self.write(self.change, change)
        (self.req.with_name(f"{TEST}.yaml")).unlink()
        prep = self.run_cli("status")["changes"][0]["review_prep"]
        self.assertEqual(prep["mode"], "full")
        self.assertEqual(prep["unknown_items"], [TEST])
        self.assertEqual(prep["deleted_items"], [TEST])
        self.assertEqual(prep["deleted_evidence"], {TEST: None})
        self.assertIn("削除前の内容を確認できる保存済み正本がない", prep["reason"])

    def test_missing_old_snapshot_does_not_cancel_successor_approval(self):
        revision = self.sample()["revision"]
        semantic = self.start_verification(revision)
        self.append({**semantic, "target": R1}, {**semantic, "target": R2})
        self.complete()
        base = self.run_cli("build")["project_revision"]
        (self.specs / ".tora/revisions" / f"{revision}.json").unlink()
        change = self.read(self.change)
        self.change = self.change.with_name("update.yaml")
        self.write(self.change, {**change, "id": "update", "kind": "change",
                                 "base_revision": base,
                                 "targets": {"add": [], "update": [TEST], "delete": []},
                                 "records": change["records"][:1]})
        test = self.req.with_name(f"{TEST}.yaml")
        self.write(test, {**self.read(test), "title": "後続で承認するテスト"})
        unit = next(u for u in self.run_cli("status")["changes"] if u["id"] == "update")
        self.start_verification(unit["revision"], at="2026-01-02T00:00:00Z")
        self.run_cli("build")
        digest = (self.specs / "markdown/_project/digest.md").read_text()
        self.assertIn("承認後の再確認項目（0件）", digest)
        self.assertIn("比較不能", digest)
        matrix = (self.specs / "markdown/_project/matrix.md").read_text()
        self.assertIn("| 承認済みあり |", matrix)
        item = (self.specs / f"markdown/items/{TEST}.md").read_text()
        self.assertNotIn("承認後に変更", item)

    def test_predecessor_guidance_respects_confirmation_and_review_limit(self):
        revision = self.sample()["revision"]
        self.append(self.review(revision), *self.approval(revision))
        path, child = self.add_child_test()
        child_revision = self.run_cli("status")["changes"][1]["revision"]
        child["records"].append({"type": "confirmation", "topic": "追加テスト", "owner": "依頼者", "evidence": "回答"})
        self.write(path, child)
        for command in ("status", "next"):
            extra = self.run_cli(command)["changes"][1]
            self.assertIn("確認・判断が済んだ後", extra["predecessor_guidance"][0]["message"])
            self.assertNotIn("作成とレビューは進められます", "".join(extra["next_actions"]))
        child["records"].pop()
        child["records"].extend({**self.review(child_revision), "findings": ["根拠"]} for _ in range(3))
        self.write(path, child)
        for command in ("status", "next"):
            extra = self.run_cli(command)["changes"][1]
            self.assertIn("review_continue", extra["next_actions"][0])
            self.assertIn("継続が決まった後", extra["predecessor_guidance"][0]["message"])
            self.assertNotIn("作成とレビューは進められます", "".join(extra["next_actions"]))
            self.assertNotIn("can_request", extra)

    def test_predecessor_guidance_respects_successor_question(self):
        revision = self.sample()["revision"]
        self.append(self.review(revision), *self.approval(revision))
        path, child = self.add_child_test()
        child["records"].append({"type": "question", "topic": "追加テストの期待値"})
        self.write(path, child)
        for command in ("status", "next"):
            extra = next(unit for unit in self.run_cli(command)["changes"] if unit["id"] == "extra")
            self.assertEqual(extra["phase"], "聞き取り")
            self.assertIn("追加テストの期待値", extra["human_decisions"])
            guidance, = extra["predecessor_guidance"]
            self.assertIn("確認・判断が済んだ後", guidance["message"])
            self.assertNotIn("作成とレビューは進められます", "".join(extra["next_actions"]))

    def handoff_to_reviewed_child(self):
        revision = self.sample()["revision"]
        self.append(self.review(revision), *self.approval(revision))
        path, child = self.add_child_test()
        units = {unit["id"]: unit for unit in self.run_cli("status")["changes"]}
        child["records"].append(self.review(units["extra"]["revision"], units["extra"]["impact_basis"]))
        self.write(path, child)
        target = child["targets"]["add"][0]
        for changed in (False, True):
            if changed:
                self.write(self.req, {**self.read(self.req), "title": "文字数の再確認"})
            parent = next(unit for unit in self.run_cli("status")["changes"] if unit["id"] == "count")
            self.append({"type": "impact", "target": target, "revision": parent["revision"],
                         "basis": parent["impact_basis"][target], "action": "include",
                         "actor": "依頼者", "reason": "追加テストを引き継ぐ", "successor": "extra"})
        return next(unit for unit in self.run_cli("status")["changes"] if unit["id"] == "count")

    def test_predecessor_guidance_respects_origin_confirmation(self):
        parent = self.handoff_to_reviewed_child()
        self.append(self.review(parent["revision"], parent["impact_basis"]),
                    {"type": "confirmation", "topic": "確認", "owner": "依頼者", "evidence": "回答"})
        for command in ("status", "next"):
            units = {unit["id"]: unit for unit in self.run_cli(command)["changes"]}
            self.assertIn("確認待ち（確認）", units["count"]["stop_reasons"])
            guidance, = units["extra"]["predecessor_guidance"]
            self.assertEqual(guidance["order"], ["countの確認・判断", "countの再提示・再承認",
                                                 "countの実装・検証・完了記録", "extraの提示・承認"])
            self.assertNotIn("再レビュー", guidance["message"])
        self.append({"type": "decision", "topic": "確認", "actor": "依頼者",
                     "outcome": "resolved", "reason": "確定"})
        parent = next(unit for unit in self.run_cli("status")["changes"] if unit["id"] == "count")
        self.assertTrue(parent["can_request"])

    def test_predecessor_guidance_respects_origin_review_limit(self):
        parent = self.handoff_to_reviewed_child()
        self.append(*({**self.review(parent["revision"], parent["impact_basis"]), "findings": ["根拠"]}
                      for _ in range(3)))
        for command in ("status", "next"):
            units = {unit["id"]: unit for unit in self.run_cli(command)["changes"]}
            self.assertTrue(any("継続するか人の判断" in reason
                                for reason in units["count"]["human_decisions"]))
            guidance, = units["extra"]["predecessor_guidance"]
            self.assertEqual(guidance["order"], ["countの継続判断", "countの再レビュー・再提示・再承認",
                                                 "countの実装・検証・完了記録", "extraの提示・承認"])

    def test_predecessor_guidance_for_presented_successor(self):
        change = self.bugfix()
        earlier = self.change.with_name("earlier.yaml")
        prior = {**change, "id": "earlier", "kind": "change"}
        del prior["symptom"], prior["reproduction"]
        self.write(earlier, prior)
        self.change = earlier
        unit = next(unit for unit in self.run_cli("status")["changes"] if unit["id"] == "earlier")
        self.defer_impacts(unit)
        self.append(self.review(unit["revision"], unit["impact_basis"]))
        self.run_cli("request", "earlier")
        self.change = earlier.with_name("count.yaml")
        unit = next(unit for unit in self.run_cli("status")["changes"] if unit["id"] == "count")
        self.append(self.review(unit["revision"], unit["impact_basis"]))
        requested = self.run_cli("request", "count")
        self.approve(requested["record"])
        for command in ("status", "next"):
            earlier_unit = next(unit for unit in self.run_cli(command)["changes"]
                                if unit["id"] == "earlier")
            self.assertIn("完了待ち（count）", " ".join(earlier_unit["stop_reasons"]))
            guidance, = earlier_unit["predecessor_guidance"]
            self.assertEqual(guidance["order"], ["countの実装・検証・完了記録", "earlierの承認"])
            self.assertNotIn("earlierの提示・承認", guidance["message"])
            self.assertNotIn("作成とレビューは進められます", guidance["message"])

    def test_predecessor_guidance_for_presented_parent(self):
        self.sample()
        self.request()
        path, child = self.add_child_test()
        extra = next(unit for unit in self.run_cli("status")["changes"] if unit["id"] == "extra")
        child["records"].append(self.review(extra["revision"], extra["impact_basis"]))
        self.write(path, child)
        for command in ("status", "next"):
            units = {unit["id"]: unit for unit in self.run_cli(command)["changes"]}
            self.assertTrue(units["count"]["can_approve"])
            self.assertIn("親の影響判断待ち（count）", units["extra"]["stop_reasons"][0])
            guidance, = units["extra"]["predecessor_guidance"]
            self.assertEqual(guidance["order"], ["countの影響判断", "extraの工程を再確認"])
            self.assertNotIn("親の提示を優先", guidance["message"])
            self.assertNotIn("提示・影響判断", guidance["message"])

    def test_renamed_successor_waits_for_parent_impact_decision(self):
        self.sample()
        self.request()
        path, child = self.add_child_test()
        target = child["targets"]["add"][0]
        units = {unit["id"]: unit for unit in self.run_cli("status")["changes"]}
        child["records"].append(self.review(units["extra"]["revision"],
                                            units["extra"]["impact_basis"]))
        self.write(path, child)
        decision = {"type": "impact", "target": target, "revision": units["count"]["revision"],
                    "basis": units["count"]["impact_basis"][target], "action": "include",
                    "actor": "依頼者", "reason": "追加テストを引き継ぐ", "successor": "extra"}
        self.append(decision)
        self.write(path.with_name("renamed.yaml"), {**child, "id": "renamed"})
        path.unlink()
        for command in ("status", "next"):
            units = {unit["id"]: unit for unit in self.run_cli(command)["changes"]}
            self.assertIn("引き継ぎ先の変更 extra がありません",
                          " ".join(units["count"]["stop_reasons"]))
            self.assertNotIn("predecessor_guidance", units["count"])
            self.assertNotIn("renamedの完了", "".join(units["count"]["next_actions"]))
            self.assertNotIn("can_request", units["renamed"])
            self.assertIn("親の対応範囲の判断待ち（count）",
                          " ".join(units["renamed"]["stop_reasons"]))
            guidance, = units["renamed"]["predecessor_guidance"]
            self.assertEqual(guidance["order"], ["countの影響判断", "renamedの工程を再確認"])
        self.run_cli("request", "renamed", expected=1)
        self.append({**decision, "successor": "renamed"})
        units = {unit["id"]: unit for unit in self.run_cli("status")["changes"]}
        self.assertTrue(units["count"]["can_approve"])
        self.assertIn("引き継ぎ元の変更の完了待ち（count）",
                      " ".join(units["renamed"]["stop_reasons"]))
        guidance, = units["renamed"]["predecessor_guidance"]
        self.assertEqual(guidance["order"], ["countの承認", "countの実装・検証・完了記録",
                                             "renamedの提示・承認"])

    def test_valid_defer_releases_child_during_parent_creation(self):
        self.sample()
        path, child = self.add_child_test()
        units = {unit["id"]: unit for unit in self.run_cli("status")["changes"]}
        self.defer_impacts(units["count"])
        self.append({**self.review(units["count"]["revision"], units["count"]["impact_basis"]),
                     "findings": ["根拠"]})
        child["records"].append(self.review(units["extra"]["revision"], units["extra"]["impact_basis"]))
        self.write(path, child)
        for command in ("status", "next"):
            units = {unit["id"]: unit for unit in self.run_cli(command)["changes"]}
            self.assertEqual(units["count"]["phase"], "作成")
            self.assertTrue(any("必須指摘" in reason for reason in units["count"]["stop_reasons"]))
            self.assertTrue(units["extra"]["can_request"])
            self.assertNotIn("predecessor_guidance", units["extra"])
            self.assertNotIn("判断待ち", "".join(units["extra"]["stop_reasons"]))
        parent = next(unit for unit in self.run_cli("status")["changes"] if unit["id"] == "count")
        self.append(self.review(parent["revision"], parent["impact_basis"]))
        extra = next(unit for unit in self.run_cli("status")["changes"] if unit["id"] == "extra")
        guidance, = extra["predecessor_guidance"]
        self.assertEqual(guidance["order"], ["countの提示・承認", "countの実装・検証・完了記録",
                                             "extraの提示・承認"])

    def test_predecessor_guidance_for_expired_approval_after_presentation(self):
        revision = self.sample()["revision"]
        self.append(self.review(revision), *self.approval(revision))
        self.write(self.req, {**self.read(self.req), "title": "文字数の再確認"})
        self.request()
        self.add_child_test("child")
        for command in ("status", "next"):
            child, parent = self.run_cli(command)["changes"]
            self.assertTrue(parent["can_approve"])
            guidance, = child["predecessor_guidance"]
            self.assertEqual(guidance["approval"], "expired")
            self.assertEqual(guidance["order"], ["countの再承認", "countの実装・検証・完了記録",
                                                 "childの提示・承認"])

    def test_predecessor_guidance_for_unapproved_handoff_during_creation(self):
        self.sample()
        path, child = self.add_child_test("child")
        child["records"].append({"type": "confirmation", "topic": "追加テスト", "owner": "依頼者", "evidence": "回答"})
        self.write(path, child)
        target = child["targets"]["add"][0]
        parent = self.run_cli("status")["changes"][1]
        self.append({"type": "impact", "target": target, "revision": parent["revision"],
                     "basis": parent["impact_basis"][target], "action": "include",
                     "actor": "依頼者", "reason": "追加テストを引き継ぐ", "successor": "child"})
        for command in ("status", "next"):
            child_unit, parent = self.run_cli(command)["changes"]
            self.assertEqual((parent["phase"], child_unit["phase"]), ("レビュー", "作成"))
            guidance, = child_unit["predecessor_guidance"]
            self.assertEqual(guidance["approval"], "none")
            self.assertIn("未承認", guidance["message"])
            self.assertEqual(guidance["order"], ["countのレビュー・提示・承認",
                                                 "countの実装・検証・完了記録", "childの提示・承認"])
            self.assertNotIn("predecessor_guidance", parent)

    def test_predecessor_guidance_omits_unrelated_changes(self):
        revision = self.sample()["revision"]
        self.append(self.review(revision), *self.approval(revision))
        policy = self.req.with_name("POL-COUNT-001.yaml")
        other = "POL-COUNT-002"
        self.write(policy.with_name(f"{other}.yaml"), {**self.read(policy), "id": other})
        change = self.read(self.change)
        self.write(self.change.with_name("other.yaml"), {
            **change, "id": "other", "targets": {**change["targets"], "add": [other]},
            "records": change["records"][:1],
        })
        for command in ("status", "next"):
            for unit in self.run_cli(command)["changes"]:
                self.assertNotIn("predecessor_guidance", unit)
                self.assertNotIn("引き継ぎ元", "".join(unit["next_actions"]))

    def test_handover_cycle_guides_revision_instead_of_completion_wait(self):
        self.sample()
        path, child = self.add_child_test("child")
        child.update(kind="change",
                     targets={"add": ["TEST-COUNT-002"], "update": [SPEC], "delete": []})
        self.write(path, child)
        units = {unit["id"]: unit for unit in self.run_cli("status")["changes"]}
        self.append({"type": "impact", "target": "TEST-COUNT-002",
                     "revision": units["count"]["revision"],
                     "basis": units["count"]["impact_basis"]["TEST-COUNT-002"],
                     "action": "include", "actor": "依頼者", "reason": "追加テストを引き継ぐ",
                     "successor": "child"})
        child = self.read(path)
        child["records"].append({"type": "impact", "target": TEST,
                                 "revision": units["child"]["revision"],
                                 "basis": units["child"]["impact_basis"][TEST],
                                 "action": "include", "actor": "依頼者",
                                 "reason": "既存テストを引き継ぐ", "successor": "count"})
        self.write(path, child)

        def assert_cycle(command):
            units = {unit["id"]: unit for unit in self.run_cli(command)["changes"]}
            for ident, unit in units.items():
                self.assertNotIn("can_request", unit)
                self.assertIn("明示的な引き継ぎが循環しています（child、count）",
                              unit["stop_reasons"])
                self.assertIn("引き継ぎの循環（child、count）を解消する判断",
                              unit["human_decisions"])
                guidance, = [entry for entry in unit["predecessor_guidance"] if "cycle" in entry]
                self.assertEqual(guidance["cycle"], ["child", "count"])
                self.assertEqual({(edge["change"], edge["target"], edge["successor"])
                                  for edge in guidance["cycle_handoffs"]},
                                 {("child", TEST, "count"),
                                  ("count", "TEST-COUNT-002", "child")})
                self.assertEqual(guidance["order"],
                                 ["循環する引き継ぎ判断の見直し", f"{ident}の工程を再確認"])
                self.assertIn("少なくとも1件", guidance["message"])
                self.assertIn("見送り（defer）", guidance["message"])
                self.assertIn(guidance["message"], unit["next_actions"])
                self.assertNotIn("の完了を待ち", "".join(unit["next_actions"]))
            return units

        for command in ("status", "next"):
            assert_cycle(command)
        self.assertIn("引き継ぎ 明示的な引き継ぎが循環しています",
                      self.run_cli("status", human=True))

        # レビューを終えて提示工程に入っても、相手の完了待ちではなく循環の解消を案内する。
        units = {unit["id"]: unit for unit in self.run_cli("status")["changes"]}
        self.append(self.review(units["count"]["revision"], units["count"]["impact_basis"]))
        child = self.read(path)
        child["records"].append(self.review(units["child"]["revision"],
                                            units["child"]["impact_basis"]))
        self.write(path, child)
        for command in ("status", "next"):
            units = assert_cycle(command)
            self.assertEqual({unit["phase"] for unit in units.values()}, {"承認"})

        # 1件を見送りへ記録し直すと循環は解消し、残りの引き継ぎだけが通常の順序になる。
        units = {unit["id"]: unit for unit in self.run_cli("status")["changes"]}
        child = self.read(path)
        child["records"].append({"type": "impact", "target": TEST,
                                 "revision": units["child"]["revision"],
                                 "basis": units["child"]["impact_basis"][TEST],
                                 "action": "defer", "actor": "依頼者", "reason": "別件として扱う"})
        self.write(path, child)
        units = {unit["id"]: unit for unit in self.run_cli("status")["changes"]}
        self.assertTrue(units["count"]["can_request"])
        self.assertNotIn("predecessor_guidance", units["count"])
        guidance, = units["child"]["predecessor_guidance"]
        self.assertNotIn("cycle", guidance)
        self.assertEqual(guidance["change"], "count")
        for unit in units.values():
            self.assertNotIn("循環", "".join(unit["stop_reasons"] + unit["human_decisions"]))

    def test_handover_cycle_with_approved_overlap_does_not_guide_completion_wait(self):
        # 承認済み単位の範囲予約による競合待機も、循環内では完了待ちとして案内しない。
        self.sample()
        self.approve(self.request()["record"])
        change = self.read(self.change)
        paths = {"count": self.change}
        for index, ident in enumerate(("b", "c", "d"), start=2):
            test_id = f"TEST-COUNT-00{index}"
            test = self.read(self.req.with_name(f"{TEST}.yaml"))
            self.write(self.req.with_name(f"{test_id}.yaml"), {**test, "id": test_id})
            paths[ident] = self.change.with_name(f"{ident}.yaml")
            self.write(paths[ident], {
                **change, "id": ident, "kind": "change",
                "targets": {"add": [test_id], "update": [SPEC], "delete": []},
                "records": change["records"][:1],
            })
        units = {unit["id"]: unit for unit in self.run_cli("status")["changes"]}
        handoffs = {"count": ("TEST-COUNT-002", "b"), "b": ("TEST-COUNT-003", "c"),
                    "c": ("TEST-COUNT-004", "d"), "d": (TEST, "count")}
        for ident, (target, successor) in handoffs.items():
            data = self.read(paths[ident])
            for key, basis in units[ident]["impact_basis"].items():
                decision = {"type": "impact", "target": key,
                            "revision": units[ident]["revision"], "basis": basis,
                            "action": "defer", "actor": "依頼者", "reason": "別件として扱う"}
                if key == target:
                    decision.update(action="include", reason="テストを引き継ぐ",
                                    successor=successor)
                data["records"].append(decision)
            if ident != "count":
                data["records"].append(self.review(units[ident]["revision"],
                                                   units[ident]["impact_basis"]))
            self.write(paths[ident], data)
        for command in ("status", "next"):
            units = {unit["id"]: unit for unit in self.run_cli(command)["changes"]}
            for unit in units.values():
                guidance = [entry for entry in unit["predecessor_guidance"] if "cycle" in entry]
                self.assertEqual(len(guidance), 1)
                self.assertEqual(guidance[0]["cycle"], ["b", "c", "count", "d"])
                self.assertNotIn("の完了を待ち", "".join(unit["next_actions"]))
                self.assertNotIn("can_request", unit)
            # 競合待機のある c でも、順序は循環解消と工程の再確認だけになる。
            guidance, = units["c"]["predecessor_guidance"]
            self.assertEqual(guidance["order"],
                             ["循環する引き継ぎ判断の見直し", "cの工程を再確認"])
        self.assertNotIn("の完了を待ち", self.run_cli("status", human=True))

    def test_handover_cycles_finds_longer_cycles_and_ignores_closed_units(self):
        def records(*edges):
            return [{"type": "impact", "target": target, "action": "include",
                     "successor": successor} for target, successor in edges]

        units = [{"id": ident, "phase": "作成"} for ident in ("a", "b", "c", "d")]
        cycles = handover_cycles(units, {
            "a": records(("X-1", "b")),
            "b": records(("X-2", "c")),
            "c": records(("X-3", "a"), ("X-4", "d")),
            "d": [],
        })
        self.assertEqual({ident: cycle["changes"] for ident, cycle in cycles.items()},
                         {ident: ["a", "b", "c"] for ident in ("a", "b", "c")})
        self.assertEqual(len(cycles["a"]["handoffs"]), 3)

        units[2]["phase"] = "完了"
        self.assertEqual(handover_cycles(units, {
            "a": records(("X-1", "b")), "b": records(("X-2", "c")),
            "c": records(("X-3", "a")), "d": [],
        }), {})

    def test_successor_can_request_after_origin_completes(self):
        # 提示前の引き継ぎでも、元の完了後は引き継ぎ先が提示へ進める。
        revision = self.sample()["revision"]
        semantic = self.start_verification(revision)
        self.append({**semantic, "target": R1}, {**semantic, "target": R2})
        path, child = self.add_child_test("child")
        target = child["targets"]["add"][0]
        parent = next(unit for unit in self.run_cli("status")["changes"] if unit["id"] == "count")
        self.append({"type": "impact", "target": target, "revision": revision,
                     "basis": parent["impact_basis"][target], "action": "include",
                     "actor": "依頼者", "reason": "追加テストを引き継ぐ",
                     "successor": "child"}, self.plan(parent))
        for command in ("status", "next"):
            child_unit, parent = self.run_cli(command)["changes"]
            self.assertTrue(parent["converge"]["ready"])
            guidance, = child_unit["predecessor_guidance"]
            self.assertEqual(guidance["approval"], "valid")
            self.assertIn("承認は有効", guidance["message"])
            self.assertEqual(guidance["order"], ["countの完了記録", "childの提示・承認"])
        self.complete()
        for command in ("status", "next"):
            for unit in self.run_cli(command)["changes"]:
                self.assertNotIn("predecessor_guidance", unit)
                self.assertNotIn("引き継ぎ元", "".join(unit["next_actions"]))
        child_unit = next(unit for unit in self.run_cli("status")["changes"] if unit["id"] == "child")
        child["records"].append(self.review(child_unit["revision"], child_unit["impact_basis"]))
        self.write(path, child)
        child_unit = next(unit for unit in self.run_cli("status")["changes"] if unit["id"] == "child")
        self.assertTrue(child_unit["can_request"])
        self.run_cli("request", "child")

    def test_status_human_output_survives_invalid_impact_decision(self):
        self.sample()
        change = self.read(self.change)
        change["targets"]["add"] = [REQ]
        self.write(self.change, change)
        result = self.run_cli("status")
        target = result["impact_candidates"][0]
        # action がなく根拠も一致しない不正な判断記録でも、人向け表示は落ちない。
        self.append({"type": "impact", "target": target, "revision": result["revision"],
                     "basis": "0" * 64, "actor": "依頼者", "reason": "手編集ミス"})
        output = self.run_cli("status", human=True, expected=1)
        self.assertIn("'action' is a required property", output)
        self.assertIn(f"影響候補 {target}", output)

    def test_handoff_waits_during_recheck_after_unlink(self):
        self.sample()
        self.approve(self.request()["record"])
        path, child = self.add_child_test("child")
        target = child["targets"]["add"][0]
        parent = self.run_cli("status")["changes"][1]
        decision = {"type": "impact", "target": target, "revision": parent["revision"],
                    "basis": parent["impact_basis"][target], "action": "include",
                    "actor": "依頼者", "reason": "追加テストを引き継ぐ", "successor": "child"}
        self.append(decision)
        other = "REQ-OTHER-001"
        self.write(self.req.with_name(f"{other}.yaml"), {**self.read(self.req), "id": other,
                   "upstream": [], "uses_terms": [], "uses_params": []})
        test = self.req.with_name(f"{target}.yaml")
        self.write(test, {**self.read(test), "upstream": [{"relation": "verifies", "id": other}]})
        next_unit, parent = self.run_cli("status")["changes"]
        child["records"].append(self.review(next_unit["revision"]))
        self.write(path, child)
        next_unit, parent = self.run_cli("status")["changes"]
        self.assertIn("リンク解除", parent["stop_reasons"][0])
        self.assertIn("要再確認", parent["stop_reasons"][0])
        self.assertNotIn("can_request", next_unit)
        self.assertIn("完了待ち（count）", next_unit["stop_reasons"][0])
        self.run_cli("request", "child", expected=1)
        self.write(path.with_name("other.yaml"), {**child, "id": "other"})
        decision["basis"] = parent["impact_basis"][target]
        self.append({**decision, "successor": "other"})
        next_unit, parent, replacement = self.run_cli("status")["changes"]
        self.assertTrue(next_unit["can_request"])
        self.assertNotIn("predecessor_guidance", next_unit)
        self.assertIn("完了待ち（count）", replacement["stop_reasons"][0])
        self.assertIn("count", [g["change"] for g in replacement["predecessor_guidance"]])
        self.assertNotIn("can_request", replacement)
        decision.pop("successor")
        self.append({**decision, "action": "defer", "reason": "別の要件に移したため"})
        for command in ("status", "next"):
            next_unit, _, replacement = self.run_cli(command)["changes"]
            self.assertNotIn("predecessor_guidance", next_unit)
            self.assertEqual([g["change"] for g in replacement["predecessor_guidance"]], ["child"])
            self.assertNotIn("count", "".join(replacement["stop_reasons"]))
        self.run_cli("request", "child")

    def test_handoff_waits_after_candidate_deletion(self):
        self.sample()
        self.approve(self.request()["record"])
        path, child = self.add_child_test("child")
        target = child["targets"]["add"][0]
        built = self.run_cli("build")
        parent = built["changes"][1]
        decision = {"type": "impact", "target": target, "revision": parent["revision"],
                    "basis": parent["impact_basis"][target], "action": "include",
                    "actor": "依頼者", "reason": "追加テストを引き継ぐ", "successor": "child"}
        self.append(decision)
        self.req.with_name(f"{target}.yaml").unlink()
        child.update(kind="change", base_revision=built["project_revision"],
                     targets={"add": [], "update": [], "delete": [target]})
        self.write(path, child)
        next_unit, parent = self.run_cli("status")["changes"]
        self.assertIn("要再確認", parent["stop_reasons"][0])
        self.append({**decision, "basis": parent["impact_basis"][target], "reason": "テストを削除"})
        child["records"].append(self.review(next_unit["revision"]))
        self.write(path, child)
        next_unit, parent = self.run_cli("status")["changes"]
        self.assertEqual(parent["phase"], "実装")
        self.assertIn("完了待ち（count）", next_unit["stop_reasons"][0])
        self.assertNotIn("can_request", next_unit)

    def test_child_implementation_preserves_verified_parent(self):
        revision = self.sample()["revision"]
        semantic = self.start_verification(revision)
        self.append({**semantic, "target": R1}, {**semantic, "target": R2})
        self.complete()
        path, child = self.add_child_test()
        extra = self.run_cli("status")["changes"][1]
        child["records"].append(self.review(extra["revision"]))
        self.write(path, child)
        self.assertIn("提示", self.run_cli("next")["changes"][1]["next_actions"][0])
        child["records"].extend(self.approval(extra["revision"], "2026-01-02T00:00:00Z"))
        self.write(path, child)
        parent, extra = self.run_cli("status")["changes"]
        self.assertEqual((parent["phase"], extra["phase"]), ("完了", "実装"))
        (self.root / "code.py").write_text("pass\n")
        parent, extra = self.run_cli("status")["changes"]
        self.assertEqual((parent["phase"], extra["phase"]), ("完了", "実装"))
        self.assertEqual(parent["revision"], revision)
        self.assertEqual(parent["implementation_version"], semantic["implementation"])
        self.append({"type": "question", "topic": "追加の仕様"})
        parent, extra = self.run_cli("next")["changes"]
        self.assertEqual((parent["phase"], extra["phase"]), ("完了", "実装"))
        # 完了記録より前のテストが欠けると、現物の版で再検証が必要になる。
        change = self.read(self.change)
        change["records"] = [r for r in change["records"] if r["type"] not in ("test", "question")]
        self.write(self.change, change)
        parent, extra = self.run_cli("status")["changes"]
        self.assertEqual(parent["phase"], "検証")
        self.assertIn("完了待ち（count）", extra["stop_reasons"][0])

    def test_child_handoff_survives_reapproval_and_later_update(self):
        revision = self.sample()["revision"]
        semantic = self.start_verification(revision)
        self.append({**semantic, "target": R1}, {**semantic, "target": R2})
        self.complete()
        path, child = self.add_child_test()
        child_id = child["targets"]["add"][0]
        test = self.req.with_name(f"{child_id}.yaml")
        extra = self.run_cli("status")["changes"][1]
        child["records"].extend([self.review(extra["revision"]),
                                 *self.approval(extra["revision"], "2026-01-02T00:00:00Z")])
        self.write(path, child)
        self.assertEqual(self.run_cli("status")["changes"][1]["phase"], "実装")
        (self.root / "code.py").write_text("pass\n")
        self.write(test, {**self.read(test), "title": "追加の確認"})
        parent, extra = self.run_cli("status")["changes"]
        self.assertEqual((parent["phase"], extra["phase"]), ("完了", "作成"))
        child["records"].extend([self.review(extra["revision"]),
                                 *self.approval(extra["revision"], "2026-01-03T00:00:00Z")])
        self.write(path, child)
        parent, extra = self.run_cli("status")["changes"]
        self.assertEqual((parent["phase"], extra["phase"]), ("完了", "実装"))
        self.assertEqual(parent["implementation_version"], semantic["implementation"])
        (self.root / "code.py").write_text("# Implements: SPEC-COUNT-001\n")
        child["records"].append(self.boundary(extra["revision"]))
        child["records"].append({"type": "implementation", "revision": extra["revision"],
                                 "files": ["code.py"], "bindings": self.bindings(), "tests": [child_id], "semantic_targets": [R1, R2]})
        self.write(path, child)
        unit = self.run_cli("status")["changes"][1]
        version = unit["implementation_version"]
        outcome = {**semantic, "revision": extra["revision"], "implementation": version}
        child["records"].extend([self.plan(unit), {**outcome, "target": R1}, {**outcome, "target": R2},
                                 {**outcome, "type": "test", "target": child_id, "acceptance": "pass",
                                  "input": unit["test_inputs"][child_id]},
                                 self.implementation_review({"revision": extra["revision"], "implementation": version})])
        self.write(path, child)
        self.complete("extra")
        self.assertEqual(self.run_cli("status")["changes"][1]["phase"], "完了")
        update = {**child, "id": "update", "kind": "change", "base_revision": extra["revision"],
                  "targets": {"add": [], "update": [child_id], "delete": []}, "records": child["records"][:1]}
        self.write(path.with_name("update.yaml"), update)
        self.write(test, {**self.read(test), "title": "次の確認"})
        parent, extra, successor = self.run_cli("status")["changes"]
        self.assertEqual((parent["phase"], extra["phase"]), ("完了", "完了"))
        update["records"].append(self.review(successor["revision"]))
        self.write(path.with_name("update.yaml"), update)
        self.assertIn("提示", self.run_cli("next")["changes"][2]["next_actions"][0])

    def test_unverified_implementation_blocks_update_and_deletion(self):
        revision = self.sample()["revision"]
        semantic = self.start_verification(revision)
        self.append({**semantic, "target": R1}, {**semantic, "target": R2})
        self.ready()
        change = self.read(self.change)
        path = self.change.with_name("update.yaml")
        test = self.req.with_name(f"{TEST}.yaml")
        for action in ("update", "delete"):
            with self.subTest(action=action):
                targets = {"add": [], "update": [], "delete": [], action: [TEST]}
                update = {**change, "id": "update", "kind": "change", "base_revision": revision,
                          "targets": targets, "records": change["records"][:1]}
                self.write(path, update)
                (self.root / "code.py").write_text("pass\n")
                if action == "update":
                    self.write(test, {**self.read(test), "title": "変更"})
                else:
                    test.unlink()
                successor = self.run_cli("status")["changes"][1]
                update["records"].append(self.review(successor["revision"]))
                self.write(path, update)
                parent, successor = self.run_cli("status")["changes"]
                self.assertEqual(parent["phase"], "作成")
                self.assertNotEqual(parent["revision"], revision)
                self.assertEqual(successor["phase"], "承認")
                self.assertIn("完了待ち（count）", successor["stop_reasons"][0])
                update["records"].extend(self.approval(successor["revision"], "2026-01-02T00:00:00Z"))
                self.write(path, update)
                self.assertEqual(self.run_cli("status")["changes"][1]["phase"], "承認")

    def test_exception_expiration_before_and_after_completion(self):
        revision = self.sample()["revision"]
        semantic = self.start_verification(revision)
        waiver = {**self.exception(revision, R1), "implementation": semantic["implementation"]}
        self.append({**semantic, "target": R1, "result": "partial"}, {**semantic, "target": R2}, waiver)
        completion = self.ready()
        change = self.read(self.change)
        self.assertEqual(completion["exceptions"], [{
            "topic": R1, "implementation": semantic["implementation"], "revision": revision, "expires": "2099-01-01"
        }])
        self.append({**waiver, "expires": "2000-01-01"})
        self.append_completion_record(completion)
        parent = self.run_cli("next")
        self.assertEqual(parent["phase"], "検証")
        self.assertIn("期限切れ", parent["stop_reasons"][0])
        self.write(self.change, change)
        path = self.change.with_name("update.yaml")
        update = {**change, "id": "update", "kind": "change", "base_revision": revision,
                  "targets": {"add": [], "update": [TEST], "delete": []}, "records": change["records"][:1]}
        self.write(path, update)
        test = self.req.with_name(f"{TEST}.yaml")
        self.write(test, {**self.read(test), "title": "変更"})
        successor = self.run_cli("status")["changes"][1]
        update["records"].extend([self.review(successor["revision"]),
                                  *self.approval(successor["revision"], "2026-01-02T00:00:00Z")])
        self.write(path, update)
        parent, successor = self.run_cli("status")["changes"]
        self.assertEqual(parent["phase"], "作成")
        self.assertNotEqual(parent["revision"], revision)
        self.assertIn("完了待ち（count）", successor["stop_reasons"][0])
        self.write(self.change, change)
        self.write(test, self.read(ROOT / "examples/sample/specs/yaml/items/TEST-COUNT-001.yaml"))
        self.complete()
        self.append({**waiver, "expires": "2000-01-01"})
        self.write(test, {**self.read(test), "title": "変更"})
        parent, successor = self.run_cli("status")["changes"]
        self.assertEqual((parent["phase"], successor["phase"]), ("完了", "実装"))

    def test_approval_guidance_before_and_after_child_review(self):
        self.sample()
        shown = self.request()["record"]
        guidance = ("提示された版の差分と詳細を人が確認する。提示文は references/review.md の定型に従い、"
                    "返信に依頼IDを含めるよう求めない")
        for command in ("next", "status"):
            self.assertEqual(self.run_cli(command)["next_actions"][0], guidance)
            self.assertIn(guidance, self.run_cli(command, human=True))

        self.approve(shown)
        path, child = self.add_child_test()
        child["records"].append(self.review(self.run_cli("status")["changes"][1]["revision"]))
        self.write(path, child)
        waiting = "count の完了を待ち、対象と依存先の競合が解消したら工程を再確認して再開する"
        for command in ("next", "status"):
            parent, extra = self.run_cli(command)["changes"]
            self.assertEqual((parent["phase"], extra["phase"]), ("実装", "承認"))
            guidance, = extra["predecessor_guidance"]
            self.assertEqual(guidance["order"], ["countの実装・検証・完了記録", "extraの提示・承認"])
            self.assertEqual(extra["next_actions"], [waiting, guidance["message"]])
            output = self.run_cli(command, human=True)
            self.assertIn(waiting, output)
            references = output.split("参照文書（パスはスキルフォルダ基準）\n")[1]
            self.assertIn("references/implementation.md（count）", references)
            self.assertEqual(references.count("references/review.md"), 1)
            self.assertEqual(references.count("references/core.md"), 1)

    def test_child_approval_requires_current_parent_verification(self):
        revision = self.sample()["revision"]
        semantic = self.start_verification(revision)
        self.append({**semantic, "target": R1}, {**semantic, "target": R2})
        self.ready()
        path, child = self.add_child_test()
        extra = self.run_cli("status")["changes"][1]
        child["records"].append(self.review(extra["revision"]))
        self.write(path, child)
        (self.root / "code.py").write_text("pass\n")
        parent, extra = self.run_cli("status")["changes"]
        self.assertEqual(parent["phase"], "検証")
        self.assertIn("完了待ち（count）", extra["stop_reasons"][0])
        child["records"].extend(self.approval(extra["revision"], "2026-01-02T00:00:00Z"))
        self.write(path, child)
        parent, extra = self.run_cli("next")["changes"]
        self.assertEqual(parent["phase"], "検証")
        self.assertEqual(extra["phase"], "承認")
        self.assertIn("完了待ち（count）", extra["stop_reasons"][0])

    def test_child_waits_for_parent_decision_before_presentation(self):
        self.sample()
        self.append({"type": "question", "topic": "対象範囲"})
        path, child = self.add_child_test()
        child["id"] = "a-child"
        extra = self.run_cli("status")["changes"][1]
        child["records"].append(self.review(extra["revision"]))
        self.write(path, child)
        for command in ("status", "next"):
            parent, extra = self.run_cli(command)["changes"]
            self.assertEqual(parent["phase"], "聞き取り")
            self.assertIn("親の未決事項の解消待ち（count）", extra["stop_reasons"][0])
            self.assertIn("count の未決事項を解消し、工程を再確認する", extra["next_actions"][0])
            guidance, = extra["predecessor_guidance"]
            self.assertEqual(guidance["order"], ["countの未決事項の解消", "a-childの工程を再確認"])
            self.assertNotIn("承認を求める", self.run_cli(command, human=True))
        self.change.unlink()
        self.assertIn("提示", self.run_cli("next")["changes"][0]["next_actions"][0])

    def test_invalid_parent_blocks_child_using_valid_approval_prefix(self):
        revision = self.sample()["revision"]
        path, child = self.add_child_test()
        extra = self.run_cli("status")["changes"][1]
        extra_revision = extra["revision"]
        child["records"].append(self.review(extra_revision))
        base = self.read(self.change)
        bad = {"type": "approval", "actor": "依頼者"}
        approved = [self.review(revision), *self.approval(revision)]
        for child_approved in (False, True):
            if child_approved:
                child["records"].extend(self.approval(extra_revision, "2026-01-02T00:00:00Z"))
            self.write(path, child)
            for parent_approved in (False, True):
                with self.subTest(child_approved=child_approved, parent_approved=parent_approved):
                    history = [*approved, bad] if parent_approved else [bad, *approved]
                    self.write(self.change, {**base, "records": base["records"] + history})
                    for command in ("validate", "status", "next"):
                        result = self.run_cli(command, expected=1)
                        parent, extra = result["changes"]
                        self.assertEqual(result["errors"][0]["category"], "approval")
                        self.assertEqual(parent["phase"], "作成")
                        self.assertIn("検証エラー", extra["stop_reasons"][0])
                        self.assertEqual("完了待ち（count）" in extra["stop_reasons"][-1], parent_approved)
                        self.assertNotIn("completion_template", extra)
                        if command == "validate":
                            continue
                        self.assertNotIn("提示", "".join(extra["next_actions"]))
                        self.assertNotIn("実装", "".join(extra["next_actions"]))

    def test_predecessor_guidance_after_missing_addition_is_fixed(self):
        revision = self.sample()["revision"]
        self.append(self.review(revision), *self.approval(revision))
        path, child = self.add_child_test()
        child["targets"]["update"] = [SPEC]
        self.write(path, child)
        self.req.with_name(f"{child['targets']['add'][0]}.yaml").unlink()
        for command in ("status", "next"):
            parent, extra = self.run_cli(command, expected=1)["changes"]
            self.assertEqual(extra["phase"], "作成")
            guidance, = extra["predecessor_guidance"]
            self.assertEqual((guidance["change"], guidance["approval"]), ("count", "valid"))
            actions = extra["next_actions"]
            self.assertIn("登録したIDで", actions[0])
            self.assertIn("再検証", actions[1])
            self.assertIn("検証エラー解消後", guidance["message"])
            self.assertEqual(actions[-1], guidance["message"])
            self.assertNotIn("作成とレビューは進められます", "".join(actions))
            output = self.run_cli(command, expected=1, human=True)
            self.assertIn(guidance["message"], output)
            self.assertNotIn("作成とレビューは進められます", output)

    def test_shared_spec_error_preserves_wait_for_approved_parent(self):
        revision = self.sample()["revision"]
        self.append(self.review(revision), *self.approval(revision))
        path, child = self.add_child_test()
        extra = self.run_cli("status")["changes"][1]
        child["records"].append(self.review(extra["revision"]))
        self.write(path, child)
        spec_path = self.req.with_name(f"{SPEC}.yaml")
        spec = self.read(spec_path)
        spec["upstream"][0]["id"] = "REQ-COUNT-999"
        self.write(spec_path, spec)
        for command in ("validate", "status", "next"):
            parent, extra = self.run_cli(command, expected=1)["changes"]
            self.assertEqual(parent["phase"], "作成")
            self.assertEqual(extra["phase"], "作成")
            self.assertIn("検証エラー", extra["stop_reasons"][0])
            self.assertIn("完了待ち（count）", extra["stop_reasons"][-1])
            if command == "validate":
                continue
            actions = "".join(extra["next_actions"])
            self.assertIn("再検証", actions)
            self.assertIn("count の完了を待ち", actions)
            self.assertNotIn("提示", actions)
            self.assertNotIn("実装", actions)
            self.assertNotIn("completion_template", extra)

    def test_child_waits_for_approved_parent(self):
        revision = self.sample()["revision"]
        self.append(self.review(revision), *self.approval(revision))
        self.assertEqual(self.run_cli("status")["phase"], "実装")
        path, child = self.add_child_test()
        child_id = child["targets"]["add"][0]
        parent, extra = self.run_cli("status")["changes"]
        self.assertEqual(parent["phase"], "実装")
        self.assertEqual(parent["revision"], revision)
        self.assertIn(child_id, parent["impact_candidates"])
        self.assertIn(child_id, parent["impact_basis"])
        extra_revision = extra["revision"]
        child["records"].append(self.review(extra_revision))
        self.write(path, child)
        for approved in (False, True):
            if approved:
                child["records"].extend(self.approval(extra_revision, "2026-01-02T00:00:00Z"))
                self.write(path, child)
            parent, extra = self.run_cli("next")["changes"]
            self.assertEqual(parent["phase"], "実装")
            self.assertEqual(extra["phase"], "承認")
            self.assertIn("完了待ち（count）", extra["stop_reasons"][0])

    def test_completion_confirmation_blocks_child_and_overlapping_update(self):
        self.sample()
        spec = self.req.with_name(f"{SPEC}.yaml")
        pending = {"what": "最終確認", "owner": "依頼者", "evidence": "回答", "blocks": "完了"}
        self.write(spec, {**self.read(spec), "pending_confirmations": [pending]})
        revision = self.run_cli("status")["revision"]
        semantic = self.start_verification(revision)
        self.append({**semantic, "target": R1}, {**semantic, "target": R2})
        child = "TEST-COUNT-002"
        test = self.req.with_name(f"{TEST}.yaml")
        self.write(test.with_name(f"{child}.yaml"), {**self.read(test), "id": child})
        self.append(self.plan(self.run_cli("status")["changes"][0]))
        change = self.read(self.change)
        for ident, targets in (("extra", {"add": [child], "update": [], "delete": []}),
                               ("update", {"add": [], "update": [SPEC], "delete": []})):
            path = self.change.with_name(f"{ident}.yaml")
            unit = {**change, "id": ident, "targets": targets, "records": change["records"][:1]}
            if ident == "update":
                unit["base_revision"] = revision
            self.write(path, unit)
            units = {u["id"]: u for u in self.run_cli("status")["changes"]}
            current = units[ident]
            for key, basis in current["impact_basis"].items():
                unit["records"].append({"type": "impact", "target": key, "revision": current["revision"],
                                        "basis": basis, "action": "defer", "actor": "依頼者", "reason": "別件"})
            unit["records"].append(self.review(current["revision"], current["impact_basis"]))
            self.write(path, unit)
            units = {u["id"]: u for u in self.run_cli("status")["changes"]}
            self.assertEqual(units["count"]["phase"], "検証")
            self.assertIn("最終確認", units["count"]["stop_reasons"][0])
            for key in units.keys() - {"count"}:
                self.assertIn("完了待ち（count）", units[key]["stop_reasons"][0])
        unit["records"].extend(self.approval(units["update"]["revision"], "2026-01-02T00:00:00Z"))
        self.write(path, unit)
        parent, extra, update = self.run_cli("next")["changes"]
        self.assertEqual(parent["phase"], "検証")
        self.assertIn("最終確認", parent["stop_reasons"][0])
        self.assertIn("完了待ち（count）", extra["stop_reasons"][0])
        self.assertIn("完了待ち（count）", update["stop_reasons"][0])
        self.write(path, {**unit, "records": unit["records"][:-2]})
        self.append(self.exception(revision, "最終確認"))
        parent, extra, _ = self.run_cli("status")["changes"]
        self.assertIn("TEST-COUNT-002", parent["stop_reasons"][0])
        self.assertIn("完了待ち（count）", extra["stop_reasons"][0])
        self.append({"type": "impact", "target": child, "revision": revision, "basis": parent["impact_basis"][child],
                     "action": "defer", "actor": "依頼者", "reason": "別の変更単位で扱う"})
        completion = self.ready()
        self.assertEqual(completion["impact_candidates"], [child])
        self.assertEqual(completion["impact_decisions"][child]["basis"], parent["impact_basis"][child])
        verified = self.read(self.change)
        for invalid in ({"impact_decisions": {}}, {"impact_basis": {child: "0" * 64}}):
            self.write(self.change, verified)
            self.append_completion_record({**completion, **invalid})
            self.ready()
        self.write(self.change, verified)
        include = {**completion["impact_decisions"][child], "action": "include"}
        self.append(include)
        self.append_completion_record({**completion, "impact_decisions": {child: include}})
        self.assertIn("successor", self.run_cli("status")["changes"][0]["stop_reasons"][0])
        self.write(self.change, verified)
        self.complete()
        self.append(include)
        parent, extra, _ = self.run_cli("next")["changes"]
        self.assertEqual(parent["phase"], "完了")
        self.assertIn("提示", extra["next_actions"][0])

    def test_completion_uses_recorded_date_for_confirmation_and_semantic_exceptions(self):
        self.sample()
        pending = {"what": "最終確認", "owner": "依頼者", "evidence": "回答", "blocks": "完了"}
        self.write(self.req, {**self.read(self.req), "pending_confirmations": [pending]})
        revision = self.run_cli("status")["revision"]
        semantic = self.start_verification(revision)
        self.append({**semantic, "target": R1}, {**semantic, "target": R2, "result": "partial"})
        waivers = [self.exception(revision, pending["what"]),
                   {**self.exception(revision, R2), "implementation": semantic["implementation"]}]
        self.append(*waivers)
        completion = self.ready()
        self.assertEqual(completion["pending_confirmations"], [pending])
        self.assertCountEqual([e["topic"] for e in completion["exceptions"]], [pending["what"], R2])
        verified = self.read(self.change)
        verified["records"] = [r for r in verified["records"] if r["type"] != "exception"]
        for topic in (pending["what"], R2):
            with self.subTest(topic=topic):
                self.write(self.change, verified)
                expires = max(date.today(), date(2026, 1, 10))
                self.append(*({**w, "expires": expires.isoformat()} if w["topic"] == topic else w for w in waivers))
                after = expires + timedelta(days=1)
                self.complete(at=f"{after}T00:00:00+09:00", expected=1)
                self.assertEqual(self.run_cli("status")["phase"], "検証")
                self.complete(at=f"{expires}T23:59:59+09:00")
                self.append({**self.exception(revision, topic), "expires": "2000-01-01"})
                self.write(self.req, {**self.read(self.req), "pending_confirmations": [
                    {**pending, "what": "新しい確認"}]})
                self.assertEqual(self.run_cli("next")["phase"], "完了")
                self.write(self.req, {**self.read(self.req), "pending_confirmations": [pending]})

    def test_handover_confirmation_shares_semantic_exception(self):
        self.sample()
        pending = {"what": "実機確認", "owner": "依頼者", "evidence": "操作結果",
                   "blocks": "完了", "due": "2099-01-01", "target": R2}
        self.write(self.req, {**self.read(self.req), "pending_confirmations": [pending]})
        revision = self.run_cli("status")["revision"]
        semantic = self.start_verification(revision)
        self.append({**semantic, "target": R1}, {**semantic, "target": R2, "result": "unknown"})
        self.append({**self.exception(revision, R2), "implementation": semantic["implementation"]})
        completion = self.ready()
        self.assertEqual(completion["pending_confirmations"], [pending])
        self.assertEqual([e["topic"] for e in completion["exceptions"]], [R2])
        self.complete()
        handover = self.run_cli("next")["handover_confirmations"]
        self.assertEqual(len(handover), 1)
        self.assertEqual(handover[0]["target"], R2)
        self.assertEqual(handover[0]["due"], "2099-01-01")
        self.assertFalse(handover[0]["overdue"])
        # 解消の途中で文言・担当・期限が変わっても、対象IDで追い、現在の内容で一度だけ示す。
        updated = {**pending, "what": "実機で再確認", "owner": "承認者", "due": "2099-02-01"}
        spec = self.req.with_name(f"{SPEC}.yaml")
        self.write(self.req, {**self.read(self.req), "pending_confirmations": [updated]})
        self.write(spec, {**self.read(spec), "pending_confirmations": [updated]})
        handover = self.run_cli("next")["handover_confirmations"]
        self.assertEqual(len(handover), 1)
        self.assertEqual(handover[0]["what"], "実機で再確認")
        self.assertEqual(handover[0]["owner"], "承認者")
        self.assertEqual(handover[0]["due"], "2099-02-01")
        verification = (Path(__file__).resolve().parents[1]
                        / "skills/tora/references/verification.md").read_text()
        for text in ("確認待ちを作る手順は次のとおりである",
                     "完了記録は手書きせず",
                     "同じ対象IDには確認待ちを1件にまとめる",
                     "同じ対象IDの行が複数あると一部が見えなくなる",
                     "すでに同じ対象IDの行が複数ある場合は、完了前に1件へまとめる",
                     "確認待ちを削除するのは合格を記録するときであり、確認の途中では消さない"):
            self.assertIn(text, verification)

    def handover_setup(self, pending, result="unknown", topic=None, partial_reason=None):
        self.sample()
        self.write(self.req, {**self.read(self.req), "pending_confirmations": [pending]})
        revision = self.run_cli("status")["revision"]
        semantic = self.start_verification(revision)
        record = {**semantic, "target": R2, "result": result}
        if partial_reason:
            record["partial_reason"] = partial_reason
        self.append({**semantic, "target": R1}, record)
        self.append({**self.exception(revision, topic or pending.get("target") or pending["what"]),
                     "implementation": semantic["implementation"]})

    def test_handover_confirmation_requires_due(self):
        pending = {"what": "実機確認", "owner": "依頼者", "evidence": "操作結果",
                   "blocks": "完了", "target": R2}
        self.handover_setup(pending)
        result = self.complete(expected=1)
        self.assertIn("期限 due が必要", " ".join(result["stop_reasons"]))

    def test_handover_confirmation_rejects_fail(self):
        pending = {"what": "実機確認", "owner": "依頼者", "evidence": "操作結果",
                   "blocks": "完了", "due": "2099-01-01", "target": R2}
        self.handover_setup(pending, result="fail")
        result = self.complete(expected=1)
        self.assertIn("引き継げません", " ".join(result["stop_reasons"]))

    def test_handover_confirmation_rejects_implementation_gap(self):
        pending = {"what": "実機確認", "owner": "依頼者", "evidence": "操作結果",
                   "blocks": "完了", "due": "2099-01-01", "target": R2}
        self.handover_setup(pending, result="partial", partial_reason="implementation_gap")
        result = self.run_cli("status")
        self.assertNotIn("completion_template", result["changes"][0])
        self.assertIn("引き継げません", " ".join(result["stop_reasons"]))
        result = self.complete(expected=1)
        self.assertIn("引き継げません", " ".join(result["stop_reasons"]))

    def test_handover_confirmation_rejects_rejudgeable(self):
        self.sample()
        pending = {"what": "実機確認", "owner": "依頼者", "evidence": "操作結果",
                   "blocks": "完了", "due": "2099-01-01", "target": R2}
        self.write(self.req, {**self.read(self.req), "pending_confirmations": [pending]})
        revision = self.run_cli("status")["revision"]
        semantic = self.start_verification(revision)
        self.append({**semantic, "target": R1},
                    {**semantic, "target": R2, "result": "partial",
                     "partial_reason": "rejudgeable", "evidence": "証拠を読み直せば判定できる"})
        # 例外候補の段階で、そのまま引き継げない制約を示す。
        result = self.run_cli("status")
        candidates = result["changes"][0]["exception_candidates"]
        self.assertEqual([c["target"] for c in candidates], [R2])
        self.assertIn("再判定可能なpartialのため、そのまま実機確認待ちとして引き継げない",
                      candidates[0]["handover_note"])
        self.assertTrue(any("そのまま実機確認待ちとして引き継げない" in action
                            for action in result["next_actions"]))
        # 例外を記録しても、再判定するまでは完了できない。
        self.append({**self.exception(revision, R2), "implementation": semantic["implementation"]})
        result = self.run_cli("status")
        self.assertNotIn("completion_template", result["changes"][0])
        self.assertIn("再判定可能なpartialは、実機確認待ちとして引き継ぐ前に"
                      "証拠を読み直して再判定してください", " ".join(result["stop_reasons"]))
        result = self.complete(expected=1)
        self.assertIn("再判定してください", " ".join(result["stop_reasons"]))

    def test_handover_saved_completion_with_rejudgeable_stays_completed(self):
        # 更新前に成立した完了記録は、再判定可能なpartialでも開き直さない。
        self.sample()
        pending = {"what": "実機確認", "owner": "依頼者", "evidence": "操作結果",
                   "blocks": "完了", "due": "2099-01-01", "target": R2}
        self.write(self.req, {**self.read(self.req), "pending_confirmations": [pending]})
        revision = self.run_cli("status")["revision"]
        semantic = self.start_verification(revision)
        self.append({**semantic, "target": R1},
                    {**semantic, "target": R2, "result": "partial",
                     "partial_reason": "evidence_gap", "evidence": "実機で未確認"})
        self.append({**self.exception(revision, R2), "implementation": semantic["implementation"]})
        completion = self.ready()
        self.append({**semantic, "target": R2, "result": "partial",
                     "partial_reason": "rejudgeable", "evidence": "証拠を読み直せば判定できる"})
        records = self.read(self.change)["records"]
        completion["completion_digest"] = completion_digest(
            self.read(self.change)["id"], records, completion)
        self.append(completion)
        result = self.run_cli("status")
        self.assertEqual(result["changes"][0]["phase"], "完了")
        handover = self.run_cli("next")["handover_confirmations"]
        self.assertEqual([row["target"] for row in handover], [R2])

    def test_handover_confirmation_accepts_evidence_gap(self):
        pending = {"what": "実機確認", "owner": "依頼者", "evidence": "操作結果",
                   "blocks": "完了", "due": "2099-01-01", "target": R2}
        self.handover_setup(pending, result="partial", partial_reason="evidence_gap")
        self.complete()

    def test_handover_confirmation_accepts_legacy_partial(self):
        pending = {"what": "実機確認", "owner": "依頼者", "evidence": "操作結果",
                   "blocks": "完了", "due": "2099-01-01", "target": R2}
        self.handover_setup(pending, result="partial")
        self.complete()

    def test_handover_confirmation_legacy_exception_by_what(self):
        pending = {"what": "実機確認", "owner": "依頼者", "evidence": "操作結果",
                   "blocks": "完了", "due": "2099-01-01"}
        self.handover_setup(pending, result="pass")
        self.complete()
        handover = self.run_cli("next")["handover_confirmations"]
        self.assertEqual(len(handover), 1)
        self.assertIsNone(handover[0]["target"])

    def test_complete_uses_local_date_even_when_expired_on_execution_day(self):
        revision = self.sample()["revision"]
        expires = date.today() - timedelta(days=1)
        semantic = self.start_verification(revision, at=f"{expires}T00:00:00Z")
        self.append({**semantic, "target": R1, "result": "partial"}, {**semantic, "target": R2},
                    {**self.exception(revision, R1), "implementation": semantic["implementation"],
                     "expires": expires.isoformat()})
        for command in ("status", "next"):
            self.assertIn("期限切れ", self.run_cli(command)["stop_reasons"][0])
        blocked = self.complete(at=f"{expires + timedelta(days=1)}T00:00:00+09:00", expected=1)
        self.assertIn("期限切れ", blocked["stop_reasons"][0])
        completion = self.complete(at=f"{expires}T15:00:00Z")
        self.assertEqual(completion["exceptions"][0]["topic"], R1)

    def test_serialization_priority(self):
        revision = self.sample()["revision"]
        self.append(self.review(revision))
        base = self.read(self.change)
        second = self.change.with_name("z.yaml")
        self.write(second, {**base, "id": "z"})
        shown, approved = self.approval(revision, ident="z")
        self.write(second, {**base, "id": "z", "records": base["records"] + [shown]})
        result = self.run_cli("next")
        self.assertIn("z", result["changes"][0]["next_actions"][0])
        self.assertIn("提示された版", result["changes"][1]["next_actions"][0])
        guidance, = result["changes"][0]["predecessor_guidance"]
        self.assertEqual((guidance["change"], guidance["approval"]), ("z", "none"))
        self.assertEqual(guidance["order"][0], "zの承認")
        self.assertNotIn("predecessor_guidance", result["changes"][1])
        own, own_approval = self.approval(revision, ident="count")
        self.append(own)
        result = self.run_cli("next")
        self.assertIn("count", result["changes"][1]["next_actions"][0])
        self.assertNotIn("predecessor_guidance", result["changes"][0])
        self.assertEqual(result["changes"][1]["predecessor_guidance"][0]["change"], "count")
        self.write(second, {**base, "id": "z", "records": base["records"] + [shown, approved]})
        result = self.run_cli("next")
        self.assertEqual(result["changes"][1]["phase"], "実装")
        self.assertIn("完了", result["changes"][0]["next_actions"][0])
        self.assertIn("再開", result["changes"][0]["next_actions"][0])
        self.append({**own_approval, "at": "2026-01-02T00:00:00Z"})
        (self.root / "code.py").write_text("pass\n")
        data = self.read(second)
        data["records"].append(self.boundary(revision))
        data["records"].append({"type": "implementation", "revision": revision,
                                "files": ["code.py"], "bindings": [], "tests": [TEST], "semantic_targets": [R1, R2]})
        self.write(second, data)
        for name in ("z.yaml", "a.yaml"):
            second = second.rename(second.with_name(name))
            units = {unit["id"]: unit for unit in self.run_cli("status")["changes"]}
            self.assertEqual(units["z"]["phase"], "検証")
            self.assertIn("z", units["count"]["stop_reasons"][0])

    def test_confirmation_warning_item_ids(self):
        self.sample()
        pending = {"what": "表示上限", "owner": "依頼者", "evidence": "回答", "blocks": "承認"}
        spec = self.req.with_name(f"{SPEC}.yaml")
        original = {path: self.read(path) for path in (self.req, spec)}
        for ids in ((REQ,), (REQ, SPEC), (REQ, REQ)):
            with self.subTest(ids=ids):
                for path, item in original.items():
                    self.write(path, {**item, "pending_confirmations": [pending] * ids.count(item["id"])})
                warnings = self.run_cli("validate")["warnings"]
                self.assertEqual(warnings, [
                    {"category": "judgment", "target": "count", "message": "確認待ち（表示上限）", "item_id": key}
                    for key in ids])
                human = self.run_cli("validate", human=True)
                self.assertEqual([line for line in human.splitlines() if line.startswith("警告　")], [
                    f"警告　count　確認待ち（表示上限）　項目ID {key}" for key in ids])

    def test_confirmation_blocks(self):
        self.sample()
        item = self.read(self.req)
        pending = {"what": "表示上限", "owner": "依頼者", "evidence": "回答メール", "blocks": "承認"}
        self.write(self.req, {**item, "pending_confirmations": [pending]})
        result = self.run_cli("status")
        self.assertEqual(result["phase"], "レビュー")
        revision = result["revision"]
        self.append(self.review(revision), *self.approval(revision))
        result = self.run_cli("next")
        self.assertEqual(result["phase"], "承認")
        for value in ("表示上限", "依頼者", "回答メール"):
            self.assertIn(value, result["stop_reasons"][0])
        waiver = self.exception(revision, "表示上限")
        for invalid in ({"topic": "別件"}, {"revision": "0" * 64}, {"expires": "2000-01-01"}):
            self.append({**waiver, **invalid})
            self.assertEqual(self.run_cli("status")["phase"], "承認")
        self.append(waiver)
        self.assertEqual(self.run_cli("status")["phase"], "実装")
        self.assertEqual(self.run_cli("validate")["warnings"], [])
        self.write(self.req, {**item, "pending_confirmations": [{**pending, "blocks": "不明"}]})
        result = self.run_cli("status", expected=1)
        self.assertEqual(result["phase"], "作成")
        self.assertIn("blocks", result["errors"][0]["message"])

    def checked(self):
        self.sample()
        shown = self.request()["record"]
        self.approve(shown)
        before = self.run_cli("check", "count", "--before", "--file", "code.py", "--author", "作成者")
        self.assertIn("DEC-COUNT-001", before["items"])
        (self.root / "code.py").write_text(f"# Implements: {SPEC} @count\ndef count(text):\n    return len(text)\n")
        state = self.run_cli("check", "count", "--after")
        self.assertEqual(state["phase"], "検証")
        return state

    def outcome(self, unit, target, result="pass", acceptance="pass", actor="判定者", expected=0, human=False,
                partial_reason=None):
        args = ["count", "--revision", unit["revision"], "--implementation", unit["implementation_version"],
                "--target", target, "--actor", actor, "--evidence", "実行ログ", "--result", result]
        if target.startswith("TEST-"):
            return self.run_cli("record-test", *args, "--acceptance", acceptance,
                                "--input", unit["test_inputs"][target], expected=expected, human=human)
        if partial_reason:
            args.extend(["--partial-reason", partial_reason])
        return self.run_cli("semantic", *args, expected=expected, human=human)

    def map_tests(self, *args, expected=0):
        return self.run_cli("record-test", "count", "--plan", "--actor", "確認者", "--evidence", "網羅性確認",
                            *args, expected=expected)

    def test_plan_rejects_versions_with_result_guidance(self):
        state = self.checked()
        rejected = self.map_tests("--revision", state["revision"], "--implementation",
                                  state["implementation_version"], expected=2)
        self.assertIn("--plan では --revision と --implementation を外し、実行結果の記録時に指定", rejected["message"])
        self.map_tests()
        self.outcome(state, TEST)

    def test_outcome_human_summary(self):
        state = self.checked()
        self.map_tests()
        for acceptance, label in (("pass", "合格"), ("fail", "不合格"), ("unknown", "不明")):
            with self.subTest(acceptance=acceptance):
                output = self.outcome(state, TEST, acceptance=acceptance, actor="担当者", human=True)
                self.assertIn(f"判定対象 {TEST} 結果 pass 受入判定 {label} 実行者 担当者", output.splitlines())
        output = self.outcome(state, R1, human=True)
        self.assertIn(f"判定対象 {R1} 結果 pass 判定者 判定者", output.splitlines())

    def test_record_commands_return_current_workflow(self):
        self.sample()
        shown = self.request()
        self.assertTrue(shown["can_approve"])
        approved = self.approve(shown["record"])
        self.assertTrue(approved["can_implement"])
        for key in ("can_approve", "can_request", "presentation"):
            self.assertNotIn(key, approved)
        self.run_cli("check", "count", "--before", "--file", "code.py", "--author", "作成者")
        (self.root / "code.py").write_text(f"# Implements: {SPEC}\n")
        state = self.run_cli("check", "count", "--after")
        self.map_tests()
        self.outcome(state, TEST)
        self.outcome(state, R1)
        self.append(self.implementation_review({"revision": state["revision"],
                                                "implementation": state["implementation_version"]}))
        ready = self.outcome(state, R2)
        self.assertIn("completion_template", ready)
        invalidated = self.outcome(state, TEST, "fail", "fail")
        self.assertNotIn("completion_template", invalidated)
        self.outcome(state, TEST)
        completed = self.run_cli("complete", "count", "--actor", "担当者", "--evidence", "完了確認")
        self.assertNotIn("can_implement", completed)
        self.assertNotIn("boundary", completed)
        self.assertNotIn("test_inputs", completed)
        self.assertNotIn("completion_template", completed)
        self.assertEqual(completed["changes"], self.run_cli("status")["changes"])

    def test_record_commands_summarize_other_completed_units_only_in_human_output(self):
        revision = self.sample()["revision"]
        semantic = self.start_verification(revision)
        self.append({**semantic, "target": R1}, {**semantic, "target": R2})
        self.complete()
        path, child = self.add_child_test()
        extra = self.run_cli("status")["changes"][1]
        child["records"].append(self.review(extra["revision"]))
        child["records"].extend(self.approval(extra["revision"], "2026-01-11T00:00:00Z"))
        self.write(path, child)
        self.run_cli("check", "extra", "--before", "--file", "code.py", "--author", "作成者")
        self.run_cli("check", "extra", "--after")
        self.run_cli("record-test", "extra", "--plan", "--actor", "確認者", "--evidence", "網羅性確認")
        parent, unit = self.run_cli("status")["changes"]
        common = ("extra", "--revision", unit["revision"], "--implementation", unit["implementation_version"],
                  "--actor", "判定者", "--evidence", "実行ログ", "--result", "pass")
        target = child["targets"]["add"][0]
        for args in (("record-test", *common, "--target", target, "--input", unit["test_inputs"][target],
                      "--acceptance", "pass"), ("semantic", *common, "--target", R1)):
            with self.subTest(command=args[0]):
                output = self.run_cli(*args, human=True)
                self.assertIn("工程　count　完了\n工程　extra　検証", output)
                self.assertNotIn(parent["revision"], output)
                self.assertIn(unit["revision"], output)
                self.assertIn("判定対象", output)
                self.assertEqual(output.count("参照文書（パスはスキルフォルダ基準）"), 1)
                result = self.run_cli(*args)
                self.assertEqual(result["changes"][0], parent)
                self.assertEqual(result["changes"][1]["id"], "extra")
        self.assertIn(parent["revision"][:12] + "…", self.run_cli("status", human=True))

    def test_human_check_reports_missing_file_argument(self):
        output = self.run_cli("check", "count", "--after", "--file", expected=2, human=True)
        self.assertIn("引数を確認してください", output)

    def test_human_check_before_shows_items_and_bindings_when_recording_boundary(self):
        self.sample()
        self.approve(self.request()["record"])
        (self.root / "code.py").write_text(f"# Implements: {SPEC} @count\ndef count(text):\n    return len(text)\n")
        output = self.run_cli("check", "count", "--before", "--file", "code.py", "--author", "作成者", human=True)
        self.assertIn("正本:", output)
        self.assertIn(self.read(self.req)["description"], output)
        self.assertIn("- path: code.py", output)
        self.assertIn(f"  id: {SPEC}", output)
        self.assertIn("anchor: count", output)

    def test_human_record_commands_summarize_writes_and_show_inspection_material(self):
        unit = self.checked()
        output = self.run_cli("check", "count", "--after", human=True)
        self.assertIn("束縛", output)
        self.assertNotIn("anchor: count", output)
        self.assertNotIn("bindings:", output)
        self.assertNotIn(self.read(self.req)["description"], output)
        output = self.run_cli("record-test", "count", "--plan", "--actor", "確認者",
                              "--evidence", "網羅性確認", human=True)
        self.assertIn("テストの対応付けの版", output)
        self.assertNotIn("網羅性確認", output)
        self.outcome(unit, TEST)
        self.assertIn("判定材料", self.run_cli("semantic", "count", human=True))
        output = self.run_cli("semantic", "count", "--revision", unit["revision"],
                              "--implementation", unit["implementation_version"], "--target", R1,
                              "--actor", "判定者", "--evidence", "実行ログ", "--result", "pass", human=True)
        self.assertIn(R1, output)
        self.assertIn("pass", output)
        self.assertNotIn("判定材料", output)
        self.assertNotIn("実行ログ", output)

    def test_failed_semantic_record_keeps_material(self):
        unit = self.checked()
        self.map_tests()
        self.outcome(unit, TEST)
        material = self.run_cli("semantic", "count")["material"]
        for target, actor, expected in ((R1, "作成者", 1), ("unknown", "判定者", 2)):
            with self.subTest(target=target):
                result = self.outcome(unit, target, actor=actor, expected=expected)
                self.assertEqual(result["material"], material)
                self.assertNotIn("record", result)

    def test_end_to_end_cli(self):
        self.subprocess_cli = True
        unit = self.checked()
        self.map_tests()
        material = self.run_cli("semantic", "count")["material"]
        self.assertEqual(set(material["conditions"]), {R1, R2})
        self.assertEqual(material["files"], unit["implementation_files"])
        self.assertEqual(material["author"], "作成者")
        self.outcome(unit, TEST)
        self.outcome(unit, R1)
        self.outcome(unit, R2)
        current = {"revision": unit["revision"], "implementation": unit["implementation_version"]}
        self.append(self.implementation_review(current))
        preview = self.ready()
        self.assertEqual(self.complete(at=None)["test_plan_version"], preview["test_plan_version"])
        self.assertEqual(self.run_cli("validate")["phase"], "完了")

    def test_request_and_approve_human_count_purpose_only_change(self):
        self.sample()
        base = self.run_cli("build")["project_revision"]
        self.run_cli("init", "--purpose", "入力の長さを確認する。")
        change = self.read(self.change)
        change.update(kind="change", base_revision=base,
                      targets={"add": [], "update": [TEST], "delete": []})
        self.write(self.change, change)

        unit = self.run_cli("status")
        self.append(self.review(unit["revision"], unit["impact_basis"]))
        output = self.run_cli("request", "count", human=True)
        shown = self.read(self.change)["records"][-1]
        delta = json.loads((self.root / shown["digest"]["path"]).read_text())
        self.assertEqual(delta["changes"], [])
        self.assertIn("purpose_change", delta)
        self.assertIn("差分 1件", output)

        output = self.run_cli("approve", "count", "--request-id", shown["request_id"],
                              "--actor", "依頼者", human=True)
        self.assertIn("差分 1件", output)

    def test_request_human_summary_and_json_delta(self):
        self.sample()
        unit = self.run_cli("status")
        self.append(self.review(unit["revision"], unit["impact_basis"]))
        original = self.change.read_bytes()
        output = self.run_cli("request", "count", human=True)
        shown = self.read(self.change)["records"][-1]
        delta = json.loads((self.root / shown["digest"]["path"]).read_text())
        for value in (shown["request_id"], shown["revision"], "承認", "確認ダイジェスト",
                      shown["digest"]["path"], *(ref["path"] for ref in shown["detail"])):
            self.assertIn(value, output)
        self.assertIn("purpose_change", delta)
        self.assertIn(f"差分 {len(delta['changes']) + len(delta['setting_changes'])}件", output)
        for value in (self.read(self.req)["description"], "after:", "before:", "hash:", "記録\n"):
            self.assertNotIn(value, output)
        self.change.write_bytes(original)
        request = self.run_cli("request", "count")
        self.assertEqual(request["delta"], delta)
        self.assertEqual(request["record"], self.read(self.change)["records"][-1])
        self.assertEqual(next(row["after"] for row in delta["changes"] if row["id"] == REQ),
                         self.read(self.req))

    def test_approve_human_summary_and_json_delta(self):
        self.sample()
        request = self.request()
        shown = request["record"]
        output = self.run_cli("approve", "count", "--request-id", shown["request_id"],
                              "--actor", "依頼者", human=True)
        for value in (shown["request_id"], shown["revision"], "依頼者", "実装",
                      shown["digest"]["path"], *(ref["path"] for ref in shown["detail"])):
            self.assertIn(value, output)
        delta = request["delta"]
        self.assertIn("purpose_change", delta)
        self.assertIn(f"差分 {len(delta['changes']) + len(delta['setting_changes'])}件", output)
        self.assertNotIn(self.read(self.req)["description"], output)
        self.assertNotIn("after:", output)
        self.assertNotIn(R1, output)

        change = self.read(self.change)
        self.assertEqual(change["records"].pop()["type"], "approval")
        self.write(self.change, change)
        approved = self.approve(shown)
        self.assertEqual(approved["delta"], request["delta"])
        self.assertEqual(approved["record"]["detail"], shown["detail"])
        self.assertEqual(approved["semantic_targets"], [R1, R2])

    def test_request_reports_presentation_if_build_fails(self):
        unit = self.sample()
        self.append(self.review(unit["revision"]))
        (self.specs / "previous").mkdir()
        (self.specs / "markdown").symlink_to("previous")
        result = self.run_cli("request", "count", expected=2)
        self.assert_failed_build_state(result, "missing")
        self.assertIn("追記済み", result["message"])
        self.assertIn("build", result["message"])
        self.assertIn(result["record"]["request_id"], result["message"])
        (self.specs / "markdown").unlink()
        self.run_cli("build")
        self.approve(result["record"])

    def test_request_archive_and_reapproval(self):
        unit = self.sample()
        self.append(self.review(unit["revision"]))
        self.run_cli("build")
        result = self.run_cli("request", "count", "--reuse")
        shown = result["record"]
        self.assertEqual(result["delta"]["revision"], result["revision"])
        self.assertEqual({row["action"] for row in result["delta"]["changes"]}, {"追加"})
        for ref in [shown["digest"], *shown["detail"]]:
            content = (self.root / ref["path"]).read_bytes()
            if ref == shown["digest"]:
                self.assertIn(result["revision"].encode(), content)
            else:
                self.assertNotIn(result["revision"].encode(), content)
            self.assertEqual(hashlib.sha256(content).hexdigest(), ref["hash"])
        detail = (self.root / shown["detail"][0]["path"]).read_text()
        for term in ("確認ダイジェスト", "承認対象と影響範囲", "差分", "決まっていないこと",
                     "承認するとどうなるか"):
            self.assertIn(term, detail)
        approved = self.approve(shown)
        self.assertEqual(approved["phase"], "実装")
        self.assertEqual(approved["record"]["detail"], shown["detail"])
        self.assertEqual(approved["record"]["digest"], shown["digest"])
        self.approve(shown, expected=1)
        self.run_cli("build")
        self.assertEqual(self.run_cli("status")["phase"], "実装")
        self.write(self.req, {**self.read(self.req), "title": "新しい要件"})
        state = self.run_cli("status")
        self.assertEqual(state["phase"], "作成")
        self.assertIn("失効", state["stop_reasons"][0])
        self.run_cli("request", "count", expected=1)
        self.run_cli("check", "count", "--before", expected=1)
        self.append(self.review(state["revision"]))
        self.run_cli("request", "count", "--reuse", expected=2)
        new = self.run_cli("request", "count")["record"]
        self.assertNotEqual(new["request_id"], shown["request_id"])
        self.approve(shown, expected=1)
        self.assertEqual(self.approve(new)["phase"], "実装")

    def test_request_update_deletion_and_dependency(self):
        self.sample()
        base = self.run_cli("build")["project_revision"]
        change = self.read(self.change)
        change.update(base_revision=base, kind="change",
                      targets={"add": [], "update": [SPEC], "delete": [TEST]})
        self.write(self.change, change)
        self.req.with_name(f"{TEST}.yaml").unlink()
        spec = self.req.with_name(f"{SPEC}.yaml")
        self.write(spec, {**self.read(spec), "title": "新しい仕様"})
        result = self.request()
        rows = {entry["id"]: entry for entry in result["delta"]["changes"]}
        self.assertEqual(rows[TEST]["action"], "削除")
        self.assertIsNone(rows[TEST]["after"])
        self.assertEqual(rows[SPEC]["action"], "更新")
        self.write(self.req, {**self.read(self.req), "title": "上流の要件変更"})
        before = self.change.read_bytes()
        rejected = self.approve(result["record"], expected=1)
        self.assertIn("新しい差分", rejected["message"])
        self.assertEqual(before, self.change.read_bytes())
        renewed = self.request()
        self.assertIn("依存変更", [row["action"] for row in renewed["delta"]["changes"]])
        self.approve(renewed["record"])

    def test_withdraw_releases_overlapping_change_and_preserves_history(self):
        self.sample()
        shown = self.request()["record"]
        self.approve(shown)
        path, child = self.add_child_test()
        parent, extra = self.run_cli("status")["changes"]
        child["records"].append(self.review(extra["revision"]))
        self.write(path, child)
        self.assertIn("完了待ち（count）", self.run_cli("request", "extra", expected=1)["message"])
        self.assertTrue(parent["can_withdraw"])
        self.assertIn("withdraw count", self.run_cli("status", human=True))
        old = self.read(self.change)
        args = ("withdraw", "count", "--request-id", shown["request_id"], "--actor", "依頼者",
                "--reason", "対象範囲を見直す")
        result = self.run_cli(*args)
        parent, extra = result["changes"]
        self.assertEqual(parent["phase"], "取り下げ")
        self.assertNotIn("predecessor_guidance", extra)
        self.assertEqual(parent["withdrawal"], result["record"])
        self.assertEqual(parent["withdrawal"]["actor"], "依頼者")
        self.assertEqual(parent["withdrawal"]["reason"], "対象範囲を見直す")
        self.assertEqual(self.read(self.change), {**old, "records": old["records"] + [result["record"]]})
        self.assertTrue(extra["can_request"])
        self.run_cli("request", "extra")
        for command in ("status", "next", "validate"):
            parent = self.run_cli(command)["changes"][0]
            self.assertEqual(parent["phase"], "取り下げ")
            self.assertFalse({"can_request", "can_approve", "can_implement", "can_withdraw",
                              "completion_template"} & parent.keys())
        before = self.change.read_bytes()
        for command in (args, ("request", "count"), ("check", "count", "--before"),
                        ("check", "count", "--after"), ("complete", "count")):
            self.assertIn("取り下げ", self.run_cli(*command, expected=1)["message"])
        self.assertIn("取り下げ", self.approve(shown, expected=1)["message"])
        self.assertEqual(before, self.change.read_bytes())

    def test_approve_after_unrelated_pack_enable(self):
        self.sample()
        shown = self.request()["record"]
        self.run_cli("pack", "enable", "design")
        self.assertEqual(self.approve(shown)["phase"], "実装")

    def test_approve_rejects_tampered_presentation(self):
        self.sample()
        shown = self.request()["record"]
        detail = self.root / shown["detail"][0]["path"]
        detail.write_bytes(detail.read_bytes() + b"tamper")
        self.assertIn("新しい差分", self.approve(shown, expected=1)["message"])

    def test_withdraw_deletion_preserves_missing_target_history(self):
        self.sample()
        base = self.run_cli("build")["project_revision"]
        test = self.req.with_name(f"{TEST}.yaml")
        original = test.read_bytes()
        test.unlink()
        change = {**self.read(self.change), "kind": "change", "base_revision": base}
        self.change.unlink()
        draft = {**change, "id": "draft", "targets": {"add": [], "update": [TEST], "delete": []}}
        self.change = self.change.with_name("draft.yaml")
        self.write(self.change, draft)
        removal = {**change, "id": "remove", "targets": {"add": [], "update": [], "delete": [TEST]}}
        path = self.change.with_name("remove.yaml")
        self.write(path, removal)
        unit = next(u for u in self.run_cli("status")["changes"] if u["id"] == "remove")
        removal["records"].append(self.review(unit["revision"]))
        self.write(path, removal)
        shown = self.run_cli("request", "remove")["record"]
        result = self.run_cli("withdraw", "remove", "--request-id", shown["request_id"],
                              "--actor", "依頼者", "--reason", "削除を中止")
        self.assertEqual(result["errors"], [])
        draft, removed = self.run_cli("validate")["changes"]
        self.assertEqual(removed["phase"], "取り下げ")
        self.assertIn("変更対象が削除", draft["stop_reasons"][0])
        test.write_bytes(original)
        draft = self.run_cli("status")["changes"][0]
        self.assertEqual(draft["phase"], "レビュー")
        self.append(self.review(draft["revision"]))
        self.run_cli("request", "draft")

    def test_withdraw_reports_errors_after_append(self):
        self.sample()
        shown = self.request()["record"]
        workflow = tora.workflow

        def fail_after_withdrawal(project, **kwargs):
            if project.changes["count"]["records"][-1]["type"] == "withdrawal":
                project.issue("reference", "draft", "参照エラー")
            return workflow(project, **kwargs)

        with patch.object(tora, "workflow", fail_after_withdrawal):
            result = self.run_cli("withdraw", "count", "--request-id", shown["request_id"],
                                  "--actor", "依頼者", "--reason", "中止", expected=1)
        self.assertEqual(self.read(self.change)["records"][-1], result["record"])
        self.assertIn("追記済み", result["message"])
        self.assertIn("validate", result["message"])
        self.assertIn("参照エラー", result["errors"][0]["message"])

    def test_withdraw_requires_latest_presentation_and_human_decision(self):
        self.sample()
        args = ("withdraw", "count", "--actor", "依頼者", "--reason", "中止", "--request-id")
        self.run_cli(*args, "0" * 32, expected=1)
        first = self.request()["record"]
        shown = self.run_cli("request", "count")["record"]
        self.run_cli(*args, first["request_id"], expected=2)
        self.run_cli(*args, shown["request_id"], "--reason", "  ", expected=2)
        self.run_cli("withdraw", "count", "--actor", "  ", "--reason", "中止",
                     "--request-id", shown["request_id"], expected=2)
        self.run_cli(*args, shown["request_id"], "--at", "2026-01-01T00:00:00", expected=2)
        self.run_cli(*args, shown["request_id"])
        closed = self.read(self.change)
        self.append({**shown, "type": "approval", "actor": "依頼者", "at": "2026-01-01T00:00:00Z"})
        self.assertIn("取り下げ", self.run_cli("validate", expected=1)["errors"][0]["message"])
        self.write(self.change, {**closed, "targets": {"add": [REQ], "update": [], "delete": []}})
        self.assertIn("新しい変更単位", self.run_cli("validate", expected=1)["errors"][0]["message"])
        closed["records"][-1]["reason"] = "後から変更"
        self.write(self.change, closed)
        self.assertIn("履歴", self.run_cli("validate", expected=1)["errors"][0]["message"])

    def test_completed_change_cannot_be_withdrawn(self):
        semantic = self.start_verification(self.sample()["revision"])
        self.append({**semantic, "target": R1}, {**semantic, "target": R2})
        self.complete()
        before = self.change.read_bytes()
        shown = next(r for r in self.read(self.change)["records"] if r["type"] == "presentation")
        result = self.run_cli("withdraw", "count", "--actor", "依頼者", "--reason", "中止",
                              "--request-id", shown["request_id"], expected=1)
        self.assertIn("完了", result["message"])
        self.assertEqual(before, self.change.read_bytes())

    def test_targets_can_grow_before_approval_only(self):
        self.sample()
        base = self.run_cli("build")["project_revision"]
        change = self.read(self.change)
        change.update(base_revision=base, kind="change", targets={"add": [], "update": [SPEC, TEST], "delete": []})
        spec = self.req.with_name(f"{SPEC}.yaml")
        self.write(spec, {**self.read(spec), "title": "新しい仕様"})
        self.write(self.change, change)
        revision = self.run_cli("status")["revision"]
        change["targets"]["update"].remove(TEST)
        self.write(self.change, change)
        unit = self.run_cli("status")
        self.append({"type": "impact", "target": TEST, "actor": "依頼者", "action": "defer",
                     "reason": "変更なし", "revision": unit["revision"], "basis": unit["impact_basis"][TEST]})
        shown = self.request()["record"]
        original = self.read(self.change)
        # 承認前でも、提示した対象を外す、区分を変えることはできない。
        for targets in ({"add": [], "update": [TEST], "delete": []},
                        {"add": [], "update": [], "delete": [SPEC]}):
            self.write(self.change, {**original, "targets": targets})
            result = self.run_cli("validate", expected=1)
            self.assertIn("外す、区分を変える、差し替えることはできません", result["errors"][0]["message"])
        self.write(self.change, original)
        # 承認前は対象の追加だけができる。旧提示では承認できず、追加分と影響先の再レビューになる。
        grown = {**original, "targets": {"add": [], "update": [SPEC, TEST], "delete": []}}
        self.write(self.change, grown)
        unit = self.run_cli("status")["changes"][0]
        self.assertEqual(unit["phase"], "作成")
        self.assertEqual(unit["review_prep"]["mode"], "diff")
        self.assertEqual(unit["review_prep"]["targets_added"], [TEST])
        self.approve(shown, expected=1)
        shown2 = self.request()["record"]
        self.assertNotEqual(shown2["request_id"], shown["request_id"])
        self.approve(shown2)
        approved = self.read(self.change)
        # 承認後の追加は検証エラーになり、復旧手順が示される。
        self.write(self.change, {**approved, "targets": {"add": [REQ], "update": [SPEC, TEST], "delete": []}})
        result = self.run_cli("validate", expected=1)
        self.assertIn("提示時の内容に戻してから取り下げ", result["errors"][0]["message"])
        # 取り下げ後は、未提示の追加分も含めて対象を変えられない。
        self.write(self.change, {**original, "targets": {"add": [], "update": [SPEC, TEST], "delete": []}})
        self.run_cli("withdraw", "count", "--actor", "依頼者", "--reason", "中止",
                     "--request-id", shown["request_id"])
        closed = self.read(self.change)
        self.write(self.change, {**closed, "targets": {"add": [REQ], "update": [SPEC, TEST], "delete": []}})
        result = self.run_cli("validate", expected=1)
        self.assertIn("取り下げた変更の対象は変えられません", result["errors"][0]["message"])
        self.write(self.change, approved)
        # 提示した対象を外す、区分を変える場合も検証エラーになり、承認後の追加とは文言を分ける。
        for targets in ({"add": [], "update": [SPEC], "delete": []},
                        {"add": [], "update": [TEST], "delete": [SPEC]}):
            self.write(self.change, {**approved, "targets": targets})
            result = self.run_cli("validate", expected=1)
            self.assertIn("外す、区分を変える、差し替えることはできません", result["errors"][0]["message"])
            self.assertNotIn("承認後に変更対象を追加", result["errors"][0]["message"])
        # 基準版の差し替えと取り下げ記録の対象束縛の案内が消えていないことを確認する。
        review = (Path(__file__).resolve().parents[1] / "skills/tora/references/review.md").read_text()
        for text in ("追加する対象についても、基準版で区分が成り立つかを確認する",
                     "`base_revision` を差し替えてから全体の再レビューと再提示を行う",
                     "適合する保存済みの版がない場合は、対象を追加せず",
                     "取り下げ時点の対象 `targets`",
                     "取り下げ後に現在の対象が記録した `targets` と異なると検証エラーになる",
                     "対象を記録していない旧い取り下げ記録では、直近の提示の対象と照合する"):
            self.assertIn(text, review)

    def test_approval_survives_unrelated_definition(self):
        self.sample()
        shown = self.request()["record"]
        self.approve(shown)
        skill = self.root / "skill"
        shutil.copytree(SKILL, skill)
        definitions = skill / "definitions/items.yaml"
        data = self.read(definitions)
        data["items"]["SCR"] = data["items"]["POL"].copy()
        definitions.write_text(yaml.safe_dump(data, sort_keys=False, allow_unicode=True))
        subprocess.run([sys.executable, "-B", skill / "scripts/generate.py"], check=True, capture_output=True)
        config = self.specs / "tora.yaml"
        from tora_lib.definitions import load_definitions, versioned_definitions
        from tora_lib.revision import digest
        self.write(config, {**self.read(config),
                            "definitions_version": digest(versioned_definitions(load_definitions(skill / "definitions")))})
        state = self.run_cli("status", cli=skill / "scripts/tora.py")
        self.assertEqual(state["phase"], "実装")
        self.assertEqual(state["revision"], shown["revision"])

    def test_request_and_approval_common_stops(self):
        self.sample()
        shown = self.request()["record"]
        initial = self.read(self.change)
        for item in ({"type": "question", "topic": "確認"},
                     {**self.review(shown["revision"]), "findings": ["要修正"]},
                     {**self.review(shown["revision"]), "reviewer": "作成者"},
                     {"type": "recheck", "topic": "期限"}):
            with self.subTest(item=item):
                self.write(self.change, initial)
                self.append(item)
                if item["type"] == "recheck":
                    self.append({**self.exception(shown["revision"], "期限"), "expires": "2000-01-01"})
                before = self.change.read_bytes()
                self.run_cli("request", "count", expected=1)
                self.approve(shown, expected=1)
                self.run_cli("check", "count", "--before", expected=1)
                self.assertEqual(before, self.change.read_bytes())
        self.write(self.change, initial)
        (self.root / shown["detail"][0]["path"]).write_text("古い生成物")
        self.approve(shown, expected=1)

    def test_test_and_review_stops(self):
        state = self.checked()
        self.map_tests()
        self.outcome(state, R1)
        self.outcome(state, R2)
        current = {"revision": state["revision"], "implementation": state["implementation_version"]}
        missing = self.outcome(state, TEST)
        self.assertEqual(missing["stop_reasons"], ["実装レビューの記録がありません。"])
        self.assertNotIn("completion_template", missing)
        self.append(self.implementation_review(current))
        change = self.read(self.change)
        change["records"] = [r for r in change["records"] if r["type"] != "test"]
        self.write(self.change, change)
        self.assertIn("実行記録", self.run_cli("status")["stop_reasons"][0])
        for result, acceptance, reason in (("error", "unknown", "実行エラー"), ("fail", "pass", "テストが未合格"),
                                           ("pass", "fail", "受入判定")):
            with self.subTest(result=result, acceptance=acceptance):
                unit = self.outcome(state, TEST, result, acceptance)
                self.assertIn(reason, unit["stop_reasons"][0])
                self.assertNotIn("completion_template", unit)
        self.outcome(state, TEST)
        self.append({**self.implementation_review(current), "findings": ["修正必須"]})
        self.assertIn("必須指摘", self.run_cli("status")["stop_reasons"][0])
        self.append(self.implementation_review(current))
        self.ready()
        (self.root / "code.py").write_text(f"# Implements: {SPEC} @count\ndef count(text):\n    return 0\n")
        changed = self.run_cli("status")
        self.assertNotEqual(changed["implementation_version"], state["implementation_version"])
        self.assertIn("実装レビューの記録がありません。", changed["stop_reasons"])
        self.outcome(state, TEST, expected=1)

    def test_semantic_stops_and_exceptions(self):
        state = self.checked()
        self.map_tests()
        self.outcome(state, TEST)
        self.outcome(state, R1, actor="作成者", expected=1)
        self.outcome(state, R1)
        current = {"revision": state["revision"], "implementation": state["implementation_version"]}
        self.append(self.implementation_review(current))
        for result in ("partial", "fail", "unknown"):
            with self.subTest(result=result):
                unit = self.outcome(state, R2, result,
                                    partial_reason="evidence_gap" if result == "partial" else None)
                self.assertIn(result, unit["stop_reasons"][0])
                self.assertNotIn("completion_template", unit)
        self.append({**self.exception(state["revision"], R2), "implementation": state["implementation_version"],
                     "reason": "空文字の表示を確認できない"})
        self.ready()

    def test_plan_rechecks_coverage_and_reuses_results(self):
        state = self.checked()
        self.map_tests()
        self.outcome(state, TEST)
        self.outcome(state, R1)
        self.outcome(state, R2)
        self.append(self.implementation_review({"revision": state["revision"],
                                                "implementation": state["implementation_version"]}))
        old = self.ready()
        path = self.req.with_name(f"{TEST}.yaml")
        child = path.with_name("TEST-COUNT-002.yaml")
        self.write(child, {**self.read(path), "id": child.stem, "kind": "regression"})
        new = self.run_cli("status")
        self.assertIn("網羅性", new["stop_reasons"][0])
        missing = self.map_tests(expected=2)
        self.assertIn("全候補を対象、回帰、除外に対応付けてください", missing["message"])
        self.assertNotIn("check", missing["message"])
        self.map_tests("--regression", child.stem)
        self.assertIn(child.stem, self.run_cli("status")["stop_reasons"][0])
        self.map_tests("--exclude", f"{child.stem}=対象外の条件")
        unit = self.run_cli("status")
        self.assertNotEqual(unit["test_plan_version"], old["test_plan_version"])
        self.assertEqual(unit["tests"], [TEST])
        self.assertNotIn("実行記録", "".join(unit["stop_reasons"]))
        self.assertIn(child.stem, unit["stop_reasons"][0])
        self.append({"type": "impact", "target": child.stem, "revision": unit["revision"],
                     "basis": unit["impact_basis"][child.stem], "action": "defer", "actor": "依頼者", "reason": "別件"})
        self.assertNotEqual(self.ready()["test_plan_version"], old["test_plan_version"])
        self.map_tests("--exclude", f"{child.stem}=別の理由")
        self.assertNotEqual(self.ready()["test_plan_version"], unit["test_plan_version"])

    def test_record_test_rejects_input_from_before_regression_change(self):
        self.checked()
        path = self.req.with_name("TEST-COUNT-002.yaml")
        item = {**self.read(self.req.with_name(f"{TEST}.yaml")), "id": path.stem, "kind": "regression"}
        self.write(path, item)
        executed = self.map_tests("--regression", path.stem)
        item["steps"][0]["expected"] = "空文字の結果が表示される"
        self.write(path, item)
        current = self.map_tests("--regression", path.stem)
        for key in ("revision", "implementation_version"):
            self.assertEqual(executed[key], current[key])
        version = current["test_inputs"][path.stem]
        self.assertNotEqual(executed["test_inputs"][path.stem], version)
        output = self.run_cli("status", human=True)
        self.assertIn(f"{path.stem} 入力版 {version[:12]}…", output)
        for value in (version, current["implementation_version"], current["test_plan_version"]):
            self.assertIn(value[:12] + "…", output)
            self.assertNotIn(value, output)
        self.assertNotIn("入力版", self.run_cli("next", human=True))
        before = self.change.read_bytes()
        missing = self.run_cli("record-test", "count", "--target", path.stem, "--revision", current["revision"],
                               "--implementation", current["implementation_version"], "--actor", "実行者",
                               "--evidence", "実行ログ", "--result", "pass", "--acceptance", "pass", expected=2)
        self.assertIn("--input", missing["message"])
        rejected = self.outcome(executed, path.stem, expected=1)
        self.assertIn("入力版", rejected["message"])
        self.assertEqual(self.change.read_bytes(), before)
        self.assertIn(f"{path.stem} のテスト実行記録がありません。", self.run_cli("status")["stop_reasons"])
        self.assertEqual(self.outcome(current, path.stem)["record"]["input"], version)

    def test_restored_regression_input_reuses_latest_matching_result(self):
        self.checked()
        path = self.req.with_name("TEST-COUNT-002.yaml")
        original = {**self.read(self.req.with_name(f"{TEST}.yaml")), "id": path.stem, "kind": "regression"}
        self.write(path, original)
        first = self.map_tests("--regression", path.stem)
        self.outcome(first, path.stem, "fail")
        passed = self.outcome(first, path.stem)["record"]
        self.outcome(first, TEST)
        self.outcome(first, R1)
        self.outcome(first, R2)
        self.append(self.implementation_review({"revision": first["revision"],
                                                "implementation": first["implementation_version"]}))
        self.write(path, {**original, "title": "変更後の確認"})
        changed = self.map_tests("--regression", path.stem)
        self.assertNotEqual(changed["test_inputs"][path.stem], passed["input"])
        self.outcome(changed, path.stem, "fail")
        self.write(path, original)
        self.defer_impacts(self.map_tests("--regression", path.stem))
        self.ready()
        material = self.run_cli("semantic", "count")["material"]
        self.assertIn(passed, material["tests"])
        self.complete(at=None)
        self.assertEqual(self.run_cli("validate")["phase"], "完了")

    def automated_regression(self):
        self.checked()
        path = self.req.with_name("TEST-COUNT-002.yaml")
        item = self.read(self.req.with_name(f"{TEST}.yaml"))
        self.write(path, {**item, "id": path.stem, "kind": "regression",
                          "automation": "automated", "code_ref": "code.py"})
        self.map_tests("--regression", path.stem)
        return path

    def test_check_after_accepts_planned_regression_without_test_option(self):
        path = self.automated_regression()
        code = self.root / "code.py"
        code.write_text(code.read_text() + f"# Verifies: {path.stem}\n")
        recorded = self.run_cli("check", "count", "--after")["record"]
        self.assertEqual(recorded["tests"], [TEST])
        self.assertIn(path.stem, [binding["id"] for binding in recorded["bindings"]])

    def test_check_after_requires_same_regression_binding_as_status(self):
        path = self.automated_regression()
        reason = f"{path.stem} の code.py に Verifies がありません。"
        self.assertIn(reason, self.run_cli("status")["stop_reasons"])
        blocked = self.run_cli("check", "count", "--after", expected=1)
        self.assertIn(reason, blocked["message"])

    def test_check_after_rerecords_added_regression_binding_only_with_current_plan(self):
        path = self.automated_regression()
        code = self.root / "code.py"
        code.write_text(code.read_text() + f"# Verifies: {path.stem}\n")
        self.assertIn("check --after", self.run_cli("status")["stop_reasons"][0])
        item = self.read(path)
        self.write(path, {**item, "title": "入力の変更"})
        self.assertIn("境界違反", self.run_cli("check", "count", "--after", expected=1)["message"])
        self.write(path, item)
        extra = path.with_name("TEST-COUNT-003.yaml")
        self.write(extra, {**item, "id": extra.stem})
        self.assertIn("境界違反", self.run_cli("check", "count", "--after", expected=1)["message"])
        self.map_tests("--regression", path.stem, "--exclude", f"{extra.stem}=対象外")
        recorded = self.run_cli("check", "count", "--after", "--test", TEST)["record"]
        state = self.run_cli("status")
        self.assertEqual(state["bindings"], recorded["bindings"])
        self.assertEqual(state["tests"], [TEST, path.stem])
        self.assertNotIn("check --after", "".join(state["stop_reasons"]))

    def add_other_items(self):
        self.write(self.req.with_name("REQ-OTHER-001.yaml"),
                   {key: value for key, value in self.read(self.req).items()
                    if key not in ("upstream", "uses_terms", "uses_params")} | {"id": "REQ-OTHER-001"})
        for key in (SPEC, TEST):
            original = self.req.with_name(f"{key}.yaml")
            new = original.with_name(original.name.replace("COUNT", "OTHER"))
            new.write_text(original.read_text().replace("COUNT", "OTHER"))

    def test_regression_outside_candidates_can_be_added_and_replanned(self):
        self.checked()
        self.add_other_items()
        first, second = "TEST-OTHER-001", "TEST-OTHER-002"
        path = self.req.with_name(f"{first}.yaml")
        self.write(path, {**self.read(path), "automation": "automated", "code_ref": "other.py"})
        second_item = {key: value for key, value in self.read(path).items() if key != "code_ref"}
        self.write(path.with_name(f"{second}.yaml"), {**second_item, "id": second,
                                                      "automation": "not_yet"})
        (self.root / "other.py").write_text("# 回帰テスト\n")
        self.map_tests()
        output = self.run_cli("status", human=True)
        self.assertIn("この変更の検証対象 1件", output)
        self.assertIn("結果記録が必要な全件 1件", output)
        help_text = self.run_cli("help", "record-test", human=True)
        self.assertIn("code_ref を編集境界に含め", help_text)
        self.assertIn("Verifies: <TEST-ID>", help_text)
        boundary = ("check <変更ID> --before --author <実装者> "
                    "--file <既存の全ファイル> --file <code_ref>")
        self.assertIn(boundary, help_text)
        self.assertLess(help_text.index(boundary),
                        help_text.index("check <変更ID> --after --test <TEST-ID>"))

        for options, check in (
                (["--regression", first], f"check count --after --test {first}"),
                (["--regression", first, "--regression", second],
                 f"check count --after --test {first} --test {second}")):
            message = self.map_tests(*options, expected=2)["message"]
            self.assertIn("候補外", message)
            self.assertIn(check, message)
            self.assertIn("code_ref を編集境界に含め", message)
            self.assertIn("Verifies: <TEST-ID>", message)
            boundary = ("check count --before --author <実装者> "
                        "--file <既存の全ファイル> --file <code_ref>")
            self.assertIn(boundary, message)
            self.assertLess(message.index(boundary), message.index(check))
            self.assertLess(message.index(check), message.index("record-test count --plan"))
            if second not in options:
                # code_ref が境界外なら、既存ファイルと合わせて境界を再記録してから束縛を足す。
                self.run_cli("check", "count", "--before", "--author", "作成者",
                             "--file", "code.py", "--file", "other.py")
                (self.root / "other.py").write_text(f"# Verifies: {first}\n")
            self.run_cli(*check.split())
            # 再計画前は旧計画の回帰が集計から外れるため、暫定件数と示す。
            output = self.run_cli("status", human=True)
            self.assertIn("結果記録が必要な暫定件数（再計画後に確定）", output)
            self.assertNotIn("結果記録が必要な全件", output)
            state = self.map_tests(*options)

        self.assertEqual(state["record"]["regression"], [first, second])
        self.assertEqual(state["test_targets"], [TEST])
        self.assertEqual(state["tests"], [TEST, first, second])
        self.outcome(state, TEST)
        output = self.run_cli("status", human=True)
        self.assertIn("この変更の検証対象 1件", output)
        self.assertIn("結果記録が必要な全件 3件", output)
        for target in (first, second):
            self.assertIn(target, output)
            self.outcome(state, target)
        self.assertNotIn("実行記録", "".join(self.run_cli("status")["stop_reasons"]))

    def test_outside_regression_guidance_preserves_planned_verifies(self):
        bound = self.automated_regression()
        unbound = bound.with_name("TEST-COUNT-003.yaml")
        self.write(unbound, {**self.read(self.req.with_name(f"{TEST}.yaml")), "id": unbound.stem})
        self.add_other_items()
        outside = "TEST-OTHER-001"
        self.map_tests("--regression", bound.stem, "--regression", unbound.stem)
        code = self.root / "code.py"
        code.write_text(code.read_text() + f"# Verifies: {bound.stem}\n")
        before = self.run_cli("check", "count", "--after")["record"]
        self.assertEqual(before["tests"], [TEST])

        message = self.map_tests("--regression", outside, expected=2)["message"]
        check = next(line for line in message.splitlines() if line.startswith("check ")).split(" で")[0]
        after = self.run_cli(*check.split())["record"]
        self.assertEqual(after["bindings"], before["bindings"])
        self.assertEqual(after["tests"], [TEST, bound.stem, outside])
        self.assertIn("必須", message)

        state = self.map_tests("--exclude", f"{unbound.stem}=影響なし")
        self.assertEqual(state["record"]["targets"], [TEST])
        self.assertEqual(state["record"]["regression"], [bound.stem, outside])
        self.assertEqual(state["test_targets"], [TEST])
        self.assertEqual(state["tests"], [TEST, bound.stem, outside])
        for target in state["tests"]:
            self.outcome(state, target)
        self.assertNotIn("実行記録", "".join(self.run_cli("status")["stop_reasons"]))

    def test_outside_regression_guidance_preserves_verifies_when_plan_already_invalid(self):
        bound = self.automated_regression()
        unbound = bound.with_name("TEST-COUNT-003.yaml")
        self.write(unbound, {**self.read(self.req.with_name(f"{TEST}.yaml")), "id": unbound.stem})
        self.add_other_items()
        outside = "TEST-OTHER-001"
        self.map_tests("--regression", bound.stem, "--regression", unbound.stem)
        code = self.root / "code.py"
        code.write_text(code.read_text() + f"# Verifies: {bound.stem}\n")
        before = self.run_cli("check", "count", "--after")["record"]
        self.assertEqual(before["tests"], [TEST])
        # 候補の内容が変わり、案内を受ける前に旧計画が無効になっている状態にする。
        self.write(unbound, {**self.read(unbound), "title": "変更後の確認"})
        self.assertIn("対応付けが変わりました", "".join(self.run_cli("status")["stop_reasons"]))

        message = self.map_tests("--regression", outside, expected=2)["message"]
        check = next(line for line in message.splitlines() if line.startswith("check ")).split(" で")[0]
        self.assertIn(f"--test {bound.stem}", check)
        after = self.run_cli(*check.split())["record"]
        self.assertEqual(after["bindings"], before["bindings"])
        self.assertEqual(after["tests"], [TEST, bound.stem, outside])

        state = self.map_tests("--exclude", f"{unbound.stem}=影響なし")
        self.assertEqual(state["record"]["regression"], [bound.stem, outside])
        self.assertEqual(state["tests"], [TEST, bound.stem, outside])

    def test_regression_errors_do_not_suggest_adding_unknown_or_duplicate_tests(self):
        self.checked()
        unknown = self.map_tests("--regression", "TEST-COUNT-999", expected=2)
        self.assertIn("TEST-COUNT-999", unknown["message"])
        self.assertNotIn("check", unknown["message"])
        duplicate = self.map_tests("--regression", TEST, expected=2)
        self.assertIn("重複", duplicate["message"])

    def test_shared_file_preserves_only_existing_unrelated_bindings(self):
        self.sample()
        other_spec = "SPEC-OTHER-001"
        other_test = "TEST-OTHER-001"
        self.add_other_items()
        self.approve(self.request()["record"])
        code = self.root / "code.py"
        shared = (f"# Implements: {other_spec} @other\n# Verifies: {other_test}\n"
                  "def other(): pass\ndef count(text): return len(text)\n")
        code.write_text(shared)
        before = ("check", "count", "--before", "--file", "code.py", "--author", "作成者")
        after = ("check", "count", "--after")
        self.run_cli(*before)
        valid = f"# Implements: {SPEC} @count\n" + shared
        for content, reason in (
                (valid + f"# Implements: {other_spec} @count\n", "境界違反"),
                (valid.replace("@other", "@count"), "境界違反"),
                (valid.replace(f"# Verifies: {other_test}\n", ""), "消失"),
                (valid + f"# Verifies: {other_test} @count\n", "境界違反")):
            with self.subTest(content=content):
                code.write_text(content)
                self.assertIn(reason, self.run_cli(*after, expected=1)["message"])
        self.run_cli(*before)
        self.assertIn("境界違反", self.run_cli(*after, expected=1)["message"])
        code.write_text(valid)
        unit = self.run_cli(*after)
        self.assertEqual(unit["tests"], [TEST])
        self.assertEqual({b["id"] for b in unit["bindings"]}, {SPEC, other_spec, other_test})
        semantic = self.record_verification(unit["revision"])
        self.append({**semantic, "target": R1}, {**semantic, "target": R2})
        self.assertEqual(self.complete(at=None)["implementation_bindings"], unit["bindings"])

    def test_approved_deletion_requires_removing_only_deleted_bindings(self):
        self.sample()
        base = self.run_cli("build")["project_revision"]
        new_test = "TEST-COUNT-002"
        test = self.req.with_name(f"{TEST}.yaml")
        self.write(test.with_name(f"{new_test}.yaml"), {**self.read(test), "id": new_test,
                   "upstream": [{"relation": "verifies", "id": REQ}]})
        test.unlink()
        self.req.with_name(f"{SPEC}.yaml").unlink()
        change = self.read(self.change)
        change.update(base_revision=base, kind="change",
                      targets={"add": [new_test], "update": [], "delete": [SPEC, TEST]})
        self.write(self.change, change)
        self.approve(self.request()["record"])
        code = self.root / "code.py"
        original = f"# Implements: {SPEC} / {REQ}\n# Verifies: {TEST}\n"
        code.write_text(original)
        self.run_cli("check", "count", "--before", "--file", "code.py", "--author", "作成者")
        after = ("check", "count", "--after")
        rejected = self.run_cli(*after, expected=1)
        self.assertIn(SPEC, rejected["message"])
        self.assertIn(TEST, rejected["message"])
        code.write_text("pass\n")
        self.assertIn(f"{REQ} が消失", self.run_cli(*after, expected=1)["message"])
        remaining = f"# Implements: {REQ}\n"
        code.write_text(remaining)
        unit = self.run_cli(*after)
        self.assertEqual(unit["record"]["bindings"], self.bindings(REQ))
        code.write_text(original)
        blocked = self.run_cli("status")
        self.assertTrue(any(SPEC in reason for reason in blocked["stop_reasons"]))
        code.write_text(remaining)
        self.map_tests()
        self.outcome(unit, new_test)
        self.outcome(unit, "count")
        self.append(self.implementation_review({"revision": unit["revision"],
                                                "implementation": unit["implementation_version"]}))
        self.complete(at=None)
        code.unlink()
        self.assertEqual(self.run_cli("validate")["phase"], "完了")
        change = self.read(self.change)
        records = change["records"]
        impl = next(r for r in records if r["type"] == "implementation")
        for bindings in ([], self.bindings(REQ) + self.bindings(SPEC)):
            impl["bindings"] = bindings
            self.assertIn("束縛", completion_problem(records[:-1], records[-1], change))

    def test_boundary_rerecord_preserves_bindings_before_first_implementation(self):
        self.sample()
        self.approve(self.request()["record"])
        code = self.root / "code.py"
        original = f"# Implements: {SPEC} / {REQ}\n"
        code.write_text(original)
        before = ("check", "count", "--before", "--file", "code.py", "--author", "作成者")
        after = ("check", "count", "--after")
        self.run_cli(*before)
        code.write_text(f"# Implements: {SPEC}\n")
        self.assertIn(f"{REQ} が消失", self.run_cli(*after, expected=1)["message"])
        self.run_cli(*before)
        history = self.change.read_bytes()
        self.assertIn(f"{REQ} が消失", self.run_cli(*after, expected=1)["message"])
        self.assertEqual(history, self.change.read_bytes())
        code.write_text(original)
        unit = self.run_cli(*after)
        self.assertEqual(unit["record"]["bindings"], self.bindings() + self.bindings(REQ))
        semantic = self.record_verification(unit["revision"])
        self.append({**semantic, "target": R1}, {**semantic, "target": R2})
        self.complete(at=None)
        change = self.read(self.change)
        records = change["records"]
        impl = next(r for r in records if r["type"] == "implementation")
        impl["bindings"] = records[-1]["implementation_bindings"] = self.bindings()
        self.assertIn(f"{REQ} が消失", completion_problem(records[:-1], records[-1], change))

    def test_added_binding_requires_rerecord_before_completion(self):
        unit = self.checked()
        code = self.root / "code.py"
        code.write_text(code.read_text() + f"# Implements: {REQ}\n")
        semantic = self.record_verification(unit["revision"])
        self.assertNotEqual(semantic["implementation"], unit["implementation_version"])
        self.append({**semantic, "target": R1}, {**semantic, "target": R2})
        blocked = self.run_cli("status")
        self.assertNotIn("completion_template", blocked)
        self.assertIn("check --after", blocked["stop_reasons"][0])
        self.complete(at=None, expected=1)
        recorded = self.run_cli("check", "count", "--after")["record"]
        self.assertEqual(self.ready()["implementation_bindings"], recorded["bindings"])
        completion = self.complete(at=None)
        self.assertEqual(completion["implementation_bindings"], recorded["bindings"])
        code.unlink()
        self.assertEqual(self.run_cli("validate")["phase"], "完了")
        change = self.read(self.change)
        history = change["records"][:-1]
        reordered = {**completion, "implementation_bindings": recorded["bindings"][::-1]}
        self.assertIsNone(completion_problem(history, reordered, change))
        self.write(self.change, {**change, "records": history})
        self.append_completion_record({**completion, "implementation_bindings": recorded["bindings"][:1]})
        self.assertNotEqual(self.run_cli("status")["phase"], "完了")

    def test_boundary_rerecord_preserves_implementation_bindings(self):
        self.checked()
        path = self.root / "code.py"
        original = path.read_text()
        path.write_text(original.replace(" @count", ""))
        self.assertIn("消失", self.run_cli("check", "count", "--after", expected=1)["message"])
        self.run_cli("check", "count", "--before", "--file", "code.py", "--author", "作成者")
        before = self.change.read_bytes()
        rejected = self.run_cli("check", "count", "--after", expected=1)
        self.assertIn(f"{SPEC} @count が消失", rejected["message"])
        self.assertEqual(self.change.read_bytes(), before)
        path.write_text(original)
        self.run_cli("check", "count", "--before", "--file", "code.py", "--author", "作成者")
        self.run_cli("check", "count", "--after")

    def test_multiline_string_cannot_satisfy_required_binding(self):
        self.sample()
        self.approve(self.request()["record"])
        code = self.root / "code.py"
        code.write_text(f'example = """\n# Implements: {SPEC}\n"""\n')
        boundary = self.run_cli("check", "count", "--before", "--file", code.name, "--author", "作成者")
        self.assertEqual(boundary["record"]["bindings"], [])
        rejected = self.run_cli("check", "count", "--after", expected=1)
        self.assertIn(f"{SPEC} の Implements がありません", rejected["message"])
        self.assertIn("部分実装では先に進めません", rejected["message"])
        self.assertIn("対象と上流のすべてのSPECに Implements: の束縛が必要です", rejected["message"])
        self.assertIn("実装範囲を分ける場合は変更単位を分けてください", rejected["message"])
        guide = (SKILL / "references/implementation.md").read_text()
        for term in ("承認依頼の提示前", "対象を分け", "取り下げて", "完了まで進め", "check --after"):
            self.assertIn(term, rejected["message"])
            self.assertIn(term, guide)
        for term in ("`withdraw` で判断者と理由を記録", "新しい変更単位ごとに対象と基準版を確認",
                     "仕様レビューと承認依頼をやり直す"):
            self.assertIn(term, guide)
        code.write_text(f"# Implements: {SPEC}\n" + code.read_text())
        self.assertEqual(self.run_cli("check", "count", "--after")["phase"], "検証")

    def test_binding_moves_preserve_history_through_completion(self):
        self.checked()
        code = self.root / "code.py"
        util = self.root / "util.py"
        check = ("check", "count", "--after")
        decision = ("--actor", "依頼者", "--reason", "関数を分離")
        rename = ("--move", "Implements", SPEC, "code.py", "count", "code.py", "length")
        code.write_text(code.read_text().replace("count", "length"))
        self.assertIn("消失", self.run_cli(*check, expected=1)["message"])
        self.assertIn("--move", self.run_cli("next", human=True))
        self.run_cli(*check, *rename, expected=2)
        record = self.run_cli(*check, *rename, *decision)["record"]
        self.assertEqual(record["moves"], [{
            "from": {**self.bindings()[0], "anchor": "count"},
            "to": {**self.bindings()[0], "anchor": "length"},
            "actor": "依頼者", "reason": "関数を分離"}])
        self.run_cli("check", "count", "--before", "--file", "code.py", "--file", "util.py", "--author", "作成者")
        util.write_text(code.read_text())
        code.write_text("pass\n")
        move = ("--move", "Implements", SPEC, "code.py", "length", "util.py", "length")
        self.assertIn("消失", self.run_cli(*check, expected=1)["message"])
        self.run_cli(*check, *move, *decision)
        unit = self.run_cli(*check)
        self.assertEqual(unit["bindings"][0]["path"], "util.py")
        semantic = self.record_verification(unit["revision"])
        self.append({**semantic, "target": R1}, {**semantic, "target": R2})
        self.complete(at=None)
        util.unlink()
        self.assertEqual(self.run_cli("status")["phase"], "完了")

    def test_missing_historical_move_blocks_validation_and_completion(self):
        self.checked()
        code = self.root / "code.py"
        code.write_text(code.read_text().replace("count", "length"))
        check = ("check", "count", "--after")
        self.run_cli(*check, "--move", "Implements", SPEC, "code.py", "count", "code.py", "length",
                     "--actor", "依頼者", "--reason", "改名")
        unit = self.run_cli(*check)
        semantic = self.record_verification(unit["revision"])
        self.append({**semantic, "target": R1}, {**semantic, "target": R2})
        self.ready()
        data = self.read(self.change)
        next(record for record in data["records"] if "moves" in record).pop("moves")
        self.write(self.change, data)
        for command in ("validate", "status", "next"):
            result = self.run_cli(command, expected=1)
            self.assertIn("@count が消失", result["errors"][0]["message"])
            self.assertNotIn("completion_template", result["changes"][0])
        self.complete(at=None, expected=1)

    def test_binding_move_requires_code_definition_on_append_and_verification(self):
        self.checked()
        code = self.root / "code.py"
        renamed = code.read_text().replace("count", "length")
        fake = f'# Implements: {SPEC} @length\nexample = """\ndef length(text): pass\n"""\n'
        move = ("check", "count", "--after", "--move", "Implements", SPEC,
                "code.py", "count", "code.py", "length", "--actor", "依頼者", "--reason", "改名")
        code.write_text(fake)
        before = self.change.read_bytes()
        self.assertIn("@length の定義がありません", self.run_cli(*move, expected=1)["message"])
        self.assertEqual(self.change.read_bytes(), before)
        code.write_text(renamed)
        unit = self.run_cli(*move)
        semantic = self.record_verification(unit["revision"])
        self.append({**semantic, "target": R1}, {**semantic, "target": R2})
        self.ready()
        code.write_text(fake)
        result = self.run_cli("status")
        self.assertIn("@length の定義がありません", " ".join(result["stop_reasons"]))
        self.assertNotIn("completion_template", result)

    def test_binding_move_rejects_missing_definition_and_unmatched_loss(self):
        self.checked()
        code = self.root / "code.py"
        other = f"# Implements: {SPEC} @extra\ndef extra(): pass\n"
        original = code.read_text() + other
        code.write_text(original)
        self.run_cli("check", "count", "--after")
        check = ("check", "count", "--after", "--actor", "依頼者", "--reason", "関数名を変更")
        move = ("--move", "Implements", SPEC, "code.py", "count", "code.py", "other")
        before = self.change.read_bytes()
        code.write_text(original.replace("@count", "@other"))
        self.assertIn("定義がありません", self.run_cli(*check, *move, expected=1)["message"])
        code.write_text(original.replace("count", "other").replace(other, ""))
        self.assertIn("@extra が消失", self.run_cli(*check, *move, expected=1)["message"])
        code.write_text(original.replace("count", "other"))
        self.assertIn("一対一", self.run_cli(*check, *move, *move, expected=1)["message"])
        self.assertIn("消失", self.run_cli(*check, *move[:-1], "missing", expected=1)["message"])
        self.assertEqual(before, self.change.read_bytes())
        self.run_cli(*check, *move)
        code.write_text(original)
        self.assertIn("消失", self.run_cli("check", "count", "--after", expected=1)["message"])
        self.assertIn("@other が消失", self.run_cli("next", human=True))
        data = self.read(self.change)
        data["records"][-1]["moves"][0]["to"]["anchor"] = "missing"
        self.write(self.change, data)
        self.assertIn("一対一", self.run_cli("validate", expected=1)["errors"][0]["message"])
        data["records"][-1]["moves"][0]["to"]["anchor"] = "not an anchor"
        self.write(self.change, data)
        self.assertIn("anchor", self.run_cli("validate", expected=1)["errors"][0]["message"])

    def test_tsx_type_parameter_names_with_dollar_and_comment(self):
        tail = f"\n// Implements: {SPEC} @g\nfunction g() {{}}\n"
        for head in ("const f = <$T extends string>(x: $T) => x",
                     "const f = <$T>(x: $T) => x",
                     "const f = <const /*c*/ T>(x: T) => x"):
            bindings, names = scan_bindings(Path("x.tsx"), (head + tail).encode(), anchors=True)
            self.assertEqual([row[0] for row in bindings], [1], head)
            self.assertIn("g", names)

    def test_existing_anchor_after_jsx_or_go_raw_string(self):
        self.sample()
        self.approve(self.request()["record"])
        files = {
            "View.tsx": f"// Implements: {SPEC} @View\n"
                        "export const Spinner = () => <span />\n"
                        "export function View() { return <div /> }\n",
            "count.go": f"// Implements: {SPEC} @length\n"
                        "const label = `count`\nvar length = 3\n",
        }
        for name, content in files.items():
            (self.root / name).write_text(content)
        self.run_cli("check", "count", "--before", "--file", "View.tsx", "--file", "count.go",
                     "--author", "作成者")
        self.assertEqual(self.run_cli("check", "count", "--after")["phase"], "検証")

    def test_binding_anchors_and_boundary(self):
        self.checked()
        path = self.root / "code.py"
        original = path.read_text()
        self.run_cli("check", "count", "--before", "--file", "code.py", "--author", "作成者")
        for content, reason in ((original.replace("def count", "def other"), "アンカー"),
                                (original.replace(" @count", ""), "消失"),
                                (original + f"# Verifies: {SPEC}\n", "境界違反"),
                                (original + "# Implements: SPEC-COUNT-999\n", "束縛先")):
            with self.subTest(reason=reason):
                path.write_text(content)
                self.assertIn(reason, self.run_cli("check", "count", "--after", expected=1)["message"])
        path.write_text(original)
        (self.root / "extra.py").write_text(f"# Verifies: {TEST}\n")
        self.assertIn("境界違反", self.run_cli("check", "count", "--after", "--file", "code.py",
                                               "--file", "extra.py", expected=1)["message"])

    def test_automated_test_requires_verifies_at_code_ref(self):
        self.sample()
        path = self.req.with_name(f"{TEST}.yaml")
        self.write(path, {**self.read(path), "automation": "automated", "code_ref": "test_count.py"})
        self.approve(self.request()["record"])
        self.run_cli("check", "count", "--before", "--author", "作成者", "--file", "code.py",
                     "--file", "test_count.py")
        (self.root / "code.py").write_text(f"# Implements: {SPEC}\n")
        test = self.root / "test_count.py"
        test.write_text("def test_count():\n    pass\n")
        blocked = self.run_cli("check", "count", "--after", expected=1)
        self.assertIn("Verifies", blocked["message"])
        test.write_text(f"# Verifies: {TEST} @test_count\n" + test.read_text())
        state = self.run_cli("check", "count", "--after")
        self.assertEqual(state["phase"], "検証")
        self.assertEqual(state["record"]["bindings"][1]["anchor"], "test_count")
        test.write_text("def test_count():\n    pass\n")
        blocked = self.run_cli("status")
        self.assertIn("消失", blocked["stop_reasons"][1])
        self.assertNotIn("completion_template", blocked)
        test.write_text(f"# Verifies: {TEST} @test_length\ndef test_length(): pass\n")
        state = self.run_cli("check", "count", "--after", "--move", "Verifies", TEST,
                             "test_count.py", "test_count", "test_count.py", "test_length",
                             "--actor", "依頼者", "--reason", "テスト名を変更")
        self.assertEqual(state["record"]["moves"][0]["to"]["anchor"], "test_length")

    def test_operation_settings(self):
        self.sample()
        config = self.specs / "tora.yaml"
        original = self.read(config)
        self.assertEqual(original["review_limit"], 2)
        self.assertEqual(original["intake_exclude"], [])
        shown = self.request()["record"]
        approved = self.approve(shown)
        for settings in ({"review_limit": 0, "intake_exclude": ["dist", "build/cache"]},
                         {"review_limit": 5}, {"forbidden_terms": {"REQ": ["表示"]}}, {}):
            self.write(config, {**original, **settings})
            state = self.run_cli("status")
            self.assertEqual(state["project_revision"], approved["project_revision"])
            self.assertEqual(state["revision"], shown["revision"])
            self.assertTrue(state["can_implement"])
        for key, invalid in (("review_limit", [True, -1, 1.0, "2", None]),
                             ("forbidden_terms", [None, [], {"UNKNOWN": ["語"]}, {"REQ": "語"},
                                                  {"REQ": [1]}, {"REQ": [" "]}, {"REQ": ["語", "語"]}]),
                             ("intake_exclude", [None, "dist", [1], [False], [" "], ["."], ["/tmp"],
                                                 ["../out"], ["src/../out"], ["C:\\cache"], ["*.log"],
                                                 ["dist", "dist/"]])):
            for value in invalid:
                with self.subTest(key=key, value=value):
                    self.write(config, {**original, key: value})
                    error = self.run_cli("validate", expected=2)
                    self.assertIn("specs/tora.yaml", error["message"])
                    self.assertIn(key, error["message"])
        self.write(config, {**original, "review_limit": 1, "intake_exclude": ["out"]})
        self.run_cli("pack", "enable", "design")
        self.assertEqual(self.read(config)["review_limit"], 1)
        self.assertEqual(self.read(config)["intake_exclude"], ["out"])

    def test_spec_review_limit_and_resume(self):
        self.sample()
        config = self.specs / "tora.yaml"
        settings = self.read(config)
        del settings["review_limit"], settings["intake_exclude"]
        self.write(config, settings)
        for count in range(1, 4):
            self.write(self.req, {**self.read(self.req), "title": f"文字数の表示 {count}"})
            revision = self.run_cli("status")["revision"]
            self.append({**self.review(revision), "findings": ["用語", "根拠"]})
            state = self.run_cli("status")
            self.assertEqual(state["phase"], "作成")
            if count < 3:
                self.assertEqual(state["human_decisions"], [])
        for command in ("status", "next"):
            state = self.run_cli(command)
            for key in ("stop_reasons", "human_decisions"):
                self.assertIn("仕様レビューで必須指摘が 3 回連続", " ".join(state[key]))
            self.assertIn("review_continue", state["next_actions"][0])
            guidance = state["next_actions"][-1]
            self.assertIn("specs/tora.yaml の review_policy", guidance)
            self.assertIn("個人情報・認証情報・金銭・法規制の確認は全範囲で必須", guidance)
            self.assertEqual(state["changes"][0]["next_actions"], state["next_actions"])
            output = self.run_cli(command, human=True)
            self.assertLess(output.index("review_continue"), output.index(guidance))
            self.assertNotIn("can_request", state)
        self.run_cli("request", "count", expected=1)
        decision = {"type": "review_continue", "review": "review", "actor": "依頼者", "reason": "方針を変更"}
        self.append(decision)
        state = self.run_cli("next")
        self.assertEqual(state["human_decisions"], [])
        self.assertIn("必須指摘", state["stop_reasons"][0])
        self.assertNotIn("can_request", state)
        self.append({**self.review(revision), "findings": ["要修正"]})
        self.assertEqual(self.run_cli("status")["human_decisions"], [])
        self.assertTrue(self.request()["can_approve"])

    def test_review_limit_uses_policy_and_resets_on_clear_review(self):
        self.sample()
        config = self.specs / "tora.yaml"
        self.write(config, {**self.read(config), "review_limit": 1, "review_policy": "personal"})
        review = self.review(self.run_cli("status")["revision"])
        required = {**review, "assessment": [{"category": "legal", "finding": "要修正", "reason": "根拠"}]}
        optional = {**review, "assessment": [{"category": "abuse", "finding": "提案", "reason": "根拠"}]}
        self.append(required, optional, required)
        self.assertEqual(self.run_cli("next")["human_decisions"], [])
        self.append(required)
        self.assertIn("2 回連続", self.run_cli("status")["human_decisions"][0])
        self.append(review)
        self.assertTrue(self.run_cli("status")["can_request"])
        self.write(config, {**self.read(config), "review_limit": 0})
        self.append(required)
        self.assertIn("1 回連続", self.run_cli("next")["human_decisions"][0])
        self.append({"type": "review_continue", "review": "review", "actor": "依頼者", "reason": " "})
        self.assertIn("空白", self.run_cli("validate", expected=1)["errors"][0]["message"])

    def test_implementation_review_limit_across_versions(self):
        state = self.checked()
        revision = state["revision"]
        code = self.root / "code.py"
        for count in range(1, 4):
            code.write_text(f"# Implements: {SPEC} @count\ndef count(text):\n    return {count}\n")
            current = {"revision": revision, "implementation": self.run_cli("status")["implementation_version"]}
            self.append({**self.implementation_review(current), "findings": ["修正必須"]})
            if count < 3:
                self.assertTrue(self.run_cli("status")["can_implement"])
        for command in ("status", "next"):
            blocked = self.run_cli(command)
            self.assertEqual(blocked["phase"], "検証")
            self.assertIn("実装レビューで必須指摘が 3 回連続", " ".join(blocked["stop_reasons"]))
            self.assertIn("人の判断", blocked["human_decisions"][0])
            self.assertIn("implementation_review", blocked["next_actions"][0])
            self.assertNotIn("can_implement", blocked)
            self.assertNotIn("completion_template", blocked)
        self.run_cli("check", "count", "--before", expected=1)
        self.complete(expected=1)
        decision = {"type": "review_continue", "review": "review", "actor": "依頼者", "reason": "再確認"}
        self.append(decision)
        self.assertNotIn("can_implement", self.run_cli("next"))
        self.append({**decision, "review": "implementation_review"})
        resumed = self.run_cli("next")
        self.assertTrue(resumed["can_implement"])
        self.assertIn("必須指摘", " ".join(resumed["stop_reasons"]))
        self.assertEqual(resumed["human_decisions"], [])

    def test_review_policy_guidance_for_authoring_and_implementation(self):
        self.sample()
        for policy, focus in (
            ("personal", ("個人", "通常利用")),
            ("limited", ("限定", "権限", "データの取り違え")),
            ("public", ("公開", "悪用", "権限", "入力検証", "認証情報の扱い", "最初から")),
        ):
            revision = self.run_cli("init", "--review-policy", policy)["revision"]
            self.append({**self.review(revision), "findings": ["受入条件を補う"]})
            for phase in ("作成", "実装"):
                if phase == "実装":
                    self.append(self.review(revision), *self.approval(revision))
                for command in ("status", "next"):
                    with self.subTest(policy=policy, phase=phase, command=command):
                        unit = self.run_cli(command)["changes"][0]
                        self.assertEqual(unit["phase"], phase)
                        if command == "status":
                            self.assertEqual(unit["review_policy"], policy)
                        else:
                            self.assertNotIn("review_policy", unit)
                        guidance = unit["next_actions"][-1]
                        for term in (*focus, policy, "specs/tora.yaml", "review_policy",
                                     "個人情報・認証情報・金銭・法規制", "全範囲で必須"):
                            self.assertIn(term, guidance)
                        output = self.run_cli(command, human=True)
                        self.assertIn(f"確認点 {guidance}", output)
                        self.assertNotIn(f"次の行動 {guidance}", output)

    def test_review_policy_guidance_before_creating_added_target(self):
        self.sample()
        self.run_cli("init", "--review-policy", "limited")
        change = self.read(self.change)
        missing = "REQ-COUNT-002"
        change["targets"]["add"].append(missing)
        self.write(self.change, change)

        for command in ("status", "next"):
            with self.subTest(command=command):
                result = self.run_cli(command, expected=1)
                error = f"変更対象 {missing} がありません。"
                self.assertIn(error, [issue["message"] for issue in result["errors"]])
                for state in (result, result["changes"][0]):
                    self.assertEqual(state["phase"], "作成")
                    actions = "\n".join(state["next_actions"])
                    for term in ("検証エラーを修正して再検証する", "specs/tora.yaml の review_policy",
                                 "限定（limited）", "権限とデータの取り違え", "全範囲で必須"):
                        self.assertIn(term, actions)
                output = self.run_cli(command, expected=1, human=True)
                self.assertIn(error, output)
                self.assertIn("検証エラーを修正して再検証する", output)
                self.assertIn("権限とデータの取り違え", output)

    def test_review_policy(self):
        self.sample()
        for policy, categories in (("personal", {"normal"}), ("limited", {"normal", "access"}),
                                   ("public", {"normal", "access", "abuse"})):
            revision = self.run_cli("init", "--review-policy", policy)["revision"]
            for category in ("normal", "access", "abuse", "credentials", "privacy", "money", "legal"):
                with self.subTest(policy=policy, category=category):
                    self.append({**self.review(revision), "assessment": [
                        {"category": category, "finding": "確認事項", "reason": "想定される影響"}]})
                    expected = "作成" if category in categories | {"credentials", "privacy", "money", "legal"} else "承認"
                    self.assertEqual(self.run_cli("status")["phase"], expected)

    def test_parent_judgment_after_question_resolution(self):
        self.sample()
        self.append({"type": "question", "topic": "未決"})
        path, child = self.add_child_test()
        child["id"] = "a-child"
        extra = self.run_cli("status")["changes"][1]
        child["records"].append(self.review(extra["revision"]))
        self.write(path, child)
        for command in ("status", "next"):
            parent, extra = self.run_cli(command)["changes"]
            self.assertEqual(parent["phase"], "聞き取り")
            self.assertNotIn("can_request", extra)
            self.assertIn("親の未決事項の解消待ち（count）", extra["stop_reasons"])
            self.assertNotIn("完了待ち", "".join(extra["stop_reasons"]))
            self.assertNotIn("predecessor_guidance", parent)
            guidance, = extra["predecessor_guidance"]
            self.assertEqual(guidance["order"], ["countの未決事項の解消", "a-childの工程を再確認"])
            self.assertNotIn("完了記録 →", guidance["message"])
            self.assertIn(guidance["message"], extra["next_actions"])
        self.append({"type": "decision", "topic": "未決", "actor": "依頼者", "outcome": "resolved", "reason": "確定"})
        parent, extra = self.run_cli("status")["changes"]
        self.assertIn("判断待ち", extra["stop_reasons"][0])
        self.assertNotIn("完了待ち", extra["stop_reasons"][0])
        guidance, = extra["predecessor_guidance"]
        self.assertEqual(guidance["order"], ["countの影響判断", "a-childの工程を再確認"])
        key = child["targets"]["add"][0]
        self.append({"type": "impact", "target": key, "revision": parent["revision"],
                     "basis": parent["impact_basis"][key], "action": "defer", "actor": "依頼者", "reason": "別件"})
        parent, extra = self.run_cli("next")["changes"]
        self.assertEqual(parent["phase"], "レビュー")
        self.assertTrue(extra["can_request"])
        self.assertNotIn("predecessor_guidance", extra)

    def test_approved_parent_question_keeps_completion_order(self):
        revision = self.sample()["revision"]
        self.append(self.review(revision), *self.approval(revision))
        self.write(self.req, {**self.read(self.req), "title": "文字数の再確認"})
        path, child = self.add_child_test()
        extra = next(unit for unit in self.run_cli("status")["changes"] if unit["id"] == "extra")
        child["records"].append(self.review(extra["revision"], extra["impact_basis"]))
        self.write(path, child)
        self.append({"type": "question", "topic": "未決"})
        for command in ("status", "next"):
            units = {unit["id"]: unit for unit in self.run_cli(command)["changes"]}
            self.assertEqual(units["count"]["phase"], "聞き取り")
            self.assertNotIn("can_request", units["extra"])
            self.assertIn("完了待ち（count）", " ".join(units["extra"]["stop_reasons"]))
            guidance, = units["extra"]["predecessor_guidance"]
            self.assertEqual(guidance["approval"], "expired")
            self.assertEqual(guidance["order"], ["countの確認・判断", "countの再レビュー・再提示・再承認",
                                                 "countの実装・検証・完了記録", "extraの提示・承認"])

    def test_guidance_for_children_and_unrelated_errors(self):
        revision = self.sample()["revision"]
        self.append(self.review(revision))
        path, child = self.add_child_test()
        child["id"] = "a-child"
        extra = self.run_cli("status")["changes"][1]
        child["records"].append(self.review(extra["revision"]))
        self.write(path, child)
        parent, extra = self.run_cli("next")["changes"]
        self.assertTrue(parent["can_request"])
        self.assertNotIn("can_request", extra)
        for command in ("status", "next"):
            parent, child_state = self.run_cli(command)["changes"]
            self.assertNotIn("predecessor_guidance", parent)
            self.assertNotIn("a-childの実装", "".join(parent["next_actions"]))
            guidance, = child_state["predecessor_guidance"]
            self.assertEqual(guidance["change"], "count")
            self.assertEqual(guidance["order"], ["countの提示・影響判断", "a-childの工程を再確認"])
            self.assertIn(guidance["message"], child_state["next_actions"])
            self.assertNotIn("完了記録 →", guidance["message"])
            output = self.run_cli(command, human=True)
            self.assertIn(guidance["message"], output)
            self.assertNotIn("引き継ぎ元のa-child", output)
            self.assertIn("親の提示を優先", child_state["stop_reasons"][0])
            self.assertIn("count", child_state["stop_reasons"][0])
            self.assertIn("影響判断", child_state["next_actions"][0])
            self.assertIn("工程を再確認", child_state["next_actions"][0])
            self.assertNotIn("完了待ち", child_state["stop_reasons"][0])
        self.run_cli("request", "a-child", expected=1)
        self.append({"type": "question", "topic": "親の未決"})
        self.append({"type": "decision", "topic": "親の未決", "actor": "依頼者", "reason": "解決", "outcome": "resolved"})
        parent, extra = self.run_cli("next")["changes"]
        self.assertTrue(parent["can_request"])
        self.assertNotIn("can_request", extra)
        path.unlink()
        self.req.with_name("TEST-COUNT-002.yaml").unlink()
        semantic = self.start_verification(revision)
        self.append({**semantic, "target": R1}, {**semantic, "target": R2})
        self.ready()
        self.write(path, {"id": "broken"})
        self.assertNotIn("tora complete", self.run_cli("next", expected=1, human=True))
        self.assertNotIn("completion_template", self.run_cli("next", expected=1)["changes"][0])

    def test_generated_state_tracks_exception_expiration(self):
        revision = self.sample()["revision"]
        self.append({"type": "confirmation", "topic": "上限", "owner": "依頼者", "evidence": "回答"},
                    self.exception(revision, "上限"))
        expires = datetime(2099, 1, 1, 12)
        with patch("tora_lib.workflow.datetime") as clock:
            clock.now.return_value = expires - timedelta(days=1)
            self.run_cli("build")
            clock.now.return_value = expires
            self.assertEqual(self.run_cli("status")["generated_state"], "current")
            self.assertEqual(self.run_cli("build")["phase"], "レビュー")
            self.assertEqual(self.run_cli("next")["generated_state"], "current")
            clock.now.return_value = expires + timedelta(days=1)
            for command in ("status", "next"):
                state = self.run_cli(command)
                self.assertEqual(state["phase"], "作成")
                self.assertIn("期限切れ", state["stop_reasons"][0])
                self.assertEqual(state["generated_state"], "stale")
            self.run_cli("build")
            self.assertEqual(self.run_cli("status")["generated_state"], "current")
            self.append({"type": "decision", "topic": "上限", "outcome": "delegated",
                         "actor": "依頼者", "reason": "上限を決定"})
            self.assertEqual(self.run_cli("next")["generated_state"], "stale")
            self.run_cli("build")
            self.assertEqual(self.run_cli("next")["generated_state"], "current")

    def test_generated_state_tracks_review_warnings_after_exception_expiration(self):
        self.sample()
        pending = {"what": "表示上限", "owner": "依頼者", "evidence": "回答", "blocks": "承認"}
        self.write(self.req, {**self.read(self.req), "pending_confirmations": [pending]})
        revision = self.run_cli("status")["revision"]
        self.append(self.exception(revision, pending["what"]))
        expires = datetime(2099, 1, 1, 12)
        with patch("tora_lib.workflow.datetime") as clock:
            clock.now.return_value = expires - timedelta(days=1)
            before = self.run_cli("build")
            self.assertEqual(before["phase"], "レビュー")
            count = before["review_prep"]["mechanical_check"]["warning_count"]
            clock.now.return_value = expires
            for command in ("status", "next"):
                self.assertEqual(self.run_cli(command)["generated_state"], "current")
            clock.now.return_value = expires + timedelta(days=1)
            for command in ("status", "next"):
                after = self.run_cli(command)
                self.assertEqual(after["phase"], "レビュー")
                self.assertEqual(after["stop_reasons"], before["stop_reasons"])
                self.assertIn(f"警告（judgment）{count + 1}件", "\n".join(after["next_actions"]))
                self.assertEqual(after["generated_state"], "stale")
            self.assertEqual(self.run_cli("status")["review_prep"]["generated_state"], "stale")
            self.run_cli("build")
            self.assertEqual(self.run_cli("next")["generated_state"], "current")
            for path in ("markdown/changes/change-count.md", "spec.html"):
                self.assertNotIn("警告（judgment）", (self.specs / path).read_text())

    def test_generated_state_tracks_expired_exception_on_impact_candidate(self):
        self.sample()
        change = self.read(self.change)
        change["targets"]["add"].remove(TEST)
        self.write(self.change, change)
        test_path = self.sources / "items/TEST-COUNT-001.yaml"
        pending = {"what": "絵文字の数え方", "owner": "依頼者", "evidence": "回答", "blocks": "レビュー"}
        self.write(test_path, {**self.read(test_path), "pending_confirmations": [pending]})
        unit = self.run_cli("status")
        self.defer_impacts(unit)
        self.append(self.exception(unit["revision"], pending["what"]))
        expires = datetime(2099, 1, 1, 12)
        outputs = [self.specs / path for path in ("markdown/changes/change-count.md", "spec.html")]
        with patch("tora_lib.workflow.datetime") as clock, patch("tora_lib.workflow.date", wraps=date) as calendar:
            clock.now.return_value = expires - timedelta(days=1)
            calendar.today.return_value = clock.now.return_value.date()
            before = self.run_cli("build")
            self.assertIn(TEST, before["impact_candidates"])
            self.assertEqual(before["phase"], "レビュー")
            check = before["review_prep"]["mechanical_check"]
            self.assertTrue(check["passed"])
            self.assertEqual(check["unresolved_count"], 0)
            self.assertFalse((self.specs / "markdown/_project/open-questions.md").exists())
            for path in outputs:
                self.assertNotIn("機械チェック", path.read_text())

            clock.now.return_value = expires
            calendar.today.return_value = expires.date()
            on_deadline = self.run_cli("status")
            self.assertEqual(on_deadline["generated_state"], "current")
            self.assertEqual(on_deadline["review_prep"]["mechanical_check"], check)
            clock.now.return_value = expires + timedelta(days=1)
            calendar.today.return_value = clock.now.return_value.date()
            for command in ("status", "next"):
                after = self.run_cli(command)
                self.assertEqual(after["phase"], before["phase"])
                self.assertEqual(after["stop_reasons"], [f"確認待ち（{pending['what']}）", *before["stop_reasons"]])
                if command == "status":
                    self.assertEqual(after["review_prep"]["mechanical_check"],
                                     {**check, "passed": False, "unresolved_count": 1})
                self.assertIn("機械チェック未合格", "\n".join(after["next_actions"]))
                self.assertEqual(after["generated_state"], "stale")
            self.run_cli("build")
            self.assertEqual(self.run_cli("next")["generated_state"], "current")
            listing = (self.specs / "markdown/_project/open-questions.md").read_text()
            self.assertIn("確認待ちの論点（1件）", listing)
            self.assertEqual(listing.count(pending["what"]), 1)
            for path in outputs:
                self.assertNotIn("機械チェック", path.read_text())

    def test_generated_state_tracks_expired_confirmation_with_open_question(self):
        revision = self.sample()["revision"]
        self.append({"type": "question", "topic": "単位"},
                    {"type": "confirmation", "topic": "上限", "owner": "依頼者", "evidence": "回答"},
                    self.exception(revision, "上限"))
        questions = self.specs / "markdown/_project/open-questions.md"
        expires = datetime(2099, 1, 1, 12)
        with patch("tora_lib.workflow.datetime") as clock:
            clock.now.return_value = expires - timedelta(days=1)
            before = self.run_cli("build")
            self.assertIn("単位", questions.read_text())
            self.assertNotIn("上限", questions.read_text())
            clock.now.return_value = expires
            self.assertEqual(self.run_cli("status")["generated_state"], "current")
            clock.now.return_value = expires + timedelta(days=1)
            for command in ("status", "next"):
                after = self.run_cli(command)
                self.assertEqual(after["phase"], before["phase"])
                self.assertEqual(after["stop_reasons"], before["stop_reasons"])
                self.assertEqual(after["generated_state"], "stale")
            self.run_cli("build")
            self.assertIn("決まっていないこと（1件）", questions.read_text())
            self.assertIn("確認待ちの論点（1件）", questions.read_text())
            self.assertIn("上限", questions.read_text().split("確認待ちの論点（1件）")[1])
            self.assertEqual(self.run_cli("status")["generated_state"], "current")

    def test_generated_state_tracks_stop_reason_without_phase_change(self):
        self.sample()
        pending = {"what": "上限", "owner": "依頼者", "evidence": "回答", "blocks": "作成", "due": "2099-01-01"}
        self.write(self.req, {**self.read(self.req), "pending_confirmations": [pending]})
        with patch("tora_lib.workflow.datetime") as clock:
            clock.now.return_value = datetime(2099, 1, 1, 12)
            before = self.run_cli("build")
            clock.now.return_value = datetime(2099, 1, 2, 12)
            after = self.run_cli("next")
            self.assertEqual(before["phase"], after["phase"])
            self.assertNotEqual(before["stop_reasons"], after["stop_reasons"])
            self.assertIn("期限切れ", after["stop_reasons"][0])
            self.assertEqual(after["generated_state"], "stale")

    def test_build_guidance_before_rereview_with_findings(self):
        revision = self.sample()["revision"]
        self.run_cli("build")
        self.append({**self.review(revision), "findings": ["用語"]})
        status = self.run_cli("status")
        self.assertEqual(status["phase"], "作成")
        self.assertEqual(status["review_prep"]["mode"], "current")
        for expected in ("stale", "missing"):
            nxt = self.run_cli("next")
            self.assertEqual(nxt["generated_state"], expected)
            self.assertIn("レビュー依頼前に build", nxt["next_actions"][0])
            self.assertIn("独立したレビュー", nxt["next_actions"][1])
            self.assertEqual(nxt["changes"][0]["next_actions"], nxt["next_actions"])
            (self.specs / ".tora/build.json").unlink(missing_ok=True)
        self.run_cli("build")
        nxt = self.run_cli("next")
        self.assertEqual(nxt["generated_state"], "current")
        self.assertEqual(nxt["next_actions"], status["next_actions"][1:])
        self.assertNotIn("build", " ".join(nxt["next_actions"]))

    def assert_project_outputs(self, state, phase):
        for command in ("status", "next"):
            result = self.run_cli(command)
            self.assertEqual(result["phase"], phase)
            self.assertEqual(result["generated_state"], state)
            self.assertEqual("build" in result["generated_outputs"], state != "current")
            if state == "missing":
                self.assertEqual(
                    result["generated_outputs"],
                    "要再生成（照合記録がありません）。レビュー依頼前に build してください。")
            human = self.run_cli(command, human=True)
            self.assertIn(f"生成物 {state} {result['generated_outputs']}", human)
            for unit in result["changes"]:
                self.assertNotIn("review_prep", unit)

    def test_generated_state_without_changes(self):
        self.run_cli("init")
        self.assert_project_outputs("missing", "聞き取り")
        self.run_cli("build")
        self.assert_project_outputs("current", "聞き取り")
        self.assertEqual(self.run_cli("next")["changes"], [])

    def test_generated_state_after_last_completion(self):
        revision = self.sample()["revision"]
        semantic = self.start_verification(revision)
        self.append({**semantic, "target": R1}, {**semantic, "target": R2})
        self.run_cli("build")
        self.complete()
        self.assert_project_outputs("stale", "完了")
        self.run_cli("build")
        self.assert_project_outputs("current", "完了")

    def test_generated_state_after_last_withdrawal(self):
        self.sample()
        shown = self.request()["record"]
        self.assertEqual(self.run_cli("next")["generated_state"], "current")
        self.run_cli("withdraw", "count", "--request-id", shown["request_id"], "--actor", "依頼者",
                     "--reason", "対象範囲を見直す")
        self.assert_project_outputs("stale", "取り下げ")
        self.run_cli("build")
        self.assert_project_outputs("current", "取り下げ")

    def test_generated_state_tracks_build_inputs_and_files(self):
        self.sample()

        def check(state):
            status = self.run_cli("status")
            prep = status["changes"][0]["review_prep"]
            self.assertEqual(prep["generated_state"], state)
            self.assertIn(prep["generated_outputs"], self.run_cli("status", human=True))
            nxt = self.run_cli("next")
            self.assertEqual(nxt["changes"][0]["generated_state"], state)
            for result in (status, nxt):
                self.assertEqual(result["generated_state"], state)
                self.assertEqual(result["generated_outputs"], prep["generated_outputs"])
            actions = " ".join(nxt["next_actions"])
            self.assertEqual("依頼前に build" in actions, state != "current")

        check("missing")
        result = self.run_cli("build")
        check("current")
        path = self.specs / ".tora/build.json"
        record = json.loads(path.read_text())
        self.assertEqual(record["revision"], result["project_revision"])
        self.assertEqual(set(record["files"]), set(result["files"]))
        for name, value in record["files"].items():
            self.assertEqual(value, hashlib.sha256((self.root / name).read_bytes()).hexdigest())
        output = self.specs / "spec.md"
        output.write_text("編集")
        check("stale")
        self.run_cli("build")
        output.unlink()
        check("stale")
        self.run_cli("build")
        path.write_bytes(b"\xff")
        check("stale")
        self.run_cli("build")
        self.write(self.req, {**self.read(self.req), "description": "入力の文字数を大きく表示する。"})
        check("stale")
        self.run_cli("build")
        self.append(self.review(self.run_cli("status")["revision"]))
        self.assertEqual(self.run_cli("status")["project_revision"], json.loads(path.read_text())["revision"])
        self.assertEqual(self.run_cli("status")["review_prep"]["generated_state"], "stale")
        self.run_cli("request", "count")
        self.assertEqual(self.run_cli("status")["review_prep"]["generated_state"], "current")

    def test_generated_state_tracks_settings(self):
        self.sample()
        self.append({**self.review(self.run_cli("status")["revision"]), "findings": ["要修正"]})
        self.run_cli("build")
        config = self.specs / "tora.yaml"
        original = self.read(config)
        before = self.run_cli("next")
        self.assertEqual(before["changes"][0]["generated_state"], "current")
        for setting in ({"review_limit": 0}, {"intake_exclude": ["dist"]},
                        {"forbidden_terms": {"REQ": ["表示"]}}, {"packs": ["core", "design"]}):
            with self.subTest(setting=setting):
                self.write(config, {**original, **setting})
                after = self.run_cli("next")
                self.assertEqual(after["changes"][0]["generated_state"], "stale")
                if "review_limit" in setting:
                    self.assertIn("review_continue", after["next_actions"][0])
                    self.assertNotIn("review_continue", before["next_actions"][0])
        self.run_cli("build")
        self.assertEqual(self.run_cli("next")["changes"][0]["generated_state"], "current")

    def test_generated_state_tracks_extra_generated_markdown(self):
        self.sample()
        self.run_cli("build")
        markdown = self.specs / "markdown"
        for folder in ("items", "_project", "changes"):
            path = markdown / folder / "old.md"
            path.write_text("# メモ")
            self.assertEqual(self.run_cli("next")["changes"][0]["generated_state"], "current")
            markers = ["<!-- TORA build -->"]
            if folder == "items":
                markers.append("generated: TORA build")
            for marker in markers:
                path.write_text(marker + "\n")
                self.assertEqual(self.run_cli("next")["changes"][0]["generated_state"], "stale")
                self.run_cli("build")
                self.assertFalse(path.exists())

    def assert_failed_build_state(self, result, expected):
        status = self.run_cli("status")
        self.assertFalse(result["ok"])
        self.assertEqual(result["generated_state"], expected)
        for key in ("generated_outputs", "next_actions", "changes"):
            self.assertEqual(result[key], status[key])
        for unit in result["changes"]:
            prep = unit["review_prep"]
            self.assertEqual(prep["generated_state"], expected)
            self.assertEqual(prep["generated_outputs"], result["generated_outputs"])

    def test_failed_build_reports_actual_generated_state(self):
        self.sample()
        self.add_child_test()
        with patch("tora.build", side_effect=OSError("書き込み失敗")):
            self.assert_failed_build_state(self.run_cli("build", expected=2), "missing")
        self.run_cli("build")
        with patch("tora.build", side_effect=OSError("書き込み失敗")):
            self.assert_failed_build_state(self.run_cli("build", expected=2), "current")
        (self.specs / "spec.md").write_text("編集")
        with patch("tora.build", side_effect=OSError("書き込み失敗")):
            self.assert_failed_build_state(self.run_cli("build", expected=2), "stale")

    def test_failed_request_reports_stale_outputs_after_presentation(self):
        revision = self.sample()["revision"]
        self.append(self.review(revision))
        self.add_child_test()
        self.run_cli("build")
        with patch("tora.build", side_effect=OSError("書き込み失敗")):
            result = self.run_cli("request", "count", expected=2)
        self.assert_failed_build_state(result, "stale")
        self.assertIn("追記済み", result["message"])

    def test_build_and_request_reject_archive_links_before_writing(self):
        self.sample()
        original = self.change.read_bytes()
        archive = self.specs / ".tora"
        target = self.root / "target"
        target.mkdir()
        for link in (archive, archive / "build.json"):
            if link != archive:
                archive.mkdir()
            link.symlink_to(target, target_is_directory=True)
            for command in (("build",), ("request", "count")):
                with self.subTest(link=link, command=command):
                    result = self.run_cli(*command, expected=2)
                    self.assertIn("シンボリックリンク", result["message"])
                    self.assertEqual(list(target.iterdir()), [])
                    self.assertFalse((archive / "revisions").exists())
                    self.assertFalse((archive / "requests").exists())
                    self.assertFalse((self.specs / "spec.md").exists())
                    self.assertEqual(self.change.read_bytes(), original)
            link.unlink()

    def test_review_prep_current_human_shows_mode_once(self):
        revision = self.sample()["revision"]
        self.append(self.review(revision))
        prep = self.run_cli("status")["changes"][0]["review_prep"]
        self.assertEqual(prep["mode"], "current")
        self.assertEqual(prep["reason"], "現在の版はレビュー済みです。")
        output = self.run_cli("status", human=True)
        self.assertIn("レビュー方式 現在の版はレビュー済み\n", output)
        self.assertEqual(output.count("現在の版はレビュー済み"), 1)

    def test_review_prep_full_then_diff(self):
        self.sample()
        unit = self.run_cli("status")["changes"][0]
        prep = unit["review_prep"]
        self.assertEqual(prep["mode"], "full")
        self.assertTrue(prep["mechanical_check"]["passed"])
        self.assertIn("参照とリンク", prep["mechanical_check"]["checks"])
        self.assertTrue(any("機械チェック合格済み" in action for action in unit["next_actions"]))
        self.assertTrue(any("観点ごとに担当を分けない" in action for action in unit["next_actions"]))
        self.run_cli("build")
        review = self.review(unit["revision"], unit["impact_basis"])
        review["findings"] = ["空文字の扱いを明記する。"]
        self.append(review)
        req = self.read(self.req)
        req["description"] = "入力の文字数を大きく表示する。"
        self.write(self.req, req)
        unit = self.run_cli("status")["changes"][0]
        prep = unit["review_prep"]
        self.assertEqual(prep["mode"], "diff")
        self.assertEqual(prep["changed_items"], [REQ])
        self.assertEqual(unit["phase"], "作成")
        self.assertNotIn(REQ, prep["affected_items"])
        self.assertIn(SPEC, prep["affected_items"])
        items = prep["changed_items"] + prep["affected_items"] + prep["context_items"]
        self.assertEqual(len(items), len(set(items)))
        output = self.run_cli("next", human=True)
        self.assertIn("工程　count　作成（再レビュー待ち）", output)
        self.assertIn("現在の仕様を再レビューし、結果を記録する", output)
        self.assertIn(f"変更項目1件と影響項目{len(prep['affected_items'])}件", output)
        self.assertEqual(prep["previous_findings"], ["空文字の扱いを明記する。"])
        guidance = next(action for action in unit["next_actions"] if "status の review_prep" in action)
        self.assertIn("差分レビュー", guidance)
        self.assertIn("個人情報・認証情報・金銭・法規制に触れる項目は、差分範囲外でも確認範囲を狭めず確認する", guidance)
        self.assertNotIn(REQ, guidance)
        self.assertIn("前回指摘（必須指摘1件、推奨は含まない）の解消確認も行う", guidance)
        self.assertIn("文脈項目（上流・兄弟経路）4件", guidance)
        self.assertIn("判断観点（", guidance)
        self.assertIn("項目間の意味の整合が取れているか", guidance)
        human = self.run_cli("status", human=True)
        self.assertIn("機械チェック 合格", human)
        self.assertIn("レビュー方式 差分レビュー", human)

    def test_review_prep_unresolved_and_missing_snapshot(self):
        self.sample()
        self.append({"type": "question", "topic": "表示位置"})
        unit = self.run_cli("status")["changes"][0]
        self.assertFalse(unit["review_prep"]["mechanical_check"]["passed"])
        self.assertEqual(unit["review_prep"]["mechanical_check"]["unresolved_count"], 1)
        self.append({"type": "decision", "topic": "表示位置", "actor": "依頼者",
                     "reason": "決めた", "outcome": "resolved"})
        unit = self.run_cli("status")["changes"][0]
        self.assertTrue(unit["review_prep"]["mechanical_check"]["passed"])
        # build していない版をレビューしたことにすると、保存済み正本がなく全体に戻る。
        review = self.review(unit["revision"], unit["impact_basis"])
        self.append(review)
        req = self.read(self.req)
        req["description"] = "入力の文字数を大きく表示する。"
        self.write(self.req, req)
        prep = self.run_cli("status")["changes"][0]["review_prep"]
        self.assertEqual(prep["mode"], "full")
        self.assertIn("保存済み正本がない", prep["reason"])

    def test_review_prep_guidance_documented(self):
        text = (SKILL / "references/review.md").read_text(encoding="utf-8")
        for phrase in ("レビュー依頼の下ごしらえと差分レビュー", "機械チェック合格済み",
                       "changed_items", "affected_items", "観点ごとに担当を分けて並列にレビューしない"):
            self.assertIn(phrase, text)
        self.assertIn("review_prep", self.run_cli("help", "status", human=True))

    def test_review_prep_late_confirmation_and_reference_change(self):
        self.sample()
        req = self.read(self.req)
        req["pending_confirmations"] = [{"what": "実機確認", "owner": "依頼者",
                                         "evidence": "操作結果", "blocks": "完了"}]
        self.write(self.req, req)
        unit = self.run_cli("status")["changes"][0]
        self.assertEqual(unit["phase"], "レビュー")
        self.assertTrue(unit["review_prep"]["mechanical_check"]["passed"])
        self.run_cli("build")
        self.append(self.review(unit["revision"], unit["impact_basis"]))
        change = self.read(self.change)
        change["references"] = [{"source": "依頼文", "version": "2"}]
        self.write(self.change, change)
        unit = self.run_cli("status")["changes"][0]
        prep = unit["review_prep"]
        self.assertEqual(prep["mode"], "full")
        self.assertIn("参照資料", prep["settings_changed"])
        self.assertTrue(any("機械チェック合格済み" in action for action in unit["next_actions"]))

    def test_review_prep_route_change_requires_full_review(self):
        self.sample()
        unit = self.run_cli("status")["changes"][0]
        self.run_cli("build")
        self.append(self.review(unit["revision"], unit["impact_basis"]))
        change = self.read(self.change)
        change["route"] = {"mode": "light", "actor": "依頼者",
                           "reason": "対象が1項目で、表示文言だけの変更のため"}
        self.write(self.change, change)
        prep = self.run_cli("status")["changes"][0]["review_prep"]
        self.assertEqual(prep["changed_items"], [])
        self.assertEqual(prep["settings_changed"], ["工程の重さ"])
        self.assertEqual(prep["mode"], "full")

    def test_review_prep_glossary_error_blocks(self):
        self.sample()
        glossary = self.sources / "glossary.yaml"
        data = self.read(glossary)
        data["terms"].append({"term": "長さ", "definition": "入力の長さ。", "aliases": ["文字数"]})
        self.write(glossary, data)
        unit = self.run_cli("status", expected=1)["changes"][0]
        self.assertFalse(unit["review_prep"]["mechanical_check"]["passed"])
        self.assertGreaterEqual(unit["review_prep"]["mechanical_check"]["error_count"], 1)

    def test_review_prep_shared_item_error_blocks(self):
        self.sample()
        other = self.read(self.change)
        other["id"] = "other"
        other["targets"] = {"add": [], "update": [REQ], "delete": []}
        self.write(self.specs / "changes/other.yaml", other)
        req = self.read(self.req)
        req["upstream"].append({"relation": "governed_by", "id": "POL-COUNT-999"})
        self.write(self.req, req)
        units = self.run_cli("status", expected=1)["changes"]
        unit = next(row for row in units if row["id"] == "count")
        self.assertFalse(unit["review_prep"]["mechanical_check"]["passed"])
        self.assertGreaterEqual(unit["review_prep"]["mechanical_check"]["error_count"], 1)

    def test_review_prep_registry_row_duplicate_blocks(self):
        self.sample()
        glossary = self.sources / "glossary.yaml"
        data = self.read(glossary)
        row = {"term": "長さ", "definition": "入力の長さ。"}
        data["terms"].extend([row, dict(row)])
        self.write(glossary, data)
        unit = self.run_cli("status", expected=1)["changes"][0]
        self.assertFalse(unit["review_prep"]["mechanical_check"]["passed"])
        self.assertGreaterEqual(unit["review_prep"]["mechanical_check"]["error_count"], 1)

    def test_review_prep_impact_candidate_problems_block(self):
        self.sample()
        change = self.read(self.change)
        change["targets"]["add"].remove(TEST)
        self.write(self.change, change)
        test_path = self.sources / "items/TEST-COUNT-001.yaml"
        test = self.read(test_path)
        test["open_questions"] = ["絵文字の数え方をどうするか"]
        self.write(test_path, test)
        unit = self.run_cli("status")["changes"][0]
        self.assertIn(TEST, unit["impact_candidates"])
        self.assertFalse(unit["review_prep"]["mechanical_check"]["passed"])
        self.assertGreaterEqual(unit["review_prep"]["mechanical_check"]["unresolved_count"], 1)
        test.pop("open_questions")
        test["upstream"].append({"relation": "verifies", "id": "SPEC-COUNT-999"})
        self.write(test_path, test)
        unit = self.run_cli("status", expected=1)["changes"][0]
        self.assertFalse(unit["review_prep"]["mechanical_check"]["passed"])
        self.assertGreaterEqual(unit["review_prep"]["mechanical_check"]["error_count"], 1)

    def test_review_prep_diff_includes_intermediate_items(self):
        self.sample()
        change = self.read(self.change)
        change["targets"] = {"add": [TEST], "update": [], "delete": []}
        self.write(self.change, change)
        unit = self.run_cli("status")["changes"][0]
        self.run_cli("build")
        self.append(self.review(unit["revision"], unit["impact_basis"]))
        req = self.read(self.req)
        req["description"] = "入力の文字数を大きく表示する。"
        self.write(self.req, req)
        prep = self.run_cli("status")["changes"][0]["review_prep"]
        self.assertEqual(prep["mode"], "diff")
        self.assertEqual(prep["changed_items"], [REQ])
        self.assertTrue({SPEC, TEST} <= set(prep["affected_items"]))

    def add_second_spec(self):
        spec = self.read(self.sources / "items/SPEC-COUNT-001.yaml")
        spec["id"] = "SPEC-COUNT-002"
        spec["title"] = "文字数の計算（別経路）"
        self.write(self.sources / "items/SPEC-COUNT-002.yaml", spec)
        return spec

    def test_review_prep_diff_includes_all_paths(self):
        self.sample()
        self.add_second_spec()
        test_path = self.sources / "items/TEST-COUNT-001.yaml"
        test = self.read(test_path)
        test["upstream"].append({"relation": "verifies", "id": "SPEC-COUNT-002"})
        self.write(test_path, test)
        change = self.read(self.change)
        change["targets"] = {"add": [TEST], "update": [], "delete": []}
        self.write(self.change, change)
        unit = self.run_cli("status")["changes"][0]
        self.run_cli("build")
        self.append(self.review(unit["revision"], unit["impact_basis"]))
        req = self.read(self.req)
        req["description"] = "入力の文字数を大きく表示する。"
        self.write(self.req, req)
        prep = self.run_cli("status")["changes"][0]["review_prep"]
        self.assertEqual(prep["changed_items"], [REQ])
        self.assertTrue({SPEC, "SPEC-COUNT-002", TEST} <= set(prep["affected_items"]))

    def test_review_prep_affected_intermediate_problems_block(self):
        self.sample()
        spec2 = self.add_second_spec()
        spec2["open_questions"] = ["別経路の数え方をどうするか"]
        self.write(self.sources / "items/SPEC-COUNT-002.yaml", spec2)
        test_path = self.sources / "items/TEST-COUNT-001.yaml"
        test = self.read(test_path)
        test["upstream"].append({"relation": "verifies", "id": "SPEC-COUNT-002"})
        self.write(test_path, test)
        change = self.read(self.change)
        change["targets"] = {"add": [SPEC], "update": [], "delete": []}
        self.write(self.change, change)
        unit = self.run_cli("status")["changes"][0]
        self.assertIn(TEST, unit["impact_candidates"])
        self.run_cli("build")
        self.append(self.review(unit["revision"], unit["impact_basis"]))
        req = self.read(self.req)
        req["description"] = "入力の文字数を大きく表示する。"
        self.write(self.req, req)
        prep = self.run_cli("status")["changes"][0]["review_prep"]
        self.assertIn("SPEC-COUNT-002", prep["affected_items"])
        self.assertFalse(prep["mechanical_check"]["passed"])
        self.assertGreaterEqual(prep["mechanical_check"]["unresolved_count"], 1)

    def test_review_prep_recommendations_scope_context_and_guidance(self):
        self.sample()
        unit = self.run_cli("status")["changes"][0]
        prep = unit["review_prep"]
        self.assertTrue({REQ, SPEC, TEST} <= set(prep["scope_items"]))
        self.assertIn("必須指摘だけ", prep["previous_findings_scope"])
        self.assertIn("build", prep["generated_outputs"])
        self.assertIn("judgment", prep["warnings_note"])
        self.assertIn("機械では判定しません", prep["scope_change_note"])
        self.assertIn("review_prep", self.run_cli("help", "next", human=True))
        text = (SKILL / "references/review.md").read_text(encoding="utf-8")
        for phrase in ("scope_items", "context_items", "deleted_items", "形式の版・ID規則",
                       "全体レビューに戻った場合も、前回指摘の解消確認",
                       "大きく変わったかどうかは機械では判定せず"):
            self.assertIn(phrase, text)

    def test_review_prep_other_unit_error_and_record_format(self):
        self.sample()
        other = self.read(self.change)
        other["id"] = "other"
        other["targets"] = {"add": [], "update": [], "delete": []}
        other["records"] = [{"type": "interview", "agreed": [], "unresolved": []},
                            {"type": "question"}]
        self.write(self.specs / "changes/other.yaml", other)
        units = self.run_cli("status", expected=1)["changes"]
        unit = next(row for row in units if row["id"] == "count")
        # 他単位だけの記録形式エラーでは、当該単位の機械チェックを落とさない。
        self.assertTrue(unit["review_prep"]["mechanical_check"]["passed"])
        # 自単位の記録形式エラーは落とす。
        self.append({"type": "question"})
        unit = next(row for row in self.run_cli("status", expected=1)["changes"]
                    if row["id"] == "count")
        self.assertFalse(unit["review_prep"]["mechanical_check"]["passed"])

    def test_review_prep_no_interview_human_display(self):
        self.sample()
        change = self.read(self.change)
        change["records"] = []
        self.write(self.change, change)
        human = self.run_cli("status", human=True)
        self.assertNotIn("機械チェック", human)
        self.assertNotIn("レビュー方式", human)

    def test_review_prep_intake_judgment_blocks(self):
        copy_sample(ROOT / "examples/sample-intake/specs", self.specs)
        shutil.copytree(ROOT / "examples/sample-intake/docs", self.root / "docs")
        self.run_cli("init")
        source_map = self.specs / "intake/count.source-map.yaml"
        data = self.read(source_map)
        data["judgments"] = [{"topic": "数え方の食い違い", "kind": "conflict",
                              "reason": "原典と仕様で数え方が違う。", "entries": ["result"]}]
        self.write(source_map, data)
        unit = self.run_cli("status")["changes"][0]
        self.assertTrue(unit["intake"])
        # 判断事項が未解決の間は機械チェック合格にしない。
        self.assertFalse(unit["review_prep"]["mechanical_check"]["passed"])
        self.assertEqual(unit["review_prep"]["mechanical_check"]["unresolved_count"], 1)

    def test_review_prep_full_context_warning_only(self):
        self.sample()
        self.add_second_spec()
        test_path = self.sources / "items/TEST-COUNT-001.yaml"
        test = self.read(test_path)
        test["upstream"].append({"relation": "verifies", "id": "SPEC-COUNT-002"})
        self.write(test_path, test)
        change = self.read(self.change)
        change["targets"] = {"add": ["SPEC-COUNT-002"], "update": [], "delete": []}
        self.write(self.change, change)
        spec_path = self.sources / "items/SPEC-COUNT-001.yaml"
        spec = self.read(spec_path)
        spec["open_questions"] = ["別経路の数え方をどうするか"]
        self.write(spec_path, spec)
        prep = self.run_cli("status")["changes"][0]["review_prep"]
        self.assertEqual(prep["mode"], "full")
        self.assertEqual(prep["context_items"], [SPEC])
        self.assertTrue(set(prep["context_items"]).isdisjoint(prep["scope_items"]))
        self.assertEqual(prep["mechanical_check"]["warning_count"], 1)
        self.assertTrue(prep["mechanical_check"]["passed"])

    def test_review_prep_deleted_and_sibling_context(self):
        self.sample()
        spec2 = self.add_second_spec()
        test_path = self.sources / "items/TEST-COUNT-001.yaml"
        test = self.read(test_path)
        test["upstream"].append({"relation": "verifies", "id": "SPEC-COUNT-002"})
        self.write(test_path, test)
        change = self.read(self.change)
        change["targets"] = {"add": ["SPEC-COUNT-002"], "update": [], "delete": []}
        self.write(self.change, change)
        unit = self.run_cli("status")["changes"][0]
        self.run_cli("build")
        review = self.review(unit["revision"], unit["impact_basis"])
        review["findings"] = ["必須の指摘。"]
        self.append(review)
        # 非対象の上流を変えると、兄弟経路の項目が文脈または影響に入る。
        req = self.read(self.req)
        req["description"] = "入力の文字数を大きく表示する。"
        self.write(self.req, req)
        unit = self.run_cli("status")["changes"][0]
        prep = unit["review_prep"]
        self.assertIn("SPEC-COUNT-002", prep["affected_items"] + prep["context_items"])
        self.assertEqual(prep["previous_findings"], ["必須の指摘。"])
        # 対象項目を消すと削除項目として出て、保存済み正本への案内が出る。
        (self.sources / "items/SPEC-COUNT-002.yaml").unlink()
        unit = self.run_cli("status", expected=1)["changes"][0]
        prep = unit["review_prep"]
        self.assertIn("SPEC-COUNT-002", prep["deleted_items"])

    def test_review_prep_context_includes_scope_upstream(self):
        self.sample()
        unit = self.run_cli("status")["changes"][0]
        self.run_cli("build")
        self.append(self.review(unit["revision"], unit["impact_basis"]))
        spec = self.read(self.sources / "items/SPEC-COUNT-001.yaml")
        spec["title"] = "文字数の計算（改題）"
        self.write(self.sources / "items/SPEC-COUNT-001.yaml", spec)
        prep = self.run_cli("status")["changes"][0]["review_prep"]
        self.assertEqual(prep["mode"], "diff")
        self.assertIn(REQ, prep["context_items"])

    def test_review_prep_deleted_guidance_on_full_review(self):
        self.sample()
        unit = self.run_cli("status")["changes"][0]
        self.run_cli("build")
        review = self.review(unit["revision"], unit["impact_basis"])
        review["findings"] = ["必須の指摘。"]
        self.append(review)
        (self.sources / "items/TEST-COUNT-001.yaml").unlink()
        change = self.read(self.change)
        for group in change["targets"].values():
            if TEST in group:
                group.remove(TEST)
        change["references"] = [{"source": "依頼文", "version": "2"}]
        self.write(self.change, change)
        unit = self.run_cli("status")["changes"][0]
        prep = unit["review_prep"]
        self.assertEqual(prep["mode"], "full")
        self.assertIn(TEST, prep["deleted_items"])
        guidance = next(action for action in unit["next_actions"] if "status の review_prep" in action)
        self.assertIn("前回指摘（必須指摘1件、推奨は含まない）の解消確認も行う", guidance)
        self.assertIn(f"保存済み正本 specs/.tora/revisions/{review['revision']}.json", guidance)
        human = self.run_cli("status", human=True)
        self.assertIn("前回指摘1件の解消確認を行う", human.splitlines())
