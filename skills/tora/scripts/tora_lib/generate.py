"""定義から配布用の雛形と参照文書を生成する。"""

import json
from itertools import combinations
from pathlib import Path

import yaml
from jsonschema import Draft202012Validator

from .definitions import INITIAL_STATE, available_kinds, enabled_packs, load_definitions, object_schema


NOTICE = "定義からの生成物です。編集は definitions/ の正本で行ってください。"
SCAFFOLD = Path("assets/scaffold/specs/yaml")
SCHEMAS = SCAFFOLD / "_schemas"
TEMPLATES = SCAFFOLD / "_templates"
SUPPLEMENTS = Path("references/combinations")
TEXT = {"type": "string", "minLength": 1}
DISPLAY = {"heading": "見出し", "paragraph": "本文", "inline": "単記", "list": "一覧", "table": "表", "image": "画像"}
TYPES = {
    "id": "ID", "string": "文字列", "boolean": "真偽値", "value": "任意の値",
    "choice": "選択", "strings": "文字列の一覧", "records": "行の一覧",
    "links": "上流リンク", "references": "登録簿参照",
    "item_ref": "項目参照", "registry_ref": "登録簿キー", "local_ref": "項目内参照",
    "local_refs": "項目内参照の一覧", "image": "PNG・SVGの相対パス",
}


def guidance_fields(fields, available):
    """案内用の欄と参照先を絞り、検証用の定義はそのまま保つ。"""
    result = {}
    for key, field in fields.items():
        if "registry" in field and field["registry"] not in available:
            continue
        if "targets" in field:
            targets = [target for target in field["targets"] if target in available]
            if not targets:
                continue
            field = {**field, "targets": targets}
        if "relations" in field:
            relations = guidance_fields(field["relations"], available)
            if not relations:
                continue
            field = {**field, "relations": relations}
        if "columns" in field:
            columns = guidance_fields(field["columns"], available)
            if not columns:
                continue
            field = {**field, "columns": columns}
        result[key] = field
    return result


def id_schema(names, form):
    kinds = "|".join(names)
    pattern = f"^(?:{kinds})-(?:{form['domain']})-(?:{form['serial']})$"
    return {"type": "string", "pattern": pattern}


def link_schema(relations, form):
    variants = []
    for name, relation in relations.items():
        variants.append({
            "title": relation["label"],
            **object_schema({
                "relation": {"const": name},
                "id": id_schema(relation["targets"], form),
            }),
        })
    return {"oneOf": variants}


def field_schema(field, name, form):
    kind = field["type"]
    if kind == "id":
        return id_schema([name], form)
    if kind == "item_ref":
        return id_schema(field["targets"], form)
    if kind == "image":
        return {"type": "string", "pattern": r"^(?:[\w-]+/)*[\w-]+\.(?:png|svg)$"}
    if kind == "string" and field.get("allow_empty"):
        return {"type": "string"}
    if kind in {"string", "registry_ref", "local_ref"}:
        return TEXT
    if kind == "boolean":
        return {"type": "boolean"}
    if kind == "value":
        return {}
    if kind == "choice":
        return {"type": "string", "enum": list(field["choices"])}
    if kind == "records":
        entries = fields_schema(field["columns"], name, form)
    elif kind == "links":
        entries = link_schema(field["relations"], form)
    else:
        entries = TEXT
    result = {"type": "array", "items": entries}
    if kind in {"links", "references"}:
        result["uniqueItems"] = True
    if "min_items" in field:
        result["minItems"] = field["min_items"]
    if relation := field.get("required_relation"):
        result["contains"] = {"properties": {"relation": {"const": relation}}}
    return result


def fields_schema(fields, name, form):
    properties = {}
    optional = []
    conditions = []
    for key, field in fields.items():
        properties[key] = {"title": field["label"], **field_schema(field, name, form)}
        if not field["required"]:
            optional.append(key)
        if condition := field.get("required_if"):
            source = condition["field"]
            conditions.append({
                "if": {"properties": {source: {"const": condition["equals"]}}, "required": [source]},
                "then": {"required": [key]},
            })
    result = object_schema(properties, optional)
    if conditions:
        result["allOf"] = conditions
    return result


