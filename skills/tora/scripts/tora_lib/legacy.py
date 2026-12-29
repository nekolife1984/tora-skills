"""3.00の正本を、現行版の変換スクリプトが読める形へ写す薄い変換層。

描画は現行版からコピーした render_md / render_html が担い、ここでは
種別・ドメインをIDから補い、状態を工程から導出し、型付きリンクを
現行の links 形式へ写す。登録簿は3.00の欄名と意味のまま渡し、
現行版にしか無い欄へは写さない（集計方法を発火条件と表示するような
意味の取り違えと、空欄列を避けるため）。確認ダイジェスト・変更提案・
承認後変更の判定は3.00の意味（承認リビジョン比較、変更単位、
完了凍結）のまま report.py の判定を使い、承認ハッシュ前提の表示は
持ち込まない。
"""

from collections import Counter, defaultdict
import copy
import re

from .definitions import REGISTRIES as REGISTRY_SCHEMA, read_definition
from .intake import question_topics
from .overview import overview
from .project import SKILL
from .report import COVERAGE_LABELS, coverage, history, item_states
from .revision import digest
from .workflow import REREVIEW_ACTION


# 項目種別 -> 描画側の type の語。DATA/PDATA・DES/DDESも別の語に
# し、目次や関係表示で論理／物理・設計／詳細設計を分ける。
TYPE_WORDS = {
    "REQ": "requirement", "SPEC": "specification", "TEST": "test",
    "DEC": "decision", "POL": "policy", "SCR": "screen", "FLOW": "flow",
    "STATE": "state", "IF": "interface", "DATA": "data",
    "PDATA": "physical-data", "PERM": "permission", "DES": "design",
    "DDES": "detailed-design", "NFR": "nonfunctional", "JOB": "job",
    "DEP": "deployment", "OPS": "operation",
}

# 登録簿名 -> 描画側の (登録簿名, 一覧の欄名, キーの欄名)。
# 一覧とキーは3.00の定義どおりで、外部システムだけ描画側の
# 置き場所の名前に合わせる。
REGISTRIES = {
    "glossary": ("glossary", "terms", "term"),
    "params": ("params", "parameters", "name"),
    "design": ("design", "tokens", "name"),
    "errors": ("errors", "errors", "code"),
    "external_systems": ("systems", "systems", "name"),
    "logs": ("logs", "events", "event"),
    "metrics": ("metrics", "metrics", "name"),
    "calendars": ("calendars", "calendars", "name"),
    "notifications": ("notifications", "notifications", "event"),
}

OPERATIONS = {"add": "追加", "update": "更新", "delete": "削除"}
CHANGE_KINDS = {"new": "新規", "feature": "機能追加", "change": "変更", "import": "取り込み", "bugfix": "バグ修正"}


REVIEW_GUIDE = "提示された版の差分と詳細を確認し、承認するか判断してください。"


def base_label(change):
    return "なし" if change["base_revision"] == "empty" else "あり"


def route_view(route):
    """明示して選んだルートだけを生成物に表示する。未記録は通常ルートで表示しない。"""
    if not route or "actor" not in route:
        return None
    return {"actor": route["actor"], "reason": route["reason"],
            "label": "軽量" if route["mode"] == "light" else "通常"}
PHASES = ("聞き取り", "作成", "レビュー", "承認", "実装", "検証", "完了")
# 代表状態の優先順と、状態の語彙の表示順を兼ねる。追加の印
# （承認後に変更・未決事項あり）は代表状態の後ろに並べる。
STATES = ("承認待ち", "提示待ち", "提示中", "承認前",
          "承認済み", "完了", "取り下げた変更の対象", "変更対象外", "承認後に変更", "未決事項あり")
STATE_MARKS = ("承認後に変更", "未決事項あり")
SEVERITY = {"info": "情報", "warning": "警告", "error": "エラー", "critical": "重大"}
APPROVAL_GUIDE = (
    "提示された内容に承認が記録され、実装へ進みます。",
    "対象や上流の仕様が変わると、現在の版でレビュー・提示・承認をやり直します。",
)
OUTSIDE_CHANGE_GUIDE = "変更対象外は、現在の変更提案で追加・更新・削除の対象になっていない項目です。"
COVERAGE_GUIDE = {
    "承認済みあり": "承認後の変更や未決事項のない、承認済みまたは完了した変更のテストがあります。",
    "接続あり・承認未確認": "変更対象外のテストや、取り下げた変更の対象だったテストがあり、承認は確認できていません。",
    "未承認のみ": "承認済みとして扱えるテストがありません。",
    "削除済みのみ": "つながっていたテストはすべて削除済みです。",
    "TEST未接続": "この項目につながるテストがありません。",
}
SCOPE_COVERAGE_GUIDE = "接続ありは、対象範囲外も含めてテストにつながる項目です。"


