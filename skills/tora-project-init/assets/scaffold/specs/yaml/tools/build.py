#!/usr/bin/env python3
"""Build human-readable per-item Markdown from YAML specs.
Usage: python3 build.py [specs_folder] [--no-validate] [--no-html]
Validation runs first by default: if validate.py reports errors, nothing is
generated and the build exits 1. After generation, check_generated.py verifies
the output against the source and the build fails if it does not match.
--no-validate is an explicit emergency bypass and prints a prominent warning.
After the Markdown output is swapped in, build_html.py regenerates the
browsing HTML (html/index.html) so it never goes stale; --no-html skips it.
Generated files are read-only in spirit: edit specs/ YAML, never generated/.
Output (under [specs_folder]/markdown/):
  <source layout>/<item id>.md   one file per item, mirroring the source folders
  _project/                      project settings and one file per registry
  index.md                       table of contents linking to every file
Outputs from before the per-item unification (the book files, the items
folder, and the generated HTML) are removed at the end of a build.
"""
import os
import pathlib
import re
import shutil
import subprocess
import sys

# Keep stdio in UTF-8 on every platform: on Windows the default
# console encoding (cp932) garbles the Japanese output (#475).
for _stream in (sys.stdout, sys.stderr):
    try:
        _stream.reconfigure(encoding="utf-8")
    except Exception:
        pass

import yaml


class UniqueKeyLoader(yaml.SafeLoader):
    """SafeLoader that raises on duplicate mapping keys (PyYAML normally overwrites silently)."""

def _unique_mapping(loader, node, deep=False):
    keys = []
    for key_node, _ in node.value:
        key = loader.construct_object(key_node, deep=deep)
        try:
            dup = key in keys
        except TypeError:
            dup = False
        if dup:
            raise ValueError(f"duplicate key: {key!r} at line {key_node.start_mark.line + 1}")
        keys.append(key)
    return yaml.SafeLoader.construct_mapping(loader, node, deep=deep)

UniqueKeyLoader.add_constructor(yaml.resolver.BaseResolver.DEFAULT_MAPPING_TAG, _unique_mapping)

def load_yaml(path):
    return yaml.load(path.read_text(encoding="utf-8"), Loader=UniqueKeyLoader)

_pos = [a for a in sys.argv[1:] if not a.startswith("--")]
root = pathlib.Path(_pos[0]) if _pos else pathlib.Path(__file__).resolve().parents[2]
if not (root / "yaml").is_dir():
    print(f"ERROR: {root}/yaml not found (the split layout specs/yaml + specs/markdown is required)")
    sys.exit(1)
_src = root / "yaml"

def _pfile(name):
    return _src / "_project" / name

def _registry(fname, key):
    """Load a registry file strictly: a broken registry aborts the build
    instead of silently dropping its table from the output."""
    f = _pfile(fname)
    if not f.exists():
        return []
    try:
        reg = load_yaml(f)
    except Exception as e:
        print(f"ERROR: {fname} cannot be parsed ({e})")
        sys.exit(1)
    if not isinstance(reg, dict) or not isinstance(reg.get(key) or [], list):
        print(f"ERROR: {fname} has an invalid structure ('{key}' must be a list)")
        sys.exit(1)
    return reg.get(key) or []

def find_tool(filename: str) -> pathlib.Path:
    project_tool = _src / "tools" / filename
    script_path = pathlib.Path(__file__).resolve()
    packaged_tool = script_path.parents[2] / "tora-validate" / "scripts" / filename
    adjacent_tool = script_path.parent / filename
    if project_tool.exists():
        return project_tool
    if packaged_tool.exists():
        return packaged_tool
    return adjacent_tool


# --- validation gate: never generate from invalid specs ---
if "--no-validate" in sys.argv:
    print("WARNING: validation SKIPPED by --no-validate (emergency bypass)")
else:
    _validate = find_tool("validate.py")
    _r = subprocess.run([sys.executable, str(_validate), str(root)], capture_output=True, text=True, env={**os.environ, "PYTHONUTF8": "1"}, encoding="utf-8", errors="replace")
    print(_r.stdout, end="")
    if _r.returncode != 0:
        print(_r.stderr, end="", file=sys.stderr)
        print("BUILD ABORTED: validation failed, nothing was generated.")
        sys.exit(1)
    print("validation gate: passed")

specs = _src
final_md = root / "markdown"
final_md.mkdir(parents=True, exist_ok=True)
# Generate into a temporary directory. The real output is replaced only
# after placement coverage and the post-build check pass, so a failed
# build never destroys the last good output.

out_md = root / ".markdown.tmp"
if out_md.exists():
    shutil.rmtree(out_md)
out_md.mkdir(parents=True)

SKIP_DIRS = {"_project", "_schemas", "_templates", "tools", "generated", "_plans"}
SKIP_FILES = {"project.yaml", "glossary.yaml", "params.yaml", "errors.yaml", "logs.yaml", "systems.yaml", "metrics.yaml", "calendars.yaml", "design.yaml", "notifications.yaml"}

items = {}
item_dirs: dict[str, pathlib.Path] = {}
for p in sorted(specs.rglob("*.yaml")):
    rel_dirs = p.relative_to(specs).parts[:-1]
    if not SKIP_DIRS.isdisjoint(rel_dirs) or p.name in SKIP_FILES:
        continue
    try:
        data = load_yaml(p)
    except Exception as e:
        print(f"ERROR: {p}: {e}"); sys.exit(1)
    if isinstance(data, dict) and "id" in data:
        if not isinstance(data["id"], str):
            print(f"ERROR: {p}: id must be a string"); sys.exit(1)
        items[data["id"]] = data
        item_dirs[data["id"]] = pathlib.Path(*rel_dirs) if rel_dirs else pathlib.Path(".")

def _layout_line(entry, dest):
    _state = str(entry["state"]).strip() if isinstance(entry.get("state"), str) and entry["state"].strip() else ""
    _dest = f"<{dest}>" if re.search(r"[\s()<>]", dest) else dest
    return f"![レイアウト図（{_state}）]({_dest})" if _state else f"![レイアウト図]({_dest})"

def _layout_entries(it):
    # layout is one mapping (the original single-figure form) or a list of
    # mappings, one per state ({state, file, binding}); normalize to a list
    _lay = it.get("layout")
    _entries = _lay if isinstance(_lay, list) else [_lay]
    return [e for e in _entries if isinstance(e, dict) and e.get("file")]

