#!/usr/bin/env python3
"""Periodic checkup report for the 定期点検 (inventory) flow.
Usage: python3 checkup.py [specs_folder] [--stale-days N]
Prints a Markdown inventory to stdout: item counts by status, the per-type
applicability decisions recorded in project.yaml compared with reality
(types decided as needed but still empty, types decided against but
present anyway, and types not yet decided),
draft/review items not updated for a long time, items with open questions, approved items
with no downstream, downstream items not updated after an upstream change
(suspect, judged by updated dates), approved items whose meaning changed after approval (approved_hash mismatch; unrecorded hashes counted only), approved implementation items (of the
types validation does not gate) whose downstream test coverage is not an
approved TEST (classified as draft-only, deprecated-only or unconnected), registry entries nothing references, the latest test execution
record per approved TEST item, expired or soon-expiring change proposals, and deprecated
items. When source
maps (_plans/*.source-map.yaml) exist, their per-status section counts and
leftover pending/unconfirmed sections are reported too.
Files that cannot be read and registry rows that cannot be judged
are reported as such instead of being silently dropped, and one malformed
item never aborts the whole report. This is a report, not a gate: it exits
0 unless the specs folder itself is unusable.
"""
import base64
import datetime
import hashlib
import json
import pathlib
import sys

# Keep stdio in UTF-8 on every platform: on Windows the default
# console encoding (cp932) garbles the Japanese output (#475).
for _stream in (sys.stdout, sys.stderr):
    try:
        _stream.reconfigure(encoding="utf-8")
    except Exception:
        pass

import yaml


def parse_args(args: list[str]) -> tuple[list[str], int]:
    stale_days = 30
    positional = []
    index = 0
    while index < len(args):
        arg = args[index]
        if arg == "--stale-days":
            try:
                stale_days = int(args[index + 1])
            except (IndexError, ValueError):
                print("ERROR: --stale-days needs an integer number of days")
                sys.exit(1)
            index += 2
        else:
            if not arg.startswith("--"):
                positional.append(arg)
            index += 1
    return positional, stale_days


_pos, stale_days = parse_args(sys.argv[1:])
root = pathlib.Path(_pos[0]) if _pos else pathlib.Path(__file__).resolve().parents[2]
if not (root / "yaml").is_dir():
    print(f"ERROR: {root}/yaml not found (the split layout specs/yaml + specs/markdown is required)")
    sys.exit(1)
_src = root / "yaml"

SKIP_DIRS = {"_schemas", "_templates", "_project", "tools", "generated", "_plans"}
SKIP_FILES = {"project.yaml", "glossary.yaml", "params.yaml", "errors.yaml", "logs.yaml", "systems.yaml", "metrics.yaml", "calendars.yaml", "design.yaml", "notifications.yaml"}
items = {}
origin: dict = {}
skipped = []
for p in sorted(_src.rglob("*.yaml")):
    rel = p.relative_to(_src)
    if not SKIP_DIRS.isdisjoint(rel.parts[:-1]) or p.name in SKIP_FILES:
        continue
    try:
        data = yaml.safe_load(p.read_text(encoding="utf-8"))
    except Exception:
        skipped.append(f"{rel}（YAMLを読み込めない）")
        continue
    if not isinstance(data, dict):
        skipped.append(f"{rel}（項目の形式ではない）")
        continue
    if not isinstance(data.get("id"), str):
        skipped.append(f"{rel}（IDがない、または文字列ではない）")
        continue
    if not isinstance(data.get("type"), str):
        # a type in an unexpected shape (a list, a mapping, ...) must
        # not take the whole report down: treat the item as untyped,
        # so set membership and layer lookups downstream stay safe
        data["type"] = None
    if data["id"] in items:
        skipped.append(f"{origin[data['id']]}（ID {data['id']} が重複し、{rel} に置き換えられた）")
    origin[data["id"]] = rel
    items[data["id"]] = data

def _registry(fname, key, idkey):
    """(entries, problem): entries are the registry's ID-like values, or
    None when the registry file itself is absent. problem is a message
    when the registry cannot be judged completely."""
    f = _src / "_project" / fname
    if not f.exists():
        return None, None
    try:
        reg = yaml.safe_load(f.read_text(encoding="utf-8"))
    except Exception:
        return [], "登録簿を読み込めない"
    if not isinstance(reg, dict) or not isinstance(reg.get(key), list):
        return [], "登録簿の形式が不正"
    rows = reg[key]
    values = []
    for r in rows:
        if not isinstance(r, dict) or not isinstance(r.get(idkey), str):
            return values, "形式が不正な行がある"
        values.append(r[idkey])
    return values, None

TYPE_JA = {"requirement": "要件", "specification": "機能仕様", "flow": "業務フロー", "screen": "画面仕様",
           "interface": "インターフェース", "data": "データ", "nonfunctional": "非機能要件",
           "permission": "権限マトリクス", "state": "状態遷移", "job": "バッチ・ジョブ", "deployment": "デプロイ・環境仕様", "operation": "運用仕様",
           "policy": "方針", "design": "設計", "decision": "決定記録", "test": "テスト仕様"}
STATUS_JA = {"draft": "下書き", "review": "レビュー中", "approved": "承認済み", "deprecated": "廃止"}
today = datetime.date.today()

def _status(d):
    s = d.get("status")
    return s if isinstance(s, str) else "（不明）"

def _status_ja(item):
    status = _status(item)
    return STATUS_JA.get(status, status)


def _type_ja(d):
    return TYPE_JA.get(str(d.get("type")), str(d.get("type")))

