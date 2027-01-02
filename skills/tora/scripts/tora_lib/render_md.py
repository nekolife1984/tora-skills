"""項目別Markdownとプロジェクト共通ページを描画する。

現行版 tora-build の build.py をコピーし、入力の継ぎ目を作ったもの。
ファイル入出力・検証ゲート・全体状態の初期化は取り除き、変換層
（legacy.py）が組み立てた items / project / registries / changes 等を
受け取って {path: content} を返す。項目ページの構成、表の作り方、
図と読み方、登録簿の展開、目次の工夫は現行版のものを保つ。
確認ダイジェスト・トレーサビリティ対応表・繋がり図・変更提案の
判定は3.00の意味で変換層が組み立て、ここでは同じ見せ方で描く。
"""
from collections import Counter
from html import escape
import os
import pathlib
import re

from .diagrams import DATA_DIAGRAM_NOTE, clean_label, merge_edges, wrap_labels
from .images import asset_name, data_uri, image_mime
from .legacy import COVERAGE_GUIDE, OUTSIDE_CHANGE_GUIDE, SCOPE_COVERAGE_GUIDE, glossary_columns
from .project import BARE_URL_PATTERN, term_pattern
from .revision import OVERVIEW_LABELS


HEADER = "<!-- TORA build -->"

# 描画のたびに render_markdown が初期化する全体状態。現行版の
# モジュール全体状態の扱いを、入力データからの初期化に整理した。
items: dict = {}
item_dirs: dict = {}
_registries: dict = {}
_registry_meta: dict = {}
_proj: dict = {}
_reading_start: list = []
_comp_ids: list = []
_overview_rel = None
_APPENDICES: list = []
_data: dict = {}
_files: dict = {}
_dirs: set = set()


class _VPath:
    """生成先をメモリ上に置くための仮想パス。

    現行版の書き手が使う mkdir / exists / write_text / parent と
    os.path.relpath だけを支え、実ファイルには触らない。
    """

    def __init__(self, path):
        self._path = pathlib.PurePosixPath(path)

    def __truediv__(self, other):
        return _VPath(self._path / pathlib.PurePosixPath(os.fspath(other)))

    @property
    def parent(self):
        return _VPath(self._path.parent)

    @property
    def name(self):
        return self._path.name

    def as_posix(self):
        return self._path.as_posix()

    def __fspath__(self):
        return self.as_posix()

    def __str__(self):
        return self.as_posix()

    def __repr__(self):
        return f"_VPath({self.as_posix()!r})"

    def __eq__(self, other):
        return isinstance(other, _VPath) and self._path == other._path

    def __hash__(self):
        return hash(self._path)

    def mkdir(self, parents=False, exist_ok=False):
        _dirs.add(self.as_posix())

    def exists(self):
        path = self.as_posix()
        if path in _files or path in _dirs:
            return True
        # 登録簿とプロジェクト設定の有無は変換済みデータで判定する。
        name = self.name
        if name == "project.yaml":
            return bool(_proj)
        return name[:-5] in _registries if name.endswith(".yaml") else False

    def write_text(self, text, encoding="utf-8"):
        _files[self.as_posix()] = text


def _pfile(name):
    return _VPath(f"specs/yaml/_project/{name}")


def _registry(fname, key):
    """変換済み登録簿の一覧を返す。無い登録簿は空。"""
    return list(_registries.get(fname[:-5], {}).get(key) or [])


def _value_lines(v, key, indent):
    pad = " " * indent
    if isinstance(v, list):
        if v and all(isinstance(e, dict) for e in v):
            t = _table_for(v, key)
            if t is not None:
                return [pad + ln if ln else ln for ln in t.split("\n")]
            out = []
            for e in v:
                out += _row_lines(e, key, indent)
            return out
        return [f"{pad}- {vlabel(key, e)}" for e in v]
    out = []
    for kk, vv in v.items():
        if isinstance(vv, (list, dict)) and vv:
            out.append(f"{pad}- {label(kk, key)}:")
            out += _value_lines(vv, kk, indent + 2)
        else:
            out.append(f"{pad}- {label(kk, key)}: {vlabel(kk, vv)}")
    return out


def _row_lines(x, key, indent=0):
    pad = " " * indent
    items = list(x.items())
    k0, v0 = items[0]
    lines = []
    if isinstance(v0, (list, dict)) and v0:
        lines.append(f"{pad}- {label(k0, key)}:")
        lines += _value_lines(v0, k0, indent + 2)
    else:
        lines.append(f"{pad}- {label(k0, key)}: {vlabel(k0, v0)}")
    for k, val in items[1:]:
        if isinstance(val, (list, dict)) and val:
            lines.append(f"{pad}  - {label(k, key)}:")
            lines += _value_lines(val, k, indent + 4)
        else:
            lines.append(f"{pad}  - {label(k, key)}: {vlabel(k, val)}")
    return lines


def fmt_value(v, key=None, _block=False):
    if isinstance(v, list):
        if not v: return "(なし)"
        if all(isinstance(x, dict) for x in v):
            t = _table_for(v, key) if _block else None
            if t is not None:
                return t
            if _block:
                out = []
                for x in v:
                    out += _row_lines(x, key)
                return "\n".join(out)
            lines = []
            for x in v:
                lines.append("- " + ", ".join(f"{label(k, key)}: {vlabel(k, val)}" for k, val in x.items()))
            return "\n".join(lines)
        if _block:
            return "\n".join("- " + str(vlabel(key, x)) for x in v)
        return "、".join(str(vlabel(key, x)) for x in v)
    if isinstance(v, dict):
        if any(isinstance(val, (list, dict)) for val in v.values()):
            lines = []
            for k, val in v.items():
                if isinstance(val, list) and val and isinstance(val[0], dict):
                    t = _table_for(val, k) if _block else None
                    if t is not None:
                        lines += [f"- {label(k, key)}:", "", t]
                    elif _block:
                        lines.append(f"- {label(k, key)}:")
                        for x in val:
                            lines += _row_lines(x, k, 2)
                    else:
                        lines.append(f"- {label(k, key)}:")
                        for x in val:
                            lines.append("  - " + ", ".join(f"{label(kk, k)}: {vlabel(kk, vv)}" for kk, vv in x.items()))
                elif _block and isinstance(val, (list, dict)) and val:
                    lines.append(f"- {label(k, key)}:")
                    lines += _value_lines(val, k, 2)
                else:
                    lines.append(f"- {label(k, key)}: {vlabel(k, val)}")
            return "\n".join(lines)
        if _block:
            return "\n".join(f"- {label(k, key)}: {vlabel(k, val)}" for k, val in v.items())
        return ", ".join(f"{label(k, key)}: {vlabel(k, val)}" for k, val in v.items())
    return str(vlabel(key, v))


# --- Japanese labels for human-facing Markdown ---
FIELD_LABELS = {
    "id": "ID", "type": "種類", "title": "タイトル", "domain": "ドメイン",
    "component": "構成要素", "status": "状態", "phase": "工程", "version": "版", "owner": "担当",
    "created": "作成日", "updated": "更新日", "tags": "タグ", "description": "概要",
    "change_units": "変更単位", "changed_after_approval": "承認後の確認", "basis": "決定の区分", "delegation": "委任された範囲",
    "elements": "画面要素", "modules": "モジュール", "processing": "処理の詳細", "relationships": "関係", "final_states": "終了状態",
    "uses_terms": "用語", "uses_design": "デザイントークン", "uses_calendars": "カレンダー", "artifact": "成果物",
    "environment": "環境", "cardinality": "多重度", "key": "キー", "nullable": "NULL可", "destination": "遷移先", "confirm": "確認すること",
    "rationale": "理由", "source": "発生源", "priority": "優先度", "category": "分類", "verification_method": "確認方法", "tech_stack": "技術スタック", "design_rules": "デザインの決まり", "screen_rules": "画面の決まり", "display": "表示", "appearance": "見た目", "scope": "適用範囲", "policy": "方針の本文", "reference": "参照先", "directories": "フォルダ構成", "layers": "層構成", "classes": "クラス構成",
    "responsibility": "責務", "depends_on": "依存先", "args": "引数", "returns": "戻り値",
    "constraints": "制約", "acceptance": "受け入れ条件", "acceptance_refs": "受け入れ条件の参照先",
    "actors": "関係者", "preconditions": "前提条件", "postconditions": "事後条件", "invariants": "不変条件", "open_questions": "未決事項", "pending_confirmations": "確認待ち", "what": "確認内容", "evidence": "必要な証拠", "blocks": "停止する工程", "how": "検証方法", "fallback": "失敗時の扱い", "due": "期限",
    "suspect": "要再確認", "upstream_item": "変更された上流", "since": "付いた日", "via": "起点",
    "flow": "処理の流れ", "rules": "振る舞い", "exceptions": "例外",
    "verification_note": "確認の補足",
    "fields": "項目", "attributes": "属性", "validations": "入力チェック",
    "method": "メソッド", "path": "パス", "request": "リクエスト", "response": "レスポンス",
    "errors": "エラー", "metrics": "指標", "level": "詳細度", "approach": "方式",
    "structure": "構成", "context": "背景", "decision": "決定内容",
    "alternatives": "見送り案", "consequences": "影響", "steps": "手順", "expected": "期待結果", "given": "前提", "when": "契機", "then": "結果",
    "name": "名前", "label": "ラベル", "control": "入力部品", "required": "必須", "default": "既定値", "example": "例", "format": "形式",
    "measurement": "測定方法", "threshold": "目標値", "measures": "測定", "indicator": "指標", "goal": "目標値",
    "condition": "条件",
    "message": "メッセージ", "code": "コード", "handling": "対応",
    "behavior": "振る舞い", "notes": "備考", "kind": "種類", "unit": "単位", "range": "範囲",
    "pattern": "パターン", "length": "長さ", "properties": "プロパティ", "schema": "スキーマ",
    "min": "最小", "max": "最大", "min_length": "最小文字数", "max_length": "最大文字数", "constraint": "制約",
    "endpoint": "接続先", "auth": "認証方式", "summary": "概要", "operation": "操作内容",
    "item": "項目", "before": "変更前", "after": "変更後",
    "criterion": "変えない振る舞い", "note": "備考",
    "hops": "ホップ数", "disposition": "扱い", "impact_direction": "方向",
    "data_type": "データ型", "value": "値", "unique": "一意", "metric": "指標", "body": "本文",
    "content_type": "コンテンツタイプ", "automation": "自動化", "components": "構成要素",
    "decisions": "関連する決定", "examples": "具体例", "functions": "機能", "inputs": "入力",
    "messages": "メッセージ", "outputs": "出力", "protocol": "通信方式", "retention": "保持期間",
    "description_ref": "説明の参照先", "error_codes": "エラー", "log_events": "ログ", "metric_events": "計測指標", "notification_events": "通知", "notifications": "通知", "channel": "通知手段", "target_scope": "対象範囲", "cutoff": "締め境界", "reprocess_input": "再処理時に使う入力", "zero_handling": "0件のときの扱い", "rerun": "再実行", "resume_unit": "再開単位", "output_handling": "再実行時の出力の扱い", "completion_check": "業務上の完了判定", "refs": "照合先", "criteria": "照合内容", "on_mismatch": "差異があるときの扱い", "job_dependencies": "依存ジョブ", "job_ref": "先行ジョブ", "channels": "配布経路", "platform": "プラットフォーム", "store_review": "審査", "availability": "取得開始", "rollout": "段階公開", "recovery": "停止後の回復策", "os_permissions": "OS のアクセス許可", "permission_kind": "許可の種類", "request_trigger": "要求する契機", "permission_scope": "許可範囲", "when_denied": "拒否・限定許可時の操作", "recheck_trigger": "再判定の契機", "device_storage": "端末保存", "migration": "旧版からの移行", "restore": "復元", "erasure": "消去対象", "table_refs": "参照する表", "ref": "参照先", "fixed_at": "版の確定時点", "table_version": "表の版", "applied_versions": "適用版", "subject": "対象", "client_version": "クライアント版", "server_version": "サーバー版", "content_version": "コンテンツ版", "audience": "適用対象者", "period": "適用期間", "granted_handling": "配布済みの扱い", "save_format": "セーブ形式", "format_version": "形式の版", "readable_versions": "読める版", "written_version": "書き込む版", "realtime": "リアルタイム同期", "decider": "確定主体", "tick": "ティック", "late_arrival": "遅着時の扱い", "resync": "再同期の条件", "entity": "対象エンティティ",
    "initial_state": "初期状態", "states": "状態", "transitions": "遷移", "from": "遷移元", "to": "遷移先", "on": "操作",
    "start_condition": "開始条件", "end_condition": "終了条件", "stages": "手順", "stage": "手順", "actor": "担当", "handoff": "条件",
    "targets": "対象", "promotion_path": "昇格経路", "env_differences": "環境別の差分", "release_strategy": "リリース方式", "gate": "進行・停止条件",
    "rollback": "切り戻し", "completion": "完了条件", "rollback_boundary": "切り戻しの境界",
    "participants": "参加者", "system": "外部システム", "system_id": "システムID", "provider": "提供組織", "owner_dept": "責任部署",
    "contact": "窓口", "contract_ref": "契約・SLA参照",
    "authority": "正本と訂正経路", "system_ref": "正本システム", "write_via_ref": "訂正を受け付ける項目",
    "delivery": "配送の保証", "sequence": "順序", "duplicates": "重複の扱い", "resend": "再送",
    "idempotency_key": "冪等キー",
    "mapping": "項目対応", "source_ref": "送信側データ", "target_ref": "受信側データ", "key_fields": "照合キー", "conversion": "変換規則",
    "unmatched": "未対応の扱い", "multiple": "多重一致の扱い",
    "lifecycle": "契約の状態と期間", "contract_version": "契約バージョン", "valid_from": "適用開始日", "valid_until": "終了日",
    "successor_ref": "後継インターフェース",
    "environments": "環境", "trigger_condition": "開始・観測条件", "responders": "担当・通知先", "prerequisites": "前提と必要権限",
    "escalation": "エスカレーション", "verifiable": "検証対象", "action": "操作", "confirm": "確認すること",
    "trigger": "契機", "conditions": "条件", "actions": "操作", "schedule": "スケジュール",
    "idempotency": "冪等性", "retry": "再試行", "failure_handling": "失敗時の扱い", "max_attempts": "最大試行回数",
    "interval": "間隔", "timeout_minutes": "タイムアウト（分）", "input": "入力", "output": "出力", "uses_params": "パラメータ", "matrix": "権限表",
    "rule": "規則", "values": "値", "text": "内容", "calls": "呼び出し先", "columns": "対象列", "option": "案", "rejected_reason": "見送り理由",
    "roles": "役割", "role": "役割", "effect": "判定", "target": "対象", "layer": "層", "table": "表名", "column": "列",
    "physical_type": "物理型", "indexes": "索引", "primary_key": "主キー", "technology": "技術", "initial": "初期状態", "final": "終了状態", "encoding": "文字コード",
    "delimiter": "区切り文字", "line_ending": "改行コード", "header": "ヘッダー", "trailer": "トレーラー",
    "file_name_pattern": "ファイル名パターン", "location": "配置場所", "records": "レコード定義",
    "engine": "DBエンジン", "position": "桁位置", "direction": "入出力", "timing": "受け渡し",
    "acceptance_criteria": "受け入れ条件", "aliases": "別名", "applicability": "適用方針", "audit": "監査",
    "background": "背景", "binding": "拘束範囲", "branches": "分岐", "calendar_id": "カレンダーID", "calendars": "カレンダー",
    "change": "変更", "changes": "変更提案", "children": "子項目", "code_dir": "コードフォルダ", "code_ref": "テストコードの参照", "common_fields": "共通項目",
    "component_labels": "コンポーネント表示名", "contract": "契約", "counting": "数え方", "definition": "定義", "domains": "ドメイン",
    "downstream": "下流", "elements": "画面要素", "event": "イベント", "file": "ファイル", "holidays": "休日",
    "http_status": "HTTPステータス", "id_rules": "ID規則", "implementation": "実装", "impacts": "影響", "items": "項目",
    "screen_image": "画面イメージ", "screen_image_reason": "画面イメージを省略する理由", "layout": "レイアウト", "link_type": "リンク種別", "link_types": "リンク種別", "links": "リンク", "logs": "ログ",
    "meaning": "意味", "openapi_ref": "OpenAPI参照先", "out_of_scope": "対象外", "overview_image": "概要画像",
    "parameters": "パラメータ", "profile": "プロファイル", "project": "プロジェクト", "purpose": "目的", "reason": "理由",
    "reason_kind": "理由の種別", "reuse": "再利用", "review_policy": "レビュー方針", "audience": "利用者範囲", "severity": "重大度", "statuses": "状態の語彙", "systems": "システム",
    "aggregation": "集計方法", "business_days": "営業日の規則", "timezone": "タイムゾーン", "usage": "使い方",
    "remedy": "対処", "recipient": "宛先", "events": "ログイベント",
    "tables": "テーブル", "term": "用語", "terms": "用語", "test_command": "テストコマンド", "tokens": "トークン",
    "types": "種別", "unchanged": "変えないもの", "upstream": "上位", "valid_to": "終了日",
}
VALUE_LABELS = {
    # 種別名と選択肢の表示名は3.00定義のラベルに合わせる。
    "type": {"requirement": "要件", "specification": "仕様", "flow": "フロー",
             "screen": "画面", "interface": "インターフェース",
             "data": "論理データ", "physical-data": "物理データ",
             "nonfunctional": "非機能要件", "permission": "権限",
             "state": "状態遷移", "job": "ジョブ", "deployment": "配備",
             "operation": "運用", "policy": "方針", "design": "設計",
             "detailed-design": "詳細設計", "decision": "決定記録",
             "test": "テスト"},
    "priority": {"must": "必須", "should": "推奨", "could": "任意"},
    "verification_method": {"test": "テスト", "inspection": "点検",
                            "analysis": "分析", "demonstration": "実演", "unverifiable": "検証できない"},
    "kind": {"api": "API", "file": "ファイル", "message": "メッセージ",
             "other": "その他", "acceptance": "受入", "regression": "回帰",
             "unit": "単体", "integration": "結合"},
    "pattern": {"ubiquitous": "常時", "event-driven": "契機",
                "state-driven": "状態", "optional": "任意",
                "unwanted": "異常", "plain": "その他"},
    "effect": {"allow": "許可", "deny": "拒否"},
    "category": {"performance": "性能", "availability": "可用性",
                 "security": "セキュリティ", "maintainability": "保守性",
                 "other": "その他"},
    "basis": {"agreed": "決まったこと", "delegated": "おまかせで決めたこと"},
    "severity": {"info": "情報", "warning": "警告", "error": "エラー",
                 "critical": "重大"},
    "automation": {"not_yet": "未実施", "automated": "自動化済み",
                   "not_applicable": "対象外"},
    "audience": {"personal": "個人", "limited": "限定", "public": "公開"},
}
TYPE_CODE_LABELS = {"REQ": "要件", "SPEC": "仕様", "FLOW": "フロー",
                    "SCR": "画面", "IF": "インターフェース",
                    "DATA": "論理データ", "PDATA": "物理データ",
                    "NFR": "非機能要件", "PERM": "権限", "STATE": "状態遷移",
                    "JOB": "ジョブ", "DEP": "配備", "OPS": "運用",
                    "DES": "設計", "DDES": "詳細設計", "DEC": "決定記録",
                    "TEST": "テスト", "POL": "方針"}
