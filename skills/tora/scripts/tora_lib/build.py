"""全体版と承認依頼の詳細を生成する。

描画は現行版からコピーした render_md / render_html が担い、正本から
現行形式への写像は legacy.py が担う。依頼の詳細は、提示した差分と
対象・上流だけを単一のMarkdownとHTMLにまとめる。
"""

from pathlib import Path, PurePosixPath
import re

from . import legacy, render_html, render_md
from .images import asset_name
from .project import check_text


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


def _page_key(path):
    if path == "specs/spec.md":
        return "index"
    name = PurePosixPath(path).name[:-3]
    if "/items/" in path:
        return name
    return name


def _anchor(text):
    s = re.sub(r"[^\w\- ]", "", str(text).strip().lower(), flags=re.UNICODE)
    return s.replace(" ", "-")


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
    keys = {path: _page_key(path) for path in selected}
    # 登録簿の行などの明示アンカー（<a id="上限"></a>）もページ名で
    # 修飾する。修飾しないと、別の登録簿に同じキーがある場合や、
    # 用語が index・項目IDと同名の場合に id が重複して、リンクが
    # 別の登録簿・ページへ飛んでしまう。
    anchor_pattern = re.compile(r'<a id="([^"]+)"></a>')
    # リンク文字列中のエスケープ済み角括弧（\]）で切れないよう、
    # \. を1文字として読み進める。\[ で始まる文章はリンクではない。
    link_pattern = re.compile(r"(?<!\\)\[((?:\\.|[^\]\\])*)\]\(([^)\s]+)\)")
    out = [HEADER, ""]
    for path in selected:
        key = keys[path]
        text = files[path]
        if text.startswith(HEADER):
            text = text[len(HEADER):].lstrip("\n")
        if text.startswith("---\n"):
            text = text.split("\n---\n", 1)[1].lstrip("\n")
        lines = text.rstrip("\n").splitlines()
        # 見出しアンカーは明示アンカーとも突き合わせる。用語
        # 「用語集」のように定義行アンカーと見出しスラッグが
        # 同じだと id が重複し、定義リンクが見出し（ページ先頭）
        # へ飛んでしまう。明示アンカーは見出しより後に現れる
        # ため、先に集めておく（フェンス内は対象外）。
        used = set()
        scan_fence = None
        for line in lines:
            fence_match = re.match(r"^ {0,3}(`{3,}|~{3,})(.*)$", line)
            if scan_fence is None and fence_match and not (
                    fence_match.group(1)[0] == "`"
                    and "`" in fence_match.group(2)):
                scan_fence = (fence_match.group(1)[0],
                              len(fence_match.group(1)))
                continue
            if scan_fence is not None:
                if fence_match and fence_match.group(1)[0] == scan_fence[0] \
                        and len(fence_match.group(1)) >= scan_fence[1] \
                        and not fence_match.group(2).strip():
                    scan_fence = None
                continue
            used.update(anchor_pattern.findall(line))
        seen = {}
        body = [f'<a id="{key}"></a>', ""]
        fence = None
        for line in lines:
            fence_match = re.match(r"^ {0,3}(`{3,}|~{3,})(.*)$", line)
            if fence is None and fence_match and not (
                    fence_match.group(1)[0] == "`" and "`" in fence_match.group(2)):
                fence = (fence_match.group(1)[0], len(fence_match.group(1)))
                body.append(line)
                continue
            if fence is not None:
                if fence_match and fence_match.group(1)[0] == fence[0] \
                        and len(fence_match.group(1)) >= fence[1] \
                        and not fence_match.group(2).strip():
                    fence = None
                body.append(line)
                continue
            # 目次（render_md）と同じく、全見出しレベルを文書順に
            # 予約して採番する。説明文中の ###/#####/###### 見出しが
            # 生成節と同名だと、#/## だけ採番すると明示アンカー名が
            # 目次断片とずれてリンクが切れる。明示アンカー自体は
            # 従来どおり #/## 見出しにだけ付ける。
            heading = re.match(r"^ {0,3}#{1,6}(?:[ \t]+(.*))?$", line)
            if heading:
                heading_text = re.sub(
                    r"[ \t]+#+$", "", (heading.group(1) or "").strip())
                base = _anchor(heading_text)
                number = seen.get(base, 0)
                slug = base if number == 0 else f"{base}-{number}"
                while slug in used:
                    number += 1
                    slug = f"{base}-{number}"
                seen[base] = number + 1
                used.add(slug)
                if re.match(r"^#{1,2} ", line):
                    body.append(f'<a id="{key}/{slug}"></a>')
                    body.append("")
            def rewrite(match, _path=path, _key=key):
                label, target = match.group(1), match.group(2)
                if re.match(r"^[a-z][a-z0-9+.-]*:", target):
                    return match.group(0)
                target_path, _, fragment = target.partition("#")
                if not target_path:
                    return f"[{label}](#{_key}/{fragment})"
                resolved = PurePosixPath(_path).parent.joinpath(target_path)
                parts = []
                for part in resolved.parts:
                    if part == "..":
                        if parts:
                            parts.pop()
                    elif part != ".":
                        parts.append(part)
                dest = "/".join(parts)
                if dest not in keys:
                    return label
                if fragment:
                    return f"[{label}](#{keys[dest]}/{fragment})"
                return f"[{label}](#{keys[dest]})"
            # インラインコード中のリンク記法の例やアンカー例は
            # 書き換えない。
            parts = []
            last = 0
            for match in re.finditer(r"(`+)(?:(?!\1).)*?\1", line):
                parts.append(line[last:match.start()])
                parts.append(match.group(0))
                last = match.end()
            parts.append(line[last:])
            body.append("".join(
                part if i % 2 else link_pattern.sub(
                    rewrite, anchor_pattern.sub(
                        lambda m: f'<a id="{key}/{m.group(1)}"></a>', part))
                for i, part in enumerate(parts)))
        out += body + ["", "---", ""]
    return "\n".join(out).rstrip("\n") + "\n"