def _downstream(d):
    links = d.get("links")
    if not isinstance(links, dict):
        return None
    down = links.get("downstream")
    return down if isinstance(down, list) else None

def _upstream(d):
    links = d.get("links")
    if not isinstance(links, dict):
        return None
    up = links.get("upstream")
    return up if isinstance(up, list) else None

def _as_date(v):
    try:
        return datetime.date.fromisoformat(str(v)[:10])
    except ValueError:
        return None

def _cell(c):
    return str(c).replace("|", "｜").replace("\n", " ")

def _table(headers, rows):
    out = ["| " + " | ".join(_cell(h) for h in headers) + " |", "|" + "---|" * len(headers)]
    out += ["| " + " | ".join(_cell(c) for c in r) + " |" for r in rows]
    return out

def _table_or_empty(headers, rows):
    return (_table(headers, rows) if rows else ["（該当なし）"]) + [""]


lines = ["# 定期点検レポート", "",
         f"- 対象: {root}",
         f"- 基準日: {today.isoformat()}",
         f"- 項目数: {len(items)}",
         f"- 停滞の目安: {stale_days}日以上更新のない下書き・レビュー中", ""]

lines += ["## 状態別の件数", ""]
counts: dict = {}
for d in items.values():
    status = _status(d)
    counts[status] = counts.get(status, 0) + 1
status_rows = [[STATUS_JA.get(s, s), counts[s]] for s in ("draft", "review", "approved", "deprecated") if counts.get(s)]
status_rows += [[s, counts[s]] for s in sorted(counts, key=str) if s not in STATUS_JA]
status_rows.append(["合計", len(items)])
lines += _table(["状態", "件数"], status_rows) + [""]

lines += ["## 仕様書の適用方針", "",
          "（種別ごとに「作る／作らない／未定」の判断を project.yaml の applicability に記録し、実態と照合する。「作る」なのに項目が無い種別は作り忘れの疑いとして、「作らない」なのに項目が在る種別は矛盾として拾う。途中で必要になって作る場合は、項目作成に合わせて適用方針を「作る」に直し、理由に経緯を残す）", ""]
TYPE_CODE_JA = {"REQ": "要件", "SPEC": "機能仕様", "FLOW": "業務フロー", "SCR": "画面仕様",
                "IF": "インターフェース", "DATA": "データ", "PDATA": "物理データ", "NFR": "非機能要件", "PERM": "権限マトリクス",
                "STATE": "状態遷移", "JOB": "バッチ・ジョブ", "DEP": "デプロイ・環境仕様", "OPS": "運用仕様",
                "DES": "基本設計", "DDES": "詳細設計", "DEC": "決定記録", "TEST": "テスト仕様", "POL": "方針"}
DEFAULT_TYPE_CODES = ["REQ", "SPEC", "FLOW", "SCR", "IF", "DATA", "PDATA", "NFR", "PERM", "STATE", "JOB", "DEP", "OPS", "DES", "DDES", "DEC", "TEST", "POL"]
_proj_file = _src / "_project" / "project.yaml"
_proj = None
_proj_problem = None
if _proj_file.exists():
    try:
        _proj = yaml.safe_load(_proj_file.read_text(encoding="utf-8"))
        if not isinstance(_proj, dict):
            _proj, _proj_problem = None, "project.yaml がマッピングではない"
    except Exception:
        _proj_problem = "project.yaml を読み込めない"
if _proj_problem:
    lines += [f"（{_proj_problem}ため、適用方針を照合できない）", ""]
else:
    _idr = (_proj or {}).get("id_rules")
    _codes = _idr.get("types") if isinstance(_idr, dict) else None
    type_codes = [c for c in _codes if isinstance(c, str)] if isinstance(_codes, list) and _codes else DEFAULT_TYPE_CODES
    prefix_counts: dict = {}
    for _iid in items:
        _prefix = str(_iid).split("-", 1)[0]
        prefix_counts[_prefix] = prefix_counts.get(_prefix, 0) + 1
    decisions: dict = {}
    app_problem = None
    _app = (_proj or {}).get("applicability")
    if _app is not None:
        if not isinstance(_app, list):
            app_problem = "applicability がリストではない"
        else:
            for _e in _app:
                if not isinstance(_e, dict) or not isinstance(_e.get("type"), str) \
                        or _e.get("decision") not in ("apply", "skip", "undecided") \
                        or _e.get("type") not in type_codes or _e.get("type") in decisions:
                    app_problem = "applicability に形式が不正な行がある"
                    continue
                decisions[_e["type"]] = _e
    if app_problem:
        lines += [f"（{app_problem}ため、形式が不正な行は無視する。形式は検証で確認できる）", ""]
    if _app is None or _app == []:
        lines += ["（適用方針は未設定です。全種別を未定として扱います。種別ごとに「作る／作らない／未定」を project.yaml の applicability に記録すると、作り忘れの疑いをここで拾えるようになります）", ""]
    _n_apply = sum(1 for c in type_codes if decisions.get(c, {}).get("decision") == "apply")
    _n_skip = sum(1 for c in type_codes if decisions.get(c, {}).get("decision") == "skip")
    _n_undecided = len(type_codes) - _n_apply - _n_skip
    lines += [f"- 判断の内訳: 作る {_n_apply}種別 / 作らない {_n_skip}種別 / 未定 {_n_undecided}種別", ""]
    lines += ["### 作り忘れの疑い（「作る」なのに項目が0件）", ""]
    missing_rows = [[TYPE_CODE_JA.get(c, c), c, decisions[c].get("reason") or ""]
                    for c in type_codes
                    if decisions.get(c, {}).get("decision") == "apply" and not prefix_counts.get(c)]
    lines += _table_or_empty(["種別", "コード", "理由"], missing_rows)
    # A type decided against (skip) that nevertheless has items is a
    # contradiction between the recorded policy and reality: it used
    # to pass silently because skip types were not listed at all.
    # Deprecated items alone do not count -- nothing is being made.
    active_counts: dict = {}
    for _iid, _d in items.items():
        if _status(_d) == "deprecated":
            continue
        _prefix = str(_iid).split("-", 1)[0]
        active_counts[_prefix] = active_counts.get(_prefix, 0) + 1
    lines += ["### 矛盾（「作らない」なのに項目が在る）", ""]
    contradiction_rows = [[TYPE_CODE_JA.get(c, c), c, active_counts[c], decisions[c].get("reason") or ""]
                          for c in type_codes
                          if decisions.get(c, {}).get("decision") == "skip" and active_counts.get(c)]
    lines += _table_or_empty(["種別", "コード", "現在の項目数", "作らない理由"], contradiction_rows)
    lines += ["### 未定の種別", ""]
    undecided_rows = [[TYPE_CODE_JA.get(c, c), c, prefix_counts.get(c, 0)]
                      for c in type_codes
                      if decisions.get(c, {}).get("decision") not in ("apply", "skip")]
    lines += _table_or_empty(["種別", "コード", "現在の項目数"], undecided_rows)

