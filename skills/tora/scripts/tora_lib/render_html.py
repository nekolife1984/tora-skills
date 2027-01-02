"""単一ファイルHTMLを描画する。

現行版 tora-build の build_html.py をコピーし、入力の継ぎ目を作った
もの。ファイル読み込みと承認ハッシュ計算は取り除き、変換層
（legacy.py）が組み立てた items / project / registries / changes /
digest 等を受け取ってHTML文字列を返す。カード/リスト切替、検索、
状態絞り込み、図の拡大、スマホでの表の縦並び・横スクロールヒント、
ダークモード、印刷対応は現行版のものを保つ。確認ダイジェスト・
変更提案・テストのつながりの判定は3.00の意味で変換層が組み立てる。
"""
import html as html_module
import json

from .diagrams import DATA_DIAGRAM_NOTE
from .images import data_uri, image_mime
from .legacy import COVERAGE_GUIDE, OUTSIDE_CHANGE_GUIDE, SCOPE_COVERAGE_GUIDE, glossary_columns


# 印刷時もライト配色を使い、OS設定と手動切替で同じダーク配色を参照する。
_LIGHT = """    --primary:#0F172A; --accent:#0369A1; --bg:#F8FAFC; --card:#FFFFFF;
    --muted:#475569; --border:#E2E8F0; --hover:#F1F5F9; --active:#E0F2FE;
    --badge:#E2E8F0; --ok-bg:#DCFCE7; --ok:#166534;
    --warn-bg:#FEF3C7; --warn:#92400E; --ng-bg:#FEE2E2; --ng:#991B1B;
    --g0:var(--primary); --g0-bg:var(--badge); --g1:var(--accent); --g1-bg:var(--active);
    --g2:var(--warn); --g2-bg:var(--warn-bg); --g3:#6B4A8A; --g3-bg:#F0E8F8;
    --g4:var(--ng); --g4-bg:var(--ng-bg); --g5:var(--ok); --g5-bg:var(--ok-bg);
    color-scheme:light;
"""
_DARK = """      --primary:#F1F5F9; --accent:#7DD3FC; --bg:#0F172A; --card:#1E293B;
      --muted:#CBD5E1; --border:#475569; --hover:#334155; --active:#0C4A6E;
      --badge:#334155; --ok-bg:#14532D; --ok:#BBF7D0;
      --warn-bg:#422006; --warn:#FDE68A; --ng-bg:#450A0A; --ng:#FECACA;
      --g0:var(--primary); --g0-bg:var(--badge); --g1:var(--accent); --g1-bg:var(--active);
      --g2:var(--warn); --g2-bg:var(--warn-bg); --g3:#E9D5FF; --g3-bg:#3B2356;
      --g4:var(--ng); --g4-bg:var(--ng-bg); --g5:var(--ok); --g5-bg:var(--ok-bg);
      color-scheme:dark;
"""

