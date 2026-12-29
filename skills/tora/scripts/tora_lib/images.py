"""画面イメージ（PNG・SVG）を検証し、版の計算と描画で同じバイト列を使う。"""

import base64
from hashlib import sha256
import re
import struct
import zlib
from xml.etree import ElementTree


PNG_SIGNATURE = b"\x89PNG\r\n\x1a\n"
MAX_BYTES = 8 * 1024 * 1024
DISPLAY_CHUNKS = {b"gAMA": 4, b"pHYs": 9, b"sRGB": 1}
CHANNELS = {0: 1, 2: 3, 3: 1, 4: 2, 6: 4}
DEPTHS = {0: (1, 2, 4, 8, 16), 2: (8, 16), 3: (1, 2, 4, 8), 4: (8, 16), 6: (8, 16)}
# 各パスの開始座標と刻み (x, y, dx, dy)
ADAM7 = ((0, 0, 8, 8), (4, 0, 8, 8), (0, 4, 4, 8), (2, 0, 4, 4),
         (0, 2, 2, 4), (1, 0, 2, 2), (0, 1, 1, 2))


def read_image(root, source, name):
    # スキーマでファイル名の各成分を制限済み。親も含めてリンクをたどらない。
    path = root
    for part in (*source.parts, "assets", *name.split("/")):
        path = path / part
        if path.is_symlink():
            raise ValueError("シンボリックリンクは使えません。")
    if not path.is_file():
        raise ValueError("画像ファイルがありません。")
    with path.open("rb") as stream:
        data = stream.read(MAX_BYTES + 1)
    if len(data) > MAX_BYTES:
        raise ValueError("画像は8 MiB以下にしてください。")
    if name.endswith(".png"):
        if not _valid_png(data):
            raise ValueError("有効なPNG画像を指定してください。")
    elif name.endswith(".svg"):
        error = svg_error(data)
        if error:
            raise ValueError(error)
    else:
        raise ValueError("画面イメージは .png か .svg にしてください。")
    return data


# 旧名。PNG・SVGの両方を読む。
read_png = read_image


