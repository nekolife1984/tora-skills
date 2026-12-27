"""束縛コメントと定義候補の行を、ファイルの字句に沿って判定する。"""

from html.parser import HTMLParser
from io import BytesIO
import re
import tokenize

import yaml


def python_lines(text):
    # 行番号は LF に統一したテキストと揃える。文字コード宣言も tokenize に従う。
    tokens = tokenize.tokenize(BytesIO(text.encode()).readline)
    comments = set()
    code = set()
    for token in tokens:
        if token.type == tokenize.ERRORTOKEN:
            return set(), set()
        if token.type == tokenize.COMMENT:
            comments.add(token.start[0] - 1)
        elif token.type == tokenize.NAME and not token.line[:token.start[1]].strip():
            code.add(token.start[0] - 1)
    return comments, code


def yaml_comments(text, candidates):
    # PyYAML はコメントを読み飛ばす。引用符、|、> の中の # はスカラーの範囲に入る。
    # PyYAML が物理行と異なる位置で改行を数える場合は行番号で照合できない。
    if re.search(r"[\x85\u2028\u2029]", text):
        return set()
    comments = {line for line, match in candidates.items() if match[0].startswith("#")}
    for token in yaml.scan(text):
        if isinstance(token, yaml.tokens.ScalarToken):
            start, end = token.start_mark, token.end_mark
            comments.difference_update(range(start.line, end.line + bool(end.column)))
    return comments


class HtmlComments(HTMLParser):
    # 属性値に加え、テキストとして扱われる要素内のコメント風の行も除く。
    CDATA_CONTENT_ELEMENTS = HTMLParser.CDATA_CONTENT_ELEMENTS + (
        "textarea", "title", "xmp", "iframe", "noembed", "noframes", "plaintext",
    )

    def __init__(self):
        super().__init__()
        self.lines = set()

    def handle_comment(self, data):
        if "\n" not in data:
            self.lines.add(self.getpos()[0] - 1)


# 文字列やコメントをまとまりとして読み飛ばす。閉じ方が不明な箇所から先は判定しない。
QUOTED = r'"(?:\\[\s\S]|[^"\\\n])*"|' + r"'(?:\\[\s\S]|[^'\\\n])*'"
BLOCK = r"/\*[\s\S]*?\*/"
# JavaScript・TypeScript・JSX は、前のトークンで < と / の意味を決める字句走査で判定する。
# 判別できない < は比較などの演算子として読み進め、走査を止めない。
# 候補から除くのは、文字列・テンプレート文字列・コメント・JSX本文の内側だけである。
# 型パラメータや型引数の中身は通常のトークンとして読むため、関数型の => や
# 複数行の制約でも行番号がずれない。閉じていない文字列とブロックコメントでだけ止める。
JS_IDENT = re.compile(r"[^\W\d$][\w$]*|\$[\w$]*")
JS_NUMBER = re.compile(r"\d[\w.]*")
JS_PUNCT = re.compile(
    r">>>=|\.\.\.|===|!==|>>>|<<=|>>=|\*\*=|&&=|\|\|=|\?\?=|=>|\+\+|--|<<|>>|<=|>=|"
    r"==|!=|&&|\|\||\?\?|\?\.|\+=|-=|\*=|/=|%=|&=|\|=|\^=|\*\*|."
)
JSX_NAME = r"[\w$][\w$.:-]*"
JSX_OPEN = re.compile(r"<(" + JSX_NAME + r")(?=[\s/>])")
JSX_NAMED_TYPE_ARGUMENTS = re.compile(r"<(" + JSX_NAME + r")<")
JSX_CLOSE = re.compile(r"</(" + JSX_NAME + r")?\s*>")
JS_GAP = r"(?:\s|/\*[\s\S]*?\*/|//[^\n]*\n)*"
TSX_TYPE_PARAMETERS = re.compile(
    r"<" + JS_GAP + r"(?:const" + JS_GAP + r")?(?:[^\W\d$][\w$]*|\$[\w$]*)" + JS_GAP + r"(?:,|extends\b|=)")
TSX_BARE_TYPE_PARAMETERS = re.compile(
    r"<" + JS_GAP + r"(const" + JS_GAP + r")?([^\W\d$][\w$]*|\$[\w$]*)" + JS_GAP + r">")