lines += ["## レビュー方針", "",
          "（利用者範囲でレビューの強度を切り替える判断を project.yaml の review_policy に記録する。個人向けは通常利用で起こる問題だけ、限定利用は権限とデータの取り違えを重く、不特定多数向けは個人情報・課金・公開範囲・悪用されうる入力を意図的に作る攻撃でも必須として見る。個人情報・認証情報・金銭・法規制に関わる指摘は、方針を理由に水準を下げない。公開開始・課金開始・個人情報の取扱開始で方針を上げ、影響範囲を見直す）", ""]
REVIEW_AUDIENCE_JA = {"personal": "ローカル・個人向け", "limited": "社内・限定利用", "public": "不特定多数向け"}
if _proj_problem:
    lines += [f"（{_proj_problem}ため、レビュー方針を確認できない）", ""]
else:
    _rp = (_proj or {}).get("review_policy")
    if _rp is None:
        lines += ["（レビュー方針は未設定です。利用者範囲を決めて project.yaml の review_policy に記録すると、レビュー指摘の必須・提案の判定を方針に照らして行えるようになります。未設定の間は、方針を根拠に指摘を見送らないでください）", ""]
    elif not isinstance(_rp, dict) or not isinstance(_rp.get("audience"), str) or _rp.get("audience") not in REVIEW_AUDIENCE_JA:
        lines += ["（review_policy の形式が不正です。形式は検証で確認できます）", ""]
    else:
        _rp_reason = _rp.get("reason") if isinstance(_rp.get("reason"), str) else ""
        lines += [f"- 利用者範囲: {REVIEW_AUDIENCE_JA[_rp['audience']]}（{_rp['audience']}）"]
        if _rp_reason:
            lines += [f"- 理由: {_rp_reason}"]
        lines += [""]

lines += ["## 長く止まっている項目", ""]
stale_rows = []
for k in sorted(items):
    d = items[k]
    if _status(d) not in ("draft", "review"):
        continue
    upd = _as_date(d.get("updated"))
    if upd is None:
        continue
    age = (today - upd).days
    if age >= stale_days:
        stale_rows.append([k, _type_ja(d), _status_ja(d), upd.isoformat(), age, d.get("title")])
lines += _table_or_empty(["ID", "種類", "状態", "更新日", "経過日数", "タイトル"], stale_rows)

lines += ["## 未解決の確認事項がある項目", ""]
question_rows = []
for k in sorted(items):
    d = items[k]
    qs = d.get("open_questions") or []
    if isinstance(qs, list) and qs:
        question_rows.append([k, _status_ja(d), len(qs), " / ".join(str(q) for q in qs)])
lines += _table_or_empty(["ID", "状態", "件数", "内容"], question_rows)

lines += ["## 実環境の確認待ちがある項目", ""]
pending_rows = []
for k in sorted(items):
    d = items[k]
    pcs = d.get("pending_confirmations") or []
    if isinstance(pcs, list) and pcs:
        pending_rows.append([k, _status_ja(d), len(pcs), " / ".join(
            (str(p.get("what")) + (f"（期限: {p['due']}）" if isinstance(p.get("due"), (str, datetime.date)) and str(p["due"]).strip() else ""))
            if isinstance(p, dict) else str(p) for p in pcs)])
lines += _table_or_empty(["ID", "状態", "件数", "内容"], pending_rows)

lines += ["## 承認済みで下流のない項目", "",
          "（テスト・決定記録・方針など、下流を持たないのが通常の項目も含む）", ""]
orphan_rows = [[k, _type_ja(d), d.get("title")]
            for k, d in sorted(items.items())
            if _status(d) == "approved" and _downstream(d) == []]
lines += _table_or_empty(["ID", "種類", "タイトル"], orphan_rows)

lines += ["## 下流の仕様が未作成の承認済み要件", "",
          "（承認済みの要件のうち、下流に機能仕様・画面仕様が辿れないもの。検証では警告に留まるため、具体化の放置をここで拾う）", ""]
