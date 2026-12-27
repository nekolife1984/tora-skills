"""導入先の版、YAML正本、関係グラフを扱う。"""

from collections import deque
from hashlib import sha256
import json
from pathlib import Path, PureWindowsPath
import re

from jsonschema import Draft202012Validator
import yaml

from .definitions import (INITIAL_STATE, DefinitionLoader, available_kinds, enabled_packs,
                          load_definitions, versioned_definitions)
from .generate import SCAFFOLD, SCHEMAS, TEMPLATES, fields_schema, guidance_fields, template
from .images import read_image
from .revision import digest


SKILL = Path(__file__).resolve().parents[2]
CLI_VERSION = "3.1.0"
FORMAT_VERSION = 4
CONFIG = Path("specs/tora.yaml")
SOURCE = Path("specs/yaml")
CHANGES = Path("specs/changes")
CONTROL = re.compile(r"[\x00-\x08\x0b-\x1f\x7f-\x9f]")


def validate_operation_settings(config):
    limit = config.setdefault("review_limit", 2)
    if type(limit) is not int or limit < 0:
        raise ValueError("specs/tora.yaml の review_limit は 0 以上の整数で指定してください。")
    paths = config.setdefault("intake_exclude", [])
    if not isinstance(paths, list):
        raise ValueError("specs/tora.yaml の intake_exclude は相対パスの一覧で指定してください。")
    seen = set()
    for index, name in enumerate(paths):
        field = f"specs/tora.yaml の intake_exclude[{index}]"
        if (not isinstance(name, str) or not name.strip() or Path(name) == Path(".")
                or Path(name).is_absolute() or PureWindowsPath(name).drive or ".." in Path(name).parts
                or any(char in name for char in "\\*?[]\0")):
            raise ValueError(f"{field} はプロジェクトルートからの相対パスで指定してください。"
                             "ルート自体、..、バックスラッシュ、ワイルドカードは使えません。")
        if Path(name) in seen:
            raise ValueError(f"{field} のパスが重複しています（{name}）。")
        seen.add(Path(name))


class ProjectLoader(DefinitionLoader):
    # 期限などの日付もJSONで扱える文字列として読む。
    yaml_implicit_resolvers = {
        key: [entry for entry in entries if entry[0] != "tag:yaml.org,2002:timestamp"]
        for key, entries in DefinitionLoader.yaml_implicit_resolvers.items()
    }


def check_text(value, location=""):
    """YAMLのエスケープを解釈した後の値とキーを検査する。"""
    if isinstance(value, str):
        if match := CONTROL.search(value):
            code = ord(match.group())
            raise ValueError(
                f"{location} に制御文字 U+{code:04X} が含まれています。改行とタブ以外の制御文字は使えません。"
                rf"文字として書くには YAML の単引用符で '\u{code:04X}' と書くか、"
                rf"二重引用符で '\\u{code:04X}' と書いてください。")
    elif isinstance(value, dict):
        for key, item in value.items():
            check_text(key, f"{location} のキー")
            check_text(item, f"{location}.{key}" if location else str(key))
    elif isinstance(value, list):
        for index, item in enumerate(value):
            check_text(item, f"{location}.{index}")


def read_yaml(path):
    try:
        data = yaml.load(path.read_text(encoding="utf-8"), Loader=ProjectLoader)
    except yaml.reader.ReaderError as error:
        check_text(chr(error.character), f"位置 {error.position}")
        raise
    json.dumps(data, allow_nan=False)
    check_text(data, "正本")
    return data


def field_error(error):
    if error.validator != "additionalProperties" or error.validator_value is not False:
        return error.message
    properties = error.schema["properties"]
    extra = sorted(str(key) for key in error.instance if key not in properties)
    return (f"未定義の欄（{'、'.join(extra)}）を削除してください。"
            f"指定できる欄は {'、'.join(properties)} です。")


def migration(message):
    return ValueError(f"{message}。記録された版に対応するスキルに戻してから再実行してください。")


def references(fields, item):
    """正本と保存済みリビジョンの両方から依存先を取り出す。"""
    for key, field in fields.items():
        kind = field["type"]
        label = field.get("label", key)
        if kind == "links":
            for link in item.get(key, []):
                relation = field["relations"][link["relation"]]
                yield link["id"], relation.get("label", label) if isinstance(relation, dict) else label
        elif kind == "references":
            for value in item.get(key, []):
                yield f"{field['registry']}:{value}", label
        elif kind == "records":
            for row in item.get(key, []):
                for column, spec in field["columns"].items():
                    if column not in row:
                        continue
                    if spec["type"] == "item_ref":
                        yield row[column], spec.get("label", column)
                    elif spec["type"] == "registry_ref":
                        yield f"{spec['registry']}:{row[column]}", spec.get("label", column)