# layout figures are copied into the generated output at the path the item
# references, so the generated output is self-contained and the figures an
# approved item shows do not change when the source figure is later edited
# (the copy is refreshed only when the output is regenerated)
for _it in items.values():
    for _entry in _layout_entries(_it):
        _srcf = (specs / str(_entry["file"])).resolve()
        if specs.resolve() not in _srcf.parents or not _srcf.is_file():
            print(f"ERROR: layout file not found inside the source tree: {_entry['file']}"); sys.exit(1)
        _dstf = out_md / str(_entry["file"])
        _dstf.parent.mkdir(parents=True, exist_ok=True)
        shutil.copyfile(_srcf, _dstf)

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
        return ", ".join(str(vlabel(key, x)) for x in v)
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
    "component": "担当区分", "status": "状態", "version": "版", "owner": "担当者",
    "created": "作成日", "updated": "更新日", "approved_by": "承認者", "approved_at": "承認日", "approved_hash": "承認時ハッシュ", "tags": "タグ", "description": "説明",
    "rationale": "理由", "source": "出典", "priority": "優先度", "category": "分類", "verification_method": "検証方法", "tech_stack": "技術スタック", "design_rules": "デザインの決まり", "screen_rules": "画面の決まり", "display": "表示", "appearance": "見た目", "scope": "適用範囲", "policy": "方針", "reference": "参照", "directories": "フォルダ構成", "layers": "層構成", "classes": "クラス構成",
    "responsibility": "責務", "depends_on": "依存先", "args": "引数", "returns": "戻り値",
    "constraints": "制約", "acceptance": "受け入れ条件", "acceptance_refs": "受け入れ条件の参照先",
    "actors": "関係者", "preconditions": "事前条件", "postconditions": "事後条件", "invariants": "不変条件", "open_questions": "未決事項", "pending_confirmations": "実環境の確認待ち", "what": "確認すること", "evidence": "必要な証跡", "blocks": "止めるもの", "how": "検証方法", "fallback": "失敗時の扱い", "due": "期限",
    "suspect": "要再確認", "upstream_item": "変更された上流", "since": "付いた日", "via": "起点",
    "flow": "処理の流れ", "rules": "業務ルール", "exceptions": "例外処理",
    "fields": "項目", "validations": "入力チェック",
    "method": "メソッド", "path": "パス", "request": "リクエスト", "response": "レスポンス",
    "errors": "エラー", "metrics": "指標", "level": "詳細度", "approach": "方式",
    "structure": "構成", "processing": "処理内容", "context": "背景", "decision": "決定内容",
    "alternatives": "検討した代替案", "consequences": "影響", "steps": "手順", "expected": "期待結果", "given": "前提", "when": "操作", "then": "結果",
    "name": "名前", "label": "ラベル", "control": "入力部品", "required": "必須", "default": "既定値", "example": "例", "format": "形式",
    "measurement": "測定方法", "threshold": "しきい値",
    "condition": "条件",
    "message": "メッセージ", "code": "コード", "handling": "対応",
    "behavior": "振る舞い", "notes": "備考", "kind": "種別", "unit": "単位", "range": "範囲",
    "pattern": "パターン", "length": "長さ", "properties": "プロパティ", "schema": "スキーマ",
    "min": "最小", "max": "最大", "min_length": "最小文字数", "max_length": "最大文字数", "constraint": "制約",
    "endpoint": "エンドポイント", "auth": "認証", "summary": "概要", "operation": "操作内容",
    "item": "項目", "before": "変更前", "after": "変更後",
    "criterion": "変えない振る舞い", "note": "備考",
    "hops": "ホップ数", "disposition": "扱い", "impact_direction": "方向",
    "data_type": "データ型", "value": "値", "unique": "一意", "metric": "指標名", "body": "本文",
    "content_type": "コンテンツタイプ", "automation": "自動化", "components": "構成要素",
    "decisions": "関連する決定", "examples": "例", "functions": "機能", "inputs": "入力",
    "messages": "メッセージ", "outputs": "出力", "protocol": "プロトコル", "retention": "保持期間",
    "description_ref": "説明の参照先", "error_codes": "エラーコード", "log_events": "ログイベント", "metric_events": "計測イベント", "notification_events": "通知イベント", "notifications": "通知", "channel": "送信先", "calendar_ref": "営業日カレンダー", "target_scope": "対象範囲", "cutoff": "締め境界", "reprocess_input": "再処理時に使う入力", "zero_handling": "0件のときの扱い", "rerun": "再実行", "resume_unit": "再開単位", "output_handling": "再実行時の出力の扱い", "completion_check": "業務上の完了判定", "refs": "照合先", "criteria": "照合内容", "on_mismatch": "差異があるときの扱い", "job_dependencies": "先行ジョブと起動条件", "job_ref": "先行ジョブ", "wait_for": "待つ対象", "channels": "配布経路", "platform": "プラットフォーム", "store_review": "審査", "availability": "取得開始", "rollout": "段階公開", "recovery": "停止後の回復策", "os_permissions": "OS のアクセス許可", "permission_kind": "許可の種類", "request_trigger": "要求する契機", "permission_scope": "許可範囲", "when_denied": "拒否・限定許可時の操作", "recheck_trigger": "再判定の契機", "device_storage": "端末保存", "migration": "旧版からの移行", "restore": "復元", "erasure": "消去対象", "table_refs": "参照する表", "ref": "参照先", "fixed_at": "版の確定時点", "table_version": "表の版", "applied_versions": "適用版", "subject": "対象", "client_version": "クライアント版", "server_version": "サーバー版", "content_version": "コンテンツ版", "audience": "適用対象者", "period": "適用期間", "granted_handling": "配布済みの扱い", "save_format": "セーブ形式", "format_version": "形式の版", "readable_versions": "読める版", "written_version": "書き込む版", "realtime": "リアルタイム同期", "decider": "確定主体", "tick": "ティック", "late_arrival": "遅着時の扱い", "resync": "再同期の条件", "entity": "対象エンティティ",
    "initial_state": "初期状態", "states": "状態一覧", "transitions": "状態遷移", "from": "遷移元", "to": "遷移先", "on": "きっかけ",
    "start_condition": "開始条件", "end_condition": "終了条件", "stages": "段階", "stage": "段階", "actor": "担当者", "handoff": "引渡し条件",
    "targets": "対象", "promotion_path": "昇格経路", "env_differences": "環境別の差分", "release_strategy": "リリース方式", "gate": "進行・停止条件",
    "rollback": "切り戻し", "completion": "完了判定", "rollback_boundary": "切り戻しの境界",
    "participants": "参加システム", "system": "システム", "system_id": "システムID", "provider": "提供組織", "owner_dept": "責任部署",
    "contact": "窓口", "contract_ref": "契約・SLA参照",
    "authority": "正本と訂正経路", "system_ref": "正本システム", "write_via_ref": "訂正を受け付ける項目",
    "delivery": "配送の保証", "sequence": "順序", "duplicates": "重複の扱い", "resend": "再送",
    "idempotency_key": "冪等キー",
    "mapping": "項目対応", "source_ref": "送信側データ", "target_ref": "受信側データ", "key_fields": "照合キー", "conversion": "変換規則",
    "unmatched": "未対応の扱い", "multiple": "多重一致の扱い",
    "lifecycle": "契約の状態と期間", "contract_version": "契約バージョン", "valid_from": "適用開始日", "valid_until": "終了日",
    "successor_ref": "後継インターフェース",
    "environments": "適用環境", "trigger_condition": "開始・観測条件", "responders": "担当・通知先", "prerequisites": "前提と必要権限",
    "escalation": "エスカレーション", "verifiable": "検証対象", "action": "行うこと", "confirm": "確認すること",
    "trigger": "きっかけ", "conditions": "条件", "actions": "遷移時の処理", "schedule": "スケジュール",
    "idempotency": "冪等性", "retry": "リトライ", "failure_handling": "失敗時の扱い", "max_attempts": "最大試行回数",
    "interval": "間隔", "timeout_minutes": "タイムアウト（分）", "input": "入力", "output": "出力", "uses_params": "共通パラメータ", "matrix": "権限マトリクス",
    "rule": "規則", "values": "値", "text": "内容", "calls": "呼び出し先", "columns": "列", "option": "案", "rejected_reason": "却下理由",
    "roles": "ロール", "role": "ロール", "effect": "可否", "target": "対象", "layer": "層", "table": "テーブル", "column": "カラム",
    "physical_type": "物理型", "indexes": "インデックス", "primary_key": "主キー", "encoding": "文字コード",
    "delimiter": "区切り文字", "line_ending": "改行コード", "header": "ヘッダー", "trailer": "トレーラー",
    "file_name_pattern": "ファイル名パターン", "location": "配置場所", "records": "レコード定義",
    "engine": "DBエンジン", "position": "桁位置", "direction": "入出力", "timing": "受け渡し",
    "acceptance_criteria": "受け入れ条件", "aliases": "別名", "applicability": "適用方針", "audit": "監査",
    "background": "背景", "binding": "拘束範囲", "branches": "分岐", "calendar_id": "カレンダーID", "calendars": "カレンダー",
    "change": "変更", "changes": "変更提案", "children": "子項目", "code_dir": "コードフォルダ", "code_ref": "コード参照先", "common_fields": "共通項目",
    "component_labels": "コンポーネント表示名", "contract": "契約", "counting": "数え方", "definition": "定義", "domains": "ドメイン",
    "downstream": "下流", "elements": "画面要素", "event": "イベント", "file": "ファイル", "holidays": "休日",
    "http_status": "HTTPステータス", "id_rules": "ID規則", "implementation": "実装", "impacts": "影響", "items": "項目",
    "layout": "レイアウト", "link_type": "リンク種別", "link_types": "リンク種別", "links": "リンク", "logs": "ログ",
    "meaning": "意味", "openapi_ref": "OpenAPI参照先", "out_of_scope": "対象外", "overview_image": "概要画像",
    "parameters": "パラメータ", "profile": "プロファイル", "project": "プロジェクト", "purpose": "目的", "reason": "理由",
    "reason_kind": "理由の種別", "reuse": "再利用", "review_policy": "レビュー方針", "audience": "利用者範囲", "severity": "重要度", "statuses": "状態の語彙", "systems": "システム",
    "tables": "テーブル", "term": "用語", "terms": "用語", "test_command": "テストコマンド", "tokens": "トークン",
    "types": "種別", "unchanged": "変えないもの", "upstream": "上位", "valid_to": "終了日",
}
VALUE_LABELS = {
    "type": {"requirement": "要件", "specification": "機能仕様", "flow": "業務フロー", "screen": "画面仕様",
             "interface": "インターフェース", "data": "データ", "nonfunctional": "非機能要件", "permission": "権限マトリクス", "state": "状態遷移", "job": "バッチ・ジョブ", "deployment": "デプロイ・環境仕様", "operation": "運用仕様", "policy": "方針",
             "design": "設計", "decision": "決定記録", "test": "テスト仕様"},
    "component": {"common": "共通", "frontend": "フロントエンド", "backend": "バックエンド"},
    "status": {"draft": "下書き", "review": "レビュー中", "approved": "承認済み", "deprecated": "廃止"},
    "level": {"basic": "基本", "detailed": "詳細"},
    "priority": {"must": "必須", "should": "推奨", "could": "任意", "high": "高", "medium": "中", "low": "低"},
    "verification_method": {"test": "テスト", "inspection": "検査", "analysis": "分析", "demonstration": "実演"},
    "layer": {"logical": "論理", "physical": "物理"}, "kind": {"api": "API", "file": "ファイル", "acceptance": "受け入れ", "e2e": "E2E"},
    "pattern": {"ubiquitous": "常時適用", "event-driven": "イベント駆動", "state-driven": "状態駆動", "optional": "任意機能", "unwanted": "異常対応", "plain": "その他"},
    "effect": {"allow": "許可", "deny": "禁止"},
    "category": {"functional": "機能", "security": "セキュリティ", "usability": "使いやすさ",
                 "performance": "性能", "reliability": "信頼性"},
    "automation": {"not_yet": "未実施", "automated": "自動化済み", "not_applicable": "対象外"},
    "auth": {"none": "認証なし", "bearer": "Bearerトークン", "basic": "Basic認証",
             "api_key": "APIキー", "oauth2": "OAuth 2.0", "session": "セッション"},
    "profile": {"web": "Web構成（web）", "generic": "汎用構成（generic）"},
    "reuse": {"forbidden": "再利用しない", "allowed": "再利用できる"},
    "audience": {"personal": "ローカル・個人向け", "limited": "社内・限定利用", "public": "不特定多数向け"},
}
# Item type codes as display names (#600), mirroring the viewing
# HTML: the code stays, in parentheses, because it is part of
# every item ID.
TYPE_CODE_LABELS = {"REQ": "要件", "SPEC": "機能仕様", "FLOW": "業務フロー", "SCR": "画面仕様",
                    "IF": "インターフェース", "DATA": "データ（論理）", "PDATA": "データ（物理）",
                    "NFR": "非機能要件", "PERM": "権限マトリクス", "STATE": "状態遷移",
                    "JOB": "バッチ・ジョブ", "DEP": "デプロイ・環境", "OPS": "運用仕様",
                    "DES": "設計", "DDES": "詳細設計", "DEC": "決定記録", "TEST": "テスト仕様",
                    "POL": "方針"}
def type_code_label(code):
    name = TYPE_CODE_LABELS.get(str(code))
    return f"{name}（{code}）" if name else str(code)
# Per-type overrides for top-level field headings: the same key can mean
# different things per item type (transitions are screen transitions in a
# screen spec, state transitions in a state spec). They apply only when
# render() resolves an item's own field heading (parent is None); nested
# entry keys always use the global table, so a transition entry's actions
# keep the global label.
TYPE_FIELD_LABELS = {
    "screen": {"transitions": "画面遷移", "actions": "操作"},
    "policy": {"exceptions": "例外"},
    "interface": {"completion": "業務完了の意味"},
    "job": {"target": "処理対象"},
}
def label(key, parent=None, itype=None):
    if key is True:
        key = "on"  # YAML reads the screen-transition key `on` as boolean True
    if parent is None and itype and key in TYPE_FIELD_LABELS.get(itype, {}):
        return TYPE_FIELD_LABELS[itype][key]
    if parent == "fields" and key == "type":
        return "型"
    if parent == "design_rules":
        return {"target": "対象", "rule": "決まり", "tokens": "参照トークン",
                "rationale": "理由"}.get(key, FIELD_LABELS.get(key, key))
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
_TABLE_FIELD_KEYS = {"name", "label", "type", "control", "required", "unique", "description", "default", "example", "format", "pattern", "length", "min_length", "max_length", "min", "max", "constraint", "validations", "rule", "values", "ref"}
_TABLE_FIELD_COLS = ["name", "label", "type", "values", "control", "required", "rule", "unique", "default", "example", "format", "pattern", "length", "min_length", "max_length", "min", "max", "constraint", "validations", "ref", "description"]
_PHYSICAL_FIELD_KEYS = {"name", "column", "physical_type", "length", "required", "primary_key", "unique", "default", "description"}
_PHYSICAL_FIELD_COLS = ["name", "column", "physical_type", "length", "required", "primary_key", "unique", "default", "description"]


def _cell(k, v):
    if v is None or v == "":
        return ""
    s = fmt_value(v, k) if isinstance(v, (list, dict)) else str(vlabel(k, v))
    return s.replace("|", "｜").replace("\n", " ")


def _item_display_name(item_id):
    title = str(items.get(item_id, {}).get("title") or "").strip()
    return f"{title}（{item_id}）" if title else item_id


def _item_link(item_id, path):
    name = _item_display_name(item_id).replace("\\", "\\\\")
    for char in "[]|`*_<>":
        name = name.replace(char, "\\" + char)
    name = " ".join(name.splitlines())
    return f"[{name}]({path})"


def _system_name(system_id):
    for _s in _registry("systems.yaml", "systems"):
        if isinstance(_s, dict) and str(_s.get("system_id")) == system_id:
            return str(_s.get("name") or system_id)
    return system_id


def _named_system(system_id):
    _nm = _system_name(system_id)
    return _nm if _nm == system_id else f"{_nm}（{system_id}）"


def _dict_table(rows, cols, parent, *, format_item=None, numbered=False):
    # numbered tables (584) lead with a step number so a procedure
    # can be followed and referred to by number ("手順3") while it
    # is being carried out
    head = (["番号"] if numbered else []) + [label(c, parent) for c in cols]
    lines = ["| " + " | ".join(head) + " |",
             "|" + "---|" * len(head)]
    for i, r in enumerate(rows, 1):
        def _c(c, _r=r):
            _v = _r.get(c)
            if c == "item" and format_item is not None:
                return format_item(_v)
            if parent == "participants" and c == "system" and _v not in (None, ""):
                # the participants table names the system as well
                # as its id, like the participants diagram (448)
                return _named_system(str(_v)).replace("|", "｜").replace("\n", " ")
            return _cell(c, _v)
        cells = ([str(i)] if numbered else []) + [_c(c) for c in cols]
        lines.append("| " + " | ".join(cells) + " |")
    return "\n".join(lines)


# Reading order of the EARS pattern groups (445): the steady and
# usual cases first, the unwanted behaviour last. Rules without a
# pattern form the final group.
_PATTERN_ORDER = ["ubiquitous", "event-driven", "state-driven", "optional", "unwanted"]
_PATTERN_LABELS = {"ubiquitous": "常時適用", "event-driven": "イベント駆動", "state-driven": "状態駆動", "optional": "任意機能", "unwanted": "異常対応", "plain": "その他"}


def _grouped_rules(rows):
    groups = {}
    for r in rows:
        if isinstance(r, dict):
            groups.setdefault(str(r.get("pattern") or ""), []).append(r)
    order = [p for p in _PATTERN_ORDER if p in groups] \
        + [p for p in groups if p not in _PATTERN_ORDER and p != ""] \
        + ([""] if "" in groups else [])
    out = []
    for p in order:
        out.append(f"##### {_PATTERN_LABELS.get(p) or (p if p else 'その他')}")
        out.append(_dict_table(groups[p], ["id", "text"], "rules"))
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
    roles: list = [str(ro) for ro in declared_roles or []]
    targets: list = []
    cells: dict = {}
    for r in rows:
        t, ro = str(r.get("target")), str(r.get("role"))
        if t not in targets:
            targets.append(t)
        if ro not in roles:
            roles.append(ro)
        txt = _cell("effect", r.get("effect"))
        if r.get("conditions"):
            txt += f"（{_cell('conditions', r.get('conditions'))}）"
        cells.setdefault((t, ro), []).append(txt)
    lines = ["| 対象 | " + " | ".join(_cell("role", ro) for ro in roles) + " |",
             "|---|" + "---|" * len(roles)]
    for t in targets:
        lines.append("| " + _cell("target", t) + " | "
                     + " | ".join(" / ".join(cells.get((t, ro), ["—"])) for ro in roles) + " |")
    return "\n".join(lines)


