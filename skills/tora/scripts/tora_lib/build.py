"""全体版と承認依頼の詳細を生成する。

描画は現行版からコピーした render_md / render_html が担い、正本から
現行形式への写像は legacy.py が担う。依頼の詳細は、提示した差分と
対象・上流だけを単一のMarkdownとHTMLにまとめる。
"""

from hashlib import sha256
from html import unescape
import json
from pathlib import Path, PurePosixPath
import re
from tempfile import NamedTemporaryFile
from urllib.parse import unquote

from . import legacy, render_html, render_md
from .images import asset_name
from .project import check_text
from .revision import BUILD_RECORD, build_inputs, digest


DIRECTORY = Path("specs/markdown")
ASSETS = DIRECTORY / "_project/assets"
HEADER = render_md.HEADER

# 単一ファイルに束ねるページの順序。項目ページはこの後に続く。
_SINGLE_ORDER = (
    "specs/spec.md",
    "specs/markdown/_project/project.md",
    "specs/markdown/_project/digest.md",
    "specs/markdown/_project/changes.md",
    "specs/markdown/_project/matrix.md",
    "specs/markdown/_project/graph.md",
    "specs/markdown/_project/screens.md",
    "specs/markdown/_project/data.md",
    "specs/markdown/_project/jobs.md",
    "specs/markdown/_project/open-questions.md",
)


_HEADING = re.compile(r"^ {0,3}#{1,6}(?:[ \t]+(.*))?$")
_SETEXT = re.compile(r"^ {0,3}(?:=+|-+)[ \t]*$")
_QUOTE = re.compile(r"^ {0,3}>[ \t]?")
_LIST_ITEM = re.compile(r"^ {0,3}(?:[-+*]|\d{1,9}[.)])(?:[ \t]{1,4}|$)")
_BLOCK_START = re.compile(
    r"^(?: {4}|\t| {0,3}(?:(?:\*[ \t]*){3,}|(?:_[ \t]*){3,}|(?:-[ \t]*){3,})$)"
)
_TABLE_DIVIDER = re.compile(r"^\|?:?-+:?(?:\|:?-+:?)*\|?$")
_FENCE = re.compile(r"^ {0,3}(`{3,}|~{3,})(.*)$")
# エスケープ済みの角括弧とコード中のリンク・アンカー例を保護する。
_INLINE = re.compile(
    r"(?P<escape>\\.)|(?P<ticks>`+)(?P<code>.*?)(?<!`)(?P=ticks)(?!`)"
    r'|<a id="(?P<id>[^"]+)"></a>'
    r"|\[(?P<label>(?:\\.|[^\[\]\\]|\[(?:\\.|[^\[\]\\])*\])*)\]"
    r"\((?:<(?P<angle_target>[^<>\r\n]*)>|(?P<target>(?:[^()\s]|\([^()\s]*\))+))"
    r"""(?P<title>\s+(?:"[^"]*"|'[^']*'|\([^()]*\)))?\)"""
)
_EMPHASIS = re.compile(r"(?<!\w)(_{1,3})(?=\S)(.+?)(?<=\S)\1(?!\w)")


def _page_lines(text):
    """見出しの採番とリンクの書き換えで同じフェンス判定を使う。"""
    if text.startswith(HEADER):
        text = text[len(HEADER):].lstrip("\n")
    fence = None
    for line in text.rstrip("\n").splitlines():
        match = _FENCE.match(line)
        if fence is not None:
            if match and match[1][0] == fence[0] and len(match[1]) >= len(fence) \
                    and not match[2].strip():
                fence = None
            yield line, False
        elif match and not (match[1][0] == "`" and "`" in match[2]):
            fence = match[1]
            yield line, False
        else:
            yield line, True


def _heading_text(text):
    """リンク先や装飾を除き、コードとエスケープのリテラルを残す。"""
    # コードやリンクを囲む強調も処理するため、インライン要素を
    # 一時的に1文字に置き換える。生成物の検査でNULは除外済み。
    values = []

    def protect(match):
        if match["code"] is not None:
            code = match["code"]
            if code.startswith(" ") and code.endswith(" ") and code.strip(" "):
                code = code[1:-1]
            values.append(code)
        elif match["escape"]:
            values.append(match["escape"][1:])
        elif match["label"] is not None:
            values.append(_heading_text(match["label"]))
        else:
            return ""
        return "\x00"

    plain = _EMPHASIS.sub(r"\2", _INLINE.sub(protect, text))
    parts = [unescape(part) for part in plain.split("\x00")]
    return parts[0] + "".join(value + part for value, part in zip(values, parts[1:]))


