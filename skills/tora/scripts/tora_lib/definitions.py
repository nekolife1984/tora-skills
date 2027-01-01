"""項目、登録簿、パックの構造と定義間の参照を検査する。"""

import re

import yaml
from jsonschema import Draft202012Validator


class DefinitionLoader(getattr(yaml, "CSafeLoader", yaml.SafeLoader)):
    def construct_mapping(self, node, deep=False):
        keys = set()
        for key, _ in node.value:
            name = self.construct_object(key)
            if not isinstance(name, str) or name in keys:
                raise ValueError(f"キーが文字列でないか重複しています ({name})")
            keys.add(name)
        return super().construct_mapping(node, deep)


def object_schema(properties, optional=()):
    return {
        "type": "object",
        "properties": properties,
        "required": [name for name in properties if name not in optional],
        "additionalProperties": False,
    }


def mapping(values, pattern=r"^[a-z][a-z0-9_]*$"):
    return {
        "type": "object",
        "minProperties": 1,
        "propertyNames": {"pattern": pattern},
        "additionalProperties": values,
    }


TEXT = {"type": "string", "minLength": 1, "pattern": r"^[^\r\n]+$"}
FIELD_TYPES = {
    "id": ("inline",),
    "string": ("inline", "heading", "paragraph"),
    "image": ("image",),
    "boolean": ("inline",),
    "value": ("inline",),
    "choice": ("inline",),
    "strings": ("list",),
    "records": ("table",),
    "links": ("table",),
    "references": ("list",),
    "item_ref": ("inline",),
    "registry_ref": ("inline",),
    "local_ref": ("inline",),
    "local_refs": ("list",),
}
NAMES = {"type": "array", "uniqueItems": True, "items": TEXT}
TARGETS = {**NAMES, "minItems": 1}
RELATION = object_schema({
    "label": TEXT,
    "targets": TARGETS,
})
OPTIONS = {
    "string": {"allow_empty": {"const": True}},
    "choice": {"choices": mapping(TEXT, r"^[a-z][a-z0-9_-]*$")},
    "records": {"columns": mapping({"type": "object"}), "key": TEXT},
    "links": {"direction": {"const": "upstream"}, "relations": mapping(RELATION), "required_relation": TEXT},
    "references": {"registry": TEXT},
    "item_ref": {"targets": TARGETS},
    "registry_ref": {"registry": TEXT},
    "local_ref": {"records": TEXT},
    "local_refs": {"records": TEXT},
}
MIN_ITEMS = {"min_items": {"const": 1}}
FIELD_SCHEMAS = {
    kind: Draft202012Validator(object_schema({
        "label": TEXT,
        "type": {"const": kind},
        "required": {"type": "boolean"},
        "display": {"enum": displays},
        "required_if": object_schema({"field": TEXT, "equals": TEXT}),
        **OPTIONS.get(kind, {}),
        **(MIN_ITEMS if kind in {"links", "records", "strings", "local_refs"} else {}),
    }, optional=("required_if", "min_items", "key", "required_relation", "allow_empty")))
    for kind, displays in FIELD_TYPES.items()
}
FIELDS = mapping({"type": "object"})
LAYERS = ("center", "contract", "presentation", "detail", "test")
INITIAL_STATE = "rule:initial-state"
RULE = object_schema({
    "category": {"enum": ["reference", "approval", "judgment"]},
    "message": TEXT,
}, optional=("message",))
ITEMS = object_schema({
    "id": object_schema({"domain": TEXT, "serial": TEXT, "example": TEXT}),
    "validation": object_schema({
        "errors": object_schema({"structure": TEXT, "reference": TEXT, "pack": TEXT, "approval": TEXT}),
        "warnings": object_schema({"judgment": TEXT}),
        "rules": {
            **mapping(RULE, r"^rule:[a-z][a-z0-9-]*$"),
            "properties": {INITIAL_STATE: object_schema({"category": {"const": "judgment"}, "message": TEXT})},
            "required": [INITIAL_STATE],
        },
    }),
    "common": FIELDS,
    "items": mapping(object_schema({"label": TEXT, "layer": {"enum": LAYERS}, "fields": FIELDS}), r"^[A-Z]+$"),
})
PACKS = object_schema({
    "packs": mapping(object_schema({"label": TEXT, "description": TEXT, "items": NAMES, "registries": NAMES, "depends_on": NAMES})),
})
REGISTRIES = object_schema({
    "registries": mapping(object_schema({"label": TEXT, "key": TEXT, "fields": FIELDS})),
})
RESERVED = {
    "type", "domain", "status", "state", "approval", "approved", "approved_by",
    "approved_at", "approved_hash", "downstream", "target", "links",
}