# 内蔵要素名は型パラメータ名にしない。<pre> や <code> に署名風の本文を
# 表示する形を、型位置の関数型と誤認しないためである。
JSX_INTRINSIC_TAGS = {
    "a", "abbr", "address", "area", "article", "aside", "audio", "b", "base",
    "bdi", "bdo", "blockquote", "body", "br", "button", "canvas", "caption",
    "cite", "code", "col", "colgroup", "data", "datalist", "dd", "del",
    "details", "dfn", "dialog", "div", "dl", "dt", "em", "embed", "fieldset",
    "figcaption", "figure", "footer", "form", "h1", "h2", "h3", "h4", "h5",
    "h6", "head", "header", "hgroup", "hr", "html", "i", "iframe", "img",
    "input", "ins", "kbd", "label", "legend", "li", "link", "main", "map",
    "mark", "menu", "meta", "meter", "nav", "noscript", "object", "ol",
    "optgroup", "option", "output", "p", "picture", "portal", "pre",
    "progress", "q", "rp", "rt", "ruby", "s", "samp", "script", "search",
    "section", "select", "slot", "small", "source", "span", "strong",
    "style", "sub", "summary", "sup", "table", "tbody", "td", "template",
    "textarea", "tfoot", "th", "thead", "time", "title", "tr", "track",
    "u", "ul", "var", "video", "wbr",
    "animate", "animateMotion", "animateTransform", "circle", "clipPath",
    "defs", "desc", "ellipse", "feBlend", "feColorMatrix",
    "feComponentTransfer", "feComposite", "feConvolveMatrix",
    "feDiffuseLighting", "feDisplacementMap", "feDistantLight", "feDropShadow",
    "feFlood", "feFuncA", "feFuncB", "feFuncG", "feFuncR", "feGaussianBlur",
    "feImage", "feMerge", "feMergeNode", "feMorphology", "feOffset",
    "fePointLight", "feSpecularLighting", "feSpotLight", "feTile",
    "feTurbulence", "filter", "foreignObject", "g", "image", "line",
    "linearGradient", "marker", "mask", "metadata", "mpath", "path",
    "pattern", "polygon", "polyline", "radialGradient", "rect", "stop",
    "svg", "switch", "symbol", "text", "textPath", "tspan", "use", "view",
}
JS_NON_OPERAND_WORDS = {
    "abstract", "as", "asserts", "async", "await", "case", "catch", "class",
    "const", "declare", "default", "delete", "do", "else", "enum", "export",
    "extends", "finally", "for", "from", "function", "if", "implements",
    "import", "in", "infer", "instanceof", "interface", "keyof", "let",
    "module", "namespace", "new", "of", "private", "protected", "public",
    "readonly", "return", "satisfies", "static", "switch", "throw", "try",
    "type", "typeof", "unique", "var", "void", "while", "with", "yield",
}
JS_CONTROL_WORDS = {"catch", "for", "if", "switch", "while", "with"}


def scan_type_arguments(text, start):
    """JSX要素名の直後の型引数を、対応する > まで読み飛ばす。

    関数型の => の > は閉じ括弧ではない。文字列・テンプレート・コメントの中の
    括弧は数えない。対応が取れなければ None を返し、呼び出し側は演算子として読む。
    """
    depth = 0
    position = start
    while position < len(text):
        char = text[position]
        if char in "\"'":
            end = position + 1
            while end < len(text) and text[end] not in (char, "\n"):
                end += 2 if text[end] == "\\" else 1
            if end >= len(text) or text[end] == "\n":
                return None
            position = end + 1
            continue
        if char == "`":
            end = scan_template(text, position)
            if end is None:
                return None
            position = end
            continue
        if text.startswith("//", position):
            end = text.find("\n", position)
            if end < 0:
                return None
            position = end
            continue
        if text.startswith("/*", position):
            end = text.find("*/", position + 2)
            if end < 0:
                return None
            position = end + 2
            continue
        if text.startswith("=>", position):
            position += 2
            continue
        if char == "<":
            depth += 1
        elif char == ">":
            depth -= 1
            if depth == 0:
                return position + 1
        elif char == ";" and depth == 1:
            return None
        position += 1
    return None


