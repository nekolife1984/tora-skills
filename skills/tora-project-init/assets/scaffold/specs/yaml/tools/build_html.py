#!/usr/bin/env python3
"""Render a TORA specs/yaml tree as one static HTML file.

Usage:
  python3 build_html.py [specs_folder] [output.html]

Reads the YAML source of truth (items, project.yaml, registries
and image assets) and writes a single self-contained HTML file
for browsing: project overview, item cards grouped by type, a
menu with search and status filtering, project-common pages
(overview, the confirmation digest for pending approvals,
open questions and items changed after approval, the traceability matrix and the eight
registries), per-item pages with a
collapsed basic-information block, diagrams drawn as inline
SVG, and embedded images. No server and no external library
are needed to view the result. The default output is
<specs>/html/index.html. This is a viewing aid; the generated
Markdown remains the human-readable output of record.
"""
import base64
import datetime
import hashlib
import html as html_module
import json
import mimetypes
import pathlib
import re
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


SKIP_DIRS = {"_project", "_plans", "_schemas", "_templates", "tools"}
REGISTRIES = ("glossary", "params", "errors", "logs", "systems", "metrics", "calendars", "design")
IMAGE_SUFFIXES = (".svg", ".png", ".jpg", ".jpeg", ".gif", ".webp")