def type_code_label(code):
    name = TYPE_CODE_LABELS.get(str(code))
    return f"{name}（{code}）" if name else str(code)
# 種別ごとの見出しの上書き。同じ欄名でも種別で意味が違うものだけ。
TYPE_FIELD_LABELS = {
    "specification": {"verification_method": "確認方法（既定）"},
    "screen": {"transitions": "画面遷移"},
    "policy": {"reference": "外部文書"},
    "test": {"kind": "テストの種類"},
    "physical-data": {"columns": "列"},
}
# 入れ子の列名の上書き（親の欄で意味が決まるもの）。
NESTED_FIELD_LABELS = {
    "rules": {"id": "規則ID", "text": "規則"},
    "inputs": {"rule": "制約"},
    "relationships": {"target": "相手"},
    "attributes": {"reference": "参照先"},
    "transitions": {"action": "動作"},
    "measures": {"method": "測定方法"},
    "indexes": {"columns": "対象列"},
}
def label(key, parent=None, itype=None):
    if key is True:
        key = "on"  # YAML reads the screen-transition key `on` as boolean True
    if parent is None and itype and key in TYPE_FIELD_LABELS.get(itype, {}):
        return TYPE_FIELD_LABELS[itype][key]
    if parent in NESTED_FIELD_LABELS and key in NESTED_FIELD_LABELS[parent]:
        return NESTED_FIELD_LABELS[parent][key]
    if key == "type" and parent in ("attributes", "columns", "inputs",
                                    "outputs"):
        return "型"
    return FIELD_LABELS.get(key, key)
def vlabel(key, v):
    if isinstance(v, bool):
        return "はい" if v else "いいえ"
    if isinstance(v, (list, dict)):
        return fmt_value(v, key)
    return VALUE_LABELS.get(key, {}).get(v, v)


# --- Table rendering for fixed-shape lists of dicts -----------------------
# Lists whose rows all share a known key set read better as tables than as
# comma-joined bullets: field definitions, state transitions, interface
# responses and participants, specification inputs/outputs/exceptions,
# test and operation steps, metrics, screen messages and actions, indexes,
# tech stacks, deployment stages, decision alternatives, flow stages,
# screen transitions, design classes/layers and components, job
# dependencies, table references, specification rules, and the
# permission matrix (as a target x role pivot). Any other shape keeps
# the bullet rendering.
_TABLE_FIELD_KEYS = {"name", "label", "type", "control", "required", "unique", "key", "nullable", "description", "default", "example", "format", "pattern", "length", "min_length", "max_length", "min", "max", "constraint", "validations", "rule", "values", "ref", "reference"}
_TABLE_FIELD_COLS = ["name", "label", "type", "values", "control", "required", "nullable", "rule", "unique", "key", "default", "example", "format", "pattern", "length", "min_length", "max_length", "min", "max", "constraint", "validations", "ref", "reference", "description"]
_PHYSICAL_FIELD_KEYS = {"name", "column", "physical_type", "length", "required", "primary_key", "unique", "default", "description"}
_PHYSICAL_FIELD_COLS = ["name", "column", "physical_type", "length", "required", "primary_key", "unique", "default", "description"]


# --- Markdownの表とリンクのエスケープ（共通） ---------------------
# 文章に改行・|・角括弧が含まれても表とリンクが壊れないよう、
# セル用とリンク文字列用のエスケープをここに集約し、登録簿・
# 基本情報・目次・関係ラベルなど全ての表とリンクで使う。
# 生成リンクは _md_link が目印で包み、表のセルでは目印の付いた
# ものだけをリンクとして保つ。文章中の [手順](guide.md) や
# <a id="..."></a> のような書き方は、形が生成リンクやアンカーに
# 似ていても文章として逃がす。目印は生成物の確定時に取り除く。
_LINK_MARK = "\x00tora-link\x00"
_LINK_MARK_END = "\x00/tora-link\x00"
_TRUSTED_SEGMENT = re.compile(
    "(" + re.escape(_LINK_MARK) + ".*?" + re.escape(_LINK_MARK_END) + ")")


_CODE_SPAN = re.compile(r"(`+)(?:(?!\1).)*?\1", re.S)


def _md_cell(v):
    """表のセル1つ分。_md_link で組み立てた生成リンクだけを保ち、
    それ以外の文章は改行を <br>、| を全角、角括弧と山括弧を
    エスケープして、そのままの文章として表示する。インライン
    コードの中は記法の例としてそのまま残す（表を壊す | と改行
    だけ寄せる）。"""
    s = "" if v is None else str(v)
    out = []
    for i, part in enumerate(_TRUSTED_SEGMENT.split(s)):
        if i % 2:
            out.append(part[len(_LINK_MARK):-len(_LINK_MARK_END)])
            continue
        part = part.replace("\x00", "").replace("\r\n", "\n") \
            .replace("\r", "\n")
        last = 0
        for match in _CODE_SPAN.finditer(part):
            out.append(part[last:match.start()]
                       .replace("<", "\\<").replace(">", "\\>")
                       .replace("[", "\\[").replace("]", "\\]")
                       .replace("|", "｜").replace("\n", "<br>"))
            out.append(match.group(0).replace("|", "｜")
                       .replace("\n", " "))
            last = match.end()
        out.append(part[last:]
                   .replace("<", "\\<").replace(">", "\\>")
                   .replace("[", "\\[").replace("]", "\\]")
                   .replace("|", "｜").replace("\n", "<br>"))
    return "".join(out)


def _md_project_purpose(purpose):
    """目的の * を強調記号として解釈させない。コード内はそのまま残す。"""
    purpose = purpose or "（未設定）"
    return re.sub(_CODE_SPAN.pattern + r"|[\\*]",
                  lambda m: m.group() if m.group(1) else "\\" + m.group(),
                  purpose, flags=_CODE_SPAN.flags)


def _md_link_text(text):
    """リンク文字列用。改行は空白に寄せ、Markdownの記号を逃がす。"""
    name = " ".join(str(text).replace("\x00", "").splitlines()) \
        .replace("\\", "\\\\")
    for char in "[]|`*_<>":
        name = name.replace(char, "\\" + char)
    return name


def _md_link(text, path):
    return f"{_LINK_MARK}[{_md_link_text(text)}]({path}){_LINK_MARK_END}"


def _cell(k, v):
    if v is None or v == "":
        return ""
    s = fmt_value(v, k) if isinstance(v, (list, dict)) else str(vlabel(k, v))
    return _md_cell(s)


def _item_display_name(item_id):
    title = str(items.get(item_id, {}).get("title") or "").strip()
    return f"{title}（{item_id}）" if title else item_id


def _item_link(item_id, path):
    return _md_link(_item_display_name(item_id), path)


def _system_name(system_id):
    for _s in _registry("systems.yaml", "systems"):
        if isinstance(_s, dict) and str(_s.get("name")) == system_id:
            return str(_s.get("name") or system_id)
    return system_id


def _named_system(system_id):
    _nm = _system_name(system_id)
    return _nm if _nm == system_id else f"{_nm}（{system_id}）"


# 表の中で項目を指す列。IDだけでなく題名付きのリンクにする。
_REF_COLUMNS = {"calls", "destination", "to", "target", "job_ref",
                "reference", "ref", "entity"}


def _dict_table(rows, cols, parent, *, format_item=None, numbered=False):
    # numbered tables (584) lead with a step number so a procedure
    # can be followed and referred to by number ("手順3") while it
    # is being carried out
    # 任意欄が全行空の列は出さない（HTML側と同じ）。
    cols = [c for c in cols
            if any(r.get(c) not in (None, "", []) for r in rows)]
    head = (["番号"] if numbered else []) + [label(c, parent) for c in cols]
    lines = ["| " + " | ".join(_md_cell(h) for h in head) + " |",
             "|" + "---|" * len(head)]
    for i, r in enumerate(rows, 1):
        def _c(c, _r=r):
            _v = _r.get(c)
            if c == "item" and format_item is not None:
                return _md_cell(format_item(_v))
            if parent == "participants" and c == "system" and _v not in (None, ""):
                return _md_cell(_named_system(str(_v)))
            if c in _REF_COLUMNS and str(_v) in items:
                return _md_cell(_item_link(str(_v), f"{_v}.md"))
            return _cell(c, _v)
        cells = ([str(i)] if numbered else []) + [_c(c) for c in cols]
        lines.append("| " + " | ".join(cells) + " |")
    return "\n".join(lines)


# Reading order of the EARS pattern groups (445): the steady and
# usual cases first, the unwanted behaviour last. Rules without a
# pattern form the final group.
_PATTERN_ORDER = ["ubiquitous", "event-driven", "state-driven", "optional", "unwanted"]
_PATTERN_LABELS = {"ubiquitous": "常時", "event-driven": "契機", "state-driven": "状態", "optional": "任意", "unwanted": "異常", "plain": "その他"}


def _grouped_rules(groups, default_method):
    fallback = f"{vlabel('verification_method', default_method)}（既定）" if default_method else "未指定"
    order = [p for p in _PATTERN_ORDER if p in groups] \
        + [p for p in groups if p not in _PATTERN_ORDER and p != ""] \
        + ([""] if "" in groups else [])
    out = []
    for p in order:
        out.append(f"##### {_PATTERN_LABELS.get(p) or (p if p else 'その他')}")
        rows = [{"verification_method": fallback, **row} for row in groups[p]]
        out.append(_dict_table(rows, ["id", "text", "verification_method", "verification_note"], "rules"))
        out.append("")
    return out


_SCREEN_RULE_ORDER = ["operation", "display", "appearance", "state"]
_SCREEN_RULE_LABELS = {"operation": "操作", "display": "表示", "appearance": "見た目", "state": "状態"}


def _grouped_rule_bullets(groups, order_keys=_PATTERN_ORDER, labels=_PATTERN_LABELS, last="plain"):
    order = [p for p in order_keys if p in groups] \
        + [p for p in groups if p not in order_keys and p != last] \
        + ([last] if last in groups else [])
    out = []
    for p in order:
        rows = groups.get(p)
        if not isinstance(rows, list) or not rows:
            continue
        out.append(f"##### {labels.get(p) or p}")
        for r in rows:
            if isinstance(r, dict):
                _text = str(r.get("text") or "").replace("\n", " ")
                out.append(f"- **{r.get('id')}**: {_text}")
        out.append("")
    return out


def _matrix_table(rows, declared_roles=None):
    # 宣言済み役割は {name, description} の記録で渡る。見出しには
    # 名前だけを使い、記録の文字列表現を出さない。
    roles: list = [str(ro.get("name") if isinstance(ro, dict) else ro)
                   for ro in declared_roles or []]
    targets: list = []
    cells: dict = {}
    for r in rows:
        t, ro = str(r.get("target")), str(r.get("role"))
        if t not in targets:
            targets.append(t)
        if ro not in roles:
            roles.append(ro)
        txt = _cell("effect", r.get("effect"))
        if r.get("action"):
            txt += f"（{_cell('action', r.get('action'))}）"
        if r.get("condition"):
            txt += f"（{_cell('condition', r.get('condition'))}）"
        cells.setdefault((t, ro), []).append(txt)
    lines = ["| 対象 | " + " | ".join(_cell("role", ro) for ro in roles) + " |",
             "|---|" + "---|" * len(roles)]
    for t in targets:
        target = (_md_cell(_item_link(t, f"{t}.md")) if t in items
                  else _cell("target", t))
        lines.append("| " + target + " | "
                     + " | ".join(" / ".join(cells.get((t, ro), ["—"])) for ro in roles) + " |")
    return "\n".join(lines)


