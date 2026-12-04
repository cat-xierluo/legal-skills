#!/usr/bin/env python3
"""卡片 HTML 的主动内容防护。

只放行模板自带的固定审计脚本；其他脚本、事件属性、外部资源和
主动 HTML 在启动浏览器前拒绝。
"""

from __future__ import annotations

import functools
import hashlib
import re
from html.parser import HTMLParser
from pathlib import Path


TEMPLATE_PATH = Path(__file__).resolve().parent.parent / "assets" / "xhs-card-template.html"
AUDIT_RESULT_ID = "vc-audit-result"
JSON_SCRIPT_TYPE = "application/json"
EXECUTABLE_SCRIPT_TYPES = {"", "text/javascript", "application/javascript", "module"}
SAFE_IMAGE_PREFIXES = (
    "data:image/png",
    "data:image/jpeg",
    "data:image/gif",
    "data:image/webp",
)
SAFE_CSS_IMAGE_PREFIXES = SAFE_IMAGE_PREFIXES + ("data:image/svg+xml",)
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
    "time": {"datetime"},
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


@functools.lru_cache(maxsize=1)
def canonical_audit_script_sha256() -> str:
    return hashlib.sha256(
        _normalize_script(canonical_audit_script()).encode("utf-8")
    ).hexdigest()


def _validate_url(value: str, attr: str, tag: str) -> None:
    value = (value or "").strip()
    lower = value.lower()
    if tag == "img" and attr == "src":
        if not lower.startswith(SAFE_IMAGE_PREFIXES):
            raise HtmlSafetyError(
                f"<img src> 只允许内嵌 data:image/png|jpeg|gif|webp：{_truncate(value)}"
            )
        return
    if tag == "a" and attr == "href":
        if value.startswith("#"):
            return
        raise HtmlSafetyError(f"<a href> 只允许页内 # 锚点：{_truncate(value)}")
    if lower.startswith(SAFE_CSS_IMAGE_PREFIXES) or value.startswith("#"):
        return
    raise HtmlSafetyError(f"{tag} 的 {attr} 含外部或主动资源：{_truncate(value)}")


def _validate_css(text: str) -> None:
    text = _CSS_COMMENT_RE.sub(" ", text)
    lowered = text.lower()
    for pattern in ("@import", "expression(", "behavior:", "-moz-binding", "javascript:"):
        if pattern in lowered:
            raise HtmlSafetyError(f"CSS 含主动或外部引用：{pattern}")
    for function in _CSS_RESOURCE_FUNCTIONS:
        if function in lowered:
            raise HtmlSafetyError(f"CSS 含资源加载函数：{function}")
    for match in _CSS_URL_RE.finditer(text):
        value = next(group for group in match.groups() if group is not None).strip()
        if value.lower().startswith(SAFE_CSS_IMAGE_PREFIXES) or value.startswith("#"):
            continue
        raise HtmlSafetyError(f"CSS url() 含外部资源：{_truncate(value)}")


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