def _table_for(rows, key, declared_roles=None):
    if not rows or not all(isinstance(r, dict) for r in rows):
        return None
    if key == "matrix" and all({"target", "role", "effect"} <= set(r) and set(r) <= {"target", "role", "effect", "conditions"} for r in rows):
        return _matrix_table(rows, declared_roles)
    if key == "suspect" and all("item" in r and set(r) <= {"item", "since", "via"} for r in rows):
        norm = [{"upstream_item": r.get("item"), **{c: r.get(c) for c in ("since", "via") if c in r}} for r in rows]
        cols = [c for c in ["upstream_item", "since", "via"] if any(c in r for r in norm)]
        return _dict_table(norm, cols, key)
    if all({"from", "to"} <= set(r) and set(r) <= {"from", "to", "trigger", "conditions", "actions"} for r in rows):
        cols = [c for c in ["from", "to", "trigger", "conditions", "actions"] if any(c in r for r in rows)]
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
    if all({"metric", "threshold"} <= set(r) and set(r) <= {"metric", "threshold", "measurement"} for r in rows):
        cols = [c for c in ["metric", "threshold", "measurement"] if any(c in r for r in rows)]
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
    if all("job_ref" in r and set(r) <= {"job_ref", "wait_for", "condition"} for r in rows):
        cols = [c for c in ["job_ref", "wait_for", "condition"] if any(c in r for r in rows)]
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
    if all("name" in r and set(r) <= _TABLE_FIELD_KEYS for r in rows) and any("type" in r or "control" in r for r in rows):
        cols = [c for c in _TABLE_FIELD_COLS if any(c in r for r in rows)]
        return _dict_table(rows, cols, key)
    return None

SKIP = {"id","type","title","domain","component","status","version","owner","created","updated","links","link_types","approved_by","approved_at","approved_hash","tags","layout","level","layer","summary"}
META_KEYS = ["type","domain","component","status","version","created","updated","approved_by","approved_at","tags"]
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


def _mermaid_flow_label(s):
    """Edge label for a flowchart, written between |...|."""
    return str(s).replace("\r", " ").replace("\n", " ").replace('"', "”").replace("|", "｜").replace(";", "；").strip()


def _mermaid_state_label(s):
    """Transition label for stateDiagram-v2, written after the colon."""
    return str(s).replace("\r", " ").replace("\n", " ").replace(":", "：").replace(";", "；").strip()


def _node_ids(names, prefix):
    ids = {}
    for n in names:
        if n not in ids:
            ids[n] = f"{prefix}{len(ids) + 1}"
    return ids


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
        lines.append(f'    state "{_mermaid_name(n)}" as {ids[n]}')
    init = it.get("initial_state")
    if init is not None and str(init) in ids:
        lines.append(f"    [*] --> {ids[str(init)]}")
    for r in rows:
        if r.get("from") in (None, "") or r.get("to") in (None, ""):
            continue
        line = f"    {ids[str(r.get('from'))]} --> {ids[str(r.get('to'))]}"
        trig = r.get("trigger", r.get("on", r.get(True)))
        if trig not in (None, ""):
            line += f": {_mermaid_state_label(trig)}"
        lines.append(line)
    lines.append("```")
    return "\n".join(lines)


def _screen_diagram(it, rows):
    start = str(it.get("title") or it.get("id") or "")
    names = [start]
    for r in rows:
        v = r.get("to")
        if v not in (None, "") and str(v) not in names:
            names.append(str(v))
    if len(names) < 2:
        return None
    ids = _node_ids(names, "n")
    lines = ["```mermaid", "flowchart TD"]
    for n in names:
        lines.append(f'    {ids[n]}["{_mermaid_name(n)}"]')
    for r in rows:
        v = r.get("to")
        if v in (None, ""):
            continue
        on = r.get("on", r.get(True))
        if on not in (None, ""):
            lines.append(f"    {ids[start]} -->|{_mermaid_flow_label(on)}| {ids[str(v)]}")
        else:
            lines.append(f"    {ids[start]} --> {ids[str(v)]}")
    lines.append("```")
    return "\n".join(lines)


def _components_diagram(rows):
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
            edges.append((str(r.get("name")), str(d)))
    if not edges:
        return None
    ids = _node_ids(names, "n")
    lines = ["```mermaid", "flowchart TD"]
    for n in names:
        lines.append(f'    {ids[n]}["{_mermaid_name(n)}"]')
    for f, t in edges:
        lines.append(f"    {ids[f]} --> {ids[t]}")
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
    if len(all_names) < 2:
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
    for r, nxt in zip(rows, rows[1:]):
        if r.get("name") in (None, "") or nxt.get("name") in (None, ""):
            continue
        f, t = str(r.get("name")), str(nxt.get("name"))
        h = r.get("handoff")
        if h not in (None, ""):
            lines.append(f"    {ids[f]} -->|{_mermaid_flow_label(h)}| {ids[t]}")
        else:
            lines.append(f"    {ids[f]} --> {ids[t]}")
    for _f, _t, _c in branch_edges:
        if _c not in (None, ""):
            lines.append(f"    {ids[_f]} -->|{_mermaid_flow_label(_c)}| {ids[_t]}")
        else:
            lines.append(f"    {ids[_f]} --> {ids[_t]}")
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
        edges.append((str(ref), self_id, r.get("wait_for")))
    for oid, o in items.items():
        if oid == self_id or not isinstance(o, dict) or o.get("type") != "job":
            continue
        for r in o.get("job_dependencies") or []:
            if isinstance(r, dict) and str(r.get("job_ref")) == self_id:
                _add(oid)
                edges.append((self_id, oid, r.get("wait_for")))
    if not edges:
        return None
    ids = _node_ids(names, "n")
    lines = ["```mermaid", "flowchart TD"]
    for n in names:
        lines.append(f'    {ids[n]}["{_mermaid_name(_item_display_name(n))}"]')
    for f, t, lab in edges:
        if lab not in (None, ""):
            lines.append(f"    {ids[f]} -->|{_mermaid_flow_label(lab)}| {ids[t]}")
        else:
            lines.append(f"    {ids[f]} --> {ids[t]}")
    lines.append("```")
    return "\n".join(lines)


def _data_diagram(it, rows):
    """Relations around one logical data item: a field may carry a
    ref to another data item, and other data items may reference
    this one. Both directions are drawn; the item's own node lists
    its fields. A ref pointing at a missing item is a broken
    reference and stops the build."""
    if it.get("layer") == "physical":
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
        ref = r.get("ref")
        if ref in (None, ""):
            continue
        if str(ref) not in items:
            print(f"ERROR: {self_id}: field ref points at a missing item: {ref}")
            sys.exit(1)
        _add(ref)
        edges.append((self_id, str(ref), r.get("name")))
    for oid, o in items.items():
        if oid == self_id or not isinstance(o, dict) or o.get("type") != "data":
            continue
        for r in o.get("fields") or []:
            if isinstance(r, dict) and str(r.get("ref")) == self_id:
                _add(oid)
                edges.append((oid, self_id, r.get("name")))
    if not edges:
        return None
    ids = _node_ids(names, "n")
    lines = ["```mermaid", "flowchart TD"]
    for n in names:
        title = _item_display_name(n)
        if n == self_id:
            flds = [str(r.get("name")) for r in rows if isinstance(r, dict) and r.get("name") not in (None, "")]
            if flds:
                title += "<br/>" + "、".join(flds)
        lines.append(f'    {ids[n]}["{_mermaid_name(title)}"]')
    for f, t, lab in edges:
        if lab not in (None, ""):
            lines.append(f"    {ids[f]} -->|{_mermaid_flow_label(lab)}| {ids[t]}")
        else:
            lines.append(f"    {ids[f]} --> {ids[t]}")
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
        if not isinstance(o, dict) or o.get("type") != "data":
            continue
        for r in o.get("fields") or []:
            if not isinstance(r, dict):
                continue
            ref = r.get("ref")
            if ref in (None, "") or str(ref) not in items:
                continue
            _add(oid)
            _add(ref)
            edges.append((oid, str(ref), r.get("name")))
    if not edges:
        return None
    ids = _node_ids(names, "n")
    lines = ["```mermaid", "flowchart TD"]
    for n in names:
        title = _item_display_name(n)
        lines.append(f'    {ids[n]}["{_mermaid_name(title)}"]')
    for f, t, lab in edges:
        if lab not in (None, ""):
            lines.append(f"    {ids[f]} -->|{_mermaid_flow_label(lab)}| {ids[t]}")
        else:
            lines.append(f"    {ids[f]} --> {ids[t]}")
    lines.append("```")
    return "\n".join(lines)


# (item type, field) -> (diagram heading, builder). The diagram is
# emitted only when the builder returns a block; each builder decides
# from the data (no transitions, no dependency edges, a single stage
# and so on all mean no diagram).
def _participants_diagram(it, rows):
    """Connection diagram for one interface's participants (448):
    the systems as named nodes, the direction following the
    participant roles, as in the whole-project systems diagram."""
    _ps = [_p for _p in rows if isinstance(_p, dict) and _p.get("system")]
    if len(_ps) < 2:
        return None
    _src = [str(_p["system"]) for _p in _ps if any(_k in str(_p.get("role") or "") for _k in ("呼出", "送信", "要求"))]
    _tgt = [str(_p["system"]) for _p in _ps if any(_k in str(_p.get("role") or "") for _k in ("提供", "受信", "応答"))]
    if not _src or not _tgt:
        _src = [str(_ps[0]["system"])]
        _tgt = [str(_p["system"]) for _p in _ps[1:]]
    edges: list = []
    for _s in _src:
        for _t in _tgt:
            if _s != _t and (_s, _t) not in edges:
                edges.append((_s, _t))
    if not edges:
        return None
    # every participant is drawn, in listed order: a participant
    # whose role decides no direction stays as an isolated node, so
    # the diagram never hides a system the table below it lists
    used: list = []
    for _p in _ps:
        if str(_p["system"]) not in used:
            used.append(str(_p["system"]))
    _ids = _node_ids(used, "n")
    lines = ["```mermaid", "flowchart TD"]
    for _n in used:
        lines.append(f'    {_ids[_n]}["{_mermaid_name(_named_system(_n))}"]')
    for _s, _t in edges:
        lines.append(f"    {_ids[_s]} --> {_ids[_t]}")
    lines.append("```")
    return "\n".join(lines)


_DIAGRAMS = {
    ("interface", "participants"): ("参加システム図", _participants_diagram),
    ("state", "transitions"): ("状態遷移図", _state_diagram),
    ("screen", "transitions"): ("画面遷移図", _screen_diagram),
    ("design", "components"): ("構成図", lambda _it, v: _components_diagram(v)),
    ("flow", "stages"): ("業務フロー図", lambda _it, v: _flow_diagram(v)),
    ("job", "job_dependencies"): ("ジョブ依存フロー図", _job_diagram),
    ("data", "fields"): ("データ関係図", _data_diagram),
}

# One-line reading notes printed under each diagram, so a first-time
# reader knows the conventions (arrow direction, label meaning)
# without having to guess them from the picture.
_DIAGRAM_NOTES = {
    ("interface", "participants"): "読み方: 矢印は呼び出す側から提供する側へ向かう。",
    ("state", "transitions"): "読み方: 矢印は状態の遷移を表し、ラベルは遷移のきっかけを表す。",
    ("screen", "transitions"): "読み方: 矢印は画面の遷移を表し、ラベルは遷移の操作を表す。",
    ("design", "components"): "読み方: 矢印は依存の向きを表し、依存する側から依存先へ向かう。",
    ("flow", "stages"): "読み方: 段階の順序を表し、ラベルは段階間の引き継ぎと分岐の条件を表す。",
    ("job", "job_dependencies"): "読み方: 矢印は先行ジョブから後続ジョブへ向かい、ラベルは待つ対象を表す。",
    ("data", "fields"): "読み方: 矢印は参照する側から参照される側へ向かい、ラベルは参照しているフィールド名を表す。",
}