def _table_for(rows, key, declared_roles=None):
    if not rows or not all(isinstance(r, dict) for r in rows):
        return None
    if key == "matrix" and all({"target", "role", "effect"} <= set(r) and set(r) <= {"target", "role", "action", "effect", "condition"} for r in rows):
        return _matrix_table(rows, declared_roles)
    if key == "suspect" and all("item" in r and set(r) <= {"item", "since", "via"} for r in rows):
        norm = [{"upstream_item": r.get("item"), **{c: r.get(c) for c in ("since", "via") if c in r}} for r in rows]
        cols = [c for c in ["upstream_item", "since", "via"] if any(c in r for r in norm)]
        return _dict_table(norm, cols, key)
    if all({"from", "to"} <= set(r) and set(r) <= {"from", "to", "trigger", "condition", "action"} for r in rows):
        cols = [c for c in ["from", "to", "trigger", "condition", "action"] if any(c in r for r in rows)]
        return _dict_table(rows, cols, key)
    if all({"status", "body"} <= set(r) and set(r) <= {"status", "body", "description"} for r in rows):
        cols = [c for c in ["status", "body", "description"] if any(c in r for r in rows)]
        return _dict_table(rows, cols, key)
    if all({"column", "physical_type"} <= set(r) and set(r) <= _PHYSICAL_FIELD_KEYS for r in rows):
        cols = [c for c in _PHYSICAL_FIELD_COLS if any(c in r for r in rows)]
        return _dict_table(rows, cols, key)
    if all({"code", "condition"} <= set(r) and set(r) <= {"code", "condition", "message"} for r in rows):
        cols = [c for c in ["code", "condition", "message"] if any(c in r for r in rows)]
        return _dict_table(rows, cols, key)
    if all("action" in r and set(r) <= {"action", "expected", "confirm"} for r in rows) \
            and (key == "steps" or all("expected" in r or "confirm" in r for r in rows)):
        # procedure steps carry a number (584); action rows under
        # any other field keep the plain table, and action-only
        # steps still table (numbered) instead of falling back to
        # bullets, so the numbering never silently disappears
        cols = [c for c in ["action", "expected", "confirm"] if any(c in r for r in rows)]
        return _dict_table(rows, cols, key, numbered=key == "steps")
    if all({"indicator", "goal"} <= set(r) and set(r) <= {"indicator", "goal", "method"} for r in rows):
        cols = [c for c in ["indicator", "goal", "method"] if any(c in r for r in rows)]
        return _dict_table(rows, cols, key)
    if all(set(r) == {"system", "role"} for r in rows):
        return _dict_table(rows, ["system", "role"], key)
    if all(set(r) == {"code", "text"} for r in rows):
        return _dict_table(rows, ["code", "text"], key)
    if all(set(r) == {"given", "when", "then"} for r in rows):
        return _dict_table(rows, ["given", "when", "then"], key)
    if all({"name", "calls"} <= set(r) and set(r) <= {"name", "label", "calls"} for r in rows):
        cols = [c for c in ["name", "label", "calls"] if any(c in r for r in rows)]
        return _dict_table(rows, cols, key)
    if all({"name", "columns"} <= set(r) and set(r) <= {"name", "columns", "unique"} for r in rows):
        cols = [c for c in ["name", "columns", "unique"] if any(c in r for r in rows)]
        return _dict_table(rows, cols, key)
    if all({"category", "name"} <= set(r) and set(r) <= {"category", "name", "version"} for r in rows):
        cols = [c for c in ["category", "name", "version"] if any(c in r for r in rows)]
        return _dict_table(rows, cols, key)
    if all({"name", "gate"} <= set(r) and set(r) <= {"name", "gate", "description"} for r in rows):
        cols = [c for c in ["name", "gate", "description"] if any(c in r for r in rows)]
        return _dict_table(rows, cols, key)
    if all(set(r) == {"option", "rejected_reason"} for r in rows):
        return _dict_table(rows, ["option", "rejected_reason"], key)
    if all({"name", "actor"} <= set(r) and set(r) <= {"name", "actor", "description", "handoff", "branches"} for r in rows):
        norm = [{"stage": r.get("name"), **{c: r.get(c) for c in ("actor", "description", "handoff") if c in r}} for r in rows]
        cols = [c for c in ["stage", "actor", "description", "handoff"] if any(c in r for r in norm)]
        return _dict_table(norm, cols, key)
    if all("to" in r and ("on" in r or True in r) and set(r) <= {"on", True, "to"} for r in rows):
        norm = [{"on": r.get("on", r.get(True)), "to": r.get("to")} for r in rows]
        return _dict_table(norm, ["on", "to"], key)
    if all("name" in r and "responsibility" in r and "location" in r and set(r) <= {"name", "responsibility", "location"} for r in rows):
        return _dict_table(rows, ["name", "responsibility", "location"], key)
    if all("name" in r and "depends_on" in r and set(r) <= {"name", "responsibility", "depends_on"} for r in rows):
        cols = [c for c in ["name", "responsibility", "depends_on"] if any(c in r for r in rows)]
        return _dict_table(rows, cols, key)
    if all("job_ref" in r and set(r) <= {"job_ref", "condition"} for r in rows):
        cols = [c for c in ["job_ref", "condition"] if any(c in r for r in rows)]
        return _dict_table(rows, cols, key)
    if all("ref" in r and set(r) <= {"ref", "version", "fixed_at"} for r in rows):
        cols = [c for c in ["ref", "version", "fixed_at"] if any(c in r for r in rows)]
        return _dict_table(rows, cols, key)
    if all({"id", "text"} <= set(r) and set(r) <= {"id", "text", "pattern"} for r in rows):
        cols = [c for c in ["id", "pattern", "text"] if any(r.get(c) is not None for r in rows)]
        return _dict_table(rows, cols, key)
    if all({"target", "rule"} <= set(r) and set(r) <= {"target", "rule", "tokens", "rationale"} for r in rows):
        cols = [c for c in ["target", "rule", "tokens", "rationale"] if any(c in r for r in rows)]
        return _dict_table(rows, cols, key)
    if all("what" in r and set(r) <= {"what", "owner", "evidence", "blocks", "how", "fallback", "due"} for r in rows):
        cols = [c for c in ["what", "owner", "evidence", "blocks", "how", "fallback", "due"] if any(c in r for r in rows)]
        return _dict_table(rows, cols, key)
    if all({"name", "kind", "description"} <= set(r) and set(r) <= {"name", "kind", "description"} for r in rows):
        return _dict_table(rows, ["name", "kind", "description"], key)
    if all("action" in r and set(r) <= {"action", "calls", "destination", "condition"} for r in rows) and key == "actions":
        cols = [c for c in ["action", "calls", "destination", "condition"] if any(c in r for r in rows)]
        return _dict_table(rows, cols, key)
    if all({"actor", "action", "completion"} <= set(r) and set(r) <= {"actor", "action", "completion"} for r in rows):
        return _dict_table(rows, ["actor", "action", "completion"], key, numbered=key == "steps")
    if all({"target", "kind", "cardinality"} <= set(r) and set(r) <= {"target", "kind", "cardinality", "description"} for r in rows):
        cols = [c for c in ["target", "kind", "cardinality", "description"] if any(c in r for r in rows)]
        return _dict_table(rows, cols, key)
    if all({"name", "artifact", "environment"} <= set(r) and set(r) <= {"name", "artifact", "environment"} for r in rows):
        return _dict_table(rows, ["name", "artifact", "environment"], key)
    if all({"name", "path", "responsibility"} <= set(r) and set(r) <= {"name", "path", "responsibility"} for r in rows):
        return _dict_table(rows, ["name", "path", "responsibility"], key)
    if all({"name", "responsibility", "technology"} <= set(r) and set(r) <= {"name", "responsibility", "technology"} for r in rows):
        return _dict_table(rows, ["name", "responsibility", "technology"], key)
    if all({"name", "initial", "final"} <= set(r) and set(r) <= {"name", "initial", "final"} for r in rows):
        return _dict_table(rows, ["name", "initial", "final"], key)
    if all(set(r) == {"name", "description"} for r in rows):
        return _dict_table(rows, ["name", "description"], key)
    if all("name" in r and set(r) <= _TABLE_FIELD_KEYS for r in rows) and any("type" in r or "control" in r for r in rows):
        cols = [c for c in _TABLE_FIELD_COLS if any(c in r for r in rows)]
        return _dict_table(rows, cols, key)
    return None

SKIP = {"id","title","state_labels","links","link_labels","summary"}
def _directory_lines(rows, indent):
    """Nested bullet lines for a design's folder structure.

    Each entry is a mapping with a path, an optional description and
    optional children of the same shape; children nest one level
    deeper, so the generated Markdown shows the tree as bullets
    instead of the preformatted text the source used to carry.
    """
    pad = "  " * indent
    out = []
    for r in rows:
        if not isinstance(r, dict):
            out.append(f"{pad}- {r}")
            continue
        line = f"{pad}- {r.get('path', '')}"
        if r.get("description"):
            line += f" — {str(r['description']).strip()}"
        out.append(line)
        ch = r.get("children")
        if isinstance(ch, list) and ch:
            out += _directory_lines(ch, indent + 1)
    return out


# --- Mermaid diagrams generated from the source data -------------------
# Four item kinds carry a graph or a chain in their source data: state
# transitions, screen transitions, design components and flow stages.
# For those, the generated Markdown shows a Mermaid diagram right
# before the table: the diagram gives the whole picture and the table
# keeps the details (conditions, handling, responsibilities). Node
# names always go through an internal id plus a quoted display name,
# and labels are sanitised, so names or labels containing punctuation
# cannot break the Mermaid syntax.

def _mermaid_name(s):
    """Display text inside a quoted Mermaid node or state name."""
    return str(s).replace("\r", " ").replace("\n", " ").replace('"', "”").replace("|", "｜").replace(";", "；").strip()


def _mermaid_edge_label(labels):
    # Mermaidの文字参照は、区切りやHTMLタグを構文として解釈させない。
    # 表示文字数で折り返してから、生成した改行だけをタグにする。
    def width(text):
        return sum(2 if ord(char) > 0x2e7f else 1 for char in text)

    return "<br/>".join(
        "".join(f"#{ord(char)};" if char in "#\"'|;:<>&`[](){}%\\" else char for char in line)
        for line in wrap_labels(labels, 24, width))


def _node_ids(names, prefix):
    ids = {}
    for n in names:
        if n not in ids:
            ids[n] = f"{prefix}{len(ids) + 1}"
    return ids


def _diagram_edges(ids, edges, *, state=False):
    for source, target, labels in merge_edges(edges):
        start, end = ids[source], ids[target]
        if not labels:
            yield f"    {start} --> {end}"
        elif state:
            yield f"    {start} --> {end}: {_mermaid_edge_label(labels)}"
        else:
            text = _mermaid_edge_label(labels)
            if "#" in text or re.search(r"[a-zA-Z]", "、".join(labels)):
                text = f'"{text}"'
            yield f"    {start} -->|{text}| {end}"


def _state_diagram(it, rows):
    names: list = []

    def _add(v):
        if v in (None, ""):
            return
        s = str(v)
        if s not in names:
            names.append(s)

    for s in it.get("states") or []:
        _add(s.get("name") if isinstance(s, dict) else s)
    for r in rows:
        _add(r.get("from"))
        _add(r.get("to"))
    if not names:
        return None
    ids = _node_ids(names, "s")
    lines = ["```mermaid", "stateDiagram-v2"]
    for n in names:
        _final = {str(r.get("name")) for r in it.get("states") or []
                  if isinstance(r, dict) and r.get("final")}
        _disp = n + "（終了）" if n in _final else n
        lines.append(f'    state "{_mermaid_name(_disp)}" as {ids[n]}')
    init = it.get("initial_state")
    if init is not None and str(init) in ids:
        lines.append(f"    [*] --> {ids[str(init)]}")
    conditions = {}
    transitions = []
    for r in rows:
        if r.get("from") in (None, "") or r.get("to") in (None, ""):
            continue
        trigger = clean_label(r.get("trigger", r.get("on", r.get(True))))
        key = (str(r["from"]), str(r["to"]), trigger)
        condition = clean_label(r.get("condition"))
        conditions.setdefault(key, set()).add(condition)
        transitions.append((key, condition))
    edges = []
    for key, condition in transitions:
        source, target, trigger = key
        if len(conditions[key]) > 1:
            trigger += f"（{condition or '条件なし'}）"
        edges.append((source, target, trigger))
    lines.extend(_diagram_edges(ids, edges, state=True))
    lines.append("```")
    return "\n".join(lines)


def _screen_diagram(it, rows):
    # 節点は画面IDで保持し、同名の画面を潰さない。入ってくる遷移も
    # 描き、HTMLの画面遷移図と同じ節点と矢印の集合にする。
    start = str(it.get("id") or "")
    edges = []
    for oid in sorted(items):
        other = items[oid]
        if oid == start or not isinstance(other, dict) \
                or other.get("type") != "screen":
            continue
        for r in other.get("transitions") or []:
            if isinstance(r, dict) and str(r.get("to")) == start:
                edges.append((oid, start, r.get("on", r.get(True))))
    for r in rows:
        v = r.get("to")
        if v not in (None, ""):
            edges.append((start, str(v), r.get("on", r.get(True))))
    if not edges:
        return None
    names = []
    for f, t, _lab in edges:
        for n in (f, t):
            if n not in names:
                names.append(n)
    ids = _node_ids(names, "n")
    lines = ["```mermaid", "flowchart TD"]
    for n in names:
        disp = _item_display_name(n) if n in items else n
        lines.append(f'    {ids[n]}["{_mermaid_name(disp)}"]')
    lines.extend(_diagram_edges(ids, edges))
    lines.append("```")
    return "\n".join(lines)


def _components_diagram(it, rows):
    names: list = []
    edges: list = []

    def _add(v):
        s = str(v)
        if s not in names:
            names.append(s)

    for r in rows:
        if r.get("name") not in (None, ""):
            _add(r.get("name"))
    for r in rows:
        if r.get("name") in (None, ""):
            continue
        deps = r.get("depends_on")
        if not isinstance(deps, list):
            continue
        for d in deps:
            if d in (None, ""):
                continue
            _add(d)
            edges.append((str(r.get("name")), str(d), None))
    if not edges:
        # 依存関係が記録されていない設計では、設計から構成要素への
        # 関係そのものを描く（技術・パスをラベルにする）。
        if it is None or not names:
            return None
        center = str(it.get("title") or it.get("id") or "")
        ids = _node_ids([center] + names, "n")
        lines = ["```mermaid", "flowchart TD",
                 f'    {ids[center]}["{_mermaid_name(center)}"]']
        for n in names:
            lines.append(f'    {ids[n]}["{_mermaid_name(n)}"]')
        edges = [(center, str(r["name"]), r.get("technology") or r.get("path"))
                 for r in rows if r.get("name") not in (None, "")]
        lines.extend(_diagram_edges(ids, edges))
        lines.append("```")
        return "\n".join(lines)
    ids = _node_ids(names, "n")
    lines = ["```mermaid", "flowchart TD"]
    for n in names:
        lines.append(f'    {ids[n]}["{_mermaid_name(n)}"]')
    lines.extend(_diagram_edges(ids, edges))
    lines.append("```")
    return "\n".join(lines)


def _flow_diagram(rows):
    names = [str(r.get("name")) for r in rows if r.get("name") not in (None, "")]
    # conditional branches (444): a stage may branch to another
    # stage of the same flow, or to the reserved end marker
    branch_edges = []
    for r in rows:
        if r.get("name") in (None, ""):
            continue
        _bl = r.get("branches")
        for b in _bl if isinstance(_bl, list) else []:
            if isinstance(b, dict) and b.get("to") not in (None, ""):
                branch_edges.append((str(r.get("name")), str(b.get("to")), b.get("condition")))
    all_names = list(names)
    for _f, _t, _c in branch_edges:
        if _t not in all_names:
            all_names.append(_t)
    if len(all_names) < 2 and not branch_edges:
        return None
    ids = _node_ids(all_names, "n")
    lines = ["```mermaid", "flowchart TD"]
    # swimlanes (447): with two or more distinct actors, the stages
    # are grouped into one subgraph per actor; a stage without an
    # actor and the end marker stay outside the lanes
    _actor_of = {}
    for r in rows:
        if r.get("name") in (None, ""):
            continue
        _a = r.get("actor")
        if _a not in (None, ""):
            _actor_of.setdefault(str(r.get("name")), str(_a))
    # the lanes are the actors some stage actually belongs to, in
    # appearance order, so a lane is never empty (a duplicated stage
    # name keeps the first actor it appeared with)
    _actors = list(dict.fromkeys(_actor_of.values()))

    def _node_line(n, indent="    "):
        if n == "終了":
            return f'{indent}{ids[n]}(["{_mermaid_name(n)}"])'
        return f'{indent}{ids[n]}["{_mermaid_name(n)}"]'

    if len(_actors) >= 2:
        _lane_ids = _node_ids(_actors, "lane")
        for n in all_names:
            if n not in _actor_of:
                lines.append(_node_line(n))
        for _a in _actors:
            lines.append(f'    subgraph {_lane_ids[_a]}["{_mermaid_name(_a)}"]')
            for n in all_names:
                if _actor_of.get(n) == _a:
                    lines.append(_node_line(n, "        "))
            lines.append("    end")
    else:
        for n in all_names:
            lines.append(_node_line(n))
    edges = []
    for r, nxt in zip(rows, rows[1:]):
        if r.get("name") in (None, "") or nxt.get("name") in (None, ""):
            continue
        # 明示した次手順（分岐）がある手順は行順の次へは進まない。
        # 次手順が無いときだけ行順でつなぐ。HTMLも同じ集合にする。
        if r.get("branches"):
            continue
        f, t = str(r.get("name")), str(nxt.get("name"))
        edges.append((f, t, r.get("handoff")))
    lines.extend(_diagram_edges(ids, edges + branch_edges))
    lines.append("```")
    return "\n".join(lines)


def _job_diagram(it, rows):
    """Dependency flow around one job: its job_dependencies point to
    predecessor jobs, and other jobs may in turn depend on this one.
    Both directions are drawn, so each job file shows its place in
    the chain. Edge labels carry the wait_for text."""
    self_id = str(it.get("id") or "")
    names: list = []
    edges: list = []

    def _add(v):
        s = str(v)
        if s not in names:
            names.append(s)

    _add(self_id)
    for r in rows:
        ref = r.get("job_ref")
        if ref in (None, ""):
            continue
        _add(ref)
        edges.append((str(ref), self_id, r.get("condition")))
    for oid, o in items.items():
        if oid == self_id or not isinstance(o, dict) or o.get("type") != "job":
            continue
        for r in o.get("job_dependencies") or []:
            if isinstance(r, dict) and str(r.get("job_ref")) == self_id:
                _add(oid)
                edges.append((self_id, oid, r.get("condition")))
    if not edges:
        return None
    ids = _node_ids(names, "n")
    lines = ["```mermaid", "flowchart TD"]
    for n in names:
        lines.append(f'    {ids[n]}["{_mermaid_name(_item_display_name(n))}"]')
    lines.extend(_diagram_edges(ids, edges))
    lines.append("```")
    return "\n".join(lines)


def _data_diagram(it, rows):
    """Relations around one logical data item: a field may carry a
    ref to another data item, and other data items may reference
    this one. Both directions are drawn; the item's own node lists
    its fields. A ref pointing at a missing item is a broken
    reference and stops the build."""
    if it.get("type") != "data":
        return None
    self_id = str(it.get("id") or "")
    names: list = []
    edges: list = []

    def _add(v):
        s = str(v)
        if s not in names:
            names.append(s)

    _add(self_id)
    for r in rows:
        ref = r.get("reference")
        if ref in (None, "") or str(ref) not in items:
            continue
        _add(ref)
        edges.append((self_id, str(ref), r.get("name")))
    for r in it.get("relationships") or []:
        if isinstance(r, dict) and str(r.get("target")) in items:
            _add(r["target"])
            edges.append((self_id, str(r["target"]),
                          f"{r.get('kind', '')}（{r.get('cardinality', '')}）"))
    for oid, o in items.items():
        if oid == self_id or not isinstance(o, dict) or o.get("type") != "data" \
:
            continue
        for r in o.get("attributes") or []:
            if isinstance(r, dict) and str(r.get("reference")) == self_id:
                _add(oid)
                edges.append((oid, self_id, r.get("name")))
        for r in o.get("relationships") or []:
            if isinstance(r, dict) and str(r.get("target")) == self_id:
                _add(oid)
                edges.append((oid, self_id,
                              f"{r.get('kind', '')}（{r.get('cardinality', '')}）"))
    if not edges:
        return None
    ids = _node_ids(names, "n")
    lines = ["```mermaid", "flowchart TD"]
    for n in names:
        lines.append(f'    {ids[n]}["{_mermaid_name(_item_display_name(n))}"]')
    lines.extend(_diagram_edges(ids, edges))
    lines.append("```")
    return "\n".join(lines)


def _data_overview_diagram():
    """All data relations in one picture, for the data relations
    page in _project: every field ref between data items becomes
    an edge, and only the items at an edge end become nodes. Refs of
    logical items are checked by the per-item build first; a ref
    that still does not resolve (a physical item's ref is not
    checked there) is skipped here."""
    names: list = []
    edges: list = []

    def _add(v):
        s = str(v)
        if s not in names:
            names.append(s)

    for oid in sorted(items):
        o = items[oid]
        if not isinstance(o, dict) or o.get("type") != "data" \