def read_definition(path, schema):
    data = yaml.load(path.read_text(encoding="utf-8"), Loader=DefinitionLoader)
    validator = Draft202012Validator(schema)
    for error in validator.iter_errors(data):
        location = ".".join(map(str, error.absolute_path))
        raise ValueError(f"{path.name} {location} {error.message}")
    return data


def validate_targets(location, source, targets, items):
    for target in targets:
        if target not in items:
            raise ValueError(f"{location} のリンク先種別 {target} が不明です")
        if target == "TEST" or LAYERS.index(items[target]["layer"]) > LAYERS.index(items[source]["layer"]):
            raise ValueError(f"{location} から {target} への参照は層の規則に反します")


def validate_fields(name, fields, items, registries, parent=None):
    for key, field in fields.items():
        location = f"{name}.{key}"
        kind = field.get("type")
        if not isinstance(kind, str) or kind not in FIELD_SCHEMAS or not FIELD_SCHEMAS[kind].is_valid(field):
            raise ValueError(f"{location} の欄定義が不正です（型 {kind}）")
        if field.get("allow_empty") and field["required"]:
            raise ValueError(f"{location} の必須欄に空文字は許可できません")
        condition = field.get("required_if")
        if condition:
            source = fields.get(condition["field"], {})
            if (field["required"] or not source.get("required")
                    or condition["equals"] not in source.get("choices", {})):
                raise ValueError(f"{location} の条件付き必須が不正です")
        if kind in {"item_ref", "registry_ref", "local_ref", "local_refs"} and (not parent or name not in items):
            raise ValueError(f"{location} は一覧の列に指定してください")
        if parent and kind in {"records", "links", "references", "id"}:
            raise ValueError(f"{location} の列の型が不正です")
        if kind == "item_ref":
            validate_targets(location, name, field["targets"], items)
        if kind in {"local_ref", "local_refs"} and "key" not in parent.get(field["records"], {}):
            raise ValueError(f"{location} の参照先が不正です")
        if kind == "records":
            columns = field["columns"]
            validate_fields(name, columns, items, registries, parent=fields)
            if "key" in field:
                column = columns.get(field["key"], {})
                if column.get("type") != "string" or not column["required"]:
                    raise ValueError(f"{location} のキーが不正です")
        if kind == "links":
            if key != "upstream" or name not in items:
                raise ValueError(f"{location} のリンク欄が不正です")
            if "required_relation" in field and (not field["required"] or field["required_relation"] not in field["relations"]):
                raise ValueError(f"{location} の必須リンクが不正です")
            for relation in field["relations"].values():
                validate_targets(location, name, relation["targets"], items)
        if kind in {"references", "registry_ref"} and (name not in items or field["registry"] not in registries):
            raise ValueError(f"{location} の登録簿参照が不正です")


def enabled_packs(packs, selected):
    enabled = set()

    def visit(name, parents):
        if name not in packs:
            raise ValueError(f"パック {name} が不明です。pack list で確認してください。")
        if name in parents:
            raise ValueError(f"パック {name} の依存関係が循環しています。")
        if name not in enabled:
            for dependency in packs[name]["depends_on"]:
                visit(dependency, parents | {name})
            enabled.add(name)

    for name in ["core", *selected]:
        visit(name, set())
    return [name for name in packs if name in enabled]