def scan_template(text, start):
    """テンプレート文字列の終わりの次の位置を返す。式の中の入れ子も追う。"""
    position = start + 1
    while position < len(text):
        char = text[position]
        if char == "\\":
            position += 2
        elif char == "`":
            return position + 1
        elif text.startswith("${", position):
            end = scan_braced(text, position + 1)
            if end is None:
                return None
            position = end
        else:
            position += 1
    return None


def scan_braced(text, start, opening="{", closing="}"):
    """開き括弧から対応する閉じ括弧の次の位置まで、文字列とコメントを除いて数える。"""
    depth = 0
    position = start
    while position < len(text):
        char = text[position]
        if char in "\"'":
            end = position + 1
            while end < len(text) and text[end] not in (char, "\n"):
                end += 2 if text[end] == "\\" else 1
            if end >= len(text) or text[end] == "\n":
                return None
            position = end + 1
            continue
        if char == "`":
            end = scan_template(text, position)
            if end is None:
                return None
            position = end
            continue
        if text.startswith("//", position):
            end = text.find("\n", position)
            if end < 0:
                return None
            position = end
            continue
        if text.startswith("/*", position):
            end = text.find("*/", position + 2)
            if end < 0:
                return None
            position = end + 2
            continue
        if char == opening:
            depth += 1
        elif char == closing:
            depth -= 1
            if depth == 0:
                return position + 1
        position += 1
    return None


def tsx_bare_type_parameters(text, start):
    """裸の <T> や <const T> が型パラメータかどうかを、後続の形で決める。

    型位置の関数型・呼び出しシグネチャは <T>(引数: 型) => 型 や
    <T>(引数: 型): 型 の形になる。JSX要素 <T>(hello)</T> と分けるため、
    引数が空か型注釈のコロンを含み、閉じ括弧の後に => か : が続く場合だけ
    型パラメータとする。const 修飾子は要素名にできないため、後続が ( なら型とする。
    内蔵要素名は型パラメータにしない。署名風の本文を表示する要素と分けるため、
    文の終わりより前に同じ名前の閉じタグが現れる場合も要素とする。
    """
    match = TSX_BARE_TYPE_PARAMETERS.match(text, start)
    if not match:
        return False
    gap = re.compile(JS_GAP)
    position = gap.match(text, match.end()).end()
    if position >= len(text) or text[position] != "(":
        return False
    if match[1]:
        return True
    if match[2] in JSX_INTRINSIC_TAGS:
        return False
    end = scan_braced(text, position, "(", ")")
    if end is None:
        return False
    parameters = text[position + 1:end - 1].strip()
    if parameters and ":" not in parameters:
        return False
    position = gap.match(text, end).end()
    if not (text.startswith("=>", position) or text[position:position + 1] == ":"):
        return False
    return not jsx_closing_tag_ahead(text, match.end(), match[2])


def jsx_closing_tag_ahead(text, start, name):
    """文の終わりより前に同じ名前の閉じタグが現れるかどうかを返す。

    括弧の深さが戻る前に現れる閉じタグは、この要素のものとみなす。
    深さ0の ; や、囲んでいる括弧を閉じる記号が先に現れれば文の終わりとする。
    """
    closing = re.compile(r"</" + re.escape(name) + r"\s*>")
    depth = 0
    position = start
    while position < len(text):
        if depth == 0 and closing.match(text, position):
            return True
        char = text[position]
        if char in "\"'":
            end = position + 1
            while end < len(text) and text[end] not in (char, "\n"):
                end += 2 if text[end] == "\\" else 1
            position = end + 1 if end < len(text) and text[end] == char else position + 1
            continue
        if char == "`":
            end = scan_template(text, position)
            position = end if end is not None else position + 1
            continue
        if text.startswith("//", position):
            end = text.find("\n", position)
            position = len(text) if end < 0 else end
            continue
        if text.startswith("/*", position):
            end = text.find("*/", position + 2)
            position = len(text) if end < 0 else end + 2
            continue
        if char in "([{":
            depth += 1
        elif char in ")]}":
            if depth == 0:
                return False
            depth -= 1
        elif char == ";" and depth == 0:
            return False
        elif char == "\n" and depth == 0 and re.match(
                r"\s*(?:abstract|async|class|const|declare|enum|export|function|"
                r"import|interface|let|namespace|type|var)\b", text[position + 1:]):
            return False
        position += 1
    return False