# Canonical reading order for the sections of a generated item
# page. The YAML source may declare its fields in any order; the
# generated Markdown always follows this order so that every
# project reads the same way: the rationale right after the
# description, then framing facts and conditions, inputs and
# outputs, the main structure and exceptions, and
# finally the registry references. Open questions come last.
# Fields not listed here keep their relative source order, after
# the listed ones and before the registry references.
_FIELD_ORDER = [
    "rationale",
    "source", "priority", "category", "context", "scope",
    "entity", "initial_state",
    "layer", "table", "engine", "table_version", "level",
    "targets", "environments", "target",
    "kind", "protocol", "method", "path", "auth",
    "direction", "format", "encoding", "delimiter", "line_ending",
    "header", "trailer", "file_name_pattern", "location", "timing",
    "start_condition", "end_condition",
    "schedule", "calendar_ref", "trigger", "trigger_condition",
    "responders", "prerequisites", "job_dependencies",
    "preconditions", "postconditions", "constraints",
    "request", "response", "openapi_ref", "records", "participants",
    "inputs", "input", "outputs", "output",
    "rules", "policy", "decision", "alternatives",
    "steps", "promotion_path", "env_differences", "release_strategy",
    "stages", "rollback", "rollback_boundary", "channels",
    "applied_versions",
    "fields", "indexes", "retention",
    "actions", "screen_rules", "components", "tech_stack", "directories", "layers",
    "classes", "design_rules", "decisions", "states", "transitions",
    "messages", "table_refs",
    "roles", "matrix", "metrics",
    "escalation", "completion", "delivery", "mapping", "lifecycle", "contract",
    "realtime", "verifiable",
    "idempotency", "retry", "failure_handling", "timeout_minutes",
    "rerun", "completion_check",
    "exceptions", "examples", "os_permissions",
    "automation", "code_ref", "reference", "acceptance_refs",
    "consequences", "invariants", "authority", "device_storage",
    "save_format",
]
_FIELD_RANK = {name: i for i, name in enumerate(_FIELD_ORDER)}
_REF_RANK = {name: i for i, name in enumerate(
    ("uses_params", "error_codes", "log_events", "metric_events", "notification_events"))}


def _ordered_fields(it):
    def rank(k):
        if k in _REF_RANK:
            return (2, _REF_RANK[k])
        if k == "suspect":
            return (2, 90)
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


def render(it):
    itype = it.get("type")
    lines = [f"### {it['id']} {it['title']}", ""]
    if it.get("description"):
        lines += [str(it["description"]).strip(), ""]
    for _entry in _layout_entries(it):
        _state = str(_entry["state"]).strip() if isinstance(_entry.get("state"), str) and _entry["state"].strip() else ""
        lines += [_layout_line(_entry, str(_entry["file"])), ""]
        if _entry.get("binding"):
            lines += [f"拘束範囲（{_state}）: {str(_entry['binding']).strip()}" if _state else f"拘束範囲: {str(_entry['binding']).strip()}", ""]
    _ordered = _ordered_fields(it)
    # Short scalar values (one line, up to 60 characters once
    # formatted) are gathered into a single basic-information table
    # instead of one heading each, so short facts do not flood the
    # table of contents. Longer or multi-line values keep their own
    # section.
    _basic = []
    for _bk in _ordered:
        _bv = it[_bk]
        if _bk in SKIP or _bk in ("description", "rationale") or _bv in (None, "", []) or isinstance(_bv, (list, dict)):
            continue
        _fv = fmt_value(_bv, _bk, True).strip()
        if "\n" not in _fv and len(_fv) <= 60:
            _basic.append((_bk, _fv))
    _basic_keys = {_bk for _bk, _ in _basic}
    _basic_done = False
    _summary_marked = False

    def _end_summary():
        # Sentinel marking where the 概要 section (description,
        # layout, rationale) ends and the generated sections
        # begin, so the contents list can be placed there even
        # when the description carries its own headings (#579).
        # The caller strips it; it never reaches the output.
        nonlocal _summary_marked
        if not _summary_marked:
            lines.append("\x00tora-summary-end\x00")
            _summary_marked = True

    def _flush_basic():
        nonlocal _basic_done
        if _basic and not _basic_done:
            _end_summary()
            lines.append("#### 基本情報")
            lines.append("| 項目 | 内容 |")
            lines.append("|---|---|")
            for _bk, _fv in _basic:
                lines.append(f"| {label(_bk, None, itype)} | {_fv} |")
            lines.append("")
            _basic_done = True

    for k in _ordered:
        v = it[k]
        if k in SKIP or k == "description" or v in (None, "", []):
            continue
        if itype == "specification" and k == "examples":
            continue  # abolished field (#624): validate warns to remove it
        if k in _basic_keys:
            continue
        if k != "rationale":
            _flush_basic()
            _end_summary()
        if k == "open_questions" and isinstance(v, list):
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
        elif k == "rationale":
            lines += [f"**理由**: {str(v).strip()}", ""]
            _flush_basic()
        elif k in _REG_REF_TABLES and isinstance(v, list) and v and all(isinstance(x, str) for x in v):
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
                   if k == "screen_rules" else _grouped_rule_bullets(v))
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
                lines += _grouped_rules(v)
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
                            _br.append(f"| {_r.get('name', '')} | {_b.get('condition', '')} | {_b.get('to', '')} |")
                if _br:
                    lines += ["#### 分岐", "| 段階 | 条件 | 分岐先 |", "|---|---|---|"] + _br + [""]
        else:
            lines += [f"#### {label(k, None, itype)}", fmt_value(v, k, True), ""]
    _flush_basic()
    if itype == "job" and not it.get("job_dependencies"):
        # A job that declares no dependencies of its own can still be
        # a predecessor of other jobs; show the flow in its file too.
        _block = _job_diagram(it, [])
        if _block is not None:
            lines += ["#### ジョブ依存フロー図", _block, ""]
            _note = _DIAGRAM_NOTES.get(("job", "job_dependencies"))
            if _note:
                lines += [f"*{_note}*", ""]
    return "\n".join(lines)

# この並び順は生成Markdownの読み順である。tora-implement の plan.py の TYPE_ORDER（実装計画の作業順序）とは別の軸であり、意図的に異なる。
TYPE_ORDER = {"requirement": 0, "flow": 1, "specification": 2, "screen": 3, "interface": 4, "data": 5, "state": 6, "nonfunctional": 7, "permission": 8, "design": 9, "job": 10, "deployment": 11, "operation": 12, "decision": 13, "policy": 14, "test": 15}
def _rank(k):
    d = items[k]
    lvl = 0 if d.get("level") != "detailed" else 1
    return (TYPE_ORDER.get(d.get("type"), 99), lvl, k)
def select_items(predicate):
    return [items[key] for key in sorted(items, key=_rank) if predicate(items[key])]
# project configuration: project-defined components and their labels
_proj: dict = {}
try:
    _pf = _pfile("project.yaml")
    if _pf.exists():
        _proj = load_yaml(_pf) or {}
except Exception as e:
    print(f"ERROR: project.yaml cannot be parsed ({e})")
    sys.exit(1)
if not isinstance(_proj, dict):
    print("ERROR: project.yaml root must be a mapping")
    sys.exit(1)
_comp_ids = []
for _c in _proj.get("components") or ["common", "frontend", "backend"]:
    _cid = _c.get("id") if isinstance(_c, dict) else _c
    _comp_ids.append(_cid)
    if isinstance(_c, dict) and _c.get("label") and isinstance(_cid, str):
        VALUE_LABELS["component"][_cid] = _c["label"]
for _k, _v in (_proj.get("component_labels") or {}).items():
    VALUE_LABELS["component"][_k] = _v
# project overview image: a hand-made poster kept as an asset and
# referenced from project.yaml (project.overview_image, relative to
# yaml/_project). Like layout figures, it is copied into the generated
# output so the output is self-contained; project.md embeds it.
_overview_rel = None
_prj = _proj.get("project")
if isinstance(_prj, dict) and _prj.get("overview_image"):
    _overview_rel = str(_prj["overview_image"])
    _obase = (specs / "_project").resolve()
    _osrc = (_obase / _overview_rel).resolve()
    if _obase not in _osrc.parents or not _osrc.is_file():
        print(f"ERROR: overview_image not found inside yaml/_project: {_overview_rel}"); sys.exit(1)
    _odst = out_md / "_project" / _overview_rel
    _odst.parent.mkdir(parents=True, exist_ok=True)
    shutil.copyfile(_osrc, _odst)

# reading_start: the optional purpose-based entry links for the top
# of the index (#583). Checked here, before anything is written, so
# a missing target stops the build instead of leaving a dead link
# at the entrance. The same rules live in validate.py.
_reading_start = []
_rs = _proj.get("reading_start")
if _rs is not None:
    if not isinstance(_rs, list) or len(_rs) > 5:
        print("ERROR: project.yaml reading_start must be a list of at most 5 {label, target} entries"); sys.exit(1)
    for _i, _e in enumerate(_rs):
        _label = _e.get("label") if isinstance(_e, dict) else None
        _target = _e.get("target") if isinstance(_e, dict) else None
        if not isinstance(_label, str) or not _label.strip() or not isinstance(_target, str) or not _target.strip():
            print(f"ERROR: project.yaml reading_start[{_i}] must have a non-empty label and target"); sys.exit(1)
        if _target not in items:
            print(f"ERROR: project.yaml reading_start[{_i}] target {_target!r} does not exist"); sys.exit(1)
        if _target in [t for _, t in _reading_start]:
            print(f"ERROR: project.yaml reading_start has a duplicate entry for {_target}"); sys.exit(1)
        _reading_start.append((_label.strip(), _target))

# Registry appendices for the _project output, built once here so the
# project files and the index share the same tables.
_APPENDICES: list = []


def _join_or_str(v) -> str:
    v = v or []
    return ", ".join(str(x) for x in v) if isinstance(v, list) else str(v)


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


def _reg_anchor_map(fname, section, key_field):
    """Registry key -> anchor on the registry page, in registry
    order. Keys that fold to the same anchor (auth.lock and
    auth-lock) and repeated keys (a calendar id kept for several
    versions) are numbered -2, -3, ... so every definition stays
    reachable; a reference by key alone lands on the first."""
    anchors = {}
    used = set()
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
    rows = _registry(fname, section)
    if not rows:
        return None
    if users_field:
        _users = _registry_users(users_field)
        header = header + ["使っている項目"]
        _base_fn = row_fn
        row_fn = lambda r: _base_fn(r) + f" {_users_cell(_users, r.get(users_key))} |"
    lines = ["", f"## {title}", "", "| " + " | ".join(header) + " |", "|" + "---|" * len(header)]
    if key_field:
        # Each definition carries its own anchor in the key cell
        # (#580), so a reference link lands on the definition
        # itself instead of the top of the registry page. The
        # numbering mirrors _reg_anchor_map: rows are walked in
        # registry order and collisions take -2, -3, ...
        _used = set()
        for _r in rows:
            _row = row_fn(_r)
            if isinstance(_r, dict) and _r.get(key_field) not in (None, ""):
                _base = _reg_anchor(_r[key_field])
                _a = _base
                _n = 2
                while _a in _used:
                    _a = f"{_base}-{_n}"
                    _n += 1
                _used.add(_a)
                if _row.startswith("| "):
                    _row = f'| <a id="{_a}"></a>' + _row[2:]
            lines.append(_row)
    else:
        lines += [row_fn(r) for r in rows]
    return lines


def _add_appendix(fname, lines) -> None:
    _APPENDICES.append((fname, lines))


# common parameters registry, for the _project output
_add_appendix("params.yaml", _registry_appendix(
    "params.yaml", "parameters", "共通パラメータ", ["名前", "値", "単位", "説明"],
    lambda _p: f"| {_p.get('name')} | {_p.get('value')} | {_p.get('unit', '')} | {_p.get('description', '')} |",
    users_field="uses_params", users_key="name", key_field="name"))

# error code registry, for the _project output
_add_appendix("errors.yaml", _registry_appendix(
    "errors.yaml", "errors", "エラーコード一覧", ["コード", "説明", "メッセージ", "HTTP状態", "重要度", "対応"],
    lambda _e: f"| {_e.get('code')} | {_e.get('description', '')} | {_e.get('message', '')} | {_e.get('http_status', '')} | {_e.get('severity', '')} | {_e.get('handling', '')} |",
    users_field="error_codes", users_key="code", key_field="code"))

# log event registry, for the _project output
def _logs_appendix():
    _logs = _registry("logs.yaml", "logs")
    _cf = []
    if _pfile("logs.yaml").exists():
        try:
            _doc = load_yaml(_pfile("logs.yaml"))
            if isinstance(_doc, dict) and isinstance(_doc.get("common_fields"), list):
                _cf = [str(x) for x in _doc["common_fields"]]
        except Exception:
            _cf = []
    if not _logs:
        if _cf:
            return ["", "## ログ一覧", "", f"共通項目（全イベントに記録する）: {'、'.join(_cf)}"]
        return None
    lines = _registry_appendix(
        "logs.yaml", "logs", "ログ一覧", ["イベント", "説明", "メッセージ", "レベル", "記録項目", "保持期間", "監査"],
        lambda _l: f"| {_l.get('event')} | {_l.get('description', '')} | {str(_l.get('message') or '').replace('|', '｜').replace(chr(13), ' ').replace(chr(10), ' ').strip()} | {_l.get('level', '')} | {_join_or_str(_l.get('fields'))} | {_l.get('retention', '')} | {'対象' if _l.get('audit') else ''} |",
        users_field="log_events", users_key="event", key_field="event")
    if _cf:
        lines += ["", f"共通項目（全イベントに記録する）: {'、'.join(_cf)}"]
    return lines


