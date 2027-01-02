import json
import re
import shutil
import subprocess
import sys

from test_render import NODE_SCRIPT
from test_workflow import ProjectTest, ROOT, SKILL, SPEC, copy_sample


SAMPLE = ROOT / "examples/sample-packs/specs"
BOOK = SAMPLE / "yaml/items"
CORE = {"REQ", "SPEC", "TEST", "DEC", "POL", "glossary", "params"}
DEPENDENCIES = {
    "screen": {"screen", "data", "operations"},
    "data": {"data", "operations"},
    "design": {"design"},
    "operations": {"operations"},
}


class PackTest(ProjectTest):
    def copy_sample(self, *names):
        for name in names:
            folder = "items" if "-" in name else ""
            path = f"{name}.yaml"
            shutil.copyfile(SAMPLE / "yaml" / folder / path, self.sources / folder / path)
            if name.startswith("SCR-") and (image := self.read(BOOK / path).get("screen_image")):
                target = self.sources / "assets" / image
                target.parent.mkdir(parents=True, exist_ok=True)
                shutil.copyfile(SAMPLE / "yaml/assets" / image, target)

    def load_sample(self):
        copy_sample(SAMPLE, self.specs)
        self.run_cli("init")

    def run_routes(self, html, routes):
        # HTMLのJSを実際に実行して描画結果を確かめる（文字列の
        # 存在確認だけでは図が描けているか分からない）。
        node = shutil.which("node")
        if not node:
            self.skipTest("node が無いためJSスモークテストを省略")
        html_path = self.root / "page.html"
        html_path.write_text(html, encoding="utf-8")
        routes_path = self.root / "routes.json"
        routes_path.write_text(json.dumps(routes), encoding="utf-8")
        script_path = self.root / "routes.js"
        script_path.write_text(NODE_SCRIPT, encoding="utf-8")
        result = subprocess.run(
            [node, str(script_path), str(html_path), str(routes_path)],
            capture_output=True, text=True)
        self.assertEqual(result.returncode, 0, result.stderr)
        return json.loads(result.stdout)

    def assert_guides(self, enabled):
        guides = {f"references/{name}.md" for name in ("core", *DEPENDENCIES)}
        expected = {f"references/{name}.md" for name in enabled}
        for command in ("status", "next"):
            self.assertEqual(guides.intersection(self.run_cli(command)["references"]), expected)

    def test_core_defaults_and_build(self):
        self.sample()
        self.assertEqual(self.run_cli("pack", "list")["packs"], ["core"])
        self.assertEqual({p.name for p in (self.sources / "_templates").iterdir()},
                         {f"{kind}.yaml" for kind in CORE})
        self.assertEqual({p.name for p in (self.sources / "_schemas").iterdir()},
                         {f"{kind}.schema.json" for kind in CORE})
        self.assertEqual({p.stem for p in self.sources.glob("*.yaml")}, {"glossary", "params"})
        self.assert_guides({"core"})
        self.run_cli("validate")
        self.run_cli("build")
        for path in ("spec.md", "spec.html"):
            content = (self.specs / path).read_text()
            self.assertIn(SPEC, content)
            self.assertIn("トレーサビリティ", content)
        # 核だけでは図の対象項目が無い。目次に図は無く、HTMLの
        # 項目データにも画面・データ等の種別は入らない。
        self.assertNotIn("```mermaid", (self.specs / "spec.md").read_text())
        html = (self.specs / "spec.html").read_text()
        for marker in ('"SCR-', '"DATA-', '"JOB-'):
            self.assertNotIn(marker, html)
        # JSを実行しても核だけでは画面遷移図のSVGは出ない。
        pages = self.run_routes(html, ["", SPEC, "_matrix", "_screens"])
        self.assertIn(SPEC, pages[""]["main"])
        self.assertIn("トレーサビリティ", pages["_matrix"]["main"])
        self.assertNotIn("<svg", pages["_screens"]["main"])
        self.assertIn("画面はありません", pages["_screens"]["main"])
        self.assertIn("画面サンプルの提案", (SKILL / "references/screen.md").read_text())
        self.assertNotIn("画面サンプルの提案", (SKILL / "references/core.md").read_text())

    def test_pack_list_before_init(self):
        result = self.run_cli("pack", "list")
        self.assertFalse(result["initialized"])
        self.assertEqual(result["packs"], [])
        self.assertIn("init", result["message"])
        human = self.run_cli("pack", "list", human=True)
        self.assertIn("core　核　未初期化（init後は常に有効）", human)
        self.assertIn("常に有効", result["available"]["core"]["description"])
        self.assertIn("pack enable", human)
        self.assertNotIn("　有効　", human)
        self.assertNotIn("未有効", human)
        self.assertFalse(self.specs.exists())
        self.assertIn("init", self.run_cli("pack", "enable", "screen", expected=2)["message"])
        self.run_cli("init")
        initialized = self.run_cli("pack", "list")
        self.assertTrue(initialized["initialized"])
        self.assertEqual(initialized["available"], result["available"])

    def test_pack_list_descriptions(self):
        self.run_cli("init")
        available = self.run_cli("pack", "list")["available"]
        self.assertEqual(set(available), {"core", "screen", "data", "design", "operations"})
        for pack in available.values():
            self.assertTrue(pack["description"])
            self.assertEqual(set(pack["item_labels"]), set(pack["items"]))
            self.assertEqual(set(pack["registry_labels"]), set(pack["registries"]))
        self.assertEqual(available["core"]["item_labels"]["REQ"], "要件")
        self.assertEqual(available["screen"]["registry_labels"]["design"], "デザイン登録簿")
        self.assertIn("画面・フロー・状態遷移", available["screen"]["description"])
        self.assertEqual(available["screen"]["depends_on"], ["data"])
        self.assertEqual(available["screen"]["items"], ["SCR", "FLOW", "STATE"])
        self.assertEqual(available["screen"]["registries"], ["design"])
        human = self.run_cli("pack", "list", human=True)
        for term in ("core　核　有効", "要件（REQ）", "用語集（glossary）",
                     "画面・フロー・状態遷移とデザイン登録簿を書ける",
                     "screen　画面　未有効　依存先 data", "デザイン登録簿（design）",
                     "design　設計　未有効　依存先 なし", "登録簿 なし"):
            self.assertIn(term, human)

    def test_pack_list_with_dependencies(self):
        self.run_cli("init", "--packs", "design")
        available = self.run_cli("pack", "list")["available"]
        human = self.run_cli("pack", "list", human=True)
        for name, pack in available.items():
            with self.subTest(pack=name):
                section = human.split(f"{name}　{pack['label']}　", 1)[1]
                lines = re.split(r"\n(?=[^　])", section, maxsplit=1)[0].splitlines()[1:]
                self.assertEqual(len(lines), 6 if pack["depends_on"] else 3)
                if not pack["depends_on"]:
                    continue
                names = [key for key in available if key in DEPENDENCIES[name]]
                labels = "、".join(available[key]["label"] for key in names)
                self.assertEqual(lines[3], f"　依存込みで書けるもの（{labels}）")
                for line, group, label_key, heading in (
                        (lines[4], "items", "item_labels", "項目"),
                        (lines[5], "registries", "registry_labels", "登録簿")):
                    expected = [f"{available[key][label_key][kind]}（{kind}）"
                                for key in names for kind in available[key][group]]
                    self.assertEqual(line, f"　{heading} {'、'.join(expected)}")

    def test_description_change_keeps_existing_project_valid(self):
        self.run_cli("init", "--packs", "design")
        config = self.specs / "tora.yaml"
        original = config.read_bytes()
        skill = self.root / "updated"
        shutil.copytree(SKILL, skill)
        packs = skill / "definitions/packs.yaml"
        description = self.read(packs)["packs"]["design"]["description"]
        updated = "設計・詳細設計・非機能要件を記録できます。"
        packs.write_text(packs.read_text().replace(description, updated))

        cli = skill / "scripts/tora.py"
        self.run_cli("status", cli=cli)
        self.assertEqual(config.read_bytes(), original)
        available = self.run_cli("pack", "list", cli=cli)["available"]
        self.assertEqual(available["design"]["description"], updated)

    def test_enable_with_dependencies(self):
        for name, deps in DEPENDENCIES.items():
            with self.subTest(pack=name):
                self.run_cli("init")
                self.copy_sample("REQ-BOOK-001", "POL-BOOK-001", "glossary", "params")
                sources = [*self.sources.glob("*.yaml"), *self.sources.glob("items/**/*.yaml")]
                before = {path: path.read_bytes() for path in sources}
                result = self.run_cli("pack", "enable", name)
                for path, content in before.items():
                    self.assertEqual(path.read_bytes(), content)
                enabled = {"core", *deps}
                self.assertEqual(set(result["packs"]), enabled)
                self.assertEqual(self.run_cli("pack", "list")["packs"], result["packs"])
                self.assert_guides(enabled)
                kinds = {kind for pack in enabled for group in ("items", "registries")
                         for kind in result["available"][pack][group]}
                self.assertEqual({p.name for p in (self.sources / "_templates").iterdir()},
                                 {f"{kind}.yaml" for kind in kinds})
                self.assertEqual({p.name for p in (self.sources / "_schemas").iterdir()},
                                 {f"{kind}.schema.json" for kind in kinds})
                # 各パックの単独利用に必要な参照だけで項目を作る。
                ident = {"screen": "SCR-BOOK-002", "data": "DATA-BOOK-002",
                         "design": "NFR-BOOK-001", "operations": "JOB-BOOK-001"}[name]
                item = self.read(BOOK / f"{ident}.yaml")
                if name == "screen":
                    item["actions"] = []
                    image = self.sources / "assets" / item["screen_image"]
                    image.parent.mkdir(parents=True, exist_ok=True)
                    shutil.copyfile(SAMPLE / "yaml/assets" / item["screen_image"], image)
                if name == "design":
                    item.pop("uses_metrics")
                if name == "operations":
                    self.copy_sample("DEC-BOOK-001", "calendars", "notifications", "logs")
                self.write(self.sources / "items" / f"{ident}.yaml", item)
                self.run_cli("validate")
                self.run_cli("build")
                for path in ("spec.md", "spec.html"):
                    self.assertIn(f"{item['title']}（{ident}）", (self.specs / path).read_text())
                shutil.rmtree(self.specs)

    def test_templates_follow_enabled_packs(self):
        self.run_cli("init")
        templates = self.sources / "_templates"
        spec = templates / "SPEC.yaml"
        self.assertNotIn("uses_errors", spec.read_text())
        self.run_cli("pack", "enable", "data")
        self.assertIn("uses_errors", spec.read_text())
        self.assertIn("uses_errors", (templates / "JOB.yaml").read_text())
        self.run_cli("pack", "enable", "design")
        self.assertIn("uses_metrics", (templates / "NFR.yaml").read_text())

    def test_standalone_pack_guides(self):
        for pack, hidden in (("design", ("uses_metrics", "指標登録簿", "→ IF", "・DATA", "PDATA")),
                             ("operations", ("uses_errors", "エラー登録簿", "・DES", "DDES"))):
            with self.subTest(pack=pack):
                guide = (SKILL / "references" / f"{pack}.md").read_text()
                for text in hidden:
                    self.assertNotIn(text, guide)
        data = (SKILL / "references/data.md").read_text()
        self.assertIn("SPEC の `uses_errors`", data)
        self.assertIn("外部システム登録簿", data)

    def test_combined_pack_guides(self):
        self.run_cli("init", "--packs", "design")
        for command in ("status", "next"):
            paths = self.run_cli(command)["references"]
            self.assertFalse(any("combinations/" in path for path in paths))
        self.run_cli("pack", "enable", "operations")
        for command in ("status", "next"):
            paths = self.run_cli(command)["references"]
            guide = "\n".join((SKILL / path).read_text() for path in paths)
            self.assertIn("NFR の `uses_metrics` には指標登録簿の `name`", guide)
            self.assertIn("DEP の `upstream` で `based_on` を使い、DES・DDES", guide)
            for hidden in ("uses_errors", "PDATA", "→ IF", "・DATA", "SCR"):
                self.assertNotIn(hidden, guide)
        self.run_cli("pack", "enable", "screen")
        paths = self.run_cli("next")["references"]
        guide = "\n".join((SKILL / path).read_text() for path in paths)
        self.assertIn("JOB の `uses_errors` にはエラー登録簿の `code`", guide)
        self.assertIn("DDES の `upstream` で `uses` を使い、PDATA・DATA・IF", guide)
        self.assertIn("SCR の `upstream` で `based_on` を使い、NFR", guide)

    def test_initial_state_warning_follows_definition(self):
        skill = self.root / "skill"
        shutil.copytree(SKILL, skill)
        definitions = skill / "definitions/items.yaml"
        rule = self.read(definitions)["validation"]["rules"]["rule:initial-state"]
        message = "開始する状態を選んでください。"
        definitions.write_text(definitions.read_text().replace(rule["message"], message))
        rule["message"] = message
        subprocess.run([sys.executable, "-B", skill / "scripts/generate.py"], check=True, capture_output=True)
        guide = (skill / "references/screen.md").read_text()
        self.assertIn(rule["message"], guide)
        self.assertNotIn("初期状態がありません", guide)
        proposal = guide.split("## 画面サンプルの提案")[1].split("##")[0]
        self.assertNotIn("DEC", proposal)
        self.assertIn("DECに残すのは", (skill / "references/authoring.md").read_text())
        self.assertIn("サンプルだけに残った決定がないか", proposal)
        self.assertIn("サンプルには実データを使わず", proposal)
        self.assertIn("依頼者に見せる前と保存する前に伏せます", proposal)
        self.assertIn('source: "画面サンプル poc/<日付>-<名前>/"', proposal)
        self.assertIn("材料として残し、正本にはしない", proposal)
        cli = skill / "scripts/tora.py"
        self.run_cli("init", "--packs", "screen", cli=cli)
        self.copy_sample("DATA-BOOK-001", "DATA-BOOK-002", "STATE-BOOK-001", "REQ-BOOK-001",
                         "POL-BOOK-001", "glossary", "params")
        path = self.sources / "items/STATE-BOOK-001.yaml"
        item = self.read(path)
        self.assertEqual(self.run_cli("validate", cli=cli)["warnings"], [])
        item["states"][0]["initial"] = False
        self.write(path, item)
        self.assertEqual(self.run_cli("validate", cli=cli)["warnings"], [{**rule, "target": item["id"]}])

    def test_init_multiple_packs_and_reject_disable(self):
        result = self.run_cli("init", "--packs", "screen,design")
        self.assertEqual(set(result["packs"]), {"core", *DEPENDENCIES})
        self.copy_sample("REQ-BOOK-001", "POL-BOOK-001", "glossary", "params",
                         "SCR-BOOK-001", "SCR-BOOK-002", "SPEC-BOOK-001", "design", "errors",
                         "DATA-BOOK-001", "DATA-BOOK-002")
        before = self.run_cli("validate")
        for name in ("screen", "data"):
            error = self.run_cli("pack", "disable", name, expected=2)
            self.assertIn("追加のみ", error["message"])
        self.assertEqual(self.run_cli("validate"), before)

    def test_optional_reference_does_not_enable_pack(self):
        self.run_cli("init", "--packs", "design")
        template = self.sources / "_templates/NFR.yaml"
        self.assertNotIn("uses_metrics", template.read_text())
        self.copy_sample("REQ-BOOK-001", "POL-BOOK-001", "glossary", "params", "NFR-BOOK-001", "metrics")
        result = self.run_cli("validate", expected=1)
        self.assertEqual(self.run_cli("status", expected=1)["packs"], ["core", "design"])
        error = next(e for e in result["errors"] if e["target"] == "NFR-BOOK-001")
        self.assertEqual(error["category"], "pack")
        self.assertIn("pack enable operations", error["message"])
        self.run_cli("pack", "enable", "operations")
        self.assertIn("uses_metrics", template.read_text())
        self.run_cli("validate")

    def test_disabled_items_and_registries(self):
        self.run_cli("init")
        self.copy_sample("SCR-BOOK-001", "design", "DATA-BOOK-001", "errors",
                         "DES-BOOK-001", "JOB-BOOK-001", "logs")
        errors = self.run_cli("validate", expected=1)["errors"]
        self.assertEqual({e["target"] for e in errors},
                         {"SCR-BOOK-001", "design", "DATA-BOOK-001", "errors",
                          "DES-BOOK-001", "JOB-BOOK-001", "logs"})
        for error in errors:
            self.assertEqual(error["category"], "pack")
            self.assertIn("pack enable", error["message"])
            self.assertIn("再検証", error["message"])

    def test_missing_and_disabled_references_block_request(self):
        self.sample()
        path = self.sources / "items" / f"{SPEC}.yaml"
        item = self.read(path)
        item["upstream"].append({"relation": "based_on", "id": "DATA-BOOK-002"})
        item["uses_errors"] = ["DUPLICATE"]
        self.write(path, item)
        change = self.read(self.change)
        change["targets"]["add"].extend(["DATA-BOOK-002", "errors:DUPLICATE"])
        self.write(self.change, change)
        missing = self.run_cli("validate", expected=1)
        self.assertEqual([e["category"] for e in missing["errors"] if e["target"] == SPEC],
                         ["reference", "reference"])
        self.copy_sample("errors")
        data = self.read(BOOK / "DATA-BOOK-002.yaml")
        data["upstream"][0]["id"] = self.req.stem
        self.write(self.sources / "items/DATA-BOOK-002.yaml", data)
        before = self.change.read_bytes()
        blocked = self.run_cli("request", "count", expected=1)
        self.assertEqual(blocked["packs"], ["core"])
        self.assertIsNone(blocked["revision"])
        self.assertEqual(before, self.change.read_bytes())
        refs = [e for e in blocked["errors"] if e["target"] == SPEC]
        self.assertEqual(len(refs), 2)
        for error in refs:
            self.assertEqual(error["category"], "pack")
            self.assertIn("pack enable data", error["message"])
        self.run_cli("pack", "enable", "data")
        self.assertEqual(self.run_cli("validate")["phase"], "レビュー")
        record = self.request()["record"]
        self.assertEqual(self.approve(record)["phase"], "実装")

    def test_unrelated_pack_keeps_approval(self):
        self.sample()
        approved = self.approve(self.request()["record"])
        before = self.change.read_bytes()
        self.run_cli("pack", "enable", "screen")
        after = self.run_cli("status")
        self.assertEqual(after["revision"], approved["revision"])
        self.assertEqual(after["phase"], "実装")
        self.assertTrue(after["changes"][0]["can_implement"])
        self.assertEqual(before, self.change.read_bytes())

    def test_disabled_registry_reference_blocks_approval(self):
        self.sample()
        record = self.request()["record"]
        path = self.sources / "items" / f"{SPEC}.yaml"
        self.write(path, {**self.read(path), "uses_errors": ["DUPLICATE"]})
        self.copy_sample("errors")
        before = self.change.read_bytes()
        blocked = self.approve(record, expected=1)
        self.assertTrue(any(e["target"] == SPEC and e["category"] == "pack" for e in blocked["errors"]))
        self.assertEqual(before, self.change.read_bytes())

    def test_layers_and_structured_relations(self):
        self.load_sample()
        job = self.read(BOOK / "JOB-BOOK-001.yaml")
        job["id"] = "JOB-BOOK-002"
        job["dependencies"] = [{"job": "JOB-BOOK-001", "condition": "送信完了"}]
        self.write(self.sources / "items/JOB-BOOK-002.yaml", job)
        self.run_cli("validate")
        self.run_cli("build")
        jobs = (self.specs / "markdown/_project/jobs.md").read_text()
        self.assertIn("ジョブ依存図", jobs)
        self.assertIn("送信完了", jobs)
        self.assertIn("読み方　", jobs)
        for source, target, label in (
            ("SCR-BOOK-001", "SCR-BOOK-002", "遷移先"),
            ("DATA-BOOK-001", "DATA-BOOK-002", "相手"),
            ("JOB-BOOK-002", "JOB-BOOK-001", "先行ジョブ"),
            ("PERM-BOOK-001", "DATA-BOOK-001", "対象"),
            ("STATE-BOOK-001", "DATA-BOOK-001", "対象エンティティ"),
            ("FLOW-BOOK-001", "SCR-BOOK-001", "画面"),
            ("FLOW-BOOK-001", "SPEC-BOOK-001", "仕様"),
            ("IF-BOOK-001", "external_systems:配信サービス", "外部システム"),
        ):
            with self.subTest(source=source, target=target):
                context = self.run_cli("context", source)
                self.assertIn({"source": source, "target": target, "label": label}, context["relations"])
                paths = self.run_cli("impact", target)["downstream"]
                self.assertIn([target, source], [row["path"] for row in paths])
        path = self.sources / "items/SPEC-BOOK-001.yaml"
        item = self.read(path)
        item["upstream"].append({"relation": "based_on", "id": "FLOW-BOOK-001"})
        self.write(path, item)
        errors = self.run_cli("validate", expected=1)["errors"]
        self.assertTrue(any(e["category"] == "structure" and e["target"] == item["id"] for e in errors))

    def test_internal_references(self):
        self.load_sample()
        for kind, field, columns in (("STATE", "transitions", ("from", "to")),
                                     ("FLOW", "steps", ("next",)), ("FLOW", "branches", ("from", "to")),
                                     ("PERM", "matrix", ("role",))):
            path = self.sources / "items" / f"{kind}-BOOK-001.yaml"
            item = self.read(path)
            for column in columns:
                item[field][0][column] = f"unknown-{column}"
            self.write(path, item)
        errors = self.run_cli("validate", expected=1)["errors"]
        self.assertEqual(len(errors), 6)
        for column in ("from", "to", "next", "role"):
            self.assertTrue(any(e["category"] == "reference" and f"unknown-{column}" in e["message"]
                                for e in errors))

    def test_empty_index_columns(self):
        self.load_sample()
        path = self.sources / "items/PDATA-BOOK-001.yaml"
        item = self.read(path)
        item["indexes"][0]["columns"] = []
        self.write(path, item)
        errors = self.run_cli("validate", expected=1)["errors"]
        self.assertTrue(any(e["target"] == item["id"] and e["category"] == "structure"
                            and "indexes.0.columns" in e["message"] for e in errors))

    def test_renamed_column_breaks_composite_index(self):
        self.load_sample()
        path = self.sources / "items/PDATA-BOOK-001.yaml"
        item = self.read(path)
        item["indexes"][0]["columns"] = ["receipt", "book_id"]
        self.write(path, item)
        self.run_cli("validate")
        self.run_cli("build")
        md = (self.specs / "markdown/items/PDATA-BOOK-001.md").read_text()
        self.assertIn("対象列", md)
        self.assertIn("receipt、book_id", md)
        page = self.run_routes(
            (self.specs / "spec.html").read_text(),
            ["PDATA-BOOK-001"])["PDATA-BOOK-001"]["main"]
        self.assertIn("receipt、book_id", page)
        item["columns"][1]["name"] = "new_book_id"
        self.write(path, item)
        errors = self.run_cli("validate", expected=1)["errors"]
        self.assertEqual(len(errors), 1)
        self.assertEqual(errors[0]["target"], item["id"])
        self.assertEqual(errors[0]["category"], "reference")
        self.assertIn("book_id", errors[0]["message"])

    def test_if_output_required_guidance(self):
        self.load_sample()
        path = self.sources / "items/IF-BOOK-001.yaml"
        item = self.read(path)
        item["outputs"][0]["required"] = True
        self.write(path, item)
        message = self.run_cli("validate", expected=1)["errors"][0]["message"]
        for text in ("outputs.0", "required", "削除", "name", "type"):
            self.assertIn(text, message)
        self.assertIn("required は省いて", (self.sources / "_templates/IF.yaml").read_text())
        self.assertIn("required は省いて", (SKILL / "references/data.md").read_text())

    def test_sample_packs_build_diagrams(self):
        self.load_sample()
        self.run_cli("validate")
        self.run_cli("build")
        md = (self.specs / "spec.md").read_text()
        html = (self.specs / "spec.html").read_text()
        for path in BOOK.glob("*.yaml"):
            item = self.read(path)
            self.assertIn(f"{item['title']}（{item['id']}）", md)
        routes = {"画面遷移図": ("_project/screens", "_screens", "戻る"),
                  "状態遷移図": ("items/STATE-BOOK-001", "STATE-BOOK-001",
                                 "受け渡し"),
                  "フロー図": ("items/FLOW-BOOK-001", "FLOW-BOOK-001",
                               "受付成功"),
                  "繋がり図": ("_project/graph", "_graph", "遷移先"),
                  "構成図": ("items/DES-BOOK-001", "DES-BOOK-001",
                             "Python"),
                  "データ関係図": ("_project/data", "_data", "多対一"),
                  "連携構成図": ("_project/registry-systems",
                                 "_registry/systems", "送信先")}
        pages = self.run_routes(
            html, ["", *[route for _, route, _ in routes.values()]])
        # ホームでも全項目が題名（ID）で出る。
        for path in BOOK.glob("*.yaml"):
            item = self.read(path)
            self.assertIn(f"{item['title']}（{item['id']}）",
                          pages[""]["main"])
        for title, (path, route, label) in routes.items():
            with self.subTest(title=title):
                page = (self.specs / f"markdown/{path}.md").read_text()
                self.assertIn(title, page)
                diagram = page.split("```mermaid\n")[1].split("```")[0]
                self.assertIn("読み方　", page)
                self.assertIn("-->", diagram)
                self.assertIn(label, diagram)
                # HTMLはJSを実行して、図のSVGとラベルが実際に
                # 描かれることを確かめる。
                main = pages[route]["main"] + pages[route]["graph"]
                self.assertIn(title, main)
                self.assertIn("<svg", main)
                self.assertIn("<path", main)
                self.assertIn(label, main)
        screen = (self.specs / "markdown/items/SCR-BOOK-001.md").read_text()
        self.assertIn("ページ内目次", screen)
        matrix = (self.specs / "markdown/_project/matrix.md").read_text()
        self.assertIn("| 接続あり・承認未確認 |", matrix)
        self.assertNotIn("| 承認済みあり |", matrix)
