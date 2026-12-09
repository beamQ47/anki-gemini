"""Санітизація AI-згенерованого HTML та CSS для захисту від Stored XSS."""

import html
import re
from html.parser import HTMLParser

_DROP_WITH_CONTENT_TAGS = frozenset({
    "script",
    "style",
    "iframe",
    "object",
    "embed",
    "applet",
    "noscript",
    "foreignobject",
    "template",
})

_STRIP_TAG_ONLY = frozenset({
    "link",
    "meta",
    "base",
    "form",
    "input",
    "button",
    "textarea",
    "select",
    "option",
})

_VOID_TAGS = frozenset({
    "area",
    "base",
    "br",
    "col",
    "embed",
    "hr",
    "img",
    "input",
    "link",
    "meta",
    "param",
    "source",
    "track",
    "wbr",
})

_URL_ATTRS = frozenset({
    "href",
    "src",
    "xlink:href",
    "action",
    "poster",
    "data",
    "background",
    "srcset",
})

_FORBIDDEN_ATTRS = frozenset({"srcdoc", "formaction"})

_SVG_TAG_CASE = {
    "lineargradient": "linearGradient",
    "radialgradient": "radialGradient",
    "clippath": "clipPath",
    "textpath": "textPath",
}

_SVG_ATTR_CASE = {
    "viewbox": "viewBox",
    "preserveaspectratio": "preserveAspectRatio",
    "gradientunits": "gradientUnits",
    "gradienttransform": "gradientTransform",
    "patternunits": "patternUnits",
    "patterntransform": "patternTransform",
    "spreadmethod": "spreadMethod",
    "stddeviation": "stdDeviation",
}

_GOOGLE_FONTS_URL_RE = re.compile(
    r"^https?://fonts\.(?:googleapis|gstatic)\.com/",
    re.IGNORECASE,
)


def _is_safe_attr_url(attr_name: str, raw_value: str) -> bool:
    """Перевіряє безпечність URL в атрибутах HTML/SVG."""
    decoded = html.unescape(raw_value or "")
    compact = re.sub(r"[\x00-\x20]+", "", decoded).lower()
    if not compact:
        return True
    if compact.startswith(("javascript:", "vbscript:", "data:text/html", "data:application/", "//")):
        return False
    if attr_name in {"src", "xlink:href", "poster", "background", "srcset"}:
        if compact.startswith(("http://", "https://")):
            return False
    return True


class _CardHTMLSanitizer(HTMLParser):
    """HTML-санітизатор на базі stdlib HTMLParser зі збереженням {{Mustache}} та SVG."""

    def __init__(self) -> None:
        super().__init__(convert_charrefs=False)
        self._out: list[str] = []
        self._drop_stack: list[str] = []

    def _clean_attrs(self, attrs: list[tuple[str, str | None]]) -> tuple[str, bool]:
        parts: list[str] = []
        changed = False
        for raw_name, raw_val in attrs:
            if not raw_name:
                changed = True
                continue
            lname = raw_name.strip().lower()
            if lname.startswith("on") or lname in _FORBIDDEN_ATTRS:
                changed = True
                continue
            val = raw_val or ""
            if lname in _URL_ATTRS and not _is_safe_attr_url(lname, val):
                changed = True
                continue
            out_name = _SVG_ATTR_CASE.get(lname, raw_name)
            if raw_val is None:
                parts.append(f" {out_name}")
            else:
                escaped_val = html.escape(html.unescape(val), quote=True)
                parts.append(f' {out_name}="{escaped_val}"')
        return "".join(parts), changed

    def handle_starttag(self, tag: str, attrs: list[tuple[str, str | None]]) -> None:
        ltag = tag.lower()
        if ltag in _DROP_WITH_CONTENT_TAGS:
            self._drop_stack.append(ltag)
            return
        if self._drop_stack or ltag in _STRIP_TAG_ONLY:
            return
        cleaned_attrs, changed = self._clean_attrs(attrs)
        raw_tag = self.get_starttag_text()
        if not changed and raw_tag:
            self._out.append(raw_tag)
            return
        out_tag = _SVG_TAG_CASE.get(ltag, ltag)
        self._out.append(f"<{out_tag}{cleaned_attrs}>")

    def handle_startendtag(self, tag: str, attrs: list[tuple[str, str | None]]) -> None:
        ltag = tag.lower()
        if ltag in _DROP_WITH_CONTENT_TAGS or self._drop_stack or ltag in _STRIP_TAG_ONLY:
            return
        cleaned_attrs, changed = self._clean_attrs(attrs)
        raw_tag = self.get_starttag_text()
        if not changed and raw_tag:
            self._out.append(raw_tag)
            return
        out_tag = _SVG_TAG_CASE.get(ltag, ltag)
        self._out.append(f"<{out_tag}{cleaned_attrs} />")

    def handle_endtag(self, tag: str) -> None:
        ltag = tag.lower()
        if self._drop_stack:
            if ltag in self._drop_stack:
                while self._drop_stack:
                    popped = self._drop_stack.pop()
                    if popped == ltag:
                        break
            return
        if ltag in _DROP_WITH_CONTENT_TAGS or ltag in _STRIP_TAG_ONLY or ltag in _VOID_TAGS:
            return
        out_tag = _SVG_TAG_CASE.get(ltag, ltag)
        self._out.append(f"</{out_tag}>")

    def handle_data(self, data: str) -> None:
        if not self._drop_stack:
            self._out.append(data)

    def handle_entityref(self, name: str) -> None:
        if not self._drop_stack:
            self._out.append(f"&{name};")

    def handle_charref(self, name: str) -> None:
        if not self._drop_stack:
            self._out.append(f"&#{name};")

    def get_html(self) -> str:
        return "".join(self._out)


