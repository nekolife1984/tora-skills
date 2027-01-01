import json
import os
from pathlib import Path
import shutil
import subprocess
import sys
import tempfile
import unittest

from jsonschema import Draft202012Validator
import yaml


ROOT = Path(__file__).resolve().parents[1] / "skills/tora"
SCAFFOLD = Path("assets/scaffold/specs/yaml")
ITEMS = ("REQ", "SPEC", "TEST", "DEC", "POL", "SCR", "FLOW", "STATE", "IF", "DATA", "PDATA", "PERM",
         "DES", "DDES", "NFR", "JOB", "DEP", "OPS")
REGISTRIES = ("glossary", "params", "design", "errors", "external_systems", "logs", "metrics", "calendars",
              "notifications")


class GeneratorTest(unittest.TestCase):
    def setUp(self):
        temp = tempfile.TemporaryDirectory()
        self.addCleanup(temp.cleanup)
        self.root = Path(temp.name)
        for folder in ("scripts", "definitions"):
            shutil.copytree(ROOT / folder, self.root / folder)
        self.items = self.root / "definitions/items.yaml"

    def generate(self, *args, expected=0):
        result = subprocess.run(
            [sys.executable, "-B", self.root / "scripts/generate.py", *args],
            cwd=self.root, capture_output=True, text=True,
        )
        self.assertEqual(result.returncode, expected, result.stderr)
        return result

    def test_generate_and_check(self):
        self.generate("--check", expected=1)
        self.generate()
        self.generate("--check")
        for path in (SCAFFOLD / "labels.json", Path("references/core.md")):
            self.assertEqual((self.root / path).read_bytes(), (ROOT / path).read_bytes())
        for name in ITEMS + REGISTRIES:
            for path in (f"_templates/{name}.yaml", f"_schemas/{name}.schema.json"):
                self.assertEqual((self.root / SCAFFOLD / path).read_bytes(),
                                 (ROOT / SCAFFOLD / path).read_bytes())
        path = self.root / SCAFFOLD / "_templates/REQ.yaml"
        path.write_text("差分", encoding="utf-8")
        result = self.generate("--check", "--json", expected=1)
        self.assertEqual(json.loads(result.stdout)["changed"], [str(path.relative_to(self.root))])
        self.assertEqual(path.read_text(encoding="utf-8"), "差分")

    def test_generate_output_is_utf8_under_shift_jis_console(self):
        env = {**os.environ, "PYTHONIOENCODING": "shift_jis"}
        result = subprocess.run(
            [sys.executable, "-B", self.root / "scripts/generate.py", "--check"],
            cwd=self.root, capture_output=True, env=env,
        )
        self.assertEqual(result.returncode, 1, result.stderr)
        self.assertIn("差分あり", result.stdout.decode("utf-8"))
        # stderr（失敗時の日本語メッセージ）もUTF-8に固定される。
        self.items.write_text("壊れた: [", encoding="utf-8")
        result = subprocess.run(
            [sys.executable, "-B", self.root / "scripts/generate.py", "--check"],
            cwd=self.root, capture_output=True, env=env,
        )
        self.assertEqual(result.returncode, 2, result.stderr)
        self.assertIn("生成に失敗しました", result.stderr.decode("utf-8"))

    def test_renamed_item_leaves_extra_files(self):
        self.generate()
        for folder in ("_schemas", "_templates"):
            for name in (".DS_Store", "notes.txt"):
                (self.root / SCAFFOLD / folder / name).touch()
        self.generate("--check")
        original = self.items.read_text(encoding="utf-8")
        self.items.write_text(original.replace("POL", "RULE"), encoding="utf-8")
        packs = self.root / "definitions/packs.yaml"
        packs.write_text(packs.read_text().replace("POL", "RULE"))
        extras = [
            str(SCAFFOLD / "_schemas/POL.schema.json"),
            str(SCAFFOLD / "_templates/POL.yaml"),
        ]
        result = self.generate("--json")
        self.assertEqual(json.loads(result.stdout)["extra"], extras)
        for path in extras:
            self.assertTrue((self.root / path).is_file())

        result = self.generate("--check", "--json", expected=1)
        self.assertEqual(json.loads(result.stdout), {"ok": False, "changed": extras, "extra": extras})
        result = self.generate()
        for path in extras:
            self.assertIn(path, result.stdout)
            (self.root / path).unlink()
        self.generate("--check")

    def test_changed_label(self):
        self.generate()
        original = self.items.read_text(encoding="utf-8")
        self.items.write_text(original.replace("発生源", "要件の出典"), encoding="utf-8")
        result = self.generate("--check", "--json", expected=1)
        self.assertEqual(set(json.loads(result.stdout)["changed"]), {
            str(SCAFFOLD / "_templates/REQ.yaml"), str(SCAFFOLD / "_schemas/REQ.schema.json"),
            str(SCAFFOLD / "labels.json"), "references/core.md",
        })
        self.generate()
        for path in json.loads(result.stdout)["changed"]:
            self.assertIn("要件の出典", (self.root / path).read_text(encoding="utf-8"))
        self.generate("--check")

    def test_guide_reference_names_follow_definitions(self):
        original = self.items.read_text()
        self.items.write_text(original.replace("uses_errors", "error_codes")
                              .replace("uses_metrics", "metric_names").replace("uses: {label:", "relies_on: {label:"))
        self.generate()
        for path, old, new in (
            ("data.md", "uses_errors", "SPEC の `error_codes`"),
            ("combinations/data-operations.md", "uses_errors", "JOB の `error_codes`"),
            ("combinations/design-operations.md", "uses_metrics", "NFR の `metric_names`"),
            ("combinations/data-design.md", "`uses`", "DES の `upstream` で `relies_on`"),
        ):
            guide = (self.root / "references" / path).read_text()
            self.assertNotIn(old, guide)
            self.assertIn(new, guide)

    def test_invalid_pack_dependencies_and_membership(self):
        path = self.root / "definitions/packs.yaml"
        original = path.read_text()
        for before, after in [
            ("depends_on: [data]", "depends_on: []"),
            ("depends_on: [operations]", "depends_on: []"),
            ("depends_on: [operations]", "depends_on: [screen]"),
            ("depends_on: [data]", "depends_on: [unknown]"),
            ("[DES, DDES, NFR]", "[DES, DDES, NFR, REQ]"),
            ("[errors]", "[]"),
        ]:
            with self.subTest(before=before, after=after):
                path.write_text(original.replace(before, after))
                self.generate(expected=2)
                self.assertFalse((self.root / SCAFFOLD).exists())

    def test_invalid_definitions(self):
        original = self.items.read_text(encoding="utf-8")
        for before, after in [
            ("type: string", "type: unknown"),
            ("targets: [SPEC, REQ,", "targets: [SPEC, BAD,"),
            ("targets: [SCR]", "targets: [UNKNOWN]"),
            ("targets: [SPEC, DATA, IF]", "targets: [FLOW]"),
            ("registry: external_systems", "registry: missing"),
            ("records: states", "records: missing"),
            ("type: local_refs, records: columns", "type: local_refs, records: indexes"),
            ("type: local_refs, records: columns", "type: local_refs"),
            ("required_relation: entity", "required_relation: missing"),
            ("direction: upstream", "direction: downstream"),
            ("min_items: 1", "min_items: 0"),
            ("registry: params", "registry: missing"),
            ("equals: delegated", "equals: missing"),
            ("field: automation", "field: missing"),
            ("title: {label:", "status: {label:"),
            ("example: COMMON-001", "example: 001-ABC"),
            ("  REQ:", "  REQ: {}\n  REQ:"),
        ]:
            with self.subTest(after=after):
                self.items.write_text(original.replace(before, after, 1), encoding="utf-8")
                self.generate(expected=2)
                self.assertFalse((self.root / SCAFFOLD).exists())


