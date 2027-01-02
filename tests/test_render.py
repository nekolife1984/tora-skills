"""描画（Markdown／HTML）の回帰テスト。

Issue #26 レビュー1回目の必須指摘に対応する。登録簿ページの
JSエラー、権限マトリクスの見出し、カレンダー1件の展開、
繋がり図の範囲、承認依頼詳細の対応表、登録簿写像、Markdownの
エスケープ、図の節点と矢印の一致を、生成物とJSの実実行で確かめる。
"""
import base64
from hashlib import sha256
from itertools import product
import json
from pathlib import PureWindowsPath
import re
import shutil
import struct
import subprocess
import sys
from unittest.mock import patch
from xml.etree import ElementTree
import zlib

import yaml

from test_workflow import PROTECTED_URL_CASES, R1, R2, REQ, ROOT, SKILL, SPEC, TEST, ProjectTest, copy_sample

sys.path.insert(0, str(SKILL / "scripts"))
from tora_lib import build as build_lib
from tora_lib import approval, images, legacy, overview, render_html, render_md
from tora_lib.project import Project
from tora_lib.revision import generated_state
from tora_lib.workflow import load_changes, workflow


ONE_PIXEL_PNG = base64.b64decode(
    "iVBORw0KGgoAAAANSUhEUgAAAAEAAAABCAQAAAC1HAwCAAAAC0lEQVR42mNk+A8AAQUBAScY42YAAAAASUVORK5CYII=")


def png_chunk(kind, data=b""):
    return (struct.pack(">I", len(data)) + kind + data
            + struct.pack(">I", zlib.crc32(kind + data)))


NODE_SCRIPT = r"""
const fs = require("fs");
const vm = require("vm");
const html = fs.readFileSync(process.argv[2], "utf8");
const routes = JSON.parse(fs.readFileSync(process.argv[3], "utf8"));
const script = html.split("<script>\n")[1].split("\n</script>")[0];
const elements = new Map();
function element() {
  const classes = new Set();
  return {
    innerHTML: "", textContent: "", value: "", dataset: {}, style: {},
    setAttribute(key, value) { this[key] = value; }, removeAttribute(key) { delete this[key]; },
    insertAdjacentHTML(position, value) { this.innerHTML = value + this.innerHTML; },
    classList: {
      add(name) { classes.add(name); },
      remove(name) { classes.delete(name); },
      toggle(name, enabled = !classes.has(name)) {
        if (enabled) classes.add(name); else classes.delete(name);
        return enabled;
      },
      contains(name) { return classes.has(name); },
    },
    addEventListener(type, handler) { this["on" + type] = handler; },
    querySelectorAll() { return []; },
    querySelector(selector) {
      if (selector !== "h2.title") return null;
      const title = this.innerHTML.match(/<h2 class="title">(.*?)<\/h2>/);
      return title ? {textContent: title[1]} : null;
    },
    closest() { return null; },
    scrollIntoView() {}, focus() {},
  };
}
const sandbox = {
  console,
  location: {hash: ""},
  localStorage: {getItem() { return null; }, setItem() {}},
  matchMedia(query) { return {matches: query === "(max-width:760px)", addEventListener() {}}; },
  addEventListener() {},
  scrollTo() {},
  document: {
    documentElement: {dataset: {}},
    getElementById(id) {
      if (!elements.has(id)) elements.set(id, element());
      return elements.get(id);
    },
    querySelectorAll() { return []; },
    querySelector(selector) {
      return ["header", ".nav-backdrop"].includes(selector) ? this.getElementById(selector) : null;
    },
    addEventListener(type, handler) { this["on" + type] = handler; },
  },
};
sandbox.window = sandbox;
vm.createContext(sandbox);
vm.runInContext(script, sandbox);
if (routes.includes("_project")) {
  const assert = require("assert").strict;
  const nav = elements.get("nav");
  const toggle = elements.get("menu-toggle");
  for (const close of [
    () => elements.get("menu-close").onclick(),
    () => elements.get(".nav-backdrop").onclick(),
    () => sandbox.document.onkeydown({key: "Escape", preventDefault() {}}),
    () => nav.onclick({target: {closest: selector => selector === "a"}}),
  ]) {
    toggle.onclick();
    assert.equal(toggle["aria-expanded"], "true");
    assert(nav.classList.contains("open"));
    assert(elements.get("main").inert);
    close();
    assert.equal(toggle["aria-expanded"], "false");
    assert(!nav.classList.contains("open"));
    assert(!elements.get("main").inert);
  }
}
const out = {};
for (const route of routes) {
  // 文字列はハッシュ、オブジェクトは {hash, status} で状態の
  // 絞り込みを選んだ状態のメニューも確かめる。
  const hash = typeof route === "string" ? route : route.hash || "";
  const key = typeof route === "string" || route.query ? hash
    : hash + "|status=" + (route.status || "");
  if (typeof route === "object" && "status" in route) {
    if (!elements.has("status")) elements.set("status", element());
    elements.get("status").value = route.status;
    sandbox.renderMenu();
  }
  if (typeof route === "object" && route.query) {
    sandbox.document.getElementById("q").value = route.query;
    sandbox.renderMenu();
  }
  sandbox.location.hash = hash ? "#" + hash : "";
  sandbox.route();
  if (route.graphActions) {
    const select = elements.get("graph-req");
    const graph = elements.get("graph");
    const relations = route.graphActions.map(action => {
      if ("root" in action) {
        select.value = action.root;
        select.onchange();
      } else if (action.tap) {
        graph.onclick({target: {closest: () => ({dataset: {node: action.tap}})}});
      }
      return elements.get("graph-relations").innerHTML;
    });
    out[hash] = {main: elements.get("main").innerHTML, relations};
    continue;
  }
  out[key] = {
    main: elements.get("main").innerHTML,
    graph: elements.has("graph") ? elements.get("graph").innerHTML : "",
    menu: elements.get("menu").innerHTML,
    statusOptions: elements.has("status")
      ? elements.get("status").innerHTML : "",
  };
}
process.stdout.write(JSON.stringify(out));
"""


def mermaid_edges(page):
    """Mermaid図の節点表示名と矢印（表示名の組、ラベル）を返す。"""
    diagram = page.split("```mermaid\n")[1].split("```")[0]
    nodes = dict(re.findall(r'^\s+(\w+)\(?\["(.*)"\]\)?$', diagram, re.M))
    edges = []
    for line in diagram.splitlines():
        match = re.match(r"\s+(\w+) -->(?:\|(.*)\|)? (\w+)$", line)
        if match:
            edges.append((nodes[match.group(1)], nodes[match.group(3)],
                          match.group(2) or ""))
    return set(nodes.values()), edges


