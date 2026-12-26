"""Article images (figures, captions, og:image). Output untrusted."""

from __future__ import annotations

import re
import unicodedata
from html.parser import HTMLParser
from urllib.parse import urljoin, urlparse

MAX_IMAGES = 12
CAPTION_MAX_CHARS = 300
URL_MAX_CHARS = 2000
MIN_SIDE = 200
MAX_PICTURES = 40
PICTURE_MIN_SIDE = 48
MAX_ASPECT = 3.5
PARSE_MAX_CHARS = 2_000_000

_VOID = {"img", "meta", "source", "br", "hr", "input", "link", "area", "base", "col", "embed",
         "param", "track", "wbr"}
_SKIP_CONTEXT = {"nav", "header", "footer", "aside", "noscript", "template", "form", "button"}
_HIDDEN_CLASS = re.compile(r"(^|\s)(sr-only|visually-hidden|hidden|d-none|invisible|is-hidden|offscreen)(\s|$)", re.I)
_HIDDEN_STYLE = re.compile(r"display\s*:\s*none|visibility\s*:\s*hidden", re.I)
_JUNK_PATH = re.compile(
    r"(?:^|[/_\-.])(logo|logos|icon|icons|favicon|avatar|avatars|sprite|sprites|badge|badges|banner|banners|"
    r"masthead|placeholder|spacer|pixel|tracking|blank|default[-_]?image|"
    r"social|advert|adverts|ads|adserver|emoji|button|btn|gravatar)"
    r"(?:[/_\-.]|$)", re.I)
_STOCK_HOSTS = ("shutterstock.com", "gettyimages.com", "istockphoto.com", "stock.adobe.com", "adobestock.com",
                "depositphotos.com", "dreamstime.com", "alamy.com", "123rf.com", "bigstockphoto.com",
                "stocksy.com", "pond5.com", "canstockphoto.com", "gravatar.com", "doubleclick.net")
_SKIP_EXT = re.compile(r"\.(svg|svgz|ico|gif|bmp|tiff?)(?:[?#].*)?$", re.I)
_SRCSET_ITEM = re.compile(r"\s*([^\s,]+)(?:\s+(\d+(?:\.\d+)?)([wx]))?\s*(?:,|$)")


def clean_caption(text: str) -> str:
    """Untrusted caption: NFKC, no control/invisible chars, one line, bounded."""
    text = unicodedata.normalize("NFKC", str(text or ""))
    text = "".join(ch if unicodedata.category(ch)[0] != "C" else " " for ch in text)
    text = re.sub(r"\s+", " ", text).strip()
    if len(text) > CAPTION_MAX_CHARS:
        text = text[:CAPTION_MAX_CHARS].rsplit(" ", 1)[0] + "…"
    return text


def junk_image_url(url: str) -> bool:
    """URL naming logo/icon/avatar/ad/banner/stock, or svg/ico/gif."""
    try:
        p = urlparse(url)
    except ValueError:
        return True
    host = (p.hostname or "").lower()
    if any(host == h or host.endswith("." + h) for h in _STOCK_HOSTS):
        return True
    return bool(_SKIP_EXT.search(p.path or "") or _JUNK_PATH.search(p.path or ""))


def _int(value) -> int | None:
    m = re.match(r"\s*(\d{1,5})", str(value or ""))
    return int(m.group(1)) if m else None


def bad_shape(width: int | None, height: int | None) -> bool:
    """Declared size too small, or banner/strip shape."""
    if (width is not None and width < MIN_SIDE) or (height is not None and height < MIN_SIDE):
        return True
    if width and height and max(width, height) / max(1, min(width, height)) > MAX_ASPECT:
        return True
    return False


def _best_from_srcset(srcset: str) -> str:
    best, best_w = "", -1.0
    for m in _SRCSET_ITEM.finditer(srcset or ""):
        url, size = m.group(1), float(m.group(2) or 1)
        if url and size > best_w:
            best, best_w = url, size
    return best


def _absolute(url: str, base: str) -> str:
    url = (url or "").strip()
    if not url or url.startswith("data:") or len(url) > URL_MAX_CHARS:
        return ""
    try:
        full = urljoin(base, url) if base else url
    except ValueError:
        return ""
    if not full.lower().startswith("https://") or re.search(r"[\s<>\"'\\]", full):
        return ""
    return full