class SchemaTest(unittest.TestCase):
    def validator(self, name):
        path = ROOT / SCAFFOLD / "_schemas" / f"{name}.schema.json"
        schema = json.loads(path.read_text(encoding="utf-8"))
        Draft202012Validator.check_schema(schema)
        return Draft202012Validator(schema)

    def sample(self, name):
        path = ROOT / SCAFFOLD / "_templates" / f"{name}.yaml"
        return yaml.safe_load(path.read_text(encoding="utf-8"))

    def test_generated_templates(self):
        for name in ITEMS + REGISTRIES:
            with self.subTest(name=name):
                self.validator(name).validate(self.sample(name))

    def test_spec_rule_verification_columns(self):
        validator = self.validator("SPEC")
        item = self.sample("SPEC")
        rule = item["rules"][0]
        self.assertEqual(rule["verification_method"], "test")
        self.assertIn("verification_note", rule)
        template = (ROOT / SCAFFOLD / "_templates/SPEC.yaml").read_text()
        self.assertIn("verification_method、verification_note は任意", template)
        rule.pop("verification_method")
        rule.pop("verification_note")
        validator.validate(item)
        for method in ("test", "inspection", "analysis", "demonstration", "unverifiable"):
            validator.validate(dict(item, rules=[dict(rule, verification_method=method)]))
        for invalid in ({"verification_method": "script"}, {"verification_note": 1}, {"text": ""}):
            self.assertFalse(validator.is_valid(dict(item, rules=[{**rule, **invalid}])))
        for kind in ("REQ", "SPEC", "NFR"):
            self.assertFalse(self.validator(kind).is_valid(dict(self.sample(kind), verification_method="unverifiable")))

    def test_index_columns(self):
        validator = self.validator("PDATA")
        item = self.sample("PDATA")
        index = {"name": "by_book", "columns": ["book_id", "receipt"], "unique": True}
        validator.validate(dict(item, indexes=[index]))
        for columns in ([], "book_id", [1], [""]):
            self.assertFalse(validator.is_valid(dict(item, indexes=[dict(index, columns=columns)])))
        template = (ROOT / SCAFFOLD / "_templates/PDATA.yaml").read_text()
        self.assertIn("#   - " + item["columns"][0]["name"], template)
        self.assertIn("`columns[].name`", (ROOT / "references/data.md").read_text())

    def test_item_structure_and_direction(self):
        labels = json.loads((ROOT / SCAFFOLD / "labels.json").read_text(encoding="utf-8"))
        for name in ITEMS:
            validator = self.validator(name)
            item = self.sample(name)
            fields = labels["items"][name]["fields"]
            self.assertEqual(fields["upstream"]["direction"], "upstream")
            self.assertEqual(fields.keys(), validator.schema["properties"].keys())
            for key in ("type", "domain", "status", "approved_by", "approved_at", "approved_hash",
                        "approval", "target", "downstream", "links"):
                with self.subTest(name=name, key=key):
                    self.assertNotIn(key, fields)
                    self.assertNotIn(key, item)
                    self.assertFalse(validator.is_valid({**item, key: "余分な欄"}))
            for ident in (f"{name}-0001", f"{name}-lower-001", "OTHER-COMMON-001"):
                self.assertFalse(validator.is_valid(dict(item, id=ident)))
            self.assertFalse(validator.is_valid(dict(item, upstream=[{"id": "REQ-A-001"}])))

    def test_test_item(self):
        validator = self.validator("TEST")
        item = yaml.safe_load("""
id: TEST-SALES-012
title: 送料の計算
description: 無料になる境界を調べる。
rationale: 境界値の誤りを防ぐ。
upstream:
  - {relation: verifies, id: SPEC-SALES-001}
kind: acceptance
automation: automated
code_ref: tests/test_shipping.py
steps:
  - {action: 合計を3000円にする, expected: 送料は0円}
""")
        validator.validate(item)
        for key in ("title", "code_ref", "upstream", "steps"):
            self.assertFalse(validator.is_valid({k: v for k, v in item.items() if k != key}))
        for link in (
            {"relation": "verifies", "id": "DEC-SALES-001"},
            {"relation": "satisfies", "id": "REQ-SALES-001"},
            {"relation": "verifies", "id": "SPEC-SALES-001", "downstream": []},
        ):
            self.assertFalse(validator.is_valid(dict(item, upstream=[link])))
        self.assertFalse(validator.is_valid(dict(item, upstream=[])))
        self.assertFalse(validator.is_valid(dict(item, steps=[{"action": "入力"}])))

    def test_decision_and_unresolved_questions(self):
        validator = self.validator("DEC")
        item = dict(self.sample("DEC"), basis="delegated", open_questions=["期限はいつか"])
        self.assertFalse(validator.is_valid(item))
        item["delegation"] = "表示順の選択"
        validator.validate(item)
        item["alternatives"] = [{"option": "名前順"}]
        self.assertFalse(validator.is_valid(item))
        item["alternatives"][0]["rejected_reason"] = "直近の記録を優先するため"
        validator.validate(item)

    def test_registries(self):
        glossary = self.validator("glossary")
        glossary.validate({"terms": [{"term": "注文", "definition": "購入の申し込み"}]})
        self.assertFalse(glossary.is_valid({"terms": [{"term": "注文"}]}))
        params = self.validator("params")
        params.validate({"parameters": [{"name": "上限", "value": 5}]})
        self.assertFalse(params.is_valid({"parameters": [{"name": "上限"}]}))