def javascript_lines(text, jsx):
    """コメント行と、行頭の定義を検査できる行を返す。

    文脈の積み重ねで、テンプレート文字列・JSX属性・JSX本文・波括弧内の式を追う。
    < は直前のトークンが式の終わりなら比較や型引数として読み進め、式の始まりで
    要素の形をしていれば JSX として読む。どちらでもなければ演算子として読み進める。
    """
    comments = set()
    hidden = set()
    total_lines = text.count("\n") + 1
    position = 0
    line = 0
    # 文脈: [種類, 波括弧の深さ, 直前が式の終わりか, 要素名, 直前の語, その前の語]
    stack = [["code", 0, False, None, "", ""]]
    parentheses = []

    def advance(end):
        nonlocal position, line
        line += text.count("\n", position, end)
        position = end

    def advance_hidden(end):
        start_line = line
        advance(end)
        hidden.update(range(start_line + 1, line + 1))

    def finish():
        return comments, set(range(total_lines)) - hidden

    if text.startswith("#!"):
        advance(text.find("\n") + 1 if "\n" in text else len(text))

    while position < len(text):
        frame = stack[-1]
        mode = frame[0]
        char = text[position]

        if mode == "template":
            if char == "\\":
                advance(min(position + 2, len(text)))
            elif char == "`":
                advance(position + 1)
                stack.pop()
                if stack and stack[-1][0] == "code":
                    stack[-1][2] = True
                    stack[-1][4] = ""
            elif text.startswith("${", position):
                advance(position + 2)
                stack.append(["code", 0, False, None, "", ""])
            else:
                end = position
                while end < len(text) and text[end] not in "\\`$":
                    end += 1
                if end == position:
                    end += 1
                advance_hidden(end)
            continue

        if mode == "jsx_text":
            if char == "{":
                advance(position + 1)
                stack.append(["code", 0, False, None, "", ""])
            elif char == "<":
                closing = JSX_CLOSE.match(text, position)
                if closing and closing[1] == frame[3]:
                    advance_hidden(closing.end())
                    stack.pop()
                    if stack and stack[-1][0] == "code":
                        stack[-1][2] = True
                        stack[-1][4] = ""
                elif text.startswith("<>", position):
                    advance(position + 2)
                    stack.append(["jsx_text", 0, False, None, "", ""])
                elif opening := JSX_OPEN.match(text, position):
                    advance(opening.end())
                    stack.append(["jsx_tag", 0, False, opening[1], "", ""])
                elif named := JSX_NAMED_TYPE_ARGUMENTS.match(text, position):
                    end = scan_type_arguments(text, position + named.end() - 1)
                    if end is not None and text[end:end + 1] in (" ", "\t", "\n", "/", ">"):
                        advance_hidden(end)
                        stack.append(["jsx_tag", 0, False, named[1], "", ""])
                    else:
                        advance(position + 1)
                else:
                    advance(position + 1)
            else:
                end = position
                while end < len(text) and text[end] not in "<{":
                    end += 1
                advance_hidden(end)
            continue

        if mode == "jsx_tag":
            if text.startswith("/>", position):
                advance(position + 2)
                stack.pop()
                if stack and stack[-1][0] == "code":
                    stack[-1][2] = True
                    stack[-1][4] = ""
            elif char == ">":
                advance(position + 1)
                frame[0] = "jsx_text"
            elif char == "{":
                advance(position + 1)
                stack.append(["code", 0, False, None, "", ""])
            elif char in "\"'":
                end = text.find(char, position + 1)
                if end < 0:
                    hidden.update(range(line + 1, total_lines))
                    return finish()
                advance_hidden(end + 1)
            elif char.isspace():
                end = position
                while end < len(text) and text[end].isspace():
                    end += 1
                advance(end)
            else:
                end = position
                while end < len(text) and not text[end].isspace() and text[end] not in "{<>\"'":
                    if text.startswith("/>", end):
                        break
                    end += 1
                advance(max(end, position + 1))
            continue

        # code
        if char.isspace():
            end = position
            while end < len(text) and text[end].isspace():
                end += 1
            advance(end)
            continue
        if text.startswith("//", position):
            comments.add(line)
            end = text.find("\n", position)
            advance(len(text) if end < 0 else end)
            continue
        if text.startswith("/*", position):
            end = text.find("*/", position + 2)
            if end < 0:
                hidden.update(range(line + 1, total_lines))
                return finish()
            start_line = line
            token = text[position:end + 2]
            advance_hidden(end + 2)
            if "\n" not in token:
                comments.add(start_line)
            elif token.startswith("/**") and token != "/**/":
                comments.update(range(start_line + 1, line))
            continue
        if char in "\"'":
            end = position + 1
            while end < len(text) and text[end] not in (char, "\n"):
                end += 2 if text[end] == "\\" else 1
            if end >= len(text) or text[end] == "\n":
                hidden.update(range(line + 1, total_lines))
                return finish()
            advance_hidden(end + 1)
            frame[2] = True
            frame[4] = ""
            continue
        if char == "`":
            advance(position + 1)
            stack.append(["template", 0, False, None, "", ""])
            continue
        if char == "/" and not frame[2]:
            end = position + 1
            in_class = False
            while end < len(text) and text[end] != "\n":
                if text[end] == "\\":
                    end += 2
                    continue
                if text[end] == "[":
                    in_class = True
                elif text[end] == "]":
                    in_class = False
                elif text[end] == "/" and not in_class:
                    break
                end += 1
            if end < len(text) and text[end] == "/" and end > position + 1:
                flags = JS_IDENT.match(text, end + 1)
                advance(flags.end() if flags else end + 1)
                frame[2] = True
                frame[4] = ""
                continue
            advance(position + 1)
            frame[2] = False
            frame[4] = ""
            continue
        if char == "<" and jsx and not frame[2] and not text.startswith(("<<", "<="), position):
            if text.startswith("<>", position):
                advance(position + 2)
                stack.append(["jsx_text", 0, False, None, "", ""])
                continue
            if TSX_TYPE_PARAMETERS.match(text, position) or tsx_bare_type_parameters(text, position):
                advance(position + 1)
                frame[2] = False
                frame[4] = ""
                continue
            if opening := JSX_OPEN.match(text, position):
                advance(opening.end())
                stack.append(["jsx_tag", 0, False, opening[1], "", ""])
                continue
            if named := JSX_NAMED_TYPE_ARGUMENTS.match(text, position):
                end = scan_type_arguments(text, position + named.end() - 1)
                if end is not None and text[end:end + 1] in (" ", "\t", "\n", "/", ">"):
                    advance_hidden(end)
                    stack.append(["jsx_tag", 0, False, named[1], "", ""])
                    continue
            advance(position + 1)
            frame[2] = False
            frame[4] = ""
            continue
        if char == "{":
            frame[1] += 1
            advance(position + 1)
            frame[2] = False
            frame[4] = ""
            continue
        if char == "}":
            advance(position + 1)
            if frame[1] > 0:
                frame[1] -= 1
                frame[2] = False
            elif len(stack) > 1:
                stack.pop()
            else:
                frame[2] = False
            frame[4] = ""
            continue
        if char == "(":
            parentheses.append(frame[4] in JS_CONTROL_WORDS
                               or (frame[4] == "await" and frame[5] == "for"))
            advance(position + 1)
            frame[2] = False
            frame[4] = ""
            continue
        if char == ")":
            control = parentheses.pop() if parentheses else False
            advance(position + 1)
            frame[2] = not control
            frame[4] = ""
            continue
        if char == "[":
            advance(position + 1)
            frame[2] = False
            frame[4] = ""
            continue
        if char == "]":
            advance(position + 1)
            frame[2] = True
            frame[4] = ""
            continue
        if char == "#" and (match := JS_IDENT.match(text, position + 1)):
            advance(match.end())
            frame[2] = True
            frame[4] = ""
            continue
        if match := JS_IDENT.match(text, position):
            word = match[0]
            advance(match.end())
            frame[2] = word not in JS_NON_OPERAND_WORDS
            frame[5] = frame[4]
            frame[4] = word
            continue
        if match := JS_NUMBER.match(text, position):
            advance(match.end())
            frame[2] = True
            frame[4] = ""
            continue
        match = JS_PUNCT.match(text, position)
        token = match[0]
        if token == "?." and text[match.end():match.end() + 1].isdigit():
            token = "?"
            advance(position + 1)
        else:
            advance(match.end())
        if token in ("++", "--"):
            pass  # 前置でも後置でも、直前の式の終わりかどうかを引き継ぐ
        elif token == "!":
            frame[2] = frame[2]  # 後置の非null断言は式の終わりのまま
        else:
            frame[2] = False
        frame[4] = ""
    return finish()

