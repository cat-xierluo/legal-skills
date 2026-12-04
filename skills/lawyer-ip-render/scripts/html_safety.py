#!/usr/bin/env python3
"""卡片 HTML 的主动内容防护。

只放行模板自带的固定审计脚本；其他脚本、事件属性、外部资源和
主动 HTML 在启动浏览器前拒绝。
"""

from __future__ import annotations

import base64
import functools
import re
import xml.etree.ElementTree as ET
from html.parser import HTMLParser
from pathlib import Path
from urllib.parse import unquote


TEMPLATE_PATH = Path(__file__).resolve().parent.parent / "assets" / "xhs-card-template.html"
AUDIT_RESULT_ID = "vc-audit-result"
JSON_SCRIPT_TYPE = "application/json"
EXECUTABLE_SCRIPT_TYPES = {"", "text/javascript", "application/javascript", "module"}
SAFE_IMAGE_MIMES = {"image/png", "image/jpeg", "image/gif", "image/webp"}
SAFE_CSS_IMAGE_MIMES = SAFE_IMAGE_MIMES | {"image/svg+xml"}
URL_ATTRS = {
    "src",
    "href",
    "xlink:href",
    "action",
    "formaction",
    "poster",
    "background",
    "srcset",
    "ping",
    "codebase",
    "manifest",
}
GLOBAL_ATTRS = {"class", "id", "title", "lang", "dir", "role", "style"}
ALLOWED_TAGS = {
    "html", "head", "meta", "title", "style", "script", "body", "main", "section",
    "article", "aside", "div", "header", "footer", "h1", "h2", "h3", "h4",
    "h5", "h6", "p", "span", "strong", "b", "em", "i", "u", "s", "small",
    "sub", "sup", "mark", "abbr", "blockquote", "q", "cite", "ul", "ol",
    "li", "dl", "dt", "dd", "table", "thead", "tbody", "tfoot", "tr", "th",
    "td", "caption", "colgroup", "col", "br", "hr", "img", "figure",
    "figcaption", "a", "code", "pre", "kbd", "samp", "var", "wbr",
}
ALLOWED_ATTRS = {
    "html": {"lang"},
    "meta": {"charset", "name", "content"},
    "img": {"src", "alt", "width", "height", "loading", "decoding"},
    "a": {"href"},
    "td": {"colspan", "rowspan", "headers", "scope"},
    "th": {"colspan", "rowspan", "headers", "scope", "abbr"},
    "col": {"span"},
    "colgroup": {"span"},
    "ol": {"start", "reversed", "type"},
    "li": {"value"},
}

_DOCTYPE_RE = re.compile(r"<!doctype[ \t\r\n\f]+html[ \t\r\n\f]*>", re.I)
_PLAIN_COMMENT_RE = re.compile(r"<!--(?:[^<>-]|-(?!-))*-->")
_SCRIPT_RE = re.compile(r"<script\b([^>]*)>(.*?)</script>", flags=re.I | re.S)
_CSS_RESOURCE_FUNCTIONS = {"image", "image-set", "-webkit-image-set", "cross-fade", "element", "paint"}
_CSS_ESCAPE_RE = re.compile(
    r"\\([0-9a-fA-F]{1,6})(?:\r\n|[ \t\r\n\f])?|\\(\r\n|[\r\n\f])|\\(.)",
    re.S,
)
_CSS_ESCAPE_TOKEN = r"\\(?:[0-9a-fA-F]{1,6}(?:\r\n|[ \t\r\n\f])?|\r\n|[\s\S])"
_CSS_DOUBLE_QUOTED = rf'"(?:[^"\\]|{_CSS_ESCAPE_TOKEN})*"'
_CSS_SINGLE_QUOTED = rf"'(?:[^'\\]|{_CSS_ESCAPE_TOKEN})*'"
_CSS_TOKEN_RE = re.compile(
    rf"{_CSS_DOUBLE_QUOTED}|{_CSS_SINGLE_QUOTED}|(?P<word>@?(?:[\w-]|{_CSS_ESCAPE_TOKEN})+)"
)
_CSS_DELIMITER_RE = re.compile(r"\s*([:(])")
_CSS_URL_VALUE_RE = re.compile(
    rf"\s*(?:(?P<double>{_CSS_DOUBLE_QUOTED})|(?P<single>{_CSS_SINGLE_QUOTED})"
    rf"""|(?P<unquoted>(?:[^\s()"'\\]|{_CSS_ESCAPE_TOKEN})*))\s*\)"""
)
_DATA_URI_RE = re.compile(
    r"^data:([a-z0-9.+-]+/[a-z0-9.+-]+)((?:;[a-z0-9=.+-]+)*),",
    re.I,
)
_SVG_FORBIDDEN_ELEMENTS = {
    "script",
    "foreignobject",
    "use",
    "animate",
    "animatemotion",
    "animatetransform",
    "discard",
    "set",
    "iframe",
    "embed",
    "object",
    "handler",
}