TEMPLATE = '''
<!DOCTYPE html>
<html lang="ja">
<head>
<meta charset="utf-8">
<meta name="viewport" content="width=device-width, initial-scale=1">
<title>__TITLE__</title>
<style>
  :root { --navy:#1b2a4a; --accent:#e8762d; --bg:#f6f7f9; --card:#fff; --text:#222; --muted:#667; --border:#dde1e8; --hover:#eef1f6; --active:#fdeee2; --panel:#fbfcfe; --badge:#e8edf5; --ok-bg:#e2f3e5; --ok:#1c6b34; --warn-bg:#fdf3d8; --warn:#8a6d1a; --ng-bg:#f3e2e2; --ng:#8a2a2a; --ink:#1b2a4a; --g0:#1b2a4a; --g0-bg:#e8ecf4; --g1:#2c5f8a; --g1-bg:#e6f0f8; --g2:#7a5c2e; --g2-bg:#f7efdd; --g3:#6b4a8a; --g3-bg:#f0e8f8; --g4:#8a4a2c; --g4-bg:#f8ece6; --g5:#1c6b34; --g5-bg:#e2f3e5; color-scheme:light; }
  @media (prefers-color-scheme:dark) { :root:not([data-theme="light"]) { --navy:#0f1830; --bg:#14181f; --card:#1d232e; --text:#e6e9ef; --muted:#9aa5b5; --border:#333d4d; --hover:#262e3c; --active:#3a2c1e; --panel:#1a2029; --badge:#2a3547; --ok-bg:#17351f; --ok:#7fd79a; --warn-bg:#3a3217; --warn:#e3c66b; --ng-bg:#3d1d1d; --ng:#ef9a9a; --ink:#c7d3ea; --g0:#c7d3ea; --g0-bg:#232c3f; --g1:#8fc0e8; --g1-bg:#1d2f42; --g2:#e3c66b; --g2-bg:#38301c; --g3:#c4a8e8; --g3-bg:#2f2642; --g4:#eba87f; --g4-bg:#3d2a1e; --g5:#7fd79a; --g5-bg:#17351f; color-scheme:dark; } }
  :root[data-theme="dark"] { --navy:#0f1830; --bg:#14181f; --card:#1d232e; --text:#e6e9ef; --muted:#9aa5b5; --border:#333d4d; --hover:#262e3c; --active:#3a2c1e; --panel:#1a2029; --badge:#2a3547; --ok-bg:#17351f; --ok:#7fd79a; --warn-bg:#3a3217; --warn:#e3c66b; --ng-bg:#3d1d1d; --ng:#ef9a9a; --ink:#c7d3ea; --g0:#c7d3ea; --g0-bg:#232c3f; --g1:#8fc0e8; --g1-bg:#1d2f42; --g2:#e3c66b; --g2-bg:#38301c; --g3:#c4a8e8; --g3-bg:#2f2642; --g4:#eba87f; --g4-bg:#3d2a1e; --g5:#7fd79a; --g5-bg:#17351f; color-scheme:dark; }
  * { box-sizing:border-box; }
  body { margin:0; font-family:"Hiragino Kaku Gothic ProN","Noto Sans JP",sans-serif; background:var(--bg); color:var(--text); }
  header { background:var(--navy); color:#fff; padding:14px 20px; display:flex; gap:16px; align-items:baseline; flex-wrap:wrap; }
  header h1 { font-size:19px; margin:0; cursor:pointer; }
  header .sub { color:#b9c4da; font-size:13px; }
  .layout { display:flex; align-items:flex-start; }
  nav { width:300px; flex:none; position:sticky; top:0; height:100vh; overflow-y:auto; background:var(--card); border-right:1px solid var(--border); padding:14px; }
  nav input, nav select { width:100%; padding:8px; margin-bottom:8px; border:1px solid var(--border); border-radius:6px; font-size:14px; }
  nav h3 { font-size:12px; color:var(--muted); margin:16px 0 6px; letter-spacing:.05em; }
  nav a { display:block; padding:5px 8px; border-radius:6px; color:var(--text); text-decoration:none; font-size:13.5px; line-height:1.45; }
  nav a:hover { background:var(--hover); }
  nav a.active { background:var(--active); }
  main { flex:1; min-width:0; padding:24px 28px 60px; max-width:920px; }
  .card { background:var(--card); border:1px solid var(--border); border-radius:10px; padding:22px 26px; }
  .badge { display:inline-block; padding:2px 10px; border-radius:999px; font-size:12px; font-weight:700; background:var(--badge); color:var(--ink); margin-right:6px; }
  .badge.approved { background:var(--ok-bg); color:var(--ok); }
  .badge.draft { background:var(--warn-bg); color:var(--warn); }
  .badge.deprecated { background:var(--ng-bg); color:var(--ng); }
  h2.title { font-size:24px; margin:10px 0 4px; }
  .meta { color:var(--muted); font-size:13px; margin-bottom:14px; }
  section { margin-top:22px; }
  section > h3 { font-size:15px; border-left:4px solid var(--accent); padding-left:9px; margin:0 0 10px; }
  p.body { white-space:pre-wrap; line-height:1.8; margin:0; }
  ul { margin:0; padding-left:22px; line-height:1.8; }
  table { border-collapse:collapse; width:100%; font-size:13.5px; }
  th, td { border:1px solid var(--border); padding:7px 10px; text-align:left; vertical-align:top; line-height:1.6; }
  th { background:var(--hover); white-space:nowrap; }
  .table-wrap { overflow-x:auto; }
  .links a { display:inline-block; margin:0 8px 8px 0; padding:6px 12px; border:1px solid var(--border); border-radius:8px; text-decoration:none; color:var(--ink); background:var(--panel); font-size:13.5px; }
  .links a:hover { border-color:var(--accent); }
  .rule-id { color:var(--accent); font-weight:700; margin-right:8px; font-size:12.5px; }
  .kv { display:grid; grid-template-columns:180px 1fr; gap:6px 14px; font-size:14px; line-height:1.7; }
  .kv dt { color:var(--muted); }
  .kv dd { margin:0; white-space:pre-wrap; }
  .diagram { overflow-x:auto; background:var(--panel); border:1px solid var(--border); border-radius:10px; padding:10px; }
  .diagram svg { display:block; margin:0 auto; width:100%; max-width:760px; height:auto; }
  img.figure { max-width:100%; height:auto; border:1px solid var(--border); border-radius:10px; background:#fff; }
  .figure-svg { border:1px solid var(--border); border-radius:10px; background:#fff; padding:8px; overflow-x:auto; }
  .figure-svg svg { display:block; margin:0 auto; width:100%; max-width:900px; height:auto; }
  .grid { display:grid; grid-template-columns:repeat(auto-fill,minmax(250px,1fr)); gap:14px; }
  .tile { background:var(--card); border:1px solid var(--border); border-radius:10px; padding:16px; text-decoration:none; color:var(--text); }
  .tile:hover { border-color:var(--accent); }
  .tile .t { font-weight:700; margin:5px 0; line-height:1.5; }
  .tile .s { color:var(--muted); font-size:13px; line-height:1.6; }
  #theme-toggle { margin-left:auto; background:transparent; color:#fff; border:1px solid #4a5a7d; border-radius:8px; padding:7px 14px; font-size:14px; cursor:pointer; }
  #menu-toggle { display:block; margin-left:8px; background:transparent; color:#fff; border:1px solid #4a5a7d; border-radius:8px; padding:7px 14px; font-size:14px; cursor:pointer; }
  nav.closed { display:none; }
  .layout:has(nav.closed) main { margin:0 auto; }
  @media (max-width:760px) {
    .layout{flex-direction:column}
    #menu-toggle{display:block}
    nav{display:none; width:100%; height:auto; position:static; border-right:none; border-bottom:1px solid var(--border)}
    nav.open{display:block}
    main{padding:16px; width:100%}
    .kv{grid-template-columns:1fr; gap:2px 0}
    .kv dt{margin-top:10px; font-weight:600}
    .kv dt:first-child{margin-top:0}
  }
  @media print {
    @page { size:A4; margin:15mm; }
    header, nav, #menu-toggle, #theme-toggle, .no-print { display:none !important; }
    body { background:#fff; }
    :root, :root[data-theme="dark"], :root:not([data-theme="light"]) { --bg:#fff; --card:#fff; --text:#222; --muted:#667; --border:#dde1e8; --hover:#eef1f6; --active:#fdeee2; --panel:#fff; --badge:#e8edf5; --ok-bg:#e2f3e5; --ok:#1c6b34; --warn-bg:#fdf3d8; --warn:#8a6d1a; --ng-bg:#f3e2e2; --ng:#8a2a2a; --ink:#1b2a4a; --g0:#1b2a4a; --g0-bg:#e8ecf4; --g1:#2c5f8a; --g1-bg:#e6f0f8; --g2:#7a5c2e; --g2-bg:#f7efdd; --g3:#6b4a8a; --g3-bg:#f0e8f8; --g4:#8a4a2c; --g4-bg:#f8ece6; --g5:#1c6b34; --g5-bg:#e2f3e5; color-scheme:light; }
    .layout { display:block; }
    main { max-width:none; padding:0; }
    .card { border:none; border-radius:0; padding:0; }
    h2.title, section > h3 { break-after:avoid; }
    .diagram, .figure-svg, img.figure { break-inside:avoid; }
    th { white-space:normal; }
    .table-wrap { overflow-x:visible; }
    thead { display:table-header-group; }
    tr { break-inside:avoid; }
    p.body, li { orphans:3; widows:3; }
    a { color:inherit; text-decoration:none; }
  }
</style>
</head>
<body>
<header><h1 id="home">__TITLE__</h1><span class="sub" id="subtitle"></span><button id="theme-toggle" type="button">テーマ切替</button><button id="menu-toggle" type="button">メニュー</button></header>
<div class="layout">
  <nav id="nav">
    <input id="q" type="search" placeholder="検索（ID・タイトル・本文）">
    <select id="status"><option value="">すべての状態</option></select>
    <div id="menu"></div>
  </nav>
  <main id="main"></main>
</div>
<script>
const DATA = __DATA__;
try { const savedTheme = localStorage.getItem("tora-theme"); if (savedTheme) document.documentElement.dataset.theme = savedTheme; } catch (e) {}
document.getElementById("theme-toggle").addEventListener("click", () => {
  const dark = document.documentElement.dataset.theme === "dark"
    || (!document.documentElement.dataset.theme && matchMedia("(prefers-color-scheme: dark)").matches);
  const next = dark ? "light" : "dark";
  document.documentElement.dataset.theme = next;
  try { localStorage.setItem("tora-theme", next); } catch (e) {}
});
let printOpened = [];
addEventListener("beforeprint", () => { printOpened = [...document.querySelectorAll("details:not([open])")]; printOpened.forEach(d => d.open = true); });
addEventListener("afterprint", () => { printOpened.forEach(d => d.open = false); printOpened = []; });
const items = DATA.items;
const byId = Object.fromEntries(items.map(i => [i.id, i]));
const TYPE_LABEL = {REQ:"要件",SPEC:"機能仕様",FLOW:"業務フロー",SCR:"画面仕様",IF:"インターフェース",DATA:"データ（論理）",PDATA:"データ（物理）",NFR:"非機能要件",PERM:"権限マトリクス",STATE:"状態遷移",JOB:"バッチ・ジョブ",DEP:"デプロイ・環境",OPS:"運用仕様",DES:"設計",DDES:"詳細設計",DEC:"決定記録",TEST:"テスト仕様",POL:"方針"};
const TYPE_ORDER = Object.keys(TYPE_LABEL);
const FIELD_LABEL = {description:"概要",rationale:"理由",summary:"要約",preconditions:"事前条件",postconditions:"事後条件",inputs:"入力",outputs:"出力",rules:"業務ルール",exceptions:"例外",examples:"具体例",acceptance_criteria:"受け入れ条件",steps:"手順",invariants:"不変条件",states:"状態",transitions:"遷移",roles:"ロール",matrix:"マトリクス",fields:"フィールド",components:"コンポーネント",open_questions:"未決事項",pending_confirmations:"実環境確認待ち",constraints:"制約",background:"背景",decision:"決定",alternatives:"検討した代替案",consequences:"影響",policy:"方針",target:"目標",measurement:"測定方法",trigger:"契機",schedule:"スケジュール",participants:"参加システム",request:"リクエスト",response:"レスポンス",layout:"レイアウト",elements:"画面要素",actions:"操作",classes:"クラス",functions:"関数",tables:"テーブル",columns:"カラム",error_codes:"エラーコード",log_events:"ログイベント",metric_events:"計測イベント",uses_params:"参照パラメータ",priority:"優先度",category:"分類",source:"出典",verification_method:"検証方法",initial_state:"初期状態",entity:"対象エンティティ",domain:"ドメイン",component:"コンポーネント区分",version:"版",owner:"担当",created:"作成日",updated:"更新日",approved_by:"承認者",approved_at:"承認日",approved_hash:"承認時ハッシュ",tags:"タグ",suspect:"要再確認の印（suspect）",content_type:"コンテンツタイプ",name:"名前",type:"型",required:"必須",status:"状態",body:"本文",system:"システム",role:"役割",kind:"種別",protocol:"プロトコル",method:"メソッド",path:"パス",auth:"認証",completion:"完了条件",delivery:"配送",lifecycle:"ライフサイクル",sequence:"順序",duplicates:"重複",resend:"再送",contract_version:"契約バージョン",valid_from:"有効開始",valid_to:"有効終了",column:"カラム",physical_type:"物理型",length:"長さ",primary_key:"主キー",unique:"一意",table:"テーブル名",engine:"エンジン",table_version:"テーブル版",indexes:"インデックス",retention:"保持期間"};
const RULE_GROUP = {"ubiquitous":"常時適用","event-driven":"イベント駆動","state-driven":"状態駆動","optional":"任意機能","unwanted":"異常対応","plain":"その他"};
const HIDDEN = new Set(["id","type","title","status","links","link_types","level","layer","_approval_changed"]);
const META = new Set(["domain","component","version","owner","created","updated","approved_by","approved_at","approved_hash","tags","verification_method","priority","category","source"]);
const esc = s => String(s ?? "").replace(/[&<>"']/g, c => ({"&":"&amp;","<":"&lt;",">":"&gt;",'"':"&quot;","'":"&#39;"}[c]));
const itemTitle = item => String(item?.title ?? "").trim();
const itemName = (item, id = item?.id) => {
  const title = itemTitle(item);
  return title ? `${title}（${id}）` : id;
};
const itemLink = item => `<a href="#${esc(item.id)}">${esc(itemName(item))}</a>`;
const shorten = (text, limit) => text.length > limit ? text.slice(0, limit - 1) + "…" : text;
const prefix = id => id.split("-")[0];
const label = k => FIELD_LABEL[k] || k;

function valueHtml(v) {
  if (v === null || v === undefined || v === "") return "";
  if (typeof v === "boolean") return v ? "はい" : "いいえ";
  if (typeof v !== "object") return esc(v);
  if (Array.isArray(v)) {
    if (!v.length) return "";
    if (v.every(x => x === null || typeof x !== "object"))
      return "<ul>" + v.map(x => `<li>${esc(x)}</li>`).join("") + "</ul>";
    if (v.every(x => x && typeof x === "object" && !Array.isArray(x))) {
      const cols = [...new Set(v.flatMap(x => Object.keys(x)))];
      return '<div class="table-wrap"><table><thead><tr>' + cols.map(c => `<th>${esc(label(c))}</th>`).join("") + "</tr></thead><tbody>" +
        v.map(x => "<tr>" + cols.map(c => `<td>${valueHtml(x[c])}</td>`).join("") + "</tr>").join("") + "</tbody></table></div>";
    }
    return v.map(x => `<div>${valueHtml(x)}</div>`).join("");
  }
  const rows = Object.entries(v).filter(([,x]) => x !== null && x !== "" && !(Array.isArray(x) && !x.length));
  if (!rows.length) return "";
  return '<dl class="kv">' + rows.map(([k,x]) => `<dt>${esc(label(k))}</dt><dd>${valueHtml(x)}</dd>`).join("") + "</dl>";
}

function rulesHtml(rules) {
  if (!rules || typeof rules !== "object") return valueHtml(rules);
  return Object.entries(rules).map(([group, list]) => {
    if (!Array.isArray(list) || !list.length) return "";
    const lis = list.map(r => typeof r === "object"
      ? `<li><span class="rule-id">${esc(r.id || "")}</span>${esc(r.text || "")}</li>`
      : `<li>${esc(r)}</li>`).join("");
    return `<h4>${esc(RULE_GROUP[group] || group)}</h4><ul>${lis}</ul>`;
  }).join("");
}

function graphItem(item, id = item?.id) {
  const title = itemTitle(item);
  return {name: itemName(item, id), lines: title ? [shorten(title, 11), `（${id}）`] : [id]};
}

function graphSvg(nodes, edges) {
  // Nodes are strings or item labels. Edge endpoints are node indexes.
  const n = nodes.length;
  if (!n) return "";
  const W = Math.max(360, n * 190), H = n <= 3 ? 190 : 340;
  const cx = W / 2, cy = H / 2;
  const pos = nodes.map((_, i) => {
    if (n === 1) return [cx, cy];
    if (n <= 3) return [W * (i + 0.5) / n, cy];
    const a = -Math.PI / 2 + i * 2 * Math.PI / n;
    return [cx + Math.cos(a) * (W / 2 - 105), cy + Math.sin(a) * (H / 2 - 55)];
  });
  const bw = 150, bh = 46;
  let defs = `<defs><marker id="arr" viewBox="0 0 10 10" refX="9" refY="5" markerWidth="7" markerHeight="7" orient="auto-start-reverse"><path d="M0,0 L10,5 L0,10 z" fill="#e8762d"/></marker></defs>`;
  let lines = "", labels = "";
  edges.forEach((e, idx) => {
    const [x1, y1] = pos[e.from], [x2, y2] = pos[e.to];
    if (e.from === e.to) {
      lines += `<path d="M ${x1 - 30} ${y1 - bh / 2} C ${x1 - 55} ${y1 - 85}, ${x1 + 55} ${y1 - 85}, ${x1 + 30} ${y1 - bh / 2}" fill="none" stroke="#e8762d" stroke-width="1.8" marker-end="url(#arr)"/>`;
      if (e.label) labels += `<text x="${x1}" y="${y1 - 78}" text-anchor="middle" font-size="11.5" fill="var(--muted)">${esc(e.label)}</text>`;
      return;
    }
    const dx = x2 - x1, dy = y2 - y1, len = Math.hypot(dx, dy) || 1;
    const ux = dx / len, uy = dy / len;
    const bend = (idx % 2 === 0 ? 1 : -1) * Math.min(38, len * 0.16);
    const mx = (x1 + x2) / 2 - uy * bend, my = (y1 + y2) / 2 + ux * bend;
    const sx = x1 + ux * (bw / 2 * Math.abs(ux) + bh / 2 * Math.abs(uy)) * 0.9;
    const sy = y1 + uy * (bw / 2 * Math.abs(ux) + bh / 2 * Math.abs(uy)) * 0.9;
    const tx = x2 - ux * (bw / 2 * Math.abs(ux) + bh / 2 * Math.abs(uy)) * 0.95;
    const ty = y2 - uy * (bw / 2 * Math.abs(ux) + bh / 2 * Math.abs(uy)) * 0.95;
    lines += `<path d="M ${sx} ${sy} Q ${mx} ${my} ${tx} ${ty}" fill="none" stroke="#e8762d" stroke-width="1.8" marker-end="url(#arr)"/>`;
    if (e.label) labels += `<text x="${mx}" y="${my - 5}" text-anchor="middle" font-size="11.5" fill="var(--muted)">${esc(e.label)}</text>`;
  });
  const boxes = nodes.map((label, i) => {
    const [x, y] = pos[i];
    const name = label?.name ?? String(label);
    const lines2 = label?.lines ?? (name.length > 13 ? [name.slice(0, 13), name.slice(13, 26)] : [name]);
    const text = lines2.map((t, j) =>
      `<text x="${x}" y="${y + (j - (lines2.length - 1) / 2) * 16 + 5}" text-anchor="middle" font-size="13" font-weight="700" fill="var(--ink)">${esc(t)}</text>`).join("");
    return `<g><title>${esc(name)}</title><rect x="${x - bw / 2}" y="${y - bh / 2}" width="${bw}" height="${bh}" rx="10" fill="var(--card)" stroke="var(--ink)" stroke-width="1.6"/>${text}</g>`;
  }).join("");
  return `<div class="diagram"><svg viewBox="0 0 ${W} ${H}" width="${W}" role="img">${defs}${lines}${boxes}${labels}</svg></div>`;
}

function flowSvg(stages) {
  const W = 560, rowH = 86, H = stages.length * rowH + 16;
  let out = `<defs><marker id="arrf" viewBox="0 0 10 10" refX="9" refY="5" markerWidth="7" markerHeight="7" orient="auto"><path d="M0,0 L10,5 L0,10 z" fill="#e8762d"/></marker></defs>`;
  stages.forEach((s, i) => {
    const y = 10 + i * rowH;
    out += `<rect x="${W / 2 - 210}" y="${y}" width="420" height="58" rx="10" fill="var(--card)" stroke="var(--ink)" stroke-width="1.6"/>`;
    out += `<text x="${W / 2}" y="${y + 25}" text-anchor="middle" font-size="13.5" font-weight="700" fill="var(--ink)">${esc(s.name || "")}</text>`;
    if (s.actor) out += `<text x="${W / 2}" y="${y + 46}" text-anchor="middle" font-size="11.5" fill="var(--muted)">担当: ${esc(s.actor)}</text>`;
    if (i < stages.length - 1) {
      out += `<line x1="${W / 2}" y1="${y + 58}" x2="${W / 2}" y2="${y + rowH - 4}" stroke="#e8762d" stroke-width="1.8" marker-end="url(#arrf)"/>`;
      if (s.handoff) out += `<text x="${W / 2 + 10}" y="${y + 76}" font-size="11.5" fill="var(--muted)">${esc(s.handoff)}</text>`;
    }
    (s.branches || []).forEach(b => {
      out += `<text x="${W / 2 + 222}" y="${y + 34}" font-size="11.5" fill="var(--warn)">分岐: ${esc(b.condition || "")} → ${esc(b.to || "")}</text>`;
    });
  });
  return `<div class="diagram"><svg viewBox="0 0 ${W} ${H}" width="${W}" role="img">${out}</svg></div>`;
}

function diagramFor(item) {
  const t = prefix(item.id);
  if (t === "STATE" && Array.isArray(item.states) && item.states.length) {
    const idx = Object.fromEntries(item.states.map((s, i) => [s, i]));
    const edges = (item.transitions || []).filter(tr => tr.from in idx && tr.to in idx)
      .map(tr => ({from: idx[tr.from], to: idx[tr.to], label: tr.trigger || ""}));
    return graphSvg(item.states.map(s => s === item.initial_state ? s + "（初期）" : s), edges);
  }
  if (t === "SCR" && Array.isArray(item.transitions) && item.transitions.length) {
    const nodes = [item.title, ...new Set(item.transitions.map(tr => tr.to))];
    const edges = item.transitions.map(tr => ({from: 0, to: nodes.indexOf(tr.to), label: tr.on || ""}));
    nodes[0] = graphItem(item);
    return graphSvg(nodes, edges);
  }
  if (t === "FLOW" && Array.isArray(item.stages) && item.stages.length) return flowSvg(item.stages);
  if ((t === "DES" || t === "DDES") && Array.isArray(item.components) && item.components.length) {
    const names = item.components.map(c => c.name);
    const edges = item.components.flatMap((c, i) => (c.depends_on || [])
      .filter(d => names.includes(d)).map(d => ({from: i, to: names.indexOf(d), label: "依存"})));
    return graphSvg(names, edges);
  }
  if (t === "IF" && Array.isArray(item.participants) && item.participants.length >= 2) {
    const names = item.participants.map(p => p.system + (p.role ? `（${p.role}）` : ""));
    return graphSvg(names, [{from: 0, to: 1, label: itemName(item)}]);
  }
  if (t === "JOB" && Array.isArray(item.job_dependencies) && item.job_dependencies.length) {
    const nodes = [...item.job_dependencies.map(d => graphItem(byId[d.job_ref], d.job_ref)), graphItem(item)];
    const edges = item.job_dependencies.map((d, i) => ({from: i, to: nodes.length - 1, label: d.wait_for || "完了後"}));
    return graphSvg(nodes, edges);
  }
  if ((t === "DATA" || t === "PDATA") && Array.isArray(item.fields)) {
    const refs = item.fields.filter(f => f.ref && byId[f.ref]);
    if (refs.length) {
      const nodes = [graphItem(item), ...refs.map(f => graphItem(byId[f.ref]))];
      return graphSvg(nodes, refs.map((f, i) => ({from: 0, to: i + 1, label: f.name || ""})));
    }
  }
  return "";
}

function imageHtml(path) {
  const asset = DATA.assets && (DATA.assets[path] || DATA.assets["_project/" + path]);
  if (!asset) return "";
  if (asset.trimStart().startsWith("<")) return `<div class="figure-svg">${asset}</div>`;
  return `<img class="figure" src="${asset}" alt="${esc(path)}">`;
}

function linkChips(ids) {
  return (ids || []).filter(id => byId[id]).map(id => itemLink(byId[id])).join("");
}

function itemPage(item) {
  let h = `<div class="card">
    <span class="badge">${esc(item.id)}</span><span class="badge">${esc(TYPE_LABEL[prefix(item.id)] || item.type || "")}</span><span class="badge ${esc(item.status || "")}">${esc(item.status || "")}</span>
    <h2 class="title">${esc(item.title || "")}</h2>`;
  const metaRows = Object.keys(item).filter(k => META.has(k) && item[k] !== null && item[k] !== "" && !(Array.isArray(item[k]) && !item[k].length));
  if (metaRows.length) {
    h += `<section><details><summary style="cursor:pointer;font-size:15px;font-weight:700;border-left:4px solid var(--accent);padding-left:9px">基本情報</summary><dl class="kv" style="margin-top:12px">` +
      metaRows.map(k => `<dt>${esc(label(k))}</dt><dd>${valueHtml(item[k])}</dd>`).join("") + `</dl></details></section>`;
  }
  const diagram = diagramFor(item);
  if (diagram) h += `<section><h3>図</h3>${diagram}</section>`;
  const order = ["description","summary","rationale","background","decision","policy","target"];
  const keys = [...order.filter(k => k in item), ...Object.keys(item).filter(k => !order.includes(k))];
  for (const k of keys) {
    if (HIDDEN.has(k) || META.has(k)) continue;
    if (k === "summary" && item.description) continue;
    const v = item[k];
    if (v === null || v === "" || (Array.isArray(v) && !v.length)) continue;
    const body = k === "rules" ? rulesHtml(v)
      : k === "layout" && v && v.file ? imageHtml(v.file) + valueHtml(v)
      : (typeof v === "string" ? `<p class="body">${esc(v)}</p>` : valueHtml(v));
    if (body) h += `<section><h3>${esc(label(k))}</h3>${body}</section>`;
  }
  const up = linkChips(item.links?.upstream), down = linkChips(item.links?.downstream);
  if (up || down) {
    h += `<section><h3>関係</h3>`;
    if (up) h += `<p>上位</p><div class="links">${up}</div>`;
    if (down) h += `<p>下位</p><div class="links">${down}</div>`;
    h += `</section>`;
  }
  return h + "</div>";
}

function homePage() {
  const p = DATA.project.project || {};
  let h = `<div class="card"><h2 class="title">${esc(p.title || "")}</h2>`;
  if (p.overview_image) h += `<section>${imageHtml(p.overview_image)}</section>`;
  for (const k of ["description","background","purpose","scope","out_of_scope"]) {
    if (p[k]) h += `<section><h3>${esc({description:"説明",background:"背景",purpose:"目的",scope:"対象範囲",out_of_scope:"対象外"}[k])}</h3><p class="body">${esc(p[k])}</p></section>`;
  }
  h += `</div>`;
  const groups = {};
  for (const i of items) (groups[prefix(i.id)] ||= []).push(i);
  for (const t of TYPE_ORDER) {
    if (!groups[t]) continue;
    const list = groups[t].slice().sort((a, b) => a.id.localeCompare(b.id));
    h += `<section><h3 style="border-left:4px solid var(--accent);padding-left:9px">${esc(TYPE_LABEL[t])}（${list.length}件）</h3><div class="grid">`;
    h += list.map(i => `<a class="tile" href="#${esc(i.id)}"><span class="badge ${esc(i.status || "")}">${esc(i.status || "")}</span><div class="t">${esc(itemName(i))}</div><div class="s">${esc(i.summary || i.description || "")}</div></a>`).join("");
    h += `</div></section>`;
  }
  return h;
}

const REGISTRY_LABEL = {glossary:"用語集",params:"共通パラメータ",errors:"エラー一覧",logs:"ログイベント",systems:"システム一覧",metrics:"計測イベント",calendars:"カレンダー",design:"デザイントークン"};

function digestData() {
  const pending = items.filter(i => ["draft", "review"].includes(i.status))
    .sort((a, b) => a.id.localeCompare(b.id));
  const questioned = items.filter(i => i.status !== "deprecated"
    && Array.isArray(i.open_questions) && i.open_questions.length)
    .sort((a, b) => a.id.localeCompare(b.id));
  const qCount = questioned.reduce((n, i) => n + i.open_questions.length, 0);
  // _approval_changed is computed at build time in collect(): the
  // approved item's meaning no longer matches its approved_hash.
  const changed = items.filter(i => i._approval_changed)
    .sort((a, b) => a.id.localeCompare(b.id));
  return {pending, questioned, qCount, changed};
}

function commonMenu() {
  const regs = Object.keys(REGISTRY_LABEL).filter(n => DATA.registries[n]);
  const d = digestData();
  return `<a href="#" data-id="" style="font-weight:700">トップ（項目一覧）</a>` +
    `<h3>プロジェクト共通</h3>` +
    `<a href="#_project" data-id="_project">プロジェクト概要</a>` +
    `<a href="#_digest" data-id="_digest">確認ダイジェスト（承認待ち${d.pending.length}・未決${d.qCount}${d.changed.length ? `・承認後変更${d.changed.length}` : ""}）</a>` +
    `<a href="#_matrix" data-id="_matrix">トレーサビリティ</a>` +
    regs.map(n => `<a href="#_registry/${n}" data-id="_registry/${n}">${esc(REGISTRY_LABEL[n])}</a>`).join("");
}

function downstreamClosure(item) {
  const seen = new Set(), stack = [...(item.links?.downstream || [])];
  while (stack.length) {
    const id = stack.pop();
    if (seen.has(id) || !byId[id]) continue;
    seen.add(id);
    stack.push(...(byId[id].links?.downstream || []));
  }
  return [...seen].map(id => byId[id]);
}

function matrixPage() {
  const reqs = items.filter(i => prefix(i.id) === "REQ" && i.status !== "deprecated").sort((a, b) => a.id.localeCompare(b.id));
  const cell = list => list.length
    ? list.map(itemLink).join("<br>")
    : "—";
  let gaps = 0;
  const rows = reqs.map(r => {
    const down = downstreamClosure(r);
    const specs = down.filter(i => ["SPEC", "SCR", "FLOW"].includes(prefix(i.id)) && i.status !== "deprecated").sort((a, b) => a.id.localeCompare(b.id));
    // Only tests directly under a specification count as verifying
    // the requirement; tests reached through design or jobs verify
    // those instead, and counting them would hide coverage gaps.
    const testIds = new Set([r, ...specs].flatMap(sp => (sp.links?.downstream || [])
      .filter(id => byId[id] && prefix(id) === "TEST" && byId[id].status !== "deprecated")));
    const tests = [...testIds].map(id => byId[id]).sort((a, b) => a.id.localeCompare(b.id));
    const others = down.filter(i => !["SPEC", "SCR", "FLOW", "TEST"].includes(prefix(i.id)))
      .sort((a, b) => a.id.localeCompare(b.id));
    const counts = {};
    for (const i of others) counts[prefix(i.id)] = (counts[prefix(i.id)] || 0) + 1;
    const SHORT_LABEL = {IF:"IF",DATA:"データ論理",PDATA:"データ物理",NFR:"非機能",PERM:"権限",STATE:"状態",JOB:"ジョブ",DEP:"デプロイ",OPS:"運用",DES:"設計",DDES:"詳細設計",DEC:"決定",POL:"方針"};
    const summary = TYPE_ORDER.filter(t => counts[t]).map(t => `${SHORT_LABEL[t] || TYPE_LABEL[t]}${counts[t]}`).join("・");
    const othersCell = others.length
      ? `<details><summary style="cursor:pointer">${esc(summary)}</summary><div style="margin-top:6px">${cell(others)}</div></details>`
      : "—";
    const state = tests.length ? ["ok", "TESTあり"] : down.length ? ["warn", "TESTなし"] : ["ng", "下流なし"];
    const isGap = r.status === "approved" && !tests.length;
    if (isGap) gaps++;
    return `<tr data-gap="${isGap ? "1" : ""}"><td>${itemLink(r)}</td>`
      + `<td><span class="badge ${esc(r.status || "")}">${esc(r.status || "")}</span></td>`
      + `<td>${cell(specs)}</td><td>${cell(tests)}</td><td>${othersCell}</td>`
      + `<td><span class="badge" style="background:var(--${state[0]}-bg);color:var(--${state[0]})">${state[1]}</span></td></tr>`;
  }).join("");
  if (!reqs.length) return `<div class="card"><span class="badge">プロジェクト共通</span><h2 class="title">トレーサビリティ</h2><p class="body">要件がまだありません。</p></div>`;
  return `<div class="card"><span class="badge">プロジェクト共通</span><h2 class="title">トレーサビリティ</h2>`
    + graphSection(reqs)
    + `<h3>対応表</h3>`
    + `<p class="body">要件ごとに、仕様（機能仕様・画面仕様・業務フロー）と、その直接の下流にあるテスト仕様を示します。その他の下流は件数で示し、押すとIDが見えます。TESTが無い承認済み要件は ${gaps}件です。</p>`
    + `<p class="no-print" style="margin:12px 0"><label><input type="checkbox" id="gap-only"> TESTが無い承認済み要件だけ表示</label></p>`
    + `<div style="overflow-x:auto"><table><thead><tr><th>要件</th><th>状態</th><th>仕様</th><th>テスト仕様</th><th>その他の下流</th><th>判定</th></tr></thead><tbody>${rows}</tbody></table></div></div>`;
}

// Confirmation digest (#547): the entry point for approval and
// confirmation moments, assembled mechanically from the source
// of truth. Nothing here is written by an AI at build time; the
// three-line summary is composed from pending requirements'
// summary fields and the pending/open-question counts.
function digestPage() {
  const {pending, questioned, qCount, changed} = digestData();
  const head = `<div class="card"><span class="badge">プロジェクト共通</span>`
    + `<span class="badge draft">承認待ち ${pending.length}件</span>`
    + `<span class="badge draft">未決事項 ${qCount}件</span>`
    + (changed.length ? `<span class="badge draft">承認後に変わった項目 ${changed.length}件</span>` : "")
    + `<h2 class="title">確認ダイジェスト</h2>`;
  if (!pending.length && !qCount && !changed.length)
    return head + `<p class="body">承認待ちの項目も未決事項も、承認後に変わった項目もありません。確認が必要なものは今のところありません。</p></div>`;
  // まずここだけ: pending requirement summaries plus counts.
  const reqs = pending.filter(i => prefix(i.id) === "REQ");
  const lines = reqs.slice(0, 3).map(r => r.summary || itemName(r));
  if (reqs.length > 3) lines.push(`ほか承認待ちの要件が${reqs.length - 3}件あります。`);
  if (!reqs.length && pending.length) {
    const counts = {};
    for (const i of pending) counts[prefix(i.id)] = (counts[prefix(i.id)] || 0) + 1;
    const breakdown = TYPE_ORDER.filter(t => counts[t])
      .map(t => `${TYPE_LABEL[t]}${counts[t]}件`).join("・");
    lines.push(`承認待ちの項目は${pending.length}件です（${breakdown}）。`);
  }
  if (!pending.length) lines.push("承認待ちの項目はありません。");
  lines.push(qCount ? `決まっていないのは未決事項${qCount}件です。` : "未決事項はありません。");
  if (changed.length) lines.push(`承認後に意味が変わった項目が${changed.length}件あります。再承認が必要です。`);
  let h = head + `<section><h3>まずここだけ</h3><p class="body">${lines.map(esc).join("<br>")}</p></section>`;
  // 決まったこと: what the pending items propose.
  h += `<section><h3>決まったこと</h3>`;
  h += pending.length
    ? "<ul>" + pending.map(i => `<li>${itemLink(i)}${i.summary && i.summary !== i.title ? ` — ${esc(i.summary)}` : ""}</li>`).join("") + "</ul>"
    : `<p class="body">承認待ちの項目はありません。</p>`;
  h += `</section>`;
  // おまかせで決めたこと: no field records delegation, so show
  // decision records linked to pending items, and say so plainly
  // when there are none.
  const pendingIds = new Set(pending.map(i => i.id));
  const decIds = new Set();
  for (const i of pending)
    for (const id of [...(i.links?.upstream || []), ...(i.links?.downstream || [])])
      if (byId[id] && prefix(id) === "DEC") decIds.add(id);
  for (const i of items)
    if (prefix(i.id) === "DEC" && [...(i.links?.upstream || []), ...(i.links?.downstream || [])].some(id => pendingIds.has(id)))
      decIds.add(i.id);
  const decs = [...decIds].map(id => byId[id]).sort((a, b) => a.id.localeCompare(b.id));
  h += `<section><h3>おまかせで決めたこと</h3>`;
  h += decs.length
    ? "<ul>" + decs.map(d => `<li>${itemLink(d)}${d.decision ? `：${esc(d.decision)}` : ""}</li>`).join("") + "</ul>"
    : `<p class="body">承認待ち項目に紐づく決定記録（DEC）はありません。ヒアリングで「おまかせ」とした点は、正本には記録されないため、承認依頼の報告側で示されます。</p>`;
  h += `</section>`;
  // 未決事項: open questions as recorded, proposals included.
  h += `<section><h3>⚠ 未決事項（${qCount}件）</h3>`;
  h += qCount
    ? questioned.map(i => `<p style="margin:10px 0 4px">${itemLink(i)}</p><ul>`
        + i.open_questions.map(q => `<li>${esc(q)}</li>`).join("") + "</ul>").join("")
    : `<p class="body">未決事項はありません。</p>`;
  h += `</section>`;
  // 承認後に変わった項目: approved items whose meaning no longer
  // matches the approved_hash recorded at approval (#560).
  h += `<section><h3>⚠ 承認後に変わった項目（${changed.length}件）</h3>`;
  h += changed.length
    ? `<p class="body">承認時に記録したハッシュ（approved_hash）と現在の内容が食い違う項目です。再承認して記録し直すか、変更を戻してください。</p><ul>`
        + changed.map(i => `<li>${itemLink(i)}</li>`).join("") + "</ul>"
    : `<p class="body">承認後に変わった項目はありません。</p>`;
  h += `</section>`;
  // 承認対象と影響範囲: downstream, suspect flags and coverage
  // gaps, all judged from links and fields in the source.
  if (pending.length) {
    const rows = pending.map(i => {
      const down = (i.links?.downstream || []).filter(id => byId[id]);
      const notes = [];
      if (Array.isArray(i.suspect) && i.suspect.length)
        notes.push("要再確認の印（suspect）が付いています");
      if (Array.isArray(i.open_questions) && i.open_questions.length)
        notes.push("未決事項が残っているため承認対象から外れます");
      if (prefix(i.id) === "REQ") {
        const specs = downstreamClosure(i)
          .filter(x => ["SPEC", "SCR", "FLOW"].includes(prefix(x.id)) && x.status !== "deprecated");
        const hasTest = [i, ...specs].some(sp => (sp.links?.downstream || [])
          .some(id => byId[id] && prefix(id) === "TEST" && byId[id].status !== "deprecated"));
        if (!hasTest) notes.push("仕様直下のテスト仕様がありません（カバーの欠け）");
      } else if (["SPEC", "SCR", "FLOW"].includes(prefix(i.id))) {
        const hasTest = down.some(id => prefix(id) === "TEST" && byId[id].status !== "deprecated");
        if (!hasTest) notes.push("テスト仕様が直接つながっていません（カバーの欠け）");
      }
      return `<tr><td>${itemLink(i)}</td>`
        + `<td><span class="badge ${esc(i.status || "")}">${esc(i.status || "")}</span></td>`
        + `<td>${down.length ? down.map(id => itemLink(byId[id])).join("<br>") : "なし"}</td>`
        + `<td>${notes.length ? notes.map(esc).join("<br>") : "—"}</td></tr>`;
    }).join("");
    h += `<section><h3>承認対象と影響範囲</h3>`
      + `<div style="overflow-x:auto"><table><thead><tr><th>項目</th><th>状態</th><th>下流</th><th>確認ポイント</th></tr></thead><tbody>${rows}</tbody></table></div>`
      + `<p class="body" style="margin-top:10px">検証エラー・警告の件数は、検証（tora-validate）と生成ゲートの結果で確認してください。このページは正本の状態から機械的に組み立てています。</p></section>`;
  }
  h += `<section><h3>承認するとどうなるか</h3><ul>`
    + `<li>承認した項目の状態が承認済みになり、承認者と承認日が記録され、再生成されます</li>`
    + `<li>承認時の内容のハッシュ（approved_hash）も記録され、承認後に意味が変わるとこのページと点検・検証で分かります</li>`
    + `<li>承認済みの項目は実装（tora-implement）の対象になります</li>`
    + `<li>未決事項が残る項目は承認の対象から外れ、決まるまで下書きのままです</li>`
    + `</ul></section>`;
  return h + "</div>";
}

function projectPage() {
  const p = DATA.project;
  let h = `<div class="card"><span class="badge">プロジェクト共通</span><h2 class="title">プロジェクト概要</h2>`;
  for (const [k, v] of Object.entries(p)) {
    if (v === null || v === "" || (Array.isArray(v) && !v.length)) continue;
    const title = {project:"プロジェクト",domains:"ドメイン",id_rules:"ID規則",components:"コンポーネント",profile:"プロファイル",statuses:"状態の語彙",applicability:"適用方針"}[k] || k;
    h += `<section><h3>${esc(title)}</h3>${typeof v === "string" ? `<p class="body">${esc(v)}</p>` : valueHtml(v)}</section>`;
  }
  return h + "</div>";
}

function registryPage(name) {
  const data = DATA.registries[name] || {};
  let h = `<div class="card"><span class="badge">プロジェクト共通</span><h2 class="title">${esc(REGISTRY_LABEL[name] || name)}</h2>`;
  for (const [k, v] of Object.entries(data)) {
    if (v === null || v === "" || (Array.isArray(v) && !v.length)) continue;
    h += `<section><h3>${esc(label(k))}</h3>${valueHtml(v)}</section>`;
  }
  return h + "</div>";
}

function renderMenu() {
  const q = document.getElementById("q").value.trim().toLowerCase();
  const st = document.getElementById("status").value;
  const hit = items.filter(i =>
    (!st || i.status === st) &&
    (!q || JSON.stringify(i).toLowerCase().includes(q)));
  const groups = {};
  for (const i of hit) (groups[prefix(i.id)] ||= []).push(i);
  document.getElementById("menu").innerHTML = commonMenu() + (TYPE_ORDER.filter(t => groups[t]).map(t =>
    `<h3>${esc(TYPE_LABEL[t])}（${groups[t].length}）</h3>` +
    groups[t].map(i => `<a href="#${esc(i.id)}" data-id="${esc(i.id)}">${esc(itemName(i))}</a>`).join("")
  ).join("") || "<p>該当なし</p>");
  markActive();
}

const GRAPH_LAYERS = [["REQ"], ["SPEC", "SCR", "FLOW", "NFR"],
  ["IF", "DATA", "PDATA", "PERM", "STATE", "JOB"], ["DES", "DDES"],
  ["DEP", "OPS", "DEC", "POL"], ["TEST"]];

function graphSection(reqs) {
  const options = `<option value="">すべての要件</option>` +
    reqs.map(r => `<option value="${esc(r.id)}">${esc(itemName(r))}</option>`).join("");
  const legend = [["要件", 0], ["仕様まわり", 1], ["IF・データ・権限など", 2],
    ["設計", 3], ["デプロイ・運用など", 4], ["テスト", 5]]
    .map(([label, g]) => `<span style="color:var(--g${g});font-weight:700">■ ${label}</span>`)
    .join("　");
  return `<h3>繋がり図</h3>`
    + `<p class="body">${legend}</p>`
    + `<p class="body">すべての要件とその下流を図にします。要件を選ぶと、その下流だけに絞れます。項目をタップすると、直系の先祖（上流）と子孫（下流）だけが強調されます。もう一度タップで解除します。</p>`
    + `<p class="no-print" style="margin:12px 0"><select id="graph-req" style="font-size:15px;padding:8px 12px;border-radius:8px;border:1px solid var(--border);background:var(--card);color:var(--ink)">${options}</select></p>`
    + `<div id="graph" style="overflow-x:auto"></div>`;
}

function drawGraph(rootId) {
  const layerOf = {};
  GRAPH_LAYERS.forEach((ts, i) => ts.forEach(t => layerOf[t] = i));
  const roots = rootId ? [rootId]
    : items.filter(i => prefix(i.id) === "REQ" && i.status !== "deprecated").map(i => i.id);
  const seen = new Set(roots), stack = [...roots];
  while (stack.length) {
    const cur = stack.pop();
    for (const dn of byId[cur]?.links?.downstream || [])
      if (byId[dn] && byId[dn].status !== "deprecated" && !seen.has(dn)) { seen.add(dn); stack.push(dn); }
  }
  const cols = {};
  [...seen].sort().forEach(id => {
    const l = layerOf[prefix(id)] ?? 3;
    (cols[l] = cols[l] || []).push(id);
  });
  const BW = 170, BH = 44, GX = 60, GY = 18;
  const layers = Object.keys(cols).map(Number).sort((a, b) => a - b);
  const pos = {};
  layers.forEach((l, li) => cols[l].forEach((id, j) => pos[id] = [20 + li * (BW + GX), 20 + j * (BH + GY)]));
  const W = layers.length * (BW + GX) + 40;
  const H = Math.max(...layers.map(l => cols[l].length)) * (BH + GY) + 40;
  let svg = `<svg viewBox="0 0 ${W} ${H}" style="width:100%;height:auto;min-width:${Math.min(W, 900)}px">`;
  svg += '<defs><marker id="graph-arr" viewBox="0 0 10 10" refX="9" refY="5" markerWidth="6" markerHeight="6" orient="auto-start-reverse"><path d="M0,0 L10,5 L0,10 z" fill="var(--accent)"/></marker></defs>';
  for (const id of seen) for (const dn of byId[id].links?.downstream || []) if (seen.has(dn)) {
    const [x1, y1] = pos[id], [x2, y2] = pos[dn];
    svg += `<path data-edge="${esc(id)}>${esc(dn)}" d="M ${x1 + BW} ${y1 + BH / 2} C ${x1 + BW + 30} ${y1 + BH / 2}, ${x2 - 30} ${y2 + BH / 2}, ${x2} ${y2 + BH / 2}" fill="none" stroke="var(--border)" stroke-width="1.2" marker-end="url(#graph-arr)"/>`;
  }
  for (const id of seen) {
    const [x, y] = pos[id];
    const root = roots.includes(id);
    const g = layerOf[prefix(id)] ?? 3;
    const title = itemTitle(byId[id]);
    const shortTitle = shorten(title, 14);
    svg += `<g data-node="${esc(id)}" style="cursor:pointer"><title>${esc(itemName(byId[id]))}</title>`
      + `<rect x="${x}" y="${y}" width="${BW}" height="${BH}" rx="8" fill="var(--g${g}-bg)" stroke="var(--g${g})" stroke-width="${root ? 2.6 : 1.4}"/>`
      + `<text x="${x + BW / 2}" y="${y + 19}" text-anchor="middle" font-size="11" font-weight="700" fill="var(--g${g})">${esc(shortTitle || id)}</text>`
      + `<text x="${x + BW / 2}" y="${y + 35}" text-anchor="middle" font-size="10.5" fill="var(--muted)">${title ? esc(`（${id}）`) : ""}</text></g>`;
  }
  document.getElementById("graph").innerHTML = svg + "</svg>";
}

let graphFocus = null;
function highlightGraph() {
  const g = document.getElementById("graph");
  if (!g) return;
  if (!graphFocus) {
    g.querySelectorAll("[data-node],[data-edge]").forEach(el => { el.style.opacity = ""; el.style.strokeWidth = ""; });
    return;
  }
  const up = {};
  items.forEach(i => (i.links?.downstream || []).forEach(dn => (up[dn] = up[dn] || []).push(i.id)));
  // Ancestors and descendants only: walking both directions at once
  // would spread through siblings and light up nearly everything.
  const rel = new Set([graphFocus]);
  const walk = next => {
    const stack = [graphFocus];
    while (stack.length) {
      const cur = stack.pop();
      for (const nx of next(cur)) if (byId[nx] && !rel.has(nx)) { rel.add(nx); stack.push(nx); }
    }
  };
  walk(cur => byId[cur].links?.downstream || []);
  walk(cur => up[cur] || []);
  g.querySelectorAll("[data-node]").forEach(el => el.style.opacity = rel.has(el.dataset.node) ? "" : "0.15");
  g.querySelectorAll("[data-edge]").forEach(el => {
    const [a, b] = el.dataset.edge.split(">");
    const on = rel.has(a) && rel.has(b);
    el.style.opacity = on ? "" : "0.08";
    el.style.strokeWidth = on ? "2.4" : "1.2";
  });
}

function markActive() {
  const id = decodeURIComponent(location.hash.slice(1));
  document.querySelectorAll("#menu a").forEach(a => a.classList.toggle("active", a.dataset.id === id));
}

function route() {
  const id = decodeURIComponent(location.hash.slice(1));
  const back = id ? `<p style="margin:0 0 14px"><a href="#" style="color:var(--ink);text-decoration:none;font-weight:700">← トップへ戻る</a></p>` : "";
  document.getElementById("main").innerHTML = back + (
    id === "_digest" ? digestPage()
    : id === "_matrix" ? matrixPage()
    : id === "_project" ? projectPage()
    : id.startsWith("_registry/") ? registryPage(id.slice("_registry/".length))
    : byId[id] ? itemPage(byId[id]) : homePage());
  const gapOnly = document.getElementById("gap-only");
  if (gapOnly) gapOnly.addEventListener("change", () => {
    document.querySelectorAll("tr[data-gap]").forEach(tr => {
      tr.style.display = gapOnly.checked && !tr.dataset.gap ? "none" : "";
    });
  });
  const graphReq = document.getElementById("graph-req");
  if (graphReq) {
    graphFocus = null;
    drawGraph("");
    graphReq.addEventListener("change", () => { graphFocus = null; drawGraph(graphReq.value); });
    document.getElementById("graph").addEventListener("click", e => {
      const node = e.target.closest("[data-node]");
      if (!node) return;
      graphFocus = graphFocus === node.dataset.node ? null : node.dataset.node;
      highlightGraph();
    });
  }
  window.scrollTo(0, 0);
  markActive();
}

document.getElementById("subtitle").textContent = `${items.length}項目`;
const statuses = [...new Set(items.map(i => i.status).filter(Boolean))];
document.getElementById("status").innerHTML += statuses.map(s => `<option>${esc(s)}</option>`).join("");
document.getElementById("q").addEventListener("input", renderMenu);
document.getElementById("status").addEventListener("change", renderMenu);
document.getElementById("home").addEventListener("click", () => { location.hash = ""; });
const nav = document.getElementById("nav");
try { if (localStorage.getItem("tora-menu") === "closed") nav.classList.add("closed"); } catch (e) {}
document.getElementById("menu-toggle").addEventListener("click", () => {
  if (matchMedia("(max-width:760px)").matches) { nav.classList.toggle("open"); return; }
  nav.classList.remove("open");
  nav.classList.toggle("closed");
  try { localStorage.setItem("tora-menu", nav.classList.contains("closed") ? "closed" : "open"); } catch (e) {}
});
nav.addEventListener("click", e => {
  if (e.target.closest("a")) nav.classList.remove("open");
});
window.addEventListener("hashchange", route);
renderMenu();
route();
</script>
</body>
</html>

'''