:
            continue
        for r in o.get("attributes") or []:
            if not isinstance(r, dict):
                continue
            ref = r.get("reference")
            if ref in (None, "") or str(ref) not in items:
                continue
            _add(oid)
            _add(ref)
            edges.append((oid, str(ref), r.get("name")))
        for r in o.get("relationships") or []:
            if not isinstance(r, dict):
                continue
            ref = r.get("target")
            if ref in (None, "") or str(ref) not in items:
                continue
            _add(oid)
            _add(ref)
            edges.append((oid, str(ref),
                          f"{r.get('kind', '')}（{r.get('cardinality', '')}）"))
    if not edges:
        return None
    ids = _node_ids(names, "n")
    lines = ["```mermaid", "flowchart TD"]
    for n in names:
        title = _item_display_name(n)
        lines.append(f'    {ids[n]}["{_mermaid_name(title)}"]')
    lines.extend(_diagram_edges(ids, edges))
    lines.append("```")
    return "\n".join(lines)


# (item type, field) -> (diagram heading, builder). The diagram is
# emitted only when the builder returns a block; each builder decides
# from the data (no transitions, no dependency edges, a single stage
# and so on all mean no diagram).
def _participants_diagram(it, rows):
    """Connection diagram for one interface's participants:
    the interface as the centre node and an arrow to each
    participating external system, labelled with its role.
    The same node and edge set as the HTML diagram and the
    systems registry page, however many participants there are.
    A system taking part twice is one node with both roles."""
    _ps = [p for p in rows if isinstance(p, dict) and p.get("system")]
    if not _ps:
        return None
    center = _item_display_name(str(it.get("id") or "")) \
        if it.get("id") in items else str(it.get("title") or it.get("id") or "")
    names = [center]
    for _p in _ps:
        if str(_p["system"]) not in names:
            names.append(str(_p["system"]))
    _ids = _node_ids(names, "n")
    lines = ["```mermaid", "flowchart TD",
             f'    {_ids[center]}["{_mermaid_name(center)}"]']
    for _n in names[1:]:
        lines.append(f'    {_ids[_n]}["{_mermaid_name(_named_system(_n))}"]')
    edges = [(center, str(p["system"]), p.get("role")) for p in _ps]
    lines.extend(_diagram_edges(_ids, edges))
    lines.append("```")
    return "\n".join(lines)

_DIAGRAMS = {
    ("interface", "participants"): ("参加者図", _participants_diagram),
    ("state", "transitions"): ("状態遷移図", _state_diagram),
    ("screen", "transitions"): ("画面遷移図", _screen_diagram),
    ("design", "components"): ("構成図", _components_diagram),
    ("detailed-design", "modules"): ("構成図", _components_diagram),
    ("flow", "stages"): ("フロー図", lambda _it, v: _flow_diagram(v)),
    ("job", "job_dependencies"): ("ジョブ依存図", _job_diagram),
    ("data", "attributes"): ("データ関係図", _data_diagram),
}

# One-line reading notes printed under each diagram, so a first-time
# reader knows the conventions (arrow direction, label meaning)
# without having to guess them from the picture.
_DIAGRAM_NOTES = {
    ("interface", "participants"): "読み方　矢印はインターフェースから参加する外部システムへ向かい、ラベルは役割を表す。",
    ("state", "transitions"): "読み方　矢印は状態の遷移を表し、ラベルは遷移の契機を表す。\n同じ契機で条件が異なる場合は条件も示す。",
    ("screen", "transitions"): "読み方　矢印は画面の遷移を表し、ラベルは遷移の操作を表す。",
    ("design", "components"): "読み方　矢印は依存の向き、または設計から構成要素への関係を表す。",
    ("detailed-design", "modules"): "読み方　矢印は設計からモジュールへの関係を表し、ラベルはパスを表す。",
    ("flow", "stages"): "読み方　手順の順序を表し、ラベルは手順間の条件と分岐の条件を表す。",
    ("job", "job_dependencies"): "読み方　矢印は先行ジョブから後続ジョブへ向かい、ラベルは条件を表す。",
    ("data", "attributes"): "読み方　" + DATA_DIAGRAM_NOTE,
}


# 項目ページの節の順序。概要・理由の後に基本情報を置き、本文は
# 3.00定義の欄の並びに沿わせ、登録簿の参照、未決事項・確認待ちの
# 順にする。HTML側の FIELD_ORDER / FIELD_TAIL と同じ並び。
_FIELD_ORDER = [
    "rationale",
    "context", "basis", "delegation", "decision", "alternatives",
    "consequences", "policy",
    "preconditions", "postconditions", "constraints", "examples",
    "participants", "inputs", "outputs", "rules",
    "screen_image", "screen_image_reason", "elements", "actions", "states", "transitions",
    "attributes", "relationships", "columns", "indexes",
    "roles", "matrix", "environments", "components", "modules",
    "processing", "measures", "job_dependencies", "stages", "steps",
    "retry", "rollback", "escalation", "idempotency", "exceptions",
]
_FIELD_RANK = {name: i for i, name in enumerate(_FIELD_ORDER)}
_REF_RANK = {name: i for i, name in enumerate(
    ("uses_terms", "uses_params", "uses_design", "uses_calendars",
     "error_codes", "log_events", "metric_events",
     "notification_events"))}
# 基本情報に入れる欄とその順序（HTML側の BASIC_KEYS と同じ）。
# 短い文章でも、段落として書く欄（背景・決定内容・方針の本文など）
# は基本情報に入れず、自分の節を持つ。
BASIC_KEYS = ["type", "domain", "status", "phase", "component", "owner",
              "tags", "source", "priority", "category", "kind",
              "automation", "scope", "table", "protocol", "endpoint",
              "method", "auth", "trigger", "schedule", "entity",
              "initial_state", "reference", "code_ref",
              "verification_method"]
_BASIC_LABELS = {"type": "種別", "status": "状態"}


def _ordered_fields(it):
    def rank(k):
        if k in _REF_RANK:
            return (2, _REF_RANK[k])
        if k == "changed_after_approval":
            return (2, 90)
        if k == "change_units":
            return (2, 91)
        if k == "open_questions":
            return (3, 0)
        if k == "pending_confirmations":
            return (3, 1)
        return (0, _FIELD_RANK.get(k, len(_FIELD_ORDER)))
    return sorted(it.keys(), key=rank)


def _alert(kind, body_lines):
    # GitHub alert syntax: renders as a coloured box on GitHub,
    # GitLab and Obsidian, and degrades to a plain blockquote
    # elsewhere, so the warning stays visible either way.
    return [f"> [!{kind}]"] + [f"> {ln}" if ln else ">"
            for body in body_lines for ln in str(body).splitlines() or [""]]


def _details(title, lines):
    # 束ねたMarkdownでもリンク先の採番に影響しないよう、見出しを使わない。
    return ["<details>", f"<summary>{title}</summary>", "", *lines, "", "</details>"]


def _item_state(it):
    return "、".join(it.get("state_labels") or [it.get("status", "")])


_STATE_GUIDES = {
    "変更対象外": "現在の変更提案で追加・更新・削除の対象になっていない項目",
    "承認前": "変更提案の対象で、まだ承認されていない項目",
    "提示待ち": "承認の判断に使う資料の提示を待っています。",
    "承認待ち": "提示された内容を確認し、承認するか判断してください。",
    "提示中": "この承認資料に含まれる項目",
    "承認済み": "変更の内容が承認された項目",
    "完了": "変更の実装と確認が完了した項目",
    "取り下げた変更の対象": "対象の変更提案が取り下げられた項目",
    "承認後に変更": "承認時の内容から変わったため、再確認が必要です。",
    "承認履歴と比較不能": "承認時の保存済み正本を読めないため、承認時の内容と比較できません。",
    "未決事項あり": "回答や判断が必要な事項があります。",
}


def _state_guide(it):
    labels = it.get("state_labels") or [it.get("status")]
    return "。".join(_STATE_GUIDES[label].rstrip("。") for label in labels if label in _STATE_GUIDES)


def render(it):
    itype = it.get("type")
    lines = [f"### {it['id']} {' '.join(str(it['title']).splitlines())}", ""]
    if it.get("description"):
        lines += [str(it["description"]).strip(), ""]
    _ordered = _ordered_fields(it)
    _basic = []
    for _bk in BASIC_KEYS:
        _bv = it.get(_bk)
        if _bv in (None, "", []):
            continue
        if _bk == "status":
            _fv = _item_state(it)
        elif _bk == "domain":
            _fv = next((d["title"] for d in _proj.get("domains") or []
                        if d["id"] == _bv), _bv)
        elif _bk == "entity" and str(_bv) in items:
            _fv = _item_link(str(_bv), f"{_bv}.md")
        elif isinstance(_bv, list):
            _fv = "、".join(str(vlabel(_bk, _x)) for _x in _bv)
        else:
            _fv = str(vlabel(_bk, _bv))
        _basic.append((_bk, _fv))
    _basic_keys = {_bk for _bk, _ in _basic}
    if it.get("rationale"):
        lines += [f"**理由**: {str(it['rationale']).strip()}", ""]
    # 概要と理由の直後を状態とページ内目次の挿入位置にする。
    lines.append("\x00tora-summary-end\x00")

    for k in _ordered:
        v = it[k]
        if k in SKIP or k == "description" or v in (None, "", []):
            continue
        if itype == "specification" and k == "examples":
            continue  # abolished field (#624): validate warns to remove it
        if k in _basic_keys or k == "rationale":
            continue
        if k == "screen_image":
            image = _data["images"][v]
            src = data_uri(image_mime(image), image) if _data["single"] else f"../_project/assets/{asset_name(image)}"
            lines += ["#### 画面イメージ", f"![画面イメージ]({src})", "", f"`{v}`", ""]
        elif k == "open_questions" and isinstance(v, list):
            lines.append(f"#### {label(k, None, itype)}")
            lines += _alert("WARNING", ["決まっていない事項です。解決するまでこの項目は下書きのままになります。"]
                            + [f"- {q}" for q in v])
            lines.append("")
        elif k == "pending_confirmations" and isinstance(v, list) and v and isinstance(v[0], dict):
            lines.append(f"#### {label(k, None, itype)}")
            lines += _alert("IMPORTANT", ["仕様では決まっていますが、実環境でしか確認できない事項です。"])
            lines.append("")
            t = _table_for(v, k, None)
            if t is not None:
                lines += [t, ""]
            else:
                for x in v:
                    lines += _row_lines(x, k)
                lines.append("")
        elif (k == "uses_terms" or k in _REG_REF_TABLES) and isinstance(v, list) and v and all(isinstance(x, str) for x in v):
            _rt = _reg_ref_table(k, v)
            if _rt is not None:
                lines += [f"#### {label(k, None, itype)}", _rt, ""]
            else:
                lines += [f"#### {label(k, None, itype)}", fmt_value(v, k, True), ""]
        elif k == "directories" and isinstance(v, list):
            lines.append(f"#### {label(k, None, itype)}")
            lines += _directory_lines(v, 0)
            lines.append("")
        elif k in ("rules", "screen_rules") and isinstance(v, dict):
            _rb = (_grouped_rule_bullets(v, _SCREEN_RULE_ORDER, _SCREEN_RULE_LABELS, "")
                   if k == "screen_rules" else _grouped_rules(v, it.get("verification_method")))
            if _rb:
                lines.append(f"#### {label(k, None, itype)}")
                lines += _rb
        elif isinstance(v, list) and v and isinstance(v[0], dict):
            _dg = _DIAGRAMS.get((itype, k))
            if _dg is not None and all(isinstance(x, dict) for x in v):
                _block = _dg[1](it, v)
                if _block is not None:
                    lines += [f"#### {_dg[0]}", _block, ""]
                    _note = _DIAGRAM_NOTES.get((itype, k))
                    if _note:
                        lines += [f"*{_note}*", ""]
            lines.append(f"#### {label(k, None, itype)}")
            # patterned rules are grouped by pattern (445), so a
            # reader can read one kind at a time; the order of the
            # rules themselves carries no meaning
            _grouped = itype == "specification" and k == "rules" and all(isinstance(x, dict) for x in v) \
                and any(x.get("pattern") for x in v)
            if _grouped:
                groups = {}
                for row in v:
                    groups.setdefault(row.get("pattern") or "", []).append(row)
                lines += _grouped_rules(groups, it.get("verification_method"))
            else:
                t = _table_for(v, k, it.get("roles") if k == "matrix" else None)
                if t is not None:
                    lines += [t, ""]
                else:
                    for x in v:
                        lines += _row_lines(x, k)
                    lines.append("")
            if itype == "flow" and k == "stages":
                # branches are read in their own table (444); the
                # stages table itself stays name/actor/description/
                # handoff
                _br = []
                for _r in v:
                    if not isinstance(_r, dict):
                        continue
                    _bl = _r.get("branches")
                    for _b in _bl if isinstance(_bl, list) else []:
                        if isinstance(_b, dict):
                            _br.append("| " + " | ".join(
                                _md_cell(_x) for _x in
                                (_r.get("name", ""), _b.get("condition", ""),
                                 _b.get("to", ""))) + " |")
                if _br:
                    lines += ["#### 分岐", "| 段階 | 条件 | 分岐先 |", "|---|---|---|"] + _br + [""]
        else:
            lines += [f"#### {label(k, None, itype)}", fmt_value(v, k, True), ""]
    if itype == "job" and not it.get("job_dependencies"):
        # A job that declares no dependencies of its own can still be
        # a predecessor of other jobs; show the flow in its file too.
        _block = _job_diagram(it, [])
        if _block is not None:
            lines += ["#### ジョブ依存図", _block, ""]
            _note = _DIAGRAM_NOTES.get(("job", "job_dependencies"))
            if _note:
                lines += [f"*{_note}*", ""]
    if _basic:
        rows = [[_BASIC_LABELS.get(k) or label(k, None, itype), value]
                for k, value in _basic]
        lines += _details("基本情報", _md_table(["項目", "内容"], rows)) + [""]
    return "\n".join(lines)

# この並び順は生成Markdownの読み順である。tora-implement の plan.py の TYPE_ORDER（実装計画の作業順序）とは別の軸であり、意図的に異なる。
TYPE_ORDER = {"requirement": 0, "flow": 1, "specification": 2, "screen": 3, "interface": 4, "data": 5, "physical-data": 6, "state": 7, "nonfunctional": 8, "permission": 9, "design": 10, "detailed-design": 11, "job": 12, "deployment": 13, "operation": 14, "decision": 15, "policy": 16, "test": 17}
def _rank(k):
    return (TYPE_ORDER.get(items[k].get("type"), 99), k)
def select_items(predicate):
    return [items[key] for key in sorted(items, key=_rank) if predicate(items[key])]
def _join_or_str(v) -> str:
    v = v or []
    return "、".join(str(x) for x in v) if isinstance(v, list) else str(v)


def _registry_users(field):
    """Registry key -> the items referencing it, in reading
    order, for the reverse-reference column of the registry
    pages."""
    users = {}
    for _o in select_items(lambda x: isinstance(x.get(field), list)):
        for _k in _o.get(field) or []:
            _lst = users.setdefault(str(_k), [])
            if _o["id"] not in _lst:
                _lst.append(_o["id"])
    return users


def _users_cell(users, key):
    _ids = users.get(str(key)) or []
    if not _ids:
        return "なし"
    return "、".join(_item_link(_i, f"../{(item_dirs[_i] / f'{_i}.md').as_posix()}") for _i in _ids)


def _system_interfaces():
    """System id -> the interface items that name the system as a
    participant, in reading order, for the related-interfaces
    column of the systems registry page (446). Interfaces are
    collected from their participants rather than a flat key list,
    so a single-participant interface counts as well."""
    users = {}
    for _o in select_items(lambda x: x.get("type") == "interface" and isinstance(x.get("participants"), list)):
        for _p in _o.get("participants") or []:
            if isinstance(_p, dict) and _p.get("system"):
                _lst = users.setdefault(str(_p["system"]), [])
                if _o["id"] not in _lst:
                    _lst.append(_o["id"])
    return users


def _reg_anchor(key):
    """Stable anchor for one registry definition (#580): the key
    lowercased, with every run of non-word characters folded to a
    hyphen, so auth.lock_minutes is #auth-lock_minutes and a
    Japanese glossary term keeps its spelling. The anchor depends
    only on the key, never on the row's position or the other
    rows, except that _reg_anchor_map numbers collisions."""
    s = re.sub(r"[^\w]+", "-", str(key).strip().lower(), flags=re.UNICODE).strip("-")
    return s or "entry"


# Headings on each registry page. A definition whose key folds
# to a heading slug (the term 用語集 on the glossary page, a
# parameter named パラメータ) would share the heading's id,
# and a definition link would land on the page top instead of
# the row, so heading slugs are reserved before numbering rows.
_REGISTRY_PAGE_HEADINGS = {
    "params.yaml": ("パラメータ",),
    "errors.yaml": ("エラー登録簿",),
    "logs.yaml": ("ログ登録簿",),
    "systems.yaml": ("外部システム登録簿", "連携構成図"),
    "metrics.yaml": ("指標登録簿",),
    "calendars.yaml": ("カレンダー登録簿",),
    "notifications.yaml": ("通知登録簿",),
    "design.yaml": ("デザイン登録簿",),
    "glossary.yaml": ("用語集",),
}