def _reaches_spec(start_id):
    seen = set()
    stack = [start_id]
    while stack:
        cur = stack.pop()
        for dn in _downstream(items.get(cur, {})) or []:
            dn = str(dn)
            if dn in seen or dn not in items:
                continue
            seen.add(dn)
            if (items[dn].get("type")) in ("specification", "screen"):
                return True
            stack.append(dn)
    return False
req_gap_rows = [[k, d.get("title")]
                for k, d in sorted(items.items())
                if _status(d) == "approved" and d.get("type") == "requirement" and not _reaches_spec(k)]
lines += _table_or_empty(["ID", "タイトル"], req_gap_rows)

lines += ["## 承認済みテストに届いていない項目", "",
          "（承認済みの実装対象の項目のうち、下流のテスト到達が「承認済みあり」ではないもの。到達区分は下流のテスト仕様の状態で分ける。下書き・レビュー中のテストしかないものは「下書きのみ」、廃止済みのテストしかないものは「廃止済みのみ」、テストがつながっていないものは「TEST未接続」と表示し、廃止済みのテストは到達として数えない。検証では警告に留まるため、テスト仕様の作成・承認漏れをここで拾う。検証対象外の運用項目（verifiable が false）は、検証でも点検でも対象にしない）", ""]
TEST_GAP_TYPES = {"specification", "screen", "flow", "deployment", "operation", "interface", "data", "design", "permission", "state", "job"}
def _test_coverage(start_id):
    # The same four-way判定 as validate and the viewing HTML (#578):
    # 承認済みあり / 下書きのみ (draft and review) / 廃止済みのみ /
    # TEST未接続, from the statuses of the downstream TEST items.
    statuses = set()
    seen = set()
    stack = [start_id]
    while stack:
        cur = stack.pop()
        for dn in _downstream(items.get(cur, {})) or []:
            dn = str(dn)
            if dn in seen or dn not in items:
                continue
            seen.add(dn)
            stack.append(dn)
            if items[dn].get("type") == "test":
                if _status(items[dn]) == "approved":
                    return "承認済みあり"
                statuses.add(_status(items[dn]))
    if statuses - {"deprecated"}:
        return "下書きのみ"
    if statuses:
        return "廃止済みのみ"
    return "TEST未接続"
gap_rows = []
for k, d in sorted(items.items()):
    if _status(d) != "approved" or d.get("type") not in TEST_GAP_TYPES:
        continue
    if d.get("type") == "operation" and d.get("verifiable", True) is False:
        continue
    _coverage = _test_coverage(k)
    if _coverage != "承認済みあり":
        gap_rows.append([k, _type_ja(d), _coverage, d.get("title")])
lines += _table_or_empty(["ID", "種類", "テスト到達区分", "タイトル"], gap_rows)

lines += ["## 振る舞いの関係の網羅", "",
          "（承認済みの機能仕様・業務フローごとに、下流に辿れる種別と、辿れない種別の一覧。欠けている種別がある項目のみ載せる。廃止済みのテスト仕様は届いている種別に数えない。欠けている種別が必ず問題なのではない。状態を持たない仕様や、データを扱わない仕様もある。つなぎ忘れでないかの確認に使う）", ""]
BEHAVIOR_TARGET_TYPES = ["data", "state", "screen", "interface", "permission", "test"]
def _reachable_types(start_id):
    seen = set()
    types = set()
    stack = [start_id]
    while stack:
        cur = stack.pop()
        for dn in _downstream(items.get(cur, {})) or []:
            dn = str(dn)
            if dn in seen or dn not in items:
                continue
            seen.add(dn)
            stack.append(dn)
            # A deprecated TEST is not reached coverage (#578), the
            # same判定 as the test-coverage section above.
            if items[dn].get("type") and not (items[dn].get("type") == "test"
                                              and _status(items[dn]) == "deprecated"):
                types.add(items[dn]["type"])
    return types
cov_rows = []
for k, d in sorted(items.items()):
    if _status(d) == "approved" and d.get("type") in ("specification", "flow"):
        _rt = _reachable_types(k)
        _missing = [TYPE_JA[t] for t in BEHAVIOR_TARGET_TYPES if t not in _rt]
        if _missing:
            _reached = [TYPE_JA[t] for t in BEHAVIOR_TARGET_TYPES if t in _rt]
            cov_rows.append([k, d.get("title"), "、".join(_reached) or "（なし）", "、".join(_missing)])
lines += _table_or_empty(["ID", "タイトル", "届いている種別", "欠けている種別"], cov_rows)

lines += ["## 縦方向のつながり（上位層への接続）", "",
          "（層の対応は、価値＝方針・決定記録・要件、業務＝業務フロー、境界＝画面仕様・インターフェース、システム＝その他の種別。承認済みの項目のうち、上流を辿っても自分の層より上の層の項目に届かないものを載せる。途中の項目の状態は問わない。最上位の層（価値）の項目は対象外。同層内の重なりや粒度のばらつきは機械では判定せず、レビューで確認する）", ""]
LAYER_OF = {"policy": 0, "decision": 0, "requirement": 0, "flow": 1, "screen": 2, "interface": 2}
LAYER_JA = {0: "価値", 1: "業務", 2: "境界", 3: "システム"}
def _layer(t):
    if t not in TYPE_JA:
        return None
    return LAYER_OF.get(t, 3)