class RenderTest(ProjectTest):
    def load_sample(self):
        copy_sample(ROOT / "examples/sample-packs/specs", self.specs)
        self.run_cli("init")

    def run_routes(self, html, routes):
        node = shutil.which("node")
        if not node:
            self.skipTest("node が無いためJSスモークテストを省略")
        html_path = self.root / "page.html"
        html_path.write_text(html, encoding="utf-8")
        routes_path = self.root / "routes.json"
        routes_path.write_text(json.dumps(routes), encoding="utf-8")
        script_path = self.root / "routes.js"
        script_path.write_text(NODE_SCRIPT, encoding="utf-8")
        result = subprocess.run(
            [node, str(script_path), str(html_path), str(routes_path)],
            capture_output=True, text=True)
        self.assertEqual(result.returncode, 0, result.stderr)
        return json.loads(result.stdout)

    def assert_no_empty_tables(self, markdown, pages):
        for name, text in markdown.items():
            # 区切り行の直後にはデータ行が必要。
            self.assertNotRegex(text, r"(?m)^\|(?:---\|)+$(?!\n\|)", name)
        for route, page in pages.items():
            self.assertNotRegex(page["main"], r"<tbody>\s*</tbody>", route)

    def test_spec_rule_verification_display(self):
        self.sample()
        spec = self.sources / "items" / f"{SPEC}.yaml"
        item = self.read(spec)
        item["verification_method"] = "inspection"
        item["rules"][0].update(verification_method="unverifiable", verification_note="実機がなく<表示>を確認できない。")
        del item["rules"][1]["verification_method"]
        for default, expected in (("inspection", "点検（既定）"), (None, "未指定")):
            with self.subTest(default=default):
                if default is None:
                    del item["verification_method"]
                self.write(spec, item)
                self.run_cli("build")
                markdown = (self.specs / "markdown/items" / f"{SPEC}.md").read_text()
                self.assertIn("| 規則ID | 規則 | 確認方法 | 確認の補足 |", markdown)
                self.assertIn(r"| 検証できない | 実機がなく\<表示\>を確認できない。 |", markdown)
                self.assertIn(f"| {expected} |", markdown)
                html = (self.specs / "spec.html").read_text()
                body = self.run_routes(html, [SPEC])[SPEC]["main"]
                self.assertIn("確認方法　検証できない", body)
                self.assertIn("確認の補足　実機がなく&lt;表示&gt;を確認できない。", body)
                self.assertIn(f"確認方法　{expected}", body)
                for query in (expected, "検証できない", "unverifiable"):
                    with self.subTest(query=query):
                        menu = self.run_routes(html, [{"hash": SPEC, "query": query}])[SPEC]["menu"]
                        hit = re.search(rf'href="#{SPEC}/rules"[^>]*>(.*?)</a>', menu)
                        self.assertIsNotNone(hit)
                        self.assertIn(f"<mark>{query}</mark>", hit.group(1))

    def test_html_dashboard_and_mobile_menu(self):
        self.load_sample()
        self.run_cli("build")
        html = (self.specs / "spec.html").read_text()
        for marker in ('--primary:#0F172A', '--accent:#0369A1', 'font-variant-numeric:tabular-nums',
                       'id="menu-toggle"', 'aria-controls="nav"', 'メニュー', 'class="nav-backdrop"',
                       'class="drawer-head"', '仕様目次', 'id="menu-close"', '閉じる',
                       'nav.open { visibility:visible; transform:translateX(0); }'):
            self.assertIn(marker, html)
        self.assertNotIn("#e8762d", html)
        pages = self.run_routes(html, ["", "_project", "_digest", "SPEC-BOOK-001", "_screens"])
        for page in pages.values():
            self.assertIn('aria-label="パンくず"', page["main"])
            self.assertIn('aria-current="page"', page["main"])
        self.assertIn('<span class="nav-id">SPEC-BOOK-001</span>', pages[""]["menu"])
        self.assertRegex(pages["SPEC-BOOK-001"]["main"], r'class="badge [^"]*"><svg .*?</svg>変更対象外')
        project = pages["_project"]["main"]
        for label, count, description in (
            ("仕様項目", 20, "要件・仕様・画面・テストなど"),
            ("登録簿の登録件数", 9, "用語・設定値・通知などの一覧"),
            ("有効な機能パック", 5, "核・画面・データ・設計・運用"),
            ("変更のまとまり", 0, "承認・実装を進める単位"),
        ):
            self.assertIn(f'<div class="stat-label">{label}</div><div class="stat-value">{count}'
                          f'<span class="stat-unit">件</span></div><div class="stat-desc">{description}', project)
        digest = pages["_digest"]["main"]
        for label in ("承認待ちの変更", "決まっていないこと", "承認後の再確認項目"):
            self.assertIn(f'<div class="stat-label">{label}</div>', digest)
        self.assertNotIn('class="stat emphasis"', digest)
        self.assertIn('class="coverage-pills"', digest)
        for content in (project, digest):
            self.assertIn('class="next-action"', content)
            self.assertIn("<strong>次にすること</strong>", content)

    def test_project_pack_stat_uses_enabled_names(self):
        for packs, description in [(["核"], "核"), (["核", "画面"], "核・画面"), ([], "なし")]:
            with self.subTest(packs=packs):
                html = render_html.render_html({"project": {"packs": packs}})
                project = self.run_routes(html, ["_project"])["_project"]["main"]
                self.assertIn(f'<div class="stat-label">有効な機能パック</div><div class="stat-value">{len(packs)}'
                              f'<span class="stat-unit">件</span></div><div class="stat-desc">{description}</div>', project)

    def test_html_dashboard_counts_registry_entries(self):
        self.load_sample()
        glossary = self.sources / "glossary.yaml"
        data = self.read(glossary)
        data["terms"].append({"term": "返却", "definition": "借りた図書を図書館に戻すこと。"})
        self.write(glossary, data)
        self.run_cli("build")
        html = (self.specs / "spec.html").read_text()
        project = self.run_routes(html, ["_project"])["_project"]["main"]
        index = (self.specs / "spec.md").read_text()
        self.assertIn("| 登録簿の登録件数（用語・設定値・通知などの一覧） | 10件 |", index)
        self.assertIn("<summary>登録簿（登録件数の合計10件）</summary>", index)
        self.assertIn("[用語集](markdown/_project/registry-glossary.md)（2件）", index)
        self.assertIn('<div class="stat-label">登録簿の登録件数</div><div class="stat-value">10'
                      '<span class="stat-unit">件</span></div>', project)

    def test_generated_control_characters_block_build_and_request(self):
        unit = self.sample()
        self.append(self.review(unit["revision"], unit["impact_basis"]))
        for renderer, content in (("tora_lib.render_md.render_markdown", {"specs/spec.md": "本文\x00"}),
                                  ("tora_lib.render_html.render_html", "<title>本文\x7f</title>")):
            with self.subTest(renderer=renderer), patch(renderer, return_value=content):
                for args in (("build",), ("request", "count")):
                    result = self.run_cli(*args, expected=2)
                    self.assertIn("制御文字", result["message"])
                    self.assertFalse((self.specs / "spec.html").exists())
                    self.assertFalse((self.specs / ".tora/requests").exists())

    def test_windows_cleanup_paths(self):
        root = PureWindowsPath("C:/project")
        current = {
            "specs/markdown/items/scr-book-001.md",
            "specs/markdown/_project/assets/selection.svg",
        }
        for path in ("specs/markdown/items/SCR-BOOK-001.md",
                     "specs/markdown/_project/assets/Selection.svg"):
            self.assertTrue(build_lib._is_current(root / path, root, current))
        self.assertFalse(build_lib._is_current(root / "specs/markdown/items/old.md", root, current))

    def test_render_windows_asset_keys_use_forward_slashes(self):
        self.load_sample()
        project = Project(self.root)
        project.configure()
        project.load()
        image = (self.sources / "assets/screens/selection.svg").read_bytes()

        assets = PureWindowsPath(build_lib.ASSETS)
        with patch.object(build_lib, "ASSETS", assets):
            files = build_lib.render(project, "rev", [])

        self.assertIn("specs/markdown/_project/assets/overview.svg", list(files))
        self.assertIn(f"specs/markdown/_project/assets/{images.asset_name(image)}", list(files))

    def test_rebuild_keeps_current_screen_image(self):
        self.load_sample()
        self.run_cli("build")
        project = Project(self.root)
        project.configure()
        project.load()
        assets = self.specs / "markdown/_project/assets"
        image = (self.sources / "assets/screens/selection.svg").read_bytes()
        current = assets / images.asset_name(image)
        old_image = b'<svg xmlns="http://www.w3.org/2000/svg"/>'
        stale = assets / images.asset_name(old_image)
        stale.write_bytes(old_image)
        legacy_asset = assets / (sha256(image).hexdigest() + ".svg")
        legacy_asset.write_bytes(image)
        self.assertEqual(generated_state(project, []), "stale")

        files = self.run_cli("build")["files"]
        self.assertIn(current.relative_to(self.root).as_posix(), files)
        self.assertEqual(current.read_bytes(), image)
        self.assertFalse(stale.exists())
        self.assertFalse(legacy_asset.exists())
        self.assertEqual(generated_state(project, []), "current")
        record = json.loads((self.specs / ".tora/build.json").read_text())
        self.assertEqual(set(record["files"]), set(files))
        self.assertNotIn(stale.relative_to(self.root).as_posix(), record["files"])

    def test_project_overview_and_screen_image(self):
        self.load_sample()
        files = self.run_cli("build")["files"]
        assets = self.specs / "markdown/_project/assets"
        svg = (assets / "overview.svg").read_text()
        self.assertIn("specs/markdown/_project/assets/overview.svg", files)
        root = ElementTree.fromstring(svg)
        self.assertEqual(root.get("viewBox"), "0 0 900 420")
        self.assertEqual([t.text for t in root.findall(".//{*}text") if t.get("fill") == "#795018"],
                         ["仕様化", "実現", "予約"])
        for label in ("図書予約", "図書の予約", "予約受付", "図書選択", "予約確認",
                      "利用者", "配信サービス", "論理データ", "予約手続き"):
            self.assertIn(label, svg)
        self.assertIn("![プロジェクト概要図](markdown/_project/assets/overview.svg)",
                      (self.specs / "spec.md").read_text())
        self.assertIn("![プロジェクト概要図](assets/overview.svg)",
                      (assets.parent / "project.md").read_text())
        image = (self.sources / "assets/screens/selection.svg").read_bytes()
        name = sha256(image).hexdigest()[:32] + ".svg"
        self.assertIn(f"specs/markdown/_project/assets/{name}", files)
        self.assertEqual((assets / name).read_bytes(), image)
        page = (self.specs / "markdown/items/SCR-BOOK-001.md").read_text()
        self.assertIn(f"![画面イメージ](../_project/assets/{name})", page)
        pages = self.run_routes((self.specs / "spec.html").read_text(), [
            "", "_project", "SCR-BOOK-002", {"hash": "SCR-BOOK-001", "query": "selection.svg"}])
        for route in ("", "_project"):
            main = pages[route]["main"]
            self.assertIn(svg, main)
            self.assertIn('class="diagram-zoom"', main)
            self.assertNotIn("data:image/svg+xml", main)
        screen = pages["SCR-BOOK-001"]
        self.assertIn("data:image/svg+xml;base64," + base64.b64encode(image).decode(), screen["main"])
        self.assertIn('class="diagram-zoom"', screen["main"])
        self.assertIn('href="#SCR-BOOK-001/screen_image"', screen["menu"])
        confirmation = (self.sources / "assets/screens/confirmation.svg").read_bytes()
        self.assertIn("data:image/svg+xml;base64," + base64.b64encode(confirmation).decode(),
                      pages["SCR-BOOK-002"]["main"])
        self.assertNotIn(base64.b64encode(image).decode(), pages["SCR-BOOK-002"]["main"])

    def test_overview_requires_explicit_relations(self):
        spec = {"id": "SPEC-A-001", "type": "specification"}
        screen = {"id": "SCR-A-001", "type": "screen",
                  "links": {"upstream": [spec["id"]]},
                  "link_labels": {spec["id"]: ["呼び出し先"]}}
        self.assertIsNone(overview.arrow(spec, screen))
        screen["link_labels"][spec["id"]].append("実現する仕様")
        self.assertEqual(overview.arrow(spec, screen), "実現")
        other = {"id": "SCR-A-002", "type": "screen",
                 "actions": [{"action": "戻る", "destination": screen["id"]}]}
        screen["link_labels"][other["id"]] = ["遷移先"]
        self.assertIsNone(overview.arrow(screen, other))
        self.assertEqual(overview.arrow(other, screen), "戻る")

    def test_overview_prefers_realized_spec_and_satisfied_requirement(self):
        def item(kind, number, title, links=None):
            return {"id": f"{kind}-{number}", "title": title,
                    "type": {"REQ": "requirement", "SPEC": "specification", "SCR": "screen"}[kind],
                    "links": {"upstream": list(links or {})}, "link_labels": links or {}}

        items = [
            item("REQ", 1, "参考要件"), item("REQ", 2, "対象要件"),
            item("SPEC", 1, "呼び出し先"),
            item("SPEC", 2, "対象仕様", {"REQ-1": ["参照"], "REQ-2": ["満たす要件"]}),
            item("SCR", 1, "選択画面", {"SPEC-1": ["呼び出し先"], "SPEC-2": ["実現する仕様"]}),
        ]
        project = {"title": "予約", "purpose": "図書の予約"}
        labels = {"REQ": "要件", "SPEC": "仕様", "SCR": "画面"}
        svg = overview.overview(project, items, labels)
        for text in ("対象要件", "対象仕様", "仕様化", "実現"):
            self.assertIn(text, svg)
        self.assertNotIn("参考要件", svg)
        self.assertNotIn("呼び出し先", svg)
        items[-1]["link_labels"]["SPEC-2"] = ["参照"]
        self.assertIn("呼び出し先", overview.overview(project, items, labels))

    def test_overview_prefers_visible_transition_to_another_screen(self):
        def screen(number, *actions):
            return {"id": f"SCR-{number}", "type": "screen", "title": f"画面{number}",
                    "links": {"upstream": []},
                    "actions": [{"destination": f"SCR-{target}", "action": name}
                                for target, name in actions],
                    "transitions": [{"to": f"SCR-{target}", "on": name}
                                    for target, name in actions]}

        project = {"title": "予約", "purpose": "図書の予約"}
        items = [
            screen(3, (1, "戻る")),
            screen(2, (2, "更新"), (9, "範囲外"), (4, "確認"), (3, "選択")),
            screen(1, (1, "再読込")), screen(4),
        ]
        svg = overview.overview(project, items, {"SCR": "画面"})
        for name in ("画面2", "画面4", "確認"):
            self.assertIn(name, svg)
        for name in ("画面1", "画面3", "範囲外", "更新", "選択"):
            self.assertNotIn(name, svg)

        svg = overview.overview(project, [items[1], items[2]], {"SCR": "画面"})
        texts = {t.text: t for t in ElementTree.fromstring(svg).findall(".//{*}text")}
        self.assertEqual(texts["再読込"].get("x"), texts["画面1"].get("x"))
        self.assertNotIn("h94", svg)

    def test_overview_places_direct_requirement_next_to_screen(self):
        req = {"id": "REQ-1", "title": "予約要件", "type": "requirement"}
        spec = {"id": "SPEC-1", "title": "独立仕様", "type": "specification"}
        screen = {"id": "SCR-1", "title": "予約画面", "type": "screen",
                  "links": {"upstream": [req["id"]]},
                  "link_labels": {req["id"]: ["満たす要件"]}}
        self.assertIsNone(overview.related([spec], screen, "実現する仕様"))
        svg = overview.overview({"title": "予約", "purpose": "図書の予約"},
                                [spec, screen, req], {"REQ": "要件", "SPEC": "仕様", "SCR": "画面"})
        texts = {t.text: t for t in ElementTree.fromstring(svg).findall(".//{*}text")}
        self.assertEqual(texts["予約要件"].get("y"), texts["予約画面"].get("y"))
        self.assertGreater(int(texts["独立仕様"].get("y")), int(texts["予約画面"].get("y")))
        self.assertIn("実現", texts)

    def test_overview_direct_requirement_with_called_spec(self):
        screen = {"id": "SCR-1", "title": "選択画面", "type": "screen",
                  "links": {"upstream": ["REQ-1", "SPEC-2"]},
                  "link_labels": {"REQ-1": ["満たす要件"], "SPEC-2": ["呼び出し先"]},
                  "actions": [{"action": "検索", "calls": "SPEC-2"}]}
        items = [
            {"id": "REQ-1", "title": "直接要件", "type": "requirement"},
            {"id": "REQ-2", "title": "検索要件", "type": "requirement"},
            {"id": "SPEC-1", "title": "独立仕様", "type": "specification"},
            {"id": "SPEC-2", "title": "検索仕様", "type": "specification",
             "links": {"upstream": ["REQ-2"]}, "link_labels": {"REQ-2": ["満たす要件"]}},
            screen,
        ]
        svg = overview.overview({"title": "予約", "purpose": "図書の予約"},
                                items, {"REQ": "要件", "SPEC": "仕様", "SCR": "画面"})
        texts = {t.text: t for t in ElementTree.fromstring(svg).findall(".//{*}text")}
        self.assertNotIn("検索要件", texts)
        self.assertEqual(texts["直接要件"].get("y"), texts["選択画面"].get("y"))
        self.assertGreater(int(texts["検索仕様"].get("y")), int(texts["選択画面"].get("y")))
        self.assertIn("実現", texts)
        self.assertIn('d="M403 205 h94', svg)

    def test_overview_escapes_labels_and_respects_scope(self):
        self.load_sample()
        self.run_cli("init", "--title", "図書</script><script>危険</script> &")
        project = Project(self.root)
        project.configure()
        project.load()
        files = build_lib.render(project, "rev", [], scope={"REQ-BOOK-001"})
        md = files["specs/spec.md"]
        self.assertEqual(md.count("![プロジェクト概要図]"), 1)
        self.assertNotIn("data:image/png", md)
        self.assertNotIn("data:image/png", files["specs/spec.html"])
        encoded = re.search(r"data:image/svg\+xml;base64,([^)]+)", md).group(1)
        svg = base64.b64decode(encoded).decode()
        self.assertIn("図書&lt;/script&gt;", svg)
        self.assertNotIn("<script>", svg)
        self.assertNotIn("図書選択", svg)
        self.assertIn("図書の予約", svg)
        self.assertEqual(files["specs/spec.html"].count("</script>"), 1)
        self.assertIn(svg, self.run_routes(files["specs/spec.html"], [""])[""]["main"])

    def test_png_pixel_layout_and_chunk_order(self):
        chunk = png_chunk

        def header(width=2, height=2, depth=8, color=2, interlace=0):
            return chunk(b"IHDR", struct.pack(">IIBBBBB", width, height, depth, color,
                                              0, 0, interlace))

        def png(*chunks):
            return images.PNG_SIGNATURE + b"".join(chunks) + chunk(b"IEND")

        raw = b"\x00" + bytes(6) + b"\x04" + bytes(6)
        compressed = zlib.compress(raw)
        first, second = chunk(b"IDAT", compressed[:3]), chunk(b"IDAT", compressed[3:])
        self.assertTrue(images.valid_png(png(header(), first, second)))
        for pixels in (b"", raw[:-1], raw + b"\0", raw[:7] + b"\x05" + raw[8:]):
            with self.subTest(pixels=pixels):
                self.assertFalse(images.valid_png(png(header(), chunk(b"IDAT", zlib.compress(pixels)))))
        for color, depth in ((0, 3), (2, 4), (3, 16), (4, 2), (6, 1)):
            with self.subTest(color=color, depth=depth):
                self.assertFalse(images.valid_png(png(
                    header(1, 1, depth, color), chunk(b"PLTE", bytes(3)) if color == 3 else b"",
                    chunk(b"IDAT", zlib.compress(bytes(1 + (images.CHANNELS[color] * depth + 7) // 8))))))

        palette = chunk(b"PLTE", bytes(6))
        indexed = header(9, 1, 1, 3)
        packed = chunk(b"IDAT", zlib.compress(bytes(3)))
        self.assertTrue(images.valid_png(png(indexed, palette, packed)))
        display = (chunk(b"gAMA", struct.pack(">I", 45455)), chunk(b"sRGB", b"\0"),
                   chunk(b"pHYs", struct.pack(">IIB", 3780, 3780, 1)))
        transparency = chunk(b"tRNS", b"\0\xff")
        self.assertTrue(images.valid_png(png(indexed, *display, palette, transparency, packed)))
        for chunks in ((indexed, packed), (indexed, palette, palette, packed),
                       (indexed, transparency, palette, packed),
                       (indexed, palette, chunk(b"tRNS", bytes(3)), packed),
                       (indexed, palette, packed, transparency),
                       (header(), chunk(b"pHYs", b"private"), first, second),
                       (header(), first, palette, second), (header(), header(), first, second),
                       (header(), first, chunk(b"tEXt", b"k\0v"), second),
                       (header(), chunk(b"IDAT"), chunk(b"tEXt", b"k\0v"), first, second),
                       (first, header(), second), (header(),), (header(), first)):
            with self.subTest(chunks=chunks):
                self.assertFalse(images.valid_png(png(*chunks)))

        # 3×3のAdam7は空のパスを除いて幅1, 1, 2, 1, 1, 3の6行。
        adam = header(3, 3, 8, 0, 1)
        rows = b"".join(bytes(1 + width) for width in (1, 1, 2, 1, 1, 3))
        self.assertTrue(images.valid_png(png(adam, chunk(b"IDAT", zlib.compress(rows)))))
        for pixels in (rows[:9] + b"\x05" + rows[10:], bytes(12)):
            self.assertFalse(images.valid_png(png(adam, chunk(b"IDAT", zlib.compress(pixels)))))

    def test_png_metadata_blocks_generation_and_requests_clean_image(self):
        self.load_sample()
        path = self.sources / "assets/screens/selection.png"
        original = ONE_PIXEL_PNG
        path.write_bytes(original)
        item_path = self.sources / "items/SCR-BOOK-001.yaml"
        self.write(item_path, {**self.read(item_path), "screen_image": "screens/selection.png"})
        self.run_cli("build")
        output = self.specs / "spec.html"
        before = output.read_bytes()
        for kind, payload in (
            (b"eXIf", b"II*\0\x08\0\0\0\0\0\0\0\0\0"),
            (b"tEXt", b"Author\0private"),
            (b"zTXt", b"Author\0\0" + zlib.compress(b"private")),
            (b"iTXt", b"Author\0\0\0\0\0private"),
            (b"tIME", struct.pack(">HBBBBB", 2026, 1, 1, 0, 0, 0)),
            (b"vpAg", b"private"),
        ):
            with self.subTest(kind=kind):
                offset = 33 if kind == b"eXIf" else len(original) - 12
                data = original[:offset] + png_chunk(kind, payload) + original[offset:]
                self.assertFalse(images.valid_png(data))
                path.write_bytes(data)
                errors = str(self.run_cli("build", expected=1)["errors"])
                self.assertIn(kind.decode(), errors)
                self.assertIn("除去したPNGを再登録", errors)
                self.assertEqual(output.read_bytes(), before)
        path.write_bytes(original)
        self.run_cli("build")

    def test_svg_namespaced_attributes(self):
        def svg(attribute):
            return (f'<svg xmlns="http://www.w3.org/2000/svg" xmlns:xlink="http://www.w3.org/1999/xlink" '
                    f'viewBox="0 0 1 1"><text id="t" {attribute}>a b</text><use xlink:href="#t"/></svg>').encode()

        for value in ("preserve", "default"):
            self.assertIsNone(images.svg_error(svg(f'xml:space="{value}"')))
        for attribute in ('xml:space="Preserve"', 'xml:space="other"', 'xml:lang="ja"', 'xml:base="."',
                          'xlink:title="title"'):
            with self.subTest(attribute=attribute):
                self.assertIn(attribute.split("=")[0], images.svg_error(svg(attribute)))
        self.assertIn("外部参照", images.svg_error(svg("").replace(b'#t', b'https://example.org/#t')))

    def test_svg_safety_validation(self):
        safe = (b'<svg xmlns="http://www.w3.org/2000/svg" viewBox="0 0 100 50">'
                b'<defs><linearGradient id="g"><stop offset="0" stop-color="#fff"/></linearGradient></defs>'
                b'<rect width="100" height="50" fill="url(#g)"/><use href="#g"/>'
                b'<text x="4" y="20">ok</text></svg>')
        self.assertTrue(images.valid_svg(safe))
        for data in (
            b'<svg viewBox="0 0 1 1"><script>alert(1)</script></svg>',
            b'<svg viewBox="0 0 1 1" onload="alert(1)"><rect width="1" height="1"/></svg>',
            b'<svg viewBox="0 0 1 1"><rect width="1" height="1" onclick="x()"/></svg>',
            b'<svg viewBox="0 0 1 1"><image href="https://example.org/a.png"/></svg>',
            b'<svg viewBox="0 0 1 1"><use href="https://example.org/a.svg#x"/></svg>',
            b'<svg viewBox="0 0 1 1"><a href="https://example.org"><text>x</text></a></svg>',
            b'<svg viewBox="0 0 1 1"><foreignObject><body xmlns="http://www.w3.org/1999/xhtml">x</body></foreignObject></svg>',
            b'<!DOCTYPE svg [<!ENTITY x "y">]><svg viewBox="0 0 1 1"><text>&x;</text></svg>',
            b'<svg viewBox="0 0 1 1"><!-- comment --><rect width="1" height="1"/></svg>',
            b'<?xml-stylesheet href="x.css"?><svg viewBox="0 0 1 1"/>',
            b'<svg viewBox="0 0 1 1"><style>@import "x.css";</style></svg>',
            b'<svg viewBox="0 0 1 1"><rect width="1" height="1" fill="url(https://example.org/x)"/></svg>',
            b'<svg viewBox="0 0 1 1"><animate attributeName="href" values="javascript:x"/></svg>',
            b'<svg><rect width="1" height="1"/></svg>',
            b'<svg viewBox="0 0 9000 1"/>',
            b'<html></html>',
            b'not svg',
            b'<svg viewBox="0 0 1 1"><rect width="1" height="1"/></svg>',
            b'<svg xmlns="http://www.w3.org/1999/xlink" viewBox="0 0 1 1"/>',
            b'<svg xmlns="http://www.w3.org/2000/svg" viewBox="0 0 1 1"><rect xmlns="" width="1" height="1"/></svg>',
            b'<svg xmlns="http://www.w3.org/2000/svg" viewBox="0 0 1 1"><style>@\\69mport "https://example.org/x.css";</style></svg>',
            b'<svg xmlns="http://www.w3.org/2000/svg" viewBox="0 0 1 1"><style>rect{fill:\\75rl(https://example.org/x)}</style></svg>',
            b'<svg xmlns="http://www.w3.org/2000/svg" viewBox="0 0 1 1"><style>rect{background-image:image-set("https://example.org/x.png" 1x)}</style></svg>',
            b'<svg xmlns="http://www.w3.org/2000/svg" viewBox="0 0 1 1"><rect width="1" height="1" style="background-image:image-set(https://example.org/x.png 1x)"/></svg>',
        ):
            with self.subTest(data=data[:40]):
                self.assertFalse(images.valid_svg(data))
        # CLIでも検証エラーになり、生成物へ入らない。
        self.load_sample()
        path = self.sources / "assets/screens/selection.svg"
        path.write_bytes(b'<svg xmlns="http://www.w3.org/2000/svg" viewBox="0 0 1 1"><script>alert(1)</script></svg>')
        errors = str(self.run_cli("build", expected=1)["errors"])
        self.assertIn("script", errors)

    def test_screen_image_required_unless_reason(self):
        self.load_sample()
        path = self.sources / "items/SCR-BOOK-002.yaml"
        item = self.read(path)
        neither = {k: v for k, v in item.items() if k != "screen_image"}
        self.write(path, neither)
        errors = str(self.run_cli("validate", expected=1)["errors"])
        self.assertIn("screen_image_reason", errors)
        self.write(path, {**item, "screen_image_reason": "理由がある。"})
        errors = str(self.run_cli("validate", expected=1)["errors"])
        self.assertIn("どちらか一方", errors)
        self.write(path, {**neither, "screen_image_reason": "受付番号だけを表示する単純な画面のため。"})
        self.run_cli("build")
        page = (self.specs / "markdown/items/SCR-BOOK-002.md").read_text()
        self.assertIn("画面イメージを省略する理由", page)
        self.assertIn("受付番号だけを表示する単純な画面のため。", page)
        html = (self.specs / "spec.html").read_text()
        self.assertIn("受付番号だけを表示する単純な画面のため。", html)

    def test_invalid_image_stops_generation(self):
        self.load_sample()
        path = self.sources / "items/SCR-BOOK-001.yaml"
        item = self.read(path)
        for image in ("missing.png", "../selection.png", "screens/../selection.png",
                      "/tmp/test.png", r"C:\test.png", "https://example.org/a.png",
                      "screens/missing.svg", "screens/test.html", "screens/test.png\n"):
            with self.subTest(image=image):
                self.write(path, {**item, "screen_image": image})
                errors = self.run_cli("build", expected=1)["errors"]
                self.assertIn("screen_image", str(errors))
        self.write(path, {**item, "screen_image": "screens/selection.png"})
        png = self.sources / "assets/screens/selection.png"
        original = ONE_PIXEL_PNG
        png.write_bytes(original)
        for data in (b"<svg><script/></svg>", original[:37], original + b"<script>"):
            png.write_bytes(data)
            self.assertIn("PNG", str(self.run_cli("validate", expected=1)["errors"]))
        outside = self.root / "other.png"
        outside.write_bytes(original)
        png.unlink()
        png.symlink_to(outside)
        self.assertIn("シンボリックリンク", str(self.run_cli("validate", expected=1)["errors"]))
        png.unlink()
        (png.parent / "selection.svg").unlink()
        (png.parent / "confirmation.svg").unlink()
        png.parent.rmdir()
        png.parent.symlink_to(self.root, target_is_directory=True)
        self.assertIn("シンボリックリンク", str(self.run_cli("validate", expected=1)["errors"]))

    def test_downstream_image_replacement_requires_new_impact_decision(self):
        self.load_sample()
        base = self.run_cli("build")["project_revision"]
        spec = self.sources / "items/SPEC-BOOK-001.yaml"
        self.write(spec, {**self.read(spec), "title": "予約受付の変更"})
        self.write(self.change, {
            "id": "count", "kind": "change", "proposal": "予約受付を変更する。",
            "base_revision": base, "targets": {"add": [], "update": [spec.stem], "delete": []},
            "references": [], "records": [{"type": "interview", "agreed": ["予約を受け付ける。"], "unresolved": []}],
        })
        screen = "SCR-BOOK-001"
        unit = self.run_cli("status")
        self.defer_impacts(unit)
        self.assertEqual(self.run_cli("status")["phase"], "レビュー")
        svg_path = self.sources / "assets/screens/selection.svg"
        svg_path.write_bytes(svg_path.read_bytes().replace("星を読む".encode(), "月を読む".encode()))
        changed = self.run_cli("status")
        self.assertEqual(changed["revision"], unit["revision"])
        self.assertNotEqual(changed["impact_basis"][screen], unit["impact_basis"][screen])
        self.assertEqual(changed["phase"], "作成")
        self.assertEqual(len(changed["stop_reasons"]), 1)
        self.assertIn(f"{screen} の影響判断は要再確認", changed["stop_reasons"][0])
        self.assertEqual(self.run_cli("next")["stop_reasons"], changed["stop_reasons"])
        self.append({**changed["impact_decisions"][screen], "basis": changed["impact_basis"][screen]})
        self.assertEqual(self.run_cli("status")["phase"], "レビュー")

    def test_image_replacement_invalidates_presentation_and_approval(self):
        self.load_sample()
        base = self.run_cli("build")["project_revision"]
        item = "SCR-BOOK-001"
        self.write(self.change, {
            "id": "count", "kind": "change", "proposal": "図書の選択画面を変更する。",
            "base_revision": base, "targets": {"add": [], "update": [item], "delete": []},
            "references": [], "records": [{"type": "interview", "agreed": ["図書を選ぶ。"], "unresolved": []}],
        })
        png = self.sources / "assets/screens/selection.svg"
        original = png.read_bytes()
        # SVGの内容だけを変更する。画像のパスとYAMLは同じ。
        replacement = original.replace("星を読む".encode(), "月を読む".encode())
        png.write_bytes(replacement)
        unit = self.run_cli("status")
        self.defer_impacts(unit)
        self.append(self.review(unit["revision"], unit["impact_basis"]))
        self.run_cli("build")
        asset = self.specs / "markdown/_project/assets" / images.asset_name(replacement)
        asset.write_bytes(original)
        self.run_cli("request", "count", "--reuse", expected=2)
        self.run_cli("build")
        request = self.run_cli("request", "count", "--reuse")
        record = request["record"]
        entry = next(row for row in request["delta"]["changes"] if row["id"] == item)
        self.assertEqual(entry["before"], entry["after"])
        self.assertEqual(entry["image_change"], {"before": sha256(original).hexdigest(),
                                                 "after": sha256(replacement).hexdigest()})
        for ref in record["detail"]:
            content = (self.root / ref["path"]).read_text()
            self.assertIn("data:image/svg+xml;base64," + base64.b64encode(replacement).decode(), content)
            self.assertIn("画面イメージ", content)
            self.assertIn("基準リビジョン　あり", content if ref["path"].endswith(".md")
                          else self.run_routes(content, ["_digest"])["_digest"]["main"])
            self.assert_no_internal_details(content, record["request_id"])
        png.write_bytes(original)
        self.approve(record, expected=1)
        self.assertNotEqual(self.run_cli("status")["revision"], record["revision"])
        png.write_bytes(replacement)
        self.approve(record)
        png.write_bytes(original)
        self.assertFalse(self.run_cli("status").get("can_implement"))
        self.run_cli("build")
        self.assertFalse(asset.exists())
        self.assertIn("承認後に変更", (self.specs / f"markdown/items/{item}.md").read_text())

    def test_project_purpose_and_notice(self):
        notice = ("YAML正本から機械生成した仕様書です。"
                  "確認と承認はこの生成物で行い、編集はYAML正本で行います。")
        self.run_cli("init")
        self.assertNotIn("purpose", self.read(self.specs / "tora.yaml"))
        for purpose, markdown, html in (
            (None, "（未設定）", "（未設定）"),
            ("A*B*C を計算する。", r"A\*B\*C を計算する。", "A*B*C を計算する。"),
            (r"C:\data の `a\b*c` と A*B を比較する。",
             r"C:\\data の `a\b*c` と A\*B を比較する。",
             r"C:\data の `a\b*c` と A*B を比較する。"),
            ('  入力|確認\n</script> & "文字"  ',
             '入力｜確認<br>\\</script\\> & "文字"',
             '入力|確認\n&lt;/script&gt; &amp; &quot;文字&quot;'),
        ):
            with self.subTest(purpose=purpose):
                if purpose is not None:
                    self.run_cli("init", "--purpose", purpose)
                self.run_cli("validate")
                self.run_cli("build")
                index = (self.specs / "spec.md").read_text()
                overview = (self.specs / "markdown/_project/project.md").read_text()
                self.assertIn(f"目的: {markdown}\n", index)
                self.assertIn(f"| 目的 | {markdown} |", overview)
                pages = self.run_routes((self.specs / "spec.html").read_text(), ["", "_project"])
                home = pages[""]["main"]
                project = pages["_project"]["main"]
                self.assertIn(f'<h3>目的</h3><p class="body">{html}</p>', home)
                self.assertIn(f"<dt>目的</dt><dd>{html}</dd>", project)
                for page in (index, overview):
                    self.assertEqual(page.count(notice.replace("。確認", "。\n確認")), 1)
                for page in (home, project):
                    self.assertIn(f'<h3>注意書き</h3><p class="body">{notice}</p>', page)

    def test_project_overview_fields_and_id_rules(self):
        self.run_cli("init")
        config = self.specs / "tora.yaml"
        fields = {"background": "経緯", "purpose": "予約", "audience": "public",
                  "goal": "確認", "out_of_scope": "配送"}
        labels = ("背景", "目的", "対象利用者", "ゴール", "やらないこと")
        for values in (dict.fromkeys(fields, "　"), fields, {"goal": "確認"}):
            with self.subTest(values=values):
                self.write(config, {**self.read(config), **dict.fromkeys(fields, ""), **values})
                self.run_cli("build")
                md = (self.specs / "markdown/_project/project.md").read_text()
                html = (self.specs / "spec.html").read_text()
                pages = self.run_routes(html, ["_project", {"hash": "_project/id_rules", "query": "ID形式"}])
                project = pages["_project"]["main"]
                expected = []
                for key, label in zip(fields, labels):
                    value = values.get(key, "").strip()
                    if not value and key != "purpose":
                        self.assertNotIn(f"| {label} |", md)
                        self.assertNotIn(f"<dt>{label}</dt>", project)
                        continue
                    expected.append((label, value or "（未設定）"))
                self.assertEqual(re.findall(r"^\| (.*?) \| (.*?) \|$", md, re.M)[2:2 + len(expected)], expected)
                self.assertEqual(re.findall(r"<dt>(.*?)</dt><dd>(.*?)</dd>", project)[1:1 + len(expected)], expected)
                self.assertIn("利用者範囲: 公開（public）", project)
                table = md.split("<summary>ID形式</summary>")[1].split("</details>")[0]
                self.assertIn("| REQ | 要件 |", table)
                table = project.split("<details><summary>ID形式</summary>")[1].split("</details>")[0]
                self.assertIn('data-label="コード">REQ</td>', table)
                hit = pages["_project/id_rules"]
                self.assertIn('href="#_project/id_rules"', hit["menu"])
                self.assertIn('data-section="id_rules"', hit["main"])

    def test_project_search(self):
        self.run_cli("init", "--background", "<b>棚卸し&確認</b>", "--goal", "棚卸しを完了")
        self.run_cli("build")
        html = (self.specs / "spec.html").read_text()
        for query in ("R", "要", "要件", "RE", "REQ", "req", "ID形式", "id規則", "ドメイン"):
            with self.subTest(query=query):
                menu = self.run_routes(html, [{"hash": "_project", "query": query}])["_project"]["menu"]
                self.assertEqual('href="#_project/id_rules"' in menu,
                                 query in ("REQ", "req", "ID形式", "id規則", "ドメイン"))

        hit = '<a class="search-hit" href="#_project" data-id="_project">'
        menu = self.run_routes(html, [{"hash": "_project", "query": "棚卸し"}])["_project"]["menu"]
        self.assertEqual(menu.count(hit), 2)
        self.assertIn(hit + '<span class="hit-section">背景</span>'
                      '<span class="hit-excerpt">&lt;b&gt;<mark>棚卸し</mark>&amp;確認&lt;/b&gt;</span></a>', menu)
        self.assertIn(hit + '<span class="hit-section">ゴール</span>'
                      '<span class="hit-excerpt"><mark>棚卸し</mark>を完了</span></a>', menu)
        menu = self.run_routes(html, [{"hash": "_project", "query": "背景"}])["_project"]["menu"]
        self.assertIn(hit + '<span class="hit-section"><mark>背景</mark></span>', menu)
        menu = self.run_routes(html, [{"hash": "_project", "query": "目的"}])["_project"]["menu"]
        self.assertNotIn(hit, menu)

    def test_project_review_policy_labels(self):
        for policy, label in (("personal", "個人"), ("limited", "限定"), ("public", "公開")):
            with self.subTest(policy=policy):
                self.run_cli("init", "--review-policy", policy)
                self.run_cli("build")
                overview = (self.specs / "markdown/_project/project.md").read_text()
                self.assertIn(f"利用者範囲: {label}（{policy}）", overview)
                self.assertNotIn("読み手:", overview)

    def test_confirmation_only_in_html_index_and_list(self):
        self.sample()
        self.append({"type": "confirmation", "topic": "表示位置", "owner": "担当者", "evidence": "画面確認"})
        self.run_cli("build")
        pages = self.run_routes((self.specs / "spec.html").read_text(), ["", "_open-questions", "_digest"])
        self.assertIn("決まっていないこと（0件）　確認待ちの論点（1件・レビュー以前）", pages[""]["menu"])
        listing = pages["_open-questions"]["main"]
        self.assertIn("決まっていないこと（0件）", listing)
        self.assertIn("表示位置", listing.split("確認待ちの論点　1件")[1])
        digest = pages["_digest"]["main"]
        self.assertIn("<h3>確認待ちの論点（1件）</h3>", digest)
        action = digest.split("<strong>次にすること</strong>")[1].split("</aside>")[0]
        self.assertIn("変更「count」の確認・判断を先に済ませてください。その後、仕様を作成", action)
        self.assertNotIn("承認するか判断", action)
        self.assertIn("確認待ちの論点の一覧", action)
        markdown = (self.specs / "markdown/_project/digest.md").read_text().split("## 確認の要点")[0]
        self.assertIn("変更「count」の確認・判断を先に済ませてください。その後、仕様を作成", markdown)
        self.assertNotIn("承認するか判断", markdown)
        self.assertIn("確認待ちの論点1件に回答してください。", markdown)
        lead = digest.split('<p class="summary-lead">', 1)[1].split("</p>", 1)[0]
        self.assertEqual(lead.count("確認待ちの論点　1件（レビュー以前の論点）"), 1)
        self.assertNotIn("確認待ち 1件（レビュー以前）", lead)

    def assert_markdown_confirmation_summary(self, path, count, summary):
        content = (self.specs / path).read_text()
        self.assertIn(summary.split("　項目の確認待ち　")[1], content)
        if path == "spec.md":
            self.assertIn(f"確認待ちの論点（{count}件・レビュー以前）", content)
        elif path.endswith("digest.md"):
            self.assertIn(f"| 確認待ちの論点（レビュー以前のもの） | {count}件 |", content)
        if count and path != "spec.md":
            self.assertIn(f"## 確認待ちの論点（{count}件）", content)

    def test_confirmation_summary_by_blocking_phase(self):
        self.sample()
        original = self.read(self.req)
        change = self.read(self.change)
        record = {"type": "confirmation", "topic": "表示位置", "owner": "担当者", "evidence": "画面確認"}
        for phase in ("レビュー", "承認", "検証"):
            for count in (0, 6):
                with self.subTest(phase=phase, count=count):
                    self.write(self.change, {**change, "records": change["records"] + [record] * bool(count)})
                    pending = [{"what": f"確認{i}", "owner": "依頼者", "evidence": "回答", "blocks": phase}
                               for i in range(count)]
                    self.write(self.req, {**original, "pending_confirmations": pending})
                    result = self.run_cli("build")
                    self.assertEqual(sum("item_id" in w for w in result["warnings"]), count)
                    early = int(bool(count)) + (count if phase == "レビュー" else 0)
                    late = count if phase != "レビュー" else 0
                    summary = (f"確認待ち　{early}件（レビュー以前の論点）　"
                               f"項目の確認待ち　レビュー以前{count - late}件・承認以降{late}件（登録数）")
                    html = (self.specs / "spec.html").read_text()
                    routes = ["", "_digest"]
                    paths = ["spec.md", "markdown/_project/digest.md"]
                    if early:
                        routes.append("_open-questions")
                        paths.append("markdown/_project/open-questions.md")
                    pages = self.run_routes(html, routes)
                    for path in paths:
                        self.assert_markdown_confirmation_summary(path, early, summary)
                    for page in pages.values():
                        self.assertIn(summary.replace("確認待ち　", "確認待ちの論点　", 1), page["main"])

    def test_markdown_index_links_only_review_or_earlier_confirmations(self):
        self.sample()
        self.append({"type": "confirmation", "topic": "表示位置", "owner": "担当者", "evidence": "画面確認"})
        pending = {"what": "承認条件", "owner": "依頼者", "evidence": "回答", "blocks": "承認"}
        self.write(self.req, {**self.read(self.req), "pending_confirmations": [pending]})
        self.run_cli("build")

        index = (self.specs / "spec.md").read_text()
        self.assertIn("項目の確認待ち　レビュー以前0件・承認以降1件（登録数）", index)
        path = "markdown/_project/open-questions.md"
        label = "決まっていないこと（0件）・確認待ちの論点（1件・レビュー以前）"
        self.assertIn(f"[{label}の一覧]({path})", index)
        self.assertEqual(index.count(path), 1)
        listing = (self.specs / path).read_text()
        self.assertIn("表示位置", listing)
        self.assertNotIn("承認条件", listing)

    def test_digest_next_actions_for_item_confirmations_without_changes(self):
        self.sample()
        self.change.unlink()
        original = self.read(self.req)
        for phase, counts in (("レビュー", "レビュー以前1件・承認以降0件"),
                              ("承認", "レビュー以前0件・承認以降1件")):
            with self.subTest(phase=phase):
                pending = {"what": "表示位置", "owner": "依頼者", "evidence": "回答", "blocks": phase}
                self.write(self.req, {**original, "pending_confirmations": [pending]})
                self.run_cli("build")
                digest = (self.specs / "markdown/_project/digest.md").read_text()
                actions, summary = digest.split("## 確認の要点", 1)
                self.assertNotIn("現在、確認や回答が必要な事項はありません。", actions)
                self.assertIn(f"項目の確認待ち（{counts}）", actions)
                self.assertIn(f"](../items/{REQ}.md)の「確認待ち」欄", actions)
                self.assertIn("| 確認待ちの論点（レビュー以前のもの） | 0件 |", summary)
                self.assertIn(f"項目の確認待ち　{counts}（登録数）", summary)

                page = self.run_routes((self.specs / "spec.html").read_text(), ["_digest"])["_digest"]["main"]
                action = page.split("<strong>次にすること</strong>")[1].split("</aside>")[0]
                self.assertNotIn("ありません", action)
                self.assertIn(f"項目の確認待ち（{counts}）は、", action)
                self.assertIn(f'<a href="#{REQ}">', action)
                self.assertIn("</a>の「確認待ち」欄で確認してください。", action)
                self.assertIn(f"項目の確認待ち　{counts}（登録数）", page)

    def test_confirmation_summary_without_changes(self):
        self.sample()
        self.change.unlink()
        pending = [{"what": f"確認{i}", "owner": "依頼者", "evidence": "回答", "blocks": "レビュー"}
                   for i in range(6)]
        self.write(self.req, {**self.read(self.req), "pending_confirmations": pending})
        result = self.run_cli("validate")
        self.assertEqual(result["error_count"], 0)
        self.assertEqual(result["changes"], [])
        self.assertEqual([w.get("item_id") for w in result["warnings"]], [REQ] * 6)

        self.run_cli("build")
        summary = "確認待ち　0件（レビュー以前の論点）　項目の確認待ち　レビュー以前6件・承認以降0件（登録数）"
        for path in ("spec.md", "markdown/_project/digest.md"):
            self.assert_markdown_confirmation_summary(path, 0, summary)
        pages = self.run_routes((self.specs / "spec.html").read_text(), ["", "_digest"])
        for page in pages.values():
            self.assertIn(summary.replace("確認待ち　", "確認待ちの論点　", 1), page["main"])

    def test_confirmation_summary_only_later_items(self):
        self.sample()
        pending = {"what": "表示位置", "owner": "依頼者", "evidence": "回答", "blocks": "承認"}
        self.write(self.req, {**self.read(self.req), "pending_confirmations": [pending]})
        self.run_cli("build")
        summary = "確認待ち　0件（レビュー以前の論点）　項目の確認待ち　レビュー以前0件・承認以降1件（登録数）"
        self.assert_markdown_confirmation_summary("spec.md", 0, summary)
        pages = self.run_routes((self.specs / "spec.html").read_text(), ["", "_digest"])
        for page in pages.values():
            self.assertIn(summary.replace("確認待ち　", "確認待ちの論点　", 1), page["main"])

    def test_confirmation_rows_match_markdown_and_html_counts_and_links(self):
        self.sample()
        change = self.read(self.change)
        change["targets"]["add"].remove(TEST)
        self.write(self.change, change)
        common, downstream = "文字の数え方", "期待値の確認"
        pending = {"what": common, "owner": "依頼者", "evidence": "回答", "blocks": "レビュー"}
        self.write(self.req, {**self.read(self.req), "pending_confirmations": [pending]})
        test = self.req.with_name(f"{TEST}.yaml")
        self.write(test, {**self.read(test), "pending_confirmations": [
            pending, {**pending, "what": downstream}, {**pending, "what": "検証方法", "blocks": "検証"},
        ]})
        self.defer_impacts(self.run_cli("status"))
        self.run_cli("build")

        pages = self.run_routes((self.specs / "spec.html").read_text(), ["", "_open-questions", "_digest"])
        self.assertIn("確認待ちの論点（2件・レビュー以前）", pages[""]["menu"])
        self.assertIn("確認待ちの論点（2件・レビュー以前）", (self.specs / "spec.md").read_text())
        for name in ("open-questions", "digest"):
            markdown = (self.specs / "markdown/_project" / f"{name}.md").read_text()
            html = pages[f"_{name}"]["main"]
            summary = "確認待ち　2件（レビュー以前の論点）　項目の確認待ち　レビュー以前3件・承認以降1件（登録数）"
            self.assert_markdown_confirmation_summary(f"markdown/_project/{name}.md", 2, summary)
            self.assertIn(summary.replace("確認待ち　", "確認待ちの論点　", 1), html)
            if name == "digest":
                actions = markdown.split("## 確認の要点", 1)[0]
                self.assertIn("確認待ちの論点2件に回答してください。", actions)
                self.assertIn("項目の確認待ち（レビュー以前3件・承認以降1件）", actions)
                for item_id in (REQ, TEST):
                    self.assertEqual(actions.count(f"](../items/{item_id}.md)"), 1)
            markdown = markdown.split("## 確認待ち", 1)[1].split("\n## ", 1)[0]
            html = html.split("<h3>確認待ち", 1)[1].split("</section>", 1)[0]
            for content in (markdown, html):
                self.assertNotIn("検証方法", content)
                for topic in (common, downstream):
                    self.assertEqual(content.count(topic), 1)
            for topic, link in ((common, "../changes/change-count.md"), (downstream, f"../items/{TEST}.md")):
                self.assertIn(link, next(line for line in markdown.splitlines() if topic in line))
            for topic, link in ((common, "#_changes/count"), (downstream, f"#{TEST}")):
                self.assertIn(link, html.split(topic)[0].rsplit("<tr>", 1)[-1])

    def test_markdown_groups_identical_confirmations_by_text(self):
        self.sample()
        topic = "数量の単位は個数だけでよいか"
        record = {"type": "confirmation", "topic": topic, "owner": "担当者", "evidence": "回答"}
        self.append(record)
        self.write(self.change.with_name("other.yaml"), {
            "id": "other", "kind": "change", "proposal": "在庫を確認する。", "base_revision": "empty",
            "targets": {"add": [], "update": [], "delete": []}, "references": [],
            "records": [record],
        })
        self.run_cli("build")
        for name in ("digest", "open-questions"):
            text = (self.specs / "markdown/_project" / f"{name}.md").read_text()
            self.assertIn("## 確認待ちの論点（2件）", text)
            self.assertEqual(text.count(topic), 1)
            row = next(line for line in text.splitlines() if topic in line)
            for change in ("count", "other"):
                self.assertIn(f"[{change}](../changes/change-{change}.md)", row)
        digest = (self.specs / "markdown/_project/digest.md").read_text()
        self.assertIn("| 確認待ちの論点（レビュー以前のもの） | 2件 |", digest)
        self.assertIn("確認待ちの論点2件に回答してください。", digest)
        index = (self.specs / "spec.md").read_text()
        title = "決まっていないこと（0件）・確認待ちの論点（2件・レビュー以前）"
        self.assertIn(f"[{title}の一覧](markdown/_project/open-questions.md)", index)
        listing = (self.specs / "markdown/_project/open-questions.md").read_text()
        self.assertIn(f"# {title}\n\n[仕様目次](../../spec.md) ＞ {title}\n", listing)

    def test_digest_rows_by_scope_and_intake(self):
        for name in ("sample", "sample-intake"):
            with self.subTest(sample=name):
                source = ROOT / "examples" / name
                root = self.root / name
                specs = root / "specs"
                copy_sample(source / "specs", specs)
                intake = name == "sample-intake"
                if intake:
                    shutil.copytree(source / "docs", root / "docs")
                    mapping = specs / "intake/count.source-map.yaml"
                    self.write(mapping, {**self.read(mapping), "judgments": [
                        {"kind": "unresolved", "topic": "論点", "reason": "確認する", "questions": ["質問"]},
                    ]})
                req = specs / "yaml/items" / f"{REQ}.yaml"
                self.write(req, {**self.read(req), "open_questions": ["質問", "別の質問"]})
                path = specs / "changes/count.yaml"
                change = self.read(path)
                decision = {"type": "decision", "topic": "決定", "actor": "担当者", "outcome": "resolved"}
                change["records"].extend([
                    {"type": "question", "topic": "論点"},
                    {"type": "confirmation", "topic": "確認", "owner": "担当者", "evidence": "回答"},
                    {**decision, "reason": "旧判断"},
                    {**decision, "outcome": "delegated", "reason": "最新の判断"},
                    {**decision, "topic": "保留", "reason": "初回の判断"},
                    {**decision, "topic": "保留", "outcome": "deferred", "reason": "後で決める"},
                ])
                self.write(path, change)
                project = Project(root)
                project.configure()
                project.load()
                load_changes(project)
                units = workflow(project, building=True)["changes"]
                self.assertEqual(project.errors, [])
                full = build_lib.render(project, "rev", units)
                _, approval_files = approval.presentation_files(project, change, units[0]["revision"])
                for single, markdown, html in (
                        (False, full["specs/markdown/_project/digest.md"], full["specs/spec.html"]),
                        (True, approval_files["spec.md"], approval_files["spec.html"])):
                    with self.subTest(single=single):
                        payload, _ = json.JSONDecoder().raw_decode(html.split("const DATA = ", 1)[1])
                        digest = payload["digest"]
                        questions = [(REQ, "別の質問")]
                        if single or not intake:
                            questions.insert(0, (REQ, "質問"))
                        if not single:
                            questions.append(("count", "論点"))
                        self.assertEqual([(r["id"], r["text"]) for r in digest["questions"]], questions)
                        self.assertEqual([(r["id"], r["text"]) for r in digest["confirmations"]],
                                         [("count", "確認")])
                        for title, expected in (("決まっていないこと", [text for _, text in questions]),
                                                ("確認待ちの論点", ["確認"])):
                            title += f"（{len(expected)}件）"
                            section = markdown.split(f"## {title}\n", 1)[1].split("\n## ", 1)[0]
                            actual = [line.removesuffix(" |").split(" | ")[1]
                                      for line in section.splitlines() if line.startswith("| [")]
                            self.assertEqual(actual, expected)
                        if single:
                            self.assertNotIn("confirmation_summary", digest)
                            self.assertNotIn("decisions", digest)
                            self.assertNotIn("<summary>決まったこと", markdown)
                            self.assertNotIn("## 確認の要点", markdown)
                            self.assertNotIn("項目の確認待ち　", markdown)
                            self.assertEqual(markdown.count("## 確認待ちの論点（1件）"), 1)
                            self.assertEqual(markdown.count(" | 確認 |"), 1)
                        else:
                            decisions = digest["decisions"]
                            agreed = [r["text"] for r in decisions["agreed"]]
                            self.assertEqual(agreed, ["文字数表示の原典は既存の文書とする。"] if intake else [
                                "Unicodeコードポイントを数える。", "空文字も送信できるようにする。"])
                            self.assertEqual([(r["text"], r["note"]) for r in decisions["delegated"]],
                                             [("決定", "最新の判断")])
                            self.assertIn(f"<summary>決まったこと（{len(agreed)}件）</summary>", markdown)
                            self.assertIn("<summary>おまかせで決めたこと（1件）</summary>", markdown)
                            self.assertIn("最新の判断", markdown)
                            self.assertNotIn("旧判断", markdown)

    def test_digest_escapes_same_inputs_in_markdown_and_html(self):
        cases = [
            ("""<タグ> & "引用" '値'""", r"""\<タグ\> & "引用" '値'""",
             "&lt;タグ&gt; &amp; &quot;引用&quot; &#39;値&#39;"),
            ("[手順](guide.md)", r"\[手順\](guide.md)", "[手順](guide.md)"),
            ("`[例](#x) <a> | &`", "`[例](#x) <a> ｜ &`", "`[例](#x) &lt;a&gt; | &amp;`"),
            ("A|B", "A｜B", "A|B"),
        ]
        self.sample()
        self.write(self.req, {**self.read(self.req), "open_questions": [case[0] for case in cases]})
        self.run_cli("build")
        markdown = (self.specs / "markdown/_project/digest.md").read_text()
        html = self.run_routes((self.specs / "spec.html").read_text(), ["_digest"])["_digest"]["main"]
        for text, md_cell, html_cell in cases:
            with self.subTest(text=text):
                self.assertIn(f" | {md_cell} |", markdown)
                self.assertIn(f'<td data-label="内容">{html_cell}</td>', html)

    def test_empty_digest_and_project_pages(self):
        self.run_cli("init")
        self.run_cli("build")
        markdown = {p.name: p.read_text() for p in
                    (self.specs / "markdown/_project").glob("*.md")}
        pages = self.run_routes((self.specs / "spec.html").read_text(),
                                ["_digest", "_matrix", "_changes", "_open-questions"])
        self.assert_no_empty_tables(markdown, pages)
        digest = markdown["digest.md"]
        for title in ("承認待ちの変更", "決まっていないこと", "承認後の再確認項目"):
            self.assertIn(f"## {title}（0件）\n\nありません。", digest)
        for title in ("決まったこと（0件）", "おまかせで決めたこと（0件）", "承認対象と影響範囲"):
            self.assertIn(f"<summary>{title}</summary>\n\nありません。\n\n</details>", digest)
        self.assertIn("| 決まっていないこと（回答・判断が必要なもの） | 0件 |", digest)
        self.assertIn("現在、確認や回答が必要な事項はありません。", digest)
        for title in ("テストのつながり", "直接の参照"):
            self.assertIn(f"## {title}\n\nありません。", markdown["matrix.md"])
        for name, titles in (
            ("digest", ("承認待ちの変更（0件）", "決まっていないこと（0件）", "承認後の再確認項目（0件）",
                        "決まったこと", "おまかせで決めたこと", "承認対象と影響範囲")),
            ("matrix", ("テストのつながり", "直接の参照")),
        ):
            for title in titles:
                section = pages["_" + name]["main"].split(f"<h3>{title}</h3>")[1]
                self.assertIn('<p class="body">ありません。</p>', section.split("</section>")[0])
        self.assertIn("決まっていないこと 0件", pages["_digest"]["main"])
        self.assertIn("現在、確認や回答が必要な事項はありません。", pages["_digest"]["main"])
        self.assertIn("<h3>テストのつながり</h3>", pages["_digest"]["main"])
        self.assertIn("変更提案は0件", markdown["changes.md"])
        for name, page in markdown.items():
            self.assertIn("[仕様目次](../../spec.md) ＞ ", page)
            body, footer = page.rsplit("\n---\n\n", 1)
            notice = "YAML正本から機械生成" if name == "project.md" else "生成物につき編集禁止。"
            self.assertNotIn(notice, body)
            self.assertIn(notice, footer)
        self.assertIn("変更提案は 0件", pages["_changes"]["main"])

    def test_empty_registry_and_item_tables(self):
        self.sample()
        project = Project(self.root)
        project.configure()
        project.load()
        data = legacy.convert(project, "rev", [], scope={"REQ-COUNT-001"})
        data["registries"]["params"] = {"parameters": []}
        data["items"][0].update(uses_params=[], uses_terms=[])
        files = render_md.render_markdown(data)
        pages = self.run_routes(render_html.render_html(data),
                                ["_registry/params", "REQ-COUNT-001", "_matrix"])
        self.assert_no_empty_tables(files, pages)
        self.assertNotIn("specs/markdown/_project/registry-params.md", files)
        self.assertNotIn("<table", pages["_registry/params"]["main"])
        item = files["specs/markdown/items/REQ-COUNT-001.md"]
        for header in ("名前", "用語"):
            self.assertNotIn(f"| {header} |", item)
            self.assertNotIn(f"<th>{header}</th>", pages["REQ-COUNT-001"]["main"])

    def assert_waiting_count(self, content, count):
        if content.startswith("<!-- TORA build -->"):
            self.assertIn(f"| 承認待ちの変更（承認の判断が必要なもの） | {count}件 |", content)
            self.assertIn(f"## 承認待ちの変更（{count}件）", content)
        else:
            self.assertIn(f"承認待ちの変更 {count}件", content)

    def next_actions(self, digest, index, page):
        return (
            digest.split("> **次にすること**")[1].split("\n\n")[0],
            index.split("> **次にすること**")[1].split("\n\n")[0],
            page.split("<strong>次にすること</strong>")[1].split("</aside>")[0],
        )

    def generated_actions(self):
        digest = (self.specs / "markdown/_project/digest.md").read_text()
        index = (self.specs / "spec.md").read_text()
        page = self.run_routes((self.specs / "spec.html").read_text(), ["_digest"])["_digest"]["main"]
        for action in self.next_actions(digest, index, page):
            yield re.sub(r"\[([^]]+)\]\([^)]+\)|<[^>]+>", r"\1", action)

    def test_digest_html_actions_include_all_active_categories(self):
        digest = {
            "waiting": [{"id": "count", "stem": "count"}],
            "questions": [{"id": "count", "text": "質問"}],
            "confirmations": [{"id": "count", "text": "確認"}],
            "changed": [{"key": REQ, "label": "文字数", "changes": [], "state": "承認後に変更"}],
        }
        html = render_html.render_html({"digest": digest})
        page = self.run_routes(html, ["_digest"])["_digest"]["main"]
        action = page.split("<strong>次にすること</strong>")[1].split("</aside>")[0]
        for label in ("承認待ちの変更", "決まっていないこと", "確認待ちの論点", "承認後の再確認項目"):
            self.assertIn(label, action)
        self.assertNotIn("ありません", action)

    def prepare_independent_changes(self):
        self.sample()
        change = self.read(self.change)
        policy = self.read(self.req.with_name("POL-COUNT-001.yaml"))
        self.change.unlink()
        for ident in ("lookup", "shop"):
            target = f"POL-{ident.upper()}-001"
            self.write(self.req.with_name(f"{target}.yaml"), {**policy, "id": target})
            self.write(self.change.with_name(f"{ident}.yaml"), {
                **change, "id": ident, "targets": {"add": [target], "update": [], "delete": []},
            })

    def test_next_actions_separate_blocked_and_ready_reviews(self):
        self.prepare_independent_changes()
        path = self.req.with_name("POL-LOOKUP-001.yaml")
        self.write(path, {**self.read(path), "pending_confirmations": [
            {"what": "検索条件", "owner": "依頼者", "evidence": "回答", "blocks": "レビュー"},
        ]})

        lookup, shop = self.run_cli("build")["changes"]
        self.assertEqual([lookup["phase"], shop["phase"]], ["レビュー", "レビュー"])
        self.assertTrue(lookup["confirmation_block"])
        self.assertFalse(lookup["review_prep"]["mechanical_check"]["passed"])
        self.assertTrue(shop["review_prep"]["mechanical_check"]["passed"])
        for action in self.generated_actions():
            self.assertIn("変更「lookup」の変更提案で停止理由を確認してください。", action)
            self.assertRegex(action, r"確認待ちの論点[^。]*に回答してください。")
            self.assertIn("変更「shop」の独立した仕様レビューを実施し、結果を記録してください。", action)
            self.assertNotIn("変更「lookup、shop」", action)

    def test_next_actions_respect_failed_mechanical_check_for_impact_candidate(self):
        self.sample()
        change = self.read(self.change)
        change["targets"]["add"].remove(TEST)
        self.write(self.change, change)
        path = self.req.with_name(f"{TEST}.yaml")
        self.write(path, {**self.read(path), "open_questions": ["絵文字の数え方"]})
        self.defer_impacts(self.run_cli("status")["changes"][0])

        unit = self.run_cli("build")["changes"][0]
        self.assertEqual(unit["phase"], "レビュー")
        self.assertFalse(unit.get("confirmation_block"))
        self.assertFalse(unit["review_prep"]["mechanical_check"]["passed"])
        cause = "未回答の論点（絵文字の数え方）"
        self.assertEqual(unit["stop_reasons"][0], cause)
        for command in ("next", "status", "validate"):
            result = self.run_cli(command)
            self.assertEqual(result["stop_reasons"][0], cause)
            self.assertEqual(result["changes"][0]["stop_reasons"][0], cause)
            output = self.run_cli(command, human=True)
            self.assertIn(cause, output)
            self.assertNotIn("独立した仕様レビューを記録する", output)
            if command != "validate":
                self.assertIn("機械チェック未合格", result["next_actions"][0])
                self.assertNotIn("独立した仕様レビューを記録する", " ".join(result["next_actions"]))
                self.assertLess(output.index(cause), output.index("次の行動"))
        for detail in self.change_pages()[-2:]:
            self.assertIn(cause, detail)
            self.assertLess(detail.index(cause), detail.index("次の行動"))
            self.assertNotIn("機械チェック", detail)
        for action in self.generated_actions():
            self.assertIn("変更「count」はまだレビューできる状態ではありません。停止理由を確認してください。", action)
            self.assertNotIn("レビューを実施", action)

    def change_pages(self):
        markdown = self.specs / "markdown"
        routes = ["_changes", "_digest", "_changes/count"]
        pages = self.run_routes((self.specs / "spec.html").read_text(), routes)
        paths = ["_project/changes.md", "_project/digest.md", "changes/change-count.md"]
        return [content for path, route in zip(paths, routes)
                for content in ((markdown / path).read_text(), pages[route]["main"])]

    def test_creation_waits_for_confirmation_and_impact_decision(self):
        self.sample()
        original = self.read(self.req)
        pending = {"what": "表示上限", "owner": "依頼者", "evidence": "回答", "blocks": "作成"}
        self.write(self.req, {**original, "pending_confirmations": [pending]})
        for condition in ("確認待ち", "対応範囲"):
            with self.subTest(condition=condition):
                if condition == "対応範囲":
                    self.write(self.req, original)
                    change = self.read(self.change)
                    change["targets"]["add"] = [REQ]
                    self.write(self.change, change)
                unit = self.run_cli("build")["changes"][0]
                self.assertEqual(unit["phase"], "作成")
                self.assertIn(condition, unit["human_decisions"][0])
                for command in ("next", "status", "validate"):
                    self.assertIn(condition, self.run_cli(command)["stop_reasons"][0])
                    output = self.run_cli(command, human=True)
                    self.assertIn(condition, output)
                    self.assertNotIn("独立した仕様レビューを記録", output)
                    if command != "validate":
                        self.assertLess(output.index(condition), output.index("次の行動"))
                for action in self.generated_actions():
                    self.assertIn("確認・判断を先に済ませてください。その後、仕様を作成", action)
                for detail in self.change_pages()[-2:]:
                    self.assertLess(detail.index(condition), detail.index("次の行動"))

    def test_phase_action_matrix_except_approval_list_and_closed_changes(self):
        phases = ("聞き取り", "作成", "レビュー", "承認", "実装", "検証")
        states = ("承認前", "提示待ち", "承認待ち", "承認済み")
        limits = ((), ("仕様レビュー",), ("実装レビュー",), ("仕様レビュー", "実装レビュー"))
        flags = (False, True)
        for phase, state, labels, blocked, passed, rereview in product(
                phases, states, limits, flags, flags, flags):
            reasons = [f"{label}で必須指摘が 3 回連続で残り、上限 2 回を超えました。"
                       "継続するか人の判断が必要です。" for label in labels]
            if blocked:
                reasons.insert(0, "確認待ち（表示上限）")
            unit = {
                "phase": phase, "stop_reasons": reasons,
                "confirmation_block": blocked,
                "review_prep": {"mechanical_check": {"passed": passed}},
                "guidance": {"limits": [kind for kind, label in legacy.REVIEW_LABELS.items() if label in labels],
                             "kind": "rereview" if rereview else "phase"},
            }
            with self.subTest(phase=phase, state=state, limits=labels, blocked=blocked,
                              passed=passed, rereview=rereview):
                action = legacy.phase_action({"unit": unit, "state": state, "shown": None})
                self.assertNotIn("機械チェック", action)
                if labels:
                    self.assertEqual(action, f"は{'と'.join(labels)}の継続判断待ちです。"
                                     "依頼者または承認者の判断を確認してください。")
                    continue
                if state == "承認待ち":
                    # 承認待ちはリンク付きの承認待ち一覧で案内する。
                    self.assertEqual(action, "")
                    continue
                self.assertTrue(action)
                if state == "提示待ち":
                    self.assertIn("まだ提示されていません", action)
                elif state == "承認済み" and phase in ("実装", "検証"):
                    expected = f"{phase}工程で保留中" if blocked else f"承認済みで、{phase}中"
                    self.assertIn(expected, action)
                elif state == "承認前" and (phase == "レビュー" or (phase == "作成" and rereview)):
                    if blocked:
                        self.assertIn("変更提案で停止理由を確認", action)
                    elif not passed:
                        self.assertIn("まだレビューできる状態ではありません", action)
                    elif phase == "作成":
                        self.assertIn("現在の仕様を再レビュー", action)
                    else:
                        self.assertIn("独立した仕様レビューを実施", action)

        # 完了・取り下げは履歴に残し、次にすることには表示しない。
        for closed in ("完了", "取り下げ"):
            self.assertEqual(legacy.phase_action({"unit": {"phase": closed, "stop_reasons": []},
                                                  "state": closed}), "")

    def assert_generated_review_limit(self, phase, label):
        unit = self.run_cli("build")["changes"][0]
        self.assertEqual(unit["phase"], phase)
        self.assertFalse(unit.get("can_implement"))
        self.assertIn(f"{label}で必須指摘が 3 回連続", " ".join(unit["stop_reasons"]))
        # 変更提案の両形式でも、判断待ちが再レビュー指示より先に出る。
        self.assertTrue(unit["stop_reasons"][0].startswith(f"{label}で必須指摘が"))
        detail = (self.specs / "markdown/changes/change-count.md").read_text()
        page = self.run_routes((self.specs / "spec.html").read_text(),
                               ["_changes/count"])["_changes/count"]["main"]
        for content in (detail, page):
            self.assertLess(content.index("継続するか人の判断が必要です。"),
                            content.index("再レビューしてください。")
                            if "再レビューしてください。" in content else len(content))
            self.assertNotIn("レビュー後に仕様が変わりました。現在の版を再レビューしてください。",
                             content)
            if "再レビューしてください。" in content:
                self.assertIn("継続が決まった後に、現在の版を再レビューしてください。", content)
        for action in self.generated_actions():
            self.assertIn(f"変更「count」は{label}の継続判断待ちです。"
                          "依頼者または承認者の判断を確認してください。", action)
            for ordinary in ("聞き取り結果を記録", "仕様を作成", "再レビュー", "レビューを実施",
                             "承認済みで、", "工程で保留中", "機械チェック"):
                self.assertNotIn(ordinary, action)
        self.assert_cli_decision(label)

    def assert_cli_decision(self, label, *, error=False):
        reason = f"{label}で必須指摘が 3 回連続"
        for command in ("next", "status", "validate"):
            with self.subTest(command=command, error=error):
                result = self.run_cli(command, expected=int(error))
                for state in (result, result["changes"][0]):
                    self.assertIn(reason, state["stop_reasons"][0])
                    if command != "validate":
                        self.assertIn(reason, state["human_decisions"][0])
                        self.assertIn("review_continue", state["next_actions"][0])
                        self.assertFalse(state.get("can_implement"))
                        self.assertFalse(state.get("can_request"))
                        self.assertFalse(state.get("can_approve"))
                        for action in state["next_actions"]:
                            if any(term in action for term in ("再レビューする", "再検証する", "行を作成する")):
                                self.assertTrue(action.startswith("継続が決まった後に、"), action)
                output = self.run_cli(command, expected=int(error), human=True)
                self.assertIn(reason, output)
                for term in ("エラー　", "次の行動", "レビュー方式", "前回の必須指摘", "生成物 "):
                    if term in output:
                        self.assertLess(output.index(reason), output.index(term))
                self.assertNotIn("解消確認を行う", output)
                self.assertNotIn("だけをレビューします", output)
                self.assertNotIn("対象範囲全体をレビューします", output)
                if error and command != "validate":
                    self.assertIn("継続が決まった後に、検証エラーを修正して再検証する", output)

    def test_spec_review_limit_before_diff_and_missing_addition(self):
        unit = self.sample()
        self.run_cli("build")
        review = self.review(unit["revision"], unit["impact_basis"])
        self.append(*[{**review, "findings": ["修正必須"]}] * 3)
        self.write(self.req, {**self.read(self.req), "title": "変更後の文字数"})
        self.assert_generated_review_limit("作成", "仕様レビュー")
        prep = self.run_cli("status")["review_prep"]
        self.assertEqual(prep["mode"], "diff")
        self.assertTrue(prep["reference_only"])
        self.assertIn("前回の必須指摘（参考） 1件", self.run_cli("status", human=True))

        change = self.read(self.change)
        change["targets"]["add"].append("REQ-COUNT-002")
        self.write(self.change, change)
        self.assert_cli_decision("仕様レビュー", error=True)
        result = self.run_cli("next", expected=1)
        self.assertIn("継続が決まった後に、作成途中なら", " ".join(result["next_actions"]))
        self.assertIn("正本が未作成", " ".join(result["stop_reasons"]))

    def test_next_actions_wait_for_decision_at_spec_review_limit(self):
        unit = self.sample()
        review = self.review(unit["revision"], unit["impact_basis"])
        self.append(*[{**review, "findings": ["修正必須"]}] * 3)

        self.assert_generated_review_limit("作成", "仕様レビュー")
        self.write(self.req, {**self.read(self.req), "open_questions": ["表示位置"]})
        self.assert_generated_review_limit("聞き取り", "仕様レビュー")

    def test_next_actions_for_implementation_confirmation(self):
        self.sample()
        self.write(self.req, {**self.read(self.req), "pending_confirmations": [
            {"what": "表示上限", "owner": "依頼者", "evidence": "回答", "blocks": "実装"},
        ]})
        self.approve(self.request()["record"])

        unit = self.run_cli("build")["changes"][0]
        self.assertEqual(unit["phase"], "実装")
        self.assertTrue(unit["confirmation_block"])
        self.assertFalse(unit.get("can_implement"))
        for content in self.change_pages():
            self.assertIn("実装工程で確認・判断を待っています。現在の仕様への承認は有効です。", content)
            self.assertNotIn("承認前", content)
            self.assertNotIn("過去の承認は失効", content)
            self.assertNotIn("再承認が必要", content)
        for action in self.generated_actions():
            self.assertIn("変更「count」は実装工程で保留中です。変更提案で停止理由を確認してください。", action)
            self.assertNotIn("承認待ちの変更はありません。", action)
            self.assertNotIn("機械チェック", action)
        # 別項目の検証エラーでも、全体要約の作業指示を重複させない。
        other = self.req.with_name("REQ-OTHER-001.yaml")
        self.write(other, {**self.read(self.req), "id": other.stem, "title": ""})
        result = self.run_cli("status", expected=1)
        self.assertEqual(result["next_actions"].count("検証エラーを修正して再検証する"), 1)
        other.unlink()
        self.append(self.exception(unit["revision"], "表示上限"))
        self.assertTrue(self.run_cli("next")["can_implement"])

    def test_next_actions_for_verification_confirmation(self):
        self.sample()
        original = self.read(self.req)
        for blocks in ("検証", "完了"):
            with self.subTest(blocks=blocks):
                self.write(self.req, {**original, "pending_confirmations": [
                    {"what": "表示上限", "owner": "依頼者", "evidence": "回答", "blocks": blocks},
                ]})
                unit = self.run_cli("status")
                semantic = self.start_verification(unit["revision"], impact_basis=unit["impact_basis"])
                self.append({**semantic, "target": R1}, {**semantic, "target": R2})

                unit = self.run_cli("build")["changes"][0]
                self.assertEqual(unit["phase"], "検証")
                self.assertTrue(unit["confirmation_block"])
                self.assertTrue(unit["can_implement"])
                for action in self.generated_actions():
                    self.assertIn("変更「count」は検証工程で保留中です。変更提案で停止理由を確認してください。", action)
                    self.assertNotIn("承認済みで、検証中です", action)
                    self.assertNotIn("機械チェック", action)

    def test_approved_change_with_new_decisions_waits_before_work_guidance(self):
        cases = (
            ("未決", {"type": "question", "topic": "表示位置"}, "聞き取り"),
            ("確認待ち", {"type": "confirmation", "topic": "表示上限",
                          "owner": "依頼者", "evidence": "回答"}, "作成"),
        )
        self.sample()
        original = self.read(self.req)
        self.approve(self.request()["record"])
        for label, record, phase in cases:
            with self.subTest(label=label):
                self.append(record)
                unit = self.run_cli("build")["changes"][0]
                self.assertEqual(unit["phase"], phase)
                self.assertTrue(unit["human_decisions"])
                for action in self.generated_actions():
                    self.assertIn(f"変更「count」は{phase}工程で確認・判断を待っています。"
                                  "変更提案で停止理由を確認してください。", action)
                    self.assertNotIn("承認済みで、", action)
                for content in self.change_pages()[-2:]:
                    self.assertIn("必要な確認・判断を先に済ませてください。", content)
                    self.assertNotIn("承認した内容と実装を照らし合わせてください。", content)
                for content in self.change_pages():
                    self.assertIn(f"{phase}工程で確認・判断を待っています。"
                                  "現在の仕様への承認は有効です。作業は保留中です。", content)
                # 別項目の検証エラーでも、判断待ちを全体要約に残す。
                other = self.req.with_name("REQ-OTHER-001.yaml")
                self.write(other, {**original, "id": other.stem, "title": ""})
                result = self.run_cli("status", expected=1)
                self.assertTrue(result["human_decisions"])
                self.assertIn(result["changes"][0]["human_decisions"][0],
                              result["human_decisions"])
                other.unlink()
                self.append({"type": "decision", "topic": record["topic"],
                             "actor": "依頼者", "outcome": "resolved", "reason": "確認済み"})

    def test_next_actions_for_verification_at_review_limit(self):
        self.sample()
        unit = self.run_cli("status")
        self.start_verification(unit["revision"], impact_basis=unit["impact_basis"])
        unit = self.run_cli("status")
        review = self.implementation_review({"revision": unit["revision"],
                                             "implementation": unit["implementation_version"]})
        self.append(*[{**review, "findings": ["修正必須"]}] * 3)

        self.assert_generated_review_limit("検証", "実装レビュー")
        for content in self.change_pages():
            self.assertIn("現在の仕様への承認は有効です。作業は保留中です。", content)
            self.assertNotIn("承認前", content)
            self.assertNotIn("過去の承認は失効", content)
            self.assertNotIn("再承認が必要", content)
        # 対象外の項目のエラーで検証に留まる場合も、判断待ちを全体要約に残す。
        other = self.req.with_name("REQ-OTHER-001.yaml")
        self.write(other, {**self.read(self.req), "id": other.stem, "title": ""})
        self.assertEqual(self.run_cli("status", expected=1)["changes"][0]["phase"], "検証")
        self.assert_cli_decision("実装レビュー", error=True)
        other.unlink()
        self.write(self.req, {**self.read(self.req), "title": "変更後の文字数"})
        self.assert_generated_review_limit("作成", "実装レビュー")
        for content in self.change_pages():
            self.assertLess(content.index("継続判断待ち"), content.index("過去の承認は失効"))
            self.assertNotIn("再レビュー・再提示・再承認が必要です。", content)

    def test_next_actions_follow_two_independent_changes(self):
        self.prepare_independent_changes()
        units = self.run_cli("build")["changes"]
        self.assertEqual([u["phase"] for u in units], ["レビュー", "レビュー"])
        review = "の独立した仕様レビューを実施し、結果を記録してください。"
        for action in self.generated_actions():
            self.assertIn("変更「lookup、shop」" + review, action)
            self.assertNotIn("承認するか判断", action)
            self.assertNotIn("提示されたら", action)

        lookup = units[0]
        self.change = self.change.with_name("lookup.yaml")
        self.append(self.review(lookup["revision"], lookup["impact_basis"]))
        request = self.run_cli("request", "lookup")
        self.assertTrue(request["changes"][0]["can_approve"])
        for action in self.generated_actions():
            self.assertIn("変更「shop」" + review, action)
            self.assertIn("承認待ちの変更「lookup」", action)
            self.assertIn("差分と詳細を確認し、承認するか判断してください。", action)
            self.assert_no_internal_details(action, request["record"]["request_id"])

        self.run_cli("approve", "lookup", "--request-id", request["record"]["request_id"], "--actor", "依頼者")
        self.run_cli("build")
        for action in self.generated_actions():
            self.assertIn("変更「lookup」は承認済みで、実装中です。", action)
            self.assertIn("変更「shop」" + review, action)
            self.assertNotIn("承認するか判断", action)

    def test_next_actions_for_interview_verification_and_completion(self):
        self.sample()
        original = self.read(self.req)
        self.write(self.req, {**original, "open_questions": ["表示位置"]})
        self.assertEqual(self.run_cli("build")["phase"], "聞き取り")
        for action in self.generated_actions():
            self.assertIn("変更「count」の要望と変更対象を確認し、聞き取り結果を記録してください。", action)
            self.assertEqual(action.count("決まっていないこと"), 1)
            self.assertNotIn("承認するか判断", action)

        self.write(self.req, original)
        unit = self.run_cli("status")
        semantic = self.start_verification(unit["revision"], impact_basis=unit["impact_basis"])
        self.append({**semantic, "target": R1}, {**semantic, "target": R2})
        self.assertEqual(self.run_cli("build")["phase"], "検証")
        for action in self.generated_actions():
            self.assertIn("変更「count」は承認済みで、検証中です。", action)
        self.complete()
        self.run_cli("build")
        for action in self.generated_actions():
            self.assertNotIn("count", action)

    def test_request_refreshes_project_digest_and_reuse_checks_current_files(self):
        unit = self.sample()
        self.append(self.review(unit["revision"]))
        digest = self.specs / "markdown/_project/digest.md"
        html = self.specs / "spec.html"
        self.run_cli("build")
        hint = "初回の承認依頼は提示後にここに表示されます。"
        page = self.run_routes(html.read_text(), ["_digest"])["_digest"]["main"]
        for content in (digest.read_text(), page):
            self.assert_waiting_count(content, 0)
            self.assertIn(hint, content)
            self.assertIn("変更「count」の承認依頼はまだ提示されていません。提示されたら差分と詳細を確認し、承認するか判断してください。", content)
            self.assertNotIn("現在、確認や回答が必要な事項はありません。", content)
        index = (self.specs / "spec.md").read_text()
        self.assertIn("変更「count」の承認依頼はまだ提示されていません。提示されたら[確認ダイジェスト](markdown/_project/digest.md)", index)
        self.assertNotIn("承認待ちの変更はありません。", index)
        request = self.run_cli("request", "count")
        self.assertTrue(request["can_approve"])
        index = (self.specs / "spec.md").read_text()
        self.assertIn("承認待ちの変更「count」は[確認ダイジェスト](markdown/_project/digest.md)で差分と詳細を確認し、承認するか判断してください。", index)
        self.assertIn("> 承認待ちの変更「[count](../changes/change-count.md)」", digest.read_text())
        page = self.run_routes(html.read_text(), ["_digest"])["_digest"]["main"]
        self.assertIn('class="stat emphasis"><div class="stat-label">承認待ちの変更', page)
        for content in (digest.read_text(), page):
            self.assert_waiting_count(content, 1)
            self.assertNotIn(hint, content)
            self.assertIn("count", content)
            self.assertIn("入力の文字数を表示する。", content)
        self.assertIn("specs/markdown/_project/digest.md", request["files"])
        self.assertIn("specs/spec.html", request["files"])
        refreshed = [digest.read_bytes(), html.read_bytes()]
        self.run_cli("build")
        self.assertEqual(refreshed, [digest.read_bytes(), html.read_bytes()])
        renewed = self.run_cli("request", "count", "--reuse")
        self.assertNotEqual(renewed["record"]["request_id"], request["record"]["request_id"])
        digest.write_text("改変")
        before = self.change.read_bytes()
        self.run_cli("request", "count", "--reuse", expected=2)
        self.assertEqual(before, self.change.read_bytes())
        self.assertEqual(digest.read_text(), "改変")
        self.assertEqual(self.approve(renewed["record"])["phase"], "実装")

    def assert_reader_stops(self, causes, commands):
        for command in ("next", "status"):
            reasons = self.run_cli(command)["changes"][0]["stop_reasons"]
            for operation in commands:
                self.assertIn(operation, " ".join(reasons))
        self.run_cli("build")
        html = (self.specs / "spec.html").read_text()
        payload = json.JSONDecoder().raw_decode(html.split("const DATA = ", 1)[1])[0]
        detail = (self.specs / "markdown/changes/change-count.md").read_text()
        page = self.run_routes(html, ["_changes/count"])["_changes/count"]["main"]
        for text in (detail, page, " ".join(payload["changes"][0]["stop_reasons"])):
            for cause in causes:
                self.assertIn(cause, text)
            for operation in commands:
                self.assertNotIn(operation, text)

    def test_verification_stops_keep_causes_and_ids_without_cli_guidance(self):
        self.sample()
        self.approve(self.request()["record"])
        self.run_cli("check", "count", "--before", "--file", "code.py", "--author", "作成者")
        code = self.root / "code.py"
        code.write_text(f"# Implements: {SPEC}\n")
        self.run_cli("check", "count", "--after")
        self.assert_reader_stops(["テストの対応付けがありません。", f"{TEST} のテスト実行記録がありません。"],
                                 ["record-test --plan"])
        self.run_cli("record-test", "count", "--plan", "--actor", "確認者", "--evidence", "網羅性確認")
        code.write_text(code.read_text() + f"# Implements: {REQ}\n")
        self.assert_reader_stops(["束縛が最新の実装記録と一致しません。"], ["check --after"])
        code.write_text("")
        self.assert_reader_stops([f"code.py の束縛 {SPEC} が消失しました。", f"{SPEC} の Implements がありません。",
                                  "部分実装では先に進めません。", "すべてのSPECに Implements: の束縛が必要です。"],
                                 ["check --after", "withdraw", "実装範囲を分ける場合は"])
        child = self.req.with_name("TEST-COUNT-002.yaml")
        self.write(child, {**self.read(self.req.with_name(f"{TEST}.yaml")), "id": child.stem, "kind": "regression"})
        self.assert_reader_stops(["テストの対応付けが変わりました。", child.stem], ["check --after"])

    def test_impact_stop_keeps_target_without_record_field(self):
        self.sample()
        self.request()
        child = self.req.with_name("TEST-COUNT-002.yaml")
        self.write(child, {**self.read(self.req.with_name(f"{TEST}.yaml")), "id": child.stem})
        unit = self.run_cli("status")
        self.append({"type": "impact", "target": child.stem, "revision": unit["revision"],
                     "basis": unit["impact_basis"][child.stem], "action": "include",
                     "actor": "依頼者", "reason": "追加テストを引き継ぐ"})
        self.assert_reader_stops([f"{child.stem} の引き継ぎ先の変更IDが未記入です。"], ["impact.successor"])

    def test_impact_stop_before_presentation_keeps_choice_without_record_field(self):
        self.sample()
        child = self.req.with_name("TEST-COUNT-002.yaml")
        self.write(child, {**self.read(self.req.with_name(f"{TEST}.yaml")), "id": child.stem})
        unit = self.run_cli("status")
        self.append({"type": "impact", "target": child.stem, "revision": unit["revision"],
                     "basis": unit["impact_basis"][child.stem], "action": "include",
                     "actor": "依頼者", "reason": "追加テストを引き継ぐ"})
        self.assert_reader_stops(
            [f"{child.stem} を今回の変更対象に加えるか、後続の変更単位で扱うかが未決定です。"],
            ["impact.successor"])

    def test_unconfirmed_intake_stop_keeps_path_without_cli_guidance(self):
        sample = ROOT / "examples/sample-intake"
        copy_sample(sample / "specs", self.specs)
        shutil.copytree(sample / "docs", self.root / "docs")
        change = self.read(self.change)
        self.write(self.change, {**change, "records": change["records"][:1]})
        self.assert_reader_stops([change["source_maps"][0], "REQ候補の粒度確認が必要です。"],
                                 ["import --present", "import --confirm"])

    def test_approval_guidance_tracks_current_presentation_after_title_change(self):
        def check_pages(state, guide, *, can_approve=False, renewal=None):
            unit = self.run_cli("status")["changes"][0]
            self.assertEqual(bool(unit.get("can_approve")), can_approve)
            self.run_cli("build")
            markdown = self.specs / "markdown"
            pages = self.run_routes((self.specs / "spec.html").read_text(), ["_digest", "_changes", "_changes/count"])
            for content in ((markdown / "_project/changes.md").read_text(), pages["_changes"]["main"],
                            (markdown / "_project/digest.md").read_text(), pages["_digest"]["main"],
                            (markdown / "changes/change-count.md").read_text(), pages["_changes/count"]["main"]):
                if renewal:
                    self.assertIn("過去の承認は失効しています。" + renewal, content)
                else:
                    self.assertNotIn("過去の承認は失効しています。", content)
            for digest, detail in (
                ((markdown / "_project/digest.md").read_text(), (markdown / "changes/change-count.md").read_text()),
                (pages["_digest"]["main"], pages["_changes/count"]["main"]),
            ):
                if state != "承認済み":
                    self.assertIn(state, digest)
                self.assert_waiting_count(digest, int(can_approve))
                self.assertIn(guide, detail)
                if can_approve:
                    self.assertIn(guide, digest)
                else:
                    for content in (digest, detail):
                        self.assertNotIn("提示された版の差分と詳細を確認", content)
                        self.assertNotIn("提示された差分と詳細を確認", content)
            return unit

        unit = self.sample()
        self.append(self.review(unit["revision"], unit["impact_basis"]))
        check_pages("提示待ち", "現在の版の差分と詳細の提示をお待ちください。")
        request = self.run_cli("request", "count")
        check_pages("承認待ち", "提示された版の差分と詳細を確認し、承認するか判断してください。", can_approve=True)
        self.approve(request["record"])
        check_pages("承認済み", "承認した内容と実装を照らし合わせてください。")
        self.write(self.req, {**self.read(self.req), "title": "入力文字数の表示"})
        unit = check_pages("承認前", "現在の版の再レビューをお待ちください。",
                           renewal="再レビュー・再提示・再承認が必要です。")
        self.append(self.review(unit["revision"], unit["impact_basis"]))
        check_pages("提示待ち", "現在の版の差分と詳細の再提示をお待ちください。",
                    renewal="再提示・再承認が必要です。")
        renewed = self.run_cli("request", "count")
        check_pages("承認待ち", "提示された版の差分と詳細を確認し、承認するか判断してください。",
                    can_approve=True, renewal="再承認が必要です。")
        self.approve(renewed["record"])
        check_pages("承認済み", "承認した内容と実装を照らし合わせてください。")

    def test_digest_lists_only_presented_change_when_another_awaits_first_request(self):
        self.sample()
        change = self.read(self.change)
        policy = self.read(self.req.with_name("POL-COUNT-001.yaml"))
        for ident, target in (("display", "POL-OTHER-001"), ("layout", "POL-LAYOUT-001")):
            self.write(self.req.with_name(f"{target}.yaml"), {
                **policy, "id": target, "title": "表示の扱い",
            })
            self.write(self.change.with_name(f"{ident}.yaml"), {
                **change, "id": ident, "proposal": "表示の方針を追加する。",
                "targets": {"add": [target], "update": [], "delete": []},
            })
        unit = next(u for u in self.run_cli("status")["changes"] if u["id"] == "count")
        self.append(self.review(unit["revision"], unit["impact_basis"]))
        self.run_cli("request", "count")
        digest = (self.specs / "markdown/_project/digest.md").read_text()
        html = (self.specs / "spec.html").read_text()
        page = self.run_routes(html, ["_digest"])["_digest"]["main"]
        index = (self.specs / "spec.md").read_text()
        for actions in self.next_actions(digest, index, page):
            self.assertIn("承認待ちの変更", actions)
            self.assertIn("変更「display、layout」の独立した仕様レビューを実施し、結果を記録してください。", actions)
        for content, start, end in ((digest, "## 承認待ちの変更", "## 決まっていないこと"),
                                    (page, "<h3>承認待ちの変更（1件）</h3>", "<h3>決まっていないこと（0件）</h3>")):
            self.assert_waiting_count(content, 1)
            self.assertNotIn("初回の承認依頼は提示後にここに表示されます。", content)
            waiting = content.split(start)[1].split(end)[0]
            self.assertIn("count", waiting)
            self.assertIn("入力の文字数を表示する。", waiting)
            self.assertNotIn("display", waiting)
            self.assertNotIn("layout", waiting)
            self.assertNotIn("表示の方針を追加する。", waiting)
            self.assertIn("display", content)
            self.assertIn("承認前", content)

    def test_digest_shows_rereview_before_representation(self):
        self.sample()
        self.request()
        self.write(self.req, {**self.read(self.req), "title": "入力文字数の表示"})
        self.run_cli("build")

        digest = (self.specs / "markdown/_project/digest.md").read_text()
        index = (self.specs / "spec.md").read_text()
        html = (self.specs / "spec.html").read_text()
        page = self.run_routes(html, ["_digest"])["_digest"]["main"]
        for actions in self.next_actions(digest, index, page):
            self.assertIn("変更「count」の現在の仕様を再レビューし、結果を記録してください。", actions)
            self.assertNotIn("承認するか判断", actions)
            self.assertNotIn("承認依頼はまだ提示されていません。", actions)
            self.assertNotIn("現在、確認や回答が必要な事項はありません。", actions)
            self.assertNotIn("承認待ちの変更はありません。", actions)
        for content in (digest, page):
            self.assertIn("承認前", content)
            self.assert_waiting_count(content, 0)

    def test_digest_omits_first_request_hint_when_awaiting_representation(self):
        self.sample()
        self.request()
        self.write(self.req, {**self.read(self.req), "description": "入力の文字数を画面に表示する。"})
        unit = self.run_cli("status")
        self.append(self.review(unit["revision"], unit["impact_basis"]))
        self.run_cli("build")

        digest = (self.specs / "markdown/_project/digest.md").read_text()
        html = (self.specs / "spec.html").read_text()
        page = self.run_routes(html, ["_digest"])["_digest"]["main"]
        index = (self.specs / "spec.md").read_text()
        for actions in self.next_actions(digest, index, page):
            self.assertIn("変更「count」の現在の版の承認依頼はまだ再提示されていません。", actions)
            self.assertIn("再提示されたら", actions)
            self.assertIn("差分と詳細を確認し、承認するか判断してください。", actions)
            self.assertNotIn("承認依頼はまだ提示されていません。", actions)
            self.assertNotIn("ありません。", actions)
        for content in (digest, page):
            self.assertIn("提示待ち", content)
            self.assert_waiting_count(content, 0)
            self.assertNotIn("初回の承認依頼は提示後にここに表示されます。", content)

    def test_request_digest_for_purpose_only_changes(self):
        self.sample()
        self.run_cli("init", "--purpose", "")
        first = "入力を確認する。"
        second = "A*B と <入力> を比較する。"
        escaped = r"A\*B と \<入力\> を比較する。"
        for before, after, md_before, md_after in (
            (None, first, "（未設定）", first),
            (first, second, first, escaped),
            (second, None, escaped, "（未設定）"),
        ):
            with self.subTest(before=before, after=after):
                base = self.run_cli("build")["project_revision"]
                self.run_cli("init", "--purpose", after or "")
                change = self.read(self.change)
                self.write(self.change, {
                    **change, "kind": "change", "base_revision": base,
                    "targets": {"add": [], "update": ["TEST-COUNT-001"], "delete": []},
                    "records": change["records"][:1],
                })
                record = self.request()["record"]
                delta = json.loads((self.root / record["digest"]["path"]).read_text())
                self.assertEqual(delta["changes"], [])
                self.assertEqual(delta["purpose_change"], {"before": before, "after": after})
                md, html = [(self.root / ref["path"]).read_text() for ref in record["detail"]]
                page = self.run_routes(html, ["_digest"])["_digest"]["main"]
                md_diff = md.split("## 差分")[1].split("## 決まっていないこと")[0]
                html_diff = page.split("<h3>差分</h3>")[1].split("</section>")[0]
                self.assertIn("| 項目 | 変更前 | 変更後 |", md_diff)
                self.assertIn(f"| 目的 | {md_before} | {md_after} |", md_diff)
                self.assertIn('<td data-label="項目">目的</td>', html_diff)
                self.assertNotIn("ありません。", md_diff + html_diff)
                for label, value in (("変更前", before), ("変更後", after)):
                    value = value or "（未設定）"
                    html_value = value.replace("<", "&lt;").replace(">", "&gt;")
                    self.assertIn(f'<td data-label="{label}">{html_value}</td>', html_diff)

    def test_request_digest_and_change_detail_tables(self):
        unit = self.sample()
        self.append(self.review(unit["revision"]))
        result = self.run_cli("request", "count")
        md, html = [(self.root / ref["path"]).read_text()
                    for ref in result["record"]["detail"]]
        pages = self.run_routes(html, ["_digest", "_changes", "_changes/count"])
        for content in (md, html, pages["_digest"]["main"], pages["_changes/count"]["main"]):
            self.assert_no_internal_details(content, result["record"]["request_id"])
        self.assertIn("変更ID　count　基準リビジョン　なし", md)
        targets = md.split("<summary>承認対象と影響範囲</summary>", 1)[1].split("</details>", 1)[0]
        self.assertIn("[文字数の表示（REQ-COUNT-001）](#文字数の表示)", targets)
        self.assertIn("[用語集：文字数](#用語集)", targets)
        self.assertNotIn(".md)", targets)
        self.assertNotIn("## 確認の要点", md)
        self.assertNotIn("項目の確認待ち　", md)
        self.assertIn("変更ID　count　基準リビジョン　なし", pages["_digest"]["main"])
        digest = pages["_digest"]["main"]
        self.assertNotIn('class="stats"', digest)
        self.assertNotIn("承認待ちの変更 0件", digest)
        self.assertNotIn("承認待ちの変更0", pages["_digest"]["menu"])
        self.assertIn("承認対象と影響範囲、差分、決まっていないこと、確認待ちの論点を順に確認してください。", digest)
        self.assertIn("<h3>承認待ち　1件</h3>", pages["_changes"]["main"])
        self.assertIn("<h3>次の行動</h3>", pages["_changes/count"]["main"])
        for content in (md, pages["_digest"]["main"]):
            self.assertIn("提示された内容に承認が記録され、実装へ進みます。", content)
        self.assert_no_empty_tables({"spec.md": md}, pages)
        for route, title in (("_digest", "決まっていないこと（0件）"), ("_changes/count", "参照資料"),
                             ("_changes/count", "影響候補")):
            self.assertIn(f"## {title}\n\nありません。", md)
            self.assertIn(f'<h3>{title}</h3><p class="body">ありません。</p>',
                          pages[route]["main"])
        self.assertIn("| 操作 | 対象 | 変更した欄 |", md)
        self.assertIn("<th>変更した欄</th>", pages["_digest"]["main"])

        # 同じ正本を基準にした更新は、対象があっても差分が0件になる。
        project = Project(self.root)
        project.configure()
        project.load()
        change = self.read(self.change)
        change.update(kind="change", base_revision=result["revision"],
                      targets={"add": [], "update": ["REQ-COUNT-001"], "delete": []})
        delta, files = approval.presentation_files(project, change, "rev")
        self.assertEqual(delta["changes"], [])
        self.assertNotIn("purpose_change", delta)
        pages = self.run_routes(files["spec.html"], ["_digest"])
        self.assert_no_empty_tables({"spec.md": files["spec.md"]}, pages)
        self.assertIn("## 差分\n\nありません。", files["spec.md"])
        self.assertIn('<h3>差分</h3><p class="body">ありません。</p>', pages["_digest"]["main"])

    def diagram_svg(self, page):
        # 状態バッジのアイコンを除き、図の枠からSVGを取得する。
        diagram = page["main"].split('<div class="diagram">', 1)[1]
        return diagram.split("<svg", 1)[1].split("</svg>", 1)[0]

    def assert_diagram_clearance(self, svg):
        """描画された各行の幅とベースラインから、節点・ラベルの交差を調べる。"""
        root = ElementTree.fromstring("<svg" + svg + "</svg>")
        x0, y0, width, height = map(float, root.get("viewBox").split())
        boxes = []
        for rect in root.iter("rect"):
            x, y, w, h = (float(rect.get(k)) for k in ("x", "y", "width", "height"))
            boxes.append((x - 1, y - 1, x + w + 1, y + h + 1))
        labels = {}
        for text in root.findall("./text"):
            lines = text.findall("tspan") or [text]
            w = max(sum(11.5 if ord(c) > 0x2e7f else 7 for c in line.text) for line in lines)
            x, y = float(text.get("x")), float(text.get("y"))
            left = x - {"start": 0, "middle": w / 2, "end": w}[text.get("text-anchor")]
            box = (left - 2, y - 12, left + w + 2, y + 5 + 15 * (len(lines) - 1))
            self.assertTrue(x0 <= box[0] and box[2] <= x0 + width, box)
            self.assertTrue(y0 <= box[1] and box[3] <= y0 + height, box)
            for other in boxes:
                self.assertTrue(box[2] <= other[0] or other[2] <= box[0] or
                                box[3] <= other[1] or other[3] <= box[1], (box, other))
            boxes.append(box)
            labels["".join(text.itertext())] = box
        return labels

    def test_diagram_edges(self):
        self.load_sample()
        self.run_cli("build")
        html = (self.specs / "spec.html").read_text()
        data = json.loads(html.split("const DATA = ", 1)[1].split(";\ntry", 1)[0])
        items = {it["id"]: it for it in data["items"]}
        screen = items["SCR-BOOK-001"]
        for item in items.values():
            item.pop("screen_image", None)
        target = "SCR-BOOK-002"
        screen["transitions"] = [
            {"to": target, "on": label} for label in (" 進む ", "", "確認", "進む", None)
        ] + [{"to": screen["id"], "on": label} for label in ("再読込", "更新")]
        state = items["STATE-BOOK-001"]
        state["transitions"] = [
            {"from": "受付済み", "to": "受付済み", "trigger": label}
            for label in ("再試行", "再開", "再開")
        ] + [{"from": "受付済み", "to": "受取可能", "trigger": label}
             for label in (" ", None)]
        stage = items["FLOW-BOOK-001"]["stages"][0]
        stage["branches"].append({"to": "終了", "condition": "中止"})
        items["IF-BOOK-001"]["participants"].append(
            {"system": "配信サービス", "role": "受信元"})
        items["DATA-BOOK-001"]["attributes"][1]["reference"] = "DATA-BOOK-002"
        job = items["JOB-BOOK-001"]
        job["job_dependencies"] = [{"job_ref": job["id"], "condition": label}
                                   for label in ("完了", "再実行")]
        items["DES-BOOK-001"]["components"][0]["depends_on"] = ["保存", "保存"]
        data["edges"].append({**data["edges"][0], "label": "参照"})
        data["edges"].append({**data["edges"][0], "target": "DATA-BOOK-001",
                              "target_label": "予約", "label": "自己参照"})
        files = render_md.render_markdown(data)
        expected = {
            "SCR-BOOK-001": (3, ["進む、確認", "再読込、更新", "戻る"]),
            "_screens": (3, ["進む、確認", "再読込、更新", "戻る"]),
            "STATE-BOOK-001": (2, ["再試行、再開"]),
            "FLOW-BOOK-001": (2, ["受付失敗、中止"]),
            "IF-BOOK-001": (1, ["送信先、受信元"]),
            "_registry/systems": (1, ["送信先、受信元"]),
            "DATA-BOOK-001": (1, ["蔵書番号、対象（多対一）"]),
            "_data": (1, ["蔵書番号、対象（多対一）"]),
            "JOB-BOOK-001": (1, ["完了、再実行"]),
            "_jobs": (1, ["完了、再実行"]),
            "DES-BOOK-001": (1, []),
        }
        pages = self.run_routes(render_html.render_html(data), [*expected, "_matrix", "_graph"])
        for route, (count, labels) in expected.items():
            with self.subTest(route=route):
                path = route.replace("_registry/", "registry-")
                path = "_project/" + path.lstrip("_") if route.startswith("_") else "items/" + path
                diagram = files[f"specs/markdown/{path}.md"].split("```mermaid\n")[1].split("```")[0]
                svg = self.diagram_svg(pages[route])
                self.assertEqual(diagram.count("-->"), count + (route == "STATE-BOOK-001"))
                self.assertEqual(svg.count('marker-end="url(#arr)"'), count)
                if route in ("DATA-BOOK-001", "_data"):
                    self.assertIn(labels[0], self.assert_diagram_clearance(svg))
                for label in labels:
                    self.assertIn(label, diagram)
                    self.assertIn(label, svg)
                if route == "STATE-BOOK-001":
                    self.assertIn("s1 --> s2\n", diagram)
        for route in ("_matrix", "_graph"):
            graph = pages[route]["graph"]
            self.assertEqual(graph.count('data-edge="DATA-BOOK-001>DATA-BOOK-002"'), 1)
            self.assertIn("<title>相手、参照</title>", graph)
            self.assertIn("<title>自己参照</title>", graph)
            self.assertIn("相手、参照", files[f"specs/markdown/_project/{route[1:]}.md"])

    def test_graph_relation_labels_on_tap_and_filter(self):
        data = self.diagram_data()
        req = "REQ-BOOK-001"
        book = "DATA-BOOK-001"
        edge = next(e for e in data["edges"] if e["source"] == book and e["target"] == "DATA-BOOK-002")
        edge["label"] = "相手 <確認>"
        actions = [{}, {"tap": book}, {"tap": book}, {"root": req},
                   {"tap": book}, {"tap": book}, {"root": ""}]
        for route in ("_graph", "_matrix"):
            with self.subTest(route=route):
                pages = self.run_routes(render_html.render_html(data), [
                    {"hash": route, "graphActions": actions}])
                self.assertIn('id="graph-relations"', pages[route]["main"])
                initial, tapped, cleared, filtered, focused, restored, reset = pages[route]["relations"]
                self.assertEqual((initial, cleared, reset), ("", "", ""))
                for shown in (tapped, focused):
                    self.assertIn("予約（DATA-BOOK-001） → 蔵書（DATA-BOOK-002）（相手 &lt;確認&gt;）", shown)
                    self.assertIn("予約サービス（DES-BOOK-001） → 予約（DATA-BOOK-001）（利用）", shown)
                    self.assertNotIn("予約手続き", shown)
                self.assertIn("予約手続き（FLOW-BOOK-001） → 図書の予約（REQ-BOOK-001）（満たす要件）", filtered)
                self.assertNotIn("適用方針", filtered)
                self.assertEqual(restored, filtered)

    def test_flow_diagram_full_step_names(self):
        data = self.diagram_data()
        route = "FLOW-BOOK-001"
        flow = next(item for item in data["items"] if item["id"] == route)
        action = "受付番号と予約内容を照合して利用者に確認結果を通知する"
        names = ["confirm " + action, "retry " + action]
        flow["stages"] = [
            {"name": name, "actor": "利用者"} for name in names]
        flow["stages"][0]["branches"] = [{"to": names[1], "condition": "再確認"}]
        page = self.run_routes(render_html.render_html(data), [route])[route]
        svg = self.diagram_svg(page)
        root = ElementTree.fromstring("<svg" + svg + "</svg>")
        boxes = root.findall("./g")
        self.assertEqual(len(boxes), 2)
        rects = {}
        for box, name in zip(boxes, names):
            lines = box.findall("text")
            self.assertEqual("".join(line.text for line in lines), name + "担当: 利用者")
            self.assertGreater(len(lines), 2)
            rect = box.find("rect")
            rects[name] = rect
            top = float(rect.get("y"))
            for line in lines:
                self.assertGreaterEqual(float(line.get("y")) - 13, top)
                self.assertLessEqual(float(line.get("y")) + 4, top + float(rect.get("height")))
            self.assertIn(name, page["main"].split("</svg>", 1)[1])
        self.assertEqual(svg.count('marker-end="url(#arr)"'), 1)
        path = root.find("./path[@marker-end='url(#arr)']")
        points = path.get("d").split()
        # 分岐の始点は confirm の下辺、終点は retry の上辺に接する。
        for name, point, edge in zip(names, (points[1:3], points[-2:]), ("bottom", "top")):
            with self.subTest(step=name):
                x, y = map(float, point)
                rect = rects[name]
                left, top, width, height = (float(rect.get(k)) for k in ("x", "y", "width", "height"))
                self.assertTrue(left <= x <= left + width)
                self.assertAlmostEqual(y, top + height if edge == "bottom" else top)
        self.assertIn("再確認", self.assert_diagram_clearance(svg))

    def test_data_diagram_notes(self):
        data = self.diagram_data()
        route = "DATA-BOOK-001"
        item = next(item for item in data["items"] if item["id"] == route)
        note = ("読み方　矢印は参照する側から参照先へ向かう。\n"
                "ラベルは属性の参照なら属性名、関係なら種類と多重度を表す。")
        for label in ("対象（多対一）", "蔵書番号"):
            if label == "蔵書番号":
                item["relationships"] = []
                item["attributes"][1]["reference"] = "DATA-BOOK-002"
            files = render_md.render_markdown(data)
            pages = self.run_routes(render_html.render_html(data), [route, "_data"])
            for key, path in ((route, "items/DATA-BOOK-001"), ("_data", "_project/data")):
                with self.subTest(label=label, key=key):
                    md = files[f"specs/markdown/{path}.md"]
                    self.assertIn(note, md)
                    self.assertIn(label, md.split("```mermaid\n")[1].split("```")[0])
                    self.assertIn(note, pages[key]["main"])
                    self.assertIn(label, self.assert_diagram_clearance(self.diagram_svg(pages[key])))

    def diagram_data(self):
        self.load_sample()
        self.run_cli("build")
        html = (self.specs / "spec.html").read_text()
        data = json.loads(html.split("const DATA = ", 1)[1].split(";\ntry", 1)[0])
        # HTMLには画像が埋め込まれているため、Markdownの画像参照は除く。
        for item in data["items"]:
            item.pop("screen_image", None)
        return data

    def test_state_transition_conditions(self):
        data = self.diagram_data()
        state = next(item for item in data["items"] if item["id"] == "STATE-BOOK-001")
        state["transitions"] = [
            {"from": "受付済み", "to": "受取可能", "trigger": "通知", "condition": condition}
            for condition in ("在庫あり", "予約済み", " 在庫あり ", None, "")
        ] + [{"from": "受取可能", "to": "受取済み", "trigger": "通知", "condition": "本人確認済み"}]
        expected = "通知（在庫あり）、通知（予約済み）、通知（条件なし）"
        files = render_md.render_markdown(data)
        diagram = files["specs/markdown/items/STATE-BOOK-001.md"].split("```mermaid\n")[1].split("```")[0]
        self.assertEqual(diagram.count("s1 --> s2:"), 1)
        self.assertIn("s1 --> s2: " + expected, diagram.replace("<br/>", ""))
        self.assertIn("s2 --> s3: 通知\n", diagram)
        page = self.run_routes(render_html.render_html(data), [state["id"]])[state["id"]]
        svg = self.diagram_svg(page)
        self.assertEqual(svg.count('marker-end="url(#arr)"'), 2)
        self.assertEqual(set(self.assert_diagram_clearance(svg)), {expected, "通知"})

    def test_merged_label_wraps_between_actions(self):
        data = self.diagram_data()
        start, end = [item for item in data["items"] if item["id"].startswith("SCR-")]
        actions = ["一" * 12, "検索、選択して進む", "三" * 8, "四" * 4]
        start["transitions"] = [{"to": end["id"], "on": name} for name in actions]
        end["transitions"] = []
        files = render_md.render_markdown(data)
        pages = self.run_routes(render_html.render_html(data), ["_screens", start["id"]])
        for route, path in (("_screens", "_project/screens"), (start["id"], "items/" + start["id"])):
            with self.subTest(route=route):
                diagram = files[f"specs/markdown/{path}.md"].split("```mermaid\n")[1].split("```")[0]
                self.assertIn("<br/>".join(name + "、" for name in actions[:-1]) + "<br/>" + actions[-1], diagram)
                svg = self.diagram_svg(pages[route])
                root = ElementTree.fromstring("<svg" + svg + "</svg>")
                self.assertEqual([t.text for t in root.findall("./text/tspan")],
                                 [actions[0] + "、", actions[1] + "、", actions[2] + "、", actions[3]])
                self.assert_diagram_clearance(svg)

    def test_converging_screen_labels_stay_near_arrows(self):
        data = self.diagram_data()
        first, second = [item for item in data["items"] if item["id"].startswith("SCR-")]
        target = {**second, "id": "SCR-BOOK-003", "title": "予約確認", "transitions": []}
        data["items"].append(target)
        actions = ["図書選択から予約確認へ進む", "検索結果から予約確認へ進む"]
        for screen, action in zip((first, second), actions):
            screen["transitions"] = [{"to": target["id"], "on": action}]
        pages = self.run_routes(render_html.render_html(data), ["_screens", target["id"]])
        for route, page in pages.items():
            with self.subTest(route=route):
                svg = self.diagram_svg(page)
                boxes = self.assert_diagram_clearance(svg)
                root = ElementTree.fromstring("<svg" + svg + "</svg>")
                arrows = root.findall("./path[@marker-end]")
                self.assertEqual(len(arrows), 2)
                for action, arrow in zip(actions, arrows):
                    sx, sy, _, _, _, _, ex, ey = map(float, re.findall(r"-?\d+(?:\.\d+)?", arrow.get("d")))
                    left, top, right, bottom = boxes[action]
                    t = ((top + bottom) / 2 - sy) / (ey - sy)
                    x = sx + (ex - sx) * t * t * (3 - 2 * t)
                    self.assertLessEqual(min(abs(left - x), abs(right - x)), 80)

    def test_screen_branch_and_reciprocal_labels(self):
        self.load_sample()
        self.run_cli("build")
        html = (self.specs / "spec.html").read_text()
        data = json.loads(html.split("const DATA = ", 1)[1].split(";\ntry", 1)[0])
        items = {item["id"]: item for item in data["items"]}
        start, left = items["SCR-BOOK-001"], items["SCR-BOOK-002"]
        right = {**left, "id": "SCR-BOOK-003", "title": "別の予約"}
        data["items"].append(right)

        def transitions(target, action):
            return [{"to": target["id"], "on": action + suffix}
                    for suffix in ("を選択して確認画面を開く", "を選択して内容を更新する")]

        start["transitions"] = transitions(left, "図書") + transitions(right, "雑誌")
        left["transitions"] = transitions(right, "雑誌へ変更") + transitions(start, "選択に戻る")
        right["transitions"] = transitions(left, "図書へ変更")
        pages = self.run_routes(render_html.render_html(data), ["_screens", left["id"]])
        for route, page in pages.items():
            with self.subTest(route=route):
                svg = self.diagram_svg(page)
                labels = self.assert_diagram_clearance(svg)
                self.assertEqual(len(labels), 5 if route == "_screens" else 4)
                self.assertIn("<tspan", svg)
                forward, reverse = (labels["、".join(tr["on"] for tr in rows[:2])]
                                    for rows in (left["transitions"], right["transitions"]))
                self.assertLess(forward[3], reverse[1])
                root = ElementTree.fromstring("<svg" + svg + "</svg>")
                centers = [float(r.get("y")) + float(r.get("height")) / 2
                           for r in root.iter("rect")]
                self.assertLess(forward[3], max(centers))
                self.assertGreater(reverse[1], max(centers))
                # 個別ページでは左右の並びが変わるため、実際の矢印の向きで対応付ける。
                for line in root.findall("./line"):
                    x1, y1, x2, y2 = (float(line.get(key)) for key in ("x1", "y1", "x2", "y2"))
                    box = forward if x1 < x2 else reverse
                    self.assertLessEqual(box[0], (x1 + x2) / 2)
                    self.assertGreaterEqual(box[2], (x1 + x2) / 2)
                    distance = (y1 + y2) / 2 - box[3] if x1 < x2 else box[1] - (y1 + y2) / 2
                    self.assertGreaterEqual(distance, 0)
                    self.assertLessEqual(distance, 30)
                self.assertEqual(len(root.findall("./line")), 2)

    def test_branch_labels_clear_arrows_without_return_routes(self):
        self.load_sample()
        self.run_cli("build")
        html = (self.specs / "spec.html").read_text()
        data = json.loads(html.split("const DATA = ", 1)[1].split(";\ntry", 1)[0])
        start, confirm = [item for item in data["items"] if item["id"].startswith("SCR-")]
        search = {**confirm, "id": "SCR-BOOK-003", "title": "図書検索", "transitions": []}
        data["items"].append(search)
        confirm.update(title="予約確認", transitions=[])
        start.update(title="図書選択", transitions=[
            {"to": confirm["id"], "on": "予約（新規）"},
            {"to": confirm["id"], "on": "予約（変更）"},
            {"to": search["id"], "on": "検索に戻る"},
        ])
        pages = self.run_routes(render_html.render_html(data), ["_screens", start["id"]])
        for route, page in pages.items():
            with self.subTest(route=route):
                svg = self.diagram_svg(page)
                labels = self.assert_diagram_clearance(svg)
                self.assertEqual(set(labels), {"予約（新規）、予約（変更）", "検索に戻る"})
                root = ElementTree.fromstring("<svg" + svg + "</svg>")
                arrows = root.findall("./path[@marker-end]")
                self.assertEqual(len(arrows), 2)
                tops = sorted({float(rect.get("y")) for rect in root.iter("rect")})
                self.assertGreater(tops[1] - tops[0] - 46, 36 + 24)
                for arrow in arrows:
                    self.assertIsNone(arrow.get("stroke-dasharray"))
                    coords = list(map(float, re.findall(r"-?\d+(?:\.\d+)?", arrow.get("d"))))
                    # 前進矢印は高さに比例して進む。ラベルの上下端での
                    # x座標から、単調な曲線が横幅に入り込むかを調べる。
                    sx, sy, _, _, _, _, ex, ey = coords
                    for left, top, right, bottom in labels.values():
                        self.assertTrue(sy < top < bottom < ey)
                        xs = []
                        for y in (top, bottom):
                            t = (y - sy) / (ey - sy)
                            xs.append(sx + (ex - sx) * t * t * (3 - 2 * t))
                        self.assertTrue(max(xs) < left or min(xs) > right, (xs, left, right))

    def test_merged_return_labels_clear_adjacent_arrows(self):
        self.load_sample()
        self.run_cli("build")
        html = (self.specs / "spec.html").read_text()
        data = json.loads(html.split("const DATA = ", 1)[1].split(";\ntry", 1)[0])
        start, middle = [item for item in data["items"] if item["id"].startswith("SCR-")]
        end = {**middle, "id": "SCR-BOOK-003", "title": "完了"}
        data["items"].append(end)
        middle["transitions"] = [{"to": end["id"], "on": "確定"}]
        end["transitions"] = [{"to": start["id"], "on": "最初に戻る"}] + [
            {"to": middle["id"], "on": name} for name in ("予約内容を変更", "確認画面に戻る")]
        page = self.run_routes(render_html.render_html(data), ["_screens"])["_screens"]
        svg = self.diagram_svg(page)
        labels = self.assert_diagram_clearance(svg)
        root = ElementTree.fromstring("<svg" + svg + "</svg>")
        lanes = []
        for path in root.findall("./path[@stroke-dasharray]"):
            # 戻り経路の縦線は、右端の2つの曲線の間にある。
            points = list(map(float, re.findall(r"-?\d+(?:\.\d+)?", path.get("d"))))
            lanes.append(max(points[::2]))
        self.assertEqual(len(lanes), 2)
        box = labels["予約内容を変更、確認画面に戻る"]
        self.assertLess(min(lanes), box[0])
        self.assertLess(box[2], max(lanes))

    def test_branch_labels_clear_three_return_routes(self):
        self.load_sample()
        self.run_cli("build")
        html = (self.specs / "spec.html").read_text()
        data = json.loads(html.split("const DATA = ", 1)[1].split(";\ntry", 1)[0])
        start, first = [item for item in data["items"] if item["id"].startswith("SCR-")]
        branches = [first]
        for number in (3, 4):
            branch = {**first, "id": f"SCR-BOOK-{number:03}", "title": f"分岐{number}"}
            data["items"].append(branch)
            branches.append(branch)
        start["transitions"] = []
        captions = []
        for i, branch in enumerate(branches):
            actions = [f"分岐{i}の{action}" for action in ("選択", "確認", "変更")]
            captions.append("、".join(actions))
            start["transitions"].extend({"to": branch["id"], "on": action} for action in actions)
            branch["transitions"] = [{"to": start["id"], "on": f"分岐{i}から戻る"}]
        pages = self.run_routes(render_html.render_html(data), ["_screens", start["id"]])
        for route, page in pages.items():
            with self.subTest(route=route):
                svg = self.diagram_svg(page)
                labels = self.assert_diagram_clearance(svg)
                root = ElementTree.fromstring("<svg" + svg + "</svg>")
                returns = root.findall("./path[@stroke-dasharray]")
                self.assertEqual(len(returns), 3)
                # 入口側の水平区間の高さを、実際の破線の末尾から取得する。
                return_y = max(float(path.get("d").split(" Q ")[-1].split()[1]) for path in returns)
                next_top = max(float(rect.get("y")) for rect in root.iter("rect"))
                for caption in captions:
                    box = labels[caption]
                    self.assertGreater(box[1], return_y)
                    self.assertLess(box[3], next_top)

    def test_overlapping_side_labels_expand_layer_gap(self):
        self.load_sample()
        self.run_cli("build")
        html = (self.specs / "spec.html").read_text()
        data = json.loads(html.split("const DATA = ", 1)[1].split(";\ntry", 1)[0])
        screens = [item for item in data["items"] if item["id"].startswith("SCR-")]
        start, first = screens
        branches = [first]
        for number in range(3, 6):
            branch = {**first, "id": f"SCR-BOOK-{number:03}", "title": f"分岐{number}"}
            data["items"].append(branch)
            branches.append(branch)
        start["transitions"] = [{"to": branch["id"], "on": f"分岐{i}"}
                                for i, branch in enumerate(branches)]
        for branch in branches:
            branch["transitions"] = []
        for i, target in enumerate((branches[3], branches[2])):
            branches[i]["transitions"] = [{"to": target["id"], "on": f"切替{i}" + "操作" * 31}]
        page = self.run_routes(render_html.render_html(data), ["_screens"])["_screens"]
        svg = self.diagram_svg(page)
        labels = self.assert_diagram_clearance(svg)
        root = ElementTree.fromstring("<svg" + svg + "</svg>")
        tops = sorted({float(rect.get("y")) for rect in root.iter("rect")})
        self.assertEqual(len(tops), 2)
        self.assertGreater(tops[1] - tops[0] - 46, 58 + 60 + 96)
        for branch in branches[:2]:
            box = labels[branch["transitions"][0]["on"]]
            self.assertGreater(box[1], tops[0] + 46)
            self.assertLess(box[3], tops[1])

    def test_long_diagram_labels(self):
        self.load_sample()
        path = self.sources / "items/SCR-BOOK-001.yaml"
        screen = self.read(path)
        label = '確認|";:<&>＃' + "長い操作名" * 8
        screen["actions"].append({"action": label, "destination": "SCR-BOOK-002"})
        self.write(path, screen)
        self.run_cli("build")
        diagram = (self.specs / "markdown/_project/screens.md").read_text().split("```mermaid\n")[1].split("```")[0]
        self.assertIn("<br/>", diagram)
        self.assertIn("#124;#34;#59;#58;#60;#38;#62;", diagram.replace("<br/>", ""))
        self.assertEqual(diagram.count("-->"), 2)
        pages = self.run_routes((self.specs / "spec.html").read_text(), ["_screens"])
        svg = self.diagram_svg(pages["_screens"])
        root = ElementTree.fromstring("<svg" + svg + "</svg>")
        self.assert_diagram_clearance(svg)
        self.assertEqual(svg.count('marker-end="url(#arr)"'), 2)
        self.assertIn("予約（受付成功）、" + label, "".join(root.itertext()))
        self.assertIn("<tspan", svg)
        overview = ElementTree.parse(self.specs / "markdown/_project/assets/overview.svg")
        self.assertIn("予約、" + label, "".join(overview.getroot().itertext()).replace("\n", ""))

    def test_sample_packs_rendering(self):
        self.load_sample()
        items = self.sources / "items"
        # 同名の画面、行順を飛ばす次手順、参加者2件
        scr2 = self.read(items / "SCR-BOOK-002.yaml")
        self.write(items / "SCR-BOOK-002.yaml", {**scr2, "title": "図書選択"})
        flow = self.read(items / "FLOW-BOOK-001.yaml")
        flow["steps"] = [
            flow["steps"][0],
            {"id": "middle", "actor": "利用者", "action": "途中を確認する"},
            flow["steps"][1],
        ]
        self.write(items / "FLOW-BOOK-001.yaml", flow)
        interface = self.read(items / "IF-BOOK-001.yaml")
        interface["participants"].append(
            {"system": "監査サービス", "role": "記録先"})
        self.write(items / "IF-BOOK-001.yaml", interface)
        systems = self.read(self.sources / "external_systems.yaml")
        systems["systems"].append(
            {"name": "監査サービス", "purpose": "監査記録", "contact": "監査窓口"})
        self.write(self.sources / "external_systems.yaml", systems)
        # 任意の値と、表・リンクを壊す文字
        params = self.read(self.sources / "params.yaml")
        params["parameters"][0]["value"] = {"上限": 3, "有効": True}
        params["parameters"].append(
            {"name": "通知可否", "value": False,
             "description": "a|b\n[c](d)"})
        self.write(self.sources / "params.yaml", params)
        design = self.read(self.sources / "design.yaml")
        design["tokens"][0]["value"] = ["#125C43", True]
        self.write(self.sources / "design.yaml", design)
        req = self.read(items / "REQ-BOOK-001.yaml")
        req["title"] = "図書|予約[確認](x)"
        req["description"] = "図書を|予約する[確認](x)。\n次の行。"
        self.write(items / "REQ-BOOK-001.yaml", req)
        job = self.read(items / "JOB-BOOK-001.yaml")
        job["schedule"] = "毎朝|9時[通知](x)"
        self.write(items / "JOB-BOOK-001.yaml", job)
        glossary = self.read(self.sources / "glossary.yaml")
        glossary["terms"][0]["definition"] = "保管|すること\n[定義](x)"
        self.write(self.sources / "glossary.yaml", glossary)

        self.run_cli("validate")
        self.run_cli("build")
        md = lambda path: (self.specs / path).read_text(encoding="utf-8")
        html = md("spec.html")
        payload = json.loads(
            html.split("const DATA = ", 1)[1].split(";\ntry", 1)[0])

        # 権限マトリクス: 見出しは役割名、セルは可否と操作と条件
        perm = md("markdown/items/PERM-BOOK-001.md")
        self.assertIn("| 対象 | 利用者 |", perm)
        self.assertIn("許可（照会）（本人の予約）", perm)
        self.assertNotIn("{'name'", perm)

        # カレンダー1件でも展開され、使っている項目にも出る
        job_md = md("markdown/items/JOB-BOOK-001.md")
        self.assertIn("## カレンダー", job_md)
        self.assertIn("Asia/Tokyo", job_md)
        self.assertIn("火曜日から日曜日まで", job_md)
        calendars = md("markdown/_project/registry-calendars.md")
        self.assertIn("受取通知（JOB-BOOK-001）", calendars)
        self.assertNotIn("calendar_ref", html)
        job_data = next(i for i in payload["items"]
                        if i["id"] == "JOB-BOOK-001")
        self.assertEqual(job_data["uses_calendars"], ["開館日"])

        # 登録簿写像: 3.00の欄名と意味、旧欄の空欄列なし、任意値の整形
        metrics = md("markdown/_project/registry-metrics.md")
        self.assertIn("| 名前 | 単位 | 集計方法 | 計測元 |", metrics)
        self.assertIn("95パーセンタイル", metrics)
        self.assertNotIn("発火条件", metrics)
        for path in (self.specs / "markdown/_project").glob("registry-*.md"):
            page = path.read_text(encoding="utf-8")
            header = next(line for line in page.splitlines()
                          if line.startswith("| ") and "状態" in line)
            for legacy_column in ("HTTP状態", "保持期間", "監査", "件名",
                                  "埋め込み項目", "業務上の意味", "属性",
                                  "重複時の数え方", "提供組織", "責任部署",
                                  "利用状態", "契約・SLA参照", "適用開始",
                                  "適用終了", "休日の定義", "例外・特別日程"):
                self.assertNotIn(legacy_column, header, path.name)
            self.assertNotIn("True", page, path.name)
            self.assertNotIn("False", page, path.name)
        params_md = md("markdown/_project/registry-params.md")
        self.assertIn("上限: 3、有効: はい", params_md)
        self.assertIn('"></a>通知可否 | いいえ |', params_md)
        self.assertIn("#125C43、はい",
                      md("markdown/_project/registry-design.md"))

        # Markdownのエスケープ: 改行・|・角括弧で表とリンクが壊れない
        index = md("spec.md")
        self.assertIn("図書\\|予約\\[確認\\](x)（REQ-BOOK-001）", index)
        self.assertIn("図書を｜予約する\\[確認\\](x)。", index)
        self.assertIn("| スケジュール | 毎朝｜9時\\[通知\\](x) |", job_md)
        self.assertIn("保管｜すること<br>\\[定義\\](x)",
                      md("markdown/_project/registry-glossary.md"))
        self.assertIn("a｜b<br>\\[c\\](d)", params_md)
        for line in index.splitlines():
            if line.startswith("|") and "REQ-BOOK-001" in line:
                self.assertTrue(line.endswith("|"), line)

        # 図の節点と矢印（Markdown側）
        nodes, edges = mermaid_edges(md("markdown/_project/screens.md"))
        self.assertEqual(nodes, {"図書選択（SCR-BOOK-001）",
                                 "図書選択（SCR-BOOK-002）"})
        self.assertEqual(len(edges), 2)
        nodes, edges = mermaid_edges(md("markdown/items/FLOW-BOOK-001.md"))
        self.assertEqual(
            {(f, t) for f, t, _ in edges},
            {("select 予約する", "confirm 番号を確認する"),
             ("select 予約する", "終了"),
             ("middle 途中を確認する", "confirm 番号を確認する")})
        nodes, edges = mermaid_edges(md("markdown/items/IF-BOOK-001.md"))
        self.assertEqual(
            {(t, label) for _, t, label in edges},
            {("配信サービス", "送信先"), ("監査サービス", "記録先")})
        nodes, edges = mermaid_edges(md("markdown/items/DATA-BOOK-002.md"))
        self.assertIn(("予約（DATA-BOOK-001）", "蔵書（DATA-BOOK-002）",
                       "対象（多対一）"), edges)
        graph_md = md("markdown/_project/graph.md")
        self.assertIn("カレンダー登録簿：開館日", graph_md)
        matrix_diagram = md("markdown/_project/matrix.md").split(
            "## 繋がり図", 1)[1]
        self.assertNotIn("カレンダー登録簿", matrix_diagram)

        # JSルートのスモークテスト（登録簿ページ含む全ルート）
        routes = ["", "_project", "_digest", "_matrix", "_graph",
                  "_screens", "_data", "_jobs", "_open-questions",
                  "_changes"]
        routes += [f"_changes/{c['stem']}" for c in payload["changes"]]
        for name, data in payload["registries"].items():
            routes.append(f"_registry/{name}")
            section = next(iter(data.values()))
            if section:
                key = next(iter(section[0].values()))
                routes.append(f"_registry/{name}/{key}")
        for item in payload["items"]:
            routes.append(item["id"])
            routes.append(f"{item['id']}/description")
        pages = self.run_routes(html, routes)
        self.assert_no_empty_tables(
            {str(p): p.read_text() for p in self.specs.rglob("*.md")}, pages)
        for route in routes:
            self.assertTrue(pages[route]["main"], route)
        self.assertIn(">confirm 番号を確認する</text>", self.diagram_svg(pages["FLOW-BOOK-001"]))
        registry = pages["_registry/calendars"]["main"]
        self.assertIn("使っている項目", registry)
        self.assertIn("受取通知（JOB-BOOK-001）", registry)
        self.assertIn("営業日の規則", registry)
        params_page = pages["_registry/params"]["main"]
        self.assertIn("上限", params_page)
        self.assertIn("はい", params_page)
        self.assertIn("いいえ", params_page)
        # 繋がり図は登録簿を含み、対応表は項目同士だけ
        self.assertIn('data-node="calendars:開館日"', pages["_graph"]["graph"])
        self.assertIn('data-node="REQ-BOOK-001"', pages["_graph"]["graph"])
        self.assertNotIn("calendars:開館日", pages["_matrix"]["graph"])
        self.assertIn('data-node="REQ-BOOK-001"', pages["_matrix"]["graph"])
        # 図の節点と矢印（HTML側）
        screens = pages["_screens"]["main"]
        self.assertIn("（SCR-BOOK-001）", screens)
        self.assertIn("（SCR-BOOK-002）", screens)
        flow_page = self.diagram_svg(pages["FLOW-BOOK-001"])
        self.assertEqual(flow_page.count('marker-end="url(#arr)"'), 3)
        for label in ("select", "middle", "confirm", "受付成功", "受付失敗", "終了"):
            self.assertIn(label, flow_page)
        view = re.search(r'viewBox="([-\d.]+) ([-\d.]+) ([\d.]+) ([\d.]+)"',
                         flow_page)
        min_x, width = float(view.group(1)), float(view.group(3))
        for x in re.findall(r'<text x="([-\d.]+)"', flow_page):
            self.assertTrue(min_x <= float(x) <= min_x + width, x)
        interface_page = pages["IF-BOOK-001"]["main"]
        for label in ("配信サービス", "監査サービス", "送信先", "記録先"):
            self.assertIn(label, interface_page)
        self.assertIn("DATA-BOOK-001", pages["DATA-BOOK-002"]["main"])

    def test_bracket_title_cell_text_and_list_bool(self):
        # レビュー2回目: 角括弧入りの題名リンク（単一Markdown）、
        # 表セル内の文章の誤認、登録簿一覧内の真偽値表示
        self.load_sample()
        items = self.sources / "items"
        req = self.read(items / "REQ-BOOK-001.yaml")
        req["title"] = "予約[確認]する"
        req["description"] = (
            "[手順](guide.md) と [案内](#guide) と "
            '<a id="guide"></a> <br> 次の文。')
        self.write(items / "REQ-BOOK-001.yaml", req)
        glossary = self.read(self.sources / "glossary.yaml")
        glossary["terms"][0]["definition"] = "[手順](guide.md) を読む。"
        self.write(self.sources / "glossary.yaml", glossary)
        design = self.read(self.sources / "design.yaml")
        design["tokens"][0]["value"] = [True, False]
        self.write(self.sources / "design.yaml", design)
        params = self.read(self.sources / "params.yaml")
        params["parameters"][0]["value"] = [True, False]
        self.write(self.sources / "params.yaml", params)

        self.run_cli("validate")
        self.run_cli("build")
        md = lambda path: (self.specs / path).read_text(encoding="utf-8")
        index = md("spec.md")
        # 生成リンクは保ち、セル内の文章はリンク・アンカーにしない
        self.assertIn(
            "[予約\\[確認\\]する（REQ-BOOK-001）]"
            "(markdown/items/REQ-BOOK-001.md)", index)
        self.assertIn("[プロジェクト概要](markdown/_project/project.md)",
                      index)
        self.assertIn("\\[手順\\](guide.md)", index)
        self.assertIn("\\[案内\\](#guide)", index)
        self.assertIn('\\<a id="guide"\\>\\</a\\> \\<br\\>', index)
        self.assertNotIn("[手順](guide.md)", index)
        self.assertNotIn("[案内](#guide)", index)
        self.assertNotIn('<a id="guide"></a>', index)
        glossary_md = md("markdown/_project/registry-glossary.md")
        self.assertIn("\\[手順\\](guide.md)", glossary_md)
        self.assertNotIn("[手順](guide.md)", glossary_md)
        # 登録簿のアンカーと使っている項目の生成リンクは保つ
        self.assertIn('"></a>取り置き', glossary_md)

        # 承認依頼詳細（単一Markdown）でも題名リンクが壊れない
        project = Project(self.root)
        project.configure()
        project.load()
        files = build_lib.render(
            project, "rev", [], scope={"REQ-BOOK-001"})
        single = files["specs/spec.md"]
        self.assertIn(
            "[予約\\[確認\\]する（REQ-BOOK-001）](#予約確認する)", single)
        self.assertIn("\\[手順\\](guide.md)", single)
        self.assertNotIn("[手順](guide.md)", single)
        self.assertNotIn("[案内](#guide)", single)

        # HTML登録簿ページの一覧内の真偽値は「はい／いいえ」
        pages = self.run_routes(
            md("spec.html"), ["_registry/design", "_registry/params"])
        for route in ("_registry/design", "_registry/params"):
            page = pages[route]["main"]
            self.assertIn("はい", page, route)
            self.assertIn("いいえ", page, route)
            self.assertNotIn(">true<", page, route)
            self.assertNotIn(">false<", page, route)

    def assert_no_internal_details(self, text, request_id):
        self.assertNotIn(request_id, text)
        self.assertNotRegex(text, r"(?i)[0-9a-f]{64}")
        self.assertNotRegex(text, r"(?<!:)\bempty\b|references/|--request-id|tora (?:approve|withdraw|request)|"
                                  r"specs/\.tora/|review_prep|生成元の仕様リビジョン|変更単位の仕様リビジョン")

    def test_generated_pages_show_reader_guidance_without_internal_details(self):
        self.sample()
        shown = self.request()["record"]
        result = self.run_cli("build")
        for command in ("status", "next"):
            actions = self.run_cli(command)["changes"][0]["next_actions"]
            self.assertIn(shown["request_id"], " ".join(actions))
        for path in result["files"]:
            with self.subTest(path=path):
                self.assert_no_internal_details((self.root / path).read_text(), shown["request_id"])
        html = (self.specs / "spec.html").read_text()
        payload = json.JSONDecoder().raw_decode(html.split("const DATA = ", 1)[1])[0]
        self.assertNotRegex(json.dumps(payload),
                            r'"(?:request_id|revision|base_revision|next_actions|withdrawal_digest)"')
        agreed = payload["digest"]["decisions"]["agreed"]
        self.assertTrue(agreed)
        for row in agreed:
            self.assertNotIn("label", row)
        for change in payload["changes"]:
            self.assertNotIn("phase", change)
        pages = self.run_routes(html, ["_digest", "_changes", "_changes/count", "SPEC-COUNT-001"])
        self.assertIn('data-label="工程">承認</td>', pages["_changes"]["main"])
        for row in agreed:
            self.assertIn(row["text"], pages["_digest"]["main"])
        markdown = self.specs / "markdown"
        item = (markdown / "items/SPEC-COUNT-001.md").read_text()
        self.assertTrue(item.startswith("<!-- TORA build -->\n\n# "))
        self.assertIn("| 工程 | 承認 |", item)
        for text in (item, pages["SPEC-COUNT-001"]["main"]):
            for label in ("SPEC-COUNT-001", "承認待ち", "工程", "R1", "R2"):
                self.assertIn(label, text)
        digest = (markdown / "_project/digest.md").read_text()
        detail = (markdown / "changes/change-count.md").read_text()
        for text in (digest, detail, pages["_digest"]["main"], pages["_changes/count"]["main"]):
            self.assertIn("提示された版の差分と詳細を確認し、承認するか判断してください。", text)
        self.assertIn("## 基準リビジョン\n\nなし", detail)
        self.assertIn('<h3>基準リビジョン</h3><p class="body">なし</p>', pages["_changes/count"]["main"])
        for digest in (digest, pages["_digest"]["main"]):
            self.assertIn("提示された内容に承認が記録され、実装へ進みます。", digest)
            self.assertNotIn("依頼IDと提示された", digest)
            table = digest.split("承認対象と影響範囲")[1].split("承認するとどうなるか")[0]
            self.assertNotIn("仕様リビジョン", table)
            for label in ("承認済みあり", "接続あり・承認未確認", "未承認のみ", "削除済みのみ", "TEST未接続"):
                self.assertIn(label + "　", digest)

    def test_coverage_without_approval_history_in_markdown_and_html(self):
        self.load_sample()
        self.run_cli("build")
        html = (self.specs / "spec.html").read_text()
        pages = self.run_routes(html, ["_digest", "_matrix", "TEST-BOOK-001"])
        project = self.specs / "markdown/_project"
        label = "接続あり・承認未確認"
        matrix = (project / "matrix.md").read_text()
        count = matrix.count(f"| {label} |")
        self.assertGreater(count, 0)
        self.assertNotIn("| 承認済みあり |", matrix)
        for text in (matrix, pages["_matrix"]["main"]):
            self.assertIn("変更対象外のテストや、取り下げた変更の対象だったテストがあり、承認は確認できていません。", text)
        self.assertIn(f'data-label="到達区分">{label}', pages["_matrix"]["main"])
        self.assertNotIn('data-label="到達区分">承認済みあり', pages["_matrix"]["main"])
        digest = (project / "digest.md").read_text()
        self.assertIn(f"| テストはあるが承認が未確認の項目 | {count}件 |", digest)
        self.assertIn("| 承認済みのテストがある項目 | 0件 |", digest)
        self.assertIn(f"{label} {count}件", pages["_digest"]["main"])
        self.assertIn("承認済みあり 0件", pages["_digest"]["main"])
        self.assertNotRegex(pages["TEST-BOOK-001"]["main"], r'class="badge approved"><svg .*?</svg>変更対象外')

    def test_preserved_behaviors_in_digest_detail_and_withdrawal(self):
        self.sample()
        behavior = "空文字を送信したときは、文字数0と表示する。"
        self.write(self.change, {**self.read(self.change),
                                 "preserved_behaviors": [behavior]})
        shown = self.request()["record"]
        self.run_cli("build")
        pages = self.run_routes((self.specs / "spec.html").read_text(),
                                ["_digest", "_changes/count"])
        project = self.specs / "markdown/_project"
        for content in ((project / "digest.md").read_text(), pages["_digest"]["main"],
                        (self.specs / "markdown/changes/change-count.md").read_text(),
                        pages["_changes/count"]["main"]):
            self.assertIn("変えない振る舞い", content)
            self.assertIn(behavior, content)
        self.run_cli("withdraw", "count", "--request-id", shown["request_id"],
                     "--actor", "依頼者", "--reason", "条件を見直す")
        self.write(self.change, {**self.read(self.change),
                                 "preserved_behaviors": ["取り下げ後に書き換えた振る舞い。"]})
        self.run_cli("build")
        pages = self.run_routes((self.specs / "spec.html").read_text(),
                                ["_changes/count"])
        for detail in ((self.specs / "markdown/changes/change-count.md").read_text(),
                       pages["_changes/count"]["main"]):
            self.assertIn(behavior, detail)
            self.assertNotIn("取り下げ後に書き換えた振る舞い。", detail)

    def test_route_in_digest_detail_and_withdrawal(self):
        self.sample()
        route = {"mode": "light", "actor": "依頼者",
                 "reason": "対象が1項目で、表示文言だけの変更のため"}
        self.write(self.change, {**self.read(self.change), "route": route})
        shown = self.request()["record"]
        self.run_cli("build")
        pages = self.run_routes((self.specs / "spec.html").read_text(),
                                ["_digest", "_changes/count"])
        project = self.specs / "markdown/_project"
        for content in ((project / "digest.md").read_text(), pages["_digest"]["main"],
                        (self.specs / "markdown/changes/change-count.md").read_text(),
                        pages["_changes/count"]["main"]):
            self.assertIn("工程の重さ", content)
            self.assertIn("軽量", content)
            self.assertIn(route["reason"], content)
        self.run_cli("withdraw", "count", "--request-id", shown["request_id"],
                     "--actor", "依頼者", "--reason", "条件を見直す")
        self.write(self.change, {**self.read(self.change),
                                 "route": {"mode": "standard", "actor": "依頼者",
                                           "reason": "取り下げ後に書き換えた理由"}})
        self.run_cli("build")
        pages = self.run_routes((self.specs / "spec.html").read_text(),
                                ["_changes/count"])
        for detail in ((self.specs / "markdown/changes/change-count.md").read_text(),
                       pages["_changes/count"]["main"]):
            self.assertIn(route["reason"], detail)
            self.assertNotIn("取り下げ後に書き換えた理由", detail)
        self.assertEqual(self.run_cli("status")["route"], route)
        self.assertEqual(self.run_cli("next")["route"], route)
        human = self.run_cli("status", human=True)
        self.assertIn("工程の重さ　軽量ルート", human)
        self.assertNotIn("取り下げ後に書き換えた理由", human)
        # 通常経路では保存済み正本の警告は出ない。
        for command in ("status", "next"):
            warnings = self.run_cli(command)["warnings"]
            self.assertNotIn("保存済み正本を読めないため", str(warnings))
        snapshot = self.specs / ".tora/revisions" / f"{shown['revision']}.json"
        snapshot.unlink()
        # 正本が読めないときは、statusでもnextでも警告がちょうど1件出る。
        for command in ("status", "next"):
            warnings = [warning for warning in self.run_cli(command)["warnings"]
                        if "保存済み正本を読めないため" in str(warning)]
            self.assertEqual(len(warnings), 1, command)

    def test_withdrawn_change_in_history_only(self):
        self.sample()
        shown = self.request()["record"]
        self.approve(shown)
        self.run_cli("withdraw", "count", "--request-id", shown["request_id"],
                     "--actor", "依頼者", "--reason", "要件を見直す")
        self.run_cli("build")
        pages = self.run_routes((self.specs / "spec.html").read_text(),
                                ["_digest", "_changes", "_changes/count", "_matrix",
                                 "REQ-COUNT-001", "_registry/glossary", ""])
        project = self.specs / "markdown/_project"
        state = "取り下げた変更の対象"
        for text in ((self.specs / "markdown/items/REQ-COUNT-001.md").read_text(),
                     (project / "registry-glossary.md").read_text(),
                     pages["REQ-COUNT-001"]["main"], pages["_registry/glossary"]["main"]):
            self.assertIn(state, text)
            self.assertNotIn("変更対象外", text)
        self.assertIn(f'<option value="{state}">{state}</option>', pages[""]["statusOptions"])
        for changes in ((project / "changes.md").read_text(), pages["_changes"]["main"]):
            self.assertIn("取り下げ", changes)
        markdown_detail = (self.specs / "markdown/changes/change-count.md").read_text()
        html_detail = pages["_changes/count"]["main"]
        for detail in (markdown_detail, html_detail):
            self.assertIn("要件を見直す", detail)
            self.assert_no_internal_details(detail, shown["request_id"])
            self.assertIn("変更の種類", detail)
            self.assertIn("新規", detail)
        self.assert_no_internal_details((self.specs / "spec.html").read_text(), shown["request_id"])
        for action in self.generated_actions():
            self.assertNotIn("count", action)
        self.assertIn("## 変更の種類\n\n新規", markdown_detail)
        self.assertIn("<h3>変更の種類</h3>", html_detail)
        self.assertIn("## 取り下げ", markdown_detail)
        self.assertIn("| 取り下げの判断者 | 依頼者 |", markdown_detail)
        self.assertIn("| 取り下げ理由 | 要件を見直す |", markdown_detail)
        self.assertRegex(markdown_detail, r"\| 取り下げ日時 \| [^|]+ \|")
        self.assertLess(markdown_detail.index("## 取り下げ"),
                        markdown_detail.index("## 変更対象"))
        self.assertIn("<h3>取り下げ</h3>", html_detail)
        self.assertIn("取り下げの判断者　依頼者", html_detail)
        self.assertIn("取り下げ理由　要件を見直す", html_detail)
        self.assertRegex(html_detail, r"取り下げ日時　[^<]+")
        self.assertLess(html_detail.index("<h3>取り下げ</h3>"),
                        html_detail.index("<h3>変更対象</h3>"))
        for digest in ((project / "digest.md").read_text(), pages["_digest"]["main"]):
            self.assert_waiting_count(digest, 0)
            self.assertIn("接続あり・承認未確認", digest)
        self.assertIn("| 承認済みのテストがある項目 | 0件 |", (project / "digest.md").read_text())
        self.assertIn("承認済みあり 0件", pages["_digest"]["main"])

        matrix = (project / "matrix.md").read_text().split("## 直接の参照", 1)[0]
        rows = [line.split(" | ") for line in matrix.splitlines() if line.startswith("| ")]
        matches = [row for row in rows if f"](../items/{REQ}.md)" in row[0]]
        self.assertEqual(len(matches), 1)
        self.assertEqual(matches[0][1], "接続あり・承認未確認")
        self.assertIn(f"](../items/{TEST}.md)", matches[0][2])

        matrix_html = pages["_matrix"]["main"].split("<h3>直接の参照</h3>", 1)[0]
        rows_html = re.findall(r"<tr>(.*?)</tr>", matrix_html, re.DOTALL)
        matches_html = [row for row in rows_html if f'<td data-label="項目"><a href="#{REQ}">' in row]
        self.assertEqual(len(matches_html), 1)
        self.assertIn('<td data-label="到達区分">接続あり・承認未確認</td>', matches_html[0])
        self.assertIn(f'<td data-label="TEST"><a href="#{TEST}">', matches_html[0])

    def test_withdrawn_update_keeps_completed_item_state(self):
        revision = self.sample()["revision"]
        semantic = self.start_verification(revision)
        self.append(*({**semantic, "target": target} for target in self.run_cli("status")["semantic_targets"]))
        self.complete()
        base = self.run_cli("build")["project_revision"]
        change = self.read(self.change)
        path = self.change.with_name("update.yaml")
        self.write(path, {**change, "id": "update", "kind": "change", "base_revision": base,
                          "targets": {"add": [], "update": [TEST], "delete": []},
                          "records": change["records"][:1]})
        test = self.req.with_name(f"{TEST}.yaml")
        original = self.read(test)
        self.write(test, {**original, "title": "変更するテスト"})
        unit = next(u for u in self.run_cli("status")["changes"] if u["id"] == "update")
        self.write(path, {**self.read(path), "records": change["records"][:1] + [self.review(unit["revision"])]})
        shown = self.run_cli("request", "update")["record"]
        self.run_cli("withdraw", "update", "--request-id", shown["request_id"],
                     "--actor", "依頼者", "--reason", "変更を見送る")
        self.write(test, original)
        self.run_cli("build")
        item = (self.specs / f"markdown/items/{TEST}.md").read_text()
        self.assertIn("状態 | 完了 |", item)
        self.assertNotIn("取り下げた変更の対象", item)

    def test_withdrawn_acceptance_uses_latest_presented_proposal(self):
        self.sample()
        change = self.read(self.change)
        change["targets"]["add"] = ["POL-COUNT-001"]
        self.write(self.change, change)
        self.defer_impacts(self.run_cli("status"))
        self.request()
        proposal = "提示した受入条件"
        self.write(self.change, {**self.read(self.change), "proposal": proposal})
        self.defer_impacts(self.run_cli("status"))
        shown = self.request()["record"]
        self.write(self.change, {**self.read(self.change), "proposal": "提示後に変更した条件"})
        self.run_cli("withdraw", "count", "--request-id", shown["request_id"],
                     "--actor", "依頼者", "--reason", "条件を見直す")
        self.run_cli("build")
        pages = self.run_routes((self.specs / "spec.html").read_text(), ["_changes/count"])
        for detail in ((self.specs / "markdown/changes/change-count.md").read_text(), pages["_changes/count"]["main"]):
            self.assertNotIn(shown["revision"], detail)
            self.assertIn("受入条件（変更提案）", detail)
            self.assertIn(proposal, detail)
            self.assertNotIn("提示後に変更した条件", detail)
            self.assertNotIn(change["proposal"], detail)

    def test_coverage_in_approval_scope(self):
        # 対象と上流だけの範囲でも、範囲外の既存TESTで接続を判定する
        self.sample()
        project = Project(self.root)
        project.configure()
        project.load()
        scope = {"REQ-COUNT-001", "SPEC-COUNT-001"}
        data = legacy.convert(project, "rev", [], scope=scope)
        rows = {row["id"]: row for row in data["coverage"]}
        for ident in scope:
            self.assertEqual(rows[ident]["state"], "接続あり", ident)
            self.assertEqual([t["id"] for t in rows[ident]["tests"]],
                             ["TEST-COUNT-001"])
        files = build_lib.render(project, "rev", [], scope=scope)
        self.assertIn("接続あり", files["specs/spec.md"])
        self.assertIn("空文字と絵文字の確認（TEST-COUNT-001）",
                      files["specs/spec.md"])
        pages = self.run_routes(files["specs/spec.html"], ["_matrix"])
        self.assertIn("接続あり", pages["_matrix"]["main"])
        for text in (files["specs/spec.md"], pages["_matrix"]["main"]):
            self.assertIn("対象範囲外も含めてテストにつながる項目です。", text)
        self.assertIn("空文字と絵文字の確認（TEST-COUNT-001）",
                      pages["_matrix"]["main"])

    def test_graph_without_requirement(self):
        # 要件が無くても、関係があれば繋がり図が出る
        spec = {"id": "SPEC-X-001", "type": "specification", "title": "仕様",
                "domain": "X", "status": "提示中", "state_labels": ["提示中"],
                "description": "説明。", "rationale": "理由。",
                "links": {"upstream": [], "downstream": []},
                "uses_params": ["上限"]}
        data = {
            "revision": "rev", "single": False, "items": [spec],
            "registries": {"params": {"parameters": [
                {"name": "上限", "value": True}]}},
            "registry_meta": {"params": {
                "上限": {"state": "提示中", "users": ["SPEC-X-001"]}}},
            "project": {
                "project": {"title": "仕様書", "purpose": "目的",
                            "scope": "範囲"},
                "domains": [], "packs": [], "counts": {},
                "requirements": [], "statuses": ["提示中"],
                "id_rules": {"format": "", "types": []},
                "review_policy": {"audience": "public"},
                "revision": "rev"},
            "changes": [], "digest": {},
            "coverage": [{"id": "SPEC-X-001", "state": "接続あり",
                          "tests": [{"id": "TEST-X-001",
                                     "label": "確認（TEST-X-001）"}],
                          "removed": []}],
            "edges": [{"source": "SPEC-X-001",
                       "source_label": "仕様（SPEC-X-001）", "label": "使う",
                       "target": "params:上限",
                       "target_label": "パラメータ：上限",
                       "target_item": False, "target_registry": "params",
                       "target_key": "上限"}],
            "paths": [], "questions": [],
        }
        pages = self.run_routes(
            render_html.render_html(data),
            ["_graph", "_matrix", "_registry/params", "SPEC-X-001"])
        self.assertIn('data-node="params:上限"', pages["_graph"]["graph"])
        self.assertIn('data-node="SPEC-X-001"', pages["_graph"]["graph"])
        self.assertNotIn("関係はまだありません", pages["_graph"]["main"])
        self.assertNotIn("params:上限", pages["_matrix"]["graph"])
        self.assertIn("確認（TEST-X-001）", pages["_matrix"]["main"])
        self.assertIn("はい", pages["_registry/params"]["main"])
        files = render_md.render_markdown(data)
        self.assertIn("パラメータ：上限",
                      files["specs/markdown/_project/graph.md"])
        self.assertIn("確認（TEST-X-001）",
                      files["specs/markdown/_project/matrix.md"])

    def test_single_markdown_registry_anchor_collision(self):
        # 同名の行は登録簿ごとにIDを分け、リンクは各登録簿の先頭へ戻す。
        self.load_sample()
        glossary = self.read(self.sources / "glossary.yaml")
        glossary["terms"] += [
            {"term": "上限", "definition": "用語としての上限。"},
            {"term": "index", "definition": "索引のこと。"},
            {"term": "REQ-BOOK-001", "definition": "項目IDと同名の用語。"},
        ]
        self.write(self.sources / "glossary.yaml", glossary)
        params = self.read(self.sources / "params.yaml")
        params["parameters"].append(
            {"name": "上限", "value": 3, "unit": "件"})
        self.write(self.sources / "params.yaml", params)
        req_path = self.sources / "items/REQ-BOOK-001.yaml"
        req = self.read(req_path)
        req["uses_terms"] = [*req["uses_terms"], "上限", "index"]
        req["uses_params"] = [*req["uses_params"], "上限"]
        self.write(req_path, req)

        project = Project(self.root)
        project.configure()
        project.load()
        single = build_lib.render(project, "rev", [], scope={
            "REQ-BOOK-001", "glossary:取り置き", "glossary:上限",
            "glossary:index", "glossary:REQ-BOOK-001",
            "params:保管日数", "params:上限"})["specs/spec.md"]
        ids = re.findall(r'<a id="([^"]+)"></a>', single)
        self.assertEqual(len(ids), len(set(ids)),
                         [i for i in ids if ids.count(i) > 1])
        self.assertIn('<a id="registry-glossary/上限"></a>', single)
        self.assertIn('<a id="registry-params/上限"></a>', single)
        self.assertNotIn('<a id="上限"></a>', single)
        self.assertIn('<a id="registry-glossary/index"></a>', single)
        self.assertIn('<a id="registry-glossary/req-book-001"></a>', single)
        self.assertIn("[上限](#用語集)", single)
        self.assertIn("[上限](#パラメータ)", single)
        self.assertIn("[index](#用語集)", single)
        self.assertNotIn("](#registry-", single)
        self.assertNotIn('<a id="index"></a>', single)
        self.assertNotIn('<a id="REQ-BOOK-001"></a>', single)

    def test_deleted_registry_row_is_not_linked(self):
        # レビュー3回目必須2: 削除された登録簿行への参照は、
        # 存在しないアンカーへのリンクにせずラベルだけにする。
        # 実在する行（design含む）は従来どおりリンクになること。
        from urllib.parse import quote
        spec = {"id": "SPEC-X-001", "type": "specification", "title": "仕様",
                "domain": "X", "status": "提示中", "state_labels": ["提示中"],
                "description": "説明。", "rationale": "理由。",
                "links": {"upstream": [], "downstream": []},
                "uses_params": ["上限"], "uses_design": ["基本色"]}
        def edge(registry, key, label):
            return {"source": "SPEC-X-001",
                    "source_label": "仕様（SPEC-X-001）", "label": "使う",
                    "target": f"{registry}:{key}", "target_label": label,
                    "target_item": False, "target_registry": registry,
                    "target_key": key}
        data = {
            "revision": "rev", "single": False, "items": [spec],
            "registries": {
                "params": {"parameters": [{"name": "上限", "value": True}]},
                "design": {"tokens": [{"name": "基本色", "value": "#fff"}]},
            },
            "registry_meta": {
                "params": {"上限": {"state": "提示中",
                                    "users": ["SPEC-X-001"]}},
                "design": {"基本色": {"state": "提示中",
                                      "users": ["SPEC-X-001"]}},
            },
            "project": {
                "project": {"title": "仕様書", "purpose": "目的",
                            "scope": "範囲"},
                "domains": [], "packs": [], "counts": {},
                "requirements": [], "statuses": ["提示中"],
                "id_rules": {"format": "", "types": []},
                "review_policy": {"audience": "public"},
                "revision": "rev"},
            "changes": [], "digest": {},
            "coverage": [{"id": "SPEC-X-001", "state": "接続あり",
                          "tests": [{"id": "TEST-X-001",
                                     "label": "確認（TEST-X-001）"}],
                          "removed": []}],
            "edges": [
                edge("params", "上限", "パラメータ：上限"),
                edge("params", "削除済み上限", "パラメータ：削除済み上限"),
                edge("design", "基本色", "デザイン：基本色"),
                edge("design", "削除済み色", "デザイン：削除済み色"),
            ],
            "paths": [
                {"distance": "直接", "path": [
                    {"key": "SPEC-X-001", "label": "仕様（SPEC-X-001）",
                     "item": True},
                    {"key": "params:上限", "label": "パラメータ：上限",
                     "item": False},
                    {"key": "params:削除済み上限",
                     "label": "パラメータ：削除済み上限", "item": False},
                    {"key": "design:基本色", "label": "デザイン：基本色",
                     "item": False},
                    {"key": "design:削除済み色",
                     "label": "デザイン：削除済み色", "item": False}]},
            ],
            "questions": [],
        }
        # 対応表は項目同士の直接の参照だけを載せるため、登録簿へ
        # の参照は繋がり図ページで確かめる。
        matrix = render_md.render_markdown(data)[
            "specs/markdown/_project/graph.md"]
        self.assertIn("registry-params.md#上限", matrix)
        self.assertNotIn("registry-params.md#削除済み上限", matrix)
        self.assertIn("パラメータ：削除済み上限", matrix)
        self.assertIn("registry-design.md#基本色", matrix)
        self.assertNotIn("registry-design.md#削除済み色", matrix)
        self.assertIn("デザイン：削除済み色", matrix)

        page = self.run_routes(
            render_html.render_html(data), ["_graph"])["_graph"]["main"]
        self.assertIn(f"#_registry/params/{quote('上限')}", page)
        self.assertNotIn(f"#_registry/params/{quote('削除済み上限')}", page)
        self.assertIn("パラメータ：削除済み上限", page)
        self.assertIn(f"#_registry/design/{quote('基本色')}", page)
        self.assertNotIn(f"#_registry/design/{quote('削除済み色')}", page)
        self.assertIn("デザイン：削除済み色", page)

    def test_heading_anchor_vs_registry_row_anchor(self):
        # レビュー4回目必須1: 用語「用語集」・パラメータ名
        # 「パラメータ」は登録簿ページの見出しと同名で、
        # 定義行アンカーが見出しスラッグと衝突して定義リンクが
        # ページ先頭へ飛ぶ。個別ページでも単一Markdownでも
        # 衝突せず、定義リンクが定義行へ届くこと。
        self.load_sample()
        glossary = self.read(self.sources / "glossary.yaml")
        glossary["terms"].append(
            {"term": "用語集", "definition": "用語を集めたもの。"})
        self.write(self.sources / "glossary.yaml", glossary)
        params = self.read(self.sources / "params.yaml")
        params["parameters"].append(
            {"name": "パラメータ", "value": 1, "unit": "件"})
        self.write(self.sources / "params.yaml", params)
        req_path = self.sources / "items/REQ-BOOK-001.yaml"
        req = self.read(req_path)
        req["uses_terms"] = [*req["uses_terms"], "用語集"]
        req["uses_params"] = [*req["uses_params"], "パラメータ"]
        self.write(req_path, req)

        project = Project(self.root)
        project.configure()
        project.load()
        files = build_lib.render(project, "rev", [])
        # 個別ページ: 見出しスラッグと定義行アンカーが同値でない
        for path, heading in (
                ("specs/markdown/_project/registry-glossary.md", "用語集"),
                ("specs/markdown/_project/registry-params.md",
                 "パラメータ")):
            page = files[path]
            self.assertIn(f"# {heading}\n", page)
            self.assertNotIn(f'<a id="{heading}"></a>', page, path)
            row = re.search(
                rf'<a id="([^"]+)"></a>{heading} \|', page)
            self.assertIsNotNone(row, page)
            # 項目ページの定義リンクがその行アンカーを指す
            item = files["specs/markdown/items/REQ-BOOK-001.md"]
            self.assertIn(f"#{row.group(1)})", item, path)
        # 単一Markdown: idが重複せず、定義リンクは登録簿の先頭を指す
        single = build_lib.render(project, "rev", [], scope={
            "REQ-BOOK-001", "glossary:用語集",
            "params:パラメータ"})["specs/spec.md"]
        ids = re.findall(r'<a id="([^"]+)"></a>', single)
        self.assertEqual(len(ids), len(set(ids)),
                         [i for i in ids if ids.count(i) > 1])
        for key, heading in (("registry-glossary", "用語集"),
                             ("registry-params", "パラメータ")):
            row = re.search(
                rf'<a id="({key}/[^"]+)"></a>{heading} \|', single)
            self.assertIsNotNone(row, single)
            self.assertIn(f"[{heading}](#{heading})", single)
            self.assertNotEqual(row.group(1), f"{key}/{heading}")

        # 見出しと同名の行があっても、ページ内の見出し採番は行IDに影響されない。
        bundled = build_lib._single_markdown({
            "specs/markdown/_project/registry-glossary.md":
                "# 用語集\n\n| 用語 | 定義 |\n|---|---|\n"
                '| <a id="用語集"></a>用語集 | 定義。 |\n'
                "| <a id=\"用語集-1\"></a>用語集-1 | 別の定義。 |\n",
            "specs/markdown/items/REQ-X-001.md":
                "# 要件\n\n[用語集]"
                "(../_project/registry-glossary.md#用語集-1)\n",
        })
        ids = re.findall(r'<a id="([^"]+)"></a>', bundled)
        self.assertEqual(len(ids), len(set(ids)), ids)
        self.assertIn('<a id="registry-glossary/用語集"></a>用語集',
                      bundled)
        self.assertIn("[用語集](#用語集)", bundled)
        self.assertNotIn("](#registry-glossary/", bundled)

    def test_toc_anchor_reserves_all_heading_levels(self):
        # レビュー5回目必須: 説明文中の ### 見出しが生成節と同名
        # だと、ページ内目次のリンクが説明文側へ飛んでいた。
        # 目次採番は文書順に全見出し（#〜######、フェンス内除外）
        # を予約し、GitHubの採番（概要-1 の後の概要の重複は
        # 概要-2）どおりに一意化すること。
        self.load_sample()
        scr_path = self.sources / "items/SCR-BOOK-001.yaml"
        scr = self.read(scr_path)
        scr["description"] = (
            "選んだ図書を予約する。\n\n"
            "### 画面要素\n\n"
            "# 画面遷移図\n\n"
            " #### 画面遷移\n\n"
            " ##### 上流・下流\n\n"
            "###### 概要-1\n\n"
            "## 概要\n\n"
            "## 操作-1\n\n"
            "## 操作\n\n"
            "## 操作\n\n"
            "```\n### デザイントークン\n```\n")
        self.write(scr_path, scr)
        self.run_cli("validate")
        self.run_cli("build")
        page = (self.specs / "markdown/items/SCR-BOOK-001.md").read_text(
            encoding="utf-8")
        toc = page.split("## ページ内目次\n", 1)[1].split("\n## ", 1)[0]
        self.assertEqual(
            [line for line in toc.splitlines() if line.startswith("- ")],
            ["- [概要](#概要)",
             "- [概要](#概要-2)",
             "- [操作-1](#操作-1)",
             "- [操作](#操作)",
             "- [操作](#操作-2)",
             "- [画面イメージ](#画面イメージ)",
             "- [画面要素](#画面要素-1)",
             "- [操作](#操作-3)",
             "- [画面遷移図](#画面遷移図-1)",
             "- [画面遷移](#画面遷移-1)",
             "- [デザイントークン](#デザイントークン)",
             "- [上流・下流](#上流下流-1)"])
        # 単一Markdownでは先行する共通ページの「画面遷移図」も予約する。
        project = Project(self.root)
        project.configure()
        project.load()
        single = build_lib.render(project, "rev", [], scope={
            "SCR-BOOK-001"})["specs/spec.md"]
        single_toc = single.split(
            "## ページ内目次\n", 1)[1].split("\n## ", 1)[0]
        single_lines = [line for line in single_toc.splitlines()
                        if line.startswith("- ")]
        # 範囲内に関係先が無いため上流・下流節は出ない。
        self.assertEqual(
            single_lines,
            [line.replace("](#画面遷移図-1)", "](#画面遷移図-2)")
             for line in toc.splitlines()
             if line.startswith("- ") and "](#上流下流-1)" not in line])
        self.assertNotIn('<a id="SCR-BOOK-001/', single)

    def test_single_markdown_document_heading_slugs(self):
        # 前方リンクとページ内目次が、別ページの同名見出しを飛ばして
        # 同じ実体に届くこと。フェンス内の例は採番にも含めない。
        example = ('~~~md\n## 概要\n[例](#概要) <a id="例"></a>\n~~~')
        inline = '`[例](#概要) <a id="例"></a>`'
        single = build_lib._single_markdown({
            "specs/spec.md":
                "# 目次\n\n[次](markdown/items/B.md) "
                "[詳細](markdown/items/B.md#概要-1) "
                "[外部](https://example.com/#概要) [別紙](other.md)\n",
            "specs/markdown/items/A.md":
                "# 同名\n### 概要\n###### 概要-1\n" + example + "\n",
            "specs/markdown/items/B.md":
                "# 同名\n[先頭](#同名) [一](#概要) [二](#概要-1) "
                "[戻る](../../spec.md)\n## 概要\n## 概要\n" + inline + "\n",
        })
        self.assertIn(example, single)
        self.assertIn(inline, single)
        self.assertIn("[外部](https://example.com/#概要) 別紙", single)
        content = single.replace(example, "").replace(inline, "")
        self.assertNotIn('<a id=', content)
        headings = re.findall(r"(?m)^#{1,6} (.+)$", content)
        self.assertEqual(headings, ["目次", "同名", "概要", "概要-1", "同名", "概要", "概要"])
        # 実際の見出し順で採番し、各リンクが指す見出しの位置を確認する。
        slugs = []
        for heading in headings:
            slug = heading
            number = 0
            while slug in slugs:
                number += 1
                slug = f"{heading}-{number}"
            slugs.append(slug)
        links = re.findall(r"\[([^\]]+)\]\(#([^)]+)\)", content)
        self.assertEqual(links, [
            ("次", slugs[4]), ("詳細", slugs[6]), ("先頭", slugs[4]),
            ("一", slugs[5]), ("二", slugs[6]), ("戻る", slugs[0]),
        ])

    def test_single_markdown_toc_after_setext_heading(self):
        self.load_sample()
        path = self.sources / "items/SCR-BOOK-001.yaml"
        screen = self.read(path)
        screen["description"] = "手順\n----\n\n## 手順\n\n操作の説明"
        self.write(path, screen)
        self.run_cli("build")
        page = (self.specs / "markdown/items/SCR-BOOK-001.md").read_text(
            encoding="utf-8")
        self.assertIn("- [手順](#手順)\n", page)
        single = build_lib._single_markdown({"specs/markdown/items/SCR-BOOK-001.md": page})
        self.assertIn("手順\n----\n\n## 手順\n", single)
        self.assertIn("- [手順](#手順-1)\n", single)

    def test_single_markdown_setext_links_and_block_boundaries(self):
        single = build_lib._single_markdown({
            "specs/spec.md": "# 目次\n[説明](a.md#手順) [次](a.md#次)\n",
            "specs/a.md": (
                "# 項目\n\n"
                "~~~md\n手順\n----\n~~~\n\n"
                "> 手順\n> ----\n\n> 手順\n----\n\n"
                "| 見出し |\n| --- |\n| 手順 |\n----\n\n"
                "項目 | 内容\n:--- | ---:\n手順\n----\n\n"
                "手順\n====\n\n次\n----\n\n[本文](#手順)\n"
                "## 手順\n[節](#手順-1) [目次](#手順)\n\n"
                "手順\n----\n[末尾](#手順-3)\n"),
        })
        self.assertIn("[説明](#手順-2) [次](#次)", single)
        self.assertIn("[本文](#手順-2)", single)
        self.assertIn("[節](#手順-1) [目次](#手順-2)", single)
        self.assertIn("[末尾](#手順-3)", single)

    def test_single_markdown_list_setext_boundaries(self):
        for underline in ("----", "  ----", "  ===="):
            with self.subTest(underline=underline):
                single = build_lib._single_markdown({
                    "specs/a.md": (
                        "# 図書選択\n\n- [操作](#操作)\n\n"
                        f"- 予約する\n  操作\n{underline}\n\n"
                        "## 操作\n\n[項目](#予約する操作)\n"),
                })
                self.assertIn("- [操作](#操作)\n", single)
                target = "予約する操作" if underline.startswith("  ") else "図書選択"
                self.assertIn(f"[項目](#{target})\n", single)

    def test_single_markdown_quote_heading_boundaries(self):
        single = build_lib._single_markdown({
            "specs/a.md": (
                "# 図書選択\n\n- [操作](#操作)\n\n"
                "> 操作\n> ----\n\n> ## 操作\n\n"
                "> 操作\n----\n\n>> 操作\n> ----\n\n"
                "## 操作\n\n"
                "> 予約する\n> 操作\n> ====\n\n[引用](#予約する操作)\n"),
        })
        self.assertIn("- [操作](#操作-2)\n", single)
        self.assertIn("[引用](#予約する操作)\n", single)

    def test_single_markdown_encoded_heading_fragments(self):
        encoded = "%E6%93%8D%E4%BD%9C"
        single = build_lib._single_markdown({
            "specs/spec.md": (
                f"# 目次\n## 操作\n[別ページ](a.md#{encoded}-1)\n"),
            "specs/a.md": (
                "# 図書選択\n## 操作\n## 操作\n"
                f"[同一ページ](#{encoded}-1) [先頭の操作](#{encoded})\n"
                "[不正](#%ZZ) [不完全](#%E6%93)\n"),
        })
        self.assertIn("[別ページ](#操作-2)\n", single)
        self.assertIn("[同一ページ](#操作-2) [先頭の操作](#操作-1)\n", single)
        self.assertIn("[不正](#図書選択) [不完全](#図書選択)\n", single)

    def test_single_markdown_link_titles_and_external_urls(self):
        preserved = ('[手順](guide.md "詳細") [外部](//example.org/guide "詳細") '
                     '[外部](//example.org/guide)')
        single = build_lib._single_markdown({
            "specs/spec.md": (
                "# 目次\n" + preserved + ' [別紙](guide.md) [詳細](a.md#手順 "詳細")\n'),
            "specs/a.md": "# 項目\n## 手順\n",
        })
        self.assertIn(preserved + ' 別紙 [詳細](#手順 "詳細")\n', single)

    def test_single_markdown_angle_bracket_links(self):
        preserved = ('[外部](<//example.org/guide>) '
                     '[外部](<https://example.org/guide> "題名") '
                     '[別紙](<my file.md> "詳細")')
        single = build_lib._single_markdown({
            "specs/markdown/changes/A.md": (
                "# 目次\n" + preserved + "\n"
                "[項目](<../items/REQ-XXX-001.md>) "
                '[詳細](<../items/my file.md#手順> "題名")\n'),
            "specs/markdown/items/REQ-XXX-001.md": "# 要件\n",
            "specs/markdown/items/my file.md": "# 設定\n## 手順\n",
        })
        self.assertIn(preserved + "\n", single)
        self.assertIn('[項目](#要件) [詳細](#手順 "題名")\n', single)

    def test_single_markdown_heading_display_text(self):
        single = build_lib._single_markdown({
            "specs/spec.md": "# 目次\n[項目](markdown/items/A.md)\n",
            "specs/markdown/items/A.md":
                r"# **API** \[v1\] `A_B` [設定](https://example.com/path) _補足_" "\n"
                "## [詳細](guide.md)\n[目次](#詳細guidemd) [本文](#詳細)\n"
                '## _[設定 [1]](guide.md "説明")_ _` A_B `_ \\_値\\_\n'
                '[補足](#_設定-1guidemd-説明_-_-a_b-_-_値_)\n',
        })
        self.assertIn("[項目](#api-v1-a_b-設定-補足)", single)
        self.assertIn("[目次](#詳細) [本文](#詳細)", single)
        self.assertIn('## _[設定 [1]](guide.md "説明")_ _` A_B `_ \\_値\\_', single)
        self.assertIn("[補足](#設定-1-a_b-_値_)", single)

    def test_html_payload_escapes_lt(self):
        # レビュー4回目必須2: 説明文の <!-- と <script> で
        # 閲覧HTMLが開けなくなる。埋め込みJSONの < を逃がし、
        # 読み戻しで元の文字列に戻ること。
        self.load_sample()
        req_path = self.sources / "items/REQ-BOOK-001.yaml"
        req = self.read(req_path)
        text = "<!-- <script>alert(1)</script> -->"
        req["description"] = text
        self.write(req_path, req)
        self.run_cli("validate")
        self.run_cli("build")
        html = (self.specs / "spec.html").read_text(encoding="utf-8")
        payload = html.split("const DATA = ", 1)[1].split(";\ntry", 1)[0]
        self.assertNotIn("<", payload)
        self.assertIn("\\u003c!--", payload)
        data = json.loads(payload)
        item = next(i for i in data["items"]
                    if i["id"] == "REQ-BOOK-001")
        self.assertEqual(item["description"], text)
        page = self.run_routes(html, ["REQ-BOOK-001"])[
            "REQ-BOOK-001"]["main"]
        self.assertIn("&lt;!-- &lt;script&gt;", page)


class RecommendedFixTest(RenderTest):
    """推奨15件の回帰テスト（基本情報・目次・状態・表示名など）。"""

    def build_sample(self):
        self.run_cli("validate")
        self.run_cli("build")
        return lambda path: (self.specs / path).read_text(encoding="utf-8")

    def basic_labels_md(self, page):
        section = page.split("<summary>基本情報</summary>", 1)[1].split("</details>", 1)[0]
        return [line.split("|")[1].strip()
                for line in section.splitlines()
                if line.startswith("| ")][1:]

    def test_summary_parameter_keeps_basic_info_collapsible(self):
        self.load_sample()
        self.write(self.sources / "params.yaml", {"parameters": [{"name": "summary", "value": 7}]})
        req = self.sources / "items/REQ-BOOK-001.yaml"
        self.write(req, {**self.read(req), "uses_params": ["summary"]})
        page = self.build_sample()("markdown/items/REQ-BOOK-001.md")
        self.assertIn("[summary](../_project/registry-params.md#summary)", page)
        self.assertIn("<details>\n<summary>基本情報</summary>", page)

    def test_basic_info_and_section_order(self):
        # 1: Markdownは状態を概要・理由の直後に、基本情報を折りたたんで本文の後に置く。
        # HTMLと基本情報の欄と順序をそろえる。
        self.load_sample()
        md = self.build_sample()
        dec = md("markdown/items/DEC-BOOK-001.md")
        self.assertTrue(dec.startswith("<!-- TORA build -->\n\n# "))
        self.assertIn("ID: DEC-BOOK-001", dec)
        self.assertIn("| ドメイン | 図書 |", dec)
        self.assertEqual(self.basic_labels_md(dec),
                         ["種別", "ドメイン", "状態"])
        for heading in ("## 背景", "## 決定内容", "## 影響"):
            self.assertIn(heading, dec)
            self.assertLess(dec.index("> **状態**:"), dec.index(heading))
            self.assertLess(dec.index(heading), dec.index("<summary>基本情報</summary>"))
        self.assertLess(dec.index("**理由**:"), dec.index("> **状態**:"))
        self.assertLess(dec.index("</details>"), dec.index("生成物につき編集禁止。"))
        pol = md("markdown/items/POL-BOOK-001.md")
        self.assertIn("## 方針の本文", pol)
        self.assertNotIn("方針の本文 |", pol.split("## 方針の本文")[0])
        interface = md("markdown/items/IF-BOOK-001.md")
        self.assertEqual(
            self.basic_labels_md(interface),
            ["種別", "ドメイン", "状態", "種類", "通信方式",
             "接続先", "メソッド", "認証方式"])
        self.assertIn("## 冪等性", interface)
        dep = md("markdown/items/DEP-BOOK-001.md")
        self.assertLess(dep.index("## 環境"), dep.index("## 構成要素"))
        self.assertLess(dep.index("## 手順"), dep.index("## 切り戻し"))
        pages = self.run_routes(
            md("spec.html"),
            ["DEC-BOOK-001", "IF-BOOK-001", "DEP-BOOK-001"])
        for route, page in (("DEC-BOOK-001", dec),
                            ("IF-BOOK-001", interface)):
            main = pages[route]["main"]
            basic = main.split("基本情報</summary>", 1)[1] \
                .split("</dl>", 1)[0]
            self.assertEqual(re.findall(r"<dt>([^<]+)</dt>", basic),
                             self.basic_labels_md(page), route)
            self.assertIn("<dt>ドメイン</dt><dd>図書</dd>", basic)
            sections = re.findall(r'data-section="([^"]+)"', main)
            self.assertEqual(
                sections[:3], ["description", "rationale", "_basic"],
                route)
        self.assertEqual(
            re.findall(r'data-section="([^"]+)"',
                       pages["DEP-BOOK-001"]["main"]),
            ["description", "rationale", "_basic", "environments",
             "components", "steps", "rollback", "_relations"])

    def test_toc_splits_data_and_design_types(self):
        # 2: 目次で論理／物理データ、設計／詳細設計を分ける。
        self.load_sample()
        md = self.build_sample()
        index = md("spec.md")
        for heading in ("論理データ（2件）", "物理データ（1件）",
                        "設計（1件）", "詳細設計（1件）"):
            self.assertIn(f"<summary>{heading}</summary>", index)
        self.assertNotIn("<summary>データ（3件）", index)
        self.assertNotIn("<summary>設計（2件）", index)
        self.assertIn("全項目が「変更対象外」です。", index)
        self.assertEqual(index.count("変更対象外"), 2)
        self.assertIn("| 仕様項目（要件・仕様・画面・テストなど） | 20件 |", index)
        self.assertIn("| 有効な機能パック（核・画面・データ・設計・運用） | 5件 |", index)
        self.assertIn("<summary>図と対応表（5件）</summary>", index)
        self.assertLess(index.index("次にすること"), index.index("この仕様書の規模"))
        self.assertLess(index.index("</details>"), index.index("YAML正本から機械生成"))

    def test_state_marks_in_toc_badge_and_filter(self):
        # 3: 未決事項ありの印が目次・バッジ・絞り込みでそろう。
        self.load_sample()
        req_path = self.sources / "items/REQ-BOOK-001.yaml"
        req = self.read(req_path)
        req["open_questions"] = ["受取期限を何日にするか"]
        self.write(req_path, req)
        md = self.build_sample()
        index = md("spec.md")
        self.assertIn("状態の記載がない項目は「変更対象外」です。", index)
        self.assertIn("](markdown/items/REQ-BOOK-001.md)（変更対象外、未決事項あり）", index)
        self.assertEqual(index.count("変更対象外、未決事項あり"), 1)
        self.assertNotIn("| 項目 | 状態 | 概要 |", index)
        self.assertIn("状態 | 変更対象外、未決事項あり",
                      md("markdown/items/REQ-BOOK-001.md"))
        pages = self.run_routes(md("spec.html"), [
            "", "REQ-BOOK-001",
            {"hash": "", "status": "未決事項あり"},
            {"hash": "", "status": "承認済み"}])
        self.assertIn("未決事項あり", pages[""]["main"])
        self.assertIn("状態: 変更対象外、未決事項あり",
                      pages["REQ-BOOK-001"]["main"])
        self.assertIn("> **状態**: 変更対象外、未決事項あり（現在の変更提案で",
                      md("markdown/items/REQ-BOOK-001.md"))
        for text in (md("spec.md"), pages[""]["main"], pages["REQ-BOOK-001"]["main"]):
            self.assertEqual(text.count("変更対象外は、現在の変更提案で"), 1)
        self.assertIn('<option value="未決事項あり">未決事項あり</option>',
                      pages[""]["statusOptions"])
        menu = pages["|status=未決事項あり"]["menu"]
        self.assertIn('data-id="REQ-BOOK-001"', menu)
        self.assertNotIn('data-id="SPEC-BOOK-001"', menu)
        self.assertNotIn('data-id="REQ-BOOK-001"',
                         pages["|status=承認済み"]["menu"])

    def test_display_names_follow_definitions(self):
        # 4: 種別名・欄名・選択肢名は3.00定義の表示に合わせる。
        self.load_sample()
        md = self.build_sample()
        self.assertIn("| 名前 | 責務 | 技術 |",
                      md("markdown/items/DES-BOOK-001.md"))
        pdata = md("markdown/items/PDATA-BOOK-001.md")
        self.assertIn("## 列", pdata)
        self.assertIn("| 名前 | 型 | NULL可 | キー |", pdata)
        nfr = md("markdown/items/NFR-BOOK-001.md")
        self.assertIn("## 測定", nfr)
        self.assertIn("| 指標 | 目標値 | 測定方法 |", nfr)
        state = md("markdown/items/STATE-BOOK-001.md")
        self.assertIn("| 名前 | 初期状態 | 終了状態 |", state)
        self.assertIn("| 遷移元 | 遷移先 | 契機 | 条件 | 動作 |", state)
        for old in ("業務フロー図", "ジョブ依存フロー図", "共通パラメータ",
                    "機能仕様", "画面仕様", "権限マトリクス", "technology"):
            self.assertNotIn(old, md("spec.md"), old)
        pages = self.run_routes(
            md("spec.html"), ["DES-BOOK-001", "PDATA-BOOK-001"])
        self.assertIn("<th>技術</th>", pages["DES-BOOK-001"]["main"])
        self.assertIn("<th>NULL可</th>", pages["PDATA-BOOK-001"]["main"])

    def test_duplicate_references_make_one_edge(self):
        # 5: 同じ参照を複数回書いても辺・対応表・図は重複しない。
        self.load_sample()
        scr_path = self.sources / "items/SCR-BOOK-001.yaml"
        scr = self.read(scr_path)
        scr["actions"].append(
            {"action": "再予約", "calls": "SPEC-BOOK-001",
             "destination": "SCR-BOOK-002", "condition": "受付成功"})
        self.write(scr_path, scr)
        project = Project(self.root)
        project.configure()
        project.load()
        data = legacy.convert(project, "rev", [])
        keys = [(e["source"], e["target"], e["label"])
                for e in data["edges"]]
        self.assertEqual(len(keys), len(set(keys)))
        self.assertEqual(keys, sorted(keys))
        path_keys = [tuple(n["key"] for n in p["path"])
                     for p in data["paths"]]
        self.assertEqual(len(path_keys), len(set(path_keys)))
        md = self.build_sample()
        matrix = md("markdown/_project/matrix.md")
        row = ("| [図書選択（SCR-BOOK-001）](../items/SCR-BOOK-001.md)"
               " | 遷移先 |")
        self.assertEqual(matrix.count(row), 1)

    def test_empty_optional_columns_are_hidden(self):
        # 7: 全行空の任意欄の列はMDでもHTMLでも出さない。
        self.load_sample()
        glossary = self.read(self.sources / "glossary.yaml")
        for term in glossary["terms"]:
            term.pop("aliases", None)
        self.write(self.sources / "glossary.yaml", glossary)
        md = self.build_sample()
        page = md("markdown/_project/registry-glossary.md")
        self.assertIn("| 用語 | 定義 |", page)
        self.assertNotIn("別名", page)
        req = md("markdown/items/REQ-BOOK-001.md")
        self.assertNotIn("| 別名 |", req)
        pages = self.run_routes(
            md("spec.html"), ["_registry/glossary", "REQ-BOOK-001"])
        self.assertNotIn("<th>別名</th>",
                         pages["_registry/glossary"]["main"])
        self.assertNotIn("<th>別名</th>", pages["REQ-BOOK-001"]["main"])
        # 値がある行があれば列は出る。
        glossary["terms"][0]["aliases"] = ["取り置き予約"]
        glossary["terms"][0]["deprecated_synonyms"] = ["仮押さえ"]
        self.write(self.sources / "glossary.yaml", glossary)
        md = self.build_sample()
        self.assertIn("別名", md("markdown/_project/registry-glossary.md"))
        for path in ("markdown/_project/registry-glossary.md", "markdown/items/REQ-BOOK-001.md"):
            self.assertIn("| 用語 | 別名 | 非推奨同義語 | 定義 |", md(path))
            self.assertIn("仮押さえ", md(path))
        pages = self.run_routes(md("spec.html"), ["_registry/glossary", "REQ-BOOK-001"])
        for page in pages.values():
            self.assertIn("<th>非推奨同義語</th>", page["main"])
            self.assertIn("仮押さえ", page["main"])
        self.assertIn("<th>別名</th>", pages["_registry/glossary"]["main"])

    def test_table_references_have_titles(self):
        # 8: 表の参照先はIDだけでなく題名付きリンクにする。
        self.load_sample()
        md = self.build_sample()
        screen = md("markdown/items/SCR-BOOK-001.md")
        self.assertIn("[予約受付（SPEC-BOOK-001）](SPEC-BOOK-001.md)",
                      screen)
        self.assertIn("[予約確認（SCR-BOOK-002）](SCR-BOOK-002.md)",
                      screen)
        perm = md("markdown/items/PERM-BOOK-001.md")
        self.assertIn("[予約（DATA-BOOK-001）](DATA-BOOK-001.md)", perm)
        data_page = md("markdown/items/DATA-BOOK-001.md")
        self.assertIn("[蔵書（DATA-BOOK-002）](DATA-BOOK-002.md)",
                      data_page)
        pages = self.run_routes(
            md("spec.html"), ["SCR-BOOK-001", "PERM-BOOK-001"])
        self.assertIn("予約受付（SPEC-BOOK-001）",
                      pages["SCR-BOOK-001"]["main"])
        self.assertIn("予約（DATA-BOOK-001）",
                      pages["PERM-BOOK-001"]["main"])

    def test_matrix_scope_is_item_to_item(self):
        # 9: 対応表の直接の参照と図は項目同士だけ。登録簿への
        # 参照は繋がり図ページで見える。
        self.load_sample()
        md = self.build_sample()
        matrix = md("markdown/_project/matrix.md")
        self.assertNotIn("registry-", matrix)
        self.assertIn("項目同士の直接の参照", matrix)
        graph = md("markdown/_project/graph.md")
        self.assertIn("registry-params.md#保管日数", graph)
        pages = self.run_routes(md("spec.html"), ["_matrix", "_graph"])
        self.assertNotIn("params:保管日数", pages["_matrix"]["main"])
        self.assertIn("params:保管日数", pages["_graph"]["graph"])

    def test_single_markdown_includes_project_pages(self):
        # 10: 単一Markdownにプロジェクト概要・変更提案も束ね、
        # リンクが素の文字列にならない。
        self.load_sample()
        project = Project(self.root)
        project.configure()
        project.load()
        ids = {path.stem for path in
               (self.sources / "items").glob("*.yaml")}
        single = build_lib.render(
            project, "rev", [], scope=ids | {"glossary:取り置き"})["specs/spec.md"]
        self.assertIn("プロジェクト概要", single)
        self.assertIn("[プロジェクト概要](#プロジェクト概要)", single)
        self.assertIn("[変更提案](#変更提案)", single)
        self.assertIn("[仕様目次](#仕様目次) ＞ プロジェクト概要", single)
        details = re.findall(r"<details>\n(.*?)\n</details>", single, flags=re.S)
        self.assertTrue(details)
        for body in details:
            self.assertNotRegex(body, r"(?m)^#{1,6} ")
            self.assertNotIn(".md)", body)
        self.assertIn("[予約受付（SPEC-BOOK-001）](#予約受付)", next(
            body for body in details if body.startswith("<summary>仕様（")))
        self.assertIn("[用語集](#用語集)", next(
            body for body in details if body.startswith("<summary>登録簿（")))
        self.assertNotIn('<a id="project"></a>', single)
        self.assertNotIn('<a id="changes"></a>', single)
        self.assertIn("変更提案", single)
        self.assertNotIn("](markdown/", single)
        self.assertNotIn("](_project/", single)
        self.assertNotIn("](items/", single)

    def test_glossary_alias_collision_is_rejected(self):
        # 11: 用語の別名が別用語の名前・別名と衝突したら弾く。
        self.load_sample()
        glossary = self.read(self.sources / "glossary.yaml")
        glossary["terms"].append(
            {"term": "予約", "aliases": ["取り置き"],
             "definition": "図書を確保すること。"})
        self.write(self.sources / "glossary.yaml", glossary)
        errors = self.run_cli("validate", expected=1)["errors"]
        self.assertTrue(any(
            e["category"] == "structure" and "取り置き" in e["message"]
            for e in errors), errors)

    def test_glossary_links_preserve_bare_urls(self):
        self.load_sample()
        glossary = self.read(self.sources / "glossary.yaml")
        glossary["terms"].append({"term": "API", "definition": "アプリケーションの接続口。"})
        glossary["terms"].append({"term": "手順", "definition": "作業の順序。"})
        glossary["terms"].append({"term": "確認", "definition": "内容を確かめること。"})
        glossary["terms"].append({"term": "SQL", "definition": "データベースの操作言語。"})
        self.write(self.sources / "glossary.yaml", glossary)
        req_path = self.sources / "items/REQ-BOOK-001.yaml"
        req = self.read(req_path)
        req["uses_terms"] = ["API", "手順", "確認", "SQL"]
        for description in PROTECTED_URL_CASES:
            with self.subTest(description=description):
                req["description"] = description
                self.write(req_path, req)
                md = self.build_sample()
                self.assertIn(description, md("markdown/items/REQ-BOOK-001.md"))

        req["description"] = (
            "https://example.org/API/の手順に従ってSQLを使う。"
            "https://example.org/guide#APIキーを参照してAPIを使う。")
        self.write(req_path, req)
        md = self.build_sample()
        page = md("markdown/items/REQ-BOOK-001.md")
        self.assertIn("https://example.org/API/の[手順](../_project/registry-glossary.md#手順)に従って"
                      "[SQL](../_project/registry-glossary.md#sql)を使う。", page)
        self.assertIn("https://example.org/guide#APIキーを参照して"
                      "[API](../_project/registry-glossary.md#api)を使う。", page)

    def test_inline_code_link_examples_are_kept(self):
        # 13: インラインコード中のリンク記法例は書き換えない。
        self.load_sample()
        req_path = self.sources / "items/REQ-BOOK-001.yaml"
        req = self.read(req_path)
        req["description"] = (
            "例は `[手順](guide.md)` と "
            "`[概要](../_project/project.md)` の形で書く。"
            "取り置きと `取り置き` を比べる。")
        req.pop("uses_terms", None)
        self.write(req_path, req)
        md = self.build_sample()
        page = md("markdown/items/REQ-BOOK-001.md")
        self.assertIn("`[手順](guide.md)`", page)
        self.assertIn("`[概要](../_project/project.md)`", page)
        project = Project(self.root)
        project.configure()
        project.load()
        single = build_lib.render(
            project, "rev", [], scope={"REQ-BOOK-001"})["specs/spec.md"]
        self.assertIn("`[手順](guide.md)`", single)
        self.assertIn("`[概要](../_project/project.md)`", single)
        pages = self.run_routes(md("spec.html"), ["REQ-BOOK-001"])
        main = pages["REQ-BOOK-001"]["main"]
        self.assertIn("`取り置き`", main)
        self.assertEqual(main.count("registry/glossary"), 1)

    def test_invalid_hash_does_not_stop_rendering(self):
        # 14: 不正なパーセント符号化のハッシュでも描画が止まらない。
        self.load_sample()
        md = self.build_sample()
        pages = self.run_routes(
            md("spec.html"),
            ["100%", "_registry/params/%E4%BF%9D%", "REQ-BOOK-001"])
        self.assertTrue(pages["100%"]["main"])
        self.assertTrue(pages["_registry/params/%E4%BF%9D%"]["main"])
        self.assertIn("図書の予約", pages["REQ-BOOK-001"]["main"])

    def test_heading_named_keys_in_all_registries(self):
        # 15: 全登録簿で、ページ見出しと同名のキーでも行アンカーが
        # 見出しと衝突しない。
        self.load_sample()
        cases = [
            ("params.yaml", "parameters", "name", "パラメータ",
             {"value": 1}),
            ("errors.yaml", "errors", "code", "エラー登録簿",
             {"message": "失敗", "severity": "error", "remedy": "直す"}),
            ("logs.yaml", "events", "event", "ログ登録簿",
             {"severity": "error", "trigger": "失敗時",
              "fields": ["理由"]}),
            ("external_systems.yaml", "systems", "name", "外部システム登録簿",
             {"purpose": "連携", "contact": "窓口"}),
            ("metrics.yaml", "metrics", "name", "指標登録簿",
             {"unit": "件", "aggregation": "合計", "source": "記録"}),
            ("calendars.yaml", "calendars", "name", "カレンダー登録簿",
             {"timezone": "Asia/Tokyo", "business_days": "平日"}),
            ("notifications.yaml", "notifications", "event", "通知登録簿",
             {"trigger": "契機", "channel": "メール",
              "recipient": "利用者", "message": "案内"}),
            ("design.yaml", "tokens", "name", "デザイン登録簿",
             {"category": "色", "value": "#fff", "usage": "使う"}),
            ("glossary.yaml", "terms", "term", "用語集",
             {"definition": "用語を集めたもの。"}),
        ]
        for filename, section, key, heading, extra in cases:
            data = self.read(self.sources / filename)
            data[section].append({key: heading, **extra})
            self.write(self.sources / filename, data)
        md = self.build_sample()
        pages = {
            "params": "registry-params", "errors": "registry-errors",
            "logs": "registry-logs", "systems": "registry-systems",
            "metrics": "registry-metrics",
            "calendars": "registry-calendars",
            "notifications": "registry-notifications",
            "design": "registry-design", "glossary": "registry-glossary",
        }
        for (_, _, _, heading, _), page_name in zip(cases, pages.values()):
            with self.subTest(heading=heading):
                page = md(f"markdown/_project/{page_name}.md")
                self.assertIn(f"# {heading}\n", page)
                self.assertNotIn(f'<a id="{heading}"></a>', page)
                self.assertRegex(
                    page, rf'<a id="[^"]+"></a>{re.escape(heading)} \|')
        systems = md("markdown/_project/registry-systems.md")
        self.assertIn("## 連携構成図", systems)