def _registry_heading_anchors(fname, title=None):
    headings = _REGISTRY_PAGE_HEADINGS.get(
        fname, (title,) if title else ())
    return {_anchor(h) for h in headings}


def _reg_anchor_map(fname, section, key_field):
    """Registry key -> anchor on the registry page, in registry
    order. Keys that fold to the same anchor (auth.lock and
    auth-lock) and repeated keys (a calendar id kept for several
    versions) are numbered -2, -3, ... so every definition stays
    reachable; a reference by key alone lands on the first."""
    anchors = {}
    used = _registry_heading_anchors(fname)
    for _r in _registry(fname, section):
        if not isinstance(_r, dict) or _r.get(key_field) in (None, ""):
            continue
        _k = str(_r[key_field])
        _base = _reg_anchor(_k)
        _a = _base
        _n = 2
        while _a in used:
            _a = f"{_base}-{_n}"
            _n += 1
        used.add(_a)
        anchors.setdefault(_k, _a)
    return anchors


def _registry_appendix(fname, section, title, header, row_fn, users_field=None, users_key=None, key_field=None):
    """登録簿ページの表。row_fn はセルの一覧を返し、エスケープは
    ここで共通に行う。状態と使っている項目の列を末尾に付ける。
    任意欄が全行空の列は出さない（HTML側・項目ページの参照表と
    同じ）。"""
    rows = _registry(fname, section)
    if not rows:
        return None
    _meta = _registry_meta.get(fname[:-5]) or {}
    _users = _registry_users(users_field) if users_field else None
    if _meta and key_field:
        header = header + ["状態"]
    if users_field:
        header = header + ["使っている項目"]
    all_cells = []
    for _r in rows:
        cells = ["" if c is None else str(c) for c in row_fn(_r)]
        if _meta and key_field:
            cells.append(_meta.get(str(_r.get(key_field)), {}).get("state", ""))
        if users_field:
            cells.append(_users_cell(_users, _r.get(users_key)))
        all_cells.append(cells)
    keep = [i for i in range(len(header))
            if i == 0 or any(cells[i] for cells in all_cells)]
    header = [header[i] for i in keep]
    lines = ["", f"## {title}", "",
             "| " + " | ".join(_md_cell(h) for h in header) + " |",
             "|" + "---|" * len(header)]
    # Each definition carries its own anchor in the key cell, so a
    # reference link lands on the definition itself instead of the
    # top of the registry page. Collisions are numbered in
    # registry order, mirroring _reg_anchor_map; the page
    # headings' slugs are reserved first (see
    # _REGISTRY_PAGE_HEADINGS) so a key matching the heading does
    # not share its id.
    _used = _registry_heading_anchors(fname, title)
    for _r, cells in zip(rows, all_cells):
        _anchor = ""
        if key_field and isinstance(_r, dict) and _r.get(key_field) not in (None, ""):
            _base = _reg_anchor(_r[key_field])
            _a = _base
            _n = 2
            while _a in _used:
                _a = f"{_base}-{_n}"
                _n += 1
            _used.add(_a)
            _anchor = f'<a id="{_a}"></a>'
        # アンカーは生成側のものなので、セルの文章を逃がした後に付ける。
        _escaped = [_md_cell(cells[i]) for i in keep]
        if _escaped:
            _escaped[0] = _anchor + _escaped[0]
        lines.append("| " + " | ".join(_escaped) + " |")
    return lines


def _add_appendix(fname, lines) -> None:
    if lines:
        _APPENDICES.append((fname, lines))


def _fmt_cell_value(v):
    """任意の値を表のセルで読める形にする。真偽は「はい／いいえ」、
    一覧は読点つなぎ、対応付けは「名前: 値」の並びで、Pythonの
    表現は出さない。HTML側の valueHtml と同じ読み方にする。"""
    if v is None:
        return ""
    if isinstance(v, bool):
        return "はい" if v else "いいえ"
    if isinstance(v, list):
        return "、".join(_fmt_cell_value(x) for x in v)
    if isinstance(v, dict):
        return "、".join(f"{k}: {_fmt_cell_value(x)}" for k, x in v.items())
    return str(v)


def _build_appendices():
    """登録簿ページの表を、変換済みデータから組み立てる。

    列は3.00の登録簿定義の欄だけとし、現行版にしか無い欄の
    空欄列は出さない。欄名と意味は定義どおりにする。
    """
    _APPENDICES.clear()
    _add_appendix("params.yaml", _registry_appendix(
        "params.yaml", "parameters", "パラメータ", ["名前", "値", "単位", "説明"],
        lambda _p: [_p.get("name"), _fmt_cell_value(_p.get("value")),
                    _p.get("unit", ""), _p.get("description", "")],
        users_field="uses_params", users_key="name", key_field="name"))

    _add_appendix("errors.yaml", _registry_appendix(
        "errors.yaml", "errors", "エラー登録簿", ["コード", "メッセージ", "重大度", "対処"],
        lambda _e: [_e.get("code"), _e.get("message", ""),
                    _e.get("severity", ""), _e.get("remedy", "")],
        users_field="error_codes", users_key="code", key_field="code"))

    _add_appendix("logs.yaml", _registry_appendix(
        "logs.yaml", "events", "ログ登録簿", ["イベント名", "重大度", "契機", "記録項目"],
        lambda _l: [_l.get("event"), _l.get("severity", ""),
                    _l.get("trigger", ""), _join_or_str(_l.get("fields"))],
        users_field="log_events", users_key="event", key_field="event"))

    # systems registry: when interface items declare participants,
    # a connection diagram (interfaces as nodes, arrows to the
    # participating external systems, labelled with the role) is
    # drawn above the table, as on each interface page.
    def _systems_diagram():
        names = {}
        for _s in _registry("systems.yaml", "systems"):
            if isinstance(_s, dict) and _s.get("name"):
                names[str(_s["name"])] = str(_s["name"])
        used = []
        edges = []
        for _iid in sorted(items):
            _it = items[_iid]
            if not isinstance(_it, dict) or _it.get("type") != "interface":
                continue
            for _p in _it.get("participants") or []:
                if not isinstance(_p, dict) or not _p.get("system"):
                    continue
                _sys = str(_p["system"])
                for _n in (_iid, _sys):
                    if _n not in used:
                        used.append(_n)
                edges.append((_iid, _sys, _p.get("role")))
        if not edges:
            return None
        _ids = _node_ids(used, "n")
        lines = ["```mermaid", "flowchart TD"]
        for _n in used:
            _disp = _item_display_name(_n) if _n in items else names.get(_n, _n)
            lines.append(f'    {_ids[_n]}["{_mermaid_name(_disp)}"]')
        lines.extend(_diagram_edges(_ids, edges))
        lines.append("```")
        return lines

    def _systems_appendix():
        lines = _registry_appendix(
            "systems.yaml", "systems", "外部システム登録簿", ["名前", "用途", "連絡先"],
            lambda _s: [_s.get("name"), _s.get("purpose", ""), _s.get("contact", "")],
            key_field="name")
        if lines is None:
            return None
        _ifmap = _system_interfaces()
        _rows = _registry("systems.yaml", "systems")
        lines[3] = lines[3] + " 関係するインターフェース |"
        lines[4] = lines[4] + "---|"
        lines[5:] = [_row + f" {_md_cell(_users_cell(_ifmap, _r.get('name') if isinstance(_r, dict) else None))} |"
                     for _row, _r in zip(lines[5:], _rows)]
        _dg = _systems_diagram()
        if _dg:
            lines = lines[:3] + ["## 連携構成図", ""] + _dg + ["*読み方　矢印はインターフェースから参加する外部システムへ向かい、ラベルは役割を表す。*", ""] + lines[3:]
        return lines

    _add_appendix("systems.yaml", _systems_appendix())

    _add_appendix("metrics.yaml", _registry_appendix(
        "metrics.yaml", "metrics", "指標登録簿", ["名前", "単位", "集計方法", "計測元"],
        lambda _m: [_m.get("name"), _m.get("unit", ""),
                    _m.get("aggregation", ""), _m.get("source", "")],
        users_field="metric_events", users_key="name", key_field="name"))

    _add_appendix("calendars.yaml", _registry_appendix(
        "calendars.yaml", "calendars", "カレンダー登録簿",
        ["名前", "タイムゾーン", "営業日の規則", "例外日"],
        lambda _c: [_c.get("name"), _c.get("timezone", ""),
                    _c.get("business_days", ""),
                    _join_or_str(_c.get("exceptions"))],
        users_field="uses_calendars", users_key="name", key_field="name"))

    _add_appendix("notifications.yaml", _registry_appendix(
        "notifications.yaml", "notifications", "通知登録簿",
        ["イベント名", "契機", "通知手段", "宛先", "通知内容"],
        lambda _n: [_n.get("event"), _n.get("trigger", ""),
                    _n.get("channel", ""), _n.get("recipient", ""),
                    _n.get("message", "")],
        users_field="notification_events", users_key="event", key_field="event"))

    _add_appendix("design.yaml", _registry_appendix(
        "design.yaml", "tokens", "デザイン登録簿", ["名前", "分類", "値", "使い方"],
        lambda _t: [_t.get("name"), _t.get("category", ""),
                    _fmt_cell_value(_t.get("value")), _t.get("usage", "")],
        users_field="uses_design", users_key="name", key_field="name"))


# Registry reference tables for item pages: when an item references
# registry entries, the item page shows the registry content as a
# table instead of a bare list of names, so the page reads on its
# own. The columns mirror the registry pages, with the 3.00 field
# names and meanings. The key cell stays plain text here; the
# per-item writer links it to the definition's anchor on the
# registry page, as it does for the list form.
_REG_REF_TABLES = {
    "uses_design": ("design.yaml", "tokens", "name", ["名前", "分類", "値", "使い方"],
                    lambda _t: [_t.get("name"), _t.get("category", ""), _fmt_cell_value(_t.get("value")), _t.get("usage", "")]),
    "uses_calendars": ("calendars.yaml", "calendars", "name", ["名前", "タイムゾーン", "営業日の規則", "例外日"],
                       lambda _c: [_c.get("name"), _c.get("timezone", ""), _c.get("business_days", ""), _join_or_str(_c.get("exceptions"))]),
    "uses_params": ("params.yaml", "parameters", "name", ["名前", "値", "単位", "説明"],
                    lambda _p: [_p.get("name"), _fmt_cell_value(_p.get("value")), _p.get("unit", ""), _p.get("description", "")]),
    "error_codes": ("errors.yaml", "errors", "code", ["コード", "メッセージ", "重大度", "対処"],
                    lambda _e: [_e.get("code"), _e.get("message", ""), _e.get("severity", ""), _e.get("remedy", "")]),
    "log_events": ("logs.yaml", "events", "event", ["イベント名", "重大度", "契機", "記録項目"],
                   lambda _l: [_l.get("event"), _l.get("severity", ""), _l.get("trigger", ""), _join_or_str(_l.get("fields"))]),
    "metric_events": ("metrics.yaml", "metrics", "name", ["名前", "単位", "集計方法", "計測元"],
                      lambda _m: [_m.get("name"), _m.get("unit", ""), _m.get("aggregation", ""), _m.get("source", "")]),
    "notification_events": ("notifications.yaml", "notifications", "event", ["イベント名", "契機", "通知手段", "宛先", "通知内容"],
                            lambda _n: [_n.get("event"), _n.get("trigger", ""), _n.get("channel", ""), _n.get("recipient", ""), _n.get("message", "")]),
}


def _reg_ref_table(k, keys):
    """Registry content for the entries an item references, as a
    table, or None when any key is missing from the registry (the
    caller then falls back to the plain list of names)."""
    if k == "uses_terms":
        _fname, _section, _key = "glossary.yaml", "terms", "term"
        _header, _cells = _glossary_columns()
    else:
        _fname, _section, _key, _header, _cells = _REG_REF_TABLES[k]
    _by_key = {}
    for _row in _registry(_fname, _section):
        if isinstance(_row, dict) and _row.get(_key) is not None:
            _by_key[str(_row[_key])] = _row
    if any(str(_x) not in _by_key for _x in keys):
        return None
    _rows = [["" if _c is None else str(_c)
              for _c in _cells(_by_key[str(_x)])] for _x in keys]
    _keep = [i for i in range(len(_header))
             if i == 0 or any(row[i] for row in _rows)]
    _lines = ["| " + " | ".join(_md_cell(_header[i]) for i in _keep) + " |",
              "|" + "---|" * len(_keep)]
    for _vals in _rows:
        _lines.append("| " + " | ".join(
            _md_cell(_vals[i]) for i in _keep) + " |")
    return "\n".join(_lines)


def _anchor(text):
    """GitHub-style heading anchor: lowercase, punctuation removed,
    spaces become hyphens."""
    s = re.sub(r"[^\w\- ]", "", str(text).strip().lower(), flags=re.UNICODE)
    return s.replace(" ", "-")


# インラインコード、既存のリンク、裸のURLは用語・IDの自動リンク化から除く。
_PROTECTED = re.compile(
    r"(`+)(?:(?!\1).)*?\1|\[[^\]]*\]\((?:[^()\n]|\([^()\n]*\))*\)"
    rf"|{BARE_URL_PATTERN}"
)


def _protected_split(text):
    """保護区間を奇数番目に置いた分割を返す（re.split と同じ形）。"""
    parts = []
    last = 0
    for match in _PROTECTED.finditer(text):
        parts.append(text[last:match.start()])
        parts.append(match.group(0))
        last = match.end()
    parts.append(text[last:])
    return parts


