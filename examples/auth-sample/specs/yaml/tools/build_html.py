#!/usr/bin/env python3
"""Render a TORA specs/yaml tree as one static HTML file.

Usage:
  python3 build_html.py [specs_folder] [output.html]

Reads the YAML source of truth (items, project.yaml, registries
and image assets) and writes a single self-contained HTML file
for browsing: project overview, item cards grouped by type, a
menu with search and status filtering, project-common pages
(overview, the confirmation digest for pending approvals,
open questions and items changed after approval, the change
proposals with a page per proposal, the traceability matrix
and the nine registries), per-item pages with a
collapsed basic-information block, a collapsible page contents
list on long pages, direct links to each section
(#<item id>/<field>), search results naming the matched
section with a short excerpt, registry references expanded
from the registry itself (parameter values, error messages) and
linked to their definition on the registry page, diagrams drawn as inline
SVG with an enlarge control, and embedded images. On a phone
width, explanation-heavy tables (log and metric events, errors,
steps, ...) read as one stacked block per row with the column
name above each cell, while comparison tables (the permission
matrix, data definitions, ...) stay tables and say when they
scroll sideways. No server and no external library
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
REGISTRIES = ("glossary", "params", "errors", "logs", "systems", "metrics", "calendars", "design", "notifications")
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
  nav h4 { font-size:11px; color:var(--muted); margin:10px 0 4px 8px; }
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
  /* Shown by script only when the table actually overflows its
     wrapper (#582), so a comparison table that fits does not
     claim to scroll. */
  .table-scroll-hint { display:none; margin:0 0 6px; font-size:12.5px; color:var(--muted); text-align:right; }
  .links a { display:inline-block; margin:0 8px 8px 0; padding:6px 12px; border:1px solid var(--border); border-radius:8px; text-decoration:none; color:var(--ink); background:var(--panel); font-size:13.5px; }
  td a, p.body a { color:var(--ink); }
  tr.reg-target td { background:var(--active); }
  /* Proposal before/after/summary keep their line breaks (#598). */
  table.change-table td { white-space:pre-wrap; }
  td.multiline { white-space:pre-wrap; }
  .page-toc { margin:16px 0 4px; border:1px solid var(--border); border-radius:10px; padding:10px 16px; background:var(--panel); }
  .page-toc summary { cursor:pointer; font-size:15px; font-weight:700; }
  .page-toc ul { margin:8px 0 4px; }
  .section-anchor { float:right; color:var(--muted); text-decoration:none; font-size:13px; padding:2px 6px; }
  .section-anchor:hover { color:var(--accent); }
  section.section-target { background:var(--active); border-radius:10px; padding:10px 14px; margin-left:-14px; margin-right:-14px; }
  nav a.search-hit { margin-left:14px; padding:4px 8px; font-size:12.5px; border-left:3px solid var(--border); border-radius:0 6px 6px 0; }
  nav a.search-hit .hit-section { display:block; font-weight:700; color:var(--ink); }
  nav a.search-hit .hit-excerpt { display:block; color:var(--muted); line-height:1.55; }
  nav .hit-more { margin:2px 0 6px 14px; font-size:12px; color:var(--muted); }
  nav .hit-more summary { cursor:pointer; padding:2px 8px; }
  .summary-lead { color:var(--muted); line-height:1.7; margin:6px 0 0; }
  /* Previous/next item links (#668): reading order across all
     items, shown at the top and foot of an item page. */
  /* Equal tracks keep both links aligned even with long titles (#690). */
  .prev-next { display:grid; grid-template-columns:repeat(2, minmax(0, 1fr)); gap:10px; margin:16px 0 0; }
  .prev-next.foot { margin-top:28px; }
  .prev-next a { display:block; max-width:100%; padding:8px 14px; border:1px solid var(--border); border-radius:8px; text-decoration:none; color:var(--ink); background:var(--panel); font-size:13.5px; line-height:1.5; overflow-wrap:anywhere; }
  .prev-next a:hover { border-color:var(--accent); }
  .prev-next .pn-next { grid-column:2; text-align:right; }
  .prev-next .pn-dir { display:block; color:var(--muted); font-size:12px; }
  .item-ident { color:var(--muted); font-size:13px; line-height:1.6; margin:2px 0 0; }
  /* The print-scope note (#585) only matters on paper, where a
     single item could be mistaken for the whole specification. */
  .print-scope { display:none; }
  nav mark { background:var(--warn-bg); color:inherit; padding:0 1px; border-radius:2px; }
  .links a:hover { border-color:var(--accent); }
  .rule-id { color:var(--accent); font-weight:700; margin-right:8px; font-size:12.5px; }
  .kv { display:grid; grid-template-columns:180px 1fr; gap:6px 14px; font-size:14px; line-height:1.7; }
  .kv dt { color:var(--muted); }
  .kv dd { margin:0; white-space:pre-wrap; }
  .diagram { overflow-x:auto; background:var(--panel); border:1px solid var(--border); border-radius:10px; padding:10px; }
  .diagram svg { display:block; margin:0 auto; width:100%; max-width:760px; height:auto; }
  .diagram svg.state-diagram { max-width:min(760px, var(--state-maxw, 760px)); }
  .figure-block { margin:0; }
  /* The enlarge control and the scroll hint are phone-width
     aids (#582); the PC layout stays as it was. */
  .diagram-zoom { display:none; margin:0 0 6px auto; background:var(--panel); color:var(--ink); border:1px solid var(--border); border-radius:8px; padding:6px 12px; font-size:13px; cursor:pointer; }
  .diagram-zoom:hover { border-color:var(--accent); }
  .figure-wrap { overflow-x:auto; }
  img.figure { max-width:100%; height:auto; border:1px solid var(--border); border-radius:10px; background:#fff; }
  .figure-svg { border:1px solid var(--border); border-radius:10px; background:#fff; padding:8px; overflow-x:auto; }
  .figure-svg svg { display:block; margin:0 auto; width:100%; max-width:900px; height:auto; }
  /* The connection graph shrinks to fit at every width (#620),
     so its enlarge control is not phone-only: a narrow PC
     window with the menu open would otherwise have no way
     back to a readable size. Other figures keep the #582
     phone-only control. */
  .figure-block:has(#graph) .diagram-zoom { display:block; }
  .figure-block.expanded #graph svg { min-width:max(900px, var(--graph-w, 900px)) !important; }
  /* A wide or tall component diagram shrinks to the column
     like the graph, so its enlarge control is not phone-only
     either, and enlarged it draws at natural size with
     scrolling instead of the state diagram's aspect cap (#643). */
  .figure-block:has(svg.layered-diagram) .diagram-zoom { display:block; }
  .figure-block.expanded:has(svg.layered-diagram) .diagram { overflow-x:auto; }
  .figure-block.expanded .diagram svg.layered-diagram { min-width:var(--diagram-w, 0px); width:auto; max-width:none; max-height:none; }
  .grid { display:grid; grid-template-columns:repeat(auto-fill,minmax(250px,1fr)); gap:14px; }
  .tile { background:var(--card); border:1px solid var(--border); border-radius:10px; padding:16px; text-decoration:none; color:var(--text); }
  .tile:hover { border-color:var(--accent); }
  /* Card titles are never clamped (#652): only summaries are.
     overflow-wrap keeps even an unbroken long title inside. */
  .tile .t { font-weight:700; margin:5px 0; line-height:1.5; overflow-wrap:anywhere; }
  /* The card summary is clamped to two lines (#647): the full
     summary or description used to stretch long cards (and,
     through the grid row, their neighbours). The item page
     carries the full text; hovering shows it here too. */
  .tile .s { color:var(--muted); font-size:13px; line-height:1.6; display:-webkit-box; -webkit-line-clamp:2; -webkit-box-orient:vertical; overflow:hidden; }
  /* Home list view (#647): one row per item, for scanning many
     items at once. The card/list choice is remembered in
     localStorage like the theme and the menu. */
  .home-switch { display:flex; gap:8px; margin:18px 0 2px; }
  .home-switch button { background:var(--card); color:var(--text); border:1px solid var(--border); border-radius:999px; padding:7px 16px; font-size:14px; cursor:pointer; }
  .home-switch button.on { background:var(--ink); border-color:var(--ink); color:var(--card); font-weight:700; }
  .home-list { background:var(--card); border:1px solid var(--border); border-radius:10px; overflow:hidden; }
  /* Keep the badge, title and ID tracks consistent across rows
     so the title, ID and summary start at the same positions
     regardless of their content (#686). Divide the space left
     by the fixed tracks between the title and summary. */
  .home-row { display:grid; grid-template-columns:84px minmax(0, 3fr) 160px minmax(0, 2fr); align-items:start; gap:10px; padding:10px 14px; text-decoration:none; color:var(--text); border-top:1px solid var(--border); }
  .home-row:first-child { border-top:none; }
  .home-row:hover { background:var(--hover); }
  .home-row .badge { margin-right:0; text-align:center; }
  /* The list title is the heading that identifies the item, so
     it wraps in full (#652); only the summary is ellipsized. */
  .home-row .rt { font-weight:700; line-height:1.5; min-width:0; overflow-wrap:anywhere; }
  .home-row .rid { color:var(--muted); font-size:12.5px; min-width:0; overflow-wrap:anywhere; font-family:ui-monospace,monospace; }
  .home-row .rs { color:var(--muted); font-size:13px; white-space:nowrap; overflow:hidden; text-overflow:ellipsis; min-width:0; }
  #theme-toggle { margin-left:auto; background:transparent; color:#fff; border:1px solid #4a5a7d; border-radius:8px; padding:7px 14px; font-size:14px; cursor:pointer; }
  #menu-toggle { display:block; margin-left:8px; background:transparent; color:#fff; border:1px solid #4a5a7d; border-radius:8px; padding:7px 14px; font-size:14px; cursor:pointer; }
  nav.closed { display:none; }
  /* Hiding the menu is how a reader asks for a wider page
     (#620): the column grows so wide figures and tables use
     the freed space, instead of staying at the reading width. */
  .layout:has(nav.closed) main { margin:0 auto; max-width:1200px; }
  @media (max-width:760px) {
    .layout{flex-direction:column}
    #menu-toggle{display:block}
    nav{display:none; width:100%; height:auto; position:static; border-right:none; border-bottom:1px solid var(--border)}
    nav.open{display:block}
    main{padding:12px 8px 40px; width:100%}
    .card{padding:16px 14px}
    h2.title{font-size:21px}
    section.section-target{margin-left:-10px; margin-right:-10px; padding:10px}
    .tile{padding:12px}
    /* Stack previous/next links at full width on phones (#690). */
    .prev-next{grid-template-columns:minmax(0, 1fr)}
    .prev-next .pn-next{grid-column:1; text-align:left}
    /* List rows (#647) wrap on a phone: badge, title and ID on
       the first line, the summary below clamped to two lines. */
    .home-row{grid-template-columns:84px minmax(0, 1fr) min(160px, 40%); row-gap:3px; padding:10px 12px}
    .home-row .rs{grid-column:1 / -1; white-space:normal; display:-webkit-box; -webkit-line-clamp:2; -webkit-box-orient:vertical}
    .kv{grid-template-columns:1fr; gap:2px 0}
    .kv dt{margin-top:10px; font-weight:600}
    .kv dt:first-child{margin-top:0}
    .table-scroll-hint.show{display:block}
    .diagram-zoom{display:block}
    /* Enlarged (#582): the drawing keeps a readable width --
       at least its natural width, so a wide connection graph
       really grows -- and the block scrolls sideways, instead
       of shrinking the lettering to the phone width. */
    .figure-block.expanded .diagram, .figure-block.expanded .figure-svg, .figure-block.expanded .figure-wrap{overflow-x:auto}
    .figure-block.expanded .diagram svg, .figure-block.expanded .figure-svg svg{width:100%; min-width:max(760px, var(--diagram-w, 0px)); max-width:none}
    .figure-block.expanded .diagram svg.state-diagram{min-width:min(760px, var(--diagram-w, 0px));width:auto;max-height:90vh}
    .figure-block.expanded .diagram svg.layered-diagram{min-width:var(--diagram-w, 0px);width:auto;max-width:none;max-height:none}
    .figure-block.expanded #graph svg{min-width:max(900px, var(--graph-w, 900px)) !important}
    .figure-block.expanded img.figure{width:760px; max-width:none}
    /* Explanation-heavy tables (#582) read one row at a time:
       each row is a block, each cell carries its column name
       (data-label) above its content, and empty cells drop out.
       Child combinators keep a table nested in a cell a table. */
    .table-wrap:has(> table.table-stack){overflow-x:visible}
    table.table-stack, table.table-stack > tbody, table.table-stack > tbody > tr, table.table-stack > tbody > tr > td{display:block; width:100%}
    table.table-stack > thead{display:none}
    table.table-stack > tbody > tr{border:1px solid var(--border); border-radius:8px; padding:6px 12px; margin-bottom:10px; background:var(--panel)}
    table.table-stack > tbody > tr.reg-target{background:var(--active)}
    table.table-stack > tbody > tr > td{border:none; border-bottom:1px dashed var(--border); padding:6px 0; overflow-wrap:anywhere}
    table.table-stack > tbody > tr > td:last-child{border-bottom:none}
    table.table-stack > tbody > tr > td::before{content:attr(data-label); display:block; font-size:12px; font-weight:700; color:var(--muted); margin-bottom:2px}
    table.table-stack > tbody > tr > td:empty{display:none}
  }
  @media print {
    @page { size:A4; margin:15mm; }
    header, nav, #menu-toggle, #theme-toggle, .no-print, .page-toc, .section-anchor, .diagram-zoom, .table-scroll-hint, .home-switch, .prev-next { display:none !important; }
    .home-row { break-inside:avoid; }
    /* Paper has no hover or item-page jump, so the clamped
       summaries print in full (#647). */
    .tile .s { display:block; overflow:visible; }
    .home-row .rs { display:block; white-space:normal; overflow:visible; overflow-wrap:anywhere; }
    body { background:#fff; }
    :root, :root[data-theme="dark"], :root:not([data-theme="light"]) { --bg:#fff; --card:#fff; --text:#222; --muted:#667; --border:#dde1e8; --hover:#eef1f6; --active:#fdeee2; --panel:#fff; --badge:#e8edf5; --ok-bg:#e2f3e5; --ok:#1c6b34; --warn-bg:#fdf3d8; --warn:#8a6d1a; --ng-bg:#f3e2e2; --ng:#8a2a2a; --ink:#1b2a4a; --g0:#1b2a4a; --g0-bg:#e8ecf4; --g1:#2c5f8a; --g1-bg:#e6f0f8; --g2:#7a5c2e; --g2-bg:#f7efdd; --g3:#6b4a8a; --g3-bg:#f0e8f8; --g4:#8a4a2c; --g4-bg:#f8ece6; --g5:#1c6b34; --g5-bg:#e2f3e5; color-scheme:light; }
    .layout { display:block; }
    main { max-width:none; padding:0; }
    .card { border:none; border-radius:0; padding:0; }
    h2.title, section > h3, section h4 { break-after:avoid; }
    .diagram, .figure-svg, img.figure { break-inside:avoid; }
    th { white-space:normal; }
    .table-wrap { overflow-x:visible; }
    /* Print is a table again, even at a narrow page width, and
       an enlarged drawing fits the page. */
    table.table-stack { display:table; }
    table.table-stack > thead { display:table-header-group; }
    table.table-stack > tbody { display:table-row-group; }
    table.table-stack > tbody > tr { display:table-row; border:none; padding:0; margin:0; background:none; }
    table.table-stack > tbody > tr > td { display:table-cell; width:auto; border:1px solid var(--border); padding:7px 10px; }
    table.table-stack > tbody > tr > td::before { content:none; }
    table.table-stack > tbody > tr > td:empty { display:table-cell; }
    .figure-block.expanded .diagram svg, .figure-block.expanded .figure-svg svg { min-width:0; max-width:760px; }
    .figure-block.expanded .diagram svg.layered-diagram { min-width:0; }
    .diagram svg.state-diagram, .figure-block.expanded .diagram svg.state-diagram { width:auto; max-width:100%; max-height:245mm; }
    .figure-block.expanded #graph svg { min-width:0 !important; }
    .figure-block.expanded img.figure { width:auto; max-width:100%; }
    thead { display:table-header-group; }
    tr { break-inside:avoid; }
    p.body, li { orphans:3; widows:3; }
    a { color:inherit; text-decoration:none; }
    .print-scope { display:block; color:#667; font-size:12.5px; margin:2px 0 0; }
  }
</style>
</head>
<body>
<header><h1 id="home">__TITLE__</h1><span class="sub" id="subtitle"></span><button id="theme-toggle" type="button">テーマ切替</button><button id="menu-toggle" type="button">メニュー</button></header>
<div class="layout">
  <nav id="nav">
    <input id="q" type="search" placeholder="検索（ID・タイトル・節名・本文）">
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
// Home item list view (#647): cards by default, or one row per
// item; remembered like the theme and the menu state.
let homeView = "card";
try { if (localStorage.getItem("tora-home-view") === "list") homeView = "list"; } catch (e) {}
let printOpened = [];
addEventListener("beforeprint", () => { printOpened = [...document.querySelectorAll("details:not([open])")]; printOpened.forEach(d => d.open = true); });
addEventListener("afterprint", () => { printOpened.forEach(d => d.open = false); printOpened = []; });
const items = DATA.items;
const changes = DATA.changes || [];
const changesBroken = DATA.changes_broken || [];
const byId = Object.fromEntries(items.map(i => [i.id, i]));
const TYPE_LABEL = {REQ:"要件",SPEC:"機能仕様",FLOW:"業務フロー",SCR:"画面仕様",IF:"インターフェース",DATA:"データ（論理）",PDATA:"データ（物理）",NFR:"非機能要件",PERM:"権限マトリクス",STATE:"状態遷移",JOB:"バッチ・ジョブ",DEP:"デプロイ・環境",OPS:"運用仕様",DES:"設計",DDES:"詳細設計",DEC:"決定記録",TEST:"テスト仕様",POL:"方針"};
const TYPE_ORDER = Object.keys(TYPE_LABEL);
const FIELD_LABEL = {
id:"ID",type:"型",title:"タイトル",domain:"ドメイン",component:"担当区分",status:"状態",
version:"版",owner:"担当者",created:"作成日",updated:"更新日",approved_by:"承認者",approved_at:"承認日",
approved_hash:"承認時ハッシュ",tags:"タグ",description:"概要",rationale:"理由",source:"出典",priority:"優先度",
category:"分類",verification_method:"検証方法",tech_stack:"技術スタック",design_rules:"デザインの決まり",screen_rules:"画面の決まり",display:"表示",appearance:"見た目",scope:"適用範囲",policy:"方針",reference:"参照",
directories:"フォルダ構成",layers:"層構成",classes:"クラス構成",responsibility:"責務",depends_on:"依存先",args:"引数",
returns:"戻り値",constraints:"制約",acceptance:"受け入れ条件",acceptance_refs:"受け入れ条件の参照先",actors:"関係者",preconditions:"事前条件",
postconditions:"事後条件",invariants:"不変条件",open_questions:"未決事項",pending_confirmations:"実環境の確認待ち",what:"確認すること",evidence:"必要な証跡",how:"検証方法",fallback:"失敗時の扱い",due:"期限",
blocks:"止めるもの",suspect:"要再確認",upstream_item:"変更された上流",since:"付いた日",via:"起点",flow:"処理の流れ",
rules:"業務ルール",exceptions:"例外処理",fields:"項目",validations:"入力チェック",method:"メソッド",path:"パス",
request:"リクエスト",response:"レスポンス",errors:"エラー",metrics:"指標",level:"詳細度",approach:"方式",
structure:"構成",processing:"処理内容",context:"背景",decision:"決定内容",alternatives:"検討した代替案",consequences:"影響",
steps:"手順",expected:"期待結果",given:"前提",when:"操作",then:"結果",name:"名前",
label:"ラベル",control:"入力部品",required:"必須",default:"既定値",example:"例",format:"形式",
measurement:"測定方法",threshold:"しきい値",condition:"条件",message:"メッセージ",code:"コード",handling:"対応",
behavior:"振る舞い",notes:"備考",kind:"種別",unit:"単位",range:"範囲",pattern:"パターン",
length:"長さ",properties:"プロパティ",schema:"スキーマ",min:"最小",max:"最大",min_length:"最小文字数",
max_length:"最大文字数",constraint:"制約",endpoint:"エンドポイント",auth:"認証",summary:"要約",operation:"操作内容",
item:"項目",before:"変更前",after:"変更後",criterion:"変えない振る舞い",note:"備考",hops:"ホップ数",
disposition:"扱い",impact_direction:"方向",data_type:"データ型",value:"値",unique:"一意",metric:"指標名",
body:"本文",content_type:"コンテンツタイプ",automation:"自動化",components:"構成要素",decisions:"関連する決定",examples:"例",
functions:"機能",inputs:"入力",messages:"メッセージ",outputs:"出力",protocol:"プロトコル",retention:"保持期間",
description_ref:"説明の参照先",error_codes:"エラーコード",log_events:"ログイベント",metric_events:"計測イベント",notification_events:"通知イベント",notifications:"通知",channel:"送信先",calendar_ref:"営業日カレンダー",target_scope:"対象範囲",
cutoff:"締め境界",reprocess_input:"再処理時に使う入力",zero_handling:"0件のときの扱い",rerun:"再実行",resume_unit:"再開単位",output_handling:"再実行時の出力の扱い",
completion_check:"業務上の完了判定",refs:"照合先",criteria:"照合内容",on_mismatch:"差異があるときの扱い",job_dependencies:"先行ジョブと起動条件",job_ref:"先行ジョブ",
wait_for:"待つ対象",channels:"配布経路",platform:"プラットフォーム",store_review:"審査",availability:"取得開始",rollout:"段階公開",
recovery:"停止後の回復策",os_permissions:"OS のアクセス許可",permission_kind:"許可の種類",request_trigger:"要求する契機",permission_scope:"許可範囲",when_denied:"拒否・限定許可時の操作",
recheck_trigger:"再判定の契機",device_storage:"端末保存",migration:"旧版からの移行",restore:"復元",erasure:"消去対象",table_refs:"参照する表",
ref:"参照先",fixed_at:"版の確定時点",table_version:"表の版",applied_versions:"適用版",subject:"対象",client_version:"クライアント版",
server_version:"サーバー版",content_version:"コンテンツ版",audience:"適用対象者",period:"適用期間",granted_handling:"配布済みの扱い",save_format:"セーブ形式",
format_version:"形式の版",readable_versions:"読める版",written_version:"書き込む版",realtime:"リアルタイム同期",decider:"確定主体",tick:"ティック",
late_arrival:"遅着時の扱い",resync:"再同期の条件",entity:"対象エンティティ",initial_state:"初期状態",states:"状態一覧",transitions:"状態遷移",
from:"遷移元",to:"遷移先",on:"きっかけ",start_condition:"開始条件",end_condition:"終了条件",stages:"段階",
stage:"段階",actor:"担当者",handoff:"引渡し条件",targets:"対象",promotion_path:"昇格経路",env_differences:"環境別の差分",
release_strategy:"リリース方式",gate:"進行・停止条件",rollback:"切り戻し",completion:"完了判定",rollback_boundary:"切り戻しの境界",participants:"参加システム",
system:"システム",system_id:"システムID",provider:"提供組織",owner_dept:"責任部署",contact:"窓口",contract_ref:"契約・SLA参照",
authority:"正本と訂正経路",system_ref:"正本システム",write_via_ref:"訂正を受け付ける項目",delivery:"配送の保証",sequence:"順序",duplicates:"重複の扱い",
resend:"再送",idempotency_key:"冪等キー",mapping:"項目対応",source_ref:"送信側データ",target_ref:"受信側データ",key_fields:"照合キー",
conversion:"変換規則",unmatched:"未対応の扱い",multiple:"多重一致の扱い",lifecycle:"ライフサイクル",contract_version:"契約バージョン",valid_from:"適用開始日",
valid_until:"終了日",successor_ref:"後継インターフェース",environments:"適用環境",trigger_condition:"開始・観測条件",responders:"担当・通知先",prerequisites:"前提と必要権限",
escalation:"エスカレーション",verifiable:"検証対象",action:"行うこと",confirm:"確認すること",trigger:"きっかけ",conditions:"条件",
actions:"遷移時の処理",schedule:"スケジュール",idempotency:"冪等性",retry:"リトライ",failure_handling:"失敗時の扱い",max_attempts:"最大試行回数",
interval:"間隔",timeout_minutes:"タイムアウト（分）",input:"入力",output:"出力",uses_params:"共通パラメータ",matrix:"権限マトリクス",
rule:"規則",values:"値",text:"内容",calls:"呼び出し先",columns:"列",option:"案",
rejected_reason:"却下理由",roles:"ロール",role:"ロール",effect:"可否",target:"目標",layer:"層",
table:"テーブル",column:"カラム",physical_type:"物理型",indexes:"インデックス",primary_key:"主キー",encoding:"文字コード",
delimiter:"区切り文字",line_ending:"改行コード",header:"ヘッダー",trailer:"トレーラー",file_name_pattern:"ファイル名パターン",location:"配置場所",
records:"レコード定義",engine:"DBエンジン",position:"桁位置",direction:"入出力",timing:"受け渡し",acceptance_criteria:"受け入れ条件",
aliases:"別名",applicability:"適用方針",audit:"監査",background:"背景",binding:"拘束範囲",branches:"分岐",
calendar_id:"カレンダーID",calendars:"カレンダー",change:"変更",changes:"変更提案",children:"子項目",code_dir:"コードフォルダ",code_ref:"コード参照先",
common_fields:"共通項目",component_labels:"コンポーネント表示名",contract:"契約",counting:"数え方",definition:"定義",domains:"ドメイン",downstream:"下流",
elements:"画面要素",event:"イベント",file:"ファイル",holidays:"休日",http_status:"HTTPステータス",id_rules:"ID規則",
implementation:"実装",impacts:"影響",items:"項目",layout:"レイアウト",link_type:"リンク種別",link_types:"リンク種別",
links:"リンク",logs:"ログ",meaning:"意味",openapi_ref:"OpenAPI参照先",out_of_scope:"対象外",overview_image:"概要画像",
parameters:"パラメータ",profile:"プロファイル",project:"プロジェクト",purpose:"目的",reading_start:"読み始め",reason:"理由",reason_kind:"理由の種別",
reuse:"再利用",review_policy:"レビュー方針",audience:"利用者範囲",severity:"重要度",state:"状態",statuses:"状態の語彙",systems:"システム",tables:"テーブル",term:"用語",expires_at:"期限",waiver_closed_at:"例外の終了",
terms:"用語",test_command:"テストコマンド",tokens:"トークン",types:"種別",unchanged:"変えないもの",upstream:"上位",
valid_to:"終了日"};
const RULE_GROUP = {"ubiquitous":"常時適用","event-driven":"イベント駆動","state-driven":"状態駆動","optional":"任意機能","unwanted":"異常対応","plain":"その他"};
const SCREEN_RULE_GROUP = {operation:"操作",display:"表示",appearance:"見た目",state:"状態"};
// Value display labels (#600), mirroring the generated
// Markdown's VALUE_LABELS: the YAML keys and values stay as
// they are, only the display is Japanese. Values with no entry
// (ids, registry keys, data type names, user-written text)
// show as written.
const VALUE_LABEL_JA = {
  types:{REQ:"要件（REQ）",SPEC:"機能仕様（SPEC）",FLOW:"業務フロー（FLOW）",SCR:"画面仕様（SCR）",IF:"インターフェース（IF）",DATA:"データ（論理）（DATA）",PDATA:"データ（物理）（PDATA）",NFR:"非機能要件（NFR）",PERM:"権限マトリクス（PERM）",STATE:"状態遷移（STATE）",JOB:"バッチ・ジョブ（JOB）",DEP:"デプロイ・環境（DEP）",OPS:"運用仕様（OPS）",DES:"設計（DES）",DDES:"詳細設計（DDES）",DEC:"決定記録（DEC）",TEST:"テスト仕様（TEST）",POL:"方針（POL）"},
  component:{common:"共通",frontend:"フロントエンド",backend:"バックエンド"},
  components:{common:"共通（common）",frontend:"フロントエンド（frontend）",backend:"バックエンド（backend）"},
  status:{draft:"下書き",review:"レビュー中",approved:"承認済み",deprecated:"廃止"},
  statuses:{draft:"下書き",review:"レビュー中",approved:"承認済み",deprecated:"廃止"},
  level:{basic:"基本",detailed:"詳細"},
  priority:{must:"必須",should:"推奨",could:"任意",high:"高",medium:"中",low:"低"},
  verification_method:{test:"テスト",inspection:"検査",analysis:"分析",demonstration:"実演"},
  layer:{logical:"論理",physical:"物理"},
  kind:{api:"API",file:"ファイル",acceptance:"受け入れ",e2e:"E2E"},
  pattern:{ubiquitous:"常時適用","event-driven":"イベント駆動","state-driven":"状態駆動",optional:"任意機能",unwanted:"異常対応",plain:"その他"},
  effect:{allow:"許可",deny:"禁止"},
  category:{functional:"機能",security:"セキュリティ",usability:"使いやすさ",performance:"性能",reliability:"信頼性"},
  automation:{not_yet:"未実施",automated:"自動化済み",not_applicable:"対象外"},
  auth:{none:"認証なし",bearer:"Bearerトークン",basic:"Basic認証",api_key:"APIキー",oauth2:"OAuth 2.0",session:"セッション"},
  decision:{apply:"作る",skip:"作らない",undecided:"未定"},
  profile:{web:"Web構成（web）",generic:"汎用構成（generic）"},
  reuse:{forbidden:"再利用しない",allowed:"再利用できる"},
  audience:{personal:"ローカル・個人向け",limited:"社内・限定利用",public:"不特定多数向け"},
};
// Project-defined component names win over the defaults, in
// the same order as the generated Markdown: components[].label
// first, then component_labels.
for (const c of DATA.project.components || [])
  if (c && typeof c === "object" && c.id && c.label) {
    VALUE_LABEL_JA.component[c.id] = c.label;
    VALUE_LABEL_JA.components[c.id] = `${c.label}（${c.id}）`;
  }
for (const [k, v] of Object.entries(DATA.project.component_labels || {})) {
  VALUE_LABEL_JA.component[k] = v;
  VALUE_LABEL_JA.components[k] = `${v}（${k}）`;
}
// The applicability conversions are scoped to that table: a DEC
// item's decision is prose (decision: apply stays as written),
// and a data field's type: DATA is a data type, not an item
// type code.
const valueLabel = (parent, v, ctx) => {
  if (parent === "decision" && ctx !== "applicability") return v;
  if (parent === "type" && ctx === "applicability")
    return VALUE_LABEL_JA.types[v] || v;
  return (parent && Object.hasOwn(VALUE_LABEL_JA, parent)
    && Object.hasOwn(VALUE_LABEL_JA[parent], v))
    ? VALUE_LABEL_JA[parent][v] : v;
};
const statusJa = s => valueLabel("status", s || "");
const HIDDEN = new Set(["id","type","title","status","links","link_types","level","layer","_approval_changed"]);
const META = new Set(["domain","component","version","owner","created","updated","approved_by","approved_at","approved_hash","tags","verification_method","priority","category","source"]);
// Fixed reading order per item type (#579): the YAML source may
// declare its fields in any order, but an item page always reads
// summary first, then the type's own framing, body and conditions,
// then registry references, with open questions last. Fields not
// listed for the type follow in key-name order (never source
// order), before the reference tail.
const FIELD_HEAD = ["description","summary","rationale"];
const FIELD_TAIL = ["uses_params","error_codes","log_events","metric_events","notification_events","suspect","open_questions","pending_confirmations"];
const FIELD_ORDER = {
  REQ:["constraints","acceptance","examples","acceptance_refs"],
  FLOW:["start_condition","end_condition","stages"],
  SPEC:["preconditions","postconditions","inputs","outputs","rules","exceptions","os_permissions","table_refs"],
  SCR:["layout","fields","actions","screen_rules","transitions","messages","table_refs"],
  IF:["kind","protocol","method","path","auth","direction","format","encoding","delimiter","line_ending","header","trailer","file_name_pattern","location","timing","request","response","openapi_ref","records","participants","completion","delivery","mapping","lifecycle","contract","realtime","authority"],
  DATA:["entity","table","engine","table_version","fields","indexes","retention","invariants","authority","device_storage","save_format"],
  PDATA:["entity","table","engine","table_version","fields","indexes","retention","invariants","authority","device_storage","save_format"],
  NFR:["metrics"],
  PERM:["roles","matrix"],
  STATE:["entity","initial_state","states","transitions","invariants"],
  JOB:["schedule","calendar_ref","trigger","target","input","output","job_dependencies","idempotency","retry","failure_handling","timeout_minutes","rerun","completion_check"],
  DEP:["targets","environments","promotion_path","env_differences","release_strategy","stages","channels","applied_versions","rollback","rollback_boundary"],
  OPS:["targets","environments","trigger_condition","responders","prerequisites","steps","completion","escalation","verifiable"],
  DES:["components","tech_stack","directories","layers","classes","design_rules","functions","decisions"],
  DDES:["components","tech_stack","directories","layers","classes","design_rules","functions","decisions"],
  DEC:["context","decision","alternatives","consequences"],
  POL:["scope","policy","exceptions","reference"],
  TEST:["target","kind","preconditions","steps","automation","code_ref"],
};
const FIELD_ORDER_DEFAULT = ["source","priority","category","context","scope","entity","initial_state","targets","environments","target","kind","protocol","method","path","auth","start_condition","end_condition","schedule","trigger","trigger_condition","responders","prerequisites","preconditions","postconditions","constraints","request","response","participants","inputs","input","outputs","output","rules","policy","decision","alternatives","steps","stages","fields","actions","components","states","transitions","messages","roles","matrix","metrics","escalation","completion","delivery","mapping","lifecycle","exceptions","examples","consequences","invariants","authority"];
// Canonical order for nested entries (table columns, key-value
// rows) so those do not depend on YAML key order either.
const KEY_ORDER = ["id","name","label","title","term","aliases","definition","description","summary","rationale","kind","type","pattern","text","value","values","unit","target","threshold","measurement","condition","conditions","trigger","from","to","on","actor","stage","handoff","branches","action","confirm","expected","given","when","then","control","required","unique","primary_key","column","physical_type","length","min","max","min_length","max_length","format","default","example","rule","validations","constraint","ref","refs","criteria","code","message","http_status","handling","effect","role","system","system_id","provider","owner_dept","contact","contract_ref","job_ref","wait_for","sequence","duplicates","resend","idempotency_key","source_ref","target_ref","key_fields","conversion","unmatched","multiple","contract_version","valid_from","valid_until","valid_to","successor_ref","file","binding","responsibility","depends_on","args","returns","exceptions","steps","calls","option","rejected_reason","before","after","note","notes","status","version","owner","created","updated","approved_by","approved_at","approved_hash","tags"];
const KEY_RANK = Object.fromEntries([...KEY_ORDER, ...FIELD_HEAD, ...Object.values(FIELD_ORDER).flat(), ...FIELD_TAIL].map((k, i) => [k, i]));
const byKeyOrder = (a, b) => (KEY_RANK[a] ?? 1e9) - (KEY_RANK[b] ?? 1e9) || String(a).localeCompare(String(b));
// Table column order per row shape, mirroring the generated
// Markdown tables: identifying columns first, details after.
// Rows matching no shape keep the canonical key order.
const TABLE_SHAPES = [
  [["target","role","effect"], ["target","role","effect","conditions"]],
  [["from","to"], ["from","to","trigger","conditions","actions"]],
  [["on","to"], ["on","to"]],
  [["status","body"], ["status","body","description"]],
  [["column","physical_type"], ["name","column","physical_type","length","required","primary_key","unique","default","description"]],
  [["code","condition"], ["code","condition","message"]],
  [["action"], ["action","expected","confirm"]],
  [["metric","threshold"], ["metric","threshold","measurement"]],
  [["system","role"], ["system","role"]],
  [["code","text"], ["code","text"]],
  [["given","when","then"], ["given","when","then"]],
  [["name","calls"], ["name","label","calls"]],
  [["name","columns"], ["name","columns","unique"]],
  [["category","name"], ["category","name","version"]],
  [["name","gate"], ["name","gate","description"]],
  [["option","rejected_reason"], ["option","rejected_reason"]],
  [["stage","actor"], ["stage","actor","description","handoff","branches"]],
  [["name","actor"], ["name","actor","description","handoff","branches"]],
  [["name","responsibility","location"], ["name","responsibility","location"]],
  [["name","depends_on"], ["name","responsibility","depends_on"]],
  [["job_ref"], ["job_ref","wait_for","condition"]],
  [["ref"], ["ref","version","fixed_at"]],
  [["id","text"], ["id","pattern","text"]],
  [["what"], ["what","owner","evidence","blocks","how","fallback","due"]],
  [["item"], ["item","since","via"]],
  [["target","rule"], ["target","rule","tokens","rationale"]],
  [["name","args"], ["name","args","returns","exceptions","steps"]],
  [["path"], ["path","description","children"]],
  [["name"], ["name","label","type","values","control","required","rule","unique","default","example","format","pattern","length","min_length","max_length","min","max","constraint","validations","ref","description"]],
];
function tableCols(rows) {
  const present = [...new Set(rows.flatMap(x => Object.keys(x)))];
  for (const [required, cols] of TABLE_SHAPES) {
    if (rows.every(r => required.every(k => k in r) && Object.keys(r).every(k => cols.includes(k))))
      return [...cols.filter(c => present.includes(c)),
              ...present.filter(c => !cols.includes(c)).sort(byKeyOrder)];
  }
  return present.sort(byKeyOrder);
}
// Nested labels that depend on the parent field: a participant's
// role is 役割, not the permission matrix's ロール.
const NESTED_FIELD_LABEL = {participants:{role:"役割"},applicability:{type:"項目の種類",decision:"作るかどうか"},notifications:{event:"イベント",channel:"送信先",subject:"件名",message:"文面",fields:"埋め込み項目"},design_rules:{target:"対象",rule:"決まり",tokens:"参照トークン",rationale:"理由"}};
const META_ORDER = ["domain","component","version","owner","created","updated","approved_by","approved_at","approved_hash","tags","source","priority","category","verification_method"];
// Per-type heading overrides, mirroring the generated Markdown:
// the same key can mean different things per item type.
const TYPE_FIELD_LABEL = {SCR:{transitions:"画面遷移",actions:"操作"},POL:{exceptions:"例外"},IF:{completion:"業務完了の意味"},JOB:{target:"処理対象"},TEST:{target:"対象"},DES:{functions:"関数"},DDES:{functions:"関数"}};
// The diagram belongs with the field it draws, not above the
// summary: it is emitted right before that field's section.
const DIAGRAM_FIELD = {STATE:"transitions",SCR:"transitions",FLOW:"stages",DES:"components",DDES:"components",IF:"participants",JOB:"job_dependencies",DATA:"fields",PDATA:"fields"};
const esc = s => String(s ?? "").replace(/[&<>"']/g, c => ({"&":"&amp;","<":"&lt;",">":"&gt;",'"':"&quot;","'":"&#39;"}[c]));
const itemTitle = item => String(item?.title ?? "").trim();
const itemName = (item, id = item?.id) => {
  const title = itemTitle(item);
  return title ? `${title}（${id}）` : id;
};
const itemLink = item => `<a href="#${esc(item.id)}">${esc(itemName(item))}</a>`;
const shorten = (text, limit) => text.length > limit ? text.slice(0, limit - 1) + "…" : text;
const prefix = id => id.split("-")[0];
const label = (k, item, parent) => (parent && NESTED_FIELD_LABEL[parent]?.[k]) || (item && TYPE_FIELD_LABEL[prefix(item.id)]?.[k]) || FIELD_LABEL[k] || k;

// How a table reads on a phone (#582). Explanation-heavy tables
// (log and metric events, errors, steps, alternatives, ...)
// stack one row at a time; comparison tables (the permission
// matrix, data and screen field definitions, state transitions,
// indexes, ...) stay tables, because comparing across rows is
// the point, and carry a sideways-scroll hint when they
// overflow. Everything else keeps the plain scrolling table.
// The field the table sits under decides first, then the column
// shape: a long-text column stacks unless the shape is a
// comparison one.
const TABLE_COMPARE_PARENTS = new Set(["matrix","fields","transitions","indexes","participants","job_dependencies","table_refs","records","parameters","systems","calendars","tokens","holidays","uses_params"]);
const TABLE_STACK_PARENTS = new Set(["exceptions","alternatives","steps","pending_confirmations","metrics","messages","validations","os_permissions","stages","components","classes","functions","mapping","environments","directories","acceptance","criteria","changes","impacts","terms","logs","errors","error_codes","log_events","metric_events","notification_events","notifications","glossary","decisions","design_rules","examples","channels","applied_versions"]);
const TABLE_LONG_COLS = new Set(["description","definition","meaning","message","handling","rejected_reason","expected","evidence","what","conversion","unmatched","multiple","rationale","consequences","decision","context","text","body","rule","given","when","then","args","returns","responsibility","before","after","note","notes","gate","handoff","branches","condition","trigger"]);
function tableKind(parent, cols) {
  const has = (...ks) => ks.every(k => cols.includes(k));
  if (TABLE_COMPARE_PARENTS.has(parent)
      || has("target", "role", "effect") || has("column", "physical_type")
      || has("name", "columns") || has("system", "role"))
    return "table-compare";
  if (TABLE_STACK_PARENTS.has(parent) || cols.some(c => TABLE_LONG_COLS.has(c)))
    return "table-stack";
  return "";
}
// A stacked table needs no scroll hint; the others carry one,
// shown by enhanceTables() only while the table overflows.
function tableHtml(kind, head, rows) {
  const hint = kind === "table-stack" ? ""
    : '<p class="table-scroll-hint">横にスクロールできます →</p>';
  return hint + '<div class="table-wrap"><table'
    + (kind ? ` class="${kind}"` : "")
    + `><thead><tr>${head}</tr></thead><tbody>${rows}</tbody></table></div>`;
}
// A diagram or figure with its enlarge control (#582): the
// button toggles .expanded on the block, and the drawing then
// keeps a readable width inside a sideways scroll.
const figureBlock = inner =>
  `<div class="figure-block"><button type="button" class="diagram-zoom" aria-expanded="false">拡大して見る</button>${inner}</div>`;

// Procedure steps in the action shape table with a leading
// number column (584), wherever the steps field sits.
const numberedSteps = v => Array.isArray(v) && v.length > 0 && v.every(x =>
  x && typeof x === "object" && !Array.isArray(x) && "action" in x
  && Object.keys(x).every(k => ["action", "expected", "confirm"].includes(k)));
function valueHtml(v, parent, ctx) {
  if (v === null || v === undefined || v === "") return "";
  if (typeof v === "boolean") return v ? "はい" : "いいえ";
  if (typeof v !== "object") return esc(valueLabel(parent, v, ctx));
  if (Array.isArray(v)) {
    if (!v.length) return "";
    if (v.every(x => x === null || typeof x !== "object"))
      return "<ul>" + v.map(x => `<li>${esc(valueLabel(parent, x, ctx))}</li>`).join("") + "</ul>";
    if (v.every(x => x && typeof x === "object" && !Array.isArray(x))) {
      const cols = tableCols(v);
      // procedure steps carry a number (584), mirroring the
      // generated Markdown; on a phone the stacked table then
      // reads 番号 -> 行うこと -> 確認すること top to bottom
      const numbered = parent === "steps" && numberedSteps(v);
      return tableHtml(tableKind(parent, cols),
        (numbered ? "<th>番号</th>" : "")
          + cols.map(c => `<th>${esc(label(c, null, parent))}</th>`).join(""),
        v.map((x, i) => "<tr>"
          + (numbered ? `<td data-label="番号">${i + 1}</td>` : "")
          + cols.map(c =>
          `<td data-label="${esc(label(c, null, parent))}">${valueHtml(x[c], c, parent)}</td>`).join("") + "</tr>").join(""));
    }
    return v.map(x => `<div>${valueHtml(x, parent, ctx)}</div>`).join("");
  }
  const rows = Object.entries(v).filter(([,x]) => x !== null && x !== "" && !(Array.isArray(x) && !x.length)).sort(([a], [b]) => byKeyOrder(a, b));
  if (!rows.length) return "";
  return '<dl class="kv">' + rows.map(([k,x]) => `<dt>${esc(label(k, null, parent))}</dt><dd>${valueHtml(x, k)}</dd>`).join("") + "</dl>";
}

function rulesHtml(rules, groups = RULE_GROUP) {
  if (!rules || typeof rules !== "object") return valueHtml(rules);
  const groupRank = g => { const i = Object.keys(groups).indexOf(g); return i < 0 ? 99 : i; };
  return Object.entries(rules).sort(([a], [b]) => groupRank(a) - groupRank(b) || a.localeCompare(b)).map(([group, list]) => {
    if (!Array.isArray(list) || !list.length) return "";
    const lis = list.map(r => typeof r === "object"
      ? `<li><span class="rule-id">${esc(r.id || "")}</span>${esc(r.text || "")}</li>`
      : `<li>${esc(r)}</li>`).join("");
    return `<h4>${esc(groups[group] || group)}</h4><ul>${lis}</ul>`;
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
  const W = Math.max(360, n * 190);
  let H = n <= 3 ? 190 : 340;
  const cx = W / 2, cy = H / 2;
  const pos = nodes.map((_, i) => {
    if (n === 1) return [cx, cy];
    if (n <= 3) return [W * (i + 0.5) / n, cy];
    const a = -Math.PI / 2 + i * 2 * Math.PI / n;
    return [cx + Math.cos(a) * (W / 2 - 105), cy + Math.sin(a) * (H / 2 - 55)];
  });
  // Self loops stack upward from their node (#596); shift the
  // whole drawing down and grow the canvas so the outermost
  // loop and its label stay inside the viewBox, including a
  // loop on the topmost node of a circular layout.
  const selfCount = {};
  edges.forEach(e => { if (e.from === e.to) selfCount[e.from] = (selfCount[e.from] || 0) + 1; });
  let topPad = 0;
  for (const [node, count] of Object.entries(selfCount)) {
    topPad = Math.max(topPad, 92 + (count - 1) * 34 - pos[node][1]);
  }
  if (topPad > 0) {
    pos.forEach(p => { p[1] += topPad; });
    H += topPad;
  }
  const bw = 150, bh = 46;
  let defs = `<defs><marker id="arr" viewBox="0 0 10 10" refX="9" refY="5" markerWidth="5.5" markerHeight="5.5" orient="auto-start-reverse"><path d="M0,0 L10,5 L0,10 z" fill="#e8762d"/></marker></defs>`;
  // Edges between the same pair of nodes (either direction) and
  // repeated self loops would otherwise be drawn on top of each
  // other (#596): spread their bends (and loop sizes) by their
  // order within the pair, measured along the pair's canonical
  // direction (lower index to higher) so opposite-direction edges
  // separate instead of coinciding.
  const pairKey = e => Math.min(e.from, e.to) + "-" + Math.max(e.from, e.to);
  const pairCount = {};
  edges.forEach(e => { pairCount[pairKey(e)] = (pairCount[pairKey(e)] || 0) + 1; });
  const pairSeen = {};
  let lines = "", labels = "";
  edges.forEach((e, idx) => {
    const [x1, y1] = pos[e.from], [x2, y2] = pos[e.to];
    const key = pairKey(e), k = pairCount[key];
    const j = pairSeen[key] = (pairSeen[key] || 0) + 1;
    if (e.from === e.to) {
      const grow = (j - 1) * 34;
      const endX = Math.min(30 + (j - 1) * 13, 69), ctrlX = 55 + grow * 1.5;
      lines += `<path d="M ${x1 - endX} ${y1 - bh / 2} C ${x1 - ctrlX} ${y1 - 85 - grow}, ${x1 + ctrlX} ${y1 - 85 - grow}, ${x1 + endX} ${y1 - bh / 2}" fill="none" stroke="#e8762d" stroke-width="1.8" marker-end="url(#arr)"/>`;
      // Label just inside its own loop: the curve top rises
      // 25.5px per extra loop (0.75 of the 34px control rise),
      // so step the label by the same amount. A panel-coloured
      // halo (paint-order stroke) keeps any curve that still
      // passes behind the text from striking through it.
      if (e.label) labels += `<text x="${x1}" y="${y1 - 70 - (j - 1) * 25.5}" text-anchor="middle" font-size="11.5" fill="var(--muted)" stroke="var(--panel)" stroke-width="3.5" style="paint-order:stroke">${esc(e.label)}</text>`;
      return;
    }
    const dx = x2 - x1, dy = y2 - y1, len = Math.hypot(dx, dy) || 1;
    const ux = dx / len, uy = dy / len;
    const dir = e.from < e.to ? 1 : -1;
    const nx = -uy * dir, ny = ux * dir;
    let bend, shift = 0, side = 1, track = 0;
    if (k === 1) {
      bend = (idx % 2 === 0 ? 1 : -1) * Math.min(38, len * 0.16);
      side = bend * dir < 0 ? -1 : 1;
    } else {
      const spacing = Math.min(56, len * 0.3, 180 / (k - 1));
      const offset = (j - 1 - (k - 1) / 2) * spacing;
      bend = offset * dir;
      // Spread connection points evenly over the frame side
      // so arrowheads stay distinct however many parallel
      // edges there are, without leaving the box.
      const extent = bw / 2 * Math.abs(nx) + bh / 2 * Math.abs(ny);
      const maxShift = Math.min(20, Math.max(0, extent - 3));
      shift = (j - 1 - (k - 1) / 2) * Math.min(12, 2 * maxShift / (k - 1));
      side = offset < 0 ? -1 : 1;
      // Stagger labels along the edge too: parallel vertical
      // edges put same-height labels side by side, where long
      // labels would hide each other.
      track = (j - 1 - (k - 1) / 2) * 20;
    }
    const mx = (x1 + x2) / 2 - uy * bend, my = (y1 + y2) / 2 + ux * bend;
    // Endpoints where the shifted edge line crosses each node
    // box, so arrowheads land on the frame at any angle.
    const boxT = (cx0, cy0, vx, vy) => {
      let t = Infinity;
      if (Math.abs(vx) > 1e-9) t = Math.min(t, ((vx > 0 ? bw / 2 : -bw / 2) - cx0) / vx);
      if (Math.abs(vy) > 1e-9) t = Math.min(t, ((vy > 0 ? bh / 2 : -bh / 2) - cy0) / vy);
      return Math.max(0, t);
    };
    const t1 = boxT(nx * shift, ny * shift, ux, uy) * 0.92;
    // Tip 3px inside the frame so the rounded corner (rx=10)
    // cannot leave a visible gap.
    const t2 = Math.max(0, boxT(nx * shift, ny * shift, -ux, -uy) - 1);
    const sx = x1 + nx * shift + ux * t1, sy = y1 + ny * shift + uy * t1;
    const tx = x2 + nx * shift - ux * t2, ty = y2 + ny * shift - uy * t2;
    lines += `<path d="M ${sx} ${sy} Q ${mx} ${my} ${tx} ${ty}" fill="none" stroke="#e8762d" stroke-width="1.8" marker-end="url(#arr)"/>`;
    if (e.label) {
      // Parallel edges: label beside the curve's midpoint, on
      // the side the curve bends to, far enough that neither
      // its own line nor a neighbouring curve crosses the text
      // (baseline 4px below the label centre). A lone edge
      // keeps the long-standing control-point label, which
      // separates labels of unrelated edges better.
      const cmx = 0.25 * sx + 0.5 * mx + 0.25 * tx;
      const cmy = 0.25 * sy + 0.5 * my + 0.25 * ty;
      let lx = k === 1 ? mx : cmx + nx * side * 28 + ux * dir * track;
      let ly = k === 1 ? my - 5 : cmy + ny * side * 28 + uy * dir * track + 4;
      // A straight lane can pass behind an intermediate node
      // (a transition skipping a state); slide its label along
      // the edge so it does not sit inside that node's frame.
      pos.forEach(([px, py], pi) => {
        if (pi !== e.from && pi !== e.to
            && Math.abs(lx - px) <= bw / 2 + 4 && Math.abs(ly - py) <= bh / 2 + 4) {
          const slide = bw / 2 * Math.abs(ux) + bh / 2 * Math.abs(uy) + 24;
          lx += ux * dir * slide;
          ly += uy * dir * slide;
        }
      });
      labels += `<text x="${lx}" y="${ly}" text-anchor="middle" font-size="11.5" fill="var(--muted)" stroke="var(--panel)" stroke-width="3.5" style="paint-order:stroke">${esc(e.label)}</text>`;
    }
  });
  const boxes = nodes.map((label, i) => {
    const [x, y] = pos[i];
    const name = label?.name ?? String(label);
    const lines2 = label?.lines ?? (name.length > 13 ? [name.slice(0, 13), name.slice(13, 26)] : [name]);
    const text = lines2.map((t, j) =>
      `<text x="${x}" y="${y + (j - (lines2.length - 1) / 2) * 16 + 5}" text-anchor="middle" font-size="13" font-weight="700" fill="var(--ink)">${esc(t)}</text>`).join("");
    return `<g><title>${esc(name)}</title><rect x="${x - bw / 2}" y="${y - bh / 2}" width="${bw}" height="${bh}" rx="10" fill="var(--card)" stroke="var(--ink)" stroke-width="1.6"/>${text}</g>`;
  }).join("");
  return figureBlock(`<div class="diagram"><svg viewBox="0 0 ${W} ${H}" width="${W}" style="--diagram-w:${W}px" role="img">${defs}${lines}${boxes}${labels}</svg></div>`);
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
  return figureBlock(`<div class="diagram"><svg viewBox="0 0 ${W} ${H}" width="${W}" style="--diagram-w:${W}px" role="img">${out}</svg></div>`);
}

function layeredLayers(nodes, edges, initial, longest, preset) {
  // Which layer each node sits in, and the order nodes were
  // reached in (the starting order within a layer). A preset
  // layering (per-screen and per-job diagrams reusing the
  // whole-system layers, #658, #660) is taken as given, shifted so the topmost
  // layer present becomes layer 0.
  const n = nodes.length;
  const adj = Array.from({length: n}, () => []);
  edges.forEach(e => { if (e.from !== e.to) adj[e.from].push(e.to); });
  const layer = Array(n).fill(-1);
  const order = Array(n).fill(0);
  if (preset) {
    const base = Math.min(...preset);
    nodes.forEach((_, i) => { layer[i] = preset[i] - base; order[i] = i; });
    return {layer, order};
  }
  let seq = 0;
  let roots;

  // Layered top-to-bottom layout for state diagrams (#642),
  // design component diagrams (#643) and screen transition
  // diagrams (#658): forward edges go down as
  // solid lines, same-layer edges go sideways, and edges back
  // to an earlier layer are dashed around the right side in
  // separate lanes so lines and labels do not pile up the way
  // the circular graphSvg layout made them. State diagrams
  // layer by transitions from the initial state; component
  // diagrams layer by the longest dependency chain, so a part
  // used from several depths sits below all of its users and
  // the dependent side reads from the top, foundations at the
  // bottom, as in a usual architecture drawing. Screen
  // diagrams layer by transitions from the entry screens
  // (those no other screen leads to, several when there are
  // several entrances); a cycle with no entrance starts at
  // the first screen, and screens no entrance reaches sit in
  // one final layer, as unreachable states do.
  if (initial >= 0) {
    roots = [initial];
  } else {
    const indeg = Array(n).fill(0);
    edges.forEach(e => { if (e.from !== e.to) indeg[e.to]++; });
    roots = nodes.map((_, i) => i).filter(i => !indeg[i]);
    if (!roots.length) roots = [0];
  }
  if (longest) {
    // Longest-path layering over strongly connected components
    // (#643): a dependency cycle shares one layer, so parts
    // below the cycle stay below it instead of the cycle
    // pushing them up. Relax component layers until every
    // component sits below all of its users.
    nodes.forEach((_, i) => { order[i] = i; });
    const comp = Array(n).fill(-1);
    let compCount = 0;
    const index = Array(n).fill(-1), low = Array(n).fill(0);
    const onStack = Array(n).fill(false), stack = [];
    let counter = 0;
    const strongconnect = v => {
      index[v] = low[v] = counter++;
      stack.push(v); onStack[v] = true;
      adj[v].forEach(w => {
        if (index[w] < 0) {
          strongconnect(w);
          low[v] = Math.min(low[v], low[w]);
        } else if (onStack[w]) {
          low[v] = Math.min(low[v], index[w]);
        }
      });
      if (low[v] === index[v]) {
        let w;
        do {
          w = stack.pop(); onStack[w] = false; comp[w] = compCount;
        } while (w !== v);
        compCount++;
      }
    };
    nodes.forEach((_, i) => { if (index[i] < 0) strongconnect(i); });
    const compLayer = Array(compCount).fill(0);
    for (let pass = 0; pass < compCount; pass++) {
      let moved = false;
      edges.forEach(e => {
        const cf = comp[e.from], ct = comp[e.to];
        if (cf !== ct && compLayer[ct] < compLayer[cf] + 1) {
          compLayer[ct] = compLayer[cf] + 1;
          moved = true;
        }
      });
      if (!moved) break;
    }
    nodes.forEach((_, i) => { layer[i] = compLayer[comp[i]]; });
  } else {
    const queue = [];
    roots.forEach(r => {
      if (layer[r] < 0) { layer[r] = 0; order[r] = seq++; queue.push(r); }
    });
    while (queue.length) {
      const u = queue.shift();
      adj[u].forEach(v => {
        if (layer[v] < 0) { layer[v] = layer[u] + 1; order[v] = seq++; queue.push(v); }
      });
    }
    // States the initial state cannot reach go in one final layer,
    // in their declared order, instead of being dropped or hidden.
    const maxReached = Math.max(...layer);
    layer.forEach((l, i) => {
      if (l < 0) { layer[i] = maxReached + 1; order[i] = seq++; }
    });
  }
  return {layer, order};
}

function layeredSvg(nodes, edges, initial, longest, wide, preset) {
  const n = nodes.length;
  if (!n) return "";
  const bw = 150, bh = 46, colPitch = 272;
  let rowPitch = 104;
  const textW = t => [...String(t)].reduce(
    (s, c) => s + (c.codePointAt(0) > 0x2e7f ? 11.5 : 6.5), 0);
  const {layer, order} = layeredLayers(nodes, edges, initial, longest, preset);
  const layerCount = Math.max(...layer) + 1;
  const rows = Array.from({length: layerCount}, () => []);
  nodes.forEach((_, i) => rows[layer[i]].push(i));
  rows.forEach(row => row.sort((a, b) => order[a] - order[b]));
  // Barycenter passes: order each layer by where its neighbours
  // sit, so chains stay in one column instead of zig-zagging.
  const col = Array(n).fill(0);
  const setCols = () => rows.forEach(row => row.forEach((v, j) => { col[v] = j; }));
  setCols();
  const preds = Array.from({length: n}, () => []);
  const succs = Array.from({length: n}, () => []);
  edges.forEach(e => {
    if (e.from !== e.to) { preds[e.to].push(e.from); succs[e.from].push(e.to); }
  });
  const bary = (v, nbrs) => {
    const ns = nbrs[v].filter(u => layer[u] !== layer[v]);
    return ns.length ? ns.reduce((s, u) => s + col[u], 0) / ns.length : col[v];
  };
  for (let pass = 0; pass < 2; pass++) {
    for (let l = 1; l < layerCount; l++) {
      rows[l].sort((a, b) => bary(a, preds) - bary(b, preds) || order[a] - order[b]);
      setCols();
    }
    for (let l = layerCount - 2; l >= 0; l--) {
      rows[l].sort((a, b) => bary(a, succs) - bary(b, succs) || order[a] - order[b]);
      setCols();
    }
  }
  const maxCols = Math.max(...rows.map(r => r.length));
  const kind = e => e.from === e.to ? "self"
    : layer[e.to] < layer[e.from] ? "back"
    : layer[e.to] === layer[e.from] ? "side" : "forward";
  // Return routes travel through the gaps between layers; widen
  // the pitch when many of them share one gap (#642).
  const gapUse = {};
  edges.forEach(e => {
    if (kind(e) === "back") {
      gapUse[layer[e.from]] = (gapUse[layer[e.from]] || 0) + 1;
      gapUse[layer[e.to]] = (gapUse[layer[e.to]] || 0) + 1;
    } else if (longest && kind(e) === "forward"
        && layer[e.to] - layer[e.from] > 1) {
      gapUse[layer[e.from]] = (gapUse[layer[e.from]] || 0) + 1;
      gapUse[layer[e.to] - 1] = (gapUse[layer[e.to] - 1] || 0) + 1;
    }
  });
  const maxGapUse = Math.max(0, ...Object.values(gapUse));
  if (maxGapUse > 4) rowPitch = bh + 20 + maxGapUse * 10;
  // Self loops bulge from the left side of their box, so they do
  // not cross the forward line entering from above; the left
  // padding grows so a long loop label is not cut off (#642).
  const selfSeen = {};
  const selfIndex = new Map();
  edges.forEach(e => {
    if (kind(e) === "self") {
      selfIndex.set(e, selfSeen[e.from] = (selfSeen[e.from] || 0) + 1);
    }
  });
  let leftPad = 16;
  edges.forEach(e => {
    if (kind(e) === "self") {
      const grow = (selfIndex.get(e) - 1) * 26;
      leftPad = Math.max(leftPad, 40 + grow - col[e.from] * colPitch,
        60 + grow + textW(e.label || "") - col[e.from] * colPitch);
    }
  });
  // Stacked self-loop labels above a first-layer box need room.
  const maxSelfTop = Math.max(0, ...Object.entries(selfSeen)
    .filter(([i]) => layer[i] === 0).map(([, c]) => c));
  const topPad = 40 + Math.max(0, (maxSelfTop - 1) * 20);
  const pos = nodes.map((_, i) => [
    leftPad + col[i] * colPitch + bw / 2,
    topPad + layer[i] * rowPitch + bh / 2]);
  const gridRight = leftPad + (maxCols - 1) * colPitch + bw;
  let H = topPad + (layerCount - 1) * rowPitch + bh + 24;
  const labels = [];
  const addLabel = (x, y, anchor, text) => {
    if (text) labels.push({x, y, anchor, text, w: textW(text)});
  };
  let defs = `<defs><marker id="arr" viewBox="0 0 10 10" refX="9" refY="5" markerWidth="5.5" markerHeight="5.5" orient="auto-start-reverse"><path d="M0,0 L10,5 L0,10 z" fill="#e8762d"/></marker></defs>`;
  let lines = "";
  // Sampled points along every drawn line, so label placement
  // can steer text away from lines as well as boxes (#642).
  const linePts = [];
  const segPts = (a, b) => {
    for (let t = 0; t <= 24; t++) {
      linePts.push([a[0] + (b[0] - a[0]) * t / 24, a[1] + (b[1] - a[1]) * t / 24]);
    }
  };
  const quadPts = (a, c, b) => {
    for (let t = 0; t <= 24; t++) {
      const u = t / 24;
      linePts.push([(1 - u) ** 2 * a[0] + 2 * (1 - u) * u * c[0] + u ** 2 * b[0],
        (1 - u) ** 2 * a[1] + 2 * (1 - u) * u * c[1] + u ** 2 * b[1]]);
    }
  };
  const cubicPts = (a, c1, c2, b) => {
    for (let t = 0; t <= 24; t++) {
      const u = t / 24;
      linePts.push([(1 - u) ** 3 * a[0] + 3 * (1 - u) ** 2 * u * c1[0]
          + 3 * (1 - u) * u ** 2 * c2[0] + u ** 3 * b[0],
        (1 - u) ** 3 * a[1] + 3 * (1 - u) ** 2 * u * c1[1]
          + 3 * (1 - u) * u ** 2 * c2[1] + u ** 3 * b[1]]);
    }
  };
  // Connection slots along each box's top and bottom edges, so
  // parallel and return edges land at distinct points (#596).
  const bottomSlots = Array.from({length: n}, () => []);
  const topSlots = Array.from({length: n}, () => []);
  edges.forEach(e => {
    if (kind(e) === "forward") {
      bottomSlots[e.from].push(e);
      topSlots[e.to].push(e);
    } else if (kind(e) === "back") {
      bottomSlots[e.from].push(e);
      bottomSlots[e.to].push(e);
    }
  });
  const slotOff = (slots, e) => {
    const k = slots.length;
    const j = slots.indexOf(e);
    const step = k > 1 ? Math.min(18, 126 / (k - 1)) : 18;
    return (j - (k - 1) / 2) * step;
  };
  // Back edges take lanes on the right, longest span outermost,
  // and travel through the gaps between layers (out of the
  // source's bottom, into the target's bottom) so the dashed
  // line never passes behind another box.
  const backEdges = edges.filter(e => kind(e) === "back");
  // Component diagrams also route layer-skipping dependencies
  // around the right in solid lanes (#643): a fixed bend would
  // pass behind the parts in the layers between.
  const skipEdges = longest
    ? edges.filter(e => kind(e) === "forward"
        && layer[e.to] - layer[e.from] > 1)
    : [];
  const laneEdges = [...backEdges, ...skipEdges];
  const laneOf = new Map();
  [...laneEdges]
    .sort((a, b) => Math.abs(layer[b.from] - layer[b.to])
      - Math.abs(layer[a.from] - layer[a.to]))
    .forEach((e, rank) => laneOf.set(e, laneEdges.length - 1 - rank));
  const laneX = lane => gridRight + 42 + lane * 38;
  const gapSeen = {};
  const gapY = (e, l) => {
    const slot = gapSeen[l] = (gapSeen[l] || 0) + 1;
    return topPad + l * rowPitch + bh + 10 + (slot - 1) * 10;
  };
  const backRoute = new Map();
  backEdges.forEach(e => {
    backRoute.set(e, {gy1: gapY(e, layer[e.from]), gy2: gapY(e, layer[e.to])});
  });
  const skipRoute = new Map();
  skipEdges.forEach(e => {
    skipRoute.set(e, {gy1: gapY(e, layer[e.from]),
      gy2: gapY(e, layer[e.to] - 1)});
  });
  // Same-layer edges count both directions together, so a
  // there-and-back pair draws as two lines, not one (#642).
  const sideKey = e => Math.min(e.from, e.to) + "-" + Math.max(e.from, e.to);
  const sideCount = {}, sideSeen = {};
  edges.forEach(e => {
    if (kind(e) === "side") sideCount[sideKey(e)] = (sideCount[sideKey(e)] || 0) + 1;
  });
  // Same-layer endpoints are assigned per box side, so edges
  // converging from different states do not share an arrowhead.
  const sideSlots = {};
  edges.forEach(e => {
    if (kind(e) !== "side") return;
    const dir = col[e.to] > col[e.from] ? 1 : -1;
    const fromKey = e.from + (dir > 0 ? "R" : "L");
    const toKey = e.to + (dir > 0 ? "L" : "R");
    (sideSlots[fromKey] ||= []).push([e, "from"]);
    (sideSlots[toKey] ||= []).push([e, "to"]);
  });
  const sideEndOff = new Map();
  Object.values(sideSlots).forEach(list => {
    const k = list.length;
    const step = k > 1 ? Math.min(16, 26 / (k - 1)) : 0;
    list.forEach(([e, role], j) => {
      if (!sideEndOff.has(e)) sideEndOff.set(e, {});
      sideEndOff.get(e)[role] = (j - (k - 1) / 2) * step;
    });
  });
  const pairCountF = {}, pairSeenF = {};
  edges.forEach(e => {
    if (kind(e) === "forward") {
      const key = e.from + ">" + e.to;
      pairCountF[key] = (pairCountF[key] || 0) + 1;
    }
  });
  const pairLabelOff = e => {
    const key = e.from + ">" + e.to;
    const j = pairSeenF[key] = (pairSeenF[key] || 0) + 1;
    return (j - 1 - (pairCountF[key] - 1) / 2) * 20;
  };
  const pairMaxSx = {};
  edges.forEach(e => {
    if (kind(e) === "forward") {
      const key = e.from + ">" + e.to;
      const sx = Math.max(pos[e.from][0] + slotOff(bottomSlots[e.from], e),
        pos[e.to][0] + slotOff(topSlots[e.to], e));
      pairMaxSx[key] = Math.max(pairMaxSx[key] ?? -Infinity, sx);
    }
  });
  edges.forEach(e => {
    const [x1, y1] = pos[e.from], [x2, y2] = pos[e.to];
    const k = kind(e);
    if (k === "self") {
      const grow = (selfIndex.get(e) - 1) * 26;
      const lx = x1 - bw / 2;
      // Endpoints spread over the straight part of the left
      // edge however many loops there are (#642).
      const loopCount = selfSeen[e.from];
      const spread = loopCount > 1
        ? (selfIndex.get(e) - 1) * 12 / (loopCount - 1) : 0;
      const startY = loopCount > 1 ? y1 + 13 - spread : y1 + 11;
      const endY = loopCount > 1 ? y1 - 13 + spread : y1 - 11;
      lines += `<path d="M ${lx} ${startY} C ${lx - 46 - grow} ${y1 + 32}, ${lx - 46 - grow} ${y1 - 32}, ${lx - 3} ${endY}" fill="none" stroke="#e8762d" stroke-width="1.8" marker-end="url(#arr)"/>`;
      cubicPts([lx, startY], [lx - 46 - grow, y1 + 32],
        [lx - 46 - grow, y1 - 32], [lx - 3, endY]);
      // Right-aligned left of the loop, so the text stays clear
      // of the forward lines entering the box from above.
      addLabel(lx - 52 - grow, y1 - bh / 2 - 12 - (selfIndex.get(e) - 1) * 20,
        "end", e.label);
      return;
    }
    if (k === "back") {
      const xb = laneX(laneOf.get(e));
      const {gy1, gy2} = backRoute.get(e);
      const sx = x1 + slotOff(bottomSlots[e.from], e), sy = y1 + bh / 2;
      const tx = x2 + slotOff(bottomSlots[e.to], e), ty = y2 + bh / 2 - 2;
      lines += `<path d="M ${sx} ${sy} L ${sx} ${gy1 - 10} Q ${sx} ${gy1} ${sx + 10} ${gy1} L ${xb - 10} ${gy1} Q ${xb} ${gy1} ${xb} ${gy1 - 10} L ${xb} ${gy2 + 10} Q ${xb} ${gy2} ${xb - 10} ${gy2} L ${tx + 10} ${gy2} Q ${tx} ${gy2} ${tx} ${gy2 - 10} L ${tx} ${ty}" fill="none" stroke="#e8762d" stroke-width="1.6" stroke-dasharray="5 3" marker-end="url(#arr)"/>`;
      segPts([sx, sy], [sx, gy1]); segPts([sx, gy1], [xb, gy1]);
      segPts([xb, gy1], [xb, gy2]); segPts([xb, gy2], [tx, gy2]);
      segPts([tx, gy2], [tx, ty]);
      addLabel(xb + 8, (gy1 + gy2) / 2 + 4, "start", e.label);
      H = Math.max(H, gy1 + 16);
      return;
    }
    if (k === "side") {
      const count = sideCount[sideKey(e)];
      const j = sideSeen[sideKey(e)] = (sideSeen[sideKey(e)] || 0) + 1;
      const off = (j - 1 - (count - 1) / 2) * 22;
      const dir = x2 > x1 ? 1 : -1;
      const sx = x1 + dir * bw / 2, ex = x2 - dir * bw / 2;
      // Endpoints stay on the box side however many parallel
      // edges there are; the path bends apart instead (#642).
      const sySide = y1 + sideEndOff.get(e).from;
      const eySide = y2 + sideEndOff.get(e).to;
      if (Math.abs(col[e.to] - col[e.from]) > 1) {
        // Hop over the boxes in between instead of crossing them.
        const top = y1 - bh / 2 - 58 - off;
        lines += `<path d="M ${sx} ${sySide} C ${sx + dir * 40} ${top}, ${ex - dir * 40} ${top}, ${ex} ${eySide}" fill="none" stroke="#e8762d" stroke-width="1.8" marker-end="url(#arr)"/>`;
        cubicPts([sx, sySide], [sx + dir * 40, top],
          [ex - dir * 40, top], [ex, eySide]);
        // A quarter of the way along, so the label sits over a
        // gap instead of the box being hopped over.
        addLabel(sx + (ex - sx) / 4, top - 2, "middle", e.label);
      } else if (count > 2) {
        lines += `<path d="M ${sx} ${sySide} Q ${(sx + ex) / 2} ${y1 + off * 1.7} ${ex} ${eySide}" fill="none" stroke="#e8762d" stroke-width="1.8" marker-end="url(#arr)"/>`;
        quadPts([sx, sySide], [(sx + ex) / 2, y1 + off * 1.7], [ex, eySide]);
        const curveMidY = (sySide + 2 * (y1 + off * 1.7) + eySide) / 4;
        addLabel((sx + ex) / 2, curveMidY + (off <= 0 ? -10 : 18), "middle", e.label);
      } else {
        lines += `<line x1="${sx}" y1="${sySide}" x2="${ex}" y2="${eySide}" stroke="#e8762d" stroke-width="1.8" marker-end="url(#arr)"/>`;
        segPts([sx, sySide], [ex, eySide]);
        addLabel((sx + ex) / 2, y1 + off + (off <= 0 ? -8 : 16), "middle", e.label);
      }
      return;
    }
    // Forward edge, one or more layers down.
    const sx = x1 + slotOff(bottomSlots[e.from], e), sy = y1 + bh / 2;
    const ex = x2 + slotOff(topSlots[e.to], e), ey = y2 - bh / 2;
    if (skipRoute.has(e)) {
      const xb = laneX(laneOf.get(e));
      const {gy1, gy2} = skipRoute.get(e);
      lines += `<path d="M ${sx} ${sy} L ${sx} ${gy1 - 10} Q ${sx} ${gy1} ${sx + 10} ${gy1} L ${xb - 10} ${gy1} Q ${xb} ${gy1} ${xb} ${gy1 + 10} L ${xb} ${gy2 - 10} Q ${xb} ${gy2} ${xb - 10} ${gy2} L ${ex + 10} ${gy2} Q ${ex} ${gy2} ${ex} ${gy2 + 10} L ${ex} ${ey}" fill="none" stroke="#e8762d" stroke-width="1.8" marker-end="url(#arr)"/>`;
      segPts([sx, sy], [sx, gy1]); segPts([sx, gy1], [xb, gy1]);
      segPts([xb, gy1], [xb, gy2]); segPts([xb, gy2], [ex, gy2]);
      segPts([ex, gy2], [ex, ey]);
      addLabel(xb + 8, (gy1 + gy2) / 2 + 4, "start", e.label);
      return;
    }
    const skip = layer[e.to] - layer[e.from] > 1;
    // A skipping edge bulges far enough to clear the boxes in
    // the layers between (the curve reaches three quarters of
    // the bend), instead of passing behind them (#643).
    const bend = skip ? (x2 >= x1 ? 150 : -150) : 0;
    lines += `<path d="M ${sx} ${sy} C ${sx + bend} ${sy + (ey - sy) / 3}, ${ex + bend} ${ey - (ey - sy) / 3}, ${ex} ${ey}" fill="none" stroke="#e8762d" stroke-width="1.8" marker-end="url(#arr)"/>`;
    cubicPts([sx, sy], [sx + bend, sy + (ey - sy) / 3],
      [ex + bend, ey - (ey - sy) / 3], [ex, ey]);
    if (col[e.from] === col[e.to] && !skip) {
      // Beside the rightmost of the parallel lines, so the text
      // does not cross a neighbouring line (#642).
      addLabel(pairMaxSx[e.from + ">" + e.to] + 10, (sy + ey) / 2 + 12
        + pairLabelOff(e), "start", e.label);
    } else if (skip) {
      // Just outside the bulge, so the text does not sit on the
      // curve itself (#643).
      const apex = (sx + ex) / 2 + bend * 0.75;
      addLabel(apex + (bend > 0 ? 10 : -10), (sy + ey) / 2 + 4,
        bend > 0 ? "start" : "end", e.label);
    } else {
      addLabel((sx + ex) / 2, (sy + ey) / 2 + 22, "middle", e.label);
    }
  });
  // Nudge labels apart where their boxes would overlap: sort by
  // height and push the lower one down until it clears.
  const labelBox = l => {
    const x0 = l.anchor === "start" ? l.x : l.anchor === "end" ? l.x - l.w : l.x - l.w / 2;
    return [x0, x0 + l.w];
  };
  const labelScore = (l, y) => {
    const [lx0, lx1] = labelBox(l);
    let score = 0;
    for (const [px, py] of linePts) {
      if (lx0 - 2 < px && px < lx1 + 2 && y - 11 < py && py < y + 3) score += 10;
    }
    pos.forEach(([bx, by]) => {
      if (by - 19 < y && y < by + 21 && lx0 < bx + 69 && lx1 > bx - 69) score += 50;
    });
    labels.forEach(o => {
      if (o === l) return;
      const [ox0, ox1] = labelBox(o);
      if (lx0 < ox1 && ox0 < lx1 && Math.abs(y - o.y) < 19) score += 30;
    });
    return score;
  };
  for (let round = 0; round < 3; round++) {
    labels.forEach(l => {
      let bestY = l.y, best = labelScore(l, l.y);
      for (const dy of [-8, 8, -16, 16, -24, 24, -32, 32, -44, 44]) {
        const y = l.y + dy;
        if (y < 14) continue;
        const s = labelScore(l, y) + Math.abs(dy) / 16;
        if (s < best) { best = s; bestY = y; }
      }
      l.y = bestY;
    });
  }
  labels.forEach(l => { H = Math.max(H, l.y + 14); });
  let W = gridRight + 16;
  if (laneEdges.length) W = Math.max(W, laneX(laneEdges.length - 1) + 24);
  labels.forEach(l => {
    const [, x1] = labelBox(l);
    W = Math.max(W, x1 + 14);
  });
  linePts.forEach(([px]) => { W = Math.max(W, px + 14); });
  const labelSvg = labels.map(l =>
    `<text x="${l.x}" y="${l.y}" text-anchor="${l.anchor}" font-size="11.5" fill="var(--muted)" stroke="var(--panel)" stroke-width="3.5" style="paint-order:stroke">${esc(l.text)}</text>`).join("");
  const boxes = nodes.map((label, i) => {
    const [x, y] = pos[i];
    const name = label?.name ?? String(label);
    const lines2 = label?.lines ?? (name.includes("\\n") ? name.split("\\n")
      : name.length > 13 ? [name.slice(0, 13), name.slice(13, 26)] : [name]);
    const text = lines2.map((t, j) =>
      `<text x="${x}" y="${y + (j - (lines2.length - 1) / 2) * 16 + 5}" text-anchor="middle" font-size="13" font-weight="700" fill="var(--ink)">${esc(t)}</text>`).join("");
    return `<g><title>${esc(name)}</title><rect x="${x - bw / 2}" y="${y - bh / 2}" width="${bw}" height="${bh}" rx="10" fill="var(--card)" stroke="var(--ink)" stroke-width="1.6"/>${text}</g>`;
  }).join("");
  // A tall, narrow diagram must not be stretched to the column
  // width: cap its display width by aspect so the height stays
  // within the viewport (and one printed page) (#642).
  // A long label can extend past the left edge; widen the
  // viewBox on that side too instead of cutting it (#642).
  let minX = 0, minY = 0;
  labels.forEach(l => {
    minX = Math.min(minX, labelBox(l)[0] - 8);
    minY = Math.min(minY, l.y - 14);
  });
  linePts.forEach(([px, py]) => {
    minX = Math.min(minX, px - 4);
    minY = Math.min(minY, py - 4);
  });
  const totalW = W - minX, totalH = H - minY;
  const maxw = (totalW / totalH * 78).toFixed(1);
  return figureBlock(`<div class="diagram"><svg class="state-diagram${longest || wide ? " layered-diagram" : ""}" viewBox="${minX} ${minY} ${totalW} ${totalH}" width="${totalW}" style="--diagram-w:${totalW}px;--state-maxw:${maxw}vh" role="img">${defs}${lines}${boxes}${labelSvg}</svg></div>`);
}

function stateSvg(nodes, edges, initial) {
  return layeredSvg(nodes, edges, initial, false);
}

function componentSvg(nodes, edges) {
  return layeredSvg(nodes, edges, -1, true);
}

function screenSvg(nodes, edges, preset) {
  // Entry screens (no incoming transition) form the top layer;
  // the enlarge control stays available at every width, as for
  // component diagrams, because a whole-system screen diagram
  // is usually wider than the column (#658).
  return layeredSvg(nodes, edges, -1, false, true, preset);
}

// Screen identity for the transition diagrams (#658): a known
// screen is its item ID, so two screens sharing one title stay
// two nodes, told apart by the ID in their labels. A destination naming a screen by ID joins that
// screen; naming it by a title only one screen carries joins
// that screen; a title several screens share, or no screen
// carries, becomes a node of its own under the written name.
// Shared by the whole-system diagram and the per-screen
// diagram so the two never disagree about which node is which.
function screenIdentity() {
  const screens = items.filter(i => prefix(i.id) === "SCR")
    .sort((a, b) => a.id.localeCompare(b.id));
  const labelOf = i => {
    const title = String(i.title || i.id);
    // Title over ID, as the other item diagrams label their
    // nodes (#572). The ID goes on its own line, untruncated:
    // appended to a long title it would fall past the box's
    // two-line limit and same-title screens would look alike.
    return title === i.id ? title
      : `${shorten(title, 13)}\n（${i.id}）`;
  };
  const byIdKey = new Map(screens.map(i => [i.id, i]));
  const byTitle = new Map();
  screens.forEach(i => {
    const title = String(i.title || i.id);
    if (!byTitle.has(title)) byTitle.set(title, []);
    byTitle.get(title).push(i);
  });
  const resolve = to => {
    const written = String(to);
    if (byIdKey.has(written)) return written;
    const named = byTitle.get(written);
    return named && named.length === 1 ? named[0].id : "name:" + written;
  };
  const label = key => byIdKey.has(key) ? labelOf(byIdKey.get(key))
    : key.slice("name:".length);
  return {screens, resolve, label};
}

// Every screen item's transitions in one graph, for the screen
// transitions page (#658). Screens that take part in no
// transition are left out, as on the generated Markdown page.
function screenGraph() {
  const {screens, resolve, label} = screenIdentity();
  const keys = [], edges = [];
  const nodeIndex = key => {
    let j = keys.indexOf(key);
    if (j < 0) { j = keys.length; keys.push(key); }
    return j;
  };
  for (const i of screens) {
    for (const tr of (Array.isArray(i.transitions) ? i.transitions : [])) {
      if (!tr || typeof tr !== "object" || tr.to === null || tr.to === undefined
          || String(tr.to) === "") continue;
      edges.push({from: nodeIndex(i.id), to: nodeIndex(resolve(tr.to)),
        label: tr.on === null || tr.on === undefined ? "" : String(tr.on)});
    }
  }
  return {keys, nodes: keys.map(label), edges};
}

function screensPage() {
  const {nodes, edges} = screenGraph();
  let h = `<div class="card"><span class="badge">プロジェクト共通</span>`
    + `<h2 class="title">画面遷移図</h2>`;
  if (!edges.length)
    return h + `<p class="body">画面遷移が記録された画面仕様はありません。</p></div>`;
  h += `<p class="body">全画面の遷移を上から下へ描いています。上段が入口画面（他の画面から遷移されない画面）で、矢印は遷移の向き、ラベルは遷移の操作を表します。戻り遷移は破線で右側を通ります。</p>`;
  h += screenSvg(nodes, edges);
  return h + "</div>";
}

// Build the full dependency graph (#660) so a job keeps its place
// in the longest chain even when only its immediate neighbours
// are shown. A missing predecessor still has a node of its own.
function jobGraph() {
  const keys = [], edges = [], seen = new Set();
  const index = new Map();
  const nodeIndex = id => {
    if (!index.has(id)) { index.set(id, keys.length); keys.push(id); }
    return index.get(id);
  };
  for (const job of items) {
    if (prefix(job.id) !== "JOB" || !Array.isArray(job.job_dependencies)) continue;
    for (const dep of job.job_dependencies) {
      if (typeof dep?.job_ref !== "string" || !dep.job_ref.trim()) continue;
      const label = String(dep.wait_for || "完了後");
      const from = nodeIndex(dep.job_ref), to = nodeIndex(job.id);
      // Identical arrows add no information, but different wait
      // conditions between the same jobs keep their own labels.
      const key = JSON.stringify([from, to, label]);
      if (seen.has(key)) continue;
      seen.add(key);
      edges.push({from, to, label});
    }
  }
  const byKey = new Map(items.map(i => [i.id, i]));
  return {keys, nodes: keys.map(id => graphItem(byKey.get(id), id)), edges};
}

function diagramFor(item) {
  const t = prefix(item.id);
  if (t === "STATE" && Array.isArray(item.states) && item.states.length) {
    const idx = Object.fromEntries(item.states.map((s, i) => [s, i]));
    const edges = (item.transitions || []).filter(tr => tr.from in idx && tr.to in idx)
      .map(tr => ({from: idx[tr.from], to: idx[tr.to], label: tr.trigger || ""}));
    return stateSvg(item.states.map(s => s === item.initial_state ? s + "（初期）" : s),
      edges, item.states.indexOf(item.initial_state));
  }
  if (t === "SCR") {
    // Layered like the overview (#658), reusing the overview's
    // layers so a mutual transition reads the same way on both
    // screens' pages: the screen the overview puts above stays
    // above, and the way back is the dashed return. Both
    // directions are drawn, so a screen with only incoming
    // transitions (a completion screen, say) still gets its
    // diagram. A destination naming this screen is a self loop.
    const {resolve, label} = screenIdentity();
    const keys = [], edges = [];
    const nodeIndex = key => {
      let j = keys.indexOf(key);
      if (j < 0) { j = keys.length; keys.push(key); }
      return j;
    };
    const labelOf = tr => tr.on === null || tr.on === undefined ? "" : String(tr.on);
    const valid = tr => tr && typeof tr === "object"
      && tr.to !== null && tr.to !== undefined && String(tr.to) !== "";
    for (const other of items) {
      if (other.id === item.id || prefix(other.id) !== "SCR"
          || !Array.isArray(other.transitions)) continue;
      for (const tr of other.transitions) {
        if (valid(tr) && resolve(tr.to) === item.id)
          edges.push({from: nodeIndex(other.id),
            to: nodeIndex(item.id), label: labelOf(tr)});
      }
    }
    for (const tr of (Array.isArray(item.transitions) ? item.transitions : [])) {
      if (!valid(tr)) continue;
      edges.push({from: nodeIndex(item.id), to: nodeIndex(resolve(tr.to)),
        label: labelOf(tr)});
    }
    if (!edges.length) return "";
    const graph = screenGraph();
    const {layer} = layeredLayers(graph.nodes, graph.edges, -1, false);
    const layerOf = new Map(graph.keys.map((key, i) => [key, layer[i]]));
    const preset = keys.map(key => layerOf.get(key) ?? layerOf.get(item.id) ?? 0);
    return screenSvg(keys.map(label), edges, preset);
  }
  if (t === "FLOW" && Array.isArray(item.stages) && item.stages.length) return flowSvg(item.stages);
  if ((t === "DES" || t === "DDES") && Array.isArray(item.components) && item.components.length) {
    const names = item.components.map(c => c.name);
    const edges = item.components.flatMap((c, i) => (c.depends_on || [])
      .filter(d => names.includes(d)).map(d => ({from: i, to: names.indexOf(d), label: "依存"})));
    return componentSvg(names, edges);
  }
  if (t === "IF" && Array.isArray(item.participants) && item.participants.length >= 2) {
    const names = item.participants.map(p => p.system + (p.role ? `（${p.role}）` : ""));
    return graphSvg(names, [{from: 0, to: 1, label: itemName(item)}]);
  }
  if (t === "JOB") {
    const graph = jobGraph();
    const target = graph.keys.indexOf(item.id);
    const incident = graph.edges.filter(e => e.from === target || e.to === target);
    if (!incident.length) return "";
    // Use the global longest-path layers (#660): cycles share
    // a layer and dependencies that skip layers use solid lanes.
    const {layer} = layeredLayers(graph.nodes, graph.edges, -1, true);
    const indices = [...new Set(incident.flatMap(e => [e.from, e.to]))];
    const edges = incident.map(e => ({from: indices.indexOf(e.from),
      to: indices.indexOf(e.to), label: e.label}));
    return layeredSvg(indices.map(i => graph.nodes[i]), edges, -1, true, false,
      indices.map(i => layer[i]));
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

// layout is one mapping (the original single-figure form) or a list of
// mappings, one per state ({state, file, binding}); normalize to a list
function layoutEntries(v) {
  const entries = Array.isArray(v) ? v : [v];
  return entries.filter(e => e && typeof e === "object" && e.file);
}
function layoutHtml(v) {
  return layoutEntries(v).map(e => {
    const state = typeof e.state === "string" && e.state.trim() ? e.state.trim() : "";
    return (state ? `<p class="body"><strong>${esc(state)}</strong></p>` : "")
      + imageHtml(e.file)
      + (e.binding ? `<p class="body">拘束範囲${state ? `（${esc(state)}）` : ""}: ${esc(e.binding)}</p>` : "");
  }).join("");
}
let _figureSeq = 0;
// The same figure (or figures copied from one another) can be embedded
// several times on one page; give each embedding its own id namespace
// so url(#...) references stay inside their own figure.
function namespaceSvg(svg) {
  const ids = [...svg.matchAll(/\\bid="([^"]+)"/g)].map(m => m[1]);
  if (!ids.length) return svg;
  const ns = `fig${++_figureSeq}-`;
  let out = svg;
  for (const id of [...new Set(ids)]) {
    const escId = id.replace(/[.*+?^${}()|[\\]\\\\]/g, "\\$&");
    out = out.replace(new RegExp(`\\\\bid="${escId}"`, "g"), `id="${ns}${id}"`)
             .replace(new RegExp(`url\\\\(#${escId}\\\\)`, "g"), `url(#${ns}${id})`)
             .replace(new RegExp(`href="#${escId}"`, "g"), `href="#${ns}${id}"`)
             .replace(new RegExp(`href='#${escId}'`, "g"), `href='#${ns}${id}'`)
             .replace(new RegExp(`url\\\\('#${escId}'\\\\)`, "g"), `url('#${ns}${id}')`)
             .replace(new RegExp(`url\\\\(\"#${escId}\"\\\\)`, "g"), `url(\"#${ns}${id}\")`);
  }
  return out;
}
function imageHtml(path) {
  const asset = DATA.assets && (DATA.assets[path] || DATA.assets["_project/" + path]);
  if (!asset) return "";
  if (asset.trimStart().startsWith("<")) return figureBlock(`<div class="figure-svg">${namespaceSvg(asset)}</div>`);
  return figureBlock(`<div class="figure-wrap"><img class="figure" src="${asset}" alt="${esc(path)}"></div>`);
}

function linkChips(ids) {
  return (ids || []).filter(id => byId[id]).map(id => itemLink(byId[id])).join("");
}

// Registry references (#580): an item page expands the registry
// content it references (a parameter's value and unit, an error's
// message, ...) from the registry itself, never from a copy typed
// into the item, and the key links to that definition on the
// registry page (#_registry/<registry>/<key>), where the row is
// highlighted. Columns mirror the generated Markdown tables.
const REG_KEY = {glossary:["terms","term"],params:["parameters","name"],errors:["errors","code"],logs:["logs","event"],systems:["systems","system_id"],metrics:["metrics","name"],calendars:["calendars","calendar_id"],design:["tokens","name"],notifications:["notifications","event"]};
const REG_REF = {
  uses_params:{registry:"params",cols:[["name","名前"],["value","値"],["unit","単位"],["description","説明"]]},
  error_codes:{registry:"errors",cols:[["code","コード"],["description","説明"],["message","メッセージ"],["http_status","HTTP状態"],["severity","重要度"],["handling","対応"]]},
  log_events:{registry:"logs",cols:[["event","イベント"],["description","説明"],["message","メッセージ"],["level","レベル"],["fields","記録項目"],["retention","保持期間"],["audit","監査"]]},
  metric_events:{registry:"metrics",cols:[["name","名前"],["meaning","業務上の意味"],["trigger","発火条件"],["source","発生元"],["properties","属性"],["counting","重複時の数え方"]]},
  notification_events:{registry:"notifications",cols:[["event","イベント"],["description","説明"],["channel","送信先"],["subject","件名"],["message","文面"],["fields","埋め込み項目"]]},
};
function registryRows(name) {
  const section = (REG_KEY[name] || [])[0];
  const rows = DATA.registries[name]?.[section];
  return Array.isArray(rows) ? rows.filter(r => r && typeof r === "object") : [];
}
function registryEntry(name, key) {
  const keyField = (REG_KEY[name] || [])[1];
  return registryRows(name).find(r => String(r[keyField]) === String(key));
}
const registryHref = (name, key) => `#_registry/${name}/${encodeURIComponent(key)}`;
function regCell(v, field) {
  // Only the log audit column reads a boolean as 対象; a
  // parameter value may itself be a boolean or a mapping (the
  // registry schema allows any YAML value), so other columns go
  // through valueHtml like the registry page does.
  if (field === "audit") return v ? "対象" : "";
  if (Array.isArray(v) && v.every(x => x === null || typeof x !== "object"))
    return esc(v.join("、"));
  return valueHtml(v, field);
}
function regRefHtml(field, keys) {
  const spec = REG_REF[field];
  if (!spec || !Array.isArray(keys) || !keys.length || !keys.every(k => typeof k === "string")) return null;
  const entries = keys.map(k => registryEntry(spec.registry, k));
  // A key missing from the registry falls back to the plain list
  // of names, as in the generated Markdown.
  if (entries.some(e => !e)) return null;
  const head = spec.cols.map(([, l]) => `<th>${esc(l)}</th>`).join("");
  const rows = entries.map((e, i) => "<tr>" + spec.cols.map(([f, l], j) =>
    j === 0 ? `<td data-label="${esc(l)}"><a href="${registryHref(spec.registry, keys[i])}">${esc(keys[i])}</a></td>`
            : `<td data-label="${esc(l)}"${f === "message" ? ' class="multiline"' : ""}>${regCell(e[f], f)}</td>`).join("") + "</tr>").join("");
  // Parameters are looked up by value, so they stay a comparison
  // table; errors, log events and metric events are mostly
  // explanation, so they stack on a phone (#582).
  return tableHtml(field === "uses_params" ? "table-compare" : "table-stack", head, rows);
}
function calendarRefHtml(ref) {
  const rows = registryRows("calendars").filter(r => String(r.calendar_id) === String(ref));
  if (!rows.length) return null;
  if (rows.length === 1) {
    const name = rows[0].name && String(rows[0].name) !== String(ref) ? `（${esc(rows[0].name)}）` : "";
    return `<p class="body"><a href="${registryHref("calendars", ref)}">${esc(ref)}</a>${name}</p>`;
  }
  // calendar_ref carries the id only, so show every version with
  // its period, each linked to its own definition row, instead of
  // silently picking the first row in file order. The link names
  // the definition by its ordinal among the rows with that id, in
  // its own route segment (#_registry/calendars/<id>/<n>),
  // because a version may be a number or a string and 1 and "1"
  // are different versions, and an id may itself contain "@".
  const parts = rows.map((r, i) => {
    const label = r.name ? String(r.name) : String(ref);
    const bits = [];
    if (r.version && !label.includes(String(r.version))) bits.push(`${r.version}版`);
    if (r.valid_from || r.valid_to) bits.push(`${r.valid_from ?? ""}〜${r.valid_to ?? ""}`);
    return `<a href="#_registry/calendars/${encodeURIComponent(ref)}/${i + 1}">${esc(label)}</a>`
      + (bits.length ? `（${esc(bits.join("、"))}）` : "");
  });
  return `<p class="body"><a href="${registryHref("calendars", ref)}">${esc(ref)}</a>（${parts.join("／")}）</p>`;
}
// Glossary terms (and aliases) in the description and rationale
// link to the term's definition at their first occurrence on the
// page, mirroring the generated Markdown; a match flanked by
// katakana is part of a compound word and is left alone.
const GLOSS_TERMS = (() => {
  const map = new Map();
  for (const t of registryRows("glossary")) {
    if (!t.term) continue;
    for (const w of [t.term, ...(Array.isArray(t.aliases) ? t.aliases : [])])
      if (w && !map.has(String(w))) map.set(String(w), String(t.term));
  }
  return [...map.entries()].sort((a, b) => b[0].length - a[0].length);
})();
function glossHtml(text, used) {
  if (!GLOSS_TERMS.length) return esc(text);
  // Match on the raw text and escape each piece afterwards:
  // matching the escaped text would link inside an entity such
  // as &lt; when a term like "lt" is registered. An ASCII word
  // character on either side means the match is part of a longer
  // word (ID inside UUID) and is left alone, as is a katakana
  // neighbour (a compound word), mirroring the Markdown guard.
  const byWord = new Map(GLOSS_TERMS);
  const pat = new RegExp("(?<![ァ-ヶー・A-Za-z0-9_])("
    + [...byWord.keys()].map(w => w.replace(/[.*+?^${}()|[\\]\\\\]/g, "\\\\$&")).join("|")
    + ")(?![ァ-ヶー・A-Za-z0-9_])", "g");
  let out = "", last = 0;
  for (const m of String(text).matchAll(pat)) {
    out += esc(String(text).slice(last, m.index));
    if (used.has(m[0])) {
      out += esc(m[0]);
    } else {
      used.add(m[0]);
      out += `<a href="${registryHref("glossary", byWord.get(m[0]))}">${esc(m[0])}</a>`;
    }
    last = m.index + m[0].length;
  }
  return out + esc(String(text).slice(last));
}

// Sections of an item page (#581): the page is built as a list
// of sections first, so the page contents list, the direct
// section links (#<item id>/<field>) and the search results all
// name the same sections in the same order as the page itself.
// Each section carries the plain text a reader sees in it, for
// the search excerpt; registry references carry the expanded
// registry content, not just the referenced keys.
function flattenText(v, parent, ctx) {
  if (v === null || v === undefined || v === "") return "";
  if (typeof v === "boolean") return v ? "はい" : "いいえ";
  if (typeof v !== "object") {
    // Both the displayed Japanese and the raw code are
    // searchable (#600): 承認済み and approved alike.
    const shown = valueLabel(parent, v, ctx);
    return shown === v ? String(v) : `${v} ${shown}`;
  }
  if (Array.isArray(v))
    return v.map(x => flattenText(x, parent, ctx)).filter(Boolean).join(" ");
  return Object.entries(v)
    .map(([k, x]) => flattenText(x, k, parent)).filter(Boolean).join(" ");
}
const cleanText = text => String(text ?? "").replace(/\\s+/g, " ").trim();
// The keys a section's value is built from, with their Japanese
// labels: searching a YAML field name (required) or the column
// heading it renders as (必須) must keep finding the section,
// as the previous whole-item search did (#581 review).
function flattenKeys(v, item, parent) {
  if (!v || typeof v !== "object") return "";
  if (Array.isArray(v)) return v.map(x => flattenKeys(x, item, parent)).filter(Boolean).join(" ");
  return Object.entries(v).map(([k, x]) =>
    // the number column exists only at render time (584), so its
    // heading joins the search terms here, nested steps included
    `${k} ${label(k, item, parent)}${k === "steps" && numberedSteps(x) ? " 番号" : ""} ${flattenKeys(x, item, k)}`).join(" ");
}
function sectionText(item, k, v) {
  const spec = REG_REF[k];
  if (spec && Array.isArray(v) && v.every(x => typeof x === "string")) {
    const entries = v.map(key => registryEntry(spec.registry, key));
    if (entries.every(e => e))
      // The displayed cells, word for word: the log audit
      // column reads 対象, not the raw boolean.
      return cleanText(entries.map((e, i) =>
        [v[i], ...spec.cols.slice(1).map(([f]) =>
          f === "audit" ? (e[f] ? "対象" : "")
          : Array.isArray(e[f]) && e[f].every(x => x === null || typeof x !== "object")
            ? e[f].join("、") : flattenText(e[f]))].join(" ")).join(" "));
  }
  if (k === "calendar_ref" && typeof v === "string") {
    const rows = registryRows("calendars").filter(r => String(r.calendar_id) === v);
    if (rows.length === 1) {
      const name = rows[0].name && String(rows[0].name) !== v ? `（${rows[0].name}）` : "";
      return cleanText(`${v}${name}`);
    }
    if (rows.length > 1) {
      const parts = rows.map(r => {
        const label = r.name ? String(r.name) : v;
        const bits = [];
        if (r.version && !label.includes(String(r.version))) bits.push(`${r.version}版`);
        if (r.valid_from || r.valid_to) bits.push(`${r.valid_from ?? ""}〜${r.valid_to ?? ""}`);
        return label + (bits.length ? `（${bits.join("、")}）` : "");
      });
      return cleanText(`${v}（${parts.join("／")}）`);
    }
  }
  if (k === "layout" && v && (v.file || Array.isArray(v))) {
    // The embedded layout SVGs' labels are displayed text too.
    const drawn = layoutEntries(v).map(e => {
      const asset = DATA.assets && (DATA.assets[e.file] || DATA.assets["_project/" + e.file]);
      return asset && asset.trimStart().startsWith("<") ? diagramText(asset) : "";
    }).join(" ");
    return cleanText(`${drawn} ${flattenText(v)}`);
  }
  if ((k === "rules" || k === "screen_rules") && v && typeof v === "object" && !Array.isArray(v)) {
    const groups = k === "screen_rules" ? SCREEN_RULE_GROUP : RULE_GROUP;
    return cleanText(Object.entries(v).map(([group, list]) =>
      `${groups[group] || group} ${flattenText(list)}`).join(" "));
  }
  return cleanText(flattenText(v, k));
}
const sectionHref = (item, key) => `#${esc(item.id)}/${encodeURIComponent(key)}`;
// The labels drawn in a diagram, as displayed: strip the SVG
// markup and undo the escaping, so a label like 失敗回数 >= 5
// is searchable as written, not as &gt;.
// Text runs inside one <text> join without a gap (a styled
// <tspan> is still the same label); labels are separated.
const diagramText = diagram => cleanText(diagram
  .replace(/<button[^>]*>.*?<\\/button>/g, " ")
  .replace(/<\\/(text|title)>/g, " ").replace(/<[^>]*>/g, "")
  .replace(/&lt;/g, "<").replace(/&gt;/g, ">")
  .replace(/&quot;/g, '"').replace(/&#39;/g, "'")
  .replace(/&amp;/g, "&"));
// A registry-reference section renders a table whose columns
// come from the registry, not from the item value, so its
// column names are search terms of their own.
function sectionTerms(item, k, v) {
  let terms = `${k} ${flattenKeys(v, item, k)}`;
  if (k === "steps" && numberedSteps(v)) terms += " 番号";
  const spec = REG_REF[k];
  if (spec && Array.isArray(v) && v.every(x => typeof x === "string")
      && v.every(key => registryEntry(spec.registry, key)))
    terms += " " + spec.cols.map(([f, l]) => `${f} ${l}`).join(" ");
  return cleanText(terms);
}

const _sectionsCache = new Map();
function itemSections(item) {
  // Cached: the search box asks for every item's sections on
  // each keystroke, and the data never changes while viewing.
  if (_sectionsCache.has(item.id)) return _sectionsCache.get(item.id);
  const sections = [];
  const metaRows = META_ORDER.filter(k => k in item && item[k] !== null && item[k] !== "" && !(Array.isArray(item[k]) && !item[k].length));
  if (metaRows.length) {
    sections.push({key: "_basic", label: "基本情報",
      html: `<details><summary style="cursor:pointer;font-size:15px;font-weight:700;border-left:4px solid var(--accent);padding-left:9px">基本情報</summary><dl class="kv" style="margin-top:12px">`
        + metaRows.map(k => `<dt>${esc(label(k, item))}</dt><dd>${valueHtml(item[k], k)}</dd>`).join("") + `</dl></details>`,
      text: cleanText(metaRows.map(k => `${label(k, item)} ${flattenText(item[k], k)}`).join(" ")),
      terms: cleanText(metaRows.map(k => `${k} ${flattenKeys(item[k], item, k)}`).join(" "))});
  }
  const diagram = diagramFor(item);
  const diagramField = DIAGRAM_FIELD[prefix(item.id)];
  let diagramDone = false;
  const usedTerms = new Set();
  const order = [...FIELD_HEAD, ...(FIELD_ORDER[prefix(item.id)] || FIELD_ORDER_DEFAULT), ...FIELD_TAIL];
  const rank = Object.fromEntries(order.map((k, i) => [k, i]));
  const keys = Object.keys(item).sort((a, b) => {
    const ga = a in rank ? (FIELD_TAIL.includes(a) ? 2 : 0) : 1;
    const gb = b in rank ? (FIELD_TAIL.includes(b) ? 2 : 0) : 1;
    return ga - gb || (rank[a] ?? 0) - (rank[b] ?? 0) || a.localeCompare(b);
  });
  for (const k of keys) {
    if (HIDDEN.has(k) || META.has(k)) continue;
    if (prefix(item.id) === "SPEC" && k === "examples") continue;  // abolished field (#624)
    if (k === "summary" && item.description) continue;
    const v = item[k];
    if (v === null || v === "" || (Array.isArray(v) && !v.length)) continue;
    if (diagram && !diagramDone && k === diagramField) {
      sections.push({key: "_diagram", label: "図", html: diagram,
        text: diagramText(diagram)});
      diagramDone = true;
    }
    const body = k === "rules" ? rulesHtml(v)
      : k === "screen_rules" ? rulesHtml(v, SCREEN_RULE_GROUP)
      : REG_REF[k] ? (regRefHtml(k, v) ?? valueHtml(v, k))
      : k === "calendar_ref" && typeof v === "string" ? (calendarRefHtml(v) ?? `<p class="body">${esc(v)}</p>`)
      : k === "layout" && v && (v.file || Array.isArray(v)) ? layoutHtml(v)
      : (typeof v === "string"
          ? `<p class="body">${k === "description" || k === "rationale" ? glossHtml(v, usedTerms) : esc(valueLabel(k, v))}</p>`
          : valueHtml(v, k));
    if (body) {
      sections.push({key: k, label: label(k, item), html: body,
        text: sectionText(item, k, v),
        terms: sectionTerms(item, k, v)});
    }
  }
  if (diagram && !diagramDone)
    sections.push({key: "_diagram", label: "図", html: diagram,
      text: diagramText(diagram)});
  const up = linkChips(item.links?.upstream), down = linkChips(item.links?.downstream);
  if (up || down) {
    let body = "";
    if (up) body += `<p>上位</p><div class="links">${up}</div>`;
    if (down) body += `<p>下位</p><div class="links">${down}</div>`;
    const names = [...(item.links?.upstream || []), ...(item.links?.downstream || [])]
      .filter(id => byId[id]).map(id => itemName(byId[id]));
    sections.push({key: "_relations", label: "関係", html: body,
      text: cleanText(names.join(" ")),
      terms: cleanText(`${up ? "links upstream 上位" : ""} ${down ? "links downstream 下位" : ""}`)});
  }
  _sectionsCache.set(item.id, sections);
  return sections;
}

// A long page (eight or more sections, the same line as the
// generated Markdown contents list) gets a collapsible page
// contents list; a short page is quicker to scan by its
// headings. Every section heading also carries its own direct
// link, so a section can be pointed at from a search result,
// the contents list, or a copied link alike.
const PAGE_TOC_MIN = 8;
// Previous/next reading order (#668): the menu/home type order,
// ID order within a type, across all items so a reader can walk
// the whole specification; the label names the neighbour's type
// so a type boundary is visible. Unknown prefixes follow,
// grouped by prefix. The generated Markdown uses the same order.
const readingOrder = (() => {
  const groups = {};
  for (const i of items) (groups[prefix(i.id)] ||= []).push(i);
  const types = [...TYPE_ORDER.filter(t => groups[t]),
    ...Object.keys(groups).filter(t => !TYPE_ORDER.includes(t)).sort()];
  return types.flatMap(t => groups[t].slice().sort((a, b) => a.id.localeCompare(b.id)));
})();
function prevNextNav(item, foot) {
  const at = readingOrder.indexOf(item);
  if (at < 0 || readingOrder.length < 2) return "";
  const link = (other, cls, arrow, word) =>
    `<a class="${cls}" href="#${esc(other.id)}"><span class="pn-dir">${arrow} ${word}の仕様書（${esc(TYPE_LABEL[prefix(other.id)] || prefix(other.id))}）</span>${esc(itemName(other))}</a>`;
  const prev = at > 0 ? link(readingOrder[at - 1], "pn-prev", "←", "前") : "";
  const next = at + 1 < readingOrder.length
    ? link(readingOrder[at + 1], "pn-next", "→", "次") : "";
  return `<div class="prev-next${foot ? " foot" : ""}" aria-label="前後の仕様書">${prev}${next}</div>`;
}
function itemPage(item, targetKey) {
  let h = `<div class="card">
    <span class="badge">${esc(item.id)}</span><span class="badge">${esc(TYPE_LABEL[prefix(item.id)] || item.type || "")}</span><span class="badge ${esc(item.status || "")}">${esc(statusJa(item.status))}</span>
    <h2 class="title">${esc(item.title || "")}</h2>`;
  // An identification line at the top of the item (#585), so a
  // printed page says on its own which project and item it is,
  // at what version and state, instead of scattering that over
  // the badges and the collapsed basic information. Missing
  // values are left out. The print-scope note (print CSS only)
  // keeps the current item from being read as the whole spec.
  const proj = (DATA.project && DATA.project.project) || {};
  const pname = [proj.title, proj.name].find(v =>
    (typeof v === "string" || typeof v === "number") && String(v).trim());
  const ident = [];
  if (pname !== undefined) ident.push(esc(String(pname).trim()));
  ident.push(`ID: ${esc(item.id)}`);
  if (item.version !== null && item.version !== undefined && item.version !== "")
    ident.push(`版: ${esc(item.version)}`);
  if (item.updated) ident.push(`更新日: ${esc(item.updated)}`);
  if (item.status) {
    const st = statusJa(item.status);
    ident.push(`状態: ${esc(st === item.status ? st : `${st}（${item.status}）`)}`);
  }
  h += `<p class="item-ident">識別: ${ident.join("｜")}</p>`
    + `<p class="print-scope">印刷対象は現在の項目のみで、全仕様ではありません。</p>`;
  // The summary reads as the page's lead line when a
  // description exists (without one it is its own section), so
  // a search excerpt from the summary is readable on landing.
  if (item.summary && item.description && item.summary !== item.title)
    h += `<p class="summary-lead">${esc(item.summary)}</p>`;
  h += prevNextNav(item, false);
  const sections = itemSections(item);
  if (sections.length >= PAGE_TOC_MIN) {
    h += `<details class="page-toc"><summary>このページの目次</summary><ul>`
      + sections.map(sec => `<li><a href="${sectionHref(item, sec.key)}">${esc(sec.label)}</a></li>`).join("")
      + `</ul></details>`;
  }
  for (const sec of sections) {
    const anchor = `<a class="section-anchor" href="${sectionHref(item, sec.key)}" title="${esc(sec.label)}へのリンク" aria-label="${esc(sec.label)}へのリンク">#</a>`;
    const heading = sec.key === "_basic" ? "" : `<h3>${esc(sec.label)}</h3>`;
    h += `<section data-section="${esc(sec.key)}"${sec.key === targetKey ? ' class="section-target"' : ""}>${anchor}${heading}${sec.html}</section>`;
  }
  h += prevNextNav(item, true);
  return h + "</div>";
}

// Search (#581): a hit names the section that matched and shows
// a short excerpt around the match, and the result links to
// that section, so the reader lands on the matched place
// instead of opening the page and searching again. Section
// names are searched too, so 「例外」 finds the 例外処理 section
// even when its text does not repeat the word.
function searchMatches(item, q) {
  const pat = new RegExp(q.replace(/[.*+?^${}()|[\\]\\\\]/g, "\\\\$&"), "i");
  const candidates = [
    {key: "", label: "タイトル",
     text: cleanText(`${item.id} ${item.title || ""} ${TYPE_LABEL[prefix(item.id)] || item.type || ""} ${item.status || ""} ${statusJa(item.status)}`),
     terms: cleanText(`${item.type || ""} id title type status`)},
    // The summary is not rendered when a description exists, so
    // its match is shown as an item-level 要約 result: the
    // excerpt must not promise wording the landing page lacks.
    ...(item.summary && item.description
      ? [{key: "", label: "要約", text: cleanText(item.summary), terms: "summary"}]
      : []),
    ...itemSections(item),
  ];
  const matches = [];
  for (const sec of candidates) {
    const m = pat.exec(sec.text);
    if (!m && !pat.test(sec.label) && !(sec.terms && pat.test(sec.terms))) continue;
    let excerpt;
    if (m) {
      const start = Math.max(0, m.index - 24);
      const end = Math.min(sec.text.length, m.index + m[0].length + 36);
      excerpt = (start > 0 ? "…" : "") + esc(sec.text.slice(start, m.index))
        + `<mark>${esc(m[0])}</mark>` + esc(sec.text.slice(m.index + m[0].length, end))
        + (end < sec.text.length ? "…" : "");
    } else {
      // Matched by a field or column name, not by the text: name
      // it in the excerpt, so the result shows why it matched.
      const tm = pat.test(sec.label) ? null
        : (sec.terms ? pat.exec(sec.terms) : null);
      excerpt = (tm ? `<mark>${esc(tm[0])}</mark>：` : "")
        + esc(sec.text.slice(0, 60)) + (sec.text.length > 60 ? "…" : "");
    }
    const lm = pat.exec(sec.label);
    const labelHtml = lm
      ? esc(sec.label.slice(0, lm.index)) + `<mark>${esc(lm[0])}</mark>`
        + esc(sec.label.slice(lm.index + lm[0].length))
      : esc(sec.label);
    matches.push({key: sec.key, label: sec.label, labelHtml, excerpt});
  }
  // Anything the previous whole-item search found that belongs
  // to no rendered section (a hidden field such as link_types)
  // still lists the item, as an item-level result.
  if (!matches.length && pat.test(JSON.stringify(item))) {
    const text = cleanText(item.summary || item.description || item.title || "");
    matches.push({key: "", label: "項目全体", labelHtml: "項目全体",
      excerpt: esc(text.slice(0, 60)) + (text.length > 60 ? "…" : "")});
  }
  return matches;
}

function homePage() {
  const p = DATA.project.project || {};
  let h = `<div class="card"><h2 class="title">${esc(p.title || "")}</h2>`;
  if (p.overview_image) h += `<section>${imageHtml(p.overview_image)}</section>`;
  for (const k of ["description","background","purpose","scope","out_of_scope"]) {
    if (p[k]) h += `<section><h3>${esc({description:"説明",background:"背景",purpose:"目的",scope:"対象範囲",out_of_scope:"対象外"}[k])}</h3><p class="body">${esc(p[k])}</p></section>`;
  }
  h += `</div>`;
  // Purpose-based entrances picked by the project (#583): a short
  // list above the type groups, linking to existing item pages.
  const starts = (DATA.project.reading_start || []).filter(e => e && byId[e.target]);
  if (starts.length) {
    h += `<section><h3 style="border-left:4px solid var(--accent);padding-left:9px">読み始め</h3><div class="grid">`;
    h += starts.map(e => `<a class="tile" href="#${esc(e.target)}"><div class="t">${esc(e.label)}</div><div class="s">${esc(itemName(byId[e.target]))}</div></a>`).join("");
    h += `</div></section>`;
  }
  const groups = {};
  for (const i of items) (groups[prefix(i.id)] ||= []).push(i);
  // Card/list switch (#647) above the type groups. Search and
  // the status filter narrow the menu only, so the home list
  // always shows every item in either view.
  if (items.length) {
    h += `<div class="home-switch" role="group" aria-label="一覧の表示切替">`
      + [["card", "カード"], ["list", "リスト"]].map(([v, label]) =>
          `<button type="button" data-home-view="${v}" class="${homeView === v ? "on" : ""}" aria-pressed="${homeView === v}">${label}</button>`).join("")
      + `</div>`;
  }
  for (const t of TYPE_ORDER) {
    if (!groups[t]) continue;
    const list = groups[t].slice().sort((a, b) => a.id.localeCompare(b.id));
    const head = `<section><h3 style="border-left:4px solid var(--accent);padding-left:9px">${esc(TYPE_LABEL[t])}（${list.length}件）</h3>`;
    if (homeView === "list") {
      h += head + `<div class="home-list">`;
      h += list.map(i => `<a class="home-row" href="#${esc(i.id)}"><span class="badge ${esc(i.status || "")}">${esc(statusJa(i.status))}</span><span class="rt">${esc(itemTitle(i) || i.id)}</span><span class="rid">${esc(i.id)}</span><span class="rs" title="${esc(i.summary || i.description || "")}">${esc(i.summary || i.description || "")}</span></a>`).join("");
    } else {
      h += head + `<div class="grid">`;
      h += list.map(i => `<a class="tile" href="#${esc(i.id)}"><span class="badge ${esc(i.status || "")}">${esc(statusJa(i.status))}</span><div class="t">${esc(itemName(i))}</div><div class="s" title="${esc(i.summary || i.description || "")}">${esc(i.summary || i.description || "")}</div></a>`).join("");
    }
    h += `</div></section>`;
  }
  return h;
}

const REGISTRY_LABEL = {glossary:"用語集",params:"共通パラメータ",errors:"エラー一覧",logs:"ログイベント",systems:"システム一覧",metrics:"計測イベント",calendars:"カレンダー",design:"デザイントークン",notifications:"通知一覧"};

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
    (screenGraph().edges.length
      ? `<a href="#_screens" data-id="_screens">画面遷移図</a>` : "") +
    (changes.length || changesBroken.length
      ? `<a href="#_changes" data-id="_changes">変更提案（${changes.length}件）</a>` : "") +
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

// Test coverage is classified by the statuses of the connected TEST
// items, the same four-way判定 as validate and checkup (#578): an
// approved TEST exists (承認済みあり), only draft/review TESTs exist
// (下書きのみ; review counts as draft here), only deprecated TESTs
// exist (廃止済みのみ), or no TEST is connected (TEST未接続). A
// deprecated TEST never counts as reached.
function testCoverage(tests) {
  if (tests.some(t => t.status === "approved")) return ["ok", "承認済みあり"];
  if (tests.some(t => t.status !== "deprecated")) return ["warn", "下書きのみ"];
  if (tests.length) return ["ng", "廃止済みのみ"];
  return ["ng", "TEST未接続"];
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
      .filter(id => byId[id] && prefix(id) === "TEST")));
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
    const state = testCoverage(tests);
    const isGap = r.status === "approved" && state[1] !== "承認済みあり";
    if (isGap) gaps++;
    return `<tr data-gap="${isGap ? "1" : ""}"><td data-label="要件">${itemLink(r)}</td>`
      + `<td data-label="状態"><span class="badge ${esc(r.status || "")}">${esc(statusJa(r.status))}</span></td>`
      + `<td data-label="仕様">${cell(specs)}</td><td data-label="テスト仕様">${tests.length ? tests.map(t => `${itemLink(t)} <span class="badge ${esc(t.status || "")}">${esc(statusJa(t.status))}</span>`).join("<br>") : "—"}</td><td data-label="その他の下流">${othersCell}</td>`
      + `<td data-label="判定"><span class="badge" style="background:var(--${state[0]}-bg);color:var(--${state[0]})">${state[1]}</span></td></tr>`;
  }).join("");
  if (!reqs.length) return `<div class="card"><span class="badge">プロジェクト共通</span><h2 class="title">トレーサビリティ</h2><p class="body">要件がまだありません。</p></div>`;
  return `<div class="card"><span class="badge">プロジェクト共通</span><h2 class="title">トレーサビリティ</h2>`
    + graphSection(reqs)
    + `<h3>対応表</h3>`
    + `<p class="body">要件ごとに、仕様（機能仕様・画面仕様・業務フロー）と、その直接の下流にあるテスト仕様を示します。その他の下流は件数で示し、押すとIDが見えます。判定はテスト仕様の状態で分けます。承認済みのテストがあるものは「承認済みあり」、下書き・レビュー中のテストしかないものは「下書きのみ」、廃止済みのテストしかないものは「廃止済みのみ」、テストがつながっていないものは「TEST未接続」です。廃止済みのテストは到達として数えません。承認済みTESTが無い承認済み要件は ${gaps}件です。</p>`
    + `<p class="no-print" style="margin:12px 0"><label><input type="checkbox" id="gap-only"> 承認済みTESTが無い承認済み要件だけ表示</label></p>`
    + tableHtml("table-compare", "<th>要件</th><th>状態</th><th>仕様</th><th>テスト仕様</th><th>その他の下流</th><th>判定</th>", rows) + "</div>";
}

// Confirmation digest (#547): the entry point for approval and
// confirmation moments, assembled mechanically from the source
// of truth. Nothing here is written by an AI at build time; the
// three-line summary is composed from pending requirements'
// summary fields and the pending/open-question counts.
// Digest sections group by type in menu order (#646, #654, #662) so the
// per-type counts are visible at a glance; the grouping is shown
// even for a single type, so the layout does not change shape as
// items are added or cleared.
function digestGrouped(list, renderGroup, countLabel = group => `${group.length}件`) {
  const groups = Object.create(null);
  for (const i of list) (groups[prefix(i.id)] ||= []).push(i);
  const types = [...TYPE_ORDER.filter(t => groups[t]),
    ...Object.keys(groups).filter(t => !TYPE_ORDER.includes(t)).sort()];
  return types.map(t => `<h4>${esc(TYPE_ORDER.includes(t) ? TYPE_LABEL[t] : t)}（${countLabel(groups[t])}）</h4>`
    + renderGroup(groups[t])).join("");
}
function digestGroupedList(list, renderItem) {
  return digestGrouped(list, group => "<ul>" + group.map(renderItem).join("") + "</ul>");
}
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
  if (changed.length) lines.push(`承認後に意味が変わった項目が${changed.length}件あります。承認済みの変更提案の差分どおりの反映か確認してください。`);
  let h = head + `<section><h3>まずここだけ</h3><p class="body">${lines.map(esc).join("<br>")}</p></section>`;
  // 決まったこと: what the pending items propose, grouped by
  // type like the changed list below (#654).
  h += `<section><h3>決まったこと</h3>`;
  h += pending.length
    ? digestGroupedList(pending, i => `<li>${itemLink(i)}${i.summary && i.summary !== i.title ? ` — ${esc(i.summary)}` : ""}</li>`)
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
  // Count questions rather than items to match the section total (#662).
  h += `<section><h3>⚠ 未決事項（${qCount}件）</h3>`;
  h += qCount
    ? digestGrouped(questioned, group => group.map(i => `<p style="margin:10px 0 4px">${itemLink(i)}</p><ul>`
        + i.open_questions.map(q => `<li>${esc(q)}</li>`).join("") + "</ul>").join(""),
        group => `未決事項${group.reduce((n, i) => n + i.open_questions.length, 0)}件`)
    : `<p class="body">未決事項はありません。</p>`;
  h += `</section>`;
  // 承認後に変わった項目: approved items whose meaning no longer
  // matches the approved_hash recorded at approval (#560).
  h += `<section><h3>⚠ 承認後に変わった項目（${changed.length}件）</h3>`;
  if (changed.length) {
    h += `<p class="body">承認時に記録したハッシュ（approved_hash）と現在の内容が食い違う項目です。承認済みの変更提案の差分どおりの反映であれば、反映後の仕様レビューで範囲内と確認してから、承認者と承認日を更新し、再承認なしで記録し直し、緊急修正の追いつかせであれば事後承認を得てから承認者と承認日を更新して記録し直し、そうでなければ変更提案を更新する（まだ何も反映していないか、反映した分を戻した場合に限る）か、追加の差分は別の変更提案として承認を得るか、超過分を取り消してから記録し直してください。</p>`;
    h += digestGroupedList(changed, i => `<li>${itemLink(i)}</li>`);
  } else {
    h += `<p class="body">承認後に変わった項目はありません。</p>`;
  }
  h += `</section>`;
  // 承認対象と影響範囲: downstream, suspect flags and coverage
  // gaps, all judged from links and fields in the source.
  if (pending.length) {
    const renderRow = i => {
      const down = (i.links?.downstream || []).filter(id => byId[id]);
      const notes = [];
      if (Array.isArray(i.suspect) && i.suspect.length)
        notes.push("要再確認の印（suspect）が付いています");
      if (Array.isArray(i.open_questions) && i.open_questions.length)
        notes.push("未決事項が残っているため承認対象から外れます");
      if (prefix(i.id) === "REQ") {
        const specs = downstreamClosure(i)
          .filter(x => ["SPEC", "SCR", "FLOW"].includes(prefix(x.id)) && x.status !== "deprecated");
        const tests = [...new Set([i, ...specs].flatMap(sp => (sp.links?.downstream || [])
          .filter(id => byId[id] && prefix(id) === "TEST")))].map(id => byId[id]);
        const coverage = testCoverage(tests)[1];
        if (coverage !== "承認済みあり") notes.push(`仕様直下のテスト到達は「${coverage}」です（カバーの欠け）`);
      } else if (["SPEC", "SCR", "FLOW"].includes(prefix(i.id))) {
        // Transitive, like validate/checkup: a TEST reached through
        // design or a job still counts for the specification itself.
        // (The REQ branch above keeps the matrix's spec-direct scope,
        // because a TEST under design verifies the design, not the
        // requirement; #541.)
        const tests = downstreamClosure(i).filter(x => prefix(x.id) === "TEST");
        const coverage = testCoverage(tests)[1];
        if (coverage !== "承認済みあり") notes.push(`テスト到達は「${coverage}」です（カバーの欠け）`);
      }
      return `<tr><td data-label="項目">${itemLink(i)}</td>`
        + `<td data-label="状態"><span class="badge ${esc(i.status || "")}">${esc(statusJa(i.status))}</span></td>`
        + `<td data-label="下流">${down.length ? down.map(id => itemLink(byId[id])).join("<br>") : "なし"}</td>`
        + `<td data-label="確認ポイント">${notes.length ? notes.map(esc).join("<br>") : "—"}</td></tr>`;
    };
    // Keep each type independently scrollable on narrow screens (#662);
    // enhanceTables shows a hint only for tables that overflow.
    h += `<section><h3>承認対象と影響範囲</h3>`
      + digestGrouped(pending, group => tableHtml("table-compare",
          "<th>項目</th><th>状態</th><th>下流</th><th>確認ポイント</th>", group.map(renderRow).join("")))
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

// Change proposals (#598): the proposal documents themselves,
// which the confirmation digest does not carry. The list mirrors
// the generated Markdown index; each proposal gets its own page
// (#_changes/<file stem>) with reason, changes, what stays
// unchanged and the impact candidates, linking target items by
// their display name. A proposal that was applied keeps its
// page: the pages are the change history.
const CHANGE_STATUS_JA = {proposed:"提案中", approved:"承認済み", applied:"反映済み", rejected:"却下"};
const CHANGE_KIND_JA = {add:"追加", modify:"変更", deprecate:"廃止"};
const REASON_KIND_JA = {environment_change:"環境変化", operational_learning:"運用で得た知見", definition_correction:"定義の修正"};
const IMPACT_DIRECTION_JA = {upstream:"上流", downstream:"下流", both:"両方向"};
const IMPACT_DISPOSITION_JA = {follow:"追随する", unaffected:"影響なし"};
const changeTitle = p => String(p.change?.title || p.change?.name || p._stem);
const changeHref = p => `#_changes/${encodeURIComponent(p._stem)}`;
const proposalItemCell = id => Object.hasOwn(byId, id) ? itemLink(byId[id]) : esc(id);

function changesPage() {
  let h = `<div class="card"><span class="badge">プロジェクト共通</span><h2 class="title">変更提案</h2>`
    + `<p class="body">生成時点の変更提案は ${changes.length}件です。承認済み仕様を変える提案書の一覧で、反映済みの提案も変更の履歴として残ります。</p>`;
  if (changesBroken.length)
    h += `<section><h3>読み込めなかった提案ファイル</h3><ul>`
      + changesBroken.map(n => `<li>${esc(n)}</li>`).join("") + `</ul></section>`;
  // Group by workflow status so active proposals are easy to find
  // even when the change history grows (#664).
  const groups = new Map(Object.keys(CHANGE_STATUS_JA).map(status => [status, []]));
  groups.set(null, []);
  for (const p of changes) {
    (groups.get(p.change?.status) || groups.get(null)).push(p);
  }
  for (const [status, group] of groups) {
    if (!group.length) continue;
    const label = status === null ? "不明な状態" : CHANGE_STATUS_JA[status];
    const rows = group.map(p => {
      const c = p.change || {};
      const n = (Array.isArray(p.changes) ? p.changes : []).filter(e => e && typeof e === "object").length;
      return `<tr><td data-label="提案"><a href="${changeHref(p)}">${esc(changeTitle(p))}</a></td>`
        + `<td data-label="状態">${esc(status === null ? c.status || "" : label)}</td>`
        + `<td data-label="作成">${esc(c.created || "")}</td>`
        + `<td data-label="変更対象">${n}件</td></tr>`;
    }).join("");
    h += `<section><h3>${esc(label)}（${group.length}件）</h3>`
      + tableHtml("table-compare", "<th>提案</th><th>状態</th><th>作成</th><th>変更対象</th>", rows) + `</section>`;
  }
  return h + "</div>";
}

function changePage(stem) {
  const p = changes.find(x => x._stem === stem);
  if (!p) return changesPage();
  const c = p.change || {};
  let h = `<div class="card"><span class="badge">変更提案</span>`
    + `<span class="badge">${esc(CHANGE_STATUS_JA[c.status] || c.status || "")}</span>`
    + `<h2 class="title">${esc(changeTitle(p))}</h2>`;
  const meta = [["状態", CHANGE_STATUS_JA[c.status] || c.status],
    ["作成", c.created],
    ["承認", c.approved_by ? `${c.approved_by}${c.approved_at ? `（${c.approved_at}）` : ""}` : ""],
    ["理由の種別", REASON_KIND_JA[c.reason_kind] || c.reason_kind],
    ["期限", c.expires_at],
    ["例外の終了", c.waiver_closed_at],
    ["正本", `specs/yaml/_plans/${p._archived ? "archive/" : ""}${p._stem}.change.yaml`]]
    .filter(([, v]) => v !== null && v !== undefined && v !== "");
  h += `<dl class="kv">` + meta.map(([k, v]) => `<dt>${esc(k)}</dt><dd>${esc(v)}</dd>`).join("") + `</dl>`;
  if (c.reason) h += `<section><h3>理由</h3><p class="body">${esc(String(c.reason).trim())}</p></section>`;
  const rows = (Array.isArray(p.changes) ? p.changes : [])
    .filter(e => e && typeof e === "object" && !Array.isArray(e));
  if (rows.length) {
    h += `<section><h3>変更内容</h3>` + tableHtml("table-stack change-table",
      "<th>項目</th><th>種別</th><th>変更前</th><th>変更後</th><th>要約</th>",
      rows.map(e => `<tr><td data-label="項目">${proposalItemCell(String(e.item || ""))}</td>`
        + `<td data-label="種別">${esc(CHANGE_KIND_JA[e.kind] || e.kind || "")}</td>`
        + `<td data-label="変更前">${valueHtml(e.before)}</td>`
        + `<td data-label="変更後">${valueHtml(e.after)}</td>`
        + `<td data-label="要約">${valueHtml(e.summary)}</td></tr>`).join(""))
      + `</section>`;
  }
  let unc = p.unchanged;
  if (unc !== null && unc !== undefined && !Array.isArray(unc)) unc = [unc];
  const uncRows = (unc || []).filter(u => u && typeof u === "object" && !Array.isArray(u));
  const uncText = (unc || []).filter(u => typeof u !== "object" || u === null);
  if (uncRows.length || uncText.length) {
    h += `<section><h3>変えないもの</h3>`;
    if (uncRows.length)
      h += tableHtml("table-stack change-table", "<th>項目</th><th>変えない振る舞い</th><th>備考</th>",
        uncRows.map(u => `<tr><td data-label="項目">${proposalItemCell(String(u.item || ""))}</td>`
          + `<td data-label="変えない振る舞い">${valueHtml(u.criterion)}</td>`
          + `<td data-label="備考">${valueHtml(u.note)}</td></tr>`).join(""));
    if (uncText.length)
      h += "<ul>" + uncText.map(u => `<li>${Object.hasOwn(byId, u) ? itemLink(byId[u]) : esc(u)}</li>`).join("") + "</ul>";
    h += `</section>`;
  }
  const impacts = (Array.isArray(p.impacts) ? p.impacts : [])
    .filter(u => u && typeof u === "object" && !Array.isArray(u) && u.item);
  if (impacts.length) {
    h += `<section><h3>影響候補</h3>` + tableHtml("table-stack change-table",
      "<th>項目</th><th>方向</th><th>ホップ数</th><th>扱い</th><th>備考</th>",
      impacts.map(u => `<tr><td data-label="項目">${proposalItemCell(String(u.item))}</td>`
        + `<td data-label="方向">${esc(IMPACT_DIRECTION_JA[u.direction] || u.direction || "")}</td>`
        + `<td data-label="ホップ数">${esc(u.hops ?? "")}</td>`
        + `<td data-label="扱い">${esc(u.disposition ? (IMPACT_DISPOSITION_JA[u.disposition] || u.disposition) : "未記録")}</td>`
        + `<td data-label="備考">${valueHtml(u.note)}</td></tr>`).join(""))
      + `</section>`;
  }
  h += `<p style="margin-top:18px"><a href="#_changes">変更提案の一覧へ戻る</a></p>`;
  return h + "</div>";
}

function projectPage() {
  const p = DATA.project;
  let h = `<div class="card"><span class="badge">プロジェクト共通</span><h2 class="title">プロジェクト概要</h2>`;
  const pageOrder = ["project","domains","id_rules","components","profile","statuses","applicability","review_policy"];
  const pageRank = k => { const i = pageOrder.indexOf(k); return i < 0 ? 99 : i; };
  for (const [k, v] of Object.entries(p).sort(([a], [b]) => pageRank(a) - pageRank(b) || a.localeCompare(b))) {
    if (v === null || v === "" || (Array.isArray(v) && !v.length)) continue;
    const title = {project:"プロジェクト",domains:"ドメイン",id_rules:"ID規則",components:"コンポーネント",profile:"プロファイル",statuses:"状態の語彙",applicability:"適用方針",review_policy:"レビュー方針"}[k] || label(k);
    // Components show their resolved display name (#600), the
    // same one item pages use, whichever form project.yaml
    // declares them in.
    const body = k === "review_policy" && v && typeof v === "object" && !Array.isArray(v)
      ? "<ul>"
        + `<li>利用者範囲: ${esc(valueLabel("audience", v.audience))}（${esc(v.audience ?? "")}）</li>`
        + (({personal:"<li>判定の目安: 通常利用で起こる問題だけを必須とし、セキュリティ・異常系は自分のデータが壊れるものを重く見る。</li>",
             limited:"<li>判定の目安: 権限とデータの取り違えを重く見る。</li>",
             public:"<li>判定の目安: 個人情報・課金・公開範囲・悪用されうる入力は、意図的に作る攻撃でも必須として見る。</li>"})[v.audience] || "")
        + "<li>例外: 個人情報・認証情報・金銭・法規制に関わる指摘は、方針を理由に水準を下げない。</li>"
        + (v.reason ? `<li>理由: ${esc(v.reason)}</li>` : "")
        + "</ul>"
      : k === "components" && Array.isArray(v)
      ? "<ul>" + v.map(c => {
          const id = c && typeof c === "object" ? c.id : c;
          return `<li>${esc(valueLabel("components", id))}</li>`;
        }).join("") + "</ul>"
      : typeof v === "string" ? `<p class="body">${esc(valueLabel(k, v))}</p>` : valueHtml(v, k);
    h += `<section><h3>${esc(title)}</h3>${body}</section>`;
  }
  return h + "</div>";
}

function registryPage(name, entry, ordinal) {
  const data = DATA.registries[name] || {};
  let h = `<div class="card"><span class="badge">プロジェクト共通</span><h2 class="title">${esc(REGISTRY_LABEL[name] || name)}</h2>`;
  const [section, keyField] = REG_KEY[name] || [];
  for (const [k, v] of Object.entries(data).sort(([a], [b]) => byKeyOrder(a, b))) {
    if (v === null || v === "" || (Array.isArray(v) && !v.length)) continue;
    if (k === section && Array.isArray(v) && v.every(x => x && typeof x === "object" && !Array.isArray(x))) {
      // Each definition row carries its key (#580) so a reference
      // link (#_registry/<registry>/<key>) can highlight and
      // scroll to that definition. A repeated key (a calendar id
      // kept for several versions) highlights the first row.
      const cols = tableCols(v);
      let targetDone = false;
      // A Map, not a plain object: a key like "constructor"
      // would otherwise pick up the inherited property.
      const keyCounts = new Map();
      const rows = v.map(x => {
        // A definition may be addressed by key plus ordinal
        // (#_registry/calendars/<id>/<n>) when one key carries
        // several rows, as a calendar id with several versions.
        const count = (keyCounts.get(x[keyField]) || 0) + 1;
        keyCounts.set(x[keyField], count);
        const isTarget = !targetDone && entry !== undefined
          && String(x[keyField]) === entry
          && (ordinal === undefined || ordinal === count);
        if (isTarget) targetDone = true;
        return `<tr data-reg-entry="${esc(x[keyField] ?? "")}"${isTarget ? ' class="reg-target"' : ""}>`
          + cols.map(c => `<td data-label="${esc(label(c, null, k))}"${name === "notifications" && c === "message" ? ' class="multiline"' : ""}>${valueHtml(x[c], c)}</td>`).join("") + "</tr>";
      }).join("");
      // Glossary definitions, errors, log events and metric
      // events are explanation; parameters, systems, calendars
      // and design tokens are looked up across rows (#582).
      const kind = ["glossary", "errors", "logs", "metrics", "notifications"].includes(name)
        ? "table-stack" : "table-compare";
      h += `<section><h3>${esc(label(k))}</h3>`
        + tableHtml(kind, cols.map(c => `<th>${esc(label(c, null, k))}</th>`).join(""), rows)
        + `</section>`;
    } else {
      h += `<section><h3>${esc(label(k))}</h3>${valueHtml(v, k)}</section>`;
    }
  }
  return h + "</div>";
}

function renderMenu() {
  const q = document.getElementById("q").value.trim();
  const st = document.getElementById("status").value;
  // With a query, each hit also lists the sections that matched
  // (at most three, with the rest counted), each linking
  // straight to that section (#581).
  const hit = [];
  for (const i of items) {
    if (st && i.status !== st) continue;
    const matches = q ? searchMatches(i, q) : [];
    if (q && !matches.length) continue;
    hit.push({item: i, matches});
  }
  const groups = {};
  for (const h of hit) (groups[prefix(h.item.id)] ||= []).push(h);
  // Within a type the menu is ID order, like the home list and
  // the previous/next reading order (#668); the source file path
  // order would put e.g. tests/frontend after tests/auth.
  for (const t of Object.keys(groups))
    groups[t].sort((a, b) => a.item.id.localeCompare(b.item.id));
  // Menu labels are the title only (#656); the ID is shown on
  // hover through the title attribute, which carries the full
  // "title (ID)" name (#633). An item without a title falls back
  // to its ID so the label is never empty. Search still matches
  // IDs (searchMatches includes item.id), and the section hits
  // below keep their section label and excerpt.
  const renderItem = ({item: i, matches}) =>
      `<a href="#${esc(i.id)}" data-id="${esc(i.id)}" title="${esc(itemName(i))}">${esc(itemTitle(i) || i.id)}</a>`
      + matches.slice(0, 3).map(m =>
          `<a class="search-hit" href="${m.key ? sectionHref(i, m.key) : "#" + esc(i.id)}" data-id="${esc(i.id)}" title="${esc(itemName(i))}">`
          + `<span class="hit-section">${m.labelHtml}</span>`
          + `<span class="hit-excerpt">${m.excerpt}</span></a>`).join("")
      + (matches.length > 3
          ? `<details class="hit-more"><summary>ほか${matches.length - 3}節でも一致</summary>`
            + matches.slice(3).map(m =>
                `<a class="search-hit" href="${m.key ? sectionHref(i, m.key) : "#" + esc(i.id)}" data-id="${esc(i.id)}" title="${esc(itemName(i))}">`
                + `<span class="hit-section">${m.labelHtml}</span>`
                + `<span class="hit-excerpt">${m.excerpt}</span></a>`).join("")
            + `</details>`
          : "");
  // Group filtered hits by ID domain only when a type has
  // multiple domains (#687). Domainless IDs retain plain links.
  const domainTitles = new Map();
  for (const d of Array.isArray(DATA.project.domains) ? DATA.project.domains : []) {
    if (typeof d?.id === "string" && typeof d.title === "string" && d.title.trim())
      domainTitles.set(d.id.toUpperCase(), d.title);
  }
  document.getElementById("menu").innerHTML = commonMenu() + (TYPE_ORDER.filter(t => groups[t]).map(t => {
    const domains = new Map();
    for (const h of groups[t]) {
      const parts = h.item.id.split("-");
      const domain = parts.length === 3 ? parts[1] : "";
      if (!domains.has(domain)) domains.set(domain, []);
      domains.get(domain).push(h);
    }
    const multi = [...domains.keys()].filter(Boolean).length > 1;
    const body = multi ? [...domains.keys()].sort().map(domain => {
      const entries = domains.get(domain);
      const heading = domain ? `<h4>${esc(domainTitles.get(domain.toUpperCase()) || domain)}（${entries.length}）</h4>` : "";
      return heading + entries.map(renderItem).join("");
    }).join("") : groups[t].map(renderItem).join("");
    return `<h3>${esc(TYPE_LABEL[t])}（${groups[t].length}）</h3>` + body;
  }).join("") || "<p>該当なし</p>");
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
    + figureBlock(`<div id="graph" style="overflow-x:auto"></div>`);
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
  let svg = `<svg viewBox="0 0 ${W} ${H}" style="width:100%;height:auto;--graph-w:${W}px">`;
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
  // A definition link (#_registry/params/auth.lock_minutes) still
  // marks its registry's menu entry.
  const menuId = id.startsWith("_registry/")
    ? `_registry/${id.slice("_registry/".length).split("/")[0]}`
    : id.split("/")[0];
  document.querySelectorAll("#menu a").forEach(a => a.classList.toggle("active", a.dataset.id === menuId));
}

// The sideways-scroll hint (#582) shows only while its table
// actually overflows: a comparison table that fits the width
// must not claim to scroll, and one that starts overflowing
// after a resize or a menu toggle must start saying so.
function enhanceTables() {
  document.querySelectorAll(".table-wrap").forEach(wrap => {
    const hint = wrap.previousElementSibling;
    if (hint && hint.classList && hint.classList.contains("table-scroll-hint"))
      hint.classList.toggle("show", wrap.scrollWidth > wrap.clientWidth + 1);
  });
}

function route() {
  const rawId = location.hash.slice(1);
  const id = decodeURIComponent(rawId);
  const back = id ? `<p style="margin:0 0 14px"><a href="#" style="color:var(--ink);text-decoration:none;font-weight:700">← トップへ戻る</a></p>` : "";
  // #_registry/<registry> is the registry page; with a key after
  // it (#_registry/params/auth.lock_minutes) the page opens at
  // that definition (#580), and a further segment names the
  // ordinal among rows with that key (#_registry/calendars/
  // jp-business/2) for a calendar id with several versions.
  // Segments are decoded one by one, so a key containing "/" or
  // "@" (encoded in its segment) cannot be mistaken for a
  // separator or an ordinal.
  const regParts = rawId.startsWith("_registry/")
    ? rawId.slice("_registry/".length).split("/") : null;
  const regName = regParts === null ? null : regParts[0];
  const regEntry = regParts !== null && regParts.length > 1
    ? decodeURIComponent(regParts[1]) : undefined;
  const regOrdinal = regParts !== null && regParts.length > 2
    ? Number(regParts[2]) : undefined;
  // #<item id>/<field> opens the item page at that section
  // (#581): the target of the page contents list, the section
  // links and the search results. Segments are decoded one by
  // one, as with the registry routes above.
  // #_changes is the change-proposal list; #_changes/<stem> is
  // one proposal's page (#598). The stem is decoded as one
  // segment, as with the registry routes above.
  const changeParts = rawId === "_changes" || rawId.startsWith("_changes/")
    ? rawId.split("/") : null;
  const changeStem = changeParts !== null && changeParts.length > 1
    ? decodeURIComponent(changeParts.slice(1).join("/")) : undefined;
  const itemParts = regParts === null && changeParts === null && rawId.includes("/") ? rawId.split("/") : null;
  const itemId = itemParts === null ? id : decodeURIComponent(itemParts[0]);
  const sectionKey = itemParts !== null && itemParts.length > 1
    ? decodeURIComponent(itemParts[1]) : undefined;
  document.getElementById("main").innerHTML = back + (
    id === "_digest" ? digestPage()
    : id === "_matrix" ? matrixPage()
    : id === "_screens" ? screensPage()
    : id === "_project" ? projectPage()
    : changeParts !== null ? (changeStem === undefined ? changesPage() : changePage(changeStem))
    : regParts !== null ? registryPage(regName, regEntry, regOrdinal)
    : byId[itemId] ? itemPage(byId[itemId], sectionKey) : homePage());
  document.querySelectorAll("[data-home-view]").forEach(b => b.addEventListener("click", () => {
    if (homeView === b.dataset.homeView) return;
    homeView = b.dataset.homeView;
    try { localStorage.setItem("tora-home-view", homeView); } catch (e) {}
    const y = window.scrollY || 0;
    route();
    window.scrollTo(0, y);
    // The re-render replaced the button that had focus; put
    // keyboard focus back on the selected view button (#647).
    const sel = document.querySelector(`[data-home-view="${homeView}"]`);
    if (sel) sel.focus();
  }));
  const gapOnly = document.getElementById("gap-only");
  if (gapOnly) gapOnly.addEventListener("change", () => {
    document.querySelectorAll("tr[data-gap]").forEach(tr => {
      tr.style.display = gapOnly.checked && !tr.dataset.gap ? "none" : "";
    });
    enhanceTables();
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
  enhanceTables();
  const targetRow = document.querySelector("tr.reg-target");
  const targetSection = sectionKey === undefined ? null
    : [...document.querySelectorAll("section[data-section]")]
        .find(el => el.dataset.section === sectionKey);
  if (targetSection) {
    // Landing on 基本情報 opens its collapsed block, so the
    // matched content is visible, not just its heading.
    targetSection.querySelectorAll("details").forEach(d => d.open = true);
    if (targetSection.scrollIntoView) targetSection.scrollIntoView({block: "start"});
  }
  else if (targetRow && targetRow.scrollIntoView) targetRow.scrollIntoView({block: "center"});
  else window.scrollTo(0, 0);
  markActive();
}

document.getElementById("subtitle").textContent = `${items.length}項目`;
const statuses = [...new Set(items.map(i => i.status).filter(Boolean))];
document.getElementById("status").innerHTML += statuses.map(s => `<option value="${esc(s)}">${esc(statusJa(s))}</option>`).join("");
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
  enhanceTables();
});
addEventListener("resize", enhanceTables);
// Opening a collapsed cell (the matrix's other-downstream list)
// can make its table overflow, or stop overflowing (#582).
addEventListener("toggle", enhanceTables, true);
nav.addEventListener("click", e => {
  if (e.target.closest("a")) nav.classList.remove("open");
});
window.addEventListener("hashchange", route);
// Clicking a link to the hash already shown (a search result
// for the section you scrolled away from) fires no hashchange,
// so scroll back to that section explicitly. Only an item or
// section link on a plain click: other pages keep their state
// (a matrix filter, say), and a modified click opens a new tab
// without touching this page. No re-render, so nothing resets.
addEventListener("click", e => {
  if (e.button !== 0 || e.ctrlKey || e.metaKey || e.shiftKey || e.altKey) return;
  // Enlarge a diagram or figure in place (#582): the block
  // scrolls sideways at a readable width, and the button
  // toggles back. No re-render, so the page keeps its place.
  const zoom = e.target.closest && e.target.closest(".diagram-zoom");
  if (zoom && zoom.classList && zoom.classList.contains("diagram-zoom")) {
    const block = zoom.closest(".figure-block");
    if (!block) return;
    const expanded = block.classList.toggle("expanded");
    zoom.textContent = expanded ? "元の大きさに戻す" : "拡大して見る";
    zoom.setAttribute("aria-expanded", expanded ? "true" : "false");
    return;
  }
  const a = e.target.closest && e.target.closest('a[href^="#"]');
  if (!a || a.getAttribute("href") !== location.hash) return;
  let parts;
  try { parts = location.hash.slice(1).split("/").map(decodeURIComponent); }
  catch { return; }
  if (!byId[parts[0]]) return;
  if (parts.length < 2) { window.scrollTo(0, 0); return; }
  const el = [...document.querySelectorAll("section[data-section]")]
    .find(x => x.dataset.section === parts[1]);
  if (!el) return;
  document.querySelectorAll("section.section-target")
    .forEach(x => x.classList.remove("section-target"));
  el.classList.add("section-target");
  el.querySelectorAll("details").forEach(d => d.open = true);
  if (el.scrollIntoView) el.scrollIntoView({block: "start"});
});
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


def _normalize_keys(v, key=None):
    """YAML reads the screen-transition key `on` as boolean True;
    rename it back in transition rows so headings and diagram
    labels find it (#579). Other boolean keys keep their value,
    so a literal "on" key elsewhere cannot collide. Display
    only: the approval hash is computed before this."""
    if isinstance(v, dict):
        return {(("on" if k is True and key == "transitions" else k)):
                _normalize_keys(x, k if isinstance(k, str) else key)
                for k, x in v.items()}
    if isinstance(v, list):
        return [_normalize_keys(x, key) for x in v]
    return v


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
            if data.get("type") == "specification":
                # Abolished field (#624): keep leftover examples out
                # of the embedded data and search; validate warns
                # for its removal. The hash above already saw it.
                data.pop("examples", None)
            # A numeric version keeps its written form for
            # display (#585): JSON numbers lose the trailing
            # ".0" in JavaScript (1.0 becomes 1), so the item
            # page would disagree with the generated Markdown.
            # The approval hash above already excluded version.
            if isinstance(data.get("version"), (int, float)) \
                    and not isinstance(data.get("version"), bool):
                data["version"] = str(data["version"])
            items.append(_normalize_keys(data))
    project_path = source / "_project" / "project.yaml"
    project = load_yaml(project_path) if project_path.is_file() else {}
    if not isinstance(project, dict):
        project = {}
    # reading_start (#583): the same checks as validate.py and
    # build.py, so a standalone HTML build also stops on a dead
    # entrance instead of rendering one.
    rs = project.get("reading_start")
    if rs is not None:
        if not isinstance(rs, list) or len(rs) > 5:
            raise ValueError("project.yaml reading_start must be a list of at most 5 {label, target} entries")
        known = {i["id"] for i in items}
        seen = []
        for n, entry in enumerate(rs):
            label = entry.get("label") if isinstance(entry, dict) else None
            target = entry.get("target") if isinstance(entry, dict) else None
            if not isinstance(label, str) or not label.strip() or not isinstance(target, str) or not target.strip():
                raise ValueError(f"project.yaml reading_start[{n}] must have a non-empty label and target")
            if target not in known:
                raise ValueError(f"project.yaml reading_start[{n}] target {target!r} does not exist")
            if target in seen:
                raise ValueError(f"project.yaml reading_start has a duplicate entry for {target}")
            seen.append(target)
    # Change proposals (#598): the same reading as the generated
    # Markdown. A file that does not parse is listed by name on
    # the index page instead of stopping this build. On the
    # normal build.py route a YAML syntax error still stops
    # earlier at the validation gate; a file the gate passes
    # (an empty change:, a date used as a key) is listed here.
    changes, changes_broken = [], []
    plans = source / "_plans"
    seen_stems = set()
    # _plans/archive/ holds applied and rejected proposals (#640);
    # both folders are read so the history stays complete.
    for sub in ("", "archive"):
        folder = plans / sub if sub else plans
        if not folder.is_dir():
            continue
        for path in sorted(folder.glob("*.change.yaml")):
            rel = f"{sub}/{path.name}" if sub else path.name
            stem = path.name[: -len(".change.yaml")]
            if stem in seen_stems:
                changes_broken.append(rel)
                continue
            seen_stems.add(stem)
            try:
                data = load_yaml(path)
            except Exception:
                changes_broken.append(rel)
                continue
            if isinstance(data, dict) and isinstance(data.get("change"), dict):
                entry = _normalize_keys(data)
                entry["_stem"] = stem
                entry["_archived"] = bool(sub)
                try:
                    # A date used as a mapping key parses as YAML
                    # but cannot be serialized for the page; list
                    # the file instead of stopping the build.
                    json.dumps(entry, ensure_ascii=False, default=str)
                except (TypeError, ValueError):
                    changes_broken.append(rel)
                    continue
                changes.append(entry)
            else:
                changes_broken.append(rel)
    changes.sort(key=lambda e: e["_stem"])
    registries = {}
    for name in REGISTRIES:
        path = source / "_project" / f"{name}.yaml"
        if path.is_file():
            data = load_yaml(path)
            registries[name] = data if isinstance(data, dict) else {}
    assets = {}
    def _read_asset(path):
        if path.suffix.lower() == ".svg":
            text = path.read_text(encoding="utf-8")
            text = re.sub(r"<\?xml[^>]*\?>", "", text)
            text = re.sub(r"<!DOCTYPE[^>]*>", "", text)
            return text.strip()
        mime = mimetypes.guess_type(path.name)[0] or "application/octet-stream"
        return f"data:{mime};base64," + base64.b64encode(path.read_bytes()).decode()
    for path in sorted(source.rglob("*")):
        if not (path.is_file() and path.suffix.lower() in IMAGE_SUFFIXES):
            continue
        if "assets" not in path.relative_to(source).parts[:-1]:
            continue
        key = path.relative_to(source).as_posix()
        # Inline SVG markup: some embedded browsers block data: URIs.
        assets[key] = _read_asset(path)
    # Layout figures an item references are collected under the exact
    # path the item wrote, wherever inside the source tree they live
    # (validate allows any in-tree path, e.g. ./assets/...).
    for _it in items:
        _lay = _it.get("layout")
        for _entry in (_lay if isinstance(_lay, list) else [_lay]):
            if not (isinstance(_entry, dict) and isinstance(_entry.get("file"), str)):
                continue
            _target = (source / _entry["file"]).resolve()
            if source.resolve() in _target.parents and _target.is_file() \
                    and _target.suffix.lower() in IMAGE_SUFFIXES:
                assets.setdefault(_entry["file"], _read_asset(_target))
    return project, items, registries, assets, changes, changes_broken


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
        project, items, registries, assets, changes, changes_broken = collect(root / "yaml")
    except Exception as error:
        print(f"ERROR: {error}")
        return 1
    payload = json.dumps(
        {"project": project, "items": items, "registries": registries, "assets": assets,
         "changes": changes, "changes_broken": changes_broken},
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