_add_appendix("logs.yaml", _logs_appendix())

# systems registry, for the _project output. When interface items
# declare participants, a connection diagram (systems as nodes,
# interfaces as labelled edges) is drawn above the table. Edge
# direction follows the participant roles (caller/sender to
# provider/receiver); when roles do not decide it, the listed order
# does (first participant to the rest).
def _systems_diagram():
    names = {}
    for _s in _registry("systems.yaml", "systems"):
        if isinstance(_s, dict) and _s.get("system_id"):
            names[str(_s["system_id"])] = str(_s.get("name") or _s["system_id"])
    used: list = []
    edges: list = []

    def _use(x):
        if x not in used:
            used.append(x)

    for _iid in sorted(items):
        _it = items[_iid]
        if not isinstance(_it, dict) or _it.get("type") != "interface":
            continue
        _ps = [_p for _p in (_it.get("participants") or []) if isinstance(_p, dict) and _p.get("system")]
        if len(_ps) < 2:
            continue
        _src = [str(_p["system"]) for _p in _ps if any(_k in str(_p.get("role") or "") for _k in ("呼出", "送信", "要求"))]
        _tgt = [str(_p["system"]) for _p in _ps if any(_k in str(_p.get("role") or "") for _k in ("提供", "受信", "応答"))]
        if not _src or not _tgt:
            _src = [str(_ps[0]["system"])]
            _tgt = [str(_p["system"]) for _p in _ps[1:]]
        for _s in _src:
            for _t in _tgt:
                if _s == _t:
                    continue
                edges.append((_s, _t, _iid))
                _use(_s)
                _use(_t)
    if not edges:
        return None
    _ids = _node_ids(used, "n")
    lines = ["```mermaid", "flowchart TD"]
    for _n in used:
        _disp = names.get(_n, _n)
        _label = _disp if _disp == _n else f"{_disp}（{_n}）"
        lines.append(f'    {_ids[_n]}["{_mermaid_name(_label)}"]')
    for _s, _t, _iid in edges:
        lines.append(f"    {_ids[_s]} -->|{_mermaid_flow_label(_item_display_name(_iid))}| {_ids[_t]}")
    lines.append("```")
    return lines


def _systems_appendix():
    lines = _registry_appendix(
        "systems.yaml", "systems", "連携システム一覧", ["システムID", "名称", "説明", "提供組織", "責任部署", "窓口", "利用状態", "契約・SLA参照"],
        lambda _s: f"| {_s.get('system_id')} | {_s.get('name', '')} | {_s.get('description', '')} | {_s.get('provider', '')} | {_s.get('owner_dept', '')} | {_s.get('contact', '')} | {_s.get('status', '')} | {_s.get('contract_ref', '')} |",
        key_field="system_id")
    if lines is None:
        return None
    _ifmap = _system_interfaces()
    _rows = _registry("systems.yaml", "systems")
    lines[3] = lines[3] + " 関係するインターフェース |"
    lines[4] = lines[4] + "---|"
    lines[5:] = [_row + f" {_users_cell(_ifmap, _r.get('system_id') if isinstance(_r, dict) else None)} |"
                 for _row, _r in zip(lines[5:], _rows)]
    _dg = _systems_diagram()
    if _dg:
        lines = lines[:3] + _dg + ["*読み方: 矢印は呼び出す側から提供する側へ向かい、ラベルはインターフェースの項目 ID を表す。*", ""] + lines[3:]
    return lines


_add_appendix("systems.yaml", _systems_appendix())

# metrics registry, for the _project output
_add_appendix("metrics.yaml", _registry_appendix(
    "metrics.yaml", "metrics", "計測イベント一覧", ["名前", "業務上の意味", "発火条件", "発生元", "属性", "重複時の数え方"],
    lambda _m: f"| {_m.get('name')} | {_m.get('meaning', '')} | {_m.get('trigger', '')} | {_m.get('source', '')} | {_join_or_str(_m.get('properties'))} | {_m.get('counting', '')} |",
    users_field="metric_events", users_key="name", key_field="name"))

# calendars registry, for the _project output
_add_appendix("calendars.yaml", _registry_appendix(
    "calendars.yaml", "calendars", "営業日カレンダー一覧", ["カレンダーID", "版", "名称", "休日の定義", "例外・特別日程", "適用開始", "適用終了"],
    lambda _c: f"| {_c.get('calendar_id')} | {_c.get('version', '')} | {_c.get('name', '')} | {_c.get('holidays', '')} | {_c.get('exceptions', '')} | {_c.get('valid_from', '')} | {_c.get('valid_to', '')} |",
    key_field="calendar_id"))

# notifications registry, for the _project output. The subject and
# message are templates; newlines and pipes are flattened for the
# table cell, as with the log message (#635).
def _ntf_cell(v):
    return str(v or "").replace("|", "｜").replace(chr(13), " ").replace(chr(10), " ").strip()


_add_appendix("notifications.yaml", _registry_appendix(
    "notifications.yaml", "notifications", "通知一覧", ["イベント", "説明", "送信先", "件名", "文面", "埋め込み項目"],
    lambda _n: f"| {_ntf_cell(_n.get('event'))} | {_ntf_cell(_n.get('description'))} | {_ntf_cell(_n.get('channel'))} | {_ntf_cell(_n.get('subject'))} | {_ntf_cell(_n.get('message'))} | {_ntf_cell(_join_or_str(_n.get('fields')))} |",
    users_field="notification_events", users_key="event", key_field="event"))

# design tokens registry, for the _project output
_add_appendix("design.yaml", _registry_appendix(
    "design.yaml", "tokens", "デザイントークン", ["名前", "種類", "値", "説明"],
    lambda _t: f"| {_t.get('name')} | {_t.get('kind', '')} | {_t.get('value')} | {_t.get('description', '')} |",
    key_field="name"))

# Registry reference tables for item pages: when an item references
# registry entries (common parameters, error codes, log events,
# metric events), the item page shows the registry content as a
# table instead of a bare list of names, so the page reads on its
# own. The columns mirror the registry pages in _project. The key
# cell stays plain text here; the per-item writer links it to the
# definition's anchor on the registry page (#580), as it does for
# the list form.
_REG_REF_TABLES = {
    "uses_params": ("params.yaml", "parameters", "name", ["名前", "値", "単位", "説明"],
                    lambda _p: [_p.get("name"), _p.get("value"), _p.get("unit", ""), _p.get("description", "")]),
    "error_codes": ("errors.yaml", "errors", "code", ["コード", "説明", "メッセージ", "HTTP状態", "重要度", "対応"],
                    lambda _e: [_e.get("code"), _e.get("description", ""), _e.get("message", ""), _e.get("http_status", ""), _e.get("severity", ""), _e.get("handling", "")]),
    "log_events": ("logs.yaml", "logs", "event", ["イベント", "説明", "メッセージ", "レベル", "記録項目", "保持期間", "監査"],
                   lambda _l: [_l.get("event"), _l.get("description", ""), str(_l.get("message") or "").replace("|", "｜").replace(chr(13), " ").replace(chr(10), " ").strip(), _l.get("level", ""), _join_or_str(_l.get("fields")), _l.get("retention", ""), "対象" if _l.get("audit") else ""]),
    "metric_events": ("metrics.yaml", "metrics", "name", ["名前", "業務上の意味", "発火条件", "発生元", "属性", "重複時の数え方"],
                      lambda _m: [_m.get("name"), _m.get("meaning", ""), _m.get("trigger", ""), _m.get("source", ""), _join_or_str(_m.get("properties")), _m.get("counting", "")]),
    "notification_events": ("notifications.yaml", "notifications", "event", ["イベント", "説明", "送信先", "件名", "文面", "埋め込み項目"],
                            lambda _n: [_ntf_cell(_n.get("event")), _ntf_cell(_n.get("description")), _ntf_cell(_n.get("channel")), _ntf_cell(_n.get("subject")), _ntf_cell(_n.get("message")), _ntf_cell(_join_or_str(_n.get("fields")))]),
}


def _reg_ref_table(k, keys):
    """Registry content for the entries an item references, as a
    table, or None when any key is missing from the registry (the
    caller then falls back to the plain list of names)."""
    _fname, _section, _key, _header, _cells = _REG_REF_TABLES[k]
    _by_key = {}
    for _row in _registry(_fname, _section):
        if isinstance(_row, dict) and _row.get(_key) is not None:
            _by_key[str(_row[_key])] = _row
    if any(str(_x) not in _by_key for _x in keys):
        return None
    _lines = ["| " + " | ".join(_header) + " |", "|" + "---|" * len(_header)]
    for _x in keys:
        _vals = ["" if _c is None else str(_c) for _c in _cells(_by_key[str(_x)])]
        _lines.append("| " + " | ".join(_vals) + " |")
    return "\n".join(_lines)



def _anchor(text):
    """GitHub-style heading anchor: lowercase, punctuation removed,
    spaces become hyphens."""
    s = re.sub(r"[^\w\- ]", "", str(text).strip().lower(), flags=re.UNICODE)
    return s.replace(" ", "-")