class _Parser(HTMLParser):
    def __init__(self, base: str):
        super().__init__(convert_charrefs=True)
        self.base = base
        self.stack: list[tuple[str, bool]] = []
        self.skip_depth = 0
        self.meta: dict[str, str] = {}
        self.figures: list[dict] = []
        self.fig: dict | None = None
        self.fig_depth = 0
        self.caption_depth = 0
        self.para: list[str] | None = None
        self.last_para = ""

    def _skipping(self, tag: str, attrs: dict) -> bool:
        if tag in _SKIP_CONTEXT or (attrs.get("role") or "").lower() in ("navigation", "banner", "contentinfo"):
            return True
        if "hidden" in attrs or (attrs.get("aria-hidden") or "").strip().lower() == "true":
            return True
        return bool(_HIDDEN_CLASS.search(attrs.get("class") or "") or _HIDDEN_STYLE.search(attrs.get("style") or ""))

    def handle_starttag(self, tag, attrs_list):
        tag = tag.lower()
        attrs = {k.lower(): (v or "") for k, v in attrs_list}
        if tag == "meta":
            key = (attrs.get("property") or attrs.get("name") or "").strip().lower()
            if key in ("og:image", "og:image:secure_url", "og:image:url", "twitter:image") and key not in self.meta:
                self.meta[key] = attrs.get("content") or ""
            return
        if tag == "base" and attrs.get("href") and self.base:
            self.base = urljoin(self.base, attrs["href"])
            return
        if self.skip_depth:
            if tag not in _VOID:
                self.stack.append((tag, False))
            return
        if tag in _VOID:
            if tag in ("img", "source") and self.fig is not None:
                self._figure_image(tag, attrs)
            elif tag == "img":
                self._inline_image(attrs)
            return
        skip = self._skipping(tag, attrs)
        self.stack.append((tag, skip))
        if skip:
            self.skip_depth += 1
            return
        if tag == "figure" and self.fig is None:
            self.fig = {"url": "", "alt": "", "title": attrs.get("title") or "", "caption": [], "w": None,
                        "h": None, "context": self._context(), "kind": "figure"}
            self.fig_depth = len(self.stack)
        elif tag == "figcaption" and self.fig is not None:
            self.caption_depth += 1
        elif tag == "p" and self.fig is None:
            if self.para and "".join(self.para).strip():
                self.last_para = "".join(self.para).strip()
            self.para = []

    def _context(self) -> str:
        if self.para:
            return "".join(self.para)
        return self.last_para

    def _inline_image(self, attrs: dict) -> None:
        """<img> outside figure, in article body, with alt."""
        if not any(t in ("article", "main") for t, _s in self.stack):
            return
        alt = attrs.get("alt") or ""
        raw = (_best_from_srcset(attrs.get("srcset") or attrs.get("data-srcset") or "")
               or attrs.get("data-src") or attrs.get("data-lazy-src") or attrs.get("data-original")
               or attrs.get("src") or "")
        url = _absolute(raw, self.base)
        if not url or not alt.strip():
            return
        self.figures.append({"url": url, "alt": alt, "title": attrs.get("title") or "", "caption": [],
                             "w": _int(attrs.get("width")), "h": _int(attrs.get("height")),
                             "context": self._context(), "kind": "inline"})

    def _figure_image(self, tag: str, attrs: dict) -> None:
        fig = self.fig
        if fig is None or fig["url"]:
            return
        raw = (_best_from_srcset(attrs.get("srcset") or attrs.get("data-srcset") or "")
               or attrs.get("data-src") or attrs.get("data-lazy-src") or attrs.get("data-original")
               or (attrs.get("src") if tag == "img" else ""))
        url = _absolute(raw or "", self.base)
        if not url:
            return
        fig["url"] = url
        if tag == "img":
            fig["alt"] = attrs.get("alt") or ""
            fig["title"] = attrs.get("title") or fig["title"]
            fig["w"], fig["h"] = _int(attrs.get("width")), _int(attrs.get("height"))

    def handle_endtag(self, tag):
        tag = tag.lower()
        if tag in _VOID:
            return
        if not any(t == tag for t, _s in self.stack):
            return
        while self.stack:
            t, skipped = self.stack.pop()
            if skipped:
                self.skip_depth -= 1
            if t == "figcaption" and self.caption_depth:
                self.caption_depth -= 1
            if t == "p" and self.para is not None:
                text = "".join(self.para).strip()
                if text:
                    self.last_para = text
                self.para = None
            if self.fig is not None and len(self.stack) < self.fig_depth:
                self._close_figure()
            if t == tag:
                break

    def _close_figure(self) -> None:
        fig, self.fig, self.caption_depth = self.fig, None, 0
        if fig and fig["url"]:
            self.figures.append(fig)

    def handle_data(self, data):
        if self.skip_depth:
            return
        if self.fig is not None and self.caption_depth:
            self.fig["caption"].append(data)
        elif self.para is not None and sum(map(len, self.para)) < CAPTION_MAX_CHARS * 4:
            self.para.append(data)