def example(field, name, form, fields):
    kind = field["type"]
    if kind == "id":
        return f"{name}-{form['example']}"
    if kind == "item_ref":
        return f"{field['targets'][0]}-{form['example']}"
    if kind == "image":
        return "screens/selection.svg"
    if kind in {"local_ref", "local_refs"}:
        target = fields[field["records"]]
        value = example(target["columns"][target["key"]], name, form, fields)
        return [value] if kind == "local_refs" else value
    if kind == "choice":
        return next(iter(field["choices"]))
    if kind == "boolean":
        return True
    if kind == "records":
        return [{key: example(col, name, form, fields) for key, col in field["columns"].items()}]
    if kind == "links":
        relation = field.get("required_relation") or next(iter(field["relations"]))
        spec = field["relations"][relation]
        target = spec["targets"][0]
        return [{"relation": relation, "id": f"{target}-{form['example']}"}]
    if kind in {"strings", "references"}:
        return [f"<{field['label']}>"] if field.get("min_items") else []
    return f"<{field['label']}>"


def requirement(field, fields):
    if condition := field.get("required_if"):
        source = fields[condition["field"]]
        value = source["choices"][condition["equals"]]
        return f"{source['label']}が「{value}」のとき必須"
    required = "必須" if field["required"] else "任意"
    if "min_items" in field:
        return f"{required}、{field['min_items']}件以上"
    return required


def output_note(fields):
    """入力の必須指定を出力にも転記しやすい項目に案内を添える。"""
    inputs = fields.get("inputs", {}).get("columns", {})
    outputs = fields.get("outputs", {}).get("columns", {})
    if "required" in inputs and outputs and "required" not in outputs:
        return f"出力の各行には {'、'.join(outputs)} を書き、required は省いてください。"


def template(fields, name, form):
    lines = [f"# {NOTICE}"]
    for key, field in fields.items():
        lines.append(f"# {field['label']}（{requirement(field, fields)}）")
        if key == "outputs" and (note := output_note(fields)):
            lines.append(f"# {note}")
        if key == "rules" and field["type"] == "records":
            optional = [name for name, col in field["columns"].items() if not col["required"]]
            if optional:
                lines.append(f"# 各行の{'、'.join(optional)} は任意です。")
        sample = {key: example(field, name, form, fields)}
        rendered = yaml.safe_dump(sample, allow_unicode=True, sort_keys=False).rstrip()
        if not field["required"]:
            rendered = "\n".join(f"# {line}" for line in rendered.splitlines())
        lines.append(rendered)
    return "\n".join(lines) + "\n"


def registry_reference(field, registries):
    registry = registries[field["registry"]]
    return f"{registry['label']}の `{registry['key']}`"


def guide_rows(fields, registries, prefix="", local=None):
    rows = []
    for key, field in fields.items():
        path = prefix + key
        details = []
        if "choices" in field:
            details = [f"{label}（{value}）" for value, label in field["choices"].items()]
        if "relations" in field:
            details = [
                f"{relation['label']}（{code} → {'・'.join(relation['targets'])}）"
                for code, relation in field["relations"].items()
            ]
            if relation := field.get("required_relation"):
                details.append(f"`{relation}` が必須")
        if "targets" in field:
            details = ["・".join(field["targets"])]
        if "records" in field:
            target = field["records"]
            details = [f"`{target}[].{local[target]['key']}`"]
        if "key" in field:
            details = [f"キーは `{field['key']}`"]
        if "registry" in field:
            details = [registry_reference(field, registries)]
        cells = [f"`{path}`", field["label"], TYPES[field["type"]], requirement(field, fields),
                 DISPLAY[field["display"]], "、".join(details)]
        rows.append("| " + " | ".join(cell.replace("|", r"\|") for cell in cells) + " |")
        if "columns" in field:
            rows.extend(guide_rows(field["columns"], registries, path + "[].", fields))
    return rows


def reference_lines(data, sources, targets):
    """指定したパックの項目から、対象パックに向かう参照だけを案内する。"""
    lines = []
    for kind in sources:
        fields = guidance_fields(data["items"][kind]["fields"], targets)
        for key, field in fields.items():
            for relation, spec in field.get("relations", {}).items():
                names = "・".join(spec["targets"])
                lines.append(f"{kind} の `{key}` で `{relation}` を使い、{names} を参照できます。")
            if "registry" in field:
                reference = registry_reference(field, data["registries"])
                lines.append(f"{kind} の `{key}` には{reference} を列挙できます。")
            for column, spec in field.get("columns", {}).items():
                path = f"{key}[].{column}"
                if "targets" in spec:
                    names = "・".join(spec["targets"])
                    lines.append(f"{kind} の `{path}` で {names} を参照できます。")
                if "registry" in spec:
                    reference = registry_reference(spec, data["registries"])
                    lines.append(f"{kind} の `{path}` には{reference} を書きます。")
    return lines