def _numbered_slug(base, used):
    """既存の「概要-1」なども避け、全レベルの見出しを文書順に採番する。"""
    slug = base
    number = used.get(base, 0)
    while slug in used:
        number += 1
        slug = f"{base}-{number}"
    used[slug] = 0
    used[base] = number
    return slug


def _heading_lines(lines):
    """引用とリストの接頭辞を取り除き、段落を継続できる範囲を追跡する。"""
    # 引用は 0、リスト項目は本文までの字下げ幅で表す。
    containers = []
    for line, active in lines:
        depth = 0
        while depth < len(containers):
            indent = containers[depth]
            if indent:
                if not line.startswith(" " * indent):
                    break
                line = line[indent:]
            else:
                quote = _QUOTE.match(line)
                if not quote:
                    break
                line = line[quote.end():]
            depth += 1
        same_block = depth == len(containers)
        del containers[depth:]

        while active:
            quote = _QUOTE.match(line)
            if quote:
                same_block = False
                containers.append(0)
                line = line[quote.end():]
                continue
            # 水平線と下線を空のリスト項目として扱わない。
            if _BLOCK_START.match(line) or _SETEXT.match(line):
                break
            item = _LIST_ITEM.match(line)
            if not item:
                break
            same_block = False
            containers.append(item.end())
            line = line[item.end():]
        yield line, active, not containers, same_block


def _page_headings(lines):
    """文書順に見出しの本文と、render_md の採番対象かどうかを返す。"""
    paragraph = []
    in_table = False
    for line, active, top_level, same_block in _heading_lines(lines):
        if not same_block:
            paragraph.clear()
            in_table = False
        heading = _HEADING.match(line) if active else None
        if heading:
            # render_md は引用やリスト内の ATX 見出しを目次の採番に含めない。
            yield re.sub(r"[ \t]+#+$", "", (heading[1] or "").strip()), top_level
        elif active and _SETEXT.match(line):
            if paragraph:
                yield "\n".join(paragraph), False
        elif active and line.strip() and not _BLOCK_START.match(line):
            # 表の区切りとデータ行は下線式見出しの本文にならない。
            if in_table:
                continue
            if len(paragraph) == 1 and "|" in paragraph[0] and \
                    _TABLE_DIVIDER.match(line.replace(" ", "").replace("\t", "")):
                paragraph.clear()
                in_table = True
            else:
                paragraph.append(line.strip())
            continue
        paragraph.clear()
        in_table = False


def _page_anchors(lines, document_slugs):
    # render_md の目次は ATX 見出しの元の記法で採番する。表示側では
    # 下線式も含め、ページ内と文書全体の両方で表示テキストを採番する。
    source_slugs = {}
    display_slugs = {}
    source_links = {}
    display_links = {}
    first = None
    for text, is_atx in _page_headings(lines):
        base = render_md._anchor(_heading_text(text))
        display = _numbered_slug(base, display_slugs)
        target = _numbered_slug(base, document_slugs)
        if first is None:
            first = target
        if is_atx:
            source = _numbered_slug(render_md._anchor(text), source_slugs)
            source_links[source] = target
        display_links[display] = target
    return {**display_links, **source_links, "": first}


def _single_markdown(files):
    """生成ページを1つのMarkdownに束ね、ページ間リンクをページ内へ直す。"""
    selected = [path for path in _SINGLE_ORDER if path in files]
    # 変更提案の詳細も束ねる。束ねないページへのリンクは素の
    # 文字列になってしまうため、生成ページは全て含める。
    selected += sorted(path for path in files
                       if "/markdown/changes/" in path)
    selected += sorted(path for path in files
                       if "/_project/registry-" in path)
    selected += sorted(path for path in files if "/items/" in path)
    selected += sorted(path for path in files if path not in selected)
    # 前方リンクも解決できるよう、先に全ページの見出しを採番する。
    pages = {path: list(_page_lines(files[path])) for path in selected}
    document_slugs = {}
    anchors = {path: _page_anchors(lines, document_slugs)
               for path, lines in pages.items()}

    out = [HEADER, ""]
    row_ids = {}
    for path, lines in pages.items():
        key = PurePosixPath(path).stem

        def rewrite(match):
            if match["id"]:
                # 登録簿の行IDはページ名で修飾し、登録簿間の衝突を避ける。
                row_id = _numbered_slug(f'{key}/{match["id"]}', row_ids)
                return f'<a id="{row_id}"></a>'
            target = match["target"] or match["angle_target"]
            if not target or target.startswith("//") or \
                    re.match(r"^[a-zA-Z][a-zA-Z0-9+.-]*:", target):
                return match[0]
            label = match["label"]
            target_path, _, fragment = target.partition("#")
            dest = path
            if target_path:
                resolved = PurePosixPath(path).parent.joinpath(target_path)
                parts = []
                for part in resolved.parts:
                    if part == "..":
                        if parts:
                            parts.pop()
                    elif part != ".":
                        parts.append(part)
                dest = "/".join(parts)
            if dest not in anchors:
                return match[0] if match["title"] else label
            # 見出しアンカーだけを解決する表示では登録簿の行へ直接
            # 飛べないため、行などの明示アンカーはページ先頭へ案内する。
            if fragment not in anchors[dest]:
                fragment = unquote(fragment)
            slug = anchors[dest].get(fragment, anchors[dest][""])
            title = match["title"] or ""
            return f"[{label}](#{slug}{title})" if slug else label

        out.extend(_INLINE.sub(rewrite, line) if active else line
                   for line, active in lines)
        out += ["", "---", ""]
    return "\n".join(out).replace(render_md._EXAMPLE_BRACKET, "[").rstrip("\n") + "\n"


