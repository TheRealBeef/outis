"""RSS / Atom / JSON Feed reading.

XML parser: no entities, DTD or network; entity-declaring docs refused (bombs).
"""

from __future__ import annotations

import datetime as dt
import email.utils
import json
import re
from urllib.parse import urljoin, urlparse

from lxml import etree

from . import config

XML_FEED_CTYPES = ("application/rss+xml", "application/atom+xml", "application/rdf+xml",
                   "application/xml", "text/xml")
JSON_FEED_CTYPES = ("application/feed+json", "application/json")
FEED_CTYPES = XML_FEED_CTYPES + JSON_FEED_CTYPES
FORMAT_CTYPE = {"RSS": "application/rss+xml", "Atom": "application/atom+xml",
                "JSON Feed": "application/feed+json"}

_SNIFF = re.compile(rb"^(?:\xef\xbb\xbf)?\s*(?:<\?xml[^>]{0,200}\?>\s*)?"
                    rb"(?:(?:<!--.{0,2000}?-->|<\?[^>]{0,200}\?>)\s*){0,10}<(?:rss|feed|rdf:RDF)\b", re.S)
_ENTITY_DECL = re.compile(rb"<!ENTITY", re.I)
_XML_DECL = re.compile(r"^\s*<\?xml[^>]*\?>")


class FeedError(ValueError):
    pass


def sniff(body: bytes) -> bool:
    """True when a body served as HTML is really an RSS/Atom document."""
    return bool(_SNIFF.match(body[:4096]))


def _local(el) -> str:
    tag = el.tag if isinstance(el.tag, str) else ""
    return tag.rsplit("}", 1)[-1]


def _kids(el, name: str) -> list:
    return [c for c in el if _local(c) == name]


def _kid(el, *names: str):
    for n in names:
        for c in el:
            if _local(c) == n:
                return c
    return None


def _text(el) -> str:
    if el is None:
        return ""
    return re.sub(r"\s+", " ", "".join(el.itertext())).strip()


def _markup(el) -> str:
    """Element content as HTML (escaped as text; Atom xhtml as children)."""
    if el is None:
        return ""
    if len(el):
        return (el.text or "") + "".join(etree.tostring(c, encoding="unicode", method="html", with_tail=True)
                                         for c in el)
    return el.text or ""


def _date(s: str) -> dt.datetime | None:
    s = (s or "").strip()
    if not s:
        return None
    d = None
    try:
        d = email.utils.parsedate_to_datetime(s)
    except (TypeError, ValueError, IndexError):
        try:
            d = dt.datetime.fromisoformat(s.replace("Z", "+00:00"))
        except ValueError:
            return None
    if d.tzinfo is None:
        d = d.replace(tzinfo=dt.timezone.utc)
    return d.astimezone(dt.timezone.utc)


def _link(href: str, base: str) -> str:
    href = (href or "").strip()
    if not href:
        return ""
    u = urljoin(base, href) if base else href
    return u if urlparse(u).scheme in ("http", "https") else ""


def _parse_xml(body: bytes, charset: str | None):
    if _ENTITY_DECL.search(body):
        raise FeedError("XML feed declares entities (refused)")
    parser = etree.XMLParser(resolve_entities=False, no_network=True, load_dtd=False,
                             dtd_validation=False, huge_tree=False, remove_comments=True,
                             remove_pis=True, recover=True)
    src = body
    if charset and not body.startswith((b"\xef\xbb\xbf", b"\xff\xfe", b"\xfe\xff")):
        try:
            src = _XML_DECL.sub("", body.decode(charset, errors="replace"), count=1)
        except LookupError:
            src = body
    try:
        root = etree.fromstring(src, parser)
    except (etree.XMLSyntaxError, ValueError) as e:
        raise FeedError("not well-formed XML") from e
    if root is None:
        raise FeedError("not well-formed XML")
    return root


def _rss_items(root, base: str) -> tuple[dict, list[dict]]:
    name = _local(root)
    channel = _kid(root, "channel")
    if channel is None:
        raise FeedError("RSS document without a channel")
    meta = {"title": _text(_kid(channel, "title")), "link": _link(_text(_kid(channel, "link")), base),
            "about": _text(_kid(channel, "description"))}
    holder = root if name == "RDF" else channel
    items = []
    for it in _kids(holder, "item"):
        link = _text(_kid(it, "link"))
        if not link:
            guid = _kid(it, "guid")
            if guid is not None and (guid.get("isPermaLink") or "true").lower() != "false":
                link = _text(guid)
        items.append({"title": _text(_kid(it, "title")), "link": _link(link, base),
                      "date": _date(_text(_kid(it, "pubDate", "date", "published", "updated"))),
                      "summary": _markup(_kid(it, "description", "summary", "encoded"))})
    return meta, items