def _write_generated_items(items_dir) -> None:
    """Per-item Markdown files: the generated Markdown output.

    One file per item under markdown/, named <item id>.md
    and placed in the same folder layout as the source YAML. The
    body reuses the item rendering with heading levels adjusted for
    a standalone file. Item id mentions become relative Markdown
    links to the item files. The caller writes into a temporary
    directory that replaces the previous output only after the
    post-build check passes.
    """
    items_dir.mkdir(parents=True, exist_ok=True)
    pat = re.compile(
        r"(?<![\w\-\[])(?:"
        + "|".join(re.escape(x) for x in sorted(items, key=len, reverse=True))
        + r")(?![\w-])"
    )
    # Glossary terms (and aliases) are linked to the term's own
    # definition in the glossary file (#580) at their first
    # occurrence in each item file; an alias lands on the term it
    # aliases. A match flanked by katakana is part of a compound
    # word and is left alone.
    _term_anchor: dict = {}
    _gloss_anchors = _reg_anchor_map("glossary.yaml", "terms", "term")
    for _t in _registry("glossary.yaml", "terms"):
        if isinstance(_t, dict) and _t.get("term"):
            for _w in [_t.get("term")] + list(_t.get("aliases") or []):
                if _w and str(_w) not in _term_anchor:
                    _term_anchor[str(_w)] = _gloss_anchors.get(str(_t["term"]), _reg_anchor(_t["term"]))
    _gpat = term_pattern(_term_anchor)
    # Registry references (parameter names, error codes, log events,
    # metric names) are linked to their own definition in the
    # registry file (#580), but only inside the section that lists
    # them, so prose mentions of the same string elsewhere are not
    # turned into links. The section table already expands the
    # registry content (value, unit, description), so the reader
    # sees the value without following the link.
    _reg_links = []
    for _fname, _section, _key, _heading in (
        ("glossary.yaml", "terms", "term", "用語"),
        ("params.yaml", "parameters", "name", "パラメータ"),
        ("design.yaml", "tokens", "name", "デザイントークン"),
        ("calendars.yaml", "calendars", "name", "カレンダー"),
        ("errors.yaml", "errors", "code", "エラー"),
        ("logs.yaml", "events", "event", "ログ"),
        ("metrics.yaml", "metrics", "name", "計測指標"),
        ("notifications.yaml", "notifications", "event", "通知"),
    ):
        _keys = [str(_r[_key]) for _r in _registry(_fname, _section) if isinstance(_r, dict) and _r.get(_key)]
        if _keys:
            _reg_links.append((_heading, "registry-" + _fname[:-5] + ".md",
                                 re.compile(r"(?<![\w.\-])(" + "|".join(re.escape(x) for x in sorted(_keys, key=len, reverse=True)) + r")(?![\w.\-])"),
                                 _reg_anchor_map(_fname, _section, _key)))
    # Previous/next reading order (#668): the same type order as
    # the viewing HTML menu/home (the ID prefix order of
    # TYPE_CODE_LABELS), ID order within a type, across all items
    # so a reader can walk the whole specification; the link
    # label names the neighbour's type so a type boundary is
    # visible. Unknown prefixes follow, grouped by prefix.
    _prefix_rank = {c: i for i, c in enumerate(TYPE_CODE_LABELS)}
    _reading_ids = sorted(
        items,
        key=lambda _i: (_prefix_rank.get(_i.split("-")[0], len(_prefix_rank)),
                        _i.split("-")[0], _i))
    _reading_at = {_i: _n for _n, _i in enumerate(_reading_ids)}
    count = 0
    for it in select_items(lambda _x: True):
        _l = it.get("links") or {}
        dest_dir = items_dir / item_dirs[it["id"]]
        dest_dir.mkdir(parents=True, exist_ok=True)
        body_lines = render(it).splitlines()[1:]
        # A way back to the table of contents (#581), for a
        # reader who opened this file first: the relative path
        # from wherever the item file sits.
        _back = os.path.relpath(items_dir.parent / "spec.md", dest_dir).replace(os.sep, "/")
        # An identification line at the foot of the body (#585),
        # so a printed or copied item file says on its own which
        # project and item it is, at what version,
        # with missing values left out. The scope note keeps
        # a single item from being mistaken for the whole spec.
        def _ident_text(v):
            return _md_link_text(str(v).strip())
        _pr585 = _proj.get("project") if isinstance(_proj, dict) else None
        _pname = ""
        if isinstance(_pr585, dict):
            for _k in ("title", "name"):
                _v = _pr585.get(_k)
                if isinstance(_v, (str, int, float)) and str(_v).strip():
                    _pname = _ident_text(_v)
                    break
        _ident = [_pname] if _pname else []
        _ident.append(f"ID: {_ident_text(it['id'])}")
        if it.get("version") not in (None, ""):
            _ident.append(f"版: {_ident_text(it['version'])}")
        if it.get("updated") not in (None, ""):
            _ident.append(f"更新日: {_ident_text(it['updated'])}")
        title = " ".join(str(it.get("title") or "").splitlines())
        kind = vlabel("type", it.get("type"))
        out = [f"# {title}", "",
               f"[仕様目次]({_back}) ＞ {kind} ＞ {_md_link_text(_item_display_name(it['id']))}", ""]
        # Previous/next links (#668), at the top for a reader who
        # just landed and again at the foot for one who read to
        # the end. The first/last item simply lacks that side.
        def _neighbour(_oid, _arrow, _word):
            _rel = os.path.relpath(items_dir / item_dirs[_oid] / f"{_oid}.md", dest_dir).replace(os.sep, "/")
            _type = TYPE_CODE_LABELS.get(_oid.split("-")[0], _oid.split("-")[0])
            return f"{_arrow} {_word}の仕様書（{_type}）: {_item_link(_oid, _rel)}"
        _at = _reading_at[it["id"]]
        _prevnext_parts = []
        if _at > 0:
            _prevnext_parts.append(_neighbour(_reading_ids[_at - 1], "←", "前"))
        if _at + 1 < len(_reading_ids):
            _prevnext_parts.append(_neighbour(_reading_ids[_at + 1], "→", "次"))
        _prevnext = "　｜　".join(_prevnext_parts)
        if _prevnext:
            out += [_prevnext]

        def _id_link(m, _from=dest_dir):
            _t = m.group(0)
            _rel = os.path.relpath(items_dir / item_dirs[_t] / f"{_t}.md", _from).replace(os.sep, "/")
            return _md_link(_t, _rel)

        _gloss_target = os.path.relpath(items_dir / "_project" / "registry-glossary.md", dest_dir).replace(os.sep, "/")
        _used_terms: set = set()

        def _g_link(m):
            _w = m.group(0)
            if _w in _used_terms:
                return _w
            _used_terms.add(_w)
            return _md_link(_w, f"{_gloss_target}#{_term_anchor[_w]}")

        def _extra_subs(text, reg, prose=False):
            # Glossary links go into the item's prose (description
            # and rationale) only: field values render verbatim, so
            # a term inside a table cell or a value bullet stays
            # plain text.
            if prose and _gpat is not None:
                parts = _protected_split(text)
                text = "".join(p if i % 2 else _gpat.sub(_g_link, p) for i, p in enumerate(parts))
            if reg is not None:
                _rpat, _rtarget, _ranchors = reg
                parts = _protected_split(text)
                text = "".join(p if i % 2 else _rpat.sub(
                    lambda m: _md_link(m.group(0), f"{_rtarget}#{_ranchors.get(m.group(0), _reg_anchor(m.group(0)))}"), p)
                    for i, p in enumerate(parts))
            return text

        in_fence = False
        _fence = None  # (char, length) of the open code fence
        _cur_reg = None
        _in_prose = True
        _desc_headed = False
        for line in body_lines:
            if line == "\x00tora-summary-end\x00":
                state = _item_state(it)
                if state:
                    guide = _state_guide(it)
                    out += [f"> **状態**: {state}" + (f"（{guide}）" if guide else ""), ""]
                _toc_at = len(out)
                _in_prose = False
                continue
            # The description opens the body as its own section, so
            # the whole page is divided into sections. render() puts
            # the description first, so its first line — a prose
            # line or the start of a code fence — is where the
            # heading goes. A heading line from the source keeps its
            # own section, so the check skips those.
            if not _desc_headed and str(it.get("description") or "").strip() and line.strip() \
                    and (line.startswith("```") or not line.startswith("#### ")):
                out += ["## 概要", ""]
                _desc_headed = True
            _fm = re.match(r"^ {0,3}(`{3,}|~{3,})(.*)$", line)
            if _fence is None and _fm and not (_fm.group(1)[0] == "`" and "`" in _fm.group(2)):
                _fence = (_fm.group(1)[0], len(_fm.group(1)))
                in_fence = True
                out.append(line)
                continue
            if _fence is not None:
                if _fm and _fm.group(1)[0] == _fence[0] and len(_fm.group(1)) >= _fence[1] \
                        and not _fm.group(2).strip():
                    _fence = None
                    in_fence = False
                out.append(line)
                continue
            if line.startswith("![画面イメージ]("):
                # 画像の参照先は自動リンクの対象外。
                _in_prose = False
                out.append(line)
                continue
            if line.startswith("拘束範囲:") or line.startswith("拘束範囲（"):
                _in_prose = False
            if line.startswith("##### "):
                _in_prose = False
                line = "### " + line[6:]
            if line.startswith("#### "):
                _in_prose = False
                line = "## " + line[5:]
            if line == "<details>":
                _cur_reg = None
            if line.startswith("## "):
                _cur_reg = None
                for _heading, _mdfile, _rpat, _ranchors in _reg_links:
                    if line[3:].strip() == _heading:
                        _cur_reg = (_rpat, os.path.relpath(items_dir / "_project" / _mdfile, dest_dir).replace(os.sep, "/"), _ranchors)
                        break
                out.append(line)
                continue
            parts = _protected_split(line)
            line = "".join(p if i % 2 else pat.sub(_id_link, p) for i, p in enumerate(parts))
            # The rationale line carries no heading of its own, so a
            # registry section right before it would otherwise leak
            # its linking into the rationale prose.
            _reg_here = None if line.startswith("**理由**") else _cur_reg
            line = _extra_subs(line, _reg_here, prose=_in_prose or line.startswith("**理由**"))
            out.append(line)
        # Relation section: upstream and downstream items in their
        # own subsections, with their titles, as links, so the
        # reader can walk the graph from the body.
        _rel_out = []
        for _k, _lab in (("upstream", "上流"), ("downstream", "下流")):
            _known = []
            _unknown = []
            for _oid in (_l.get(_k) or []):
                _o = items.get(str(_oid))
                if _o is not None:
                    _known.append((TYPE_ORDER.get(_o.get("type"), 99), str(_oid), _o))
                else:
                    _unknown.append(str(_oid))
            _sec = []
            for _rank, _oid, _o in sorted(_known, key=lambda _t: (_t[0], _t[1])):
                _rel = os.path.relpath(items_dir / item_dirs[_oid] / f"{_oid}.md", dest_dir).replace(os.sep, "/")
                _lt = (it.get("link_labels") or {}).get(_oid) or (_o.get("link_labels") or {}).get(it["id"])
                _lt_lab = "・".join(_lt) if _lt else None
                _sec.append(f"- {vlabel('type', _o.get('type'))}: {_item_link(_oid, _rel)}" + (f"（{_lt_lab}）" if _lt_lab else ""))
            for _oid in _unknown:
                _sec.append(f"- {_oid}")
            if _sec:
                _rel_out += [f"### {_lab}", ""] + _sec + [""]
        if _rel_out:
            out += ["", "## 上流・下流", ""] + _rel_out[:-1]
        # A table of contents for long files only: six or more
        # (3.00 items carry fewer sections than legacy items),
        # sections (#579). Shorter pages are quicker to scan by
        # their headings than by a contents list, and the list
        # goes after the 概要 section so the page opens with what
        # the item is, not with a long list of links. Headings
        # inside code fences are not sections. Anchors are
        # numbered in final document order (headings before the
        # contents list, the 目次 heading itself, then the rest),
        # matching how GitHub numbers them: every heading level
        # (# to ######, the title included) reserves its slug, so
        # a ### heading in the description sharing a generated
        # section's name keeps the plain anchor and the contents
        # link lands on the section, and a duplicate after a
        # 概要-1 heading becomes 概要-2 rather than colliding
        # with it (the used-slug set below, as in build.py's
        # _single_markdown).
        _heads = []
        _all_heads = []
        _fence = None
        for _i, ln in enumerate(out):
            _fm = re.match(r"^ {0,3}(`{3,}|~{3,})(.*)$", ln)
            if _fence is None and _fm and not (_fm.group(1)[0] == "`" and "`" in _fm.group(2)):
                _fence = (_fm.group(1)[0], len(_fm.group(1)))
                continue
            if _fence is not None:
                if _fm and _fm.group(1)[0] == _fence[0] and len(_fm.group(1)) >= _fence[1] \
                        and not _fm.group(2).strip():
                    _fence = None
                continue
            _hm = re.match(r"^ {0,3}#{1,6}(?:[ \t]+(.*))?$", ln)
            if _hm:
                _text = re.sub(r"[ \t]+#+$", "", (_hm.group(1) or "").strip())
                _all_heads.append((_i, _text, ln.startswith("## ")))
            if ln.startswith("## "):
                _heads.append((_i, ln[3:]))
        if len(_heads) >= 6:
            _seen: dict = {}
            _used: set = set()
            _anchors: dict = {}

            def _number(_key, _text):
                _base = _anchor(_text)
                _n = _seen.get(_base, 0)
                _a = _base if _n == 0 else f"{_base}-{_n}"
                while _a in _used:
                    _n += 1
                    _a = f"{_base}-{_n}"
                _seen[_base] = _n + 1
                _used.add(_a)
                if _key is not None:
                    _anchors[_key] = _a

            for _i, _h, _listed in _all_heads:
                if _i < _toc_at:
                    _number(_i if _listed else None, _h)
            _number("toc", "ページ内目次")
            for _i, _h, _listed in _all_heads:
                if _i >= _toc_at:
                    _number(_i if _listed else None, _h)
            _toc = [f"- {_md_link(_h, '#' + _anchors[_i])}" for _i, _h in _heads]
            _pre = [] if _toc_at == 0 or not out[_toc_at - 1].strip() else [""]
            out = out[:_toc_at] + _pre + ["## ページ内目次", ""] + _toc + [""] + out[_toc_at:]
        out += ["", "---", ""]
        if _prevnext:
            out += [_prevnext, ""]
        out += ["> 識別: " + "｜".join(_ident), ">",
                "> 生成物につき編集禁止。", "> 正本は specs/ のYAMLである。",
                "> このファイルは現在の項目のみを載せており、全仕様ではない。"]
        text = "\n".join(out).rstrip("\n") + "\n"
        (dest_dir / f"{it['id']}.md").write_text(text, encoding="utf-8")
        count += 1


def _glossary_columns():
    columns = _data.get("glossary_columns") or glossary_columns()

    def cells(row):
        return [_join_or_str(row.get(key)) for key in columns]

    return list(columns.values()), cells


def _glossary_appendix():
    return _registry_appendix(
        "glossary.yaml", "terms", "用語集", *_glossary_columns(),
        users_field="uses_terms", users_key="term", key_field="term")


def _open_questions(o):
    """An item's open questions as a list. The schema requires a
    list of strings; a lone string (seen when validation is
    skipped) still counts as one matter, not one per character."""
    _qs = o.get("open_questions") if isinstance(o, dict) else None
    if isinstance(_qs, str):
        return [_qs] if _qs else []
    if isinstance(_qs, list):
        return [q for q in _qs if q not in (None, "")]
    return []


def _screen_overview_diagram():
    """All screen transitions in one picture, for the screen
    transitions page in _project. Nodes are screen IDs, so
    screens sharing a title stay separate, as in the per-item
    diagrams and the HTML overview."""
    names: list = []
    edges: list = []

    def _add(v):
        if v not in names:
            names.append(v)

    for oid in sorted(items):
        o = items[oid]
        if not isinstance(o, dict) or o.get("type") != "screen":
            continue
        for r in o.get("transitions") or []:
            if not isinstance(r, dict):
                continue
            v = r.get("to")
            if v in (None, ""):
                continue
            _add(oid)
            _add(str(v))
            edges.append((oid, str(v), r.get("on", r.get(True))))
    if not edges:
        return None
    ids = _node_ids(names, "n")
    lines = ["```mermaid", "flowchart TD"]
    for n in names:
        _disp = _item_display_name(n) if n in items else n
        lines.append(f'    {ids[n]}["{_mermaid_name(_disp)}"]')
    lines.extend(_diagram_edges(ids, edges))
    lines.append("```")
    return "\n".join(lines)

_CHANGE_KIND_LABELS = {"add": "追加", "modify": "変更", "delete": "削除", "deprecate": "廃止"}
_CHANGE_STATUS_LABELS = {s: s for s in ("承認待ち", "提示待ち", "承認前", "承認済み", "完了", "取り下げ")}
_IMPACT_DIRECTION_LABELS = {"upstream": "上流", "downstream": "下流", "both": "両方向"}
_IMPACT_DISPOSITION_LABELS = {"follow": "追随する", "unaffected": "影響なし"}


# --- プロジェクト共通ページと目次 ---
#
# 現行版の _project ページ（プロジェクト設定・登録簿・画面遷移図・
# データ関連図・未決事項・変更提案一覧/詳細）と目次の見せ方を保ち、
# 3.00固有の確認ダイジェスト・トレーサビリティ対応表・繋がり図・
# ジョブ依存図を同じ体裁で足す。判定は変換層が組み立てた
# digest / coverage / edges / paths をそのまま描く。

_CHANGE_STATES = list(_CHANGE_STATUS_LABELS)
_REGISTRY_SOURCE = {
    "params": "params.yaml", "errors": "errors.yaml", "logs": "logs.yaml",
    "systems": "external_systems.yaml", "metrics": "metrics.yaml",
    "calendars": "calendars.yaml", "notifications": "notifications.yaml",
    "design": "design.yaml", "glossary": "glossary.yaml",
}
_REGISTRY_DESCRIPTIONS = {
    "glossary.yaml": "用語の定義を集めたページ",
    "params.yaml": "パラメータの値と意味を集めたページ",
    "design.yaml": "デザイントークンの分類・値・使い方を集めたページ",
    "errors.yaml": "エラーとメッセージ・重大度・対処を集めたページ",
    "logs.yaml": "ログと重大度・契機・記録項目を集めたページ",
    "systems.yaml": "外部システムと連携インターフェースを集めたページ",
    "metrics.yaml": "指標の単位・集計方法・計測元を集めたページ",
    "calendars.yaml": "カレンダーの営業日の規則と例外日を集めたページ",
    "notifications.yaml": "通知と契機・通知手段・宛先・通知内容を集めたページ",
}


def _md_table(header, rows):
    """共通ページの表。セルは _md_cell でそろえて逃がす。"""
    if not rows:
        return ["ありません。"]
    lines = ["| " + " | ".join(_md_cell(h) for h in header) + " |",
             "|" + "---|" * len(header)]
    for row in rows:
        lines.append("| " + " | ".join(_md_cell(c) for c in row) + " |")
    return lines


def _rel(target, from_dir):
    return os.path.relpath(target, from_dir).replace(os.sep, "/")


def _item_rel(item_id, items_dir, from_dir):
    return _rel(items_dir / item_dirs[item_id] / f"{item_id}.md", from_dir)


def _item_cell(item_id, items_dir, from_dir):
    if item_id in items:
        return _item_link(item_id, _item_rel(item_id, items_dir, from_dir))
    return str(item_id)


def _change_rel(stem, items_dir, from_dir):
    return _rel(items_dir / "changes" / f"change-{stem}.md", from_dir)


def _coverage_guide(labels):
    lines = [f"- {label}　{explanation}" for label, explanation in COVERAGE_GUIDE.items()
             if label in labels]
    if "接続あり" in labels:
        lines.insert(0, f"- {SCOPE_COVERAGE_GUIDE}")
    return lines


def _page(title, note, sections, *, change=False):
    back = "[仕様目次](../../spec.md)"
    if change:
        back += " ＞ [変更提案](../_project/changes.md)"
    out = [f"# {title}", "", f"{back} ＞ {_md_link_text(title)}", ""]
    for heading, lines in sections:
        if heading:
            out += [f"## {heading}", ""]
        out += list(lines) + [""]
    if note:
        out += ["---", "", note]
    return "\n".join(out).rstrip("\n") + "\n"


def _graph_mermaid(include_registries):
    edges = [e for e in _data.get("edges") or []
             if include_registries or (e["source"] in items and e["target"] in items)]
    if not edges:
        return None
    names = []
    for e in edges:
        for key in (e["source"], e["target"]):
            if key not in names:
                names.append(key)
    ids = _node_ids(names, "n")
    labels = {}
    for e in edges:
        labels[e["source"]] = e["source_label"]
        labels[e["target"]] = e["target_label"]
    lines = ["```mermaid", "flowchart TD"]
    for n in names:
        lines.append(f'    {ids[n]}["{_mermaid_name(labels[n])}"]')
    lines.extend(_diagram_edges(ids, (
        (e["source"], e["target"], e.get("label")) for e in edges)))
    lines.append("```")
    return "\n".join(lines)