def available_kinds(packs, enabled):
    return {kind for name in enabled for group in ("items", "registries") for kind in packs[name][group]}


def validate_packs(packs, items, registries):
    if "core" not in packs:
        raise ValueError("packs.yaml に核の定義が必要です。")
    enabled_packs(packs, packs)
    if packs["core"]["depends_on"]:
        raise ValueError("核に依存先を指定できません。")
    for group, definitions in (("items", items), ("registries", registries)):
        names = [name for pack in packs.values() for name in pack[group]]
        if set(names) != definitions.keys() or len(names) != len(set(names)):
            raise ValueError(f"packs.yaml の {group} に重複、欠落または不明な名前があります。")
    for name, pack in packs.items():
        dependencies = enabled_packs(packs, [name])
        available = available_kinds(packs, dependencies)
        for kind in pack["items"]:
            for field in items[kind]["fields"].values():
                if not field["required"]:
                    continue
                if relation := field.get("required_relation"):
                    if not available.intersection(field["relations"][relation]["targets"]):
                        raise ValueError(f"{kind} の必須リンクに必要なパック依存がありません。")
                if "min_items" not in field:
                    continue
                for column in field.get("columns", {}).values():
                    if not column["required"]:
                        continue
                    targets = column.get("targets", [column.get("registry", kind)])
                    if not available.intersection(targets):
                        raise ValueError(f"{kind} の必須参照に必要なパック依存がありません。")


def versioned_definitions(definitions):
    """定義の版の計算対象を返す。パックの説明は表示専用のため除く。"""
    return {**definitions, "packs": {
        name: {key: value for key, value in pack.items() if key != "description"}
        for name, pack in definitions["packs"].items()}}


def load_definitions(directory):
    data = read_definition(directory / "items.yaml", ITEMS)
    items = data["items"]
    registries = read_definition(directory / "registries.yaml", REGISTRIES)["registries"]
    form = data["id"]
    domain, _, serial = form["example"].partition("-")
    if (not domain or not serial or not re.fullmatch(form["domain"], domain)
            or not re.fullmatch(form["serial"], serial)):
        raise ValueError("IDの例からドメインを導出できません")
    if "-" in serial:
        raise ValueError("IDの連番に区切り文字を使えません")
    common = data["common"]
    if common.get("id", {}).get("type") != "id" or not common["id"]["required"]:
        raise ValueError("共通の項目IDが必要です")
    for name, item in items.items():
        duplicates = common.keys() & item["fields"].keys()
        if duplicates:
            raise ValueError(f"{name} の共通欄が重複しています（{sorted(duplicates)}）")
        fields = {**common, **item["fields"]}
        validate_fields(name, fields, items, registries)
        if RESERVED & fields.keys() or any(
            key != "id" and field["type"] == "id" for key, field in fields.items()
        ):
            raise ValueError(f"{name} に予約済みの欄があります")
        if fields.get("upstream", {}).get("type") != "links":
            raise ValueError(f"{name} に上流リンクの定義が必要です")
        item["fields"] = fields

    for name, registry in registries.items():
        fields = registry["fields"]
        if len(fields) != 1:
            raise ValueError(f"{name} の登録簿には一覧を1つ定義してください")
        validate_fields(name, fields, items, registries)
        entries = next(iter(fields.values()))
        key = entries.get("columns", {}).get(registry["key"], {})
        if not entries["required"] or key.get("type") != "string" or not key["required"]:
            raise ValueError(f"{name} の登録簿のキーが不正です")
    packs = read_definition(directory / "packs.yaml", PACKS)["packs"]
    validate_packs(packs, items, registries)
    return {"id": data["id"], "validation": data["validation"], "items": items, "registries": registries, "packs": packs}