def _reaches_higher_layer(start_id):
    own = _layer(items[start_id].get("type"))
    seen = set()
    stack = [start_id]
    while stack:
        cur = stack.pop()
        for up in _upstream(items.get(cur, {})) or []:
            up = str(up)
            if up in seen or up not in items:
                continue
            seen.add(up)
            stack.append(up)
            _l = _layer(items[up].get("type"))
            if _l is not None and _l < own:
                return True
    return False
vert_rows = [[k, _type_ja(d), LAYER_JA[_layer(d.get("type"))], d.get("title")]
             for k, d in sorted(items.items())
             if _status(d) == "approved" and _layer(d.get("type")) not in (None, 0) and not _reaches_higher_layer(k)]
lines += _table_or_empty(["ID", "種類", "層", "タイトル"], vert_rows)

lines += ["## 上流の変更後に更新されていない下流（要再確認）", "",
          "（判定は更新日の日付単位の近似であり、同日内の変更順序は追えない）", ""]
suspect_rows = []
for k in sorted(items):
    d = items[k]
    upd = _as_date(d.get("updated"))
    if upd is None:
        continue
    for down_id in _downstream(d) or []:
        down = items.get(str(down_id))
        if down is None:
            continue
        down_upd = _as_date(down.get("updated"))
        if down_upd is not None and upd > down_upd:
            suspect_rows.append([str(down_id), down_upd.isoformat(), k, upd.isoformat()])
suspect_rows.sort(key=lambda r: (r[0], r[2]))
lines += _table_or_empty(["下流ID", "下流の更新日", "上流ID", "上流の更新日"], suspect_rows)

lines += ["## 要再確認の印（suspect）が付いた項目", ""]
flag_rows = []
for k in sorted(items):
    d = items[k]
    sus = d.get("suspect")
    if not isinstance(sus, list):
        continue
    for e in sus:
        if isinstance(e, dict) and e.get("item"):
            flag_rows.append([k, d.get("title"), str(e["item"]), str(e.get("since") or ""), str(e.get("via") or "")])
lines += _table_or_empty(["ID", "タイトル", "変更された上流", "付いた日", "起点"], flag_rows)

# approval hash (#560): approved items whose meaning fields no longer
# match the hash recorded at approval. Unrecorded hashes are counted
# only, so projects that predate the field are not flooded. Keep this
# hash in sync with approval.py / validate.py / build_html.py.
_APPROVAL_EXCLUDED = {"status", "version", "updated", "approved_by",
                      "approved_at", "approved_hash", "suspect", "owner", "tags",
                      "links", "created", "pending_confirmations"}
def _approval_hash(data):
    def norm(v):
        if isinstance(v, dict):
            return {(k if isinstance(k, str) else f"{type(k).__name__}:{k}"): norm(x)
                    for k, x in v.items()}
        if isinstance(v, (list, tuple)):
            return [norm(x) for x in v]
        if isinstance(v, (set, frozenset)):
            return sorted((norm(x) for x in v),
                          key=lambda x: json.dumps(x, ensure_ascii=False,
                                                   sort_keys=True, default=str))
        if isinstance(v, (datetime.date, datetime.datetime)):
            return v.isoformat()
        if isinstance(v, bytes):
            return {"__bytes__": base64.b64encode(v).decode("ascii")}
        return v
    payload = {k: norm(v) for k, v in data.items() if k not in _APPROVAL_EXCLUDED}
    text = json.dumps(payload, ensure_ascii=False, sort_keys=True,
                      separators=(",", ":"), default=str)
    return hashlib.sha256(text.encode("utf-8")).hexdigest()[:16]

lines += ["## 承認後の変更", "",
          "（承認時に記録した approved_hash と、現在の意味欄（運用欄を除く全欄）から計算した値が食い違う承認済み項目。承認済みの変更提案の差分どおりの反映であれば、反映後の仕様レビューで範囲内と確認してから、承認者と承認日を更新し、再承認なしで approval.py record で記録し直し、緊急修正の追いつかせであれば事後承認を得てから承認者と承認日を更新して記録し直し、そうでなければ変更提案を更新する（まだ何も反映していないか、反映した分を戻した場合に限る）か、追加の差分は別の変更提案として承認を得るか、超過分を取り消してから記録し直す）", ""]
# Grouped by type (#646), by ID prefix in the same labels and
# order as the viewing HTML menu, so the per-type counts are
# visible at a glance and the two reports line up (logical and
# physical data, basic and detailed design stay separate). The
# subheading is shown even for a single type, so the layout does
# not change shape as items are added or cleared.
_CHANGED_TYPE_LABEL = {"REQ": "要件", "SPEC": "機能仕様", "FLOW": "業務フロー",
                       "SCR": "画面仕様", "IF": "インターフェース",
                       "DATA": "データ（論理）", "PDATA": "データ（物理）",
                       "NFR": "非機能要件", "PERM": "権限マトリクス",
                       "STATE": "状態遷移", "JOB": "バッチ・ジョブ",
                       "DEP": "デプロイ・環境", "OPS": "運用仕様",
                       "DES": "設計", "DDES": "詳細設計", "DEC": "決定記録",
                       "TEST": "テスト仕様", "POL": "方針"}
changed_groups = {}
unrecorded_count = 0
for k, d in sorted(items.items()):
    if _status(d) != "approved":
        continue
    recorded = d.get("approved_hash")
    if recorded is None:
        unrecorded_count += 1
    elif recorded != _approval_hash(d):
        changed_groups.setdefault(k.split("-", 1)[0], []).append(
            [k, d.get("title"), str(d.get("approved_at") or "")])