class Project:
    def __init__(self, root):
        self.root = root
        self.definitions = load_definitions(SKILL / "definitions")
        self.packs = self.definitions["packs"]
        self.pack_of = {kind: name for name, pack in self.packs.items()
                        for group in ("items", "registries") for kind in pack[group]}
        self.unavailable = {}
        self.versions = {
            "format_version": FORMAT_VERSION,
            "definitions_version": digest(versioned_definitions(self.definitions)),
            "cli_version": CLI_VERSION,
        }
        self.errors = []
        self.warnings = []
        self.nodes = {}
        self.images = {}
        self.image_hashes = {}
        self.kinds = {}
        self.registries = {}
        self.edges = []
        self.changes = {}
        self.change_paths = {}
        self.source_maps = {}
        self.intake_issues = {}

    def fields(self, kind):
        return (self.definitions["items"].get(kind)
                or self.definitions["registries"][kind])["fields"]

    def configure(self, init=False, review_policy=None, enable=(), purpose=None, title=None, domains=None):
        path = self.root / CONFIG
        if not path.exists():
            if not init:
                raise ValueError("specs/tora.yaml がありません。プロジェクトのルートで init を実行してください。")
            self.config = {**self.versions, "review_policy": review_policy or "public", "packs": ["core"]}
        else:
            self.config = read_yaml(path)
            if not isinstance(self.config, dict):
                raise ValueError("specs/tora.yaml の構造が不正です。")
            for key, value in self.versions.items():
                if key == "cli_version":
                    recorded = self.config.get(key)
                    # 同じメジャー版の記録は互換とし、init で現在の版へ更新する。
                    # 形式や定義の不一致は format_version と definitions_version で止める。
                    if not (isinstance(recorded, str)
                            and re.fullmatch(rf"{re.escape(CLI_VERSION.split('.')[0])}\.\d+\.\d+", recorded)):
                        raise migration(f"{key} が一致しません（記録値 {recorded}、対応値 {value}）")
                    continue
                if self.config.get(key) != value or type(self.config[key]) is not type(value):
                    raise migration(f"{key} が一致しません（記録値 {self.config.get(key)}、対応値 {value}）")
        if review_policy:
            self.config["review_policy"] = review_policy
        if not isinstance(self.config.get("purpose", ""), str):
            raise ValueError("specs/tora.yaml の purpose は文字列で指定してください。")
        if purpose is not None:
            check_text(purpose, "specs/tora.yaml の purpose")
            self.config["purpose"] = purpose
        if value := self.config.pop("purpose", "").strip():
            self.config["purpose"] = value
        if not isinstance(self.config.get("title", ""), str):
            raise ValueError("specs/tora.yaml の title は文字列で指定してください。")
        if title is not None:
            check_text(title, "specs/tora.yaml の title")
            self.config["title"] = title
        if value := self.config.pop("title", "").strip():
            self.config["title"] = value
        names = self.config.get("domains", {})
        if not isinstance(names, dict) or not all(
                isinstance(code, str) and re.fullmatch(r"[A-Z]+", code)
                and isinstance(name, str) and name.strip()
                for code, name in names.items()):
            raise ValueError("specs/tora.yaml の domains はドメインコードと題名の対応で指定してください。")
        check_text(names, "specs/tora.yaml の domains")
        if domains:
            for entry in domains:
                code, sep, name = entry.partition("=")
                if not sep or not re.fullmatch(r"[A-Z]+", code) or not name.strip():
                    raise ValueError("--domain は コード=題名 の形で指定してください（例 --domain COUNT=文字数）。")
                check_text(name, "specs/tora.yaml の domains")
                names[code] = name.strip()
        if names:
            self.config["domains"] = {code: names[code].strip() for code in sorted(names)}
        else:
            self.config.pop("domains", None)
        selected = self.config.get("packs")
        validate_operation_settings(self.config)
        if (self.config.keys() - {"purpose", "title", "domains"} != self.versions.keys() | {"review_policy", "packs", "review_limit", "intake_exclude"}
                or self.config.get("review_policy") not in ("personal", "limited", "public")
                or not isinstance(selected, list) or not all(isinstance(name, str) for name in selected)
                or len(set(selected)) != len(selected) or set(enabled_packs(self.packs, selected)) != set(selected)):
            raise ValueError("specs/tora.yaml の設定が不正です。")
        self.enabled = enabled_packs(self.packs, [*selected, *enable])
        self.config["packs"] = self.enabled
        if init or enable:
            for folder in (SOURCE / "items", CHANGES):
                (self.root / folder).mkdir(parents=True, exist_ok=True)
            self.install(init, set(self.enabled) - set(selected))
            if (not path.exists() or review_policy or purpose is not None or title is not None or domains
                    or set(selected) != set(self.enabled) or self.config.get("cli_version") != CLI_VERSION):
                self.config["cli_version"] = CLI_VERSION
                path.write_text(yaml.safe_dump(self.config, sort_keys=False, allow_unicode=True), encoding="utf-8")

    def install(self, init, added):
        files = [SCAFFOLD / "labels.json"]
        available = available_kinds(self.packs, self.enabled)
        templates = self.root / SOURCE / TEMPLATES.relative_to(SCAFFOLD)
        templates.mkdir(parents=True, exist_ok=True)
        for kind, pack in self.pack_of.items():
            if pack not in self.enabled:
                continue
            if init or pack in added:
                files.append(SCHEMAS / f"{kind}.schema.json")
            if init or added:
                fields = guidance_fields(self.fields(kind), available)
                sample = template(fields, kind, self.definitions["id"])
                (templates / f"{kind}.yaml").write_text(sample, encoding="utf-8")
            if kind in self.definitions["registries"]:
                path = self.root / SOURCE / f"{kind}.yaml"
                if not path.exists():
                    key = next(iter(self.fields(kind)))
                    with path.open("x", encoding="utf-8") as output:
                        output.write(f"{key}: []\n")
        for source in files:
            dest = self.root / SOURCE / source.relative_to(SCAFFOLD)
            dest.parent.mkdir(parents=True, exist_ok=True)
            if init and not added:
                dest.write_bytes((SKILL / source).read_bytes())
            elif not dest.exists():
                with dest.open("xb") as output:
                    output.write((SKILL / source).read_bytes())

    def issue(self, category, target, message):
        issues = self.warnings if category == "judgment" else self.errors
        issues.append({"category": category, "target": target, "message": message})

    def load(self):
        validators = {}
        for kind, pack in self.pack_of.items():
            if pack not in self.enabled:
                continue
            path = SKILL / SCHEMAS / f"{kind}.schema.json"
            schema = json.loads(path.read_text(encoding="utf-8"))
            expected = fields_schema(self.fields(kind), kind, self.definitions["id"])
            if {key: value for key, value in schema.items() if key not in ("$schema", "$comment", "title")} != expected:
                raise migration(f"{path.name} が定義と一致しません")
            validators[kind] = Draft202012Validator(schema)

        if not (self.root / SOURCE).is_dir():
            raise ValueError("specs/yaml がありません。")
        paths = sorted((self.root / SOURCE).glob("*.yaml"))
        paths += sorted((self.root / SOURCE / "items").rglob("*.yaml"))
        for path in paths:
            name = path.stem
            registry = name in self.definitions["registries"] and path.parent == self.root / SOURCE
            if registry and name not in validators:
                self.disabled(name, name)
            try:
                data = read_yaml(path)
                ident = name if registry else data.get("id") if isinstance(data, dict) else None
                if not isinstance(ident, str) or not ident:
                    raise ValueError("項目IDまたは登録簿名が不正です。")
                kind = ident.split("-")[0]
                if not registry and kind not in self.definitions["items"]:
                    raise ValueError(f"項目種別 {kind} が不明です。")
                if kind not in validators:
                    if registry:
                        self.collect_unavailable_keys(kind, data)
                    else:
                        self.disabled(ident, kind)
                        self.unavailable[ident] = self.pack_of[kind]
                    continue
                errors = list(validators[kind].iter_errors(data))
                if errors:
                    for error in errors:
                        location = ".".join(map(str, error.absolute_path))
                        self.issue("structure", ident, f"{path.name} {location} {field_error(error)}")
                    continue
                if registry:
                    self.registries[kind] = data
                    key = self.definitions["registries"][kind]["key"]
                    for row in next(iter(data.values())):
                        self.add_node(f"{kind}:{row[key]}", kind, row)
                else:
                    self.add_node(ident, kind, data)
            except (OSError, ValueError, TypeError, yaml.YAMLError) as error:
                self.issue("structure", name, f"{path.name} {error}")
        self.connect()

    def disabled(self, ident, kind):
        pack = self.pack_of[kind]
        self.issue("pack", ident, f"{ident} は未有効のため作成できません。pack enable {pack} で有効化して再検証してください。")

    def collect_unavailable_keys(self, kind, data):
        registry = self.definitions["registries"][kind]
        rows = data.get(next(iter(registry["fields"])), []) if isinstance(data, dict) else []
        if isinstance(rows, list):
            for row in rows:
                if isinstance(row, dict) and isinstance(row.get(registry["key"]), str):
                    self.unavailable[f"{kind}:{row[registry['key']]}"] = self.pack_of[kind]

    def add_node(self, ident, kind, data):
        if ident in self.nodes:
            self.issue("structure", ident, "IDまたは登録簿のキーが重複しています。")
            return
        self.nodes[ident] = data
        self.kinds[ident] = kind

    def connect(self):
        # 用語の別名が別の用語・別名と重なると、本文の用語リンクが
        # 無言で先勝ちになる。衝突は検証で弾く。
        seen_terms = {}
        for row in (self.registries.get("glossary") or {}).get("terms", []):
            if not isinstance(row, dict) or not row.get("term"):
                continue
            for word in [row["term"], *(row.get("aliases") or [])]:
                owner = seen_terms.setdefault(str(word), str(row["term"]))
                if owner != str(row["term"]):
                    self.issue(
                        "structure", "glossary",
                        f"用語「{row['term']}」の名前・別名「{word}」が"
                        f"用語「{owner}」と重複しています。")
        for ident, item in self.nodes.items():
            kind = self.kinds[ident]
            if kind not in self.definitions["items"]:
                continue
            fields = self.fields(kind)
            if kind == "SCR":
                # 画面イメージは原則必須。省略は理由欄がある場合だけ認め、両方は認めない。
                reason = item.get("screen_image_reason")
                if bool(item.get("screen_image")) == bool(reason and str(reason).strip()):
                    self.issue("structure", ident,
                               "画面イメージ（screen_image）か、省略する理由"
                               "（screen_image_reason）のどちらか一方を書いてください。")
            if kind == "SCR" and (name := item.get("screen_image")):
                try:
                    image = read_image(self.root, SOURCE, name)
                    self.images[ident] = image
                    self.image_hashes[ident] = sha256(image).hexdigest()
                except (OSError, ValueError) as error:
                    self.issue("reference", ident, f"画面イメージ（screen_image）{name} の読み込みに失敗しました。{error}")
            for target, label in references(fields, item):
                self.link(ident, target, label)
            self.check_local(ident, fields, item)
            if kind == "STATE" and not any(row["initial"] for row in item["states"]):
                rule = self.definitions["validation"]["rules"][INITIAL_STATE]
                self.issue(rule["category"], ident, rule["message"])
            for question in item.get("open_questions", []):
                self.issue("judgment", ident, f"未決事項（{question}）")
            if kind == "SPEC":
                rule_ids = [rule["id"] for rule in item["rules"]]
                if len(rule_ids) != len(set(rule_ids)) or any(not key.strip() for key in rule_ids):
                    self.issue("structure", ident, "規則IDは空白を避け、仕様内で一意にしてください。")
                if not any(link["relation"] == "satisfies" for link in item["upstream"]):
                    self.issue("judgment", ident, "満たす要件を確認してください。")

    def check_local(self, ident, fields, item):
        keys = {}
        for name, field in fields.items():
            if "key" in field:
                values = [row[field["key"]] for row in item.get(name, [])]
                keys[name] = set(values)
                if len(keys[name]) != len(values) or any(not value.strip() for value in values):
                    self.issue("structure", ident, f"{field['label']}のキーは空白を避け、項目内で一意にしてください。")
        for name, field in fields.items():
            for column, spec in field.get("columns", {}).items():
                if spec["type"] not in {"local_ref", "local_refs"}:
                    continue
                for row in item.get(name, []):
                    if column not in row:
                        continue
                    values = row[column] if spec["type"] == "local_refs" else [row[column]]
                    for value in values:
                        if value not in keys[spec["records"]]:
                            self.issue("reference", ident, f"{spec['label']}の参照先 {value} がありません。")

    def link(self, source, target, label):
        self.edges.append({"source": source, "target": target, "label": label})
        if target in self.unavailable:
            pack = self.unavailable[target]
            self.issue("pack", source, f"参照先 {target} は未有効のため解釈できません。pack enable {pack} で有効化して再検証してください。")
        elif target not in self.nodes:
            self.issue("reference", source, f"参照先 {target} がありません。")

    def paths(self, ident, direction):
        start, end = ("source", "target") if direction == "upstream" else ("target", "source")
        neighbors = {}
        for edge in self.edges:
            neighbors.setdefault(edge[start], []).append(edge[end])
        seen = {ident}
        queue = deque([[ident]])
        result = []
        while queue:
            path = queue.popleft()
            for target in neighbors.get(path[-1], []):
                if target in seen:
                    continue
                seen.add(target)
                route = path + [target]
                result.append({"id": target, "distance": len(path),
                               "kind": "直接" if len(path) == 1 else "間接", "path": route})
                queue.append(route)
        return result

    def scope(self, change):
        targets = {key for ids in change["targets"].values() for key in ids}
        return targets | {row["id"] for key in targets for row in self.paths(key, "upstream")}

    def spec_rules(self, scope):
        return {f"{key}/{rule['id']}": rule for key in sorted(scope)
                if self.kinds.get(key) == "SPEC" for rule in self.nodes[key]["rules"]}

    def candidates(self, change):
        targets = {key for ids in change["targets"].values() for key in ids}
        return sorted({row["id"] for key in targets for row in self.paths(key, "downstream")} - targets)