def render(project, revision, units, scope=None, changes=None):
    """生成物の {path: content} を返す。scope指定時は単一ファイル版。"""
    data = legacy.convert(project, revision, units, scope=scope, delta=changes)
    markdown = render_md.render_markdown(data, protect_examples=scope is not None)
    html = render_html.render_html(data)
    # 単一版の組み立てで制御文字が行区切りとして消える前に検査する。
    for page in markdown.values():
        check_text(page.replace(render_md._EXAMPLE_BRACKET, "["), "生成物")
    check_text(html, "生成物 specs/spec.html")
    if scope is not None:
        return {"specs/spec.md": _single_markdown(markdown), "specs/spec.html": html}
    files = {**markdown, "specs/spec.html": html, (ASSETS / "overview.svg").as_posix(): data["overview"]}
    for image in data["images"].values():
        files[(ASSETS / asset_name(image)).as_posix()] = image
    return files


def file_bytes(content):
    return content if isinstance(content, bytes) else content.encode()


def _is_current(path, root, current):
    return path.relative_to(root).as_posix().casefold() in current


def check_build_record_path(root):
    path = root / BUILD_RECORD
    if path.parent.is_symlink() or path.is_symlink():
        raise ValueError(f"生成先にシンボリックリンクがあります（{BUILD_RECORD}）。")


def _save_build_record(project, revision, units, files):
    check_build_record_path(project.root)
    path = project.root / BUILD_RECORD
    record = build_inputs(project, revision, units)
    record["files"] = {name: sha256(file_bytes(content)).hexdigest() for name, content in files.items()}
    record["checksum"] = digest(record)
    path.parent.mkdir(parents=True, exist_ok=True)
    temporary = NamedTemporaryFile(mode="w", encoding="utf-8", dir=path.parent, delete=False)
    try:
        with temporary:
            json.dump(record, temporary, ensure_ascii=False, sort_keys=True, indent=2)
        Path(temporary.name).replace(path)
    finally:
        Path(temporary.name).unlink(missing_ok=True)


def extra_outputs(root, files):
    """build が掃除する追加ファイルを生成物の照合でも検出する。"""
    current = {path.casefold() for path in files}
    directory = root / DIRECTORY
    for path in directory.glob("*/*.md"):
        if path.is_symlink() or path.parent.is_symlink() or not path.is_file() \
                or path.parent.name not in ("items", "_project", "changes"):
            continue
        if not _is_current(path, root, current):
            lines = path.read_text(encoding="utf-8", errors="replace").splitlines()[:30]
            # 旧形式の項目ページはフロントマターで生成物を識別する。
            if (lines and lines[0].strip() == HEADER) or \
                    "generated: TORA build" in lines:
                yield path
    # 旧形式も含め、画像の内容と生成時の名前が一致する場合だけ掃除する。
    for path in (root / ASSETS).glob("*"):
        if (not path.is_symlink() and path.is_file()
                and re.fullmatch(r"(?:[0-9a-f]{32}|[0-9a-f]{64})\.(?:png|svg)", path.name)
                and not _is_current(path, root, current)
                and path.name == asset_name(path.read_bytes(), legacy=len(path.stem) == 64)):
            yield path


def build(project, revision, units):
    files = render(project, revision, units)
    for path in files:
        output = project.root
        for part in Path(path).parts:
            output = output / part
            if output.is_symlink():
                raise ValueError(f"生成先にシンボリックリンクがあります（{path}）。")
    stale = list(extra_outputs(project.root, files))
    for path, content in files.items():
        output = project.root / path
        output.parent.mkdir(parents=True, exist_ok=True)
        output.write_bytes(file_bytes(content))
    for path in stale:
        path.unlink()
    _save_build_record(project, revision, units, files)
    return list(files)