# Approval hash (#560): keep in sync with approval.py / validate.py /
# checkup.py. Computed here, at build time, because the digest page
# is rendered by JavaScript in the browser.
_APPROVAL_EXCLUDED = {"status", "version", "updated", "approved_by",
                      "approved_at", "approved_hash", "suspect", "owner", "tags",
                      "links", "created"}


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


def collect(source):
    items = []
    for path in sorted(source.rglob("*.yaml")):
        if not SKIP_DIRS.isdisjoint(path.relative_to(source).parts[:-1]):
            continue
        data = load_yaml(path)
        if isinstance(data, dict) and isinstance(data.get("id"), str):
            recorded = data.get("approved_hash")
            if data.get("status") == "approved" and recorded is not None \
                    and recorded != _approval_hash(data):
                data["_approval_changed"] = True
            items.append(data)
    project_path = source / "_project" / "project.yaml"
    project = load_yaml(project_path) if project_path.is_file() else {}
    if not isinstance(project, dict):
        project = {}
    registries = {}
    for name in REGISTRIES:
        path = source / "_project" / f"{name}.yaml"
        if path.is_file():
            data = load_yaml(path)
            registries[name] = data if isinstance(data, dict) else {}
    assets = {}
    for path in sorted(source.rglob("*")):
        if not (path.is_file() and path.suffix.lower() in IMAGE_SUFFIXES):
            continue
        if "assets" not in path.relative_to(source).parts[:-1]:
            continue
        key = path.relative_to(source).as_posix()
        if path.suffix.lower() == ".svg":
            # Inline SVG markup: some embedded browsers block data: URIs.
            text = path.read_text(encoding="utf-8")
            text = re.sub(r"<\?xml[^>]*\?>", "", text)
            text = re.sub(r"<!DOCTYPE[^>]*>", "", text)
            assets[key] = text.strip()
        else:
            mime = mimetypes.guess_type(path.name)[0] or "application/octet-stream"
            assets[key] = f"data:{mime};base64," + base64.b64encode(path.read_bytes()).decode()
    return project, items, registries, assets