class HtmlSafetyError(ValueError):
    """HTML 含模板之外的主动内容或外部资源。"""


def _truncate(value: str, limit: int = 80) -> str:
    value = re.sub(r"\s+", " ", value).strip()
    return value if len(value) <= limit else value[:limit] + "…"


def _normalize_script(content: str) -> str:
    return content.replace("\r\n", "\n").replace("\r", "\n").strip()


def _strip_css_comments(text: str) -> str:
    """剥离 CSS 注释，保留字符串中的字面量和转义。"""
    out: list[str] = []
    quote = ""
    index = 0
    while index < len(text):
        char = text[index]
        if char == "\\" and index + 1 < len(text):
            end = index + (3 if text.startswith("\\\r\n", index) else 2)
            out.append(text[index:end])
            index = end
            continue
        if quote:
            if char == quote:
                quote = ""
            elif char in "\r\n\f":
                raise HtmlSafetyError("CSS 字符串必须在换行前闭合。")
        elif char in "\"'":
            quote = char
        elif text.startswith("/*", index):
            end = text.find("*/", index + 2)
            if end == -1:
                raise HtmlSafetyError("CSS 注释未闭合。")
            out.append(" ")
            index = end + 2
            continue
        out.append(char)
        index += 1
    if quote:
        raise HtmlSafetyError("CSS 字符串未闭合。")
    return "".join(out)


@functools.lru_cache(maxsize=1)
def canonical_audit_script() -> str:
    """返回模板自带的审计脚本；模板变化时自动跟随。"""
    source = TEMPLATE_PATH.read_text(encoding="utf-8")
    scripts = _SCRIPT_RE.findall(source)
    for attrs, content in reversed(scripts):
        match = re.search(r"\btype=[\"']([^\"']*)[\"']", attrs, flags=re.I)
        script_type = (match.group(1) if match else "").strip().lower()
        if script_type in EXECUTABLE_SCRIPT_TYPES:
            if not content.strip():
                break
            return content
    raise HtmlSafetyError("模板缺少内置审计脚本。")


def _decode_css_escapes(text: str) -> str:
    """解码 CSS 的 \\XX 转义，避免转义后的 url()/@import 漏检。"""

    def replace(match: re.Match[str]) -> str:
        hex_digits, newline, char = match.groups()
        if hex_digits:
            try:
                codepoint = int(hex_digits, 16)
            except ValueError:
                return "\ufffd"
            if codepoint == 0 or codepoint > 0x10FFFF:
                return "\ufffd"
            return chr(codepoint)
        if newline:
            return ""
        return char or ""

    return _CSS_ESCAPE_RE.sub(replace, text)


def _decode_data_payload(params: str, payload: str) -> str:
    try:
        decoded = unquote(payload, errors="strict")
        if "base64" in params.lower().split(";"):
            return base64.b64decode(decoded, validate=True).decode("utf-8")
        return decoded
    except ValueError as exc:
        raise HtmlSafetyError("SVG data URI 的编码无效。") from exc


def _validate_svg_payload(text: str) -> None:
    if re.search(r"<!\s*(?:doctype|entity)\b|<\?(?!xml\s)", text, re.I):
        raise HtmlSafetyError("SVG data URI 不允许 DTD、实体声明或处理指令。")
    try:
        root = ET.fromstring(text)
    except (ValueError, ET.ParseError) as exc:
        raise HtmlSafetyError("SVG data URI 不是合法 XML。") from exc

    svg_namespace = "{http://www.w3.org/2000/svg}"
    if root.tag != f"{svg_namespace}svg":
        raise HtmlSafetyError("SVG data URI 需要 SVG 命名空间下的 <svg> 根元素。")
    for element in root.iter():
        tag = element.tag.removeprefix(svg_namespace).lower()
        if not element.tag.startswith(svg_namespace) or tag in _SVG_FORBIDDEN_ELEMENTS:
            raise HtmlSafetyError(f"SVG data URI 含不允许的元素：{tag}")
        for name, value in element.attrib.items():
            attr = name.rsplit("}", 1)[-1].lower()
            if attr.startswith("on") or attr == "base":
                raise HtmlSafetyError(f"SVG data URI 含不允许的属性：{attr}")
            if attr in {"href", "src"}:
                if not value.strip().startswith("#"):
                    raise HtmlSafetyError("SVG data URI 的引用只允许页内 # 锚点。")
            else:
                _validate_css(value, allow_data_images=False)
        if tag == "style" and element.text:
            _validate_css(element.text, allow_data_images=False)