def supplemental_guides(data, enabled):
    """単独ガイドに含まれる依存先を除き、併用で増える参照を組ごとにまとめる。"""
    packs = data["packs"]
    scopes = {name: enabled_packs(packs, [name]) for name in enabled if name != "core"}
    for left, right in combinations(scopes, 2):
        lines = []
        for source, target in ((left, right), (right, left)):
            if target not in scopes[source]:
                targets = available_kinds(packs, [target])
                lines.extend(reference_lines(data, packs[source]["items"], targets))
        if lines:
            path = SUPPLEMENTS / f"{left}-{right}.md"
            yield path, lines


def guide(data, name, available):
    form = data["id"]
    pack = data["packs"][name]
    lines = [
        f"<!-- {NOTICE} -->", "", f"# {pack['label']}の項目と登録簿", "",
        f"項目IDは `種別-ドメイン-連番` の形式で書きます（例 `{data['packs']['core']['items'][0]}-{form['example']}`）。",
        "上流リンクには関係を示す `relation` と参照先の `id` を書きます。",
        "下流は参照の逆引きで表示します。",
        "状態と承認は記録から導出します。",
    ]
    if name == "screen":
        lines.extend([
            "", "## 画面サンプルの提案", "",
            "配置や操作の流れ、入力エラー時の表示を文章だけで決めにくいときは、画面サンプルの提案を検討します。",
            "画面サンプルはPoCの一形態で、聞き取りのPoC先行の認識合わせで選んだ場合のほか、仕様作成中に決めにくさが分かった場合も提案できます。",
            "ただし、聞き取りでPoC先行を断られた場合、または文章で仕様を固めるよう指定された場合は、その目的と同じ目的で画面サンプルを再提案しません。別の目的や無関係な新しい変更では改めて提案できます。",
            "利用者と操作場面を人に確認し、サンプルで表示内容、操作順、操作後の状態を確かめてもらいます。",
            "サンプルには実データを使わず、架空のデータで作ります。個人情報や認証情報を含む材料しかない場合は、サンプルを作る前、遅くとも依頼者に見せる前と保存する前に伏せます。伏せた内容は書き戻しのときも仕様へ転記しません。",
            "確認の範囲は、配置（情報の優先順位、主な操作の分かりやすさ、見切れや重なり）、操作（順序、遷移先、戻り先、無効になる条件）、状態（関係する初期・空・読み込み中・成功・失敗や入力エラー・権限なし）です。",
            "確認する幅は利用場面から決め、対象の機器が分かればその幅で確かめます。スマートフォン中心なら狭い幅（目安390px）と通常幅、PC中心なら通常幅（目安1280px）と狭めた幅で、見切れ・重なり・横スクロール・押せる大きさ・主な操作・戻り先を確かめます。",
            "書き戻しは、決まったこと・未決・見送りを分けてから行います。要件と仕様の規則（入力エラーの文言と条件を含む）はREQとSPEC、表示と操作はSCRの `elements` と `actions`、操作の流れはFLOW、状態遷移はSTATE、共通の色・余白・文字の規則だけはデザイン登録簿とSCRの `uses_design` に書きます。",
            "幅で変わる配置や表示の条件はSCRの説明かSPECの規則に書き、実機で確かめる必要があるものは確認方法の補足か確認待ちに残します。画面イメージは代表する状態と幅の1枚でよく、全ての幅は要りません。",
            "未決は `open_questions` か `pending_confirmations` に残し、対象を登録して `validate` と `next` を実行し、正式なレビュー・提示・承認へ戻します。サンプルだけに残った決定がないか確かめ、サンプルと仕様が食い違えば仕様を正とし、変える場合は仕様を変更して再承認を受けます。",
            'サンプルは書き戻しと正式承認の後も原則 `poc/` に材料として残し、正本にはしません。場所は変更記録の `references` に `{source: "画面サンプル poc/<日付>-<名前>/", version: "<確認した日付>"}` の形で残し、聞き取り記録の `agreed` には「画面サンプルは `poc/<日付>-<名前>/` に材料として残し、正本にはしない」と書きます。依頼者が削除を選んだら、削除したことと理由を同じ場所に記録します。',
            "画面イメージは原則必須です。理由がある場合だけ省略し、その理由をSCRの `screen_image_reason` に書きます。イメージと理由の両方、またはどちらもない場合は検証エラーです。",
            "採用した画面をSVGまたはPNGで `specs/yaml/assets/` に保存し、SCRの任意欄に `screen_image: screens/selection.svg` のように相対パスを書きます。",
            "名前には文字、数字、下線、ハイフンを使い、拡張子は `.svg` か `.png` にします。絶対パス、親ディレクトリ、シンボリックリンクは使えません。",
            "画像は8 MiB以下です。PNGは縦横各8192px以下、合計1600万画素以下、SVGはviewBoxかwidth・heightの縦横各8192以下です。画面ページの「画面イメージ」で確認できます。",
            "SVGのルート要素には `xmlns=\"http://www.w3.org/2000/svg\"` が必要です。SVGではscript、foreignObject、image、a、animate、イベント属性（on〜）、外部参照、DOCTYPE、ENTITY、コメント、処理命令は使えません。参照は同一文書内の `#id` だけにします。",
            "通常のSVG属性、`xlink:href`（`#id` 参照のみ）、`xml:space`（`preserve` または `default`）が使えます。その他の名前空間付き属性は使えません。",
            "PNGで使えるチャンクは `IHDR`、`IDAT`、`IEND` と、表示用の `PLTE`、`tRNS`、`gAMA`、`pHYs`、`sRGB` です。",
            "`eXIf`、`tEXt`、`zTXt`、`iTXt` などのメタデータやその他のチャンクがあると検証エラーになります。許可されていないチャンクを除去したPNGを再登録してください。",
            "画像を差し替えると、同じパスでもその画面を対象や上流に含む変更の仕様リビジョンが変わります。再レビュー、再提示、再承認を行います。",
            "画面が下流の影響候補にある場合は、画像だけの差し替えでも現在の `impact_basis` で影響を判断し直します。",
        ])
    if name != "core":
        lines.extend(["", "## 核の項目からの参照", ""])
        lines.extend(reference_lines(data, data["packs"]["core"]["items"], available_kinds(data["packs"], [name])))
    definitions = {**data["items"], **data["registries"]}
    for kind in pack["items"] + pack["registries"]:
        definition = definitions[kind]
        fields = guidance_fields(definition["fields"], available)
        lines.extend(["", f"## {definition['label']}（{kind}）", ""])
        if note := output_note(fields):
            lines.extend([note, ""])
        lines.extend([
            "| 欄 | 表示名 | 型 | 必須条件 | 表示 | 選択肢・参照先 |",
            "| --- | --- | --- | --- | --- | --- |",
        ])
        lines.extend(guide_rows(fields, data["registries"]))
        if kind == "STATE":
            rule = data["validation"]["rules"][INITIAL_STATE]
            lines.extend(["", f"警告（{rule['category']}）", "", rule["message"]])
    lines.extend(["", "## 検証の区分", ""])
    for key, label in (("errors", "エラー"), ("warnings", "警告")):
        categories = "、".join(data["validation"][key].values())
        lines.append(f"- {label}（{categories}）")
    return "\n".join(lines) + "\n"