def _write_generated_items(items_dir) -> None:
    """Per-item Markdown files: the generated Markdown output.

    One file per item under markdown/, named <item id>.md
    and placed in the same folder layout as the source YAML. The
    frontmatter carries the item's meta values flat, with upstream
    and downstream as plain item id lists, and the body reuses the
    item rendering with heading levels adjusted for a standalone
    file. Item id mentions in the body become relative Markdown
    links to the item files. The caller writes into a temporary
    directory that replaces the previous output only after the
    post-build check passes.
    """
    items_dir.mkdir(parents=True, exist_ok=True)
    for _it in items.values():
        for _entry in _layout_entries(_it):
            _srcf = (specs / str(_entry["file"])).resolve()
            _dstf = items_dir / str(_entry["file"])
            _dstf.parent.mkdir(parents=True, exist_ok=True)
            shutil.copyfile(_srcf, _dstf)
    pat = re.compile(
        r"(?<![\w\-\[])(?:"
        + "|".join(re.escape(x) for x in sorted(items, key=len, reverse=True))
        + r")(?![\w-])"
    )
    seg = re.compile(r"(`[^`]*`|\[[^\]]*\]\([^)]*\))")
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
    _terms = sorted(_term_anchor, key=len, reverse=True)
    _gpat = None
    if _terms:
        # A katakana neighbour means a compound word, and an ASCII
        # word character means a longer word (ID inside UUID);
        # either way the match is left alone.
        _gpat = re.compile(r"(?<![ァ-ヶー・A-Za-z0-9_])(" + "|".join(re.escape(x) for x in _terms) + r")(?![ァ-ヶー・A-Za-z0-9_])")
    # Registry references (parameter names, error codes, log events,
    # metric names) are linked to their own definition in the
    # registry file (#580), but only inside the section that lists
    # them, so prose mentions of the same string elsewhere are not
    # turned into links. The section table already expands the
    # registry content (value, unit, description), so the reader
    # sees the value without following the link.
    _reg_links = []
    for _fname, _section, _key, _heading in (
        ("params.yaml", "parameters", "name", "共通パラメータ"),
        ("errors.yaml", "errors", "code", "エラーコード"),
        ("logs.yaml", "logs", "event", "ログイベント"),
        ("metrics.yaml", "metrics", "name", "計測イベント"),
        ("notifications.yaml", "notifications", "event", "通知イベント"),
    ):
        _keys = [str(_r[_key]) for _r in _registry(_fname, _section) if isinstance(_r, dict) and _r.get(_key)]
        if _keys:
            _reg_links.append((_heading, _fname[:-5] + ".md",
                                 re.compile(r"(?<![\w.\-])(" + "|".join(re.escape(x) for x in sorted(_keys, key=len, reverse=True)) + r")(?![\w.\-])"),
                                 _reg_anchor_map(_fname, _section, _key)))
    # A job's calendar_ref names a calendar id; the
    # basic-information row expands it to the calendar's name and
    # links to the definition (#580). One id may carry several
    # versions with their own periods, so every version row is
    # kept with its own anchor, numbered in registry order as on
    # the registry page.
    _calendars: dict = {}
    _cal_used: set = set()
    for _c in _registry("calendars.yaml", "calendars"):
        if not isinstance(_c, dict) or not _c.get("calendar_id"):
            continue
        _base = _reg_anchor(_c["calendar_id"])
        _a = _base
        _n = 2
        while _a in _cal_used:
            _a = f"{_base}-{_n}"
            _n += 1
        _cal_used.add(_a)
        _calendars.setdefault(str(_c["calendar_id"]), []).append(
            (_a, str(_c.get("name") or ""), str(_c.get("version") or ""),
             str(_c.get("valid_from") or ""), str(_c.get("valid_to") or "")))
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
        fm: dict = {"id": it["id"], "title": it.get("title")}
        for k in META_KEYS:
            if k == "tags":
                continue
            if it.get(k) not in (None, "", []):
                fm[k] = it.get(k)
        tags = it.get("tags")
        tag_list = list(tags) if isinstance(tags, list) else ([tags] if tags else [])
        if it.get("type"):
            tag_list.append(f"tora/{it['type']}")
        if tag_list:
            fm["tags"] = tag_list
        _l = it.get("links") or {}
        for _k in ("upstream", "downstream"):
            if _l.get(_k):
                fm[_k] = list(_l[_k])
        fm_text = yaml.safe_dump(fm, allow_unicode=True, sort_keys=False).rstrip("\n")
        dest_dir = items_dir / item_dirs[it["id"]]
        dest_dir.mkdir(parents=True, exist_ok=True)
        body_lines = render(it).splitlines()[1:]
        # A way back to the table of contents (#581), for a
        # reader who opened this file first: the relative path
        # from wherever the item file sits.
        _back = os.path.relpath(items_dir / "index.md", dest_dir).replace(os.sep, "/")
        # An identification line at the top of the body (#585),
        # so a printed or copied item file says on its own which
        # project and item it is, at what version and state,
        # without leaning on the frontmatter. Missing values are
        # left out rather than shown blank. The scope note keeps
        # a single item from being mistaken for the whole spec.
        def _ident_text(v):
            t = " ".join(str(v).splitlines()).strip()
            t = t.replace("\\", "\\\\")
            for _ch in "[]|`*<>":
                t = t.replace(_ch, "\\" + _ch)
            return t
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
        if it.get("status") not in (None, ""):
            _st = str(vlabel("status", it["status"]))
            _st_raw = str(it["status"])
            _ident.append("状態: " + _ident_text(
                _st if _st == _st_raw else f"{_st}（{_st_raw}）"))
        out: list[str] = [f"# {it.get('title')}", "",
                          "> 識別: " + "｜".join(_ident), ">",
                          "> 生成物につき編集禁止。正本は specs/ のYAMLである。",
                          "> このファイルは現在の項目のみを載せており、全仕様ではない。", "",
                          f"[← 仕様目次へ戻る]({_back})", ""]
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
        _header_len = len(out)
        _lay_links = {_layout_line(_e, str(_e["file"])):
                      _layout_line(_e, os.path.relpath(items_dir / str(_e["file"]), dest_dir).replace(os.sep, "/"))
                      for _e in _layout_entries(it)}

        def _md_link(m, _from=dest_dir):
            _t = m.group(0)
            _rel = os.path.relpath(items_dir / item_dirs[_t] / f"{_t}.md", _from).replace(os.sep, "/")
            return f"[{_t}]({_rel})"

        _gloss_target = os.path.relpath(items_dir / "_project" / "glossary.md", dest_dir).replace(os.sep, "/")
        _used_terms: set = set()

        def _g_link(m):
            _w = m.group(0)
            if _w in _used_terms:
                return _w
            _used_terms.add(_w)
            return f"[{_w}]({_gloss_target}#{_term_anchor[_w]})"

        def _extra_subs(text, reg, prose=False):
            # Glossary links go into the item's prose (description
            # and rationale) only: field values render verbatim, so
            # a term inside a table cell or a value bullet stays
            # plain text.
            if prose and _gpat is not None:
                parts = seg.split(text)
                text = "".join(p if i % 2 else _gpat.sub(_g_link, p) for i, p in enumerate(parts))
            if reg is not None:
                _rpat, _rtarget, _ranchors = reg
                parts = seg.split(text)
                text = "".join(p if i % 2 else _rpat.sub(
                    lambda m: f"[{m.group(0)}]({_rtarget}#{_ranchors.get(m.group(0), _reg_anchor(m.group(0)))})", p)
                    for i, p in enumerate(parts))
            return text

        in_fence = False
        _fence = None  # (char, length) of the open code fence
        _cur_reg = None
        _in_prose = True
        _desc_headed = False
        _summary_end = None
        for line in body_lines:
            if line == "\x00tora-summary-end\x00":
                if _desc_headed and _summary_end is None:
                    _summary_end = len(out)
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
            if line in _lay_links:
                # A layout image line is final: the auto-link passes
                # below must not rewrite an item id inside its path.
                _in_prose = False
                out.append(_lay_links[line])
                continue
            if line.startswith("拘束範囲:") or line.startswith("拘束範囲（"):
                _in_prose = False
            if line.startswith("##### "):
                _in_prose = False
                line = "### " + line[6:]
            if line.startswith("#### "):
                _in_prose = False
                line = "## " + line[5:]
            if line.startswith("## "):
                _cur_reg = None
                for _heading, _mdfile, _rpat, _ranchors in _reg_links:
                    if line[3:].strip() == _heading:
                        _cur_reg = (_rpat, os.path.relpath(items_dir / "_project" / _mdfile, dest_dir).replace(os.sep, "/"), _ranchors)
                        break
                out.append(line)
                continue
            parts = seg.split(line)
            line = "".join(p if i % 2 else pat.sub(_md_link, p) for i, p in enumerate(parts))
            # The rationale line carries no heading of its own, so a
            # registry section right before it would otherwise leak
            # its linking into the rationale prose.
            _reg_here = None if line.startswith("**理由**") else _cur_reg
            line = _extra_subs(line, _reg_here, prose=_in_prose or line.startswith("**理由**"))
            _cal_ref = str(it.get("calendar_ref") or "")
            if _cal_ref in _calendars:
                _crows = _calendars[_cal_ref]
                _ctarget = os.path.relpath(items_dir / "_project" / "calendars.md", dest_dir).replace(os.sep, "/")
                if len(_crows) == 1:
                    _canchor, _cname = _crows[0][0], _crows[0][1]
                    _clink = f"[{_cal_ref}]({_ctarget}#{_canchor})"
                    if _cname and _cname != _cal_ref:
                        _clink += f"（{_cname.replace('|', '｜')}）"
                else:
                    # calendar_ref carries the id only, so show
                    # every version with its period, each linked
                    # to its own definition, instead of silently
                    # picking the first row in file order.
                    _parts = []
                    for _canchor, _cname, _cver, _cfrom, _cto in _crows:
                        _label = (_cname or _cal_ref).replace("|", "｜")
                        _part = f"[{_label}]({_ctarget}#{_canchor})"
                        _bits = []
                        if _cver and _cver not in _label:
                            _bits.append(f"{_cver}版")
                        if _cfrom or _cto:
                            # Keep the 〜 even when only one end is
                            # given, so the date reads as a start
                            # or an end (2027-01-01〜 / 〜2026-12-31).
                            _bits.append(f"{_cfrom}〜{_cto}")
                        if _bits:
                            _part += f"（{'、'.join(_bits)}）"
                        _parts.append(_part)
                    _clink = f"[{_cal_ref}]({_ctarget}#{_crows[0][0]})（" + "／".join(_parts) + "）"
                if line == f"| 営業日カレンダー | {_cal_ref} |":
                    line = f"| 営業日カレンダー | {_clink} |"
                elif line.strip() == _cal_ref:
                    line = _clink
            out.append(line)
        # Relation section: upstream and downstream items in their
        # own subsections, with their titles, as links, so the
        # reader can walk the graph from the body as well as from
        # the frontmatter id lists.
        _rel_out = []
        for _k, _lab in (("upstream", "上位"), ("downstream", "下流")):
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
                _lt = (it.get("link_types") or {}).get(_oid) or (_o.get("link_types") or {}).get(it["id"])
                _lt_lab = LINK_TYPE_LABELS.get(str(_lt)) if _lt else None
                _sec.append(f"- {vlabel('type', _o.get('type'))}: {_item_link(_oid, _rel)}" + (f"（{_lt_lab}）" if _lt_lab else ""))
            for _oid in _unknown:
                _sec.append(f"- {_oid}")
            if _sec:
                _rel_out += [f"### {_lab}", ""] + _sec + [""]
        if _rel_out:
            out += ["", "## 関係", ""] + _rel_out[:-1]
        # A table of contents for long files only: eight or more
        # sections (#579). Shorter pages are quicker to scan by
        # their headings than by a contents list, and the list
        # goes after the 概要 section so the page opens with what
        # the item is, not with a long list of links. Headings
        # inside code fences are not sections. Duplicate anchors
        # are numbered in final document order (title, headings
        # before the contents list, the 目次 heading itself, then
        # the rest), matching how GitHub numbers them: a 目次
        # heading inside the description keeps the plain anchor.
        _heads = []
        _fence = None
        _toc_at = _summary_end if _summary_end is not None else _header_len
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
            if ln.startswith("## "):
                _heads.append((_i, ln[3:]))
        if len(_heads) >= 8:
            _seen: dict = {_anchor(it.get("title", "")): 0}
            _anchors: dict = {}

            def _number(_key, _text):
                _a = _anchor(_text)
                if _a in _seen:
                    _seen[_a] += 1
                    _a = f"{_a}-{_seen[_a]}"
                else:
                    _seen[_a] = 0
                _anchors[_key] = _a

            for _i, _h in _heads:
                if _i < _toc_at:
                    _number(_i, _h)
            _number("toc", "目次")
            for _i, _h in _heads:
                if _i >= _toc_at:
                    _number(_i, _h)
            _toc = [f"- [{_h}](#{_anchors[_i]})" for _i, _h in _heads]
            _pre = [] if _toc_at == 0 or not out[_toc_at - 1].strip() else [""]
            out = out[:_toc_at] + _pre + ["## 目次", ""] + _toc + [""] + out[_toc_at:]
        if _prevnext:
            out += ["", "---", "", _prevnext]
        text = f"---\n{fm_text}\n---\n\n" + "\n".join(out).rstrip("\n") + "\n"
        (dest_dir / f"{it['id']}.md").write_text(text, encoding="utf-8")
        count += 1
    print(f"items written: {count} ({items_dir})")