SQL_TOKEN = re.compile(
    r"""--[^\n]*|/\*[\s\S]*?\*/|"""
    r"""'(?:''|[^'])*'|"(?:""|[^"])*"|\x60(?:\x60\x60|[^\x60])*\x60|\[(?:\]\]|[^\]])*\]|"""
    r"""\$(?:[a-zA-Z_]\w*)?\$|/\*|['"\x60\[]"""
)


def sql_lines(text):
    lines = set()
    hidden = set()
    position = line = 0
    while match := SQL_TOKEN.search(text, position):
        token = match[0]
        line += text.count("\n", position, match.start())
        position = match.end()
        if token.startswith("$"):
            end = text.find(token, position)
            if end < 0:
                break
            position = end + len(token)
        elif token.startswith(("--", "/*")):
            if token.startswith("/*") and (token == "/*" or "/*" in token[2:]):
                break
            if "\n" not in token:
                lines.add(line)
        elif len(token) == 1 or "\\" in token:
            break
        end = line + text.count("\n", match.start(), position)
        hidden.update(range(line + 1, end + 1))
        line = end
    else:
        line += text.count("\n", position)
    return lines, set(range(line + 1)) - hidden


SIMPLE_STRING = r"(?P<string>" + QUOTED + r")"
C_TOKEN = re.compile(
    r"(?P<comment>//[^\n]*|" + BLOCK + r")|"
    r'"""|R"|\x60|/\*|' + SIMPLE_STRING + r"""|["']"""
)
GO_TOKEN = re.compile(r"(?P<raw>\x60[^\x60]*\x60)|" + C_TOKEN.pattern)
TOML_TOKEN = re.compile(r"(?P<comment>#[^\n]*)|" + r"""["]{3}|[']{3}|""" + SIMPLE_STRING + r"""|["']""")
SHELL_TOKEN = re.compile(
    r"(?P<comment>^[ \t]*#[^\n]*)|"
    r"""(?P<string>'[^'\n]*'|"[^"$\x60\\\n]*")|"""
    r"""#|<<|\$[({]|\x60|\\|['"]""", re.MULTILINE
)