def main() -> int:
    args = sys.argv[1:]
    if len(args) > 2:
        print("usage: build_html.py [specs_folder] [output.html]")
        return 2
    root = pathlib.Path(args[0]) if args else pathlib.Path(__file__).resolve().parents[2]
    if not (root / "yaml").is_dir():
        print(f"ERROR: {root}/yaml not found (the split layout specs/yaml + specs/markdown is required)")
        return 1
    out = pathlib.Path(args[1]) if len(args) > 1 else root / "html" / "index.html"
    try:
        project, items, registries, assets = collect(root / "yaml")
    except Exception as error:
        print(f"ERROR: {error}")
        return 1
    payload = json.dumps(
        {"project": project, "items": items, "registries": registries, "assets": assets},
        ensure_ascii=False, default=str,
    ).replace("</", "<\\/")
    info = project.get("project")
    title = info.get("title") if isinstance(info, dict) else None
    if not isinstance(title, str) or not title:
        title = "仕様書"
    head, _, tail = TEMPLATE.partition("__DATA__")
    html = head.replace("__TITLE__", html_module.escape(title)) + payload + tail
    try:
        out.parent.mkdir(parents=True, exist_ok=True)
        out.write_text(html, encoding="utf-8")
    except OSError as error:
        print(f"ERROR: {error}")
        return 1
    print(f"HTML: {len(items)} items -> {out}")
    return 0


if __name__ == "__main__":
    sys.exit(main())