def _glossary_appendix():
    return _registry_appendix(
        "glossary.yaml", "terms", "用語集", ["用語", "別名", "定義"],
        lambda _t: f"| {_t.get('term')} | {'、'.join(str(x) for x in _t.get('aliases') or [])} | {_t.get('definition', '')} |",
        key_field="term")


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
    transitions page in _project: every screen item contributes
    its transitions; a destination that names another screen
    item's title joins that item's node, and any other destination
    becomes a node of its own, as in the per-item diagrams."""
    titles = {}
    for oid in sorted(items):
        o = items[oid]
        if isinstance(o, dict) and o.get("type") == "screen":
            titles.setdefault(str(o.get("title") or oid), []).append(oid)
    names: list = []
    edges: list = []

    def _add(v):
        if v not in names:
            names.append(v)

    for oid in sorted(items):
        o = items[oid]
        if not isinstance(o, dict) or o.get("type") != "screen":
            continue
        start = str(o.get("title") or oid)
        for r in o.get("transitions") or []:
            if not isinstance(r, dict):
                continue
            v = r.get("to")
            if v in (None, ""):
                continue
            _add(start)
            _add(str(v))
            edges.append((start, str(v), r.get("on", r.get(True))))
    if not edges:
        return None
    ids = _node_ids(names, "n")
    lines = ["```mermaid", "flowchart TD"]
    for n in names:
        _disp = "、".join(_item_display_name(oid) for oid in titles[n]) if n in titles else n
        lines.append(f'    {ids[n]}["{_mermaid_name(_disp)}"]')
    for f, t, lab in edges:
        if lab not in (None, ""):
            lines.append(f"    {ids[f]} -->|{_mermaid_flow_label(lab)}| {ids[t]}")
        else:
            lines.append(f"    {ids[f]} --> {ids[t]}")
    lines.append("```")
    return "\n".join(lines)


_CHANGE_KIND_LABELS = {"add": "追加", "modify": "変更", "deprecate": "廃止"}
_CHANGE_STATUS_LABELS = {"proposed": "提案中", "approved": "承認済み", "applied": "反映済み", "rejected": "却下"}
LINK_TYPE_LABELS = {"satisfies": "満たす", "verifies": "検証する", "derives": "由来する", "refines": "詳細化する", "uses": "使う"}
_IMPACT_DIRECTION_LABELS = {"upstream": "上流", "downstream": "下流", "both": "両方向"}
_IMPACT_DISPOSITION_LABELS = {"follow": "追随する", "unaffected": "影響なし"}


def _load_change_proposals():
    """Change proposals under yaml/_plans, in file-name order.

    Proposals sit outside the validation gate, so a file that does
    not parse does not stop the build; its name comes back in the
    second list so the generated page can say it was left out.
    """
    plans = specs / "_plans"
    props, broken, seen = [], [], set()
    # Active proposals sit in _plans/ itself; applied and rejected
    # ones move to _plans/archive/ (#640). Both are read so the
    # generated pages keep the whole change history either way.
    for sub in ("", "archive"):
        folder = plans / sub if sub else plans
        if not folder.is_dir():
            continue
        for p in sorted(folder.glob("*.change.yaml")):
            rel = f"{sub}/{p.name}" if sub else p.name
            stem = p.name[: -len(".change.yaml")]
            if stem in seen:
                broken.append(rel)
                continue
            seen.add(stem)
            try:
                data = load_yaml(p)
            except Exception:
                broken.append(rel)
                continue
            if isinstance(data, dict) and isinstance(data.get("change"), dict):
                props.append((stem, data, rel))
            else:
                broken.append(rel)
    props.sort(key=lambda t: t[0])
    return props, broken


def _write_generated_project(items_dir) -> None:
    """Project settings and registries for the generated output.

    Writes _project/project.md from project.yaml and one file per
    non-empty registry, reusing the appendix tables built above so the
    project files and the index share the same tables.
    """
    proj_dir = items_dir / "_project"
    _regs = [(f, a) for f, a in _APPENDICES + [("glossary.yaml", _glossary_appendix())] if a]
    if _pfile("project.yaml").exists() or _regs:
        proj_dir.mkdir(parents=True, exist_ok=True)
    written = 0
    if _pfile("project.yaml").exists():
        lines = ["# プロジェクト設定", "", "> 生成物につき編集禁止。正本は specs/yaml/_project/project.yaml である。", "",
                 "[← 仕様目次へ戻る](../index.md)", ""]
        if _overview_rel:
            lines += [f"![プロジェクト概要]({_overview_rel})", ""]
        _pr = _proj.get("project") or {}
        if isinstance(_pr, dict) and _pr:
            lines.append("## プロジェクト")
            for _k, _lab in (("name", "名前"), ("title", "タイトル"), ("version", "版"), ("description", "説明")):
                if _pr.get(_k) not in (None, ""):
                    lines.append(f"- {_lab}: {_pr[_k]}")
            lines.append("")
            # Optional prose about the project itself; only the fields
            # the project actually fills in get a section.
            for _k, _lab in (("background", "背景"), ("purpose", "目的"),
                             ("scope", "対象範囲"), ("out_of_scope", "対象外")):
                _v = _pr.get(_k)
                if _v in (None, "", []):
                    continue
                lines.append(f"## {_lab}")
                if isinstance(_v, list):
                    for _x in _v:
                        lines.append(f"- {_x}")
                else:
                    lines.append(str(_v).strip())
                lines.append("")
        if _proj.get("profile"):
            lines += ["## プロファイル", str(vlabel("profile", _proj["profile"])), ""]
        _doms = _proj.get("domains") or []
        # Keep the project page renderable for malformed scalar domains (#687).
        if not isinstance(_doms, (list, dict, str)):
            _doms = [_doms]
        if _doms:
            lines.append("## ドメイン")
            for _d in _doms:
                if isinstance(_d, dict):
                    lines.append(f"- {_d.get('id')}: {_d.get('title', '')}")
                else:
                    lines.append(f"- {_d}")
            lines.append("")
        if _comp_ids:
            lines.append("## コンポーネント")
            for _cid in _comp_ids:
                _clab = VALUE_LABELS.get("component", {}).get(_cid)
                lines.append(f"- {_clab}（{_cid}）" if _clab else f"- {_cid}")
            lines.append("")
        _sts = _proj.get("statuses") or []
        if _sts:
            lines += ["## 状態", "、".join(str(vlabel("status", x)) for x in _sts), ""]
        _idr = _proj.get("id_rules") or {}
        if isinstance(_idr, dict) and (_idr.get("format") or _idr.get("types") or _idr.get("reuse")):
            lines.append("## IDの形式")
            if _idr.get("format"):
                lines.append(f"- 形式: `{_idr['format']}`")
            if isinstance(_idr.get("types"), list) and _idr["types"]:
                lines.append("- 種類: " + "、".join(type_code_label(x) for x in _idr["types"]))
            if _idr.get("reuse"):
                lines.append(f"- IDの再利用: {vlabel('reuse', _idr['reuse'])}")
            lines.append("")
        _app = _proj.get("applicability") or []
        _app_rows = [e for e in _app if isinstance(e, dict) and e.get("type")] \
            if isinstance(_app, list) else []
        if _app_rows:
            # Which item types this project writes (#600): the
            # same table the viewing HTML shows, in Japanese.
            _APP_DECISION_LABELS = {"apply": "作る", "skip": "作らない", "undecided": "未定"}
            lines += ["## 適用方針", "",
                      "項目の種類ごとに、その仕様書を作るかどうかを定める。", "",
                      "| 項目の種類 | 作るかどうか | 理由 |", "|---|---|---|"]
            for _e in _app_rows:
                _reason = str(_e.get("reason") or "").replace("|", "\\|").replace("\n", " ")
                lines.append(f"| {type_code_label(_e['type'])} | {_APP_DECISION_LABELS.get(str(_e.get('decision')), _e.get('decision') or '')} | {_reason} |")
            lines.append("")
        _rp = _proj.get("review_policy")
        if isinstance(_rp, dict) and _rp.get("audience"):
            # Review strictness follows who uses the system (#676):
            # the same finding is mandatory or a proposal depending
            # on this recorded audience.
            _RP_NOTES = {
                "personal": "通常利用で起こる問題だけを必須とし、セキュリティ・異常系は自分のデータが壊れるものを重く見る。",
                "limited": "権限とデータの取り違えを重く見る。",
                "public": "個人情報・課金・公開範囲・悪用されうる入力は、意図的に作る攻撃でも必須として見る。",
            }
            lines += ["## レビュー方針", "",
                      f"- 利用者範囲: {vlabel('audience', _rp['audience'])}（{_rp['audience']}）"]
            _rp_note = _RP_NOTES.get(str(_rp["audience"]))
            if _rp_note:
                lines.append(f"- 判定の目安: {_rp_note}")
            lines.append("- 例外: 個人情報・認証情報・金銭・法規制に関わる指摘は、方針を理由に水準を下げない。")
            if isinstance(_rp.get("reason"), str) and _rp["reason"]:
                lines.append(f"- 理由: {_rp['reason']}")
            lines.append("")
        (proj_dir / "project.md").write_text("\n".join(lines).rstrip("\n") + "\n", encoding="utf-8")
        written += 1
    for _fname, _appendix in _regs:
        _title = _appendix[1][3:]
        _body = "\n".join(_appendix[3:]).rstrip("\n")
        _text = f"# {_title}\n\n> 生成物につき編集禁止。正本は specs/yaml/_project/{_fname} である。\n\n[← 仕様目次へ戻る](../index.md)\n\n{_body}\n"
        (proj_dir / (_fname[:-5] + ".md")).write_text(_text, encoding="utf-8")
        written += 1
    _dg = _data_overview_diagram()
    if _dg is not None:
        proj_dir.mkdir(parents=True, exist_ok=True)
        _lines = ["# データ関連図", "", "> 生成物につき編集禁止。正本は specs/yaml のデータ項目（DATA）である。", "",
                  "[← 仕様目次へ戻る](../index.md)", "",
                  _dg, "", f"*{_DIAGRAM_NOTES[('data', 'fields')]}*", ""]
        (proj_dir / "data-relations.md").write_text("\n".join(_lines).rstrip("\n") + "\n", encoding="utf-8")
        written += 1
    _sg = _screen_overview_diagram()
    if _sg is not None:
        proj_dir.mkdir(parents=True, exist_ok=True)
        _lines = ["# 画面遷移図", "", "> 生成物につき編集禁止。正本は specs/yaml の画面仕様（SCR）である。", "",
                  "[← 仕様目次へ戻る](../index.md)", "",
                  _sg, "", f"*{_DIAGRAM_NOTES[('screen', 'transitions')]}*", ""]
        (proj_dir / "screen-transitions.md").write_text("\n".join(_lines).rstrip("\n") + "\n", encoding="utf-8")
        written += 1
    _oq_items = [o for o in select_items(lambda x: bool(_open_questions(x)))]
    if _oq_items:
        # The open questions of every item on one page, worded as
        # recorded; a resolved matter leaves the item's
        # open_questions and so leaves this page on the next build.
        proj_dir.mkdir(parents=True, exist_ok=True)
        _total = sum(len(_open_questions(o)) for o in _oq_items)
        _lines = ["# 未決事項", "", "> 生成物につき編集禁止。正本は specs/yaml の各項目のYAMLである。", "",
                  "[← 仕様目次へ戻る](../index.md)", "",
                  f"生成時点で未解決の事項は {_total}件です。", ""]
        _lines += _alert("WARNING", ["未解決の事項が残っています。関係する項目は下書きのままです。"])
        _lines.append("")
        for _o in _oq_items:
            _oid = _o["id"]
            _rel = os.path.relpath(items_dir / item_dirs[_oid] / f"{_oid}.md", proj_dir).replace(os.sep, "/")
            _lines.append(f"## {_item_link(_oid, _rel)}")
            _lines.append("")
            for _q in _open_questions(_o):
                _lines.append(f"- {_q}")
            _lines.append("")
        (proj_dir / "open-questions.md").write_text("\n".join(_lines).rstrip("\n") + "\n", encoding="utf-8")
        written += 1
    _props, _broken = _load_change_proposals()
    if _props or _broken:
        # The changes page is an index: one summary row per proposal,
        # linking to a detail page per proposal under changes/, so the
        # page stays short however many proposals accumulate. A
        # proposal that was applied keeps its page: the pages are the
        # change history. A proposal file that does not parse is named
        # on the index instead of stopping the build.
        proj_dir.mkdir(parents=True, exist_ok=True)
        changes_dir = proj_dir / "changes"

        def _item_cell(_iid):
            if _iid in items:
                _rel = os.path.relpath(items_dir / item_dirs[_iid] / f"{_iid}.md", changes_dir).replace(os.sep, "/")
                return _item_link(_iid, _rel)
            return _cell("item", _iid)

        _lines = ["# 変更提案", "", "> 生成物につき編集禁止。正本は specs/yaml/_plans の変更提案である。", "",
                  "[← 仕様目次へ戻る](../index.md)", "",
                  f"生成時点の変更提案は {len(_props)}件です。", ""]
        for _name in _broken:
            _lines.append(f"- 読み込めなかった提案ファイル: {_name}")
        if _broken:
            _lines.append("")
        # Group by workflow status so active proposals are easy to find
        # even when the change history grows (#664).
        _groups = {status: [] for status in _CHANGE_STATUS_LABELS}
        _groups[None] = []
        for _proposal in _props:
            _status = str(_proposal[1]["change"].get("status"))
            _groups.get(_status, _groups[None]).append(_proposal)
        for _status, _group in _groups.items():
            if not _group:
                continue
            _label = _CHANGE_STATUS_LABELS.get(_status, "不明な状態")
            _lines += [f"## {_label}（{len(_group)}件）", ""]
            _lines.append("| 提案 | 状態 | 作成 | 変更対象 |")
            _lines.append("|---|---|---|---|")
            for _stem, _p, _rel in _group:
                _c = _p.get("change") or {}
                _title = _c.get('title') or _c.get('name') or _stem
                _n = len([_e for _e in (_p.get("changes") or []) if isinstance(_e, dict)])
                _lines.append(f"| [{_title}](changes/{_stem}.md) | {_CHANGE_STATUS_LABELS.get(str(_c.get('status')), _c.get('status') or '')} | {_c.get('created') or ''} | {_n}件 |")
            _lines.append("")
        (proj_dir / "changes.md").write_text("\n".join(_lines).rstrip("\n") + "\n", encoding="utf-8")
        written += 1

        if _props:
            changes_dir.mkdir(parents=True, exist_ok=True)
        for _stem, _p, _rel in _props:
            _c = _p.get("change") or {}
            _lines = [f"# {_c.get('title') or _c.get('name') or _stem}", "",
                      f"> 生成物につき編集禁止。正本は specs/yaml/_plans/{_rel} である。", "",
                      "[← 仕様目次へ戻る](../../index.md)", ""]
            _meta = f"- 状態: {_CHANGE_STATUS_LABELS.get(str(_c.get('status')), _c.get('status') or '')}"
            if _c.get("created"):
                _meta += f" ／ 作成: {_c['created']}"
            if _c.get("approved_by"):
                _meta += f" ／ 承認: {_c['approved_by']}（{_c.get('approved_at') or ''}）"
            _lines.append(_meta)
            if _c.get("reason"):
                _lines.append(f"- 理由: {str(_c['reason']).strip().replace(chr(10), ' ')}")
            _lines.append("")
            _rows = []
            for _e in _p.get("changes") or []:
                if not isinstance(_e, dict):
                    continue
                _iid = str(_e.get("item") or "")
                _rows.append({"item": _iid,
                              "kind": _CHANGE_KIND_LABELS.get(str(_e.get("kind")), str(_e.get("kind") or "")),
                              "before": _e.get("before"), "after": _e.get("after"),
                              "summary": _e.get("summary")})
            if _rows:
                _lines += _dict_table(_rows, ["item", "kind", "before", "after", "summary"], "changes",
                                      format_item=_item_cell).split("\n")
                _lines.append("")
            _raw_unc = _p.get("unchanged")
            if _raw_unc is not None and not isinstance(_raw_unc, list):
                _raw_unc = [_raw_unc]
            _unc_rows = [{"item": str(_u.get("item") or ""),
                          "criterion": _u.get("criterion"), "note": _u.get("note")}
                         for _u in (_raw_unc or []) if isinstance(_u, dict)]
            _unc = [str(_u) for _u in (_raw_unc or []) if not isinstance(_u, (dict, list))]
            if _unc_rows or _unc:
                _lines.append("変えない範囲:")
                _lines.append("")
            if _unc_rows:
                _lines += _dict_table(_unc_rows, ["item", "criterion", "note"], "changes",
                                      format_item=_item_cell).split("\n")
                _lines.append("")
            if _unc:
                for _u in _unc:
                    _lines.append(f"- {_u}")
                _lines.append("")
            _imp_rows = []
            for _u in (_p.get("impacts") or []):
                if not isinstance(_u, dict) or not _u.get("item"):
                    continue
                _imp_rows.append({"item": str(_u.get("item")),
                                  "impact_direction": _IMPACT_DIRECTION_LABELS.get(str(_u.get("direction")), str(_u.get("direction") or "")),
                                  "hops": _u.get("hops"),
                                  "disposition": _IMPACT_DISPOSITION_LABELS.get(str(_u.get("disposition")), str(_u.get("disposition"))) if _u.get("disposition") else "未記録",
                                  "note": _u.get("note")})
            if _imp_rows:
                _lines.append("影響候補:")
                _lines.append("")
                _lines += _dict_table(_imp_rows, ["item", "impact_direction", "hops", "disposition", "note"], "changes",
                                      format_item=_item_cell).split("\n")
                _lines.append("")
            _lines.append("- [変更提案の一覧へ戻る](../changes.md)")
            (changes_dir / f"{_stem}.md").write_text("\n".join(_lines).rstrip("\n") + "\n", encoding="utf-8")
            written += 1
    print(f"project files written: {written} ({proj_dir})")


def _write_generated_index(items_dir) -> None:
    """Table of contents for the generated output.

    markdown/index.md links to every item file, grouped by
    type in TYPE_ORDER, and to the _project files. Links carry the
    path from the generated root so they resolve unambiguously.
    """
    _pr = _proj.get("project") or {}
    if not isinstance(_pr, dict):
        _pr = {}
    _ptitle = str(_pr.get("title") or "").strip() or str(_pr.get("name") or "").strip()
    _head = f"# {_ptitle} 仕様目次" if _ptitle else "# 仕様目次"
    lines = [_head, "", "> 生成物につき編集禁止。正本は specs/ のYAMLである。項目は種別ごとの表で示し、状態は「状態」の列に、未決事項がある項目と要再確認の項目には「印」の列に印が付く。", ""]
    if _pr.get("purpose") or _pr.get("scope"):
        if _pr.get("purpose"):
            lines.append(f"目的: {str(_pr['purpose']).strip()}")
        if _pr.get("scope"):
            lines.append(f"対象範囲: {str(_pr['scope']).strip()}")
        lines.append("")
    if _reading_start:
        # Purpose-based entrances picked by the project (#583), so a
        # first reader does not have to guess which type to open.
        lines.append("## 読み始め")
        lines.append("| 目的 | 入口 |")
        lines.append("|---|---|")
        for _label, _target in _reading_start:
            _d = item_dirs[_target]
            _path = _target if _d == pathlib.Path(".") else f"{_d.as_posix()}/{_target}"
            lines.append(f"| {' '.join(_label.split()).replace('|', '｜')} | {_item_link(_target, f'{_path}.md')} |")
        lines.append("")
    proj_dir = items_dir / "_project"
    _has_project = (proj_dir / "project.md").exists()
    _reg_entries = []
    for _fname, _appendix in [("glossary.yaml", _glossary_appendix())] + list(_APPENDICES):
        if _appendix and (proj_dir / (_fname[:-5] + ".md")).exists():
            _reg_entries.append((_fname[:-5], _appendix[1][3:]))
    if (proj_dir / "open-questions.md").exists():
        # Open questions get their own chapter at the very top of
        # the index, marked as a warning: they are the one thing the
        # reader is expected to act on, and the items they touch
        # stay drafts until they are resolved.
        _oqn = sum(len(_open_questions(o)) for o in items.values() if isinstance(o, dict))
        lines.append(f"## ⚠ 未決事項（{_oqn}件）")
        lines += _alert("WARNING", ["[未決事項の一覧](_project/open-questions.md) — 決まっていない事項が残っている。対処が済むまで、関係する項目は下書きのままになる。"])
        lines.append("")
    if _has_project or _reg_entries or (proj_dir / "changes.md").exists() or (proj_dir / "screen-transitions.md").exists() or (proj_dir / "data-relations.md").exists():
        lines.append("## プロジェクト共通")
        lines.append("| 分類 | ページ | 説明 |")
        lines.append("|---|---|---|")
        if _has_project:
            lines.append("| 設定 | [プロジェクト設定](_project/project.md) | 目的・背景・対象範囲、仕様書の適用方針 |")
        if (proj_dir / "changes.md").exists():
            _cpn = len(_load_change_proposals()[0])
            lines.append(f"| 変更提案 | [変更提案](_project/changes.md) | 変更提案の一覧（{_cpn}件） |")
        if _reg_entries:
            # Registry rows carry their entry counts, counted from
            # the same registry data the appendix tables are built
            # from, so the index shows each registry's size.
            _reg_count = {"glossary": ("terms", "語"), "params": ("parameters", "件"),
                          "errors": ("errors", "件"), "logs": ("logs", "件"),
                          "systems": ("systems", "件"), "metrics": ("metrics", "件"),
                          "calendars": ("calendars", "件"), "design": ("tokens", "件"),
                          "notifications": ("notifications", "件")}
            _reg_desc = {"glossary": "プロジェクトで使う用語の定義", "params": "項目をまたいで使うパラメータの定義",
                         "errors": "エラーコードとメッセージの定義", "logs": "ログイベントと記録項目の定義",
                         "systems": "連携先システムの情報", "metrics": "計測イベントの定義",
                         "calendars": "営業日と休日の定義", "design": "色や余白などのデザインの共通値",
                         "notifications": "通知の送信先と文面の定義"}
            for _name, _title in _reg_entries:
                _sec, _unit = _reg_count.get(_name, (None, "件"))
                _rows = _registry(_name + ".yaml", _sec) if _sec else []
                _cnt = f"（{len(_rows)}{_unit}）" if _rows else ""
                _desc = _reg_desc.get(_name, "")
                lines.append(f"| 登録簿 | [{_title}](_project/{_name}.md) | {_desc}{_cnt} |")
        if (proj_dir / "screen-transitions.md").exists():
            lines.append("| 図 | [画面遷移図](_project/screen-transitions.md) | 画面全体の遷移関係 |")
        if (proj_dir / "data-relations.md").exists():
            lines.append("| 図 | [データ関連図](_project/data-relations.md) | データ項目全体の参照関係 |")
        lines.append("")
    # Group the index by ID domain when a type has multiple domains (#687).
    # Keep the existing order for types with only one domain.
    _domain_titles = {}
    _domains = _proj.get("domains")
    if isinstance(_domains, list):
        for _entry in _domains:
            if (isinstance(_entry, dict) and isinstance(_entry.get("id"), str)
                    and isinstance(_entry.get("title"), str) and _entry["title"].strip()):
                _domain_titles[_entry["id"].upper()] = _entry["title"]
    _types = {}
    for it in select_items(lambda _x: True):
        _types.setdefault(it.get("type"), []).append(it)
    for _cur, _entries in _types.items():
        if lines[-1] != "":
            lines.append("")
        lines.append(f"## {vlabel('type', _cur)}")
        _groups = {}
        for it in _entries:
            _parts = it["id"].split("-")
            _domain = _parts[1] if len(_parts) == 3 else ""
            _groups.setdefault(_domain, []).append(it)
        _multi = sum(bool(_domain) for _domain in _groups) > 1
        _tables = sorted(_groups.items()) if _multi else [("", _entries)]
        for _domain, _rows in _tables:
            if _multi:
                lines.append("")
                if _domain:
                    _title = _domain_titles.get(_domain.upper(), _domain)
                    lines.append(f"### {_title}（{len(_rows)}件）")
                _rows = sorted(_rows, key=lambda it: it["id"])
            lines.append("| 項目 | 状態 | 概要 | 印 |")
            lines.append("|---|---|---|---|")
            for it in _rows:
                _d = item_dirs[it["id"]]
                _path = it["id"] if _d == pathlib.Path(".") else f"{_d.as_posix()}/{it['id']}"
                _status = str(vlabel("status", it["status"])) if it.get("status") else ""
                _marks = []
                if it.get("open_questions"):
                    _marks.append("未決事項あり")
                if it.get("suspect"):
                    _marks.append("要再確認")
                # The index overview is summary when present, otherwise
                # description -- the same choice as the HTML list and the
                # duplicate-overview warning (#626), so all three agree on
                # which text identifies the item in a list.
                _overview = it.get("summary")
                if not (isinstance(_overview, str) and _overview.strip()):
                    _overview = it.get("description")
                _desc_lines = str(_overview or "").strip().splitlines()
                _d1 = _desc_lines[0].strip() if _desc_lines else ""
                if _d1 and "。" not in _d1 and len(_desc_lines) > 1:
                    _rest = "".join(_desc_lines[1:])
                    _end = _rest.find("。")
                    _d1 += _rest[:_end + 1] if _end >= 0 else _rest
                if len(_d1) > 120:
                    _d1 = _d1[:120] + "…"
                _d1 = _d1.replace("|", "｜")
                _link = _item_link(it["id"], f"{_path}.md")
                lines.append(f"| {_link} | {_status} | {_d1} | {'・'.join(_marks)} |")
    text = "\n".join(lines).rstrip("\n") + "\n"
    (items_dir / "index.md").write_text(text, encoding="utf-8")
    print(f"index written: {items_dir / 'index.md'}")


_write_generated_items(out_md)
_write_generated_project(out_md)
_write_generated_index(out_md)

# --- post-build check: verify the generated output against the source ---

_check = find_tool("check_generated.py")
if _check.exists():
    _r = subprocess.run([sys.executable, str(_check), str(root), str(out_md)], capture_output=True, text=True, env={**os.environ, "PYTHONUTF8": "1"}, encoding="utf-8", errors="replace")
    print(_r.stdout, end="")
    if _r.returncode != 0:
        print(_r.stderr, end="", file=sys.stderr)
        shutil.rmtree(out_md, ignore_errors=True)
        print("BUILD ABORTED: post-build check did not pass; previous generated output left unchanged.")
        sys.exit(1)
else:
    print("POST-BUILD CHECK: SKIPPED (check_generated.py not found)")
for _old in list(final_md.iterdir()):
    if _old.is_dir():
        shutil.rmtree(_old)
    else:
        _old.unlink()
for _f in sorted(out_md.iterdir()):
    _f.rename(final_md / _f.name)
out_md.rmdir()
print("generated output updated:", final_md)

# Outputs from before the unification (the generated HTML) are removed
# so no stale output is left behind. Stale files inside markdown/ need
# no separate cleanup: the swap above replaces the whole folder.
_legacy_html = root / "html" / "generated"
if _legacy_html.exists():
    shutil.rmtree(_legacy_html)
    print("legacy HTML output removed:", _legacy_html)

# --- browsing HTML: regenerate alongside the Markdown so it never goes
# stale (#514). The Markdown swap above has already happened, so a failure
# here must be loud instead of leaving an old HTML behind silently. ---
if "--no-html" in sys.argv:
    print("HTML VIEW: SKIPPED by --no-html")
else:
    _html_tool = find_tool("build_html.py")
    if _html_tool.exists():
        _r = subprocess.run([sys.executable, str(_html_tool), str(root)], capture_output=True, text=True, env={**os.environ, "PYTHONUTF8": "1"}, encoding="utf-8", errors="replace")
        print(_r.stdout, end="")
        if _r.returncode != 0:
            print(_r.stderr, end="", file=sys.stderr)
            print("ERROR: Markdown output was updated, but the browsing HTML could not be regenerated; html/index.html may be stale.")
            sys.exit(1)
    else:
        print("HTML VIEW: SKIPPED (build_html.py not found)")