if changed_groups:
    changed_types = [t for t in _CHANGED_TYPE_LABEL if t in changed_groups] \
        + sorted(t for t in changed_groups if t not in _CHANGED_TYPE_LABEL)
    for t in changed_types:
        rows = changed_groups[t]
        lines += [f"### {_CHANGED_TYPE_LABEL.get(t, t)}（{len(rows)}件）", ""]
        lines += _table_or_empty(["ID", "タイトル", "承認日"], rows)
else:
    lines += _table_or_empty(["ID", "タイトル", "承認日"], [])
if unrecorded_count:
    lines += [f"- approved_hash が未記録の承認済み項目: {unrecorded_count}件（approval.py record で記録すると、以後は承認後の変更を検出できる）", ""]

# traceability information model: when the project keeps a rule table
# at _project/tim.yaml, every item of a rule's from-type must connect
# to at least one item of the to-type. A rule naming a link type only
# counts links typed that way, on either endpoint.
LINK_TYPE_JA = {"satisfies": "満たす", "verifies": "検証する", "derives": "由来する", "refines": "詳細化する", "uses": "使う"}
_tim_file = _src / "_project" / "tim.yaml"
if _tim_file.is_file():
    lines += ["## リンク必須表（TIM）との照合", "",
              "（_project/tim.yaml の規則ごとに、その種別の全項目が相手の種別へ接続しているかを見る。リンクの種類を挙げた規則では、その種類が付いたリンクだけを接続と数え、注記はどちらの項目に書かれていてもよい。不足は問題の断定ではない）", ""]
    try:
        _tim = yaml.safe_load(_tim_file.read_text(encoding="utf-8"))
    except Exception:
        _tim = None
    _tim_rules = _tim.get("rules") if isinstance(_tim, dict) else None
    if not isinstance(_tim_rules, list):
        lines += ["tim.yaml を読み込めないか、rules が一覧ではありません。", ""]
    else:
        _tim_rows = []
        _tim_bad = []
        for _r in _tim_rules:
            if not isinstance(_r, dict) or str(_r.get("from")) not in TYPE_JA or str(_r.get("to")) not in TYPE_JA \
                    or (_r.get("link_type") is not None and str(_r.get("link_type")) not in LINK_TYPE_JA):
                _tim_bad.append(str(_r))
                continue
            _lt = _r.get("link_type")
            _must = f"{TYPE_JA[str(_r['from'])]} → {TYPE_JA[str(_r['to'])]}" + (f"（{LINK_TYPE_JA[str(_lt)]}）" if _lt else "")
            for _iid in sorted(items):
                _d = items[_iid]
                if str(_d.get("type")) != str(_r.get("from")):
                    continue
                _links = _d.get("links")
                if not isinstance(_links, dict):
                    _links = {}
                _peers = set()
                for _rel in ("upstream", "downstream"):
                    if isinstance(_links.get(_rel), list):
                        _peers |= {str(x) for x in _links[_rel]}
                _my_lt = _d.get("link_types")
                if not isinstance(_my_lt, dict):
                    _my_lt = {}
                _ok = False
                for _p in _peers:
                    _pd = items.get(_p)
                    if _pd is None or str(_pd.get("type")) != str(_r.get("to")):
                        continue
                    if _lt is None:
                        _ok = True
                        break
                    _their_lt = _pd.get("link_types")
                    if not isinstance(_their_lt, dict):
                        _their_lt = {}
                    if str(_lt) in (str(_my_lt.get(_p)), str(_their_lt.get(_iid))):
                        _ok = True
                        break
                if not _ok:
                    _tim_rows.append([_iid, _d.get("title"), _must])
        lines += _table_or_empty(["ID", "タイトル", "不足している接続"], _tim_rows)
        for _b in _tim_bad:
            lines.append(f"- 規則として読み取れなかった行: {_b}")
        if _tim_bad:
            lines.append("")


# test execution records (_plans/test-results.yaml, issue #303):
# latest record per approved TEST item, flagging no record, a latest
# fail, and a TEST item revised after the recorded version.
lines += ["## 実行記録の状態", "",
          "（承認済みのテスト仕様ごとに、_plans/test-results.yaml の最新記録を示す。記録なし・最新がfail・テスト仕様の版が記録時点より新しいものは、実行や再実行の要否を確認する。記録の形式の誤りは検証で確認する）", ""]
def _version_key(v):
    parts = []
    for part in str(v).replace("-", ".").split("."):
        try:
            parts.append((0, int(part), ""))
        except ValueError:
            parts.append((1, 0, part))
    while parts and parts[-1] == (0, 0, ""):
        parts.pop()
    return parts
_tr_file = _src / "_plans" / "test-results.yaml"
_tr_latest: dict = {}
_tr_problem = None
if _tr_file.is_file():
    try:
        _tr_data = yaml.safe_load(_tr_file.read_text(encoding="utf-8"))
    except Exception:
        _tr_data = None
        _tr_problem = "test-results.yaml を読み込めない"
    if _tr_data is None and _tr_problem is None:
        _tr_data = []
    if _tr_problem is None and not isinstance(_tr_data, list):
        _tr_problem = "test-results.yaml が記録の一覧ではない"
        _tr_data = []
    for _idx, _rec in enumerate(_tr_data or []):
        if not isinstance(_rec, dict) or not isinstance(_rec.get("test"), str):
            _tr_problem = _tr_problem or "test-results.yaml に形式が不正な記録がある"
            continue
        if any(_rec.get(_f) in (None, "") for _f in ("test_version", "executed_at", "result")) \
                or _rec.get("result") not in ("pass", "fail", "blocked") \
                or _as_date(_rec.get("executed_at")) is None \
                or (_rec.get("acceptance") is not None
                    and _rec.get("acceptance") not in ("accepted", "rejected", "pending")):
            _rec = dict(_rec, _malformed=True)
            _tr_problem = _tr_problem or "test-results.yaml に形式が不正な記録がある（形式は検証で確認する）"
        _key = (str(_rec.get("executed_at") or ""), _idx)
        _cur = _tr_latest.get(_rec["test"])
        if _cur is None or _key >= _cur[0]:
            _tr_latest[_rec["test"]] = (_key, _rec)