def json_text(data):
    return json.dumps(data, ensure_ascii=False, indent=2) + "\n"


def generate(directory):
    data = load_definitions(directory)
    form = data["id"]
    files = {SCAFFOLD / "labels.json": json_text({"$comment": NOTICE, **data})}
    scopes = {}
    for name, pack in data["packs"].items():
        available = available_kinds(data["packs"], enabled_packs(data["packs"], [name]))
        files[Path(f"references/{name}.md")] = guide(data, name, available)
        for kind in pack["items"] + pack["registries"]:
            scopes[kind] = available
    for path, lines in supplemental_guides(data, data["packs"]):
        files[path] = "\n".join([f"<!-- {NOTICE} -->", "", "# パック併用時に追加できる参照", "", *lines]) + "\n"
    for name, definition in {**data["items"], **data["registries"]}.items():
        fields = definition["fields"]
        schema = {
            "$schema": "https://json-schema.org/draft/2020-12/schema",
            "$comment": NOTICE,
            "title": definition["label"],
            **fields_schema(fields, name, form),
        }
        sample = template(guidance_fields(fields, scopes[name]), name, form)
        Draft202012Validator.check_schema(schema)
        Draft202012Validator(schema).validate(yaml.safe_load(sample))
        files[SCHEMAS / f"{name}.schema.json"] = json_text(schema)
        files[TEMPLATES / f"{name}.yaml"] = sample
    return files