def render(project, revision, units, scope=None, changes=None):
    """生成物の {path: content} を返す。scope指定時は単一ファイル版。"""
    data = legacy.convert(project, revision, units, scope=scope, delta=changes)
    markdown = render_md.render_markdown(data)
    html = render_html.render_html(data)
    # 単一版の組み立てで制御文字が行区切りとして消える前に検査する。
    check_text(markdown, "生成物")
    check_text(html, "生成物 specs/spec.html")
    if scope is not None:
        return {"specs/spec.md": _single_markdown(markdown), "specs/spec.html": html}
    files = {**markdown, "specs/spec.html": html, str(ASSETS / "overview.svg"): data["overview"]}
    for image in data["images"].values():
        files[str(ASSETS / asset_name(image))] = image
    return files


def file_bytes(content):
    return content if isinstance(content, bytes) else content.encode()


def build(project, revision, units):
    files = render(project, revision, units)
    directory = project.root / DIRECTORY
    for path in files:
        output = project.root
        for part in Path(path).parts:
            output = output / part
            if output.is_symlink():
                raise ValueError(f"生成先にシンボリックリンクがあります（{path}）。")
    stale = []
    for path in directory.glob("*/*.md"):
        if path.is_symlink() or path.parent.is_symlink() \
                or path.parent.name not in ("items", "_project", "changes"):
            continue
        if str(path.relative_to(project.root)) not in files:
            lines = path.read_text(encoding="utf-8").splitlines()[:30]
            if (lines and lines[0].strip() == HEADER) or \
                    "generated: TORA build" in lines:
                stale.append(path)
    # 画面イメージは生成時のハッシュと一致するファイルだけを掃除する。
    for path in (project.root / ASSETS).glob("*"):
        if (not path.is_symlink() and path.is_file() and re.fullmatch(r"[0-9a-f]{64}\.(?:png|svg)", path.name)
                and str(path.relative_to(project.root)) not in files
                and path.name == asset_name(path.read_bytes())):
            stale.append(path)
    for path, content in files.items():
        output = project.root / path
        output.parent.mkdir(parents=True, exist_ok=True)
        output.write_bytes(file_bytes(content))
    for path in stale:
        path.unlink()
    return list(files)