def _question_cell(q, items_dir, from_dir):
    if q["kind"] == "item" and q["id"] in items:
        return _item_cell(q["id"], items_dir, from_dir)
    if q["kind"] == "change":
        return _md_link(q["id"], _change_rel(q["stem"], items_dir, from_dir))
    return q["label"]


def _source_cell(row, items_dir, from_dir):
    if row["kind"] == "item" and row["id"] in items:
        return _item_cell(row["id"], items_dir, from_dir)
    return _md_link(row["id"], _change_rel(row["stem"], items_dir, from_dir))


def _node_cell(key, label, items_dir, from_dir):
    if key in items:
        return _item_cell(key, items_dir, from_dir)
    if ":" in key:
        kind, name = key.split(":", 1)
        legacy = {"external_systems": "systems"}.get(kind, kind)
        if _registries.get(legacy):
            # 削除された登録簿行はアンカー対応表に無いので、存在しない
            # アンカーへのリンクにせずラベルだけにする（HTML側も同じ）。
            anchors = _reg_anchor_map(
                f"{legacy}.yaml", next(iter(_registries[legacy])),
                _registry_key_field(legacy))
            if name in anchors:
                return _md_link(
                    label,
                    f"{_rel(items_dir / '_project' / f'registry-{legacy}.md', from_dir)}#{anchors[name]}")
    return label


def _route_lines(route):
    if not route:
        return []
    return [f"{route['label']}ルート（選んだ人: {route['actor']}）", "", str(route["reason"])]


# 単一版の結合時にだけ、入力例の角括弧をリンクの書き換えから保護する。
_EXAMPLE_BRACKET = "\x00tora-example-bracket\x00"


def _bugfix_text(value):
    """入力例のコードスパンを保ち、本文でだけHTMLの解釈を防ぐ。"""
    parts = []
    start = 0
    for match in _CODE_SPAN.finditer(value):
        parts.append(escape(value[start:match.start()], quote=False))
        parts.append(match.group())
        start = match.end()
    parts.append(escape(value[start:], quote=False))
    text = "".join(parts)
    return text.replace("[", _EXAMPLE_BRACKET) if _data.get("single") else text


def _proposal_sections(data):
    bugfix = data.get("bugfix")
    sections = [(title, [_bugfix_text(value)]) for title, value in (bugfix or {}).items()]
    if bugfix:
        sections.append(("修正後の動作", [_bugfix_text(data["proposal"])]))
    elif "proposal_label" in data:
        sections.append((data["proposal_label"], [str(data["proposal"] or "（提案内容なし）")]))
    elif data.get("proposal") is not None:
        sections.append(("受入条件（変更提案）", [str(data["proposal"])]))
    if data.get("preserved_behaviors"):
        sections.append(("変えない振る舞い", [
            "- " + (_bugfix_text(value) if bugfix else value) for value in data["preserved_behaviors"]]))
    return sections


def _topics_title(questions, confirmations):
    title = f"決まっていないこと（{len(questions)}件）"
    if not _data.get("single"):
        title += f"・確認待ちの論点（{len(confirmations)}件・レビュー以前）"
    return title


def _topic_sections(questions, confirmations, items_dir, proj_dir, *, listing=False):
    sections = []
    if questions or not listing:
        title = "一覧" if listing else f"決まっていないこと（{len(questions)}件）"
        rows = [[_question_cell(row, items_dir, proj_dir), row["text"]] for row in questions]
        sections.append((title, _md_table(["項目・変更ID", "内容"], rows)))
    if confirmations:
        # 表示だけをまとめる。件数は集約前の論点数、対象の順序は入力順を保つ。
        grouped = {}
        for row in confirmations:
            target = _question_cell(row, items_dir, proj_dir)
            grouped.setdefault(row["text"], []).append(target)
        rows = [["、".join(targets), text] for text, targets in grouped.items()]
        sections.append((f"確認待ちの論点（{len(confirmations)}件）",
                         _md_table(["項目・変更ID", "内容"], rows)))
    return sections


def _registration_summary(digest):
    # 論点数は表に出し、項目ごとの登録数は元の集計からそのまま表示する。
    summary = digest.get("confirmation_summary", "")
    return summary.partition("　項目の確認待ち　")[2]


def _next_actions(actions):
    lines = ["> **次にすること**", ">"]
    if len(actions) == 1:
        return lines + [f"> {actions[0]}"]
    return lines + [f"> {i}. {action}" for i, action in enumerate(actions, 1)]


_COVERAGE_LABELS = {
    "承認済みあり": "承認済みのテストがある項目",
    "接続あり・承認未確認": "テストはあるが承認が未確認の項目",
    "未承認のみ": "未承認のテストしかない項目",
    "削除済みのみ": "削除済みのテストしかない項目",
    "TEST未接続": "テストがつながっていない項目",
}


def _changed_breakdown(changed):
    unknown = sum(row.get("state") == "比較不能" for row in changed)
    confirmed = len(changed) - unknown
    parts = []
    if confirmed:
        parts.append(f"変更を確認{confirmed}件")
    if unknown:
        parts.append(f"比較不能{unknown}件")
    return "・".join(parts)


def _project_actions(digest, items_dir, proj_dir, digest_link=""):
    """目次からは確認ダイジェストへ、ダイジェストからは変更の詳細へ案内する。"""
    actions = []
    if waiting := digest.get("waiting"):
        if digest_link:
            ids = "、".join(_md_link_text(w["id"]) for w in waiting)
            lead = f"承認待ちの変更「{ids}」は{digest_link}で"
        else:
            ids = "、".join(_md_link(w["id"], _change_rel(w["stem"], items_dir, proj_dir))
                           for w in waiting)
            lead = f"承認待ちの変更「{ids}」の"
        actions.append(lead + "差分と詳細を確認し、承認するか判断してください。")
    for hint in digest.get("presentation_hints") or []:
        text = _md_link_text(hint)
        if digest_link:
            text = text.replace("差分と詳細を確認", f"{digest_link}で差分と詳細を確認")
        actions.append(text)
    pending = []
    if questions := digest.get("questions"):
        pending.append(f"決まっていないこと{len(questions)}件")
    if confirmations := digest.get("confirmations"):
        pending.append(f"確認待ちの論点{len(confirmations)}件")
    prefix = f"{digest_link}で" if digest_link else ""
    if pending:
        actions.append(prefix + "と".join(pending) + "に回答してください。")
    if changed := digest.get("changed"):
        actions.append(f"{prefix}承認後の再確認項目{len(changed)}件（{_changed_breakdown(changed)}）を再確認してください。")
    return actions


def _digest_sections(items_dir, proj_dir):
    digest = _data.get("digest") or {}
    questions = digest.get("questions") or []
    confirmations = digest.get("confirmations") or []
    topics = _topic_sections(questions, confirmations, items_dir, proj_dir)
    if digest.get("delta"):
        actions = ["承認対象と影響範囲、差分を確認し、承認するか判断してください。"]
        if questions or confirmations:
            actions.append("決まっていないことや確認待ちの論点に回答してください。")
        sections = [(None, _next_actions(actions)), (None, [f"変更ID　{digest['change_id']}　基準リビジョン　{digest['base_label']}"])]
        sections.extend(_proposal_sections(digest))
        if digest.get("route"):
            sections.append(("工程の重さ", _route_lines(digest["route"])))
        target_rows = []
        for operation in ("追加", "更新", "削除"):
            targets = [t for t in digest.get("targets") or []
                       if t["operation"] == operation]
            target_rows.append([operation, "、".join(
                _node_cell(t["key"], t["label"], items_dir, proj_dir)
                for t in targets) or "なし"])
        sections.append((None, _details("承認対象と影響範囲", [
            "対象とその上流の仕様が、この詳細に含まれます。", "",
        ] + _md_table(["操作", "項目・登録簿"], target_rows))))
        differences = []
        setting_changes = digest.get("setting_changes") or []
        if setting_changes:
            differences.extend(_md_table(["項目", "変更前", "変更後"], [
                [c["label"], _md_project_purpose(c["before"]), _md_project_purpose(c["after"])]
                for c in setting_changes
            ]))
        changes = digest.get("changes") or []
        if digest.get("bugfix") and not changes and not differences:
            differences.append("仕様の差分は0件です。")
        elif changes or not differences:
            if differences:
                differences.append("")
            differences.extend(_md_table(
                ["操作", "対象", "変更した欄"],
                [[c["action"],
                  _node_cell(c["key"], c["label"], items_dir, proj_dir),
                  "、".join(c["fields"])] for c in changes]))
        sections.append(("差分", differences))
        sections.extend(topics)
        sections.append(("承認するとどうなるか",
                         list(digest.get("approval_guide") or [])))
        return sections
    waiting = digest.get("waiting") or []
    changed = digest.get("changed") or []
    counts = digest.get("coverage_counts") or {}
    actions = _project_actions(digest, items_dir, proj_dir)
    summary = _md_table(["数えるもの", "件数"], [
        ["承認待ちの変更（承認の判断が必要なもの）", f"{len(waiting)}件"],
        ["決まっていないこと（回答・判断が必要なもの）", f"{len(questions)}件"],
        ["確認待ちの論点（レビュー以前のもの）", f"{len(confirmations)}件"],
        ["承認後の再確認項目（変更を確認・比較不能）", f"{len(changed)}件" + (f"（{_changed_breakdown(changed)}）" if changed else "")],
    ])
    if registrations := _registration_summary(digest):
        summary += ["", f"項目の確認待ち　{registrations}"]
        # 変更提案がない場合や承認以降の登録は、論点が0件でも項目に残る。
        targets = [_item_cell(key, items_dir, proj_dir) for key, item in items.items()
                   if item.get("pending_confirmations")]
        if targets:
            counts_label = registrations.removesuffix("（登録数）")
            actions.append(f"項目の確認待ち（{counts_label}）は、"
                           f"{'、'.join(targets)}の「確認待ち」欄で確認してください。")
    sections = [
        (None, _next_actions(actions or ["現在、確認や回答が必要な事項はありません。"])),
        ("確認の要点", summary),
    ]
    waiting_rows = _md_table(["変更", "内容"], [
        [_md_link(w["id"], _change_rel(w["stem"], items_dir, proj_dir)),
         f"{w['proposal']}　工程は{w['phase']}です。{w['guide']}"]
        for w in waiting])
    sections.append((f"承認待ちの変更（{len(waiting)}件）",
                     [digest["waiting_hint"]] if digest.get("waiting_hint") else waiting_rows))
    preserved_rows = [[_md_link(w["id"], _change_rel(w["stem"], items_dir, proj_dir)), behavior]
                      for w in waiting for behavior in w.get("preserved_behaviors") or []]
    if preserved_rows:
        sections.append(("変えない振る舞い", _md_table(
            ["変更ID", "変えない振る舞い"], preserved_rows)))
    route_rows = [[_md_link(w["id"], _change_rel(w["stem"], items_dir, proj_dir)),
                   f"{w['route']['label']}（選んだ人: {w['route']['actor']}）", w["route"]["reason"]]
                  for w in waiting if w.get("route")]
    if route_rows:
        sections.append(("工程の重さ", _md_table(
            ["変更ID", "ルート", "理由"], route_rows)))
    sections.extend(topics)
    sections.append((f"承認後の再確認項目（{len(changed)}件" + (f"：{_changed_breakdown(changed)}" if changed else "") + "）", _md_table(
        ["対象", "承認時の変更ID", "現在の状態"],
        [[_node_cell(c["key"], c["label"], items_dir, proj_dir),
          "、".join(_md_link(x["id"], _change_rel(x["stem"], items_dir, proj_dir))
                    for x in c["changes"]),
          c["state"]] for c in changed])))
    decisions = digest.get("decisions") or {}
    for heading, key in (("決まったこと", "agreed"),
                         ("おまかせで決めたこと", "delegated")):
        rows = decisions.get(key) or []
        sections.append((None, _details(f"{heading}（{len(rows)}件）", _md_table(
            ["決定記録・変更ID", "内容", "委任範囲・理由"],
            [[_source_cell(d, items_dir, proj_dir), d["text"], d["note"]]
             for d in rows]))))
    targets = digest.get("targets") or []
    sections.append((None, _details("承認対象と影響範囲", _md_table(
        ["変更ID", "状態", "対象", "影響候補"],
        [[_md_link(t["id"], _change_rel(t["stem"], items_dir, proj_dir)),
          " ".join(filter(None, (t["state"], t.get("approval_notice")))),
          "、".join(_node_cell(k, label, items_dir, proj_dir)
                    for k, label in zip(t["target_keys"], t["targets"])) or "なし",
          "、".join(_node_cell(k, label, items_dir, proj_dir)
                    for k, label in zip(t["impact_keys"], t["impacts"])) or "なし"]
         for t in targets]))))
    sections.append(("承認するとどうなるか",
                     list(digest.get("approval_guide") or [])))
    coverage = _md_table(["状態", "件数"], [
        [_COVERAGE_LABELS.get(label, label), f"{count}件"] for label, count in counts.items()
    ])
    sections.append(("テストのつながり", [
        *coverage, "",
        *_details("テストのつながりの見方", _coverage_guide(counts)), "",
        "[トレーサビリティ対応表](matrix.md)"]))
    return sections


def _write_digest(items_dir, proj_dir):
    text = _page(
        "確認ダイジェスト",
        "生成物につき編集禁止。\n承認の判断に必要な要点を集めたページです。",
        _digest_sections(items_dir, proj_dir))
    (proj_dir / "digest.md").write_text(text, encoding="utf-8")


def _write_matrix(items_dir, proj_dir):
    rows = []
    for c in _data.get("coverage") or []:
        tests = "、".join(
            _item_cell(t["id"], items_dir, proj_dir) if t["id"] in items
            else t["label"] for t in c["tests"]) or "なし"
        rows.append([_item_cell(c["id"], items_dir, proj_dir),
                     c["state"], tests,
                     "、".join(c["removed"]) or "なし"])
    # 直接の参照は項目同士だけにし、下の繋がり図と範囲をそろえる。
    # 登録簿への参照は繋がり図ページと項目ページで見られる。
    ref_rows = [[_node_cell(e["source"], e["source_label"], items_dir, proj_dir),
                 e["label"],
                 _node_cell(e["target"], e["target_label"], items_dir, proj_dir)]
                for e in _data.get("edges") or []
                if e["source"] in items and e["target"] in items]
    diagram = _graph_mermaid(False)
    coverage = _md_table(["項目", "到達区分", "TEST", "削除されたTEST"], rows)
    if rows:
        coverage += ["", *_coverage_guide({row[1] for row in rows})]
    sections = [
        ("テストのつながり", coverage),
        ("直接の参照", _md_table(["項目", "関係", "参照先"], ref_rows)),
        ("繋がり図", ([diagram, "",
                       "*読み方　矢印は参照する側から参照先へ向かい、ラベルは関係の種類を表す。*"]
                      if diagram else ["関係はまだない。"])),
    ]
    text = _page(
        "トレーサビリティ対応表",
        "生成物につき編集禁止。\n各項目とテストのつながりと、"
        "項目同士の直接の参照を集めたページである。",
        sections)
    (proj_dir / "matrix.md").write_text(text, encoding="utf-8")


def _write_graph(items_dir, proj_dir):
    diagram = _graph_mermaid(True)
    path_rows = [[p["distance"],
                  " → ".join(_node_cell(step["key"], step["label"],
                                        items_dir, proj_dir)
                             for step in p["path"])]
                 for p in _data.get("paths") or []]
    sections = [
        ("繋がり図", ([diagram, "",
                       "*読み方　矢印は参照する側から参照先へ向かい、ラベルは関係の種類を表す。\n登録簿の行もノードになる。*"]
                      if diagram else ["関係はまだない。"])),
        ("下流への経路", _md_table(["距離", "経路"], path_rows)
         if path_rows else ["経路はない。"]),
    ]
    text = _page(
        "繋がり図",
        "生成物につき編集禁止。\n項目と登録簿の繋がり全体と、"
        "上流から下流への経路を集めたページである。",
        sections)
    (proj_dir / "graph.md").write_text(text, encoding="utf-8")


def _jobs_diagram():
    jobs = {i: it for i, it in items.items() if it.get("type") == "job"}
    if not jobs:
        return None, jobs
    names = []
    edges = []
    for job_id in sorted(jobs):
        if job_id not in names:
            names.append(job_id)
        for dep in jobs[job_id].get("job_dependencies") or []:
            if not isinstance(dep, dict) or str(dep.get("job_ref")) not in jobs:
                continue
            if str(dep["job_ref"]) not in names:
                names.append(str(dep["job_ref"]))
            edges.append((str(dep["job_ref"]), job_id, dep.get("condition")))
    if not edges:
        return None, jobs
    ids = _node_ids(names, "n")
    lines = ["```mermaid", "flowchart TD"]
    for n in names:
        lines.append(f'    {ids[n]}["{_mermaid_name(_item_display_name(n))}"]')
    lines.extend(_diagram_edges(ids, edges))
    lines.append("```")
    return "\n".join(lines), jobs


def _write_jobs(items_dir, proj_dir):
    diagram, jobs = _jobs_diagram()
    if not jobs:
        return
    if diagram:
        body = [diagram, "",
                "*読み方　矢印は前提ジョブから後続ジョブへ向かい、ラベルは待つ条件を表す。*"]
    else:
        body = _md_table(["ジョブ", "説明"], [
            [_item_cell(i, items_dir, proj_dir),
             str(jobs[i].get("summary") or jobs[i].get("description") or "")]
            for i in sorted(jobs)])
    text = _page(
        "ジョブ依存図",
        "生成物につき編集禁止。\nジョブ同士の依存を集めたページである。",
        [(None, body)])
    (proj_dir / "jobs.md").write_text(text, encoding="utf-8")