def _validate_data_uri(value: str, allow_svg: bool = False) -> None:
    match = _DATA_URI_RE.match(value)
    if not match:
        raise HtmlSafetyError(f"data: 资源格式不合法：{_truncate(value)}")
    mime = match.group(1).lower()
    allowed = SAFE_CSS_IMAGE_MIMES if allow_svg else SAFE_IMAGE_MIMES
    if mime not in allowed:
        raise HtmlSafetyError(f"data: 资源类型不允许：{mime}")
    if mime == "image/svg+xml":
        _validate_svg_payload(_decode_data_payload(match.group(2), value[match.end():]))


def _validate_url(value: str, attr: str, tag: str) -> None:
    value = (value or "").strip()
    if tag == "img" and attr == "src":
        _validate_data_uri(value, allow_svg=False)
        return
    if tag == "a" and attr == "href":
        if value.startswith("#"):
            return
        raise HtmlSafetyError(f"<a href> 只允许页内 # 锚点：{_truncate(value)}")
    if value.startswith("#"):
        return
    _validate_data_uri(value, allow_svg=False)


def _validate_css(text: str, *, allow_data_images: bool = True) -> None:
    text = _strip_css_comments(text)
    url_end = 0
    for token in _CSS_TOKEN_RE.finditer(text):
        word = token.group("word")
        if word is None or token.start() < url_end:
            continue
        name = _decode_css_escapes(word).lower()
        delimiter = _CSS_DELIMITER_RE.match(text, token.end())
        following = delimiter.group(1) if delimiter else ""
        if name in {"@import", "-moz-binding"} or (
            name in {"behavior", "javascript"} and following == ":"
        ) or name.startswith("javascript:"):
            raise HtmlSafetyError(f"CSS 含主动或外部引用：{name}")
        if following != "(":
            continue
        if name == "expression" or name in _CSS_RESOURCE_FUNCTIONS:
            raise HtmlSafetyError(f"CSS 含不允许的函数：{name}")
        if name != "url":
            continue

        match = _CSS_URL_VALUE_RE.match(text, delimiter.end())
        if match is None:
            raise HtmlSafetyError("CSS url() 格式不合法。")
        url_end = match.end()
        quoted = match.group("double") or match.group("single")
        value = _decode_css_escapes(quoted[1:-1] if quoted else match.group("unquoted")).strip()
        if value.startswith("#"):
            continue
        if not allow_data_images:
            raise HtmlSafetyError("SVG data URI 的 CSS 引用只允许页内 # 锚点。")
        _validate_data_uri(value, allow_svg=True)


def _validate_declarations(source: str) -> None:
    # 只接受简单注释与 HTML5 doctype，避免校验器与浏览器对边界的解释不同。
    for marker in re.finditer(r"<[!?]", source):
        start = marker.start()
        if not (_DOCTYPE_RE.match(source, start) or _PLAIN_COMMENT_RE.match(source, start)):
            raise HtmlSafetyError("HTML 只允许标准 doctype 和不含标记的完整注释。")