def extract_images(html_text: str, base_url: str, *, limit: int = MAX_IMAGES) -> list[dict]:
    """``[{"url", "caption", "alt", "title", "context", "kind"}]``, at most ``limit``.
    https only, deduped; text page-controlled."""
    parser = _Parser(base_url or "")
    try:
        parser.feed(str(html_text or "")[:PARSE_MAX_CHARS])
        parser.close()
    except Exception:  # noqa: BLE001  # a page that breaks the parser just has no figures
        pass
    if parser.fig is not None:
        parser._close_figure()
    out: list[dict] = []
    seen: set[str] = set()

    def add(url: str, kind: str, caption: str = "", alt: str = "", title: str = "", context: str = "") -> None:
        if url and url not in seen and not junk_image_url(url) and len(out) < limit:
            seen.add(url)
            out.append({"url": url, "caption": clean_caption(caption), "alt": clean_caption(alt),
                        "title": clean_caption(title), "context": clean_caption(context), "kind": kind})

    figs = [f for f in parser.figures if not bad_shape(f["w"], f["h"])]
    for fig in [f for f in figs if f["kind"] == "figure"] + [f for f in figs if f["kind"] == "inline"]:
        add(fig["url"], fig["kind"], "".join(fig["caption"]), fig["alt"], fig["title"], fig["context"])
    for key in ("og:image:secure_url", "og:image", "og:image:url", "twitter:image"):
        og = _absolute(parser.meta.get(key) or "", parser.base)
        if og:
            add(og, "og")
            break
    return out


_PICTURE_SKIP_EXT = re.compile(r"\.(svg|svgz|ico|bmp|tiff?)$", re.I)
_AD_HOSTS = ("doubleclick.net", "gravatar.com")
_STYLE_URL = re.compile(r"background(?:-image)?\s*:[^;]*?url\(\s*['\"]?([^'\")]+)", re.I)
LAZY_SRC = ("data-src", "data-lazy-src", "data-original", "data-image")


class _PictureParser(_Parser):
    """Whole page, page chrome included; hidden parts and templates left out."""

    def __init__(self, base: str):
        super().__init__(base)
        self.pictures: list[dict] = []

    def _skipping(self, tag: str, attrs: dict) -> bool:
        if tag in ("noscript", "template") or "hidden" in attrs:
            return True
        return bool(_HIDDEN_CLASS.search(attrs.get("class") or "") or _HIDDEN_STYLE.search(attrs.get("style") or ""))

    def handle_starttag(self, tag, attrs_list):
        attrs = {k.lower(): (v or "") for k, v in attrs_list}
        if not self.skip_depth and "background" in (attrs.get("style") or "").lower():
            m = _STYLE_URL.search(attrs["style"])
            if m:
                self.pictures.append({"url": _absolute(m.group(1), self.base), "alt": attrs.get("aria-label") or "",
                                      "kind": "background"})
        if tag.lower() == "img" and not self.skip_depth and not self._skipping("img", attrs):
            raw = (_best_from_srcset(attrs.get("srcset") or attrs.get("data-srcset") or "")
                   or next((attrs[k] for k in LAZY_SRC if attrs.get(k)), "") or attrs.get("src") or "")
            self.pictures.append({"url": _absolute(raw, self.base), "alt": attrs.get("alt") or attrs.get("title") or "",
                                  "w": _int(attrs.get("width")), "h": _int(attrs.get("height")), "kind": "image"})
        super().handle_starttag(tag, attrs_list)


def clean_pictures(items, *, limit: int = MAX_PICTURES) -> list[dict]:
    """``[{"url", "alt", "kind"}]``: https, deduped, no icons by size, no vector files; text page-controlled."""
    out: list[dict] = []
    seen: set[str] = set()
    for item in items or ():
        url = _absolute(str(item.get("url") or ""), "")
        if not url or url in seen or len(out) >= limit:
            continue
        parts = urlparse(url)
        host = (parts.hostname or "").lower()
        if _PICTURE_SKIP_EXT.search(parts.path or "") or any(host == h or host.endswith("." + h) for h in _AD_HOSTS):
            continue
        if any(_int(item.get(k)) is not None and _int(item.get(k)) < PICTURE_MIN_SIDE for k in ("w", "h")):
            continue
        seen.add(url)
        kind = str(item.get("kind") or "")
        out.append({"url": url, "alt": clean_caption(item.get("alt") or ""),
                    "kind": kind if kind in ("og", "background") else "image"})
    return out


def page_pictures(html_text: str, base_url: str) -> list[dict]:
    """Every picture of the page, its share picture (og) first."""
    parser = _PictureParser(base_url or "")
    try:
        parser.feed(str(html_text or "")[:PARSE_MAX_CHARS])
        parser.close()
    except Exception:  # noqa: BLE001  # a page that breaks the parser keeps what was found
        pass
    og = next((parser.meta[k] for k in ("og:image:secure_url", "og:image", "og:image:url", "twitter:image")
               if parser.meta.get(k)), "")
    return clean_pictures([{"url": _absolute(og, parser.base), "kind": "og"}, *parser.pictures])