def valid_pixels(pixels, width, height, bits, interlace):
    """空のパスを除き、各行のフィルタ1バイトと端数を切り上げた画素列を検査する。"""
    passes = ADAM7 if interlace else ((0, 0, 1, 1),)
    rows = []
    for x, y, dx, dy in passes:
        columns = len(range(x, width, dx))
        count = len(range(y, height, dy))
        if columns and count:
            rows.append((1 + (columns * bits + 7) // 8, count))
    expected = sum(stride * count for stride, count in rows)
    decoder = zlib.decompressobj()
    try:
        raw = decoder.decompress(pixels, expected + 1)
    except zlib.error:
        return False
    if len(raw) != expected or not decoder.eof or decoder.unused_data:
        return False
    start = 0
    for stride, count in rows:
        end = start + stride * count
        if any(value > 4 for value in raw[start:end:stride]):
            return False
        start = end
    return True


def valid_png(data):
    try:
        return _valid_png(data)
    except ValueError:
        return False


def _valid_png(data):
    if not data.startswith(PNG_SIGNATURE):
        return False
    offset = len(PNG_SIGNATURE)
    pixels = bytearray()
    palette = 0
    ancillary = set()
    started = False
    previous = None
    while offset + 12 <= len(data):
        size, kind = struct.unpack_from(">I4s", data, offset)
        end = offset + 8 + size
        if end + 4 > len(data) or zlib.crc32(data[offset + 4:end]) != int.from_bytes(data[end:end + 4], "big"):
            return False
        chunk = data[offset + 8:end]
        if offset == len(PNG_SIGNATURE):
            if kind != b"IHDR" or size != 13:
                return False
            width, height, depth, color, compression, filtering, interlace = struct.unpack(">IIBBBBB", chunk)
            if not (0 < width <= 8192 and 0 < height <= 8192 and width * height <= 16_000_000):
                return False
            if compression or filtering or interlace not in (0, 1):
                return False
            if depth not in DEPTHS.get(color, ()):
                return False
        elif kind == b"PLTE":
            if palette or started or color in (0, 4):
                return False
            if not 0 < size <= 768 or size % 3 or (color == 3 and size // 3 > 1 << depth):
                return False
            palette = size // 3
        elif kind == b"tRNS" or kind in DISPLAY_CHUNKS:
            if started or kind in ancillary:
                return False
            ancillary.add(kind)
            if kind == b"tRNS":
                if color == 3:
                    if not 0 < size <= palette:
                        return False
                elif size != {0: 2, 2: 6}.get(color):
                    return False
            elif size != DISPLAY_CHUNKS[kind]:
                return False
            elif kind != b"pHYs" and palette:
                return False
            elif kind == b"sRGB" and chunk[0] > 3:
                return False
            elif kind == b"pHYs" and chunk[-1] > 1:
                return False
        elif kind == b"IDAT":
            if (color == 3 and not palette) or (started and previous != b"IDAT"):
                return False
            started = True
            pixels.extend(chunk)
        elif kind == b"IEND":
            if size or end + 4 != len(data) or not pixels:
                return False
            return valid_pixels(pixels, width, height, CHANNELS[color] * depth, interlace)
        elif not kind.isalpha() or not kind[:1].islower() or not kind[2:3].isupper():
            return False
        else:
            raise ValueError(f"補助チャンク {kind.decode('ascii')} は使用できません。"
                             "メタデータなどの許可されていないチャンクを除去したPNGを再登録してください。")
        previous = kind
        offset = end + 4
    return False


def data_uri(mime, data):
    return f"data:{mime};base64," + base64.b64encode(data).decode("ascii")


def asset_name(image, *, legacy=False):
    suffix = ".png" if image.startswith(PNG_SIGNATURE) else ".svg"
    # 画像の重複排除とリンクの安定性には先頭128ビットを使う。
    return sha256(image).hexdigest()[:64 if legacy else 32] + suffix


SVG_ELEMENTS = {
    "svg", "g", "defs", "title", "desc", "style", "symbol", "use",
    "path", "rect", "circle", "ellipse", "line", "polyline", "polygon",
    "text", "tspan", "textPath", "linearGradient", "radialGradient",
    "stop", "clipPath", "mask", "pattern", "marker", "filter",
    "feGaussianBlur", "feOffset", "feFlood", "feComposite", "feMerge",
    "feMergeNode", "feColorMatrix", "feDropShadow",
}
SVG_NAMESPACE = "http://www.w3.org/2000/svg"
XML_NAMESPACE = "http://www.w3.org/XML/1998/namespace"
XLINK_NAMESPACE = "http://www.w3.org/1999/xlink"
_REFERENCE = re.compile(r"url\(\s*['\"]?([^)'\"]+)")
_FORBIDDEN_TEXT = ("javascript:", "vbscript:", "data:", "@import",
                   "@font-face", "image-set(", "cross-fade(", "expression(")


def _local(name):
    return name.rsplit("}", 1)[-1]


def _namespace(name):
    return name[1:].split("}", 1)[0] if name.startswith("{") else ""


def _dimension(value):
    match = re.fullmatch(r"(\d+(?:\.\d+)?)(px)?", (value or "").strip())
    return float(match.group(1)) if match else None


def svg_error(data):
    """安全に掲載できるSVGならNone、そうでなければ理由を返す。

    画面イメージは生成HTMLやMarkdownの資産として開かれることがあるため、
    script、外部参照、イベント属性、埋め込みHTML、実体参照を認めない。
    参照は同一文書内の断片（#id）だけに限る。
    """
    try:
        text = data.decode("utf-8-sig")
    except UnicodeDecodeError:
        return "有効なSVG画像を指定してください（UTF-8で保存してください）。"
    if any(ord(ch) < 0x20 and ch not in "\t\n\r" for ch in text):
        return "有効なSVG画像を指定してください（制御文字を含められません）。"
    lowered = text.lower()
    if "<!doctype" in lowered or "<!entity" in lowered:
        return "DOCTYPEやENTITYを含むSVGは使えません。除去して再登録してください。"
    if "<!--" in text:
        return "コメントを含むSVGは使えません。メタデータやコメントを除去して再登録してください。"
    body = text.lstrip()
    if re.match(r"<\?xml\s", body):
        end = body.find("?>")
        if end < 0:
            return "有効なSVG画像を指定してください。"
        body = body[end + 2:]
    if "<?" in body:
        return "処理命令を含むSVGは使えません。除去して再登録してください。"
    try:
        root = ElementTree.fromstring(text)
    except ElementTree.ParseError:
        return "有効なSVG画像を指定してください。"
    if _local(root.tag) != "svg" or _namespace(root.tag) != SVG_NAMESPACE:
        return "有効なSVG画像を指定してください（ルートは xmlns=\"http://www.w3.org/2000/svg\" のsvg要素にしてください）。"
    view_box = (root.get("viewBox") or "").replace(",", " ").split()
    if len(view_box) == 4:
        try:
            _, _, width, height = (float(value) for value in view_box)
        except ValueError:
            return "有効なSVG画像を指定してください（viewBoxが不正です）。"
        if not (0 < width <= 8192 and 0 < height <= 8192):
            return "SVGの縦横は各8192以下にしてください。"
    else:
        width, height = _dimension(root.get("width")), _dimension(root.get("height"))
        if not width or not height or width > 8192 or height > 8192:
            return "SVGにはviewBoxか、8192以下のwidthとheightを指定してください。"
    count = 0
    for element in root.iter():
        count += 1
        if count > 20000:
            return "SVGの要素が多すぎます。"
        if _namespace(element.tag) != SVG_NAMESPACE:
            return "SVG名前空間（xmlns=\"http://www.w3.org/2000/svg\"）の要素だけが使えます。"
        if _local(element.tag) not in SVG_ELEMENTS:
            return (f"SVG要素 {_local(element.tag)} は使えません。"
                    "script、foreignObject、image、a、animateなどは除去して再登録してください。")
        if _local(element.tag) == "style":
            style = "".join(element.itertext()).lower()
            if ("\\" in style or "@" in style
                    or any(word in style for word in _FORBIDDEN_TEXT) or "<" in style):
                return "外部参照やscriptを含むstyleは使えません。"
            if any(not ref.startswith("#") for ref in _REFERENCE.findall(style)):
                return "SVGの参照は同一文書内の #id だけにしてください。"
        for key, value in element.attrib.items():
            name = _local(key).lower()
            namespace = _namespace(key)
            if key == f"{{{XML_NAMESPACE}}}space":
                if value not in ("preserve", "default"):
                    return "xml:space は preserve または default を指定してください。"
            elif namespace and key != f"{{{XLINK_NAMESPACE}}}href":
                prefix = {XML_NAMESPACE: "xml", XLINK_NAMESPACE: "xlink"}.get(namespace)
                attribute = f"{prefix}:{_local(key)}" if prefix else key
                return f"SVGで名前空間付き属性 {attribute} は使えません。"
            if name.startswith("on"):
                return "イベント属性（on〜）を含むSVGは使えません。除去して再登録してください。"
            if "\\" in value:
                return "CSSエスケープ（バックスラッシュ）を含むSVGは使えません。除去して再登録してください。"
            lowered_value = value.strip().lower()
            if name in ("href", "src") and not re.fullmatch(r"#[^\s]+", lowered_value):
                return "SVGの参照は同一文書内の #id だけにしてください。外部参照は使えません。"
            if any(word in lowered_value for word in _FORBIDDEN_TEXT):
                return "scriptや外部参照を含むSVGは使えません。除去して再登録してください。"
            if any(not ref.startswith("#") for ref in _REFERENCE.findall(lowered_value)):
                return "SVGの参照は同一文書内の #id だけにしてください。"
    return None


def valid_svg(data):
    return svg_error(data) is None


def image_mime(image):
    return "image/png" if image.startswith(PNG_SIGNATURE) else "image/svg+xml"