if _tr_problem:
    lines += [f"（{_tr_problem}ため、実行記録を完全には照合できない）", ""]
_tr_rows = []
for k, d in sorted(items.items()):
    if _status(d) != "approved" or d.get("type") != "test":
        continue
    _entry = _tr_latest.get(k)
    if _entry is None:
        _tr_rows.append([k, d.get("title"), "（記録なし）", "", "", d.get("version"), "", "記録なし"])
        continue
    _rec = _entry[1]
    _flags = []
    if _rec.get("_malformed"):
        _flags.append("形式不正の記録")
    _exec_date = _as_date(_rec.get("executed_at"))
    if _exec_date is not None and _exec_date > today:
        _flags.append("実行日が未来（日付の誤りの疑い）")
    if _rec.get("result") == "fail":
        _flags.append("最新fail")
    elif _rec.get("result") == "blocked":
        _flags.append("最新blocked")
    _cur_v, _rec_v = d.get("version"), _rec.get("test_version")
    if _cur_v is not None and _rec_v is not None and _version_key(_cur_v) > _version_key(_rec_v):
        _flags.append("版が古い（再実行の要否を確認）")
    elif _cur_v is not None and _rec_v is not None and _version_key(_rec_v) > _version_key(_cur_v):
        _flags.append("記録した版が現在の版より新しい（版の誤りの疑い）")
    _acc = _rec.get("acceptance") or ""
    if _acc and _rec.get("accepted_by"):
        _acc = f"{_acc}（{_rec['accepted_by']}）"
    _tr_rows.append([k, d.get("title"), str(_rec.get("executed_at") or "")[:10],
                     _rec.get("result") or "", _rec_v, _cur_v, _acc,
                     "、".join(_flags) or "問題なし"])
lines += _table_or_empty(["ID", "タイトル", "最新実行日", "結果", "記録した版", "現在の版", "受入判定", "状態"], _tr_rows)

lines += ["## 変更提案の期限の状態", ""]
expiry_rows = []
expiry_problems = []
for proposal in sorted((_src / "_plans").glob("*.change.yaml")) + sorted((_src / "_plans" / "archive").glob("*.change.yaml")):
    try:
        doc = yaml.safe_load(proposal.read_text(encoding="utf-8"))
    except (OSError, ValueError, yaml.YAMLError):
        expiry_problems.append(f"{proposal.name}（提案を読み込めない）")
        continue
    change = doc.get("change") if isinstance(doc, dict) else None
    if not isinstance(change, dict) or change.get("status") not in ("proposed", "approved", "applied"):
        continue
    if "expires_at" not in change:
        continue
    closed_value = str(change.get("waiver_closed_at"))
    closed = _as_date(closed_value)
    if closed is not None and closed.isoformat() == closed_value:
        continue
    value = str(change["expires_at"])
    expires = _as_date(value)
    if expires is None or expires.isoformat() != value:
        expiry_problems.append(f"{proposal.name}（expires_at の形式が不正。検証で確認する）")
        continue
    remaining = (expires - today).days
    if remaining <= 14:
        name = change.get("name")
        if not isinstance(name, str) or not name:
            name = proposal.name[: -len(".change.yaml")]
        expiry_rows.append([name, expires, remaining, "期限切れ" if remaining < 0 else "期限間近"])
lines += _table_or_empty(["提案名", "期限", "残日数", "警告"], expiry_rows)
if expiry_problems:
    lines += [f"- {_cell(problem)}" for problem in expiry_problems] + [""]

lines += ["## 参照されていない登録簿", ""]
if skipped:
    lines += ["（読み込めなかった項目があるため、未参照の判定は不完全）", ""]
registry_references = (
    ("params.yaml", "parameters", "name", "共通パラメータ", "uses_params"),
    ("errors.yaml", "errors", "code", "エラーコード", "error_codes"),
    ("logs.yaml", "logs", "event", "ログイベント", "log_events"),
    ("metrics.yaml", "metrics", "name", "計測イベント", "metric_events"),
    ("notifications.yaml", "notifications", "event", "通知イベント", "notification_events"),
)
for fname, key, idkey, title, field in registry_references:
    lines += [f"### {title}", ""]
    values, problem = _registry(fname, key, idkey)
    if problem:
        lines += [f"（{problem}ため、未参照を確定できない）", ""]
        continue
    if values is None:
        lines += ["（登録簿なし）", ""]
        continue
    if not values:
        lines += ["（登録値なし）", ""]
        continue
    used: set = set()
    for d in items.values():
        v = d.get(field) or []
        if isinstance(v, list):
            used.update(str(x) for x in v)
    unused = [u for u in values if u not in used]
    if unused:
        lines += [f"- {u}" for u in unused]
    else:
        lines.append("（なし）")
    lines.append("")