def sanitize_card_html(html_text: str) -> str:
    """Видаляє небезпечні теги/атрибути/URL з HTML картки чи оболонки стилю."""
    if not html_text:
        return ""
    parser = _CardHTMLSanitizer()
    parser.feed(html_text)
    parser.close()
    return parser.get_html()


_CSS_IMPORT_RE = re.compile(
    r"""@import\s+(?:url\(\s*['"]?([^)'"\s]+)['"]?\s*\)|['"]([^'"]+)['"])[^;\n]*;?""",
    re.IGNORECASE,
)
_CSS_URL_RE = re.compile(
    r"""url\(\s*(['"]?)([^)]*?)\1\s*\)""",
    re.IGNORECASE,
)
_CSS_DANGEROUS_PROP_RE = re.compile(
    r"""(?:expression\s*\([^)]*\)|(?:behavior|-moz-binding)\s*:[^;\n}]+;?)""",
    re.IGNORECASE,
)


def _is_allowed_import_target(target: str) -> bool:
    t = re.sub(r"[\x00-\x20]+", "", (target or "")).strip()
    if not t:
        return False
    low = t.lower()
    if low.startswith(("javascript:", "vbscript:", "data:", "//")):
        return False
    if low.startswith(("http://", "https://")):
        return bool(_GOOGLE_FONTS_URL_RE.match(t))
    return True


def is_allowed_css_import(import_rule: str) -> bool:
    """Дозволяє лише локальні @import або @import із Google Fonts."""
    m = _CSS_IMPORT_RE.search(import_rule or "")
    if not m:
        return False
    target = (m.group(1) or m.group(2) or "").strip()
    return _is_allowed_import_target(target)


def sanitize_card_css(css_text: str) -> str:
    """Очищує CSS від небезпечних @import, expression() та зовнішніх/скриптових url(...)."""
    if not css_text:
        return ""

    def _filter_import(m: re.Match[str]) -> str:
        target = (m.group(1) or m.group(2) or "").strip()
        return m.group(0) if _is_allowed_import_target(target) else ""

    def _filter_url(m: re.Match[str]) -> str:
        raw_target = (m.group(2) or "").strip()
        compact = re.sub(r"[\x00-\x20]+", "", raw_target).lower()
        if not compact:
            return "none"
        if compact.startswith(("javascript:", "vbscript:", "data:text/html", "//")):
            return "none"
        if compact.startswith(("http://", "https://")) and not _GOOGLE_FONTS_URL_RE.match(compact):
            return "none"
        return m.group(0)

    cleaned = _CSS_IMPORT_RE.sub(_filter_import, css_text)
    cleaned = _CSS_DANGEROUS_PROP_RE.sub("", cleaned)
    cleaned = _CSS_URL_RE.sub(_filter_url, cleaned)
    return cleaned.strip()


def sanitize_style_payload(
    css: str,
    front_html: str = "",
    back_html: str = "",
) -> tuple[str, str, str]:
    """Санітизує (css, front_html, back_html) перед збереженням або показом."""
    return (
        sanitize_card_css(css or ""),
        sanitize_card_html(front_html or ""),
        sanitize_card_html(back_html or ""),
    )