class _CardHTMLParser(HTMLParser):
    def __init__(self) -> None:
        super().__init__(convert_charrefs=False)
        self.scripts: list[tuple[dict[str, str], str]] = []
        self.styles: list[str] = []
        self.unclosed_script = False
        self.unclosed_style = False
        self._script_attrs: dict[str, str] | None = None
        self._script_parts: list[str] = []
        self._style_parts: list[str] = []
        self._in_style = False

    def handle_starttag(self, tag, attrs) -> None:
        self._validate_tag(tag, attrs)
        if tag == "script":
            self._script_attrs = {str(name).lower(): (value or "") for name, value in attrs}
            self._script_parts = []
        elif tag == "style":
            self._in_style = True
            self._style_parts = []

    def handle_startendtag(self, tag, attrs) -> None:
        if tag in {"script", "style"}:
            raise HtmlSafetyError(f"不允许自闭合 <{tag}/>；请使用完整的开闭标签。")
        self._validate_tag(tag, attrs)

    def handle_endtag(self, tag) -> None:
        if tag == "script" and self._script_attrs is not None:
            self.scripts.append((self._script_attrs, "".join(self._script_parts)))
            self._script_attrs = None
            self._script_parts = []
        elif tag == "style" and self._in_style:
            self.styles.append("".join(self._style_parts))
            self._in_style = False
            self._style_parts = []

    def handle_data(self, data) -> None:
        if self._script_attrs is not None:
            self._script_parts.append(data)
        elif self._in_style:
            self._style_parts.append(data)

    def finish(self) -> None:
        self.unclosed_script = self._script_attrs is not None
        self.unclosed_style = self._in_style

    def _validate_tag(self, tag, attrs) -> None:
        tag = tag.lower()
        if tag not in ALLOWED_TAGS:
            raise HtmlSafetyError(f"不允许的 HTML 标签：<{tag}>")
        names: list[str] = []
        for raw_name, _ in attrs:
            name = raw_name.lower()
            if name in names:
                raise HtmlSafetyError(f"<{tag}> 存在重复属性：{name}")
            names.append(name)
        if tag == "meta" and "http-equiv" in names:
            raise HtmlSafetyError("不允许 <meta http-equiv>；页面刷新与 CSP 由导出器控制。")
        if tag == "script":
            for name in names:
                if name not in {"id", "type", "nonce"}:
                    raise HtmlSafetyError(f"<script> 不允许属性：{name}")
            return
        if tag == "style":
            for name in names:
                if name not in {"type"}:
                    raise HtmlSafetyError(f"<style> 不允许属性：{name}")
            for raw_name, value in attrs:
                if raw_name.lower() == "type" and (value or "").strip().lower() not in {"", "text/css"}:
                    raise HtmlSafetyError('<style> 只允许 type="text/css"。')
            return
        for raw_name, value in attrs:
            name = raw_name.lower()
            if name.startswith("on"):
                raise HtmlSafetyError(f"<{tag}> 不允许事件属性：{name}")
            if name in URL_ATTRS:
                if name in {"srcset", "sizes"}:
                    raise HtmlSafetyError(f"<{tag}> 不允许 {name}；请只用受控 data 图片。")
                _validate_url(value or "", name, tag)
                continue
            if name == "style":
                _validate_css(value or "")
                continue
            if (
                name in GLOBAL_ATTRS
                or name in ALLOWED_ATTRS.get(tag, set())
                or name.startswith("data-")
                or name.startswith("aria-")
            ):
                continue
            raise HtmlSafetyError(f"<{tag}> 不允许属性：{name}")


def validate_card_html(source: str) -> None:
    """校验卡片 HTML；发现主动内容或外部资源时抛出 HtmlSafetyError。"""
    _validate_declarations(source)
    parser = _CardHTMLParser()
    parser.feed(source)
    parser.close()
    parser.finish()
    if parser.unclosed_script:
        raise HtmlSafetyError("HTML 存在未闭合的 <script>。")
    if parser.unclosed_style:
        raise HtmlSafetyError("HTML 存在未闭合的 <style>。")
    for css in parser.styles:
        _validate_css(css)

    raw_script_starts = len(re.findall(r"<script\b", source, flags=re.I))
    if raw_script_starts != len(parser.scripts):
        raise HtmlSafetyError("检测到未被解析器识别的 script 标签。")

    executable: list[tuple[dict[str, str], str]] = []
    json_scripts: list[tuple[dict[str, str], str]] = []
    for attrs, content in parser.scripts:
        script_type = attrs.get("type", "").strip().lower()
        if script_type == JSON_SCRIPT_TYPE:
            if attrs.get("id") == AUDIT_RESULT_ID and not content.strip():
                json_scripts.append((attrs, content))
            else:
                raise HtmlSafetyError("只允许模板自带的空 vc-audit-result 数据脚本。")
        elif script_type in EXECUTABLE_SCRIPT_TYPES:
            executable.append((attrs, content))
        else:
            raise HtmlSafetyError(f"不允许的 script type：{script_type or '(空)'}")
    if len(executable) != 1:
        raise HtmlSafetyError(
            f"HTML 必须恰好包含 1 个模板审计脚本，当前为 {len(executable)} 个。"
        )
    if len(json_scripts) != 1:
        raise HtmlSafetyError(
            f"HTML 必须恰好包含 1 个 vc-audit-result 数据脚本，当前为 {len(json_scripts)} 个。"
        )
    if _normalize_script(executable[0][1]) != _normalize_script(canonical_audit_script()):
        raise HtmlSafetyError("内置审计脚本被修改；拒绝渲染。")