lines += ["### システム", ""]
values, problem = _registry("systems.yaml", "systems", "system_id")
if problem:
    lines += [f"（{problem}ため、未参照を確定できない）", ""]
elif values is None:
    lines += ["（登録簿なし）", ""]
elif not values:
    lines += ["（登録値なし）", ""]
else:
    used = set()
    for d in items.values():
        if d.get("type") != "interface":
            continue
        _participants = d.get("participants")
        for _p in _participants if isinstance(_participants, list) else []:
            if isinstance(_p, dict) and _p.get("system"):
                used.add(str(_p["system"]))
    unused = [u for u in values if u not in used]
    if unused:
        lines += [f"- {u}" for u in unused]
    else:
        lines.append("（なし）")
    lines.append("")

lines += ["### 営業日カレンダー", ""]
values, problem = _registry("calendars.yaml", "calendars", "calendar_id")
if problem:
    lines += [f"（{problem}ため、未参照を確定できない）", ""]
elif values is None:
    lines += ["（登録簿なし）", ""]
elif not values:
    lines += ["（登録値なし）", ""]
else:
    used = set()
    for d in items.values():
        if d.get("type") != "job":
            continue
        _ref = d.get("calendar_ref")
        if isinstance(_ref, str) and _ref:
            used.add(_ref)
    unused = [u for u in dict.fromkeys(values) if u not in used]
    if unused:
        lines += [f"- {u}" for u in unused]
    else:
        lines.append("（なし）")
    lines.append("")

lines += ["### デザイントークン", ""]
values, problem = _registry("design.yaml", "tokens", "name")
if problem:
    lines += [f"（{problem}ため、未参照を確定できない）", ""]
elif values is None:
    lines += ["（登録簿なし）", ""]
elif not values:
    lines += ["（登録値なし）", ""]
else:
    _blob = "\n".join(str(d) for d in items.values())
    unused = [u for u in dict.fromkeys(values) if u not in _blob]
    if unused:
        lines += [f"- {u}" for u in unused]
    else:
        lines.append("（なし）")
    lines.append("")

lines += ["## 廃止済みの項目", ""]
deprecated_rows = [[k, _type_ja(d), d.get("title")]
        for k, d in sorted(items.items()) if _status(d) == "deprecated"]
lines += _table_or_empty(["ID", "種類", "タイトル"], deprecated_rows)

# source maps (原典の対応表): sections not yet linked to items stay visible here
_map_files = sorted((_src / "_plans").glob("*.source-map.yaml")) if (_src / "_plans").is_dir() else []
if _map_files:
    MAP_STATUS_JA = {"mapped": "対応済み", "out_of_scope": "対象外", "unconfirmed": "未確認", "pending": "未対応"}
    lines += ["## 原典の対応表", "",
              "（既存文書から起こした項目と、原典の節との対応です。未対応の節が残っている間は、その領域の導入は完了していません）", ""]
    for _mp in _map_files:
        lines += [f"### {_mp.name}", ""]
        try:
            _mdata = yaml.safe_load(_mp.read_text(encoding="utf-8"))
        except Exception:
            _mdata = None
        if not isinstance(_mdata, dict) or not isinstance(_mdata.get("entries"), list):
            lines += ["（対応表を読み込めない、または形式が不正）", ""]
            continue
        _mcounts: dict = {}
        _pending_secs = []
        _unconfirmed_secs = []
        _unverified_secs = []
        _diverged_secs = []
        for _e in _mdata["entries"]:
            if not isinstance(_e, dict):
                _e = {}
            _st = _e.get("status")
            _st = _st if isinstance(_st, str) else "（不明）"
            _mcounts[_st] = _mcounts.get(_st, 0) + 1
            if _st == "pending":
                _pending_secs.append(str(_e.get("section")))
            elif _st == "unconfirmed":
                _unconfirmed_secs.append(str(_e.get("section")))
            elif _st == "mapped" and not _e.get("verified_at"):
                _unverified_secs.append(str(_e.get("section")))
            if _st == "mapped" and _e.get("divergence"):
                _diverged_secs.append(f"{_e.get('section')}（{_e.get('decision') or 'DEC未記録'}）: {_e.get('divergence')}")
        _parts = [f"{MAP_STATUS_JA[s]} {_mcounts[s]}" for s in ("pending", "unconfirmed", "mapped", "out_of_scope") if _mcounts.get(s)]
        _parts += [f"{s} {_mcounts[s]}" for s in sorted(_mcounts, key=str) if s not in MAP_STATUS_JA]
        lines.append(f"- 節の数: {sum(_mcounts.values())}（{' / '.join(_parts)}）")
        if _pending_secs:
            lines.append("- 未対応の節:")
            lines += [f"  - {s}" for s in _pending_secs]
        if _unconfirmed_secs:
            lines.append("- 未確認の節:")
            lines += [f"  - {s}" for s in _unconfirmed_secs]
        if not _pending_secs and not _unconfirmed_secs:
            lines.append("- 未対応・未確認の節はない")
        if _unverified_secs:
            lines.append(f"- 突き合わせ未確認の節（mapped）: {len(_unverified_secs)}件")
            lines += [f"  - {s}" for s in _unverified_secs]
        if _diverged_secs:
            lines.append(f"- 原典と変えた節: {len(_diverged_secs)}件")
            lines += [f"  - {s}" for s in _diverged_secs]
        lines.append("")

lines += ["## 集計から除いたファイル", ""]
if skipped:
    lines += [f"- {s}" for s in skipped]
else:
    lines.append("（なし）")
lines.append("")

print("\n".join(lines))