def glossary_columns(registries=None):
    """直接描画する場合も、用語表の列は登録簿定義から取得する。"""
    if registries is None:
        registries = read_definition(SKILL / "definitions/registries.yaml", REGISTRY_SCHEMA)["registries"]
    columns = registries["glossary"]["fields"]["terms"]["columns"]
    return {key: field["label"] for key, field in columns.items()}


def change_stem(ident):
    """変更IDから生成ページの名前を作る。使えない文字は要約値に置き換える。"""
    if re.fullmatch(r"[a-z0-9_-]{1,80}", ident):
        return ident
    # 通常の変更IDと衝突しない接頭辞で、ページ間リンクを安定させる。
    return "id~" + digest(ident)[:32]


def reader_stop_reason(reason):
    """停止原因の後に続く操作案内を、コマンドの具体的な文言に依存せず省く。"""
    if match := re.fullmatch(
            r"(.+) を今回の変更対象に加えるか、後続の変更単位で扱う場合は"
            r"引き継ぎ先の変更IDを impact\.successor に記録してください。", reason):
        return f"{match[1]} を今回の変更対象に加えるか、後続の変更単位で扱うかが未決定です。"
    if match := re.fullmatch(r"(.+) の引き継ぎ先の変更IDを impact\.successor に記録してください。", reason):
        return f"{match[1]} の引き継ぎ先の変更IDが未記入です。"
    # 部分実装では、コマンドを含む文より前から分割手順が始まる。
    if "実装範囲を分ける場合は" in reason:
        return reason.partition("実装範囲を分ける場合は")[0]
    # 原典のパスや対象IDも含む原因文を残す。操作を含まない後続文やIDは保持する。
    match = re.search(r"(?<=。)[^。]*(?:--[a-z][\w-]*|\btora\s+[a-z]|\bwithdraw\b)", reason)
    return reason[:match.start()] if match else reason


def approval_notice(report):
    if not report["approval"]:
        return ""
    if report["state"] == "承認待ち":
        return "過去の承認は失効しています。再承認が必要です。"
    if report["state"] == "提示待ち":
        return "過去の承認は失効しています。再提示・再承認が必要です。"
    if report["state"] == "承認前":
        return "過去の承認は失効しています。再レビュー・再提示・再承認が必要です。"
    return ""