TEMPLATE = '''
<!DOCTYPE html>
<html lang="ja">
<head>
<meta charset="utf-8">
<meta name="viewport" content="width=device-width, initial-scale=1">
<title>__TITLE__</title>
<style>
  :root {
    --navy:#0F172A; --on-navy:#FFFFFF; --toolbar-border:#64748B; --focus:#38BDF8;
    --backdrop:rgb(15 23 42 / 55%); --figure-bg:#FFFFFF;
    --panel:var(--bg); --ink:var(--primary); --text:var(--primary);
    --toolbar-height:64px;
__LIGHT__
  }
  @media screen and (prefers-color-scheme:dark) {
    :root:not([data-theme="light"]) {
__DARK__    }
  }
  @media screen {
    :root[data-theme="dark"] {
__DARK__    }
  }
  * { box-sizing:border-box; }
  body { margin:0; font:16px/1.625 Inter,"Noto Sans JP","Hiragino Kaku Gothic ProN","Yu Gothic",sans-serif; background:var(--bg); color:var(--text); overflow-wrap:anywhere; }
  a { color:var(--accent); }
  button, input, select { font:inherit; min-height:44px; }
  button, summary { cursor:pointer; }
  a, button, summary { transition:background-color 200ms, color 200ms, border-color 200ms; }
  :focus-visible { outline:3px solid var(--accent); outline-offset:2px; }
  header :focus-visible { outline-color:var(--focus); }
  header { position:sticky; top:0; z-index:2; height:var(--toolbar-height); background:var(--navy); color:var(--on-navy); padding:0 20px; display:flex; gap:12px; align-items:center; }
  header h1 { font-size:19px; margin:0; min-width:0; }
  #home { display:block; color:inherit; text-decoration:none; overflow:hidden; white-space:nowrap; text-overflow:ellipsis; line-height:44px; }
  header .sub { font-size:13px; white-space:nowrap; }
  .layout { display:flex; align-items:flex-start; max-width:1320px; margin:auto; }
  nav { width:300px; flex:none; position:sticky; top:var(--toolbar-height); height:calc(100vh - var(--toolbar-height)); height:calc(100dvh - var(--toolbar-height)); overflow-y:auto; background:var(--card); border-right:1px solid var(--border); padding:18px; }
  nav input, nav select { width:100%; padding:8px; margin-bottom:8px; border:1px solid var(--border); border-radius:8px; font-size:15px; color:var(--text); background:var(--card); }
  nav h3 { font-size:12px; color:var(--muted); margin:16px 0 6px; letter-spacing:.05em; }
  nav h4 { font-size:11px; color:var(--muted); margin:10px 0 4px 8px; }
  nav a { display:flex; align-items:center; gap:8px; min-height:44px; padding:8px 10px; border-radius:8px; color:var(--text); text-decoration:none; font-size:15px; line-height:1.4; }
  .nav-id { margin-left:auto; text-align:right; font-size:11px; color:var(--muted); font-variant-numeric:tabular-nums; max-width:48%; }
  nav a:hover, nav a.active { background:var(--active); color:var(--accent); }
  nav a.active { font-weight:700; }
  main { flex:1; min-width:0; padding:28px 36px 60px; max-width:1020px; }
  .breadcrumb { display:flex; flex-wrap:wrap; align-items:center; gap:8px; color:var(--muted); font-size:14px; margin-bottom:10px; }
  .breadcrumb a { display:inline-flex; align-items:center; min-height:44px; }
  .breadcrumb [aria-current] { font-weight:600; color:var(--accent); }
  .card { background:var(--card); border:1px solid var(--border); border-radius:12px; padding:24px 28px; }
  .badge { display:inline-flex; align-items:center; gap:5px; padding:3px 10px; border-radius:999px; font-size:12px; font-weight:700; background:var(--badge); color:var(--ink); margin-right:6px; }
  .badge svg, #menu-toggle svg, .next-action svg { flex:none; }
  .stats { display:grid; grid-template-columns:repeat(auto-fit,minmax(min(100%,168px),1fr)); gap:14px; margin:20px 0 12px; }
  .stat { background:var(--card); border:1px solid var(--border); border-radius:12px; padding:16px; color:var(--muted); }
  .stat-label { font-size:14px; font-weight:600; }
  .stat-value { font-size:34px; font-weight:800; line-height:1.25; color:var(--primary); font-variant-numeric:tabular-nums; }
  .stat-unit { font-size:14px; font-weight:600; color:var(--muted); margin-left:3px; }
  .stat-desc { font-size:13px; line-height:1.55; margin-top:4px; }
  .stat.emphasis { background:var(--active); border:2px solid var(--accent); padding:15px; }
  .emphasis .stat-value, .emphasis .stat-label { color:var(--accent); }
  .next-action { display:flex; align-items:flex-start; gap:12px; background:var(--active); border-left:4px solid var(--accent); border-radius:8px; padding:16px; margin:16px 0; }
  .next-action svg, .next-action strong { color:var(--accent); }
  .next-action p { margin:4px 0 0; }
  .coverage-pills { display:flex; flex-wrap:wrap; gap:8px; list-style:none; padding:0; margin-bottom:12px; }
  .coverage-pills li { background:var(--hover); border:1px solid var(--border); border-radius:999px; padding:5px 14px; font-size:14px; font-variant-numeric:tabular-nums; }
  .badge.approved { background:var(--ok-bg); color:var(--ok); }
  .badge.draft { background:var(--warn-bg); color:var(--warn); }
  .badge.deprecated { background:var(--ng-bg); color:var(--ng); }
  h2.title { font-size:28px; line-height:1.3; margin:10px 0 8px; }
  .meta { color:var(--muted); font-size:13px; margin-bottom:14px; }
  section { margin-top:28px; scroll-margin-top:calc(var(--toolbar-height) + 12px); }
  section > h3 { font-size:19px; border-left:4px solid var(--accent); padding-left:9px; margin:0 0 10px; }
  p.body { white-space:pre-wrap; line-height:1.625; margin:0; overflow-wrap:anywhere; }
  ul { margin:0; padding-left:22px; line-height:1.625; }
  table { border-collapse:collapse; width:100%; font-size:15px; }
  th, td { border:1px solid var(--border); padding:10px 12px; text-align:left; vertical-align:top; line-height:1.6; }
  th { background:var(--hover); white-space:nowrap; }
  .table-wrap { overflow-x:auto; }
  /* Shown by script only when the table actually overflows its
     wrapper (#582), so a comparison table that fits does not
     claim to scroll. */
  .table-scroll-hint { display:none; margin:0 0 6px; font-size:12.5px; color:var(--muted); text-align:right; }
  .links a { display:inline-block; min-height:44px; margin:0 8px 8px 0; padding:6px 12px; border:1px solid var(--border); border-radius:8px; text-decoration:none; color:var(--ink); background:var(--panel); font-size:13.5px; }
  td a, p.body a { color:var(--accent); }
  tr.reg-target td { background:var(--active); }
  /* Proposal before/after/summary keep their line breaks (#598). */
  table.change-table td { white-space:pre-wrap; }
  td.multiline { white-space:pre-wrap; }
  .page-toc { margin:16px 0 4px; border:1px solid var(--border); border-radius:10px; padding:10px 16px; background:var(--panel); }
  .page-toc summary { cursor:pointer; font-size:16px; font-weight:700; min-height:44px; padding:9px 0; }
  .page-toc ul { margin:8px 0 4px; }
  .section-anchor { float:right; color:var(--muted); text-decoration:none; font-size:13px; padding:2px 6px; }
  .section-anchor:hover { color:var(--accent); }
  section.section-target { background:var(--active); border-radius:10px; padding:10px 14px; margin-left:-14px; margin-right:-14px; }
  nav a.search-hit { display:block; margin-left:14px; padding:4px 8px; font-size:12.5px; border-left:3px solid var(--border); border-radius:0 6px 6px 0; }
  nav a.search-hit .hit-section { display:block; font-weight:700; color:var(--ink); }
  nav a.search-hit .hit-excerpt { display:block; color:var(--muted); line-height:1.55; }
  nav .hit-more { margin:2px 0 6px 14px; font-size:12px; color:var(--muted); }
  nav .hit-more summary { cursor:pointer; padding:12px 8px; min-height:44px; }
  .summary-lead { color:var(--muted); line-height:1.625; margin:6px 0 0; }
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
  .rule-check { display:block; font-size:0.9em; white-space:pre-wrap; overflow-wrap:anywhere; }
  .kv { display:grid; grid-template-columns:180px minmax(0,1fr); gap:6px 14px; font-size:16px; line-height:1.625; }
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
  .figure-wrap img { display:block; margin:auto; }
  img.figure { max-width:100%; height:auto; border:1px solid var(--border); border-radius:10px; background:var(--figure-bg); }
  .figure-svg { border:1px solid var(--border); border-radius:10px; background:var(--figure-bg); padding:8px; overflow-x:auto; }
  .figure-svg svg { display:block; margin:0 auto; width:100%; max-width:900px; height:auto; }
  .figure-block:has(.figure-svg, .figure-wrap) .diagram-zoom { display:block; }
  .figure-block.expanded .figure-svg svg { min-width:900px; }
  .figure-block.expanded .figure-wrap img { max-width:none; }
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
  .grid { display:grid; grid-template-columns:repeat(auto-fill,minmax(min(100%,250px),1fr)); gap:14px; }
  .tile { background:var(--card); border:1px solid var(--border); border-radius:10px; padding:16px; text-decoration:none; color:var(--text); }
  .tile:hover { border-color:var(--accent); }
  /* Card titles are never clamped (#652): only summaries are.
     overflow-wrap keeps even an unbroken long title inside. */
  .tile .t { font-weight:700; margin:5px 0; line-height:1.5; overflow-wrap:anywhere; }
  /* The card summary is clamped to two lines (#647): the full
     summary or description used to stretch long cards (and,
     through the grid row, their neighbours). The item page
     carries the full text; hovering shows it here too. */
  .tile .s { color:var(--muted); font-size:14px; line-height:1.6; display:-webkit-box; -webkit-line-clamp:2; -webkit-box-orient:vertical; overflow:hidden; }
  /* Home list view (#647): one row per item, for scanning many
     items at once. The card/list choice is remembered in
     localStorage like the theme and the menu. */
  .home-switch { display:flex; gap:8px; margin:18px 0 2px; }
  .home-switch button { background:var(--card); color:var(--text); border:1px solid var(--border); border-radius:999px; padding:7px 16px; font-size:14px; cursor:pointer; }
  .home-switch button.on { background:var(--accent); border-color:var(--accent); color:var(--card); font-weight:700; }
  .home-list { background:var(--card); border:1px solid var(--border); border-radius:10px; overflow:hidden; }
  /* Keep the badge, title and ID tracks consistent across rows
     so the title, ID and summary start at the same positions
     regardless of their content (#686). Divide the space left
     by the fixed tracks between the title and summary. */
  .home-row { display:grid; grid-template-columns:108px minmax(0, 3fr) 160px minmax(0, 2fr); align-items:start; gap:10px; padding:10px 14px; text-decoration:none; color:var(--text); border-top:1px solid var(--border); }
  .home-row:first-child { border-top:none; }
  .home-row:hover { background:var(--hover); }
  .home-row .badge { margin-right:0; text-align:center; justify-content:center; }
  /* The list title is the heading that identifies the item, so
     it wraps in full (#652); only the summary is ellipsized. */
  .home-row .rt { font-weight:700; line-height:1.5; min-width:0; overflow-wrap:anywhere; }
  .home-row .rid { color:var(--muted); font-size:12.5px; min-width:0; overflow-wrap:anywhere; font-family:ui-monospace,monospace; }
  .home-row .rs { color:var(--muted); font-size:14px; white-space:nowrap; overflow:hidden; text-overflow:ellipsis; min-width:0; }
  #theme-toggle { margin-left:auto; }
  #menu-toggle { order:1; }
  header button { display:flex; align-items:center; gap:8px; background:transparent; color:inherit; border:1px solid var(--toolbar-border); border-radius:999px; padding:8px 14px; font-size:14px; font-weight:600; white-space:nowrap; }
  header button:hover { background:var(--toolbar-border); }
  .drawer-head, .nav-backdrop { display:none; }
  nav.closed { display:none; }
  /* Hiding the menu is how a reader asks for a wider page
     (#620): the column grows so wide figures and tables use
     the freed space, instead of staying at the reading width. */
  .layout:has(nav.closed) main { margin:0 auto; max-width:1200px; }
  @media screen and (max-width:760px) {
    header { padding:0 10px; gap:8px; }
    header .sub { display:none; }
    header button { padding:8px 10px; }
    #menu-toggle { order:0; }
    body:has(nav.open) { overflow:hidden; }
    .nav-backdrop { position:fixed; inset:0; z-index:3; background:var(--backdrop); }
    .layout:has(nav.open) .nav-backdrop { display:block; }
    nav, nav.closed { display:block; position:fixed; inset:0 auto 0 0; z-index:4; width:min(340px,90vw); height:100%; overscroll-behavior:contain; visibility:hidden; transform:translateX(-100%); transition:transform 200ms, visibility 200ms; }
    nav.open { visibility:visible; transform:translateX(0); }
    .drawer-head { display:flex; align-items:center; justify-content:space-between; margin-bottom:16px; }
    .drawer-head h2 { margin:0; font-size:20px; }
    #menu-close { padding:8px 12px; border:1px solid var(--border); border-radius:8px; background:var(--panel); color:var(--text); }
    main{padding:14px 10px 40px; width:100%}
    .stats { grid-template-columns:repeat(2,minmax(0,1fr)); gap:10px; }
    .stat { padding:12px; }
    .stat.emphasis { padding:11px; }
    .stat-value { font-size:28px; }
    .card{padding:16px 14px}
    h2.title{font-size:21px}
    section.section-target{margin-left:-10px; margin-right:-10px; padding:10px}
    .tile{padding:12px}
    /* Stack previous/next links at full width on phones (#690). */
    .prev-next{grid-template-columns:minmax(0, 1fr)}
    .prev-next .pn-next{grid-column:1; text-align:left}
    /* List rows (#647) wrap on a phone: badge, title and ID on
       the first line, the summary below clamped to two lines. */
    .home-row{grid-template-columns:100px minmax(0, 1fr) min(160px, 40%); row-gap:3px; padding:10px 12px}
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
    .figure-block.expanded img.figure{max-width:none}
    /* Explanation-heavy tables (#582) read one row at a time:
       each row is a block, each cell carries its column name
       (data-label) above its content, and blank cells drop out.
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
  @media (prefers-reduced-motion:reduce) {
    *, *::before, *::after { transition:none !important; }
  }
  @media print {
    @page { size:A4; margin:15mm; }
    header, nav, .nav-backdrop, #menu-toggle, #theme-toggle, .no-print, .page-toc, .section-anchor, .diagram-zoom, .table-scroll-hint, .home-switch, .prev-next { display:none !important; }
    .home-row { break-inside:avoid; }
    /* Paper has no hover or item-page jump, so the clamped
       summaries print in full (#647). */
    .tile .s { display:block; overflow:visible; }
    .home-row .rs { display:block; white-space:normal; overflow:visible; overflow-wrap:anywhere; }
    body { background:var(--card); }
    .stats { grid-template-columns:repeat(2,minmax(0,1fr)); }
    .stat, .next-action, .coverage-pills li { break-inside:avoid; }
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
    .print-scope { display:block; color:var(--muted); font-size:12.5px; margin:2px 0 0; }
  }
</style>
</head>
<body>
<header>
  <button id="menu-toggle" type="button" aria-controls="nav" aria-expanded="true">
    <svg width="20" height="20" viewBox="0 0 24 24" aria-hidden="true"><path d="M3 6h18M3 12h18M3 18h18" stroke="currentColor" stroke-width="2" stroke-linecap="round"/></svg>メニュー
  </button>
  <h1><a id="home" href="#">__TITLE__</a></h1><span class="sub" id="subtitle"></span>
  <button id="theme-toggle" type="button">テーマ切替</button>
</header>
<div class="layout">
  <div class="nav-backdrop" aria-hidden="true"></div>
  <nav id="nav" aria-label="仕様目次">
    <div class="drawer-head"><h2>仕様目次</h2><button id="menu-close" type="button">閉じる</button></div>
    <input id="q" type="search" aria-label="仕様目次を検索" placeholder="検索（ID・タイトル・節名・本文）">
    <select id="status" aria-label="状態で絞り込む"><option value="">すべての状態</option></select>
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
const outsideChangeGuide = "__OUTSIDE_CHANGE_GUIDE__";
const coverageGuide = __COVERAGE_GUIDE__;
const dataDiagramNote = __DATA_DIAGRAM_NOTE__;
const hasOutsideChange = item => (item.state_labels || [item.status]).includes("変更対象外");
const domainTitles = new Map();
for (const d of Array.isArray(DATA.project.domains) ? DATA.project.domains : []) {
  if (typeof d?.id === "string" && typeof d.title === "string" && d.title.trim())
    domainTitles.set(d.id.toUpperCase(), d.title);
}

function coverageLegend(labels) {
  const lines = labels.filter(label => Object.hasOwn(coverageGuide, label))
    .map(label => `<li>${esc(label)}　${esc(coverageGuide[label])}</li>`);
  if (labels.includes("接続あり")) lines.unshift("<li>__SCOPE_COVERAGE_GUIDE__</li>");
  return lines.length ? `<ul>${lines.join("")}</ul>` : "";
}

const changes = DATA.changes || [];
const byId = Object.fromEntries(items.map(i => [i.id, i]));
const TYPE_LABEL = {REQ:"要件",SPEC:"仕様",FLOW:"フロー",SCR:"画面",IF:"インターフェース",DATA:"論理データ",PDATA:"物理データ",NFR:"非機能要件",PERM:"権限",STATE:"状態遷移",JOB:"ジョブ",DEP:"配備",OPS:"運用",DES:"設計",DDES:"詳細設計",DEC:"決定記録",TEST:"テスト",POL:"方針"};
const TYPE_ORDER = Object.keys(TYPE_LABEL);
const FIELD_LABEL = {
id:"ID",type:"型",title:"タイトル",domain:"ドメイン",component:"構成要素",status:"状態",
version:"版",owner:"担当",created:"作成日",updated:"更新日",
tags:"タグ",phase:"工程",states:"状態",change_units:"変更単位",changed_after_approval:"承認後の確認",basis:"決定の区分",delegation:"委任された範囲",uses_terms:"用語",uses_design:"デザイントークン",uses_calendars:"カレンダー",modules:"モジュール",relationships:"関係",final_states:"終了状態",artifact:"成果物",environment:"環境",cardinality:"多重度",key:"キー",nullable:"NULL可",destination:"遷移先",packs:"有効な機能パック",requirements:"要件",description:"概要",rationale:"理由",source:"発生源",priority:"優先度",
category:"分類",verification_method:"確認方法",verification_note:"確認の補足",tech_stack:"技術スタック",design_rules:"デザインの決まり",screen_rules:"画面の決まり",display:"表示",appearance:"見た目",scope:"適用範囲",policy:"方針の本文",reference:"参照先",
directories:"フォルダ構成",layers:"層構成",classes:"クラス構成",responsibility:"責務",depends_on:"依存先",args:"引数",
returns:"戻り値",constraints:"制約",acceptance:"受け入れ条件",acceptance_refs:"受け入れ条件の参照先",actors:"関係者",preconditions:"前提条件",
postconditions:"事後条件",invariants:"不変条件",open_questions:"未決事項",pending_confirmations:"確認待ち",what:"確認内容",evidence:"必要な証拠",how:"検証方法",fallback:"失敗時の扱い",due:"期限",
blocks:"停止する工程",suspect:"要再確認",upstream_item:"変更された上流",since:"付いた日",via:"起点",flow:"処理の流れ",
rules:"振る舞い",exceptions:"例外",fields:"項目",attributes:"属性",measures:"測定",indicator:"指標",goal:"目標値",initial:"初期状態",final:"終了状態",technology:"技術",validations:"入力チェック",method:"メソッド",path:"パス",
request:"リクエスト",response:"レスポンス",errors:"エラー",metrics:"指標",level:"詳細度",approach:"方式",
structure:"構成",processing:"処理の詳細",context:"背景",decision:"決定内容",alternatives:"見送り案",consequences:"影響",
steps:"手順",expected:"期待結果",given:"前提",when:"契機",then:"結果",name:"名前",
label:"ラベル",control:"入力部品",required:"必須",default:"既定値",example:"例",format:"形式",
measurement:"測定方法",threshold:"目標値",condition:"条件",message:"メッセージ",code:"コード",handling:"対応",
behavior:"振る舞い",notes:"備考",kind:"種類",unit:"単位",range:"範囲",pattern:"パターン",
length:"長さ",properties:"プロパティ",schema:"スキーマ",min:"最小",max:"最大",min_length:"最小文字数",
max_length:"最大文字数",constraint:"制約",endpoint:"接続先",auth:"認証方式",summary:"要約",operation:"操作内容",
item:"項目",before:"変更前",after:"変更後",criterion:"変えない振る舞い",note:"備考",hops:"ホップ数",
disposition:"扱い",impact_direction:"方向",data_type:"データ型",value:"値",unique:"一意",metric:"指標",
body:"本文",content_type:"コンテンツタイプ",automation:"自動化",components:"構成要素",decisions:"関連する決定",examples:"具体例",
functions:"機能",inputs:"入力",messages:"メッセージ",outputs:"出力",protocol:"通信方式",retention:"保持期間",
description_ref:"説明の参照先",error_codes:"エラー",log_events:"ログ",metric_events:"計測指標",notification_events:"通知",notifications:"通知",channel:"通知手段",target_scope:"対象範囲",
cutoff:"締め境界",reprocess_input:"再処理時に使う入力",zero_handling:"0件のときの扱い",rerun:"再実行",resume_unit:"再開単位",output_handling:"再実行時の出力の扱い",
completion_check:"業務上の完了判定",refs:"照合先",criteria:"照合内容",on_mismatch:"差異があるときの扱い",job_dependencies:"依存ジョブ",job_ref:"先行ジョブ",channels:"配布経路",platform:"プラットフォーム",store_review:"審査",availability:"取得開始",rollout:"段階公開",
recovery:"停止後の回復策",os_permissions:"OS のアクセス許可",permission_kind:"許可の種類",request_trigger:"要求する契機",permission_scope:"許可範囲",when_denied:"拒否・限定許可時の操作",
recheck_trigger:"再判定の契機",device_storage:"端末保存",migration:"旧版からの移行",restore:"復元",erasure:"消去対象",table_refs:"参照する表",
ref:"参照先",fixed_at:"版の確定時点",table_version:"表の版",applied_versions:"適用版",subject:"対象",client_version:"クライアント版",
server_version:"サーバー版",content_version:"コンテンツ版",audience:"適用対象者",period:"適用期間",granted_handling:"配布済みの扱い",save_format:"セーブ形式",
format_version:"形式の版",readable_versions:"読める版",written_version:"書き込む版",realtime:"リアルタイム同期",decider:"確定主体",tick:"ティック",
late_arrival:"遅着時の扱い",resync:"再同期の条件",entity:"対象エンティティ",initial_state:"初期状態",states:"状態",transitions:"状態遷移",
from:"遷移元",to:"遷移先",on:"操作",start_condition:"開始条件",end_condition:"終了条件",stages:"手順",
stage:"手順",actor:"担当",handoff:"条件",targets:"対象",promotion_path:"昇格経路",env_differences:"環境別の差分",
release_strategy:"リリース方式",gate:"進行・停止条件",rollback:"切り戻し",completion:"完了条件",rollback_boundary:"切り戻しの境界",participants:"参加者",
system:"外部システム",system_id:"システムID",provider:"提供組織",owner_dept:"責任部署",contact:"窓口",contract_ref:"契約・SLA参照",
authority:"正本と訂正経路",system_ref:"正本システム",write_via_ref:"訂正を受け付ける項目",delivery:"配送の保証",sequence:"順序",duplicates:"重複の扱い",
resend:"再送",idempotency_key:"冪等キー",mapping:"項目対応",source_ref:"送信側データ",target_ref:"受信側データ",key_fields:"照合キー",
conversion:"変換規則",unmatched:"未対応の扱い",multiple:"多重一致の扱い",lifecycle:"ライフサイクル",contract_version:"契約バージョン",valid_from:"適用開始日",
valid_until:"終了日",successor_ref:"後継インターフェース",environments:"環境",trigger_condition:"開始・観測条件",responders:"担当・通知先",prerequisites:"前提と必要権限",
escalation:"エスカレーション",verifiable:"検証対象",action:"操作",confirm:"確認すること",trigger:"契機",conditions:"条件",
actions:"操作",schedule:"スケジュール",idempotency:"冪等性",retry:"再試行",failure_handling:"失敗時の扱い",max_attempts:"最大試行回数",
interval:"間隔",timeout_minutes:"タイムアウト（分）",input:"入力",output:"出力",uses_params:"パラメータ",matrix:"権限表",
rule:"規則",values:"値",text:"内容",calls:"呼び出し先",columns:"対象列",option:"案",
rejected_reason:"見送り理由",roles:"役割",role:"役割",effect:"判定",target:"対象",layer:"層",
table:"表名",column:"列",physical_type:"物理型",indexes:"索引",primary_key:"主キー",encoding:"文字コード",
delimiter:"区切り文字",line_ending:"改行コード",header:"ヘッダー",trailer:"トレーラー",file_name_pattern:"ファイル名パターン",location:"配置場所",
records:"レコード定義",engine:"DBエンジン",position:"桁位置",direction:"入出力",timing:"受け渡し",acceptance_criteria:"受け入れ条件",
aliases:"別名",...DATA.glossary_columns,applicability:"適用方針",audit:"監査",background:"背景",binding:"拘束範囲",branches:"分岐",
calendar_id:"カレンダーID",calendars:"カレンダー",change:"変更",changes:"変更提案",children:"子項目",code_dir:"コードフォルダ",code_ref:"テストコードの参照",
common_fields:"共通項目",component_labels:"コンポーネント表示名",contract:"契約",counting:"数え方",definition:"定義",domains:"ドメイン",downstream:"下流",
elements:"画面要素",event:"イベント",file:"ファイル",holidays:"休日",http_status:"HTTPステータス",id_rules:"ID規則",
implementation:"実装",impacts:"影響",items:"項目",screen_image:"画面イメージ",screen_image_reason:"画面イメージを省略する理由",layout:"レイアウト",link_type:"リンク種別",link_types:"リンク種別",
links:"リンク",logs:"ログ",meaning:"意味",openapi_ref:"OpenAPI参照先",out_of_scope:"対象外",overview_image:"概要画像",
parameters:"パラメータ",profile:"プロファイル",project:"プロジェクト",purpose:"目的",reading_start:"読み始め",reason:"理由",reason_kind:"理由の種別",
reuse:"再利用",review_policy:"レビュー方針",audience:"利用者範囲",severity:"重大度",state:"状態",statuses:"状態の語彙",systems:"システム",tables:"テーブル",term:"用語",expires_at:"期限",waiver_closed_at:"例外の終了",
terms:"用語",test_command:"テストコマンド",tokens:"トークン",types:"種別",unchanged:"変えないもの",upstream:"上位",
valid_to:"終了日",aggregation:"集計方法",business_days:"営業日の規則",timezone:"タイムゾーン",usage:"使い方",remedy:"対処",recipient:"宛先",events:"ログイベント"};
const RULE_GROUP = {"ubiquitous":"常時","event-driven":"契機","state-driven":"状態","optional":"任意","unwanted":"異常","plain":"その他"};
const SCREEN_RULE_GROUP = {operation:"操作",display:"表示",appearance:"見た目",state:"状態"};
// Value display labels (#600), mirroring the generated
// Markdown's VALUE_LABELS: the YAML keys and values stay as
// they are, only the display is Japanese. Values with no entry
// (ids, registry keys, data type names, user-written text)
// show as written.
const VALUE_LABEL_JA = {
  types:{REQ:"要件（REQ）",SPEC:"仕様（SPEC）",FLOW:"フロー（FLOW）",SCR:"画面（SCR）",IF:"インターフェース（IF）",DATA:"論理データ（DATA）",PDATA:"物理データ（PDATA）",NFR:"非機能要件（NFR）",PERM:"権限（PERM）",STATE:"状態遷移（STATE）",JOB:"ジョブ（JOB）",DEP:"配備（DEP）",OPS:"運用（OPS）",DES:"設計（DES）",DDES:"詳細設計（DDES）",DEC:"決定記録（DEC）",TEST:"テスト（TEST）",POL:"方針（POL）"},
  priority:{must:"必須",should:"推奨",could:"任意"},
  verification_method:{test:"テスト",inspection:"点検",analysis:"分析",demonstration:"実演",unverifiable:"検証できない"},
  kind:{api:"API",file:"ファイル",message:"メッセージ",other:"その他",acceptance:"受入",regression:"回帰",unit:"単体",integration:"結合"},
  pattern:{ubiquitous:"常時","event-driven":"契機","state-driven":"状態",optional:"任意",unwanted:"異常",plain:"その他"},
  effect:{allow:"許可",deny:"拒否"},
  category:{performance:"性能",availability:"可用性",security:"セキュリティ",maintainability:"保守性",other:"その他"},
  basis:{agreed:"決まったこと",delegated:"おまかせで決めたこと"},
  severity:{info:"情報",warning:"警告",error:"エラー",critical:"重大"},
  automation:{not_yet:"未実施",automated:"自動化済み",not_applicable:"対象外"},
  audience:{personal:"個人",limited:"限定",public:"公開"},
};
const valueLabel = (parent, v, ctx) => {
  if (parent === "domain") return domainTitles.get(String(v).toUpperCase()) || v;
  // 一覧の中の真偽値も、単独の真偽値やMarkdownと同じく日本語で出す。
  if (typeof v === "boolean") return v ? "はい" : "いいえ";
  return (parent && Object.hasOwn(VALUE_LABEL_JA, parent)
    && Object.hasOwn(VALUE_LABEL_JA[parent], v))
    ? VALUE_LABEL_JA[parent][v] : v;
};
const statusJa = s => valueLabel("status", s || "");
const HIDDEN = new Set(["id","title","state_labels","links","link_labels"]);
// 基本情報に入れる欄とその順序（Markdown側の BASIC_KEYS と同じ）。
const BASIC_KEYS = ["type","domain","status","phase","component","owner",
  "tags","source","priority","category","kind","automation","scope",
  "table","protocol","endpoint","method","auth","trigger","schedule",
  "entity","initial_state","reference","code_ref","verification_method"];
const META = new Set(BASIC_KEYS);
// 項目ページの節の順序。概要・理由の後に基本情報を置き、本文は
// 3.00定義の欄の並びに沿わせ、登録簿の参照、未決事項・確認待ちの
// 順にする（Markdown側と同じ）。
const FIELD_HEAD = ["description","summary","rationale"];
const FIELD_TAIL = ["uses_terms","uses_params","uses_design","uses_calendars","error_codes","log_events","metric_events","notification_events","changed_after_approval","change_units","open_questions","pending_confirmations"];
const FIELD_ORDER = {
  REQ:["constraints","examples"],
  FLOW:["stages"],
  SPEC:["preconditions","postconditions","inputs","outputs","rules","exceptions"],
  SCR:["screen_image","screen_image_reason","elements","actions","transitions"],
  IF:["participants","inputs","outputs","idempotency"],
  DATA:["attributes","relationships"],
  PDATA:["columns","indexes"],
  NFR:["measures"],
  PERM:["roles","matrix"],
  STATE:["states","transitions"],
  JOB:["job_dependencies","steps","retry"],
  DEP:["environments","components","steps","rollback"],
  OPS:["steps","escalation"],
  DES:["components"],
  DDES:["modules","processing"],
  DEC:["context","basis","delegation","decision","alternatives","consequences"],
  POL:["policy","exceptions"],
  TEST:["preconditions","steps"],
};
const FIELD_ORDER_DEFAULT = ["context","basis","delegation","decision","alternatives","consequences","policy","preconditions","postconditions","constraints","examples","participants","inputs","outputs","rules","elements","actions","states","transitions","attributes","relationships","columns","indexes","roles","matrix","environments","components","modules","processing","measures","job_dependencies","stages","steps","retry","rollback","escalation","idempotency","exceptions"];
const KEY_ORDER = ["id","name","label","title","term","aliases","definition","description","summary","rationale","kind","type","pattern","text","value","values","unit","target","threshold","measurement","condition","conditions","trigger","from","to","on","actor","stage","handoff","branches","action","confirm","expected","given","when","then","control","required","unique","primary_key","column","physical_type","length","min","max","min_length","max_length","format","default","example","rule","validations","constraint","ref","refs","criteria","code","message","http_status","handling","effect","role","system","system_id","provider","owner_dept","contact","contract_ref","job_ref","wait_for","sequence","duplicates","resend","idempotency_key","source_ref","target_ref","key_fields","conversion","unmatched","multiple","contract_version","valid_from","valid_until","valid_to","successor_ref","file","binding","responsibility","depends_on","args","returns","exceptions","steps","calls","option","rejected_reason","before","after","note","notes","status","version","owner","created","updated","tags","artifact","environment","cardinality","key","nullable"];
const KEY_RANK = Object.fromEntries([...KEY_ORDER, ...FIELD_HEAD, ...Object.values(FIELD_ORDER).flat(), ...FIELD_TAIL].map((k, i) => [k, i]));
const byKeyOrder = (a, b) => (KEY_RANK[a] ?? 1e9) - (KEY_RANK[b] ?? 1e9) || String(a).localeCompare(String(b));
// Table column order per row shape, mirroring the generated
// Markdown tables: identifying columns first, details after.
// Rows matching no shape keep the canonical key order.
const TABLE_SHAPES = [
  [["target","role","effect"], ["target","role","action","effect","condition"]],
  [["name","kind","description"], ["name","kind","description"]],
  [["action","calls"], ["action","calls","destination","condition"]],
  [["actor","action","completion"], ["actor","action","completion"]],
  [["target","kind","cardinality"], ["target","kind","cardinality","description"]],
  [["name","artifact","environment"], ["name","artifact","environment"]],
  [["name","path","responsibility"], ["name","path","responsibility"]],
  [["name","responsibility","technology"], ["name","responsibility","technology"]],
  [["name","description"], ["name","description"]],
  [["from","to"], ["from","to","trigger","condition","action"]],
  [["on","to"], ["on","to"]],
  [["status","body"], ["status","body","description"]],
  [["column","physical_type"], ["name","column","physical_type","length","required","primary_key","unique","default","description"]],
  [["code","condition"], ["code","condition","message"]],
  [["action"], ["action","expected","confirm"]],
  [["indicator","goal"], ["indicator","goal","method"]],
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
  [["job_ref"], ["job_ref","condition"]],
  [["ref"], ["ref","version","fixed_at"]],
  [["id","text"], ["id","pattern","text"]],
  [["what"], ["what","owner","evidence","blocks","how","fallback","due"]],
  [["item"], ["item","since","via"]],
  [["target","rule"], ["target","rule","tokens","rationale"]],
  [["name","args"], ["name","args","returns","exceptions","steps"]],
  [["path"], ["path","description","children"]],
  [["name","initial","final"], ["name","initial","final"]],
  [["name"], ["name","label","type","values","control","required","nullable","rule","unique","key","default","example","format","pattern","length","min_length","max_length","min","max","constraint","validations","ref","reference","description"]],
];
function tableCols(rows) {
  // 任意欄が全行空の列は出さない（Markdown側と同じ）。
  const present = [...new Set(rows.flatMap(x => Object.keys(x)))]
    .filter(c => rows.some(r => r[c] !== null && r[c] !== undefined
      && r[c] !== "" && !(Array.isArray(r[c]) && !r[c].length)));
  for (const [required, cols] of TABLE_SHAPES) {
    if (rows.every(r => required.every(k => k in r) && Object.keys(r).every(k => cols.includes(k))))
      return [...cols.filter(c => present.includes(c)),
              ...present.filter(c => !cols.includes(c)).sort(byKeyOrder)];
  }
  return present.sort(byKeyOrder);
}
// Nested labels that depend on the parent field: a participant's
// role is 役割, not the permission matrix's ロール.
const NESTED_FIELD_LABEL = {participants:{role:"役割"},inputs:{rule:"制約"},relationships:{target:"相手"},attributes:{reference:"参照先"},transitions:{action:"動作"},measures:{method:"測定方法"},indexes:{columns:"対象列"},notifications:{event:"イベント名",trigger:"契機",channel:"通知手段",recipient:"宛先",message:"通知内容"},events:{event:"イベント名",trigger:"契機",fields:"記録項目"},systems:{purpose:"用途",contact:"連絡先"},metrics:{source:"計測元"},calendars:{exceptions:"例外日"}};
const TYPE_FIELD_LABEL = {SPEC:{verification_method:"確認方法（既定）"},SCR:{transitions:"画面遷移"},POL:{reference:"外部文書"},TEST:{kind:"テストの種類"},PDATA:{columns:"列"}};
const DIAGRAM_FIELD = {STATE:"transitions",SCR:"transitions",FLOW:"stages",DES:"components",DDES:"modules",IF:"participants",JOB:"job_dependencies",DATA:"attributes"};
const esc = s => String(s ?? "").replace(/[&<>"']/g, c => ({"&":"&amp;","<":"&lt;",">":"&gt;",'"':"&quot;","'":"&#39;"}[c]));
const itemTitle = item => String(item?.title ?? "").trim();
const itemName = (item, id = item?.id) => {
  const title = itemTitle(item);
  return title ? `${title}（${id}）` : id;
};
const itemLink = item => `<a href="#${esc(item.id)}">${esc(itemName(item))}</a>`;
const statusClass = s => ["承認済み","完了"].includes(s) ? "approved"
  : ["承認待ち","提示待ち","提示中","承認後に変更","承認履歴と比較不能","未決事項あり"].includes(s) ? "draft"
  : ["取り下げ","取り下げた変更の対象"].includes(s) ? "deprecated" : "";

function icon(path, size = 16) {
  return `<svg width="${size}" height="${size}" viewBox="0 0 24 24" aria-hidden="true" fill="none" stroke="currentColor" stroke-width="2" stroke-linecap="round" stroke-linejoin="round"><path d="${path}"/></svg>`;
}

function stateBadge(state) {
  const kind = statusClass(state);
  const path = kind === "approved" ? "M4 12l5 5L20 6"
    : kind === "deprecated" ? "M6 6l12 12M18 6L6 18"
    : state === "承認後に変更" || state === "承認履歴と比較不能" || state === "未決事項あり" ? "M12 3L2 21h20zM12 9v5M12 17v.1"
    : kind === "draft" ? "M12 3a9 9 0 1 0 0 18a9 9 0 1 0 0-18M12 7v5l3 2"
    : "M3 12h18";
  return `<span class="badge ${kind}">${icon(path)}${esc(state)}</span>`;
}

// 代表状態と追加の印を、状態絞り込みと同じ語彙で表示する。
const stateBadges = item => (item.state_labels || [item.status])
  .filter(Boolean).map(stateBadge).join("");
// 削除された登録簿行は実在しないので、存在しないアンカーへの
// リンクにせずラベルだけにする（Markdown側の _node_cell と同じ）。
const nodeCell = (key, label) => {
  if (byId[key]) return itemLink(byId[key]);
  if (String(key).includes(":")) {
    const [kind, name] = [String(key).split(":")[0], String(key).slice(String(key).indexOf(":") + 1)];
    const legacy = kind === "external_systems" ? "systems" : kind;
    if (DATA.registries[legacy] && registryEntry(legacy, name))
      return `<a href="#_registry/${legacy}/${encodeURIComponent(name)}">${esc(label)}</a>`;
  }
  return esc(label);
};
const questionCell = q => q.kind === "item" && byId[q.id] ? itemLink(byId[q.id])
  : q.kind === "change" ? `<a href="#_changes/${encodeURIComponent(q.stem)}">${esc(q.id)}</a>`
  : esc(q.label);
const sourceCell = row => row.kind === "item" && byId[row.id] ? itemLink(byId[row.id])
  : `<a href="#_changes/${encodeURIComponent(row.stem)}">${esc(row.id)}</a>`;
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
const TABLE_COMPARE_PARENTS = new Set(["matrix","fields","transitions","indexes","participants","job_dependencies","table_refs","records","parameters","systems","calendars","tokens","holidays","uses_params","uses_terms","uses_design","uses_calendars","elements","relationships","modules"]);
const TABLE_STACK_PARENTS = new Set(["exceptions","alternatives","steps","actions","pending_confirmations","metrics","messages","validations","os_permissions","stages","components","classes","functions","mapping","environments","directories","acceptance","criteria","changes","impacts","terms","logs","errors","error_codes","log_events","metric_events","notification_events","notifications","glossary","decisions","design_rules","examples","channels","applied_versions"]);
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
  if (!rows) return '<p class="body">ありません。</p>';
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
  && Object.keys(x).every(k => ["action", "actor", "expected", "completion"].includes(k)));
// 表の中で項目を指す列。IDだけでなく題名付きのリンクにする
// （Markdown側の _REF_COLUMNS と同じ）。
const REF_COLUMNS = new Set(["calls","destination","to","target",
  "job_ref","reference","ref","entity"]);
function valueHtml(v, parent, ctx) {
  if (v === null || v === undefined || v === "") return "";
  if (typeof v === "boolean") return v ? "はい" : "いいえ";
  if (typeof v !== "object") {
    if (REF_COLUMNS.has(parent) && byId[v]) return itemLink(byId[v]);
    return esc(valueLabel(parent, v, ctx));
  }
  if (Array.isArray(v)) {
    if (!v.length) return "";
    if (v.every(x => x === null || typeof x !== "object")) {
      if (parent === "columns")
        return esc(v.map(x => valueLabel(parent, x, ctx)).join("、"));
      return "<ul>" + v.map(x => `<li>${esc(valueLabel(parent, x, ctx))}</li>`).join("") + "</ul>";
    }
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

function ruleMethodLabel(rule, defaultMethod) {
  if (rule.verification_method) return valueLabel("verification_method", rule.verification_method);
  return defaultMethod ? valueLabel("verification_method", defaultMethod) + "（既定）" : "未指定";
}

function rulesHtml(rules, defaultMethod) {
  if (!rules || typeof rules !== "object") return valueHtml(rules);
  const groups = RULE_GROUP;
  const groupRank = g => { const i = Object.keys(groups).indexOf(g); return i < 0 ? 99 : i; };
  return Object.entries(rules).sort(([a], [b]) => groupRank(a) - groupRank(b) || a.localeCompare(b)).map(([group, list]) => {
    if (!Array.isArray(list) || !list.length) return "";
    const lis = list.map(r => {
      if (!r || typeof r !== "object") return `<li>${esc(r)}</li>`;
      const method = ruleMethodLabel(r, defaultMethod);
      const note = r.verification_note?.trim()
        ? `<span class="rule-check">${label("verification_note")}　${esc(r.verification_note)}</span>` : "";
      return `<li><span class="rule-id">${esc(r.id || "")}</span>${esc(r.text || "")}`
        + `<span class="rule-check">${label("verification_method")}　${esc(method)}</span>${note}</li>`;
    }).join("");
    return `<h4>${esc(groups[group] || group)}</h4><ul>${lis}</ul>`;
  }).join("");
}

function graphItem(item, id = item?.id) {
  const title = itemTitle(item);
  return {name: itemName(item, id), lines: title ? [shorten(title, 11), `（${id}）`] : [id]};
}

// 同じ向きの矢印を初出順にまとめる。逆向きは別の組として扱う。
function cleanLabel(value) {
  return String(value ?? "").replace(/[\\r\\n]+/g, " ").trim();
}

function mergeEdges(edges) {
  const groups = new Map();
  for (const e of edges) {
    const key = JSON.stringify([e.from, e.to]);
    if (!groups.has(key)) groups.set(key, {edge: e, labels: new Set()});
    const label = cleanLabel(e.label);
    if (label) groups.get(key).labels.add(label);
  }
  return [...groups.values()].map(({edge, labels}) =>
    ({...edge, parts: [...labels], label: [...labels].join("、")}));
}

// 表示幅を抑え、折り返した行を含めて配置とviewBoxを計算する。
function edgeLabel({label, parts = [label]}) {
  return wrapDiagramText(parts, 138, true);
}

function wrapDiagramText(parts, limit, keepComma = false) {
  const rows = [];
  const size = c => c.codePointAt(0) > 0x2e7f || /[MW]/.test(c) ? 11.5 : 7;
  const measure = text => [...text].reduce((sum, c) => sum + size(c), 0);
  let line = "";
  parts.forEach((part, index) => {
    const separator = index ? "、" : "";
    if (line && measure(line + separator + part) > limit) {
      rows.push(line + separator);
      line = "";
    } else {
      line += separator;
    }
    for (const c of part) {
      if ((!keepComma || c !== "、") && measure(line + c) > limit) {
        rows.push(line);
        line = "";
      }
      line += c;
    }
  });
  rows.push(line);
  // 縁取りと文字の上下の余白を含めた矩形。
  return {rows, w: Math.max(...rows.map(measure)) + 8, h: rows.length * 15 + 6};
}

function labelBox({x, y, anchor, w, h}) {
  const left = anchor === "start" ? x : anchor === "end" ? x - w : x - w / 2;
  return [left, y - 13, left + w, y - 13 + h];
}

// 同じ横幅にかかる節点・配置済みラベルの上下端から、最も近い空きを選ぶ。
function labelY(label, boxes, linePts, lineBoxes) {
  const [left, , right] = labelBox(label);
  const overlaps = ([x0, , x1]) => x0 < right && x1 > left;
  const obstacles = boxes.filter(overlaps);
  const lineY = label.forward ? [] :
    linePts.filter(([x]) => left < x && x < right).map(([, y]) => y);
  if (label.forward) {
    // 矢印の通る範囲も節点と同じ障害物として扱い、その上下端を候補にする。
    obstacles.push(...lineBoxes.filter(overlaps));
  }
  const candidates = [label.y];
  if (label.minY !== undefined) candidates.push(label.minY + 13);
  if (label.maxY !== undefined) candidates.push(label.maxY - label.h + 13);
  for (const [, top, , bottom] of obstacles) {
    candidates.push(top - label.h + 13, bottom + 13);
  }
  let best = Infinity, chosen;
  for (const y of candidates) {
    const top = y - 13, bottom = top + label.h;
    if (top < label.minY || bottom > label.maxY ||
        obstacles.some(([, a, , b]) => top < b && bottom > a)) continue;
    let score = Math.abs(y - label.y);
    for (const py of lineY) {
      if (top < py && py < bottom) score += 10;
    }
    if (score < best) {
      best = score;
      chosen = y;
    }
  }
  return chosen;
}

function placeLabels(labels, pos, bw, bh, linePts = [], lineBoxes = []) {
  const boxes = pos.map(([x, y]) =>
    [x - bw / 2 - 3, y - bh / 2 - 3, x + bw / 2 + 3, y + bh / 2 + 3]);
  for (const label of labels) {
    let y = labelY(label, boxes, linePts, lineBoxes);
    if (y === undefined && label.opposite) {
      Object.assign(label, label.opposite);
      y = labelY(label, boxes, linePts, lineBoxes);
    }
    if (y === undefined && label.band) return label;
    label.y = y ?? label.y;
    boxes.push(labelBox(label));
  }
}

function edgeText({x, y, anchor, rows}) {
  const content = rows.length === 1 ? esc(rows[0]) : rows.map((row, i) =>
    `<tspan x="${x}" dy="${i ? 15 : 0}">${esc(row)}</tspan>`).join("");
  return `<text x="${x}" y="${y}" text-anchor="${anchor}" font-size="11.5" fill="var(--muted)" stroke="var(--panel)" stroke-width="3.5" style="paint-order:stroke">${content}</text>`;
}

function graphSvg(nodes, edges) {
  // Nodes are strings or item labels. Edge endpoints are node indexes.
  const n = nodes.length;
  if (!n) return "";
  const bw = 150, bh = 46;
  const sizes = new Map(edges.map(e => [e, edgeLabel(e)]));
  const labelWidth = Math.max(0, ...[...sizes.values()].map(l => l.w));
  const labelHeight = Math.max(0, ...[...sizes.values()].map(l => l.h));
  const pitch = Math.max(190, bw + labelWidth + 16);
  const W = Math.max(360, n * pitch);
  let H = n <= 3 ? Math.max(190, 2 * (labelHeight + 60)) : Math.max(340, labelHeight + 180);
  const cx = W / 2, cy = H / 2;
  const pos = nodes.map((_, i) => {
    if (n === 1) return [cx, cy];
    if (n <= 3) return [W * (i + 0.5) / n, cy];
    const a = -Math.PI / 2 + i * 2 * Math.PI / n;
    return [cx + Math.cos(a) * (W / 2 - 105), cy + Math.sin(a) * (H / 2 - 55)];
  });
  // 自己参照のラベルはループの上に置く。
  const topPad = Math.max(0, ...edges.filter(e => e.from === e.to)
    .map(e => 82 + sizes.get(e).h - pos[e.from][1]));
  pos.forEach(p => { p[1] += topPad; });
  H += topPad;
  let defs = `<defs><marker id="arr" viewBox="0 0 10 10" refX="9" refY="5" markerWidth="5.5" markerHeight="5.5" orient="auto-start-reverse"><path d="M0,0 L10,5 L0,10 z" fill="var(--accent)"/></marker></defs>`;
  // 逆向きの矢印を別の曲線に載せる。
  const pairs = new Set(edges.map(e => e.from + ">" + e.to));
  let lines = "";
  const labels = [];
  edges.forEach((e, idx) => {
    const [x1, y1] = pos[e.from], [x2, y2] = pos[e.to];
    if (e.from === e.to) {
      lines += `<path d="M ${x1 - 30} ${y1 - bh / 2} C ${x1 - 55} ${y1 - 85}, ${x1 + 55} ${y1 - 85}, ${x1 + 30} ${y1 - bh / 2}" fill="none" stroke="var(--accent)" stroke-width="1.8" marker-end="url(#arr)"/>`;
      if (e.label) {
        const label = sizes.get(e);
        labels.push({...label, x: x1, y: y1 - 66 - label.h, anchor: "middle", maxY: y1 - 66});
      }
      return;
    }
    const dx = x2 - x1, dy = y2 - y1, len = Math.hypot(dx, dy) || 1;
    const ux = dx / len, uy = dy / len;
    const dir = e.from < e.to ? 1 : -1;
    const nx = -uy * dir, ny = ux * dir;
    const mutual = pairs.has(e.to + ">" + e.from);
    const skip = n <= 3 && Math.abs(e.from - e.to) > 1;
    const bend = skip ? 100 : mutual ? 28 : (idx % 2 === 0 ? 1 : -1) * Math.min(38, len * 0.16);
    const shift = mutual ? -6 * dir : 0;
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
    lines += `<path d="M ${sx} ${sy} Q ${mx} ${my} ${tx} ${ty}" fill="none" stroke="var(--accent)" stroke-width="1.8" marker-end="url(#arr)"/>`;
    if (e.label) {
      const label = sizes.get(e);
      const x = mx - (mutual ? uy * 22 : 0);
      const offset = mutual ? 22 : 0;
      const y = y1 === y2
        ? my + Math.sign(my - y1) * offset + (my < y1 ? -label.h : 0) + 13
        : my + ux * offset - label.h / 2 + 13;
      const limits = y1 === y2 ? (my < y1 ? {maxY: y1} : {minY: y1}) : {};
      labels.push({...label, x: Math.max(80, Math.min(W - 80, x)), y, anchor: "middle", ...limits});
    }
  });
  placeLabels(labels, pos, bw, bh);
  const minY = Math.min(0, ...labels.map(l => labelBox(l)[1] - 8));
  H = Math.max(H, ...labels.map(l => labelBox(l)[3] + 8));
  const boxes = nodes.map((label, i) => {
    const [x, y] = pos[i];
    const name = label?.name ?? String(label);
    const lines2 = label?.lines ?? (name.length > 13 ? [name.slice(0, 13), name.slice(13, 26)] : [name]);
    const text = lines2.map((t, j) =>
      `<text x="${x}" y="${y + (j - (lines2.length - 1) / 2) * 16 + 5}" text-anchor="middle" font-size="13" font-weight="700" fill="var(--ink)">${esc(t)}</text>`).join("");
    return `<g><title>${esc(name)}</title><rect x="${x - bw / 2}" y="${y - bh / 2}" width="${bw}" height="${bh}" rx="10" fill="var(--card)" stroke="var(--ink)" stroke-width="1.6"/>${text}</g>`;
  }).join("");
  return figureBlock(`<div class="diagram"><svg viewBox="0 ${minY} ${W} ${H - minY}" width="${W}" style="--diagram-w:${W}px" role="img">${defs}${lines}${boxes}${labels.map(edgeText).join("")}</svg></div>`);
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

function layeredSvg(nodes, edges, initial, longest, wide, preset, bw = 150) {
  const n = nodes.length;
  if (!n) return "";
  const bh = Math.max(46, ...nodes.map(node => (node.lines?.length || 0) * 16 + 14));
  const sizes = new Map(edges.map(e => [e, edgeLabel(e)]));
  const colPitch = Math.max(272, ...[...sizes.values()].map(l => bw + l.w + 16));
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
  // 同じ段の矢印は右向きを上、左向きを下に置く。段をまたぐ矢印の
  // ラベルには、その上下の領域を除いた段間の空きを使う。
  const above = rows.map(() => 0), below = rows.map(() => 0);
  const gaps = rows.map((_, i) => Math.max(58, 20 + (gapUse[i] || 0) * 10));
  for (const e of edges) {
    const l = layer[e.from], {h} = sizes.get(e);
    if (kind(e) === "side") {
      const band = col[e.to] > col[e.from] ? above : below;
      const clearance = Math.abs(col[e.to] - col[e.from]) > 1 ? 60 : 10;
      band[l] = Math.max(band[l], h + clearance);
    } else if (kind(e) === "forward") {
      gaps[l] = Math.max(gaps[l], h + 24);
    } else if (kind(e) === "self") {
      above[l] = Math.max(above[l], h + 12);
    }
  }
  // Self loops bulge from the left side of their box, so they do
  // not cross the forward line entering from above; the left
  // padding grows so a long loop label is not cut off (#642).
  let leftPad = 16;
  for (const e of edges) {
    if (kind(e) === "self")
      leftPad = Math.max(leftPad, 60 + sizes.get(e).w - col[e.from] * colPitch);
  }
  // ラベルが収まらないときは、その段の余白を広げて矢印も引き直す。
  const gapLimit = gaps.slice();
  for (const e of edges) {
    if (kind(e) === "forward" && e.label) gapLimit[layer[e.from]] += sizes.get(e).h;
  }
  const outside = new Set();
  const layout = {bw, bh, sizes, colPitch, layer, layerCount, col, maxCols, kind,
    above, below, gaps, gapLimit, leftPad, outside};
  for (;;) {
    const result = drawLayers(nodes, edges, longest, wide, layout);
    if (typeof result === "string") return result;
    // 縦に並べる余裕があっても矢印が横幅を塞ぐ場合は、図の右側に逃がす。
    if (result.forward && !outside.has(result.forward) && gaps[result.layer] >= gapLimit[result.layer])
      outside.add(result.forward);
    else
      result.band[result.layer] += result.h;
  }
}

function drawLayers(nodes, edges, longest, wide, layout) {
  const {bw, bh, sizes, colPitch, layer, layerCount, col, maxCols, kind,
    above, below, gaps, gapLimit, leftPad, outside} = layout;
  const n = nodes.length;
  const rowTop = [Math.max(40, above[0] + 12)];
  for (let l = 1; l < layerCount; l++) {
    rowTop.push(rowTop[l - 1] + bh + below[l - 1] + gaps[l - 1] + above[l]);
  }
  const pos = nodes.map((_, i) => [
    leftPad + col[i] * colPitch + bw / 2,
    rowTop[layer[i]] + bh / 2]);
  const gridRight = leftPad + (maxCols - 1) * colPitch + bw;
  let H = rowTop[layerCount - 1] + bh + below[layerCount - 1] + 24;
  const labels = [], sideLabels = [];
  const addLabel = (x, center, anchor, e, limits = {}) => {
    if (!e.label) return;
    const label = sizes.get(e);
    const list = limits.band === above || limits.band === below ? sideLabels : labels;
    list.push({...label, x, y: center - label.h / 2 + 13, anchor, ...limits});
  };
  let defs = `<defs><marker id="arr" viewBox="0 0 10 10" refX="9" refY="5" markerWidth="5.5" markerHeight="5.5" orient="auto-start-reverse"><path d="M0,0 L10,5 L0,10 z" fill="var(--accent)"/></marker></defs>`;
  let lines = "";
  // 描画範囲とラベルの配置に使う矢印の点と、交差判定用の矩形。
  const linePts = [], lineBoxes = [];
  const cover = points => {
    const xs = points.map(p => p[0]), ys = points.map(p => p[1]);
    lineBoxes.push([Math.min(...xs) - 1, Math.min(...ys) - 1,
      Math.max(...xs) + 1, Math.max(...ys) + 1]);
  };
  const segPts = (a, b) => {
    cover([a, b]);
    for (let t = 0; t <= 24; t++) {
      linePts.push([a[0] + (b[0] - a[0]) * t / 24, a[1] + (b[1] - a[1]) * t / 24]);
    }
  };
  // ベジェ曲線は制御点の凸包に収まる。分割した各区間を矩形で覆い、
  // 標本点の間を通る線も交差判定に含める。
  const midpoint = (a, b) => [(a[0] + b[0]) / 2, (a[1] + b[1]) / 2];
  const coverCubic = (a, c1, c2, b, depth) => {
    if (!depth) {
      cover([a, c1, c2, b]);
      return;
    }
    const p = midpoint(a, c1), q = midpoint(c1, c2), r = midpoint(c2, b);
    const s = midpoint(p, q), t = midpoint(q, r), m = midpoint(s, t);
    coverCubic(a, p, s, m, depth - 1);
    coverCubic(m, t, r, b, depth - 1);
  };
  const cubicPts = (a, c1, c2, b) => {
    coverCubic(a, c1, c2, b, 5);
    for (let t = 0; t <= 24; t++) {
      const u = t / 24;
      linePts.push([(1 - u) ** 3 * a[0] + 3 * (1 - u) ** 2 * u * c1[0]
          + 3 * (1 - u) * u ** 2 * c2[0] + u ** 3 * b[0],
        (1 - u) ** 3 * a[1] + 3 * (1 - u) ** 2 * u * c1[1]
          + 3 * (1 - u) * u ** 2 * c2[1] + u ** 3 * b[1]]);
    }
  };
  // Connection slots along each box's top and bottom edges, so
  // different destinations and return edges land at distinct points (#596).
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
  const laneEdges = [...backEdges, ...skipEdges].sort((a, b) =>
    Math.abs(layer[b.from] - layer[b.to]) - Math.abs(layer[a.from] - layer[a.to]));
  // 内側の経路のラベルと、その左右の余白を確保してから次の経路を置く。
  const laneX = new Map();
  const labelGap = 8;
  let nextX = gridRight + 42;
  for (const e of laneEdges.reverse()) {
    laneX.set(e, nextX);
    nextX += Math.max(38, sizes.get(e).w + 2 * labelGap);
  }
  const gapSeen = {};
  const gapY = (e, l) => {
    const slot = gapSeen[l] = (gapSeen[l] || 0) + 1;
    return rowTop[l] + bh + below[l] + 10 + (slot - 1) * 10;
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
  edges.forEach(e => {
    const [x1, y1] = pos[e.from], [x2, y2] = pos[e.to];
    const k = kind(e);
    if (k === "self") {
      const lx = x1 - bw / 2;
      lines += `<path d="M ${lx} ${y1 + 11} C ${lx - 46} ${y1 + 32}, ${lx - 46} ${y1 - 32}, ${lx - 3} ${y1 - 11}" fill="none" stroke="var(--accent)" stroke-width="1.8" marker-end="url(#arr)"/>`;
      cubicPts([lx, y1 + 11], [lx - 46, y1 + 32],
        [lx - 46, y1 - 32], [lx - 3, y1 - 11]);
      addLabel(lx - 52, y1 - bh / 2 - 8 - sizes.get(e).h / 2, "end", e);
      return;
    }
    if (k === "back") {
      const xb = laneX.get(e);
      const {gy1, gy2} = backRoute.get(e);
      const sx = x1 + slotOff(bottomSlots[e.from], e), sy = y1 + bh / 2;
      const tx = x2 + slotOff(bottomSlots[e.to], e), ty = y2 + bh / 2 - 2;
      lines += `<path d="M ${sx} ${sy} L ${sx} ${gy1 - 10} Q ${sx} ${gy1} ${sx + 10} ${gy1} L ${xb - 10} ${gy1} Q ${xb} ${gy1} ${xb} ${gy1 - 10} L ${xb} ${gy2 + 10} Q ${xb} ${gy2} ${xb - 10} ${gy2} L ${tx + 10} ${gy2} Q ${tx} ${gy2} ${tx} ${gy2 - 10} L ${tx} ${ty}" fill="none" stroke="var(--accent)" stroke-width="1.6" stroke-dasharray="5 3" marker-end="url(#arr)"/>`;
      segPts([sx, sy], [sx, gy1]); segPts([sx, gy1], [xb, gy1]);
      segPts([xb, gy1], [xb, gy2]); segPts([xb, gy2], [tx, gy2]);
      segPts([tx, gy2], [tx, ty]);
      addLabel(xb + labelGap, (gy1 + gy2) / 2, "start", e);
      H = Math.max(H, gy1 + 16);
      return;
    }
    if (k === "side") {
      const dir = x2 > x1 ? 1 : -1;
      const sx = x1 + dir * bw / 2, ex = x2 - dir * bw / 2;
      const sySide = y1 + sideEndOff.get(e).from;
      const eySide = y2 + sideEndOff.get(e).to;
      const l = layer[e.from];
      const limits = dir > 0
        ? {band: above, layer: l, minY: rowTop[l] - above[l], maxY: y1 - 5}
        : {band: below, layer: l, minY: y1 + 5, maxY: rowTop[l] + bh + below[l]};
      const half = sizes.get(e).h / 2;
      if (Math.abs(col[e.to] - col[e.from]) > 1) {
        const arc = y1 - dir * (bh / 2 + 58);
        lines += `<path d="M ${sx} ${sySide} C ${sx + dir * 40} ${arc}, ${ex - dir * 40} ${arc}, ${ex} ${eySide}" fill="none" stroke="var(--accent)" stroke-width="1.8" marker-end="url(#arr)"/>`;
        cubicPts([sx, sySide], [sx + dir * 40, arc],
          [ex - dir * 40, arc], [ex, eySide]);
        addLabel((sx + ex) / 2, arc - dir * half, "middle", e, limits);
      } else {
        lines += `<line x1="${sx}" y1="${sySide}" x2="${ex}" y2="${eySide}" stroke="var(--accent)" stroke-width="1.8" marker-end="url(#arr)"/>`;
        segPts([sx, sySide], [ex, eySide]);
        addLabel((sx + ex) / 2, y1 - dir * (16 + half), "middle", e, limits);
      }
      return;
    }
    // Forward edge, one or more layers down.
    const sx = x1 + slotOff(bottomSlots[e.from], e), sy = y1 + bh / 2;
    const ex = x2 + slotOff(topSlots[e.to], e), ey = y2 - bh / 2;
    if (skipRoute.has(e)) {
      const xb = laneX.get(e);
      const {gy1, gy2} = skipRoute.get(e);
      lines += `<path d="M ${sx} ${sy} L ${sx} ${gy1 - 10} Q ${sx} ${gy1} ${sx + 10} ${gy1} L ${xb - 10} ${gy1} Q ${xb} ${gy1} ${xb} ${gy1 + 10} L ${xb} ${gy2 - 10} Q ${xb} ${gy2} ${xb - 10} ${gy2} L ${ex + 10} ${gy2} Q ${ex} ${gy2} ${ex} ${gy2 + 10} L ${ex} ${ey}" fill="none" stroke="var(--accent)" stroke-width="1.8" marker-end="url(#arr)"/>`;
      segPts([sx, sy], [sx, gy1]); segPts([sx, gy1], [xb, gy1]);
      segPts([xb, gy1], [xb, gy2]); segPts([xb, gy2], [ex, gy2]);
      segPts([ex, gy2], [ex, ey]);
      addLabel(xb + labelGap, (gy1 + gy2) / 2, "start", e);
      return;
    }
    const skip = layer[e.to] - layer[e.from] > 1;
    // A skipping edge bulges far enough to clear the boxes in
    // the layers between (the curve reaches three quarters of
    // the bend), instead of passing behind them (#643).
    const bend = skip ? (x2 >= x1 ? 150 : -150) : 0;
    lines += `<path d="M ${sx} ${sy} C ${sx + bend} ${sy + (ey - sy) / 3}, ${ex + bend} ${ey - (ey - sy) / 3}, ${ex} ${ey}" fill="none" stroke="var(--accent)" stroke-width="1.8" marker-end="url(#arr)"/>`;
    cubicPts([sx, sy], [sx + bend, sy + (ey - sy) / 3],
      [ex + bend, ey - (ey - sy) / 3], [ex, ey]);
    const l = layer[e.from];
    let minY = sy + below[l];
    const maxY = ey - above[layer[e.to]];
    let limits;
    // 戻り経路の最後の水平線までを先に確保し、残りの段間にラベルを置く。
    // 収まらなければ placeLabels が段間の拡張と再描画を要求する。
    if (!skip) {
      minY += (gapSeen[l] || 0) * 10 + 8;
      limits = {band: gaps, layer: l, minY, maxY: maxY - 8, forward: e};
    }
    const center = (minY + maxY) / 2;
    const tryOpposite = topSlots[e.to].length > 1 && gaps[l] >= gapLimit[l];
    if (col[e.from] === col[e.to] && !skip) {
      if (tryOpposite)
        limits.opposite = {x: Math.min(sx, ex) - 10, anchor: "end"};
      addLabel(Math.max(sx, ex) + 10, center, "start", e, limits);
    } else if (skip) {
      // Just outside the bulge, so the text does not sit on the
      // curve itself (#643).
      const apex = (sx + ex) / 2 + bend * 0.75;
      addLabel(apex + (bend > 0 ? 10 : -10), center,
        bend > 0 ? "start" : "end", e);
    } else {
      // 分岐先の側に置き、折り返しの最上段・最下段でも斜線を避ける。
      const dir = ex > sx ? 1 : -1;
      const half = sizes.get(e).h / 2;
      const edgeX = y => sx + (ex - sx) * (y - sy) / (ey - sy);
      // 合流時は内側が隣の矢印で塞がるため、外側も候補にする。
      if (tryOpposite) {
        const t = (center - half - sy) / (ey - sy);
        const x = sx + (ex - sx) * t * t * (3 - 2 * t);
        limits.opposite = {x: x - dir * 10, anchor: dir > 0 ? "end" : "start"};
      }
      addLabel(edgeX(center + half) + dir * 10, center, dir > 0 ? "start" : "end", e, limits);
    }
  });
  if (outside.size) {
    const right = lineBoxes.reduce((x, box) => Math.max(x, box[2]), gridRight);
    for (const label of labels) {
      if (!outside.has(label.forward)) continue;
      label.opposite = null;
      label.x = right + labelGap;
      label.anchor = "start";
    }
  }
  const overflow = placeLabels([...sideLabels, ...labels], pos, bw, bh, linePts, lineBoxes);
  if (overflow) return overflow;
  labels.push(...sideLabels);
  labels.forEach(l => { H = Math.max(H, labelBox(l)[3] + 8); });
  let W = gridRight + 16;
  if (laneEdges.length) W = Math.max(W, laneX.get(laneEdges[laneEdges.length - 1]) + 24);
  labels.forEach(l => {
    const [, , x1] = labelBox(l);
    W = Math.max(W, x1 + 14);
  });
  linePts.forEach(([px]) => { W = Math.max(W, px + 14); });
  const labelSvg = labels.map(edgeText).join("");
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
    minY = Math.min(minY, labelBox(l)[1] - 8);
  });
  linePts.forEach(([px, py]) => {
    minX = Math.min(minX, px - 4);
    minY = Math.min(minY, py - 4);
    H = Math.max(H, py + 4);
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
  return {keys, nodes: keys.map(label), edges: mergeEdges(edges)};
}

function screensPage() {
  const {nodes, edges} = screenGraph();
  let h = `<div class="card"><span class="badge">プロジェクト共通</span>`
    + `<h2 class="title">画面遷移図</h2>`;
  if (!edges.length)
    return h + `<p class="body">画面遷移が記録された画面はありません。</p></div>`;
  h += `<p class="body">全画面の遷移を上から下へ描いています。上段が入口画面（他の画面から遷移されない画面）で、矢印は遷移の向き、ラベルは遷移の操作を表します。戻り遷移は破線で右側を通ります。</p>`;
  h += screenSvg(nodes, edges);
  return h + "</div>";
}

// Build the full dependency graph (#660) so a job keeps its place
// in the longest chain even when only its immediate neighbours
// are shown. A missing predecessor still has a node of its own.
function jobGraph() {
  const keys = [], edges = [];
  const index = new Map();
  const nodeIndex = id => {
    if (!index.has(id)) { index.set(id, keys.length); keys.push(id); }
    return index.get(id);
  };
  for (const job of items) {
    if (prefix(job.id) !== "JOB" || !Array.isArray(job.job_dependencies)) continue;
    for (const dep of job.job_dependencies) {
      if (typeof dep?.job_ref !== "string" || !dep.job_ref.trim()) continue;
      edges.push({from: nodeIndex(dep.job_ref), to: nodeIndex(job.id), label: dep.condition});
    }
  }
  const byKey = new Map(items.map(i => [i.id, i]));
  return {keys, nodes: keys.map(id => graphItem(byKey.get(id), id)), edges: mergeEdges(edges)};
}

function diagramFor(item) {
  const t = prefix(item.id);
  if (t === "STATE" && Array.isArray(item.states) && item.states.length) {
    const names = item.states.map(s => typeof s === "object" ? s.name : s);
    const idx = Object.fromEntries(names.map((s, i) => [s, i]));
    const conditions = new Map(), transitions = [];
    for (const tr of item.transitions || []) {
      if (!(tr.from in idx && tr.to in idx)) continue;
      const from = idx[tr.from], to = idx[tr.to], trigger = cleanLabel(tr.trigger ?? tr.on);
      const key = JSON.stringify([from, to, trigger]);
      const condition = cleanLabel(tr.condition);
      if (!conditions.has(key)) conditions.set(key, new Set());
      conditions.get(key).add(condition);
      transitions.push({from, to, trigger, condition, key});
    }
    const edges = mergeEdges(transitions.map(({from, to, trigger, condition, key}) => ({
      from, to, label: conditions.get(key).size > 1
        ? `${trigger}（${condition || "条件なし"}）` : trigger
    })));
    return stateSvg(item.states.map((row, i) => names[i] === item.initial_state
      ? names[i] + "（初期）"
      : (typeof row === "object" && row.final) ? names[i] + "（終了）" : names[i]),
      edges, names.indexOf(item.initial_state));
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
    return screenSvg(keys.map(label), mergeEdges(edges), preset);
  }
  if (t === "FLOW" && Array.isArray(item.stages) && item.stages.length) {
    // 明示した次手順（分岐）がある手順は行順の次へは進まない。
    // 次手順が無いときだけ行順でつなぐ。Markdown図と同じ集合で、
    // ラベルは階層図の配置で図の幅からはみ出さない。
    const stages = item.stages;
    const indexByName = new Map(stages.map((st, i) => [st.name, i]));
    const labels = stages.map(st =>
      `${st.name || ""}\n担当: ${st.actor || ""}`);
    const edges = [];
    stages.forEach((st, i) => {
      if (Array.isArray(st.branches) && st.branches.length) {
        for (const b of st.branches) {
          if (!indexByName.has(b.to)) {
            indexByName.set(b.to, labels.length);
            labels.push(String(b.to || ""));
          }
          edges.push({from: i, to: indexByName.get(b.to),
            label: b.condition ?? ""});
        }
      } else if (i + 1 < stages.length) {
        edges.push({from: i, to: i + 1, label: st.handoff ?? ""});
      }
    });
    if (!edges.length) return "";
    // 手順IDを含む名前は照合に使い、表示だけを節点の幅で折り返す。
    const width = 200;
    const nodes = labels.map(name => ({
      name, lines: name.split("\\n").flatMap(line => wrapDiagramText([line], width - 26).rows)
    }));
    return layeredSvg(nodes, mergeEdges(edges), -1, false, true, undefined, width);
  }
  if ((t === "DES" || t === "DDES")) {
    const rows = (Array.isArray(item.components) && item.components.length)
      ? item.components
      : (Array.isArray(item.modules) ? item.modules : []);
    if (rows.length) {
      const names = rows.map(c => c.name);
      const edges = rows.flatMap((c, i) => (c.depends_on || [])
        .filter(d => names.includes(d)).map(d => ({from: i, to: names.indexOf(d), label: "依存"})));
      if (edges.length) return componentSvg(names, mergeEdges(edges));
      // 依存関係が記録されていない設計では、設計から構成要素への
      // 関係そのものを描く。
      return componentSvg([itemName(item), ...names],
        rows.map((c, i) => ({from: 0, to: i + 1,
          label: c.technology || c.path || ""})));
    }
  }
  if (t === "IF" && Array.isArray(item.participants) && item.participants.length >= 1) {
    // インターフェースを中心に、参加する外部システムへ役割を
    // ラベルにした矢印を描く。Markdown図・連携構成図と同じ集合。
    const names = [itemName(item)];
    const indexOf = system => {
      let j = names.indexOf(system, 1);
      if (j < 0) { j = names.length; names.push(system); }
      return j;
    };
    const edges = mergeEdges(item.participants.filter(p => p && p.system)
      .map(p => ({from: 0, to: indexOf(String(p.system)),
        label: p.role ?? ""})));
    return edges.length ? graphSvg(names, edges) : "";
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
      to: indices.indexOf(e.to), label: e.label, parts: e.parts}));
    return layeredSvg(indices.map(i => graph.nodes[i]), edges, -1, true, false,
      indices.map(i => layer[i]));
  }
  if (t === "DATA" && Array.isArray(item.attributes)) {
    // 属性の参照先と関係の矢印を、入ってくる向きも含めて描く。
    // 節点は項目ごとに1つで、Markdown図と同じ集合にする。
    const keys = [item.id], edges = [];
    const indexOf = id => {
      let j = keys.indexOf(id);
      if (j < 0) { j = keys.length; keys.push(id); }
      return j;
    };
    const relLabel = r => `${r.kind || ""}（${r.cardinality || ""}）`;
    for (const f of item.attributes)
      if (f && f.reference && byId[f.reference])
        edges.push({from: 0, to: indexOf(f.reference), label: f.name ?? ""});
    for (const r of item.relationships || [])
      if (r && byId[r.target])
        edges.push({from: 0, to: indexOf(r.target), label: relLabel(r)});
    for (const other of items) {
      if (other.id === item.id || prefix(other.id) !== "DATA") continue;
      for (const f of other.attributes || [])
        if (f && f.reference === item.id)
          edges.push({from: indexOf(other.id), to: 0, label: f.name ?? ""});
      for (const r of other.relationships || [])
        if (r && r.target === item.id)
          edges.push({from: indexOf(other.id), to: 0, label: relLabel(r)});
    }
    if (edges.length)
      return graphSvg(keys.map(id => graphItem(byId[id], id)), mergeEdges(edges))
        + `<p class="body">読み方　${esc(dataDiagramNote)}</p>`;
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
const REG_KEY = {glossary:["terms","term"],params:["parameters","name"],errors:["errors","code"],logs:["events","event"],systems:["systems","name"],metrics:["metrics","name"],calendars:["calendars","name"],design:["tokens","name"],notifications:["notifications","event"]};
// 登録簿ページの列。3.00の定義の欄だけを定義の順に出し、
// Markdownの登録簿ページと同じ列にする。
const REG_COLS = {glossary:Object.keys(DATA.glossary_columns),params:["name","value","unit","description"],design:["name","category","value","usage"],errors:["code","message","severity","remedy"],logs:["event","severity","trigger","fields"],systems:["name","purpose","contact"],metrics:["name","unit","aggregation","source"],calendars:["name","timezone","business_days","exceptions"],notifications:["event","trigger","channel","recipient","message"]};
const REG_REF = {
  uses_terms:{registry:"glossary",cols:Object.entries(DATA.glossary_columns)},
  uses_design:{registry:"design",cols:[["name","名前"],["category","分類"],["value","値"],["usage","使い方"]]},
  uses_calendars:{registry:"calendars",cols:[["name","名前"],["timezone","タイムゾーン"],["business_days","営業日の規則"],["exceptions","例外日"]]},
  uses_params:{registry:"params",cols:[["name","名前"],["value","値"],["unit","単位"],["description","説明"]]},
  error_codes:{registry:"errors",cols:[["code","コード"],["message","メッセージ"],["severity","重大度"],["remedy","対処"]]},
  log_events:{registry:"logs",cols:[["event","イベント名"],["severity","重大度"],["trigger","契機"],["fields","記録項目"]]},
  metric_events:{registry:"metrics",cols:[["name","名前"],["unit","単位"],["aggregation","集計方法"],["source","計測元"]]},
  notification_events:{registry:"notifications",cols:[["event","イベント名"],["trigger","契機"],["channel","通知手段"],["recipient","宛先"],["message","通知内容"]]},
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
  // 任意の値（真偽・一覧・対応付け）は valueHtml で読みやすく
  // 整形する。真偽は「はい／いいえ」で、Markdown側と同じ読み方。
  if (Array.isArray(v) && v.every(x => x === null || typeof x !== "object"))
    return esc(v.map(x => typeof x === "boolean" ? (x ? "はい" : "いいえ") : x).join("、"));
  return valueHtml(v, field);
}
function regRefHtml(field, keys) {
  const spec = REG_REF[field];
  if (!spec || !Array.isArray(keys) || !keys.length || !keys.every(k => typeof k === "string")) return null;
  const entries = keys.map(k => registryEntry(spec.registry, k));
  // A key missing from the registry falls back to the plain list
  // of names, as in the generated Markdown.
  if (entries.some(e => !e)) return null;
  const cols = spec.cols.filter(([f], j) => j === 0
    || entries.some(e => e[f] !== null && e[f] !== undefined
      && e[f] !== "" && !(Array.isArray(e[f]) && !e[f].length)));
  const head = cols.map(([, l]) => `<th>${esc(l)}</th>`).join("");
  const rows = entries.map((e, i) => "<tr>" + cols.map(([f, l], j) =>
    j === 0 ? `<td data-label="${esc(l)}"><a href="${registryHref(spec.registry, keys[i])}">${esc(keys[i])}</a></td>`
            : `<td data-label="${esc(l)}"${f === "message" ? ' class="multiline"' : ""}>${regCell(e[f], f)}</td>`).join("") + "</tr>").join("");
  // Parameters are looked up by value, so they stay a comparison
  // table; errors, log events and metric events are mostly
  // explanation, so they stack on a phone (#582).
  return tableHtml(field === "uses_params" ? "table-compare" : "table-stack", head, rows);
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
  // インラインコードの中の用語やリンク記法の例はリンクにしない。
  const byWord = new Map(GLOSS_TERMS);
  const pat = new RegExp("(?<![ァ-ヶー・A-Za-z0-9_])("
    + [...byWord.keys()].map(w => w.replace(/[.*+?^${}()|[\\]\\\\]/g, "\\$&")).join("|")
    + ")(?![ァ-ヶー・A-Za-z0-9_])", "g");
  const linkify = chunk => {
    let out = "", last = 0;
    for (const m of chunk.matchAll(pat)) {
      out += esc(chunk.slice(last, m.index));
      if (used.has(m[0])) {
        out += esc(m[0]);
      } else {
        used.add(m[0]);
        out += `<a href="${registryHref("glossary", byWord.get(m[0]))}">${esc(m[0])}</a>`;
      }
      last = m.index + m[0].length;
    }
    return out + esc(chunk.slice(last));
  };
  const source = String(text);
  let out = "", last = 0;
  for (const m of source.matchAll(/(`+)(?:(?!\\1)[\\s\\S])*?\\1/g)) {
    out += linkify(source.slice(last, m.index)) + esc(m[0]);
    last = m.index + m[0].length;
  }
  return out + linkify(source.slice(last));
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
          Array.isArray(e[f]) && e[f].every(x => x === null || typeof x !== "object")
            ? e[f].join("、") : flattenText(e[f]))].join(" ")).join(" "));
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
    return cleanText(Object.entries(v).map(([group, list]) => {
      const text = k === "rules" && Array.isArray(list) ? list.map(rule => {
        if (!rule || typeof rule !== "object") return flattenText(rule);
        const {verification_method, ...fields} = rule;
        return `${flattenText(fields)} ${verification_method || ""} ${ruleMethodLabel(rule, item.verification_method)}`;
      }).join(" ") : flattenText(list);
      return `${groups[group] || group} ${text}`;
    }).join(" "));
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
  // 基本情報は決まった欄だけを決まった順で、概要・理由の直後に
  // 置く（Markdown側と同じ欄・同じ順序・同じ位置）。
  const basicRows = BASIC_KEYS.filter(k => item[k] !== null
    && item[k] !== undefined && item[k] !== ""
    && !(Array.isArray(item[k]) && !item[k].length));
  const basicLabel = k => k === "type" ? "種別" : k === "status" ? "状態"
    : label(k, item);
  const basicValue = k => k === "type"
      ? esc(TYPE_LABEL[prefix(item.id)] || item.type)
    : k === "status" ? esc((item.state_labels || [item.status]).join("、"))
    : k === "entity" && byId[item[k]] ? itemLink(byId[item[k]])
    : Array.isArray(item[k])
      ? esc(item[k].map(x => valueLabel(k, x)).join("、"))
      : valueHtml(item[k], k);
  const basicSection = basicRows.length ? {key: "_basic", label: "基本情報",
    html: `<details><summary style="cursor:pointer;font-size:15px;font-weight:700;border-left:4px solid var(--accent);padding-left:9px">基本情報</summary><dl class="kv" style="margin-top:12px">`
      + basicRows.map(k => `<dt>${esc(basicLabel(k))}</dt><dd>${basicValue(k)}</dd>`).join("") + `</dl></details>`,
    text: cleanText(basicRows.map(k => `${basicLabel(k)} ${k === "status" ? (item.state_labels || []).join(" ") : flattenText(item[k], k)}`).join(" ")),
    terms: cleanText(basicRows.map(k => `${k} ${flattenKeys(item[k], item, k)}`).join(" "))} : null;
  let basicDone = false;
  const diagram = diagramFor(item);
  const diagramField = DIAGRAM_FIELD[prefix(item.id)];
  const diagramLabel = {STATE:"状態遷移図",SCR:"画面遷移図",FLOW:"フロー図",
    DES:"構成図",DDES:"構成図",IF:"参加者図",JOB:"ジョブ依存図",
    DATA:"データ関係図"}[prefix(item.id)] || "図";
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
    if (k === "summary" && item.description) continue;
    const v = item[k];
    if (v === null || v === "" || (Array.isArray(v) && !v.length)) continue;
    if (basicSection && !basicDone && !FIELD_HEAD.includes(k)) {
      sections.push(basicSection);
      basicDone = true;
    }
    if (diagram && !diagramDone && k === diagramField) {
      sections.push({key: "_diagram", label: diagramLabel, html: diagram,
        text: diagramText(diagram)});
      diagramDone = true;
    }
    const body = k === "screen_image" ? imageHtml(v) + `<p class="body">${esc(v)}</p>`
      : k === "rules" ? rulesHtml(v, item.verification_method)
      : REG_REF[k] ? (regRefHtml(k, v) ?? valueHtml(v, k))
      : (typeof v === "string"
          ? `<p class="body">${k === "description" || k === "rationale" ? glossHtml(v, usedTerms) : esc(valueLabel(k, v))}</p>`
          : valueHtml(v, k));
    if (body) {
      sections.push({key: k, label: label(k, item), html: body,
        text: sectionText(item, k, v),
        terms: sectionTerms(item, k, v)});
    }
  }
  if (basicSection && !basicDone) sections.push(basicSection);
  if (diagram && !diagramDone)
    sections.push({key: "_diagram", label: diagramLabel, html: diagram,
      text: diagramText(diagram)});
  // 上流・下流は関係の表示名（定義のラベル）付きで並べる。
  const relChips = (ids, labelsOf) => (ids || []).filter(id => byId[id])
    .map(id => {
      const labels = labelsOf(id);
      return itemLink(byId[id])
        + (labels?.length ? `（${esc(labels.join("・"))}）` : "");
    }).join("");
  const up = relChips(item.links?.upstream,
    id => (item.link_labels || {})[id]);
  const down = relChips(item.links?.downstream,
    id => (byId[id].link_labels || {})[item.id]);
  if (up || down) {
    let body = "";
    if (up) body += `<p>上流</p><div class="links">${up}</div>`;
    if (down) body += `<p>下流</p><div class="links">${down}</div>`;
    const names = [...(item.links?.upstream || []), ...(item.links?.downstream || [])]
      .filter(id => byId[id]).map(id => itemName(byId[id]));
    sections.push({key: "_relations", label: "上流・下流", html: body,
      text: cleanText(names.join(" ")),
      terms: cleanText(`${up ? "links upstream 上流" : ""} ${down ? "links downstream 下流" : ""}`)});
  }
  _sectionsCache.set(item.id, sections);
  return sections;
}

// A long page (six or more sections, the same line as the
// generated Markdown contents list) gets a collapsible page
// contents list; a short page is quicker to scan by its
// headings. Every section heading also carries its own direct
// link, so a section can be pointed at from a search result,
// the contents list, or a copied link alike.
const PAGE_TOC_MIN = 6;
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
    <span class="badge">${esc(item.id)}</span><span class="badge">${esc(TYPE_LABEL[prefix(item.id)] || item.type || "")}</span>${stateBadges(item)}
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
  if (item.status) ident.push(`状態: ${esc((item.state_labels || [item.status]).join("、"))}`);
  if (item.phase) ident.push(`工程: ${esc(item.phase)}`);
  h += `<p class="item-ident">識別: ${ident.join("｜")}</p>`
    + `<p class="print-scope">印刷対象は現在の項目のみで、全仕様ではありません。</p>`;
  if (hasOutsideChange(item)) h += `<p class="item-ident">${outsideChangeGuide}</p>`;
  // The summary reads as the page's lead line when a
  // description exists (without one it is its own section), so
  // a search excerpt from the summary is readable on landing.
  if (item.summary && item.description && item.summary !== item.title)
    h += `<p class="summary-lead">${esc(item.summary)}</p>`;
  h += prevNextNav(item, false);
  const sections = itemSections(item);
  if (sections.length >= PAGE_TOC_MIN) {
    h += `<details class="page-toc"><summary>ページ内目次</summary><ul>`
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
function searchMatches(item, pat) {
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
  const matches = matchSections(candidates, pat);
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

function matchSections(candidates, pat) {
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
  return matches;
}

const projectLabels = {
  title:"題名", background:"背景", purpose:"目的", audience:"対象利用者",
  goal:"ゴール", out_of_scope:"やらないこと", scope:"対象範囲"
};

function homePage() {
  const p = DATA.project.project || {};
  let h = `<div class="card"><h2 class="title">${esc(p.title || "")}</h2>`;
  if (DATA.digest.confirmation_summary)
    h += `<p class="body"><a href="#_digest">${confirmationSummary()}</a></p>`;
  h += `<section>${imageHtml("overview.svg")}</section>`;
  for (const [k, title] of Object.entries(projectLabels)) {
    if (k !== "title" && p[k]) h += `<section><h3>${title}</h3><p class="body">${esc(p[k])}</p></section>`;
  }
  if (DATA.project.notice)
    h += `<section><h3>注意書き</h3><p class="body">${esc(DATA.project.notice)}</p></section>`;
  if (items.some(hasOutsideChange)) h += `<p class="item-ident">${outsideChangeGuide}</p>`;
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
      h += list.map(i => `<a class="home-row" href="#${esc(i.id)}">${stateBadges(i)}<span class="rt">${esc(itemTitle(i) || i.id)}</span><span class="rid">${esc(i.id)}</span><span class="rs" title="${esc(i.summary || i.description || "")}">${esc(i.summary || i.description || "")}</span></a>`).join("");
    } else {
      h += head + `<div class="grid">`;
      h += list.map(i => `<a class="tile" href="#${esc(i.id)}">${stateBadges(i)}<div class="t">${esc(itemName(i))}</div><div class="s" title="${esc(i.summary || i.description || "")}">${esc(i.summary || i.description || "")}</div></a>`).join("");
    }
    h += `</div></section>`;
  }
  return h;
}

const REGISTRY_LABEL = {glossary:"用語集",params:"パラメータ",errors:"エラー登録簿",logs:"ログ登録簿",systems:"外部システム登録簿",metrics:"指標登録簿",calendars:"カレンダー登録簿",design:"デザイン登録簿",notifications:"通知登録簿"};

function digestData() {
  // 判定は変換層が3.00の意味で組み立てた DATA.digest を使う。
  const d = DATA.digest || {};
  return {
    waiting: d.waiting || [],
    questions: d.questions || [],
    confirmations: d.confirmations || [],
    changed: d.changed || [],
  };
}

function changedBreakdown(changed) {
  const unknown = changed.filter(row => row.state === "比較不能").length;
  const confirmed = changed.length - unknown;
  const parts = [];
  if (confirmed) parts.push(`変更を確認${confirmed}件`);
  if (unknown) parts.push(`比較不能${unknown}件`);
  return parts.join("・");
}

function projectHits(pat) {
  if (!pat) return "";
  const project = DATA.project.project || {};
  const sections = Object.entries(projectLabels)
    .map(([key, label]) => ({key, label, text: cleanText(project[key])}))
    .filter(sec => sec.text && !(sec.key === "purpose" && sec.text === "（未設定）"));
  return matchSections(sections, pat).map(m =>
    `<a class="search-hit" href="#_project" data-id="_project">`
    + `<span class="hit-section">${m.labelHtml}</span>`
    + `<span class="hit-excerpt">${m.excerpt}</span></a>`).join("");
}

function idRulesHit(q) {
  const rules = DATA.project.id_rules;
  if (q.length < 2 || !rules) return "";
  const term = q.toLowerCase();
  const matches = ["ID形式", "ID規則", rules.format || ""].some(s => s.toLowerCase().includes(term))
    || (rules.types || []).some(code => code.toLowerCase() === term);
  return matches
    ? '<a class="search-hit" href="#_project/id_rules" data-id="_project">ID形式</a>' : "";
}

function commonMenu(q, pat) {
  const regs = Object.keys(REGISTRY_LABEL).filter(n => DATA.registries[n]);
  const d = digestData();
  return `<a href="#" data-id="" style="font-weight:700">トップ（項目一覧）</a>` +
    `<h3>プロジェクト共通</h3>` +
    `<a href="#_project" data-id="_project">プロジェクト概要</a>` + projectHits(pat) + idRulesHit(q) +
    `<a href="#_digest" data-id="_digest">確認ダイジェスト（` +
    (DATA.digest.delta ? "" : `承認待ちの変更${d.waiting.length}件・`) + `決まっていないこと${d.questions.length}件` +
    (d.confirmations.length ? `・確認待ちの論点${d.confirmations.length}件（レビュー以前）` : "") +
    (d.changed.length ? `・承認後再確認${d.changed.length}件（${changedBreakdown(d.changed)}）` : "") + "）</a>" +
    (changes.length
      ? `<a href="#_changes" data-id="_changes">変更提案（${changes.length}件）</a>` : "") +
    `<a href="#_matrix" data-id="_matrix">トレーサビリティ対応表</a>` +
    `<a href="#_graph" data-id="_graph">繋がり図</a>` +
    (screenGraph().edges.length
      ? `<a href="#_screens" data-id="_screens">画面遷移図</a>` : "") +
    (dataGraph().edges.length
      ? `<a href="#_data" data-id="_data">データ関係図</a>` : "") +
    (items.some(i => prefix(i.id) === "JOB")
      ? `<a href="#_jobs" data-id="_jobs">ジョブ依存図</a>` : "") +
    (d.questions.length || d.confirmations.length
      ? `<a href="#_open-questions" data-id="_open-questions">決まっていないこと（${d.questions.length}件）`
        + (d.confirmations.length ? `　確認待ちの論点（${d.confirmations.length}件・レビュー以前）` : "") + "</a>" : "") +
    regs.map(n => `<a href="#_registry/${n}" data-id="_registry/${n}">${esc(REGISTRY_LABEL[n])}</a>`).join("");
}

function dataGraph() {
  const keys = [], edges = [];
  const nodeIndex = id => {
    let j = keys.indexOf(id);
    if (j < 0) { j = keys.length; keys.push(id); }
    return j;
  };
  for (const item of items) {
    if (prefix(item.id) !== "DATA") continue;
    for (const f of item.attributes || [])
      if (f && f.reference && byId[f.reference])
        edges.push({from: nodeIndex(item.id), to: nodeIndex(f.reference),
          label: f.name ?? ""});
    for (const r of item.relationships || [])
      if (r && byId[r.target])
        edges.push({from: nodeIndex(item.id), to: nodeIndex(r.target),
          label: `${r.kind || ""}（${r.cardinality || ""}）`});
  }
  return {keys, nodes: keys.map(id => graphItem(byId[id], id)), edges: mergeEdges(edges)};
}

function dataPage() {
  const {nodes, edges} = dataGraph();
  let h = `<div class="card"><span class="badge">プロジェクト共通</span>`
    + `<h2 class="title">データ関係図</h2>`;
  if (!edges.length)
    return h + `<p class="body">データ項目同士の関係はまだありません。</p></div>`;
  h += `<p class="body">データ項目同士の関係を集めたページです。\n読み方　${esc(dataDiagramNote)}</p>`;
  h += graphSvg(nodes, edges);
  return h + "</div>";
}

function jobsPage() {
  const graph = jobGraph();
  let h = `<div class="card"><span class="badge">プロジェクト共通</span>`
    + `<h2 class="title">ジョブ依存図</h2>`;
  if (!graph.edges.length) {
    const jobs = items.filter(i => prefix(i.id) === "JOB")
      .sort((a, b) => a.id.localeCompare(b.id));
    h += tableHtml("table-compare", "<th>ジョブ</th><th>説明</th>",
      jobs.map(i => `<tr><td data-label="ジョブ">${itemLink(i)}</td>`
        + `<td data-label="説明">${esc(i.summary || i.description || "")}</td></tr>`).join(""));
    return h + "</div>";
  }
  h += `<p class="body">ジョブ同士の依存を集めたページです。矢印は前提ジョブから後続ジョブへ向かい、ラベルは待つ条件を表します。</p>`;
  const {layer} = layeredLayers(graph.nodes, graph.edges, -1, true);
  h += layeredSvg(graph.nodes, graph.edges, -1, true, true, layer);
  return h + "</div>";
}

function topicSection(title, rows) {
  return `<section><h3>${title}</h3>` + tableHtml("table-stack",
    "<th>項目・変更ID</th><th>内容</th>",
    rows.map(q => `<tr><td data-label="項目・変更ID">${questionCell(q)}</td>`
      + `<td data-label="内容">${esc(q.text)}</td></tr>`).join(""))
    + `</section>`;
}

function confirmationSummary() {
  return esc(DATA.digest.confirmation_summary.replace(/^確認待ち　/, "確認待ちの論点　"));
}

function openQuestionsPage() {
  const {questions, confirmations} = digestData();
  let h = `<div class="card"><span class="badge">プロジェクト共通</span>`
    + `<h2 class="title">決まっていないこと（${questions.length}件）</h2>`;
  if (questions.length) h += topicSection("一覧", questions);
  if (confirmations.length) {
    const title = DATA.digest.confirmation_summary ? confirmationSummary() : `確認待ちの論点（${confirmations.length}件）`;
    h += topicSection(title, confirmations);
  }
  return h + "</div>";
}

// テストのつながりは変換層が3.00の意味（承認が変更単位に付く）で分けた
// DATA.coverage を使う。
function matrixPage() {
  let h = `<div class="card"><span class="badge">プロジェクト共通</span>`
    + `<h2 class="title">トレーサビリティ対応表</h2>`;
  h += `<section><h3>テストのつながり</h3>`
    + coverageLegend([...new Set((DATA.coverage || []).map(c => c.state))])
    + tableHtml("table-compare",
      "<th>項目</th><th>到達区分</th><th>TEST</th><th>削除されたTEST</th>",
      (DATA.coverage || []).map(c => `<tr><td data-label="項目">${itemLink(byId[c.id])}</td>`
        + `<td data-label="到達区分">${esc(c.state)}</td>`
        + `<td data-label="TEST">${c.tests.length ? c.tests.map(t => byId[t.id] ? itemLink(byId[t.id]) : esc(t.label)).join("<br>") : "なし"}</td>`
        + `<td data-label="削除されたTEST">${c.removed.length ? c.removed.map(esc).join("<br>") : "なし"}</td></tr>`).join(""))
    + `</section>`;
  h += `<section><h3>直接の参照</h3>` + tableHtml("table-compare",
    "<th>項目</th><th>関係</th><th>参照先</th>",
    (DATA.edges || []).filter(e => byId[e.source] && byId[e.target])
      .map(e => `<tr><td data-label="項目">${nodeCell(e.source, e.source_label)}</td>`
      + `<td data-label="関係">${esc(e.label)}</td>`
      + `<td data-label="参照先">${nodeCell(e.target, e.target_label)}</td></tr>`).join(""))
    + `</section>`;
  h += `<section>${graphSection(false)}</section>`;
  return h + "</div>";
}

function graphPage() {
  let h = `<div class="card"><span class="badge">プロジェクト共通</span>`
    + `<h2 class="title">繋がり図</h2>`;
  h += `<section>${graphSection(true)}</section>`;
  const paths = DATA.paths || [];
  h += `<section><h3>下流への経路</h3>` + (paths.length
    ? tableHtml("table-compare", "<th>距離</th><th>経路</th>",
      paths.map(p => `<tr><td data-label="距離">${esc(p.distance)}</td>`
        + `<td data-label="経路">${p.path.map(step => nodeCell(step.key, step.label)).join(" → ")}</td></tr>`).join(""))
    : `<p class="body">経路はありません。</p>`) + `</section>`;
  return h + "</div>";
}

// Confirmation digest: the entry point for approval and
// confirmation moments, assembled mechanically from the source
// of truth. 判定は変換層が3.00の意味（承認リビジョン比較、
// 変更単位、完了凍結）で組み立てた DATA.digest をそのまま描く。
function bugfixSections(data) {
  return Object.entries(data.bugfix || {}).map(([title, text]) =>
    `<section><h3>${esc(title)}</h3><p class="body">${esc(text)}</p></section>`).join("");
}

function stat(label, count, description, emphasis = false) {
  return `<div class="stat${emphasis ? " emphasis" : ""}"><div class="stat-label">${label}</div>`
    + `<div class="stat-value">${esc(count)}<span class="stat-unit">件</span></div>`
    + `<div class="stat-desc">${description}</div></div>`;
}

function nextAction(message) {
  return `<aside class="next-action">${icon("M4 12h16M13 5l7 7-7 7", 22)}`
    + `<div><strong>次にすること</strong><p>${message}</p></div></aside>`;
}

function digestPage() {
  const d = DATA.digest || {};
  const {waiting, questions, confirmations, changed} = digestData();
  const summary = `承認待ちの変更 ${waiting.length}件　決まっていないこと ${questions.length}件　`
    + `承認後の再確認項目 ${changed.length}件${changed.length ? `（${changedBreakdown(changed)}）` : ""}`;
  let h = `<div class="card"><span class="badge">プロジェクト共通</span>`
    + `<h2 class="title">確認ダイジェスト</h2><section><h3>確認の要点</h3>`;
  if (!d.delta) {
    const confirmationLead = d.confirmation_summary ? `<br>${confirmationSummary()}`
      : confirmations.length ? `　確認待ちの論点 ${confirmations.length}件（レビュー以前）` : "";
    h += `<div class="stats">`
      + stat("承認待ちの変更", waiting.length, "承認の判断が必要なもの", waiting.length > 0)
      + stat("決まっていないこと", questions.length, "回答・判断が必要なもの")
      + (confirmations.length ? stat("確認待ちの論点", confirmations.length, "レビュー以前に確認・回答が必要なもの") : "")
      + stat("承認後の再確認項目", changed.length, changedBreakdown(changed) || "再確認が必要なもの")
      + `</div><p class="summary-lead">${summary}${confirmationLead}</p>`;
  }
  const actions = [];
  if (d.delta) {
    actions.push("承認対象と影響範囲、差分、決まっていないこと、確認待ちの論点を順に確認してください。");
  } else {
    if (waiting.length) {
      const ids = waiting.map(w => esc(w.id)).join("、");
      actions.push(`承認待ちの変更「${ids}」の差分と詳細を確認し、承認するか判断してください。`);
    }
    actions.push(...(d.presentation_hints || []).map(esc));
    const topics = [];
    if (questions.length) topics.push("決まっていないこと");
    if (confirmations.length) topics.push("確認待ちの論点");
    if (topics.length)
      actions.push(`<a href="#_open-questions">${topics.join("と")}の一覧</a>で各論点に回答してください。`);
    const targets = items.filter(item => item.pending_confirmations?.length).map(itemLink);
    if (targets.length) {
      const counts = d.confirmation_summary?.split("　項目の確認待ち　")[1]?.replace(/（登録数）$/, "");
      const label = counts ? `項目の確認待ち（${esc(counts)}）` : "項目の確認待ち";
      actions.push(`${label}は、${targets.join("、")}の「確認待ち」欄で確認してください。`);
    }
    if (changed.length)
      actions.push(`承認後の再確認項目${changed.length}件（${changedBreakdown(changed)}）の現在の状態を再確認してください。`);
  }
  h += nextAction(actions.join("") || '現在、確認や回答が必要な事項はありません。<a href="#">項目一覧</a>から仕様を確認してください。') + "</section>";
  const questionTitle = `決まっていないこと（${questions.length}件）`;
  const confirmationTitle = `確認待ちの論点（${confirmations.length}件）`;
  if (d.delta) {
    h += `<p class="body">変更ID　${esc(d.change_id)}　基準リビジョン　${esc(d.base_label)}</p>`;
    h += bugfixSections(d);
    if (d.proposal !== null && d.proposal !== undefined)
      h += `<section><h3>${d.bugfix ? "修正後の動作" : "受入条件（変更提案）"}</h3><p class="body">${esc(d.proposal)}</p></section>`;
    if ((d.preserved_behaviors || []).length)
      h += `<section><h3>変えない振る舞い</h3><ul>`
        + d.preserved_behaviors.map(b => `<li>${esc(b)}</li>`).join("") + `</ul></section>`;
    if (d.route)
      h += `<section><h3>工程の重さ</h3><p class="body">${esc(d.route.label)}ルート（選んだ人: ${esc(d.route.actor)}）</p>`
        + `<p class="body">${esc(d.route.reason)}</p></section>`;
    const targetRows = ["追加", "更新", "削除"].map(operation => {
      const targets = (d.targets || []).filter(t => t.operation === operation);
      return `<tr><td data-label="操作">${operation}</td>`
        + `<td data-label="項目・登録簿">${targets.length
          ? targets.map(t => nodeCell(t.key, t.label)).join("、") : "なし"}</td></tr>`;
    }).join("");
    h += `<section><h3>承認対象と影響範囲</h3>`
      + `<p class="body">対象とその上流の仕様が、この詳細に含まれます。</p>`
      + tableHtml("table-compare", "<th>操作</th><th>項目・登録簿</th>", targetRows)
      + `</section>`;
    h += `<section><h3>差分</h3>`;
    const settingChanges = d.setting_changes || [];
    if (settingChanges.length) {
      h += tableHtml("table-compare", "<th>項目</th><th>変更前</th><th>変更後</th>",
        settingChanges.map(c => `<tr><td data-label="項目">${esc(c.label)}</td>`
        + `<td data-label="変更前">${esc(c.before ?? "（未設定）")}</td>`
        + `<td data-label="変更後">${esc(c.after ?? "（未設定）")}</td></tr>`).join(""));
    }
    const changeRows = (d.changes || []).map(c => `<tr><td data-label="操作">${esc(c.action)}</td>`
      + `<td data-label="対象">${nodeCell(c.key, c.label)}</td>`
      + `<td data-label="変更した欄">${esc(c.fields.join("、"))}</td></tr>`).join("");
    if (d.bugfix && !changeRows && !settingChanges.length)
      h += `<p class="body">仕様の差分は0件です。</p>`;
    else if (changeRows || !settingChanges.length)
      h += tableHtml("table-compare", "<th>操作</th><th>対象</th><th>変更した欄</th>", changeRows);
    h += `</section>`;
    h += topicSection(questionTitle, questions);
    if (confirmations.length) h += topicSection(confirmationTitle, confirmations);
    h += `<section><h3>承認するとどうなるか</h3>`
      + (d.approval_guide || []).map(g => `<p class="body">${esc(g)}</p>`).join("")
      + `</section>`;
    return h + "</div>";
  }
  const waitingTable = tableHtml("table-stack",
    "<th>変更ID</th><th>提案</th><th>工程</th><th>次の行動</th>",
    waiting.map(w => `<tr><td data-label="変更ID"><a href="#_changes/${encodeURIComponent(w.stem)}">${esc(w.id)}</a></td>`
      + `<td data-label="提案">${esc(w.proposal)}</td>`
      + `<td data-label="工程">${esc(w.phase)}</td>`
      + `<td data-label="次の行動">${esc(w.guide)}</td></tr>`).join(""));
  h += `<section><h3>承認待ちの変更（${waiting.length}件）</h3>`
    + (d.waiting_hint ? `<p class="body">${esc(d.waiting_hint)}</p>` : waitingTable)
    + `</section>`;
  const preservedRows = waiting.flatMap(w => (w.preserved_behaviors || []).map(b =>
    `<tr><td data-label="変更ID"><a href="#_changes/${encodeURIComponent(w.stem)}">${esc(w.id)}</a></td>`
    + `<td data-label="変えない振る舞い">${esc(b)}</td></tr>`));
  if (preservedRows.length)
    h += `<section><h3>変えない振る舞い</h3>`
      + tableHtml("table-stack", "<th>変更ID</th><th>変えない振る舞い</th>",
                  preservedRows.join("")) + `</section>`;
  const routeRows = waiting.filter(w => w.route).map(w =>
    `<tr><td data-label="変更ID"><a href="#_changes/${encodeURIComponent(w.stem)}">${esc(w.id)}</a></td>`
    + `<td data-label="ルート">${esc(w.route.label)}（選んだ人: ${esc(w.route.actor)}）</td>`
    + `<td data-label="理由">${esc(w.route.reason)}</td></tr>`);
  if (routeRows.length)
    h += `<section><h3>工程の重さ</h3>`
      + tableHtml("table-stack", "<th>変更ID</th><th>ルート</th><th>理由</th>",
                  routeRows.join("")) + `</section>`;
  h += topicSection(questionTitle, questions);
  if (confirmations.length) h += topicSection(confirmationTitle, confirmations);
  h += `<section><h3>承認後の再確認項目（${changed.length}件${changed.length ? `：${changedBreakdown(changed)}` : ""}）</h3>` + tableHtml("table-compare",
    "<th>対象</th><th>承認時の変更ID</th><th>現在の状態</th>",
    changed.map(c => `<tr><td data-label="対象">${nodeCell(c.key, c.label)}</td>`
      + `<td data-label="承認時の変更ID">${c.changes.map(x =>
          `<a href="#_changes/${encodeURIComponent(x.stem)}">${esc(x.id)}</a>`).join("、")}</td>`
      + `<td data-label="現在の状態">${esc(c.state)}</td></tr>`).join(""))
    + `</section>`;
  const decisions = d.decisions || {};
  for (const [key, title] of [["agreed", "決まったこと"],
                              ["delegated", "おまかせで決めたこと"]]) {
    h += `<section><h3>${title}</h3>` + tableHtml("table-stack",
      "<th>決定記録・変更ID</th><th>内容</th><th>委任範囲・理由</th>",
      (decisions[key] || []).map(row =>
        `<tr><td data-label="決定記録・変更ID">${sourceCell(row)}</td>`
        + `<td data-label="内容">${esc(row.text)}</td>`
        + `<td data-label="委任範囲・理由">${esc(row.note)}</td></tr>`).join(""))
      + `</section>`;
  }
  h += `<section><h3>承認対象と影響範囲</h3>` + tableHtml("table-stack",
    "<th>変更ID</th><th>状態</th><th>対象</th><th>影響候補</th>",
    (d.targets || []).map(t =>
      `<tr><td data-label="変更ID"><a href="#_changes/${encodeURIComponent(t.stem)}">${esc(t.id)}</a></td>`
      + `<td data-label="状態">${esc(t.state)}${t.approval_notice ? "<br>" + esc(t.approval_notice) : ""}</td>`
      + `<td data-label="対象">${t.target_keys.length
          ? t.target_keys.map((k, i) => nodeCell(k, t.targets[i])).join("、") : "なし"}</td>`
      + `<td data-label="影響候補">${t.impact_keys.length
          ? t.impact_keys.map((k, i) => nodeCell(k, t.impacts[i])).join("、") : "なし"}</td></tr>`).join(""))
    + `</section>`;
  h += `<section><h3>承認するとどうなるか</h3>`
    + (d.approval_guide || []).map(g => `<p class="body">${esc(g)}</p>`).join("")
    + `</section>`;
  const counts = d.coverage_counts || {};
  h += `<section><h3>テストのつながり</h3><ul class="coverage-pills">`
    + Object.entries(counts).map(([label, count]) => `<li>${esc(label)} ${count}件</li>`).join("")
    + `</ul>` + coverageLegend(Object.keys(counts))
    + `<p class="body"><a href="#_matrix">トレーサビリティ対応表</a></p></section>`;
  return h + "</div>";
}

// Change proposals: 変更単位の一覧と詳細。状態・工程・影響候補・
// 原典対応表は変換層が3.00の意味で組み立てた tora 詳細を描く。
// 完了した提案も変更の履歴として残る。
const CHANGE_STATES = ["承認待ち", "提示待ち", "承認前", "承認済み", "完了", "取り下げ"];
function changesPage() {
  let h = `<div class="card"><span class="badge">プロジェクト共通</span><h2 class="title">変更提案</h2>`
    + `<p class="body">変更提案は ${changes.length}件です。状態は変更単位の工程から導出したもので、完了した提案も変更の履歴として残ります。</p>`;
  for (const state of CHANGE_STATES) {
    const group = changes.filter(t => t.state === state);
    if (!group.length) continue;
    const rows = group.map(t => {
      return `<tr><td data-label="変更ID"><a href="#_changes/${encodeURIComponent(t.stem)}">${esc(t.id)}</a></td>`
        + `<td data-label="提案">${esc(t.proposal)}</td>`
        + `<td data-label="工程">${esc(DATA.change_phases[t.stem])}`
        + (t.approval_notice ? "<br>" + esc(t.approval_notice) : "") + "</td>"
        + `<td data-label="対象">${t.targets.length
            ? t.targets.map(x => nodeCell(x.key, x.label)).join("、") : "対象ID未定"}</td></tr>`;
    }).join("");
    h += `<section><h3>${esc(state)}　${group.length}件</h3>`
      + tableHtml("table-stack",
        "<th>変更ID</th><th>提案</th><th>工程</th><th>対象</th>",
        rows) + `</section>`;
  }
  return h + "</div>";
}

function changePage(stem) {
  const t = changes.find(x => x.stem === stem);
  if (!t) return changesPage();
  let h = `<div class="card"><span class="badge">${t.bugfix ? esc(t.kind) : "変更提案"}</span>`
    + stateBadge(t.state || "")
    + `<h2 class="title">変更提案　${esc(t.id)}</h2>`;
  if (t.approval_notice)
    h += `<p class="body">${esc(t.approval_notice)}</p>`;
  h += bugfixSections(t);
  h += `<section><h3>${esc(t.proposal_label || "提案内容")}</h3>`
    + `<p class="body">${esc(t.proposal)}</p></section>`;
  if ((t.preserved_behaviors || []).length)
    h += `<section><h3>変えない振る舞い</h3><ul>`
      + t.preserved_behaviors.map(b => `<li>${esc(b)}</li>`).join("") + `</ul></section>`;
  if (t.route)
    h += `<section><h3>工程の重さ</h3><p class="body">${esc(t.route.label)}ルート（選んだ人: ${esc(t.route.actor)}）</p>`
      + `<p class="body">${esc(t.route.reason)}</p></section>`;
  h += `<section><h3>変更の種類</h3><p class="body">${esc(t.kind || "")}</p></section>`;
  h += `<section><h3>基準リビジョン</h3><p class="body">${esc(t.base_label)}</p></section>`;
  if (t.withdrawal) {
    h += `<section><h3>取り下げ</h3><p class="body">取り下げの判断者　${esc(t.withdrawal.actor)}<br>`
      + `取り下げ日時　${esc(t.withdrawal.at)}<br>取り下げ理由　${esc(t.withdrawal.reason)}</p></section>`;
  }
  const targetRows = ["追加", "更新", "削除"].map(operation => {
    const targets = (t.targets || []).filter(x => x.operation === operation);
    return `<tr><td data-label="操作">${operation}</td>`
      + `<td data-label="項目・登録簿">${targets.length
          ? targets.map(x => nodeCell(x.key, x.label)).join("、") : "なし"}</td></tr>`;
  }).join("");
  h += `<section><h3>変更対象</h3>`
    + tableHtml("table-compare", "<th>操作</th><th>項目・登録簿</th>", targetRows)
    + `</section>`;
  h += `<section><h3>参照資料</h3>` + tableHtml("table-compare",
    "<th>資料</th><th>版</th>",
    (t.references || []).map(r => `<tr><td data-label="資料">${esc(r.source)}</td>`
      + `<td data-label="版">${esc(r.version)}</td></tr>`).join(""))
    + `</section>`;
  h += `<section><h3>影響候補</h3>` + tableHtml("table-stack",
    "<th>項目</th><th>判断</th><th>理由</th><th>引き継ぎ先</th>",
    (t.impacts || []).map(imp => `<tr><td data-label="項目">${nodeCell(imp.key, imp.label)}</td>`
      + `<td data-label="判断">${esc(imp.action)}</td>`
      + `<td data-label="理由">${esc(imp.reason)}</td>`
      + `<td data-label="引き継ぎ先">${imp.successor
          ? (imp.successor_stem
              ? `<a href="#_changes/${encodeURIComponent(imp.successor_stem)}">${esc(imp.successor)}</a>`
              : esc(imp.successor))
          : "—"}</td></tr>`).join(""))
    + `</section>`;
  if ((t.stop_reasons || []).length)
    h += `<section><h3>停止理由</h3>`
      + t.stop_reasons.map(a => `<p class="body">${esc(a)}</p>`).join("")
      + `</section>`;
  if (t.guide)
    h += `<section><h3>次の行動</h3><p class="body">${esc(t.guide)}</p></section>`;
  for (const intake of t.intake || []) {
    h += `<section><h3>原典対応表</h3><p class="body">${esc(intake.path)}<br>`
      + `${intake.confirmed ? "粒度確認済み" : "粒度未確認"}</p>`
      + tableHtml("table-stack", "<th>根拠の位置</th><th>対応状態</th><th>項目</th>",
        intake.entries.map(e => `<tr><td data-label="根拠の位置">${esc(e.locator)}</td>`
          + `<td data-label="対応状態">${esc(e.status)}</td>`
          + `<td data-label="項目">${e.keys.length
              ? e.keys.map((k, i) => nodeCell(k, e.items[i])).join("、") : "なし"}</td></tr>`).join(""));
    if ((intake.judgments || []).length)
      h += `<p class="body">判断:</p><ul>`
        + intake.judgments.map(j =>
            `<li>${esc(j.topic)}（${j.resolved ? "解決済み" : "未解決"}）</li>`).join("")
        + `</ul>`;
    h += `</section>`;
  }
  h += `<p style="margin-top:18px"><a href="#_changes">変更提案の一覧へ戻る</a></p>`;
  return h + "</div>";
}

function projectPage() {
  const p = DATA.project;
  let h = `<div class="card"><span class="badge">プロジェクト共通</span><h2 class="title">プロジェクト概要</h2>`;
  const counts = p.counts || {};
  h += `<div class="stats">`
    + stat("仕様項目", counts["項目"] ?? items.length, "要件・仕様・画面・テストなど")
    + stat("登録簿の登録件数", counts["登録"] ?? 0, "用語・設定値・通知などの一覧")
    + stat("有効な機能パック", (p.packs || []).length, esc((p.packs || []).join("・") || "なし"))
    + stat("変更のまとまり", counts["変更単位"] ?? changes.length, "承認・実装を進める単位")
    + `</div>`
    + nextAction('まず<a href="#_digest">確認ダイジェスト</a>で、承認待ちの変更や確認が必要な論点を確認してください。');
  h += `<section>${imageHtml("overview.svg")}</section>`;
  const pageOrder = ["project","notice","packs","requirements","domains","id_rules","components","profile","statuses","applicability","review_policy"];
  const pageRank = k => { const i = pageOrder.indexOf(k); return i < 0 ? 99 : i; };
  for (const [k, v] of Object.entries(p).sort(([a], [b]) => pageRank(a) - pageRank(b) || a.localeCompare(b))) {
    if (k === "counts" || v === null || v === "" || (Array.isArray(v) && !v.length)) continue;
    const title = {project:"プロジェクト",notice:"注意書き",packs:"有効な機能パック",requirements:"要件",domains:"ドメイン",id_rules:"ID形式",components:"コンポーネント",profile:"プロファイル",statuses:"状態の語彙",applicability:"適用方針",review_policy:"レビュー方針"}[k] || label(k);
    // Components show their resolved display name (#600), the
    // same one item pages use, whichever form project.yaml
    // declares them in.
    const body = k === "project"
      ? '<dl class="kv">' + Object.entries(projectLabels)
          .filter(([key]) => v[key])
          .map(([key, name]) => `<dt>${name}</dt><dd>${esc(v[key])}</dd>`).join("") + "</dl>"
      : k === "requirements" && Array.isArray(v)
      ? tableHtml("table-compare", "<th>要件</th><th>状態</th><th>概要</th>",
          v.filter(id => byId[id]).map(id => `<tr><td data-label="要件">${itemLink(byId[id])}</td>`
            + `<td data-label="状態">${esc((byId[id].state_labels || [byId[id].status]).join("、"))}</td>`
            + `<td data-label="概要">${esc(byId[id].summary || byId[id].description || "")}</td></tr>`).join(""))
      : k === "id_rules" && v && typeof v === "object"
      ? `<p class="body">${esc(v.format || "")}</p>`
        + tableHtml("table-compare", "<th>コード</th><th>種別</th>",
            (v.types || []).map(code => `<tr><td data-label="コード">${esc(code)}</td>`
              + `<td data-label="種別">${esc(TYPE_LABEL[code] || code)}</td></tr>`).join(""))
      : k === "review_policy" && v && typeof v === "object" && !Array.isArray(v)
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
    if (k === "id_rules") {
      h += `<section data-section="id_rules"><details><summary>ID形式</summary>${body}</details></section>`;
      continue;
    }
    h += `<section><h3>${esc(title)}</h3>${body}`;
    if (k === "statuses" && v.includes("変更対象外")) h += `<p class="body">${outsideChangeGuide}</p>`;
    h += "</section>";
  }
  return h + "</div>";
}

function registryPage(name, entry, ordinal) {
  const data = DATA.registries[name] || {};
  const meta = (DATA.registry_meta || {})[name] || {};
  const hasMeta = Object.keys(meta).length > 0;
  let h = `<div class="card"><span class="badge">プロジェクト共通</span><h2 class="title">${esc(REGISTRY_LABEL[name] || name)}</h2>`;
  if (name === "systems") {
    const ifs = items.filter(i => prefix(i.id) === "IF"
      && Array.isArray(i.participants) && i.participants.length);
    if (ifs.length) {
      const names = [], edges = [], indices = new Map();
      const nodeIndex = (key, name) => {
        if (!indices.has(key)) {
          indices.set(key, names.length);
          names.push(name);
        }
        return indices.get(key);
      };
      for (const i of ifs)
        for (const part of i.participants)
          if (part && part.system)
            edges.push({from: nodeIndex(i.id, itemName(i)),
              to: nodeIndex("system:" + part.system, String(part.system)), label: part.role ?? ""});
      if (edges.length)
        h += `<section><h3>連携構成図</h3>`
          + `<p class="body">矢印はインターフェースから参加する外部システムへ向かい、ラベルは役割を表します。</p>`
          + graphSvg(names, mergeEdges(edges)) + `</section>`;
    }
  }
  const [section, keyField] = REG_KEY[name] || [];
  for (const [k, v] of Object.entries(data).sort(([a], [b]) => byKeyOrder(a, b))) {
    if (v === null || v === "" || (Array.isArray(v) && !v.length)) continue;
    if (k === section && Array.isArray(v) && v.every(x => x && typeof x === "object" && !Array.isArray(x))) {
      // Each definition row carries its key (#580) so a reference
      // link (#_registry/<registry>/<key>) can highlight and
      // scroll to that definition. A repeated key (a calendar id
      // kept for several versions) highlights the first row.
      const cols = (REG_COLS[name] || tableCols(v))
        .filter((c, i) => i === 0 || v.some(x => x[c] !== null
          && x[c] !== undefined && x[c] !== ""
          && !(Array.isArray(x[c]) && !x[c].length)));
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
        const rowMeta = meta[String(x[keyField])] || {};
        return `<tr data-reg-entry="${esc(x[keyField] ?? "")}"${isTarget ? ' class="reg-target"' : ""}>`
          + cols.map(c => `<td data-label="${esc(label(c, null, k))}"${name === "notifications" && c === "message" ? ' class="multiline"' : ""}>${valueHtml(x[c], c)}</td>`).join("")
          + (hasMeta ? `<td data-label="状態">${esc(rowMeta.state || "")}</td>`
              + `<td data-label="使っている項目">${(rowMeta.users || []).length
                  ? rowMeta.users.map(id => byId[id] ? itemLink(byId[id]) : esc(id)).join("<br>")
                  : "なし"}</td>` : "")
          + "</tr>";
      }).join("");
      // Glossary definitions, errors, log events and metric
      // events are explanation; parameters, systems, calendars
      // and design tokens are looked up across rows (#582).
      const kind = ["glossary", "errors", "logs", "metrics", "notifications"].includes(name)
        ? "table-stack" : "table-compare";
      h += `<section><h3>${esc(label(k))}</h3>`
        + tableHtml(kind, cols.map(c => `<th>${esc(label(c, null, k))}</th>`).join("")
            + (hasMeta ? "<th>状態</th><th>使っている項目</th>" : ""), rows)
        + `</section>`;
    } else {
      h += `<section><h3>${esc(label(k))}</h3>${valueHtml(v, k)}</section>`;
    }
  }
  return h + "</div>";
}

function renderMenu() {
  const q = document.getElementById("q").value.trim();
  const pat = q ? new RegExp(q.replace(/[.*+?^${}()|[\\]\\\\]/g, "\\\\$&"), "i") : null;
  const st = document.getElementById("status").value;
  // With a query, each hit also lists the sections that matched
  // (at most three, with the rest counted), each linking
  // straight to that section (#581).
  const hit = [];
  for (const i of items) {
    if (st && !(i.state_labels || [i.status]).includes(st)) continue;
    const matches = pat ? searchMatches(i, pat) : [];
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
  // 同じ題名を区別できるようにIDを右に添える。題名がない場合はIDだけを表示する。
  const renderItem = ({item: i, matches}) =>
      `<a href="#${esc(i.id)}" data-id="${esc(i.id)}" title="${esc(itemName(i))}">`
      + (itemTitle(i) ? `<span>${esc(itemTitle(i))}</span><span class="nav-id">${esc(i.id)}</span>` : esc(i.id))
      + `</a>`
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
  document.getElementById("menu").innerHTML = commonMenu(q, pat) + (TYPE_ORDER.filter(t => groups[t]).map(t => {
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

// 繋がり図は DATA.edges 全体を描く。要件から到達できる分だけでは
// なく、登録簿の行も節点になる（対応表では項目同士だけ）。
// 要件が無いプロジェクトでも、関係があれば図が出る。
function graphEdges(includeRegistries) {
  const edges = (DATA.edges || []).filter(e =>
    includeRegistries || (byId[e.source] && byId[e.target]));
  return mergeEdges(edges.map(e => ({...e, from: e.source, to: e.target})));
}
function graphNodes(edges) {
  const labels = new Map();
  for (const e of edges) {
    if (!labels.has(e.source)) labels.set(e.source, e.source_label);
    if (!labels.has(e.target)) labels.set(e.target, e.target_label);
  }
  return labels;
}
let graphIncludeRegistries = true;
function graphSection(includeRegistries) {
  graphIncludeRegistries = includeRegistries;
  const edges = graphEdges(includeRegistries);
  if (!edges.length)
    return `<h3>繋がり図</h3><p class="body">関係はまだありません。</p>`;
  const labels = graphNodes(edges);
  const options = `<option value="">すべての関係</option>` +
    [...labels.keys()].sort().map(key =>
      `<option value="${esc(key)}">${esc(labels.get(key))}</option>`).join("");
  const legend = [["要件", 0], ["仕様まわり", 1], ["IF・データ・権限など", 2],
    ["設計", 3], ["配備・運用など", 4], ["テスト", 5]]
    .map(([label, g]) => `<span style="color:var(--g${g});font-weight:700">■ ${label}</span>`)
    .join("　")
    + (includeRegistries
      ? `　<span style="color:var(--muted);font-weight:700">■ 登録簿</span>` : "");
  return `<h3>繋がり図</h3>`
    + `<p class="body">${legend}</p>`
    + `<p class="body">${includeRegistries
        ? "項目と登録簿の繋がり全体を図にします。"
        : "項目同士の繋がりを図にします。"}\n節点を選ぶと、その下流だけに絞れます。\n節点をタップすると、直系の先祖（上流）と子孫（下流）が強調されます。\nもう一度タップで解除します。\n選んだ節点に直接つながる矢印のラベルを一覧に示します。\n矢印は参照する側から参照先へ向かいます。</p>`
    + `<p class="no-print" style="margin:12px 0"><select id="graph-req" style="font-size:15px;padding:8px 12px;border-radius:8px;border:1px solid var(--border);background:var(--card);color:var(--ink)">${options}</select></p>`
    + `<div id="graph-relations" aria-live="polite"></div>`
    + figureBlock(`<div id="graph" style="overflow-x:auto"></div>`);
}

function drawGraph(rootId) {
  const layerOf = {};
  GRAPH_LAYERS.forEach((ts, i) => ts.forEach(t => layerOf[t] = i));
  const edges = graphEdges(graphIncludeRegistries);
  const labels = graphNodes(edges);
  // 選んだ節点とその下流（その節点を参照する側へたどれる分）。
  const seen = new Set(rootId ? [rootId] : labels.keys());
  if (rootId) {
    const stack = [rootId];
    while (stack.length) {
      const cur = stack.pop();
      for (const e of edges)
        if (e.target === cur && !seen.has(e.source)) {
          seen.add(e.source); stack.push(e.source);
        }
    }
  }
  const isRegistry = key => !byId[key];
  const layer = key => isRegistry(key) ? 6 : (layerOf[prefix(key)] ?? 3);
  const cols = {};
  [...seen].sort().forEach(key => {
    const l = layer(key);
    (cols[l] = cols[l] || []).push(key);
  });
  const BW = 170, BH = 44, GX = 60, GY = 18;
  const visible = edges.filter(e => seen.has(e.source) && seen.has(e.target));
  const pairs = new Set(visible.map(e => JSON.stringify([e.source, e.target])));
  const layers = Object.keys(cols).map(Number).sort((a, b) => a - b);
  const pos = {};
  layers.forEach((l, li) => cols[l].forEach((key, j) =>
    pos[key] = [20 + li * (BW + GX), 20 + j * (BH + GY)]));
  const W = layers.length * (BW + GX) + 40;
  const H = Math.max(...layers.map(l => cols[l].length)) * (BH + GY) + 40;
  let svg = `<svg viewBox="0 0 ${W} ${H}" style="width:100%;height:auto;--graph-w:${W}px">`;
  svg += '<defs><marker id="graph-arr" viewBox="0 0 10 10" refX="9" refY="5" markerWidth="6" markerHeight="6" orient="auto-start-reverse"><path d="M0,0 L10,5 L0,10 z" fill="var(--accent)"/></marker></defs>';
  for (const e of visible) {
    const [x1, y1] = pos[e.source], [x2, y2] = pos[e.target];
    const cx1 = x1 + BW / 2, cy1 = y1 + BH / 2;
    const cx2 = x2 + BW / 2, cy2 = y2 + BH / 2;
    const dx = cx2 - cx1, dy = cy2 - cy1;
    // 箱の縁から縁へ引く。向きによらず矢印の先が箱に隠れない。
    const clip = (cx, cy, vx, vy) => {
      const t = Math.min(vx ? (BW / 2) / Math.abs(vx) : Infinity,
        vy ? (BH / 2) / Math.abs(vy) : Infinity);
      return [cx + vx * (Number.isFinite(t) ? t : 0),
        cy + vy * (Number.isFinite(t) ? t : 0)];
    };
    let path;
    if (e.source === e.target) {
      path = `M ${x1} ${cy1 + 10} C ${x1 - 24} ${cy1 + 28}, ${x1 - 24} ${cy1 - 28}, ${x1} ${cy1 - 10}`;
    } else {
      const [sx, sy] = clip(cx1, cy1, dx, dy);
      const [tx, ty] = clip(cx2, cy2, -dx, -dy);
      const bend = Math.sign(dx) * 30;
      const offset = pairs.has(JSON.stringify([e.target, e.source])) ? 12 : 0;
      const ox = -dy / Math.hypot(dx, dy) * offset, oy = dx / Math.hypot(dx, dy) * offset;
      path = `M ${sx} ${sy} C ${sx + bend + ox} ${sy + oy}, ${tx - bend + ox} ${ty + oy}, ${tx} ${ty}`;
    }
    svg += `<path data-edge="${esc(e.source)}>${esc(e.target)}" d="${path}" fill="none" stroke="var(--border)" stroke-width="1.2" marker-end="url(#graph-arr)"><title>${esc(e.label)}</title></path>`;
  }
  for (const key of seen) {
    const [x, y] = pos[key];
    const root = key === rootId;
    const registry = isRegistry(key);
    const g = layer(key);
    const fill = registry ? "var(--panel)" : `var(--g${g}-bg)`;
    const stroke = registry ? "var(--muted)" : `var(--g${g})`;
    const label = labels.get(key) || key;
    let main, sub;
    if (registry) {
      const at = label.indexOf("：");
      main = at >= 0 ? label.slice(at + 1) : label;
      sub = at >= 0 ? label.slice(0, at) : "";
    } else {
      main = itemTitle(byId[key]) || key;
      sub = itemTitle(byId[key]) ? `（${key}）` : "";
    }
    svg += `<g data-node="${esc(key)}" style="cursor:pointer"><title>${esc(label)}</title>`
      + `<rect x="${x}" y="${y}" width="${BW}" height="${BH}" rx="8" fill="${fill}" stroke="${stroke}" stroke-width="${root ? 2.6 : 1.4}"/>`
      + `<text x="${x + BW / 2}" y="${y + 19}" text-anchor="middle" font-size="11" font-weight="700" fill="${stroke}">${esc(shorten(main, 14))}</text>`
      + `<text x="${x + BW / 2}" y="${y + 35}" text-anchor="middle" font-size="10.5" fill="var(--muted)">${esc(shorten(sub, 16))}</text></g>`;
  }
  document.getElementById("graph").innerHTML = svg + "</svg>";
  return visible;
}

let graphFocus = null;
function highlightGraph(edges, rootId) {
  const g = document.getElementById("graph");
  if (!g) return;
  const selected = graphFocus || rootId;
  const relations = edges.filter(e => e.source === selected || e.target === selected);
  document.getElementById("graph-relations").innerHTML = relations.length
    ? `<ul>${relations.map(e =>
        `<li>${esc(e.source_label)} → ${esc(e.target_label)}（${esc(e.label)}）</li>`
      ).join("")}</ul>` : "";
  if (!graphFocus) {
    g.querySelectorAll("[data-node],[data-edge]").forEach(el => { el.style.opacity = ""; el.style.strokeWidth = ""; });
    return;
  }
  // Ancestors and descendants only: walking both directions at once
  // would spread through siblings and light up nearly everything.
  const rel = new Set([graphFocus]);
  const walk = next => {
    const stack = [graphFocus];
    while (stack.length) {
      const cur = stack.pop();
      for (const nx of next(cur)) if (!rel.has(nx)) { rel.add(nx); stack.push(nx); }
    }
  };
  walk(cur => edges.filter(e => e.source === cur).map(e => e.target));
  walk(cur => edges.filter(e => e.target === cur).map(e => e.source));
  g.querySelectorAll("[data-node]").forEach(el => el.style.opacity = rel.has(el.dataset.node) ? "" : "0.15");
  g.querySelectorAll("[data-edge]").forEach(el => {
    const [a, b] = el.dataset.edge.split(">");
    const on = rel.has(a) && rel.has(b);
    el.style.opacity = on ? "" : "0.08";
    el.style.strokeWidth = on ? "2.4" : "1.2";
  });
}

// 不正なパーセント符号化（#100% など）でも描画を止めない。
const safeDecode = text => {
  try { return decodeURIComponent(text); } catch { return text; }
};
function markActive() {
  const id = safeDecode(location.hash.slice(1));
  // A definition link (#_registry/params/auth.lock_minutes) still
  // marks its registry's menu entry.
  const menuId = id.startsWith("_registry/")
    ? `_registry/${id.slice("_registry/".length).split("/")[0]}`
    : id.split("/")[0];
  document.querySelectorAll("#menu a").forEach(a => {
    const active = a.dataset.id === menuId;
    a.classList.toggle("active", active);
    if (active && !a.classList.contains("search-hit")) a.setAttribute("aria-current", "page");
    else a.removeAttribute("aria-current");
  });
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
  const id = safeDecode(rawId);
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
    ? safeDecode(regParts[1]) : undefined;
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
    ? safeDecode(changeParts.slice(1).join("/")) : undefined;
  const itemParts = regParts === null && changeParts === null && rawId.includes("/") ? rawId.split("/") : null;
  const itemId = itemParts === null ? id : safeDecode(itemParts[0]);
  const sectionKey = itemParts !== null && itemParts.length > 1
    ? safeDecode(itemParts[1]) : undefined;
  const main = document.getElementById("main");
  main.innerHTML = (
    id === "_digest" ? digestPage()
    : id === "_matrix" ? matrixPage()
    : id === "_graph" ? graphPage()
    : id === "_screens" ? screensPage()
    : id === "_data" ? dataPage()
    : id === "_jobs" ? jobsPage()
    : id === "_open-questions" ? openQuestionsPage()
    : itemId === "_project" ? projectPage()
    : changeParts !== null ? (changeStem === undefined ? changesPage() : changePage(changeStem))
    : regParts !== null ? registryPage(regName, regEntry, regOrdinal)
    : byId[itemId] ? itemPage(byId[itemId], sectionKey) : homePage());
  const current = byId[itemId] ? itemName(byId[itemId]) : main.querySelector("h2.title")?.textContent;
  const parent = byId[itemId] ? TYPE_LABEL[prefix(itemId)] : "プロジェクト共通";
  const trail = id ? `<a href="#">トップ（項目一覧）</a><span aria-hidden="true">/</span>`
    + `<span>${esc(parent || "仕様項目")}</span><span aria-hidden="true">/</span>` : "";
  main.insertAdjacentHTML("afterbegin", `<div class="breadcrumb" role="navigation" aria-label="パンくず">`
    + trail + `<span aria-current="page">${esc(id ? current || id : "トップ（項目一覧）")}</span></div>`);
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
    let visible;
    const refreshGraph = () => {
      graphFocus = null;
      visible = drawGraph(graphReq.value);
      highlightGraph(visible, graphReq.value);
    };
    refreshGraph();
    graphReq.addEventListener("change", refreshGraph);
    document.getElementById("graph").addEventListener("click", e => {
      const node = e.target.closest("[data-node]");
      if (!node) return;
      graphFocus = graphFocus === node.dataset.node ? null : node.dataset.node;
      highlightGraph(visible, graphReq.value);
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
const STATE_ORDER = ["承認待ち","提示待ち","提示中","承認前","承認済み","完了","取り下げた変更の対象","変更対象外","承認後に変更","承認履歴と比較不能","未決事項あり"];
const statuses = STATE_ORDER.filter(s => items.some(i =>
  (i.state_labels || [i.status]).includes(s)));
document.getElementById("status").innerHTML += statuses.map(s => `<option value="${esc(s)}">${esc(statusJa(s))}</option>`).join("");
document.getElementById("q").addEventListener("input", renderMenu);
document.getElementById("status").addEventListener("change", renderMenu);
const nav = document.getElementById("nav");
const menuToggle = document.getElementById("menu-toggle");
const mobile = matchMedia("(max-width:760px)");
try { if (localStorage.getItem("tora-menu") === "closed") nav.classList.add("closed"); } catch (e) {}

function setDrawer(open) {
  nav.classList.toggle("open", open);
  nav.inert = mobile.matches && !open;
  document.querySelector("header").inert = open;
  document.getElementById("main").inert = open;
  menuToggle.setAttribute("aria-expanded", String(mobile.matches ? open : !nav.classList.contains("closed")));
  if (open) {
    nav.scrollTop = 0;
    document.getElementById("menu-close").focus();
  }
}

function closeDrawer() {
  if (!nav.classList.contains("open")) return;
  setDrawer(false);
  menuToggle.focus();
}

setDrawer(false);
mobile.addEventListener("change", () => setDrawer(false));
document.getElementById("menu-close").addEventListener("click", closeDrawer);
document.querySelector(".nav-backdrop").addEventListener("click", closeDrawer);
document.addEventListener("keydown", e => {
  if (!nav.classList.contains("open")) return;
  if (e.key === "Escape") {
    e.preventDefault();
    closeDrawer();
  }
  if (e.key === "Tab") {
    const controls = [...nav.querySelectorAll("button, input, select, a, summary")].filter(el => el.getClientRects().length);
    const first = controls[0], last = controls.at(-1);
    if (document.activeElement === (e.shiftKey ? first : last)) {
      e.preventDefault();
      (e.shiftKey ? last : first).focus();
    }
  }
});
menuToggle.addEventListener("click", () => {
  if (mobile.matches) { setDrawer(true); return; }
  nav.classList.toggle("closed");
  setDrawer(false);
  try { localStorage.setItem("tora-menu", nav.classList.contains("closed") ? "closed" : "open"); } catch (e) {}
  enhanceTables();
});
addEventListener("resize", enhanceTables);
// Opening a collapsed cell (the matrix's other-downstream list)
// can make its table overflow, or stop overflowing (#582).
addEventListener("toggle", enhanceTables, true);
nav.addEventListener("click", e => {
  if (e.target.closest("a")) closeDrawer();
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
  if (!byId[parts[0]] && parts[0] !== "_project") return;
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


def _fields(row, names):
    """画面で参照する欄だけを埋め込み、変換層の追加情報は既定で除外する。"""
    return {name: row[name] for name in names.split() if name in row}


def _digest_payload(digest):
    result = _fields(digest, "delta change_id base_label proposal bugfix preserved_behaviors route "
                     "setting_changes changes presentation_hints waiting_hint waiting questions confirmations changed targets "
                     "approval_guide coverage_counts confirmation_summary")
    if "decisions" in digest:
        result["decisions"] = {
            basis: [_fields(row, "kind id stem text note") for row in rows]
            for basis, rows in digest["decisions"].items()}
    return result


def render_html(data):
    """変換済みデータから単一ファイルHTMLの文字列を返す。"""
    assets = {name: data_uri(image_mime(image), image) for name, image in data.get("images", {}).items()}
    if data.get("overview"):
        assets["overview.svg"] = data["overview"]
    changes = data.get("changes") or []
    payload = json.dumps(
        {"project": _fields(data.get("project") or {}, "project notice packs counts requirements "
                            "domains id_rules components profile statuses applicability review_policy"),
         "items": data.get("items") or [],
         "registries": data.get("registries") or {},
         "assets": assets,
         "changes": [_fields({**t, "proposal": t.get("proposal") or "（提案内容なし）"},
                             "id stem state approval_notice proposal proposal_label bugfix preserved_behaviors "
                             "route kind base_label guide withdrawal targets references impacts "
                             "stop_reasons intake") for t in changes],
         "change_phases": {t["stem"]: t["phase"] for t in changes},
         "digest": _digest_payload(data.get("digest") or {}),
         "coverage": data.get("coverage") or [],
         "edges": [_fields(e, "source source_label label target target_label")
                   for e in data.get("edges") or []],
         "paths": [{"distance": row["distance"],
                    "path": [_fields(step, "key label") for step in row["path"]]}
                   for row in data.get("paths") or []],
         "glossary_columns": data.get("glossary_columns") or glossary_columns(),
         "registry_meta": data.get("registry_meta") or {}},
        ensure_ascii=False, default=str,
        # Escape every < in the embedded JSON: a description
        # holding <!-- followed by <script> would put the HTML
        # parser into script-data double-escaped state and the
        # real </script> would no longer close the script, so
        # the page would not open. < only occurs inside JSON
        # strings, and the unicode escape reads back as <.
    ).replace("<", "\\u003c")
    info = (data.get("project") or {}).get("project")
    title = info.get("title") if isinstance(info, dict) else None
    if not isinstance(title, str) or not title:
        title = "仕様書"
    head, _, tail = TEMPLATE.partition("__DATA__")
    head = head.replace("__LIGHT__", _LIGHT).replace("__DARK__", _DARK)
    tail = tail.replace("__OUTSIDE_CHANGE_GUIDE__", OUTSIDE_CHANGE_GUIDE)
    tail = tail.replace("__SCOPE_COVERAGE_GUIDE__", SCOPE_COVERAGE_GUIDE)
    tail = tail.replace("__COVERAGE_GUIDE__", json.dumps(COVERAGE_GUIDE, ensure_ascii=False))
    tail = tail.replace("__DATA_DIAGRAM_NOTE__", json.dumps(DATA_DIAGRAM_NOTE, ensure_ascii=False))
    return head.replace("__TITLE__", html_module.escape(title)) + payload + tail
