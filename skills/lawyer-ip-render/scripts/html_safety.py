#!/usr/bin/env python3
"""卡片 HTML 的主动内容防护。

只放行模板自带的固定审计脚本；其他脚本、事件属性、外部资源和
主动 HTML 在启动浏览器前拒绝。
"""

from __future__ import annotations

import functools
import re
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

_SCRIPT_RE = re.compile(r"<script\b([^>]*)>(.*?)</script>", flags=re.I | re.S)
_CSS_COMMENT_RE = re.compile(r"/\*.*?\*/", flags=re.S)
_CSS_URL_RE = re.compile(
    r"url\(\s*(?:\"([^\"]*)\"|'([^']*)'|([^)]*))\s*\)",
    flags=re.I,
)
_CSS_RESOURCE_FUNCTIONS = (
    "image-set(",
    "-webkit-image-set(",
    "cross-fade(",
    "element(",
    "paint(",
)
_CSS_ESCAPE_RE = re.compile(
    r"\\([0-9a-fA-F]{1,6})(?:\r\n|[ \t\r\n\f])?|\\(\r\n|[\r\n\f])|\\(.)",
    re.S,
)
_DATA_URI_RE = re.compile(
    r"^data:([a-z0-9.+-]+/[a-z0-9.+-]+)((?:;[a-z0-9=.+-]+)*),",
    re.I,
)
_SVG_FORBIDDEN = (
    "<script",
    "onload=",
    "onclick=",
    "onerror=",
    "onmouseover=",
    "javascript:",
    "<foreignobject",
    "<iframe",
    "<embed",
    "<object",
    "<use",
    "<animate",
    "<set",
    "xlink:href",
    "href=\"http",
    "href='http",
    "url(http",
    "url(//",
)


class HtmlSafetyError(ValueError):
    """HTML 含模板之外的主动内容或外部资源。"""


def _truncate(value: str, limit: int = 80) -> str:
    value = re.sub(r"\s+", " ", value).strip()
    return value if len(value) <= limit else value[:limit] + "…"


def _normalize_script(content: str) -> str:
    return content.replace("\r\n", "\n").replace("\r", "\n").strip()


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


def _decode_data_payload(header: str, payload: str) -> str:
    if ";base64" in header.lower():
        try:
            return base64.b64decode(payload, validate=True).decode("utf-8", "replace")
        except (ValueError, UnicodeDecodeError) as exc:
            raise HtmlSafetyError("data: 资源不是合法的 base64。") from exc
    try:
        return unquote(payload)
    except Exception as exc:
        raise HtmlSafetyError("data: 资源无法解码。") from exc


def _validate_svg_payload(text: str) -> None:
    lowered = text.lower()
    for pattern in _SVG_FORBIDDEN:
        if pattern in lowered:
            raise HtmlSafetyError(f"data:image/svg+xml 含主动内容：{pattern}")


def _validate_data_uri(value: str, allow_svg: bool = False) -> None:
    match = _DATA_URI_RE.match(value)
    if not match:
        raise HtmlSafetyError(f"data: 资源格式不合法：{_truncate(value)}")
    mime = match.group(1).lower()
    allowed = SAFE_CSS_IMAGE_MIMES if allow_svg else SAFE_IMAGE_MIMES
    if mime not in allowed:
        raise HtmlSafetyError(f"data: 资源类型不允许：{mime}")
    if mime == "image/svg+xml":
        header, payload = value.split(",", 1)
        _validate_svg_payload(_decode_data_payload(header, payload))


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


def _validate_css(text: str) -> None:
    text = _CSS_COMMENT_RE.sub(" ", text)
    text = _decode_css_escapes(text)
    lowered = text.lower()
    for pattern in ("@import", "expression(", "behavior:", "-moz-binding", "javascript:"):
        if pattern in lowered:
            raise HtmlSafetyError(f"CSS 含主动或外部引用：{pattern}")
    for function in _CSS_RESOURCE_FUNCTIONS:
        if function in lowered:
            raise HtmlSafetyError(f"CSS 含资源加载函数：{function}")
    for match in _CSS_URL_RE.finditer(text):
        value = next(group for group in match.groups() if group is not None).strip()
        if value.startswith("#"):
            continue
        _validate_data_uri(value, allow_svg=True)


def _reject_bogus_markup(source: str) -> None:
    """HTML5 把 <!...> 当 bogus comment，止于第一个 >；Python 解析器
    可能把 <![CDATA[...]]> 整段吞掉。这里直接拒绝该构造，避免分词差异。"""
    comment_stripped = re.sub(r"<!--.*?-->", "", source, flags=re.S)
    if "<![" in comment_stripped:
        raise HtmlSafetyError("不允许使用 <![CDATA[ 或类似的标记声明。")


class _CardHTMLParser(HTMLParser):
    def __init__(self) -> None:
        super().__init__(convert_charrefs=False)
        self.scripts: list[tuple[dict[str, str], str]] = []
        self.styles: list[str] = []
        self.residuals: list[str] = []
        self.unclosed_script = False
        self.unclosed_style = False
        self._script_attrs: dict[str, str] | None = None
        self._script_parts: list[str] = []
        self._style_parts: list[str] = []
        self._in_style = False

    def unknown_decl(self, data) -> None:
        # CDATA 之外的标记声明也按 HTML5 bogus comment 处理：第一个 > 之后
        # 的残余内容重新送入解析，避免解析器吞掉活动标签。
        raw = "<![" + data + "]]>" if data[:5].upper() == "CDATA" else "<!" + data + ">"
        gt = raw.find(">")
        if gt != -1 and gt + 1 < len(raw):
            self.residuals.append(raw[gt + 1 :])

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
    _reject_bogus_markup(source)
    parsers: list[_CardHTMLParser] = []
    pending: list[str] = [source]
    while pending:
        fragment = pending.pop(0)
        parser = _CardHTMLParser()
        parser.feed(fragment)
        parser.close()
        parser.finish()
        parsers.append(parser)
        pending.extend(parser.residuals)
        if len(parsers) > 20:
            raise HtmlSafetyError("标记声明嵌套过深。")

    scripts = [item for parser in parsers for item in parser.scripts]
    styles = [css for parser in parsers for css in parser.styles]
    if any(parser.unclosed_script for parser in parsers):
        raise HtmlSafetyError("HTML 存在未闭合的 <script>。")
    if any(parser.unclosed_style for parser in parsers):
        raise HtmlSafetyError("HTML 存在未闭合的 <style>。")
    for css in styles:
        _validate_css(css)

    comment_stripped = re.sub(r"<!--.*?-->", "", source, flags=re.S)
    raw_script_starts = len(re.findall(r"<script\b", comment_stripped, flags=re.I))
    if raw_script_starts != len(scripts):
        raise HtmlSafetyError("检测到未被解析器识别的 script 标签。")

    executable: list[tuple[dict[str, str], str]] = []
    json_scripts: list[tuple[dict[str, str], str]] = []
    for attrs, content in scripts:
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