class Converter:
    def __init__(self, project, units, scope=None, delta=None):
        self.project = project
        self.delta = delta
        self.single = scope is not None
        self.scope = set(project.nodes) if scope is None else set(scope)
        self.nodes = {key: project.nodes[key] for key in sorted(self.scope)
                      if key in project.nodes}
        self.items_def = project.definitions["items"]
        self.registries_def = project.definitions["registries"]
        if self.single:
            self.reports = []
            self.states = {}
        else:
            self.reports = history(project, units)
            self.states = item_states(project, self.reports)
        # 同じ参照を複数回書いても辺は1本にし、並びは入力順に
        # よらず決まるようそろえる（対応表・図・経路の決定性）。
        self.edges = sorted(
            {tuple(edge[key] for key in ("source", "target", "label")): edge
             for edge in project.edges
             if edge["source"] in self.nodes
             and edge["target"] in self.nodes}.values(),
            key=lambda edge: (edge["source"], edge["target"], edge["label"]))

    def kind(self, key):
        return self.project.kinds[key]

    def is_item(self, key):
        return self.kind(key) in self.items_def

    def label(self, key):
        """項目・登録簿の表示名。範囲外・削除済みはIDそのまま。"""
        if key not in self.nodes:
            return key
        if self.is_item(key):
            return f"{self.nodes[key]['title']}（{key}）"
        name = key.split(":", 1)[1]
        return f"{self.registries_def[self.kind(key)]['label']}：{name}"

    def state_label(self, key):
        if self.single:
            return "提示中"
        states = self.states.get(key, [])
        for state in STATES:
            if state in states:
                return state
        return states[0] if states else "変更対象外"

    def phase_label(self, key):
        for state in self.states.get(key, []):
            if state in PHASES:
                return state
        return None

    def state_labels(self, key):
        """表示用の状態。代表状態に、追加の印だけを続ける。

        工程は phase として別に出すため、ここには入れない。
        目次・バッジ・絞り込みはこの一覧でそろえる。
        """
        labels = [self.state_label(key)]
        labels += [mark for mark in STATE_MARKS
                   if mark in self.states.get(key, [])]
        return list(dict.fromkeys(labels))

    # --- 項目 -------------------------------------------------------
    def item(self, key):
        source = self.nodes[key]
        kind = self.kind(key)
        item = {"id": key, "type": TYPE_WORDS[kind], "title": source["title"],
                "domain": key.split("-")[1], "status": self.state_label(key)}
        if phase := self.phase_label(key):
            item["phase"] = phase
        item["state_labels"] = self.state_labels(key)
        description = source["description"]
        item["description"] = description
        summary = description.split("。")[0] + "。" if "。" in description else description
        if summary != description:
            item["summary"] = summary
        item["rationale"] = source["rationale"]
        for name in ("component", "owner", "tags", "open_questions",
                     "pending_confirmations", "uses_terms", "uses_params"):
            if source.get(name):
                item[name] = copy.deepcopy(source[name])
        upstream = [edge["target"] for edge in self.edges
                    if edge["source"] == key and self.is_item(edge["target"])]
        downstream = [edge["source"] for edge in self.edges
                      if edge["target"] == key and self.is_item(edge["source"])]
        item["links"] = {"upstream": list(dict.fromkeys(upstream)),
                         "downstream": list(dict.fromkeys(downstream))}
        # 関係の表示名は定義のラベルそのもの（満たす要件・実現する
        # 仕様など）を辺から引く。同じ相手への複数の関係は並べる。
        link_labels = {}
        for edge in self.edges:
            if edge["source"] == key and self.is_item(edge["target"]):
                labels = link_labels.setdefault(edge["target"], [])
                if edge["label"] not in labels:
                    labels.append(edge["label"])
        if link_labels:
            item["link_labels"] = link_labels
        owners = [report["unit"]["id"] for report in self.reports if key in report["targets"]]
        if owners:
            item["change_units"] = owners
        changed_by = [report["unit"]["id"] for report in self.reports if key in report["changed"]]
        if changed_by:
            item["changed_after_approval"] = (
                f"変更単位 {'、'.join(changed_by)} の承認後に変わりました。"
                "再承認が必要か確認してください。")
        self.body(item, kind, source)
        return item

    def body(self, item, kind, source):
        """種別ごとの欄を現行の欄名と形へ写す。"""
        def put(name, value):
            if value not in (None, "", []):
                item[name] = copy.deepcopy(value)

        def rows(name):
            return copy.deepcopy(source.get(name) or [])

        if kind == "REQ":
            for name in ("source", "priority", "category", "constraints",
                         "examples", "verification_method"):
                put(name, source.get(name))
        elif kind == "SPEC":
            for name in ("preconditions", "postconditions", "inputs", "outputs",
                         "exceptions", "verification_method"):
                put(name, source.get(name))
            rules = defaultdict(list)
            for rule in source["rules"]:
                rules[rule["pattern"]].append({"id": rule["id"], "text": rule["text"]})
            item["rules"] = dict(rules)
            put("error_codes", source.get("uses_errors"))
        elif kind == "TEST":
            for name in ("kind", "preconditions", "steps", "automation", "code_ref"):
                put(name, source.get(name))
        elif kind == "DEC":
            for name in ("context", "basis", "delegation", "decision",
                         "alternatives", "consequences"):
                put(name, source.get(name))
        elif kind == "POL":
            for name in ("scope", "policy", "exceptions", "reference"):
                put(name, source.get(name))
        elif kind == "SCR":
            put("screen_image", source.get("screen_image"))
            put("screen_image_reason", source.get("screen_image_reason"))
            put("elements", source.get("elements"))
            put("actions", source.get("actions"))
            transitions = []
            for action in source.get("actions", []):
                if not action.get("destination"):
                    continue
                on = action["action"]
                if action.get("condition"):
                    on += f"（{action['condition']}）"
                # 遷移先はIDのまま保持する。題名へ写すと同名の画面が
                # 図で1つの節点に潰れる。表示名は描画側がIDから引く。
                transitions.append({"on": on, "to": action["destination"]})
            put("transitions", transitions)
            put("uses_design", source.get("uses_design"))
        elif kind == "FLOW":
            steps = source["steps"]
            names = {row["id"]: f"{row['id']} {row['action']}" for row in steps}
            stages = []
            for index, row in enumerate(steps):
                detail = row["action"]
                refs = [self.label(row[name]) for name in ("screen", "spec") if row.get(name)]
                if refs:
                    detail += f"（{'、'.join(refs)}）"
                stage = {"name": names[row["id"]], "actor": row["actor"],
                         "description": detail}
                following = steps[index + 1]["id"] if index + 1 < len(steps) else None
                branches = []
                if row.get("next") and row["next"] != following:
                    branches.append({"condition": row.get("condition") or "次へ",
                                     "to": names.get(row["next"], row["next"])})
                elif row.get("condition"):
                    stage["handoff"] = row["condition"]
                explicit = [branch for branch in source.get("branches") or []
                            if branch["from"] == row["id"]]
                if explicit and not branches:
                    target = row.get("next") or following
                    branches.append({"condition": row.get("condition") or "次へ",
                                     "to": names.get(target, target) if target else "終了"})
                    stage.pop("handoff", None)
                for branch in explicit:
                    branches.append({"condition": branch["condition"],
                                     "to": names.get(branch["to"], branch["to"])
                                     if branch.get("to") else "終了"})
                if branches:
                    stage["branches"] = branches
                stages.append(stage)
            item["stages"] = stages
        elif kind == "STATE":
            entity = [link["id"] for link in source.get("upstream", [])
                      if link["relation"] == "entity"]
            put("entity", entity[0] if entity else None)
            # 状態は定義どおり名前・初期状態・終了状態の表で出す。
            item["states"] = rows("states")
            put("initial_state", next((row["name"] for row in source["states"]
                                       if row["initial"]), None))
            item["transitions"] = rows("transitions")
        elif kind == "IF":
            for name in ("kind", "participants", "protocol", "endpoint", "method",
                         "inputs", "outputs", "idempotency", "auth"):
                put(name, source.get(name))
            put("error_codes", source.get("uses_errors"))
        elif kind == "DATA":
            # 属性・列は定義の欄名と意味のまま渡す（必須とNULL可を
            # 入れ替えるような写像はしない）。
            item["attributes"] = rows("attributes")
            put("relationships", source.get("relationships"))
        elif kind == "PDATA":
            put("table", source.get("table"))
            item["columns"] = rows("columns")
            put("indexes", source.get("indexes"))
        elif kind == "PERM":
            put("roles", source.get("roles"))
            item["matrix"] = rows("matrix")
        elif kind == "DES":
            put("components", source.get("components"))
        elif kind == "DDES":
            put("modules", source.get("modules"))
            put("processing", source.get("processing"))
        elif kind == "NFR":
            put("category", source.get("category"))
            item["measures"] = rows("measures")
            put("metric_events", source.get("uses_metrics"))
            put("verification_method", source.get("verification_method"))
        elif kind == "JOB":
            put("job_dependencies",
                [{"job_ref": row["job"],
                  **({"condition": row["condition"]}
                     if row.get("condition") else {})}
                 for row in rows("dependencies")])
            for name in ("trigger", "schedule", "steps", "retry"):
                put(name, source.get(name))
            # 件数によらず一覧として渡す。1件だけ単一値にすると
            # 登録簿の展開と使っている項目の表示から外れる。
            put("uses_calendars", source.get("uses_calendars"))
            put("notification_events", source.get("uses_notifications"))
            put("log_events", source.get("uses_logs"))
            put("error_codes", source.get("uses_errors"))
        elif kind == "DEP":
            for name in ("environments", "components", "steps", "rollback"):
                put(name, source.get(name))
        elif kind == "OPS":
            put("trigger", source.get("trigger"))
            # 完了条件はテストの期待結果と欄名を分ける。
            put("steps", [{"actor": row["actor"], "action": row["action"],
                           "completion": row["expected"]}
                          for row in source.get("steps") or []])
            put("escalation", source.get("escalation"))
            put("log_events", source.get("uses_logs"))
            put("metric_events", source.get("uses_metrics"))
            put("notification_events", source.get("uses_notifications"))

    # --- 登録簿 -----------------------------------------------------
    def registry_row(self, kind, row):
        """登録簿の行を3.00の欄名と意味のまま渡す。

        重大度だけ選択肢の表示名へ直す。任意の値（パラメータや
        デザイントークンの値）はそのまま渡し、読みやすい整形は
        描画側がMarkdownとHTMLで共通に行う。
        """
        row = copy.deepcopy(row)
        if kind in ("errors", "logs"):
            row["severity"] = SEVERITY.get(row["severity"], row["severity"])
        return row

    def registries(self):
        result = {}
        meta = {}
        for kind, (name, section, key_field) in REGISTRIES.items():
            keys = [key for key in self.nodes if self.kind(key) == kind]
            if not keys:
                continue
            result[name] = {section: [self.registry_row(kind, self.nodes[key])
                                      for key in keys]}
            meta[name] = {}
            for key in keys:
                users = list(dict.fromkeys(
                    edge["source"] for edge in self.edges
                    if edge["target"] == key and self.is_item(edge["source"])))
                meta[name][key.split(":", 1)[1]] = {
                    "state": "、".join(self.state_labels(key)),
                    "users": users}
        return result, meta

    # --- プロジェクト設定 -------------------------------------------
    def project_data(self, items, registries):
        domains = sorted({key.split("-")[1] for key in self.nodes if self.is_item(key)})
        packs = [self.project.packs[name]["label"] for name in self.project.enabled]
        counts = {"項目": len(items),
                  "登録": sum(len(next(iter(data.values()))) for data in registries.values()),
                  "変更単位": len(self.reports) or (1 if self.delta else 0)}
        if self.single:
            scope_text = "承認依頼の対象とその上流だけを含みます。"
        else:
            names = self.project.config.get("domains", {})
            scope_text = (f"対象領域は{'、'.join(names.get(d, d) for d in domains) or 'なし'}、"
                          f"有効パックは{'、'.join(packs)}です。")
        enabled_kinds = [kind for kind in self.items_def
                         if self.project.pack_of[kind] in self.project.enabled]
        return {
            "project": {
                "title": self.project.config.get("title", "仕様書"),
                "purpose": self.project.config.get("purpose", "（未設定）"),
                "scope": scope_text,
            },
            "notice": "YAML正本から機械生成した仕様書です。"
                      "確認と承認はこの生成物で行い、編集はYAML正本で行います。",
            "domains": [{"id": domain, "title": self.project.config.get("domains", {}).get(domain, domain)} for domain in domains],
            "review_policy": {"audience": self.project.config["review_policy"]},
            "id_rules": {"format": "<種別>-<ドメイン>-<3桁連番>", "types": enabled_kinds},
            "statuses": [state for state in STATES
                         if any(state in self.state_labels(key)
                                for key in self.nodes)],
            "packs": packs,
            "counts": counts,
            "requirements": [key for key in self.nodes
                             if self.is_item(key) and self.kind(key) == "REQ"],
        }

    # --- 変更提案 ---------------------------------------------------
    def target_rows(self, targets):
        return [{"operation": OPERATIONS[operation], "key": key, "label": self.label(key)}
                for operation in OPERATIONS for key in targets[operation]]

    def impact_rows(self, unit):
        known = {report["unit"]["id"] for report in self.reports}
        rows = []
        for key in unit["impact_candidates"]:
            decision = unit["impact_decisions"].get(key, {})
            action = {"include": "含める", "defer": "見送り"}.get(
                decision.get("action"), "判断待ち")
            if decision and decision["basis"] != unit["impact_basis"].get(key):
                action += "（要再確認）"
            if key in unit.get("impact_removed", {}):
                action += f"（{unit['impact_removed'][key]}）"
            successor = decision.get("successor")
            rows.append({"key": key, "label": self.label(key), "action": action,
                         "reason": decision.get("reason", "—"),
                         "successor": successor,
                         "successor_stem": change_stem(successor)
                         if successor in known else None})
        return rows

    def intake_rows(self, unit):
        status = {"pending": "未対応", "mapped": "対応済み",
                  "out_of_scope": "対象外", "unconfirmed": "未確認"}
        return [{"path": summary["path"], "confirmed": summary["confirmed"],
                 "judgments": [{"topic": j["topic"], "resolved": j["resolved"]}
                               for j in summary["judgments"]],
                 "entries": [{"locator": entry["locator"],
                              "status": status[entry["status"]],
                              "items": [self.label(key) for key in entry.get("items", [])],
                              "keys": list(entry.get("items", []))}
                             for entry in summary["entries"]]}
                for summary in unit["intake"]]

    def bugfix_details(self, data):
        if data.get("kind") != "bugfix":
            return {}
        reproduction = data["reproduction"]
        sections = {"症状": data["symptom"], "再現手順": reproduction["steps"]}
        if "test" in reproduction:
            sections["再現テスト"] = reproduction["test"]
        if "actual" in reproduction:
            sections["修正前の結果"] = reproduction["actual"]
        return {"bugfix": sections}

    def change_data(self, report):
        unit, change = report["unit"], report["change"]
        proposal = unit.get("proposal", change["proposal"])
        state = report["state"]
        # 生成物には読者向けの案内だけを渡す。工程の作業指示はCLIが扱う。
        guide = None
        if state == "承認待ち":
            guide = REVIEW_GUIDE
        elif state == "提示待ち":
            action = "再提示" if report["shown"] else "提示"
            guide = f"現在の版の差分と詳細の{action}をお待ちください。"
        elif state == "承認前" and REREVIEW_ACTION in unit["next_actions"]:
            guide = "現在の版の再レビューをお待ちください。"
        elif state == "承認前":
            guide = "変更内容と影響範囲を確認してください。"
        elif state == "承認済み":
            guide = "承認した内容と実装を照らし合わせてください。"
        return {
            "id": unit["id"], "stem": change_stem(unit["id"]),
            "proposal": proposal,
            **self.bugfix_details(unit),
            "proposal_label": "修正後の動作" if unit.get("kind") == "bugfix" else (
                "受入条件（変更提案）" if "proposal" in unit else "提案内容"),
            "preserved_behaviors": list(unit.get(
                "preserved_behaviors", change.get("preserved_behaviors") or [])),
            "route": route_view(unit.get("route")),
            "kind": CHANGE_KINDS[unit.get("kind", change["kind"])],
            "phase": unit["phase"], "state": report["state"],
            "approval_notice": approval_notice(report),
            "base_label": base_label(change),
            "guide": guide,
            **({"withdrawal": {k: unit["withdrawal"][k] for k in ("actor", "at", "reason")}}
               if "withdrawal" in unit else {}),
            "targets": self.target_rows(change["targets"]),
            "references": copy.deepcopy(change["references"]),
            "impacts": self.impact_rows(unit),
            "stop_reasons": [reader_stop_reason(reason) for reason in unit["stop_reasons"]],
            "intake": self.intake_rows(unit),
        }

    def delta_change(self):
        delta = self.delta
        proposal = delta.get("proposal", "")
        return {
            "id": delta["change_id"], "stem": change_stem(delta["change_id"]),
            "proposal": proposal,
            **self.bugfix_details(delta),
            "proposal_label": "修正後の動作" if delta.get("kind") == "bugfix" else (
                "受入条件（変更提案）" if "proposal" in delta else "提案内容"),
            "preserved_behaviors": list(delta.get("preserved_behaviors") or []),
            "route": route_view(delta.get("route")),
            "kind": CHANGE_KINDS[delta.get("kind", "change")], "phase": "承認", "state": "承認待ち",
            "base_label": base_label(delta),
            "guide": REVIEW_GUIDE,
            "targets": self.target_rows(delta["targets"]),
            "references": [], "impacts": [],
            "stop_reasons": [], "intake": [],
        }

    def questions(self):
        # 取り込みの論点は変更提案へのリンクで代表し、元の質問文は各項目に残す。
        grouped = set()
        intake_items = set()
        for report in self.reports:
            unit = report["unit"]
            intake = unit["intake"]
            if intake:
                texts = set(report["questions"])
                texts.update(text for text, topic in question_topics(intake).items() if topic in report["questions"])
                checked = self.project.scope(report["change"]) | set(unit["impact_candidates"])
                intake_items.update(checked)
                grouped.update((key, text) for key in checked for text in texts)
        rows = [{"kind": "item", "id": key, "label": self.label(key), "text": question}
                for key, item in self.nodes.items() if self.is_item(key)
                for question in item.get("open_questions", []) if (key, question) not in grouped]
        for report in self.reports:
            ident = report["unit"]["id"]
            # 同じ論点でも、未解決の判断事項ごとに解決記録が必要な場合は内訳を示す。
            digests = defaultdict(set)
            for summary in report["unit"]["intake"]:
                for judgment in summary["judgments"]:
                    if not judgment["resolved"]:
                        digests[judgment["topic"]].add(judgment["digest"])
            for question in report["questions"]:
                count = len(digests[question])
                text = f"{question}（判断事項{count}件）" if count > 1 else question
                rows.append({"kind": "change", "id": ident, "stem": change_stem(ident),
                             "label": f"変更提案　{ident}", "text": text})
        seen = set()
        result = []
        for row in rows:
            source = None if row["kind"] == "item" and row["id"] in intake_items else row["id"]
            marker = (row["kind"], source, row["text"])
            if marker not in seen:
                seen.add(marker)
                result.append(row)
        return result

    def confirmations(self):
        rows = [{"kind": "change", "id": ident, "stem": change_stem(ident), "text": topic}
                for ident, topics in self.project.change_confirmations.items()
                if self.delta is None or ident == self.delta["change_id"]
                for topic in topics]
        if not self.single:
            rows.extend({"kind": "item", "id": key, "label": self.label(key), "text": topic}
                        for key, topic in sorted(self.project.impact_confirmations) if self.is_item(key))
        return rows

    def decisions(self):
        result = {"agreed": [], "delegated": []}
        seen = set()

        def decide(basis, source, text, note):
            if text not in seen:
                seen.add(text)
                result[basis].append({**source, "text": text, "note": note})

        for key in sorted(self.nodes):
            if self.is_item(key) and self.kind(key) == "DEC":
                item = self.nodes[key]
                decide(item["basis"], {"kind": "item", "id": key, "label": self.label(key)},
                       item["decision"], item.get("delegation", "—"))
        for report in self.reports:
            if report["state"] == "取り下げ":
                continue
            source = {"kind": "change", "id": report["unit"]["id"],
                      "stem": change_stem(report["unit"]["id"]),
                      "label": f"変更提案　{report['unit']['id']}"}
            latest = {}
            for row in report["records"]:
                if row["type"] == "interview":
                    for text in row["agreed"]:
                        decide("agreed", source, text, "—")
                elif row["type"] == "decision":
                    latest[row["topic"]] = row
            for row in latest.values():
                if row["outcome"] != "deferred":
                    basis = "delegated" if row["outcome"] == "delegated" else "agreed"
                    decide(basis, source, row["topic"], row["reason"])
        return result

    def coverage_rows(self):
        if self.single:
            # 承認依頼の詳細は対象と上流だけを含むが、TESTの接続は
            # 範囲外の既存TESTも含めた全体で判定する。範囲内だけを
            # 見ると、接続済みの項目が「TEST未接続」と誤表示される。
            rows = []
            for key in sorted(self.nodes):
                if not self.is_item(key) or self.kind(key) == "TEST":
                    continue
                tests = sorted(
                    row["id"] for row in self.project.paths(key, "downstream")
                    if self.project.kinds.get(row["id"]) == "TEST")
                rows.append({
                    "id": key, "label": self.label(key),
                    "state": "接続あり" if tests else "TEST未接続",
                    "tests": [{"id": test,
                               "label": f"{self.project.nodes[test]['title']}（{test}）"}
                              for test in tests],
                    "removed": []})
            return rows
        return [{"id": key, "label": self.label(key), "state": label,
                 "tests": [{"id": test, "label": self.label(test)} for test in tests],
                 "removed": list(removed)}
                for key, label, tests, removed in coverage(
                    self.project, self.nodes, self.states, self.reports)]

    def field_label(self, key, field):
        kind = key.split(":", 1)[0] if ":" in key else key.split("-", 1)[0]
        definition = self.items_def.get(kind) or self.registries_def.get(kind)
        if not definition:
            return field
        fields = definition["fields"]
        if kind in self.registries_def:
            fields = next(iter(fields.values()))["columns"]
        return fields.get(field, {}).get("label", field)

    def digest_data(self, coverage_rows):
        if self.delta is not None:
            delta = self.delta
            changes = []
            for entry in delta["changes"]:
                before, after = entry["before"] or {}, entry["after"] or {}
                fields = [self.field_label(entry["id"], name)
                          for name in sorted(before.keys() | after.keys())
                          if digest(before.get(name)) != digest(after.get(name))]
                if "image_change" in entry and before.get("screen_image") == after.get("screen_image"):
                    fields.append(self.field_label(entry["id"], "screen_image"))
                changes.append({"action": entry["action"], "key": entry["id"],
                                "label": self.label(entry["id"]), "fields": fields})
            return {"delta": True, "change_id": delta["change_id"],
                    "base_label": base_label(delta),
                    "setting_changes": delta.get("setting_changes"),
                    "proposal": delta.get("proposal"),
                    **self.bugfix_details(delta),
                    "preserved_behaviors": list(delta.get("preserved_behaviors") or []),
                    "route": route_view(delta.get("route")),
                    "targets": self.target_rows(delta["targets"]),
                    "changes": changes, "questions": self.questions(), "confirmations": self.confirmations(),
                    "approval_guide": list(APPROVAL_GUIDE)}
        waiting = [report for report in self.reports if report["state"] == "承認待ち"]
        before_first_presentation = any(
            report["shown"] is None and report["state"] in ("承認前", "提示待ち")
            for report in self.reports)
        changed_keys = sorted({key for report in self.reports for key in report["changed"]})
        questions = self.questions()
        counts = Counter(row["state"] for row in coverage_rows)
        return {
            "delta": False,
            "waiting_hint": ("初回の承認依頼は提示後にここに表示されます。"
                             if before_first_presentation and not waiting else ""),
            "waiting": [{"id": report["unit"]["id"],
                         "stem": change_stem(report["unit"]["id"]),
                         "proposal": report["unit"].get(
                             "proposal", report["change"]["proposal"]),
                         "preserved_behaviors": list(report["unit"].get(
                             "preserved_behaviors",
                             report["change"].get("preserved_behaviors") or [])),
                         "route": route_view(report["unit"].get("route")),
                         "phase": report["unit"]["phase"], "guide": REVIEW_GUIDE}
                        for report in waiting],
            "questions": questions,
            "confirmations": self.confirmations(),
            "changed": [{"key": key, "label": self.label(key),
                         "changes": [{"id": report["unit"]["id"],
                                      "stem": change_stem(report["unit"]["id"])}
                                     for report in self.reports if key in report["changed"]],
                         "state": "変更" if key in self.nodes else "削除"}
                        for key in changed_keys],
            "decisions": self.decisions(),
            "targets": [{"id": report["unit"]["id"],
                         "stem": change_stem(report["unit"]["id"]),
                         "state": report["state"],
                         "approval_notice": approval_notice(report),
                         "targets": [self.label(key) for key in sorted(report["targets"])],
                         "target_keys": sorted(report["targets"]),
                         "impacts": [self.label(key)
                                     for key in report["unit"]["impact_candidates"]],
                         "impact_keys": list(report["unit"]["impact_candidates"])}
                        for report in self.reports
                        if report["state"] not in ("完了", "承認済み", "取り下げ")],
            "approval_guide": list(APPROVAL_GUIDE),
            "coverage_counts": {label: counts[label] for label in COVERAGE_LABELS},
        }

    def convert(self):
        items = [self.item(key) for key in self.nodes if self.is_item(key)]
        registries, registry_meta = self.registries()
        coverage_rows = self.coverage_rows()
        changes = ([self.delta_change()] if self.delta is not None
                   else [self.change_data(report) for report in self.reports])
        paths = []
        seen_paths = set()
        for key in sorted(self.nodes):
            for row in self.project.paths(key, "downstream"):
                if row["id"] not in self.nodes:
                    continue
                marker = tuple(row["path"])
                if marker in seen_paths:
                    continue
                seen_paths.add(marker)
                paths.append({"distance": row["kind"],
                              "path": [{"key": step, "label": self.label(step),
                                        "item": step in self.nodes
                                        and self.is_item(step)}
                                       for step in row["path"]]})
        paths.sort(key=lambda row: (row["distance"] != "直接",
                                    [step["key"] for step in row["path"]]))
        project = self.project_data(items, registries)
        labels = {kind: definition["label"] for kind, definition in self.items_def.items()}
        images = {self.nodes[key]["screen_image"]: self.project.images[key]
                  for key in self.nodes if key in self.project.images}
        return {
            "single": self.single,
            "items": items,
            "registries": registries,
            "glossary_columns": glossary_columns(self.registries_def),
            "registry_meta": registry_meta,
            "project": project,
            "overview": overview(project["project"], items, labels),
            "images": images,
            "changes": changes,
            "digest": self.digest_data(coverage_rows),
            "coverage": coverage_rows,
            "edges": [{"source": edge["source"], "source_label": self.label(edge["source"]),
                       "label": edge["label"], "target": edge["target"],
                       "target_label": self.label(edge["target"]),
                       "target_item": self.is_item(edge["target"]),
                       "target_registry": REGISTRIES[self.kind(edge["target"])][0]
                       if not self.is_item(edge["target"]) else None,
                       "target_key": edge["target"].split(":", 1)[1]
                       if not self.is_item(edge["target"]) else None}
                      for edge in self.edges],
            "paths": paths,
        }


def convert(project, revision, units, scope=None, delta=None):
    # 呼び出し側の版はCLIの照合に使う。描画用のデータは表示内容から組み立てる。
    return Converter(project, units, scope, delta).convert()