def _atom_link(el, base: str) -> str:
    links = _kids(el, "link")
    for want in ("alternate", None):
        for ln in links:
            rel = ln.get("rel") or "alternate"
            if want is None or rel == want:
                u = _link(ln.get("href") or "", base)
                if u:
                    return u
    return ""


def _atom_items(root, base: str) -> tuple[dict, list[dict]]:
    meta = {"title": _text(_kid(root, "title")), "link": _atom_link(root, base),
            "about": _text(_kid(root, "subtitle"))}
    items = []
    for e in _kids(root, "entry"):
        items.append({"title": _text(_kid(e, "title")), "link": _atom_link(e, base),
                      "date": _date(_text(_kid(e, "published", "updated"))),
                      "summary": _markup(_kid(e, "summary", "content"))})
    return meta, items


def _json_items(body: bytes, base: str) -> tuple[dict, list[dict]]:
    try:
        d = json.loads(body.decode("utf-8-sig", errors="replace"))
    except ValueError as e:
        raise FeedError("not a JSON Feed (bad JSON)") from e
    if not (isinstance(d, dict) and str(d.get("version") or "").startswith("https://jsonfeed.org/version/")
            and isinstance(d.get("items"), list)):
        raise FeedError("JSON that is not a JSON Feed")

    def s(v) -> str:
        return v.strip() if isinstance(v, str) else ""
    meta = {"title": s(d.get("title")), "link": _link(s(d.get("home_page_url")), base),
            "about": s(d.get("description"))}
    items = []
    for it in d["items"]:
        if not isinstance(it, dict):
            continue
        summary = s(it.get("summary")) or s(it.get("content_html")) or s(it.get("content_text"))
        items.append({"title": s(it.get("title")), "link": _link(s(it.get("url")) or s(it.get("external_url")), base),
                      "date": _date(s(it.get("date_published")) or s(it.get("date_modified"))),
                      "summary": summary})
    return meta, items


def _plain(markup: str, stats, limit: int) -> str:
    """Visible summary text (as sanitize.clean_html), cut at word."""
    markup = markup[:config.FEED_SUMMARY_RAW_CHARS]
    if "<" in markup:
        from lxml import html as lh

        from .sanitize import clean_html
        cleaned = clean_html(("<html><body>" + markup + "</body></html>").encode("utf-8"), "utf-8", stats)
        markup = lh.document_fromstring(cleaned).text_content()
    text = re.sub(r"\s+", " ", markup).strip()
    if len(text) > limit:
        text = text[:limit].rsplit(" ", 1)[0] + "..."
    return text


def parse(body: bytes, charset: str | None, ctype: str, base: str, stats) -> tuple[str, dict]:
    """Feed bytes -> (page text, {"format", "items", "items_total"}).
    Raises FeedError for non-feeds."""
    if len(body) > config.FEED_MAX_BYTES:
        raise FeedError(f"feed larger than {config.FEED_MAX_BYTES // 1_000_000} MB limit")
    if ctype in JSON_FEED_CTYPES:
        fmt = "JSON Feed"
        meta, items = _json_items(body, base)
    else:
        root = _parse_xml(body, charset)
        name = _local(root)
        if name in ("rss", "RDF"):
            fmt = "RSS"
            meta, items = _rss_items(root, base)
        elif name == "feed":
            fmt = "Atom"
            meta, items = _atom_items(root, base)
        else:
            raise FeedError("XML that is not an RSS or Atom feed")
    total = len(items)
    epoch = dt.datetime.min.replace(tzinfo=dt.timezone.utc)
    items = sorted(items, key=lambda i: (i["date"] is not None, i["date"] or epoch), reverse=True)
    items = items[:config.FEED_MAX_ITEMS]
    shown = len(items)
    head = f"Feed: {meta['title'][:config.FEED_TITLE_CHARS] or '(untitled)'} ({fmt}"
    head += f", {shown} of {total} items" if shown < total else f", {total} item{'s' if total != 1 else ''}"
    head += ", newest first)" if total > 1 else ")"
    lines = [head]
    if meta["link"]:
        lines.append(meta["link"])
    about = _plain(meta["about"], stats, config.FEED_SUMMARY_CHARS)
    if about:
        lines.append(about)
    for it in items:
        when = it["date"].strftime("%Y-%m-%d %H:%M") + "Z" if it["date"] else "undated"
        lines.append("")
        lines.append(f"- {when} | {it['title'][:config.FEED_TITLE_CHARS] or '(untitled)'}")
        if it["link"]:
            lines.append(it["link"])
        summary = _plain(it["summary"], stats, config.FEED_SUMMARY_CHARS)
        if summary:
            lines.append(summary)
    return "\n".join(lines), {"format": fmt, "items": shown, "items_total": total}