def _registry_key_field(legacy):
    return {
        "glossary": "term", "params": "name", "design": "name",
        "errors": "code", "logs": "event", "systems": "name",
        "metrics": "name", "calendars": "name",
        "notifications": "event",
    }.get(legacy)


def _write_change_detail(tora, items_dir, changes_dir):
    sections = []
    if tora.get("approval_notice"):
        sections.append(("承認の状況", [tora["approval_notice"]]))
    sections.extend(_proposal_sections(tora))
    if tora.get("route"):
        sections.append(("工程の重さ", _route_lines(tora["route"])))
    sections.append(("変更の種類", [str(tora["kind"])]))
    sections.append(("基準リビジョン", [tora["base_label"]]))
    if withdrawal := tora.get("withdrawal"):
        sections.append(("取り下げ", _md_table(["項目", "内容"], [
            ["取り下げの判断者", withdrawal["actor"]],
            ["取り下げ日時", withdrawal["at"]],
            ["取り下げ理由", withdrawal["reason"]]])))
    target_rows = []
    for operation in ("追加", "更新", "削除"):
        targets = [t for t in tora["targets"] if t["operation"] == operation]
        target_rows.append([operation, "、".join(
            _node_cell(t["key"], t["label"], items_dir, changes_dir)
            for t in targets) or "なし"])
    sections.append(("変更対象",
                     _md_table(["操作", "項目・登録簿"], target_rows)))
    sections.append(("参照資料", _md_table(
        ["資料", "版"],
        [[r["source"], r["version"]] for r in tora["references"]])))
    rows = []
    for imp in tora["impacts"]:
        successor = imp["successor"]
        if successor and imp.get("successor_stem"):
            successor = _md_link(
                successor,
                _change_rel(imp["successor_stem"], items_dir, changes_dir))
        rows.append([_node_cell(imp["key"], imp["label"], items_dir, changes_dir),
                     imp["action"], imp["reason"], successor or "—"])
    sections.append(("影響候補",
                     _md_table(["項目", "判断", "理由", "引き継ぎ先"], rows)))
    if tora["stop_reasons"]:
        sections.append(("停止理由", list(tora["stop_reasons"])))
    if tora.get("guide"):
        sections.append(("次の行動", [tora["guide"]]))
    for intake in tora.get("intake") or []:
        lines = [intake["path"], "",
                 "粒度確認済み" if intake["confirmed"] else "粒度未確認", ""]
        lines += _md_table(
            ["根拠の位置", "対応状態", "項目"],
            [[e["locator"], e["status"],
              "、".join(_node_cell(k, label, items_dir, changes_dir)
                        for k, label in zip(e["keys"], e["items"])) or "なし"]
             for e in intake["entries"]])
        if intake.get("judgments"):
            lines += ["", "判断:"] + [
                f"- {j['topic']}（{'解決済み' if j['resolved'] else '未解決'}）"
                for j in intake["judgments"]]
        sections.append(("原典対応表", lines))
    text = _page(
        f"変更提案　{tora['id']}",
        "生成物につき編集禁止。\n正本は specs/changes の変更記録である。",
        sections, change=True)
    (changes_dir / f"change-{tora['stem']}.md").write_text(
        text, encoding="utf-8")


def _write_project_common(items_dir):
    proj_dir = items_dir / "_project"
    proj_dir.mkdir(parents=True, exist_ok=True)
    changes_dir = items_dir / "changes"
    changes_dir.mkdir(parents=True, exist_ok=True)
    project = _proj.get("project") or {}
    counts = _proj.get("counts") or {}
    sections = []
    if _data.get("overview"):
        src = (data_uri("image/svg+xml", _data["overview"].encode())
               if _data.get("single") else "assets/overview.svg")
        sections.append((None, [f"![プロジェクト概要図]({src})"]))
    info_rows = [
        ["題名", project.get("title", "")],
        *[[label, _md_project_purpose(project.get(key))]
          for key, label in OVERVIEW_LABELS.items() if key == "purpose" or project.get(key)],
        ["対象範囲", project.get("scope", "")],
        ["対象領域", "、".join(d["title"] for d in _proj.get("domains") or []) or "なし"],
        ["有効な機能パック", "、".join(_proj.get("packs") or [])],
        ["仕様項目", counts.get("項目", "")],
        ["登録簿の登録件数", counts.get("登録", "")],
        ["変更のまとまり", counts.get("変更単位", "")],
    ]
    sections.append(("プロジェクト", _md_table(["項目", "内容"], info_rows)))
    req_rows = []
    for req_id in _proj.get("requirements") or []:
        if req_id in items:
            req_rows.append([_item_cell(req_id, items_dir, proj_dir),
                             "、".join(items[req_id].get("state_labels")
                                       or [items[req_id].get("status", "")]),
                             items[req_id].get("summary")
                             or items[req_id].get("description", "")])
    if req_rows:
        sections.append(("要件", _md_table(["要件", "状態", "概要"], req_rows)))
    domains = _proj.get("domains") or []
    if domains:
        sections.append(("ドメイン", _md_table(
            ["ID", "題名"], [[d["id"], d["title"]] for d in domains])))
    if _proj.get("statuses"):
        states = [f"- {s}" for s in _proj["statuses"]]
        if "変更対象外" in _proj["statuses"]:
            states += ["", OUTSIDE_CHANGE_GUIDE]
        sections.append(("状態", states))
    id_rules = _proj.get("id_rules") or {}
    if id_rules:
        lines = [str(id_rules.get("format", "")), ""]
        lines += _md_table(["コード", "種別"],
                           [[code, TYPE_CODE_LABELS.get(code, code)]
                            for code in id_rules.get("types") or []])
        sections.append((None, ["<details>", "<summary>ID形式</summary>", "", *lines, "", "</details>"]))
    audience = (_proj.get("review_policy") or {}).get("audience")
    if audience:
        sections.append(("レビュー方針", [f"利用者範囲: {vlabel('audience', audience)}（{audience}）"]))
    components = _proj.get("components") or []
    if components:
        sections.append(("担当区分", _md_table(
            ["ID", "名称", "説明"],
            [[c.get("id", ""), c.get("name", ""), c.get("description", "")]
             for c in components if isinstance(c, dict)])))
    text = _page(
        "プロジェクト概要",
        _proj.get("notice", ""),
        sections)
    (proj_dir / "project.md").write_text(text, encoding="utf-8")

    _write_digest(items_dir, proj_dir)
    _write_matrix(items_dir, proj_dir)
    _write_graph(items_dir, proj_dir)
    _write_jobs(items_dir, proj_dir)

    # 登録簿ページ。用語集は他の登録簿と同じ体裁で置く。
    for fname, lines in list(_APPENDICES):
        stem = fname[:-5]
        heading = next((i for i, line in enumerate(lines)
                        if line.startswith("## ")), None)
        title = lines[heading][3:] if heading is not None else stem
        body = lines[heading + 1:] if heading is not None else lines
        while body and not body[0].strip():
            body = body[1:]
        text = _page(
            title,
            f"生成物につき編集禁止。\n正本は specs/yaml/{_REGISTRY_SOURCE.get(stem, fname)} である。",
            [(None, body)])
        (proj_dir / f"registry-{stem}.md").write_text(text, encoding="utf-8")
    glossary = _glossary_appendix()
    if glossary:
        heading = next((i for i, line in enumerate(glossary)
                        if line.startswith("## ")), None)
        body = glossary[heading + 1:] if heading is not None else glossary
        while body and not body[0].strip():
            body = body[1:]
        text = _page(
            "用語集",
            "生成物につき編集禁止。\n正本は specs/yaml/glossary.yaml である。",
            [(None, body)])
        (proj_dir / "registry-glossary.md").write_text(text, encoding="utf-8")

    screen_diagram = _screen_overview_diagram()
    if screen_diagram:
        text = _page(
            "画面遷移図",
            "生成物につき編集禁止。\n全画面の遷移を集めたページである。",
            [(None, [screen_diagram, "",
                     "*読み方　矢印は遷移の向きを表し、ラベルは操作と条件を表す。*"])])
        (proj_dir / "screens.md").write_text(text, encoding="utf-8")
    data_diagram = _data_overview_diagram()
    if data_diagram:
        text = _page(
            "データ関係図",
            "生成物につき編集禁止。\nデータ項目同士の関係を集めたページである。",
            [(None, [data_diagram, "",
                     f"*読み方　{DATA_DIAGRAM_NOTE}*"])])
        (proj_dir / "data.md").write_text(text, encoding="utf-8")

    digest = _data.get("digest") or {}
    questions = digest.get("questions") or []
    confirmations = digest.get("confirmations") or []
    # 承認資料では確認待ちの論点をダイジェストにだけ載せる。
    if _data.get("single"):
        confirmations = []
    if questions or confirmations:
        title = _topics_title(questions, confirmations)
        listing = _topic_sections(questions, confirmations, items_dir, proj_dir, listing=True)
        if registrations := _registration_summary(digest):
            listing.append((None, [f"項目の確認待ち　{registrations}"]))
        text = _page(
            title,
            "生成物につき編集禁止。", listing)
        (proj_dir / "open-questions.md").write_text(text, encoding="utf-8")

    # 変更提案の一覧と詳細。状態は3.00の導出状態で分ける。
    changes = _data.get("changes") or []
    sections = []
    for state in _CHANGE_STATES:
        group = [c for c in changes if c["state"] == state]
        if not group:
            continue
        rows = [[_md_link(c["id"],
                           _change_rel(c["stem"], items_dir, proj_dir)),
                 c["proposal"] or "（提案内容なし）",
                 " ".join(filter(None, (c["phase"], c.get("approval_notice")))),
                 "、".join(t["label"] for t in c["targets"]) or "対象ID未定"]
                for c in group]
        sections.append((f"{state}　{len(group)}件", _md_table(
            ["変更ID", "提案", "工程", "対象"], rows)))
    text = _page(
        "変更提案",
        f"生成物につき編集禁止。\n変更提案は{len(changes)}件である。",
        sections or [(None, ["変更提案はない。"])])
    (proj_dir / "changes.md").write_text(text, encoding="utf-8")
    for change in changes:
        _write_change_detail(change, items_dir, changes_dir)


def _index_items():
    out = [f"## 仕様項目（{len(items)}件）", ""]
    if not items:
        return out + ["ありません。", ""]
    # 追加の印も含めて比較し、例外行には状態の組み合わせを省略せずに載せる。
    states = Counter(_item_state(it) for it in items.values())
    common, count = states.most_common(1)[0]
    if count == len(items):
        out += [f"全項目が「{common}」です。", ""]
    else:
        out += [f"状態の記載がない項目は「{common}」です。", ""]
    if any("変更対象外" in state for state in states):
        out += [OUTSIDE_CHANGE_GUIDE, ""]
    by_type = {}
    for it in select_items(lambda it: True):
        by_type.setdefault(it.get("type"), []).append(it)
    for type_word, group in by_type.items():
        rows = []
        for it in group:
            link = _item_link(it["id"], f"markdown/items/{it['id']}.md")
            state = _item_state(it)
            if state != common:
                link += f"（{state}）"
            rows.append([link, it.get("summary") or it.get("description", "")])
        title = f"{vlabel('type', type_word)}（{len(group)}件）"
        out += _details(title, _md_table(["項目", "概要"], rows)) + [""]
    return out


def _index_registries():
    rows = []
    for fname, lines in _APPENDICES:
        stem = fname[:-5]
        title = next((line[3:] for line in lines if line.startswith("## ")), stem)
        entries = _registry(fname, next(iter(_registries.get(stem, {"": []}))))
        rows.append((fname, title, len(entries)))
    if terms := _registry("glossary.yaml", "terms"):
        rows.append(("glossary.yaml", "用語集", len(terms)))
    return [
        f"- [{title}](markdown/_project/registry-{fname[:-5]}.md)（{count}件）"
        f" — {_REGISTRY_DESCRIPTIONS.get(fname, '')}"
        for fname, title, count in rows
    ]


def _write_generated_index(items_dir):
    proj_dir = items_dir / "_project"
    project = _proj.get("project") or {}
    digest = _data.get("digest") or {}
    questions = digest.get("questions") or []
    confirmations = digest.get("confirmations") or []
    counts = _proj.get("counts") or {}
    packs = _proj.get("packs") or []
    changes = counts.get("変更単位", len(_data.get("changes") or []))
    registrations = counts.get("登録", 0)
    out = ["# 仕様目次", "", f"目的: {_md_cell(_md_project_purpose(project.get('purpose')))}", ""]
    if project.get("scope"):
        out += [f"対象範囲: {project['scope']}", ""]
    digest_link = "[確認ダイジェスト](markdown/_project/digest.md)"
    if digest.get("delta"):
        actions = [f"{digest_link}で、この変更の承認対象と差分を確認してください。"]
    else:
        actions = _project_actions(digest, items_dir, proj_dir, digest_link)
    if not actions:
        actions.append(f"承認待ちの変更はありません。内容を確認する場合は、まず{digest_link}を見てください。")
    out += _next_actions(actions) + [""]
    out += ["## この仕様書の規模", ""] + _md_table(["数えるもの", "件数"], [
        ["仕様項目（要件・仕様・画面・テストなど）", f"{len(items)}件"],
        ["登録簿の登録件数（用語・設定値・通知などの一覧）", f"{registrations}件"],
        [f"有効な機能パック（{'・'.join(packs) or 'なし'}）", f"{len(packs)}件"],
        ["変更のまとまり（承認・実装を進める単位）", f"{changes}件"],
    ]) + [""]
    digest_description = ("この変更の承認対象、影響範囲、差分、確認事項" if digest.get("delta")
                          else "承認待ちの変更、決まっていないこと、承認後の再確認項目、決まったこと、テストのつながり")
    out += [
        "## まず読むページ", "",
        f"- {digest_link} — {digest_description}",
        "- [プロジェクト概要](markdown/_project/project.md) — 目的・対象範囲・要件・有効な機能パック",
        f"- [変更提案](markdown/_project/changes.md) — 変更のまとまり{changes}件の一覧と詳細",
    ]
    if questions or (confirmations and not _data.get("single")):
        topics = _topics_title(questions, confirmations)
        out.append(f"- [{topics}の一覧](markdown/_project/open-questions.md)")
    out.append("")
    if summary := _registration_summary(digest):
        prefix = "" if questions or confirmations else "確認待ちの論点（0件・レビュー以前）　"
        out += [f"{prefix}項目の確認待ち　{summary}", ""]
    if _data.get("overview") and not _data.get("single"):
        out += ["![プロジェクト概要図](markdown/_project/assets/overview.svg)", ""]
    diagrams = [
        ("matrix", "トレーサビリティ対応表", "テストのつながりと直接の参照"),
        ("graph", "繋がり図", "項目と登録簿の繋がりと下流への経路"),
        ("screens", "画面遷移図", "全画面の遷移"),
        ("data", "データ関係図", "データ項目同士の関係"),
        ("jobs", "ジョブ依存図", "ジョブ同士の依存"),
    ]
    links = [f"- [{title}](markdown/_project/{stem}.md) — {description}"
             for stem, title, description in diagrams if (proj_dir / f"{stem}.md").exists()]
    out += _details(f"図と対応表（{len(links)}件）", links) + [""]
    out += _details(f"登録簿（登録件数の合計{registrations}件）", _index_registries() or ["ありません。"]) + [""]
    out += _index_items()
    if _proj.get("notice"):
        out += ["---", "", _proj["notice"]]
    (items_dir.parent / "spec.md").write_text(
        "\n".join(out).rstrip("\n") + "\n", encoding="utf-8")


def render_markdown(data, *, protect_examples=False):
    """変換済みデータからMarkdown生成物の {path: content} を返す。"""
    global items, item_dirs, _registries, _registry_meta, _proj
    global _reading_start, _comp_ids, _overview_rel, _data, _files, _dirs
    _data = data
    items = {it["id"]: it for it in data.get("items") or []}
    item_dirs = {item_id: pathlib.PurePosixPath("items") for item_id in items}
    _registries = data.get("registries") or {}
    _registry_meta = data.get("registry_meta") or {}
    _proj = dict(data.get("project") or {})
    if _proj.get("notice"):
        _proj["notice"] = _proj["notice"].replace("。確認", "。\n確認")
    _reading_start = []
    _overview_rel = None
    _comp_ids = [str(c["id"]) for c in _proj.get("components") or []
                 if isinstance(c, dict) and c.get("id")]
    _files = {}
    _dirs = set()
    _build_appendices()
    items_dir = _VPath("specs/markdown")
    items_dir.mkdir(parents=True, exist_ok=True)
    _write_generated_items(items_dir)
    _write_project_common(items_dir)
    _write_generated_index(items_dir)
    result = {}
    for path, text in _files.items():
        # 生成リンクの目印は描画の内部だけで使い、生成物には残さない。
        text = text.replace(_LINK_MARK, "").replace(_LINK_MARK_END, "")
        if not protect_examples:
            text = text.replace(_EXAMPLE_BRACKET, "[")
        # build が古い生成ページを判別するための共通マーカー。
        result[path] = f"{HEADER}\n\n{text}"
    return result