def simple_lines(text, pattern):
    """通常の引用符とコメントを持つ形式。未対応の区切り記号で走査を止める。"""
    lines = set()
    hidden = set()
    position = line = 0
    for match in pattern.finditer(text):
        token = match[0]
        line += text.count("\n", position, match.start())
        if not match.lastgroup:
            break
        if match.lastgroup == "comment" and "\n" not in token:
            lines.add(line)
        end = line + token.count("\n")
        hidden.update(range(line + 1, end + 1))
        line = end
        position = match.end()
    else:
        line += text.count("\n", position)
    return lines, set(range(line + 1)) - hidden


def lexical_lines(path, text, candidates):
    """コメント行と、行頭の定義を検査できる行を返す。"""
    suffix = path.suffix.lower()
    try:
        if suffix in (".py", ".pyi", ".pyw"):
            return python_lines(text)
        if suffix in (".yaml", ".yml"):
            return yaml_comments(text, candidates), set()
        if suffix in (".js", ".mjs", ".cjs", ".ts", ".mts", ".cts", ".jsx", ".tsx"):
            return javascript_lines(text, suffix in (".jsx", ".tsx"))
        if suffix == ".go":
            return simple_lines(text, GO_TOKEN)
        if suffix in (".c", ".h", ".cpp", ".hpp", ".java"):
            if "\\\n" in text or (suffix == ".java" and "\\u" in text):
                return set(), set()
            return simple_lines(text, C_TOKEN)
        if suffix == ".toml":
            return simple_lines(text, TOML_TOKEN)
        if suffix in (".sh", ".bash"):
            return simple_lines(text, SHELL_TOKEN)
        if suffix == ".sql":
            return sql_lines(text)
        if suffix in (".html", ".htm"):
            parser = HtmlComments()
            parser.feed(text)
            parser.close()
            return parser.lines, set()
        if suffix in (".ini", ".cfg"):
            return {line for line, match in candidates.items() if match[0].startswith(("#", ";"))}, set()
    except (SyntaxError, tokenize.TokenError, UnicodeError, LookupError, ValueError, yaml.YAMLError):
        pass
    return set(), set()
