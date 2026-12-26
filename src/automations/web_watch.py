"""Watch tools (feed, page diff, price, releases). Fetches SSRF-guarded via ``_get_public_url``; results
untrusted.
"""
from __future__ import annotations

import hashlib
import json
import re
import threading
import email.utils
import xml.etree.ElementTree as ET
from datetime import datetime, timezone
from decimal import Decimal, InvalidOperation
from typing import Any, Dict, List, Optional, Tuple
from urllib.parse import quote, urljoin, urlparse

from src.constants import (
    GITHUB_API_BASE, HUGGINGFACE_API_BASE, AUTOMATION_MONITOR_FETCH_TIMEOUT_SECONDS, AUTOMATION_MONITOR_MAX_BYTES,
    AUTOMATION_MONITOR_TOTAL_DEADLINE_SECONDS, AUTOMATION_MONITOR_VALUE_MAX_CHARS, WEB_FETCH_USER_AGENT,
    WEB_WATCH_DIR, WEB_WATCH_FEED_ENTITY_MAX, WEB_WATCH_FEED_ENTITY_VALUE_MAX, WEB_WATCH_FEED_ITEMS,
    WEB_WATCH_FEED_MAX_ITEMS, WEB_WATCH_FEED_PARSE_MAX_CHARS,
    WEB_WATCH_MAX_KEYS_PER_OWNER,
    WEB_WATCH_MAX_SEEN_IDS, WEB_WATCH_RELEASE_NOTES_CHARS, WEB_WATCH_SUMMARY_CHARS,
)
from core.json_store import OwnerFileStore, register_owner_store

MODES = ("feed", "changes", "price", "release")
_LOCK = threading.RLock()
# Never dropped by per-owner cap
EVICTION_EXEMPT_PREFIXES = ("starred_email:",)
CHAT_NAMESPACE = "chat:"


class WatchError(Exception):
    """Watch could not run (bad address, fetch failed, nothing to read)."""


# ── fetching ──────────────────────────────────────────────────────────────

def normalize_url(url: str) -> str:
    url = str(url or "").strip()
    if not url or any(c in url for c in " \t\n"):
        raise WatchError("Give one http(s) address.")
    low = url.lower()
    if "://" in low and not low.startswith(("http://", "https://")):
        raise WatchError("Only http and https addresses can be watched.")
    if "://" not in low:
        url = "https://" + url
    return url


def fetch(url: str, *, accept: str = "") -> Tuple[str, str, str]:
    """``(body, content_type, final_url)`` of public URL. Raises WatchError."""
    from src.trust.outbound_fetch import BodyTooLargeError, _get_public_url
    from src.trust.url_safety import has_embedded_credentials
    url = normalize_url(url)
    if has_embedded_credentials(url):
        raise WatchError("Addresses with user:password@ in them are not fetched.")
    headers = {"User-Agent": WEB_FETCH_USER_AGENT}
    if accept:
        headers["Accept"] = accept
    try:
        resp = _get_public_url(url, headers, AUTOMATION_MONITOR_FETCH_TIMEOUT_SECONDS, max_bytes=AUTOMATION_MONITOR_MAX_BYTES,
                               deadline_seconds=AUTOMATION_MONITOR_TOTAL_DEADLINE_SECONDS)
    except BodyTooLargeError as exc:
        raise WatchError(f"The page is too large ({exc}).") from exc
    except Exception as exc:  # noqa: BLE001
        msg = str(exc)
        if "Blocked non-public" in msg or "credential" in msg.lower():
            raise WatchError("That address is not a public web address; it is not fetched.") from exc
        raise WatchError(f"Could not fetch {url}: {msg[:200]}") from exc
    if resp.status_code >= 400:
        raise WatchError(f"{url} answered HTTP {resp.status_code}.")
    content_type = str((resp.headers or {}).get("content-type") or "")
    body = resp.content.decode(resp.encoding or "utf-8", errors="replace")
    return body, content_type, str(resp.url or url)


def _json(url: str) -> Any:
    body, _ct, _final = fetch(url, accept="application/json")
    try:
        return json.loads(body)
    except ValueError as exc:
        raise WatchError(f"{url} did not answer JSON.") from exc


# ── text helpers ──────────────────────────────────────────────────────────

def _plain(html: str, limit: int = WEB_WATCH_SUMMARY_CHARS) -> str:
    text = str(html or "")
    if "<" in text:
        from bs4 import BeautifulSoup
        text = BeautifulSoup(text, "html.parser").get_text(" ")
    text = " ".join(text.split())
    return text if len(text) <= limit else text[:limit].rsplit(" ", 1)[0] + " …"


def _local(tag: str) -> str:
    return tag.rsplit("}", 1)[-1].lower() if isinstance(tag, str) else ""


def _child(node, name: str):
    for c in list(node):
        if _local(c.tag) == name:
            return c
    return None


def _text(node, name: str) -> str:
    c = _child(node, name)
    return (c.text or "").strip() if c is not None and c.text else ""


# ── feeds ─────────────────────────────────────────────────────────────────

_NOT_A_FEED = "That address is not an RSS, Atom or JSON Feed."


def _parse_json_feed(text: str, base_url: str) -> Dict[str, Any]:
    """JSON Feed 1.x in RSS / Atom shape; non-feed JSON refused."""
    try:
        data = json.loads(text)
    except ValueError as exc:
        raise WatchError(_NOT_A_FEED) from exc
    if not (isinstance(data, dict) and str(data.get("version") or "").startswith("https://jsonfeed.org/version/")
            and isinstance(data.get("items"), list)):
        raise WatchError(_NOT_A_FEED)

    def s(v: Any) -> str:
        return v.strip() if isinstance(v, str) else ""
    items: List[Dict[str, Any]] = []
    for it in data["items"]:
        if not isinstance(it, dict):
            continue
        link = s(it.get("url")) or s(it.get("external_url"))
        link = urljoin(base_url, link) if link else ""
        if link and urlparse(link).scheme not in ("http", "https"):
            link = ""
        summary = s(it.get("summary")) or s(it.get("content_html")) or s(it.get("content_text"))
        raw_id = it.get("id")
        item_id = str(raw_id).strip() if isinstance(raw_id, (str, int)) and not isinstance(raw_id, bool) else ""
        items.append({"id": item_id or link or s(it.get("title")),
                      "title": s(it.get("title")), "link": link,
                      "published": s(it.get("date_published")) or s(it.get("date_modified")),
                      "summary": _plain(summary)})
    return {"title": s(data.get("title")), "items": [i for i in items if i["id"]]}


_FEED_ROOTS = ("rss", "feed", "rdf:rdf")


def looks_like_feed(body: str) -> bool:
    """Root is <rss> / <feed> / <rdf:RDF>, or JSON Feed. Prolog scanned, not regexed: quoted text can't hide root."""
    text = str(body or "")[:65536].lstrip("\ufeff").strip()
    if text.startswith("{"):
        return '"https://jsonfeed.org/version/' in text.replace("\\/", "/")
    try:
        prolog = _scan_prolog(text)
    except WatchError:
        return False
    m = re.match(r"<([A-Za-z_][\w.:-]*)", text[prolog.root:])
    return bool(m) and m.group(1).lower() in _FEED_ROOTS


def _feed_time(raw: str) -> Optional[datetime]:
    """RFC 822 or ISO 8601 -> aware UTC, else None."""
    s = str(raw or "").strip()
    if not s:
        return None
    try:
        d = email.utils.parsedate_to_datetime(s)
    except (TypeError, ValueError, IndexError):
        try:
            d = datetime.fromisoformat(s.replace("Z", "+00:00"))
        except ValueError:
            return None
    if d is None:
        return None
    return (d if d.tzinfo else d.replace(tzinfo=timezone.utc)).astimezone(timezone.utc)


def _newest_first(items: List[Dict[str, Any]]) -> List[Dict[str, Any]]:
    """Dated newest first, undated after in feed order."""
    floor = datetime.min.replace(tzinfo=timezone.utc)
    keyed = [(_feed_time(i.get("published")), i) for i in items]
    keyed.sort(key=lambda p: (p[0] is not None, p[0] or floor), reverse=True)
    return [i for _t, i in keyed]


_DTD_REFUSED = ("The feed{at} declares a DTD or entities where they are never read (after its start, or "
                "not well-formed); it is not read (entity expansion is refused). Try the site's other feed "
                "format, or read it with web_fetch mode=page.")


def _refuse_entities(*_a) -> None:
    raise WatchError(_DTD_REFUSED.format(at=""))


_ENTITY_REF_RE = re.compile(r"&([A-Za-z_][\w.-]{0,40});")
_XML_ENTITIES = frozenset({"amp", "lt", "gt", "quot", "apos"})
# Security: subset entity only plain text: no markup, SYSTEM / PUBLIC, parameter entity (no billion laughs /
# XXE)
_ENTITY_DECL_RE = re.compile(r"<!ENTITY\s+([A-Za-z_][\w.-]{0,40})\s+(\"([^\"]*)\"|'([^']*)')\s*>")
_CHAR_REF_ONLY = re.compile(r"&(?!#(?:\d{1,7}|x[0-9A-Fa-f]{1,6});)")
_SKIP_SECTIONS = re.compile(r"<!\[CDATA\[[\s\S]*?\]\]>|<!--[\s\S]*?-->")


def _at(url: str) -> str:
    return f" at {url}" if url else ""


class _Prolog:
    __slots__ = ("start", "end", "subset", "root")

    def __init__(self, start: int = -1, end: int = -1, subset: str = "", root: int = 0):
        self.start, self.end, self.subset, self.root = start, end, subset, root


def _skip_quoted(text: str, i: int) -> int:
    """Index after quoted string at ``text[i]``."""
    j = text.find(text[i], i + 1)
    if j < 0:
        raise WatchError(_DTD_REFUSED.format(at=""))
    return j + 1


def _scan_prolog(text: str) -> _Prolog:
    """DOCTYPE and root positions. Unterminated DOCTYPE raises WatchError."""
    out = _Prolog()
    i, n = 0, len(text)
    while i < n:
        c = text[i]
        if c.isspace():
            i += 1
            continue
        if text.startswith("<?", i):
            j = text.find("?>", i + 2)
            if j < 0:
                break
            i = j + 2
            continue
        if text.startswith("<!--", i):
            j = text.find("-->", i + 4)
            if j < 0:
                break
            i = j + 3
            continue
        if text[i:i + 9].upper() == "<!DOCTYPE" and out.start < 0:
            out.start = i
            i += 9
            while i < n and text[i] not in "[>":
                i = _skip_quoted(text, i) if text[i] in "\"'" else i + 1
            sub_start = None
            if i < n and text[i] == "[":
                sub_start = i + 1
                i += 1
                while i < n and text[i] != "]":
                    if text[i] in "\"'":
                        i = _skip_quoted(text, i)
                    elif text.startswith("<!--", i):
                        j = text.find("-->", i + 4)
                        i = n if j < 0 else j + 3
                    elif text.startswith("<?", i):
                        j = text.find("?>", i + 2)
                        i = n if j < 0 else j + 2
                    else:
                        i += 1
                if i >= n:
                    raise WatchError(_DTD_REFUSED.format(at=""))
                out.subset = text[sub_start:i]
                i += 1
                while i < n and text[i].isspace():
                    i += 1
            if i >= n or text[i] != ">":
                raise WatchError(_DTD_REFUSED.format(at=""))
            out.end = i + 1
            i += 1
            continue
        break
    out.root = i
    return out


def _subset_entities(subset: str) -> Dict[str, str]:
    """Plain-text general entities of internal subset, escaped and capped."""
    out: Dict[str, str] = {}
    for m in _ENTITY_DECL_RE.finditer(_SKIP_SECTIONS.sub("", subset or "")):
        name, value = m.group(1), m.group(3) if m.group(3) is not None else m.group(4)
        if name in _XML_ENTITIES or name in out or len(out) >= WEB_WATCH_FEED_ENTITY_MAX:
            continue
        if len(value) > WEB_WATCH_FEED_ENTITY_VALUE_MAX or "<" in value or _CHAR_REF_ONLY.search(value):
            continue
        out[name] = value.replace(">", "&gt;").replace('"', "&quot;").replace("'", "&apos;")
    return out


def _without_doctype(text: str) -> str:
    """Text with prolog DOCTYPE removed, unread."""
    pro = _scan_prolog(text)
    return text if pro.start < 0 else text[:pro.start] + text[pro.end:]


def _plain_entity_refs(text: str, defined: Optional[Dict[str, str]] = None) -> str:
    """Resolve refs outside CDATA / comments; over ``WEB_WATCH_FEED_PARSE_MAX_CHARS`` raises WatchError."""
    import html.entities
    defined = defined or {}
    if "&" not in text:
        return text

    def one(m: "re.Match[str]") -> str:
        name = m.group(1)
        if name in _XML_ENTITIES:
            return m.group(0)
        if name in defined:
            return defined[name]
        cp = html.entities.name2codepoint.get(name)
        return f"&#{cp};" if cp is not None else f"&amp;{name};"

    parts: List[str] = []
    size, last = 0, 0
    for sec in _SKIP_SECTIONS.finditer(text):
        piece = _ENTITY_REF_RE.sub(one, text[last:sec.start()])
        parts += [piece, sec.group(0)]
        size += len(piece) + len(sec.group(0))
        last = sec.end()
        if size > WEB_WATCH_FEED_PARSE_MAX_CHARS:
            break
    else:
        tail = _ENTITY_REF_RE.sub(one, text[last:])
        parts.append(tail)
        size += len(tail)
    if size > WEB_WATCH_FEED_PARSE_MAX_CHARS:
        raise WatchError(f"The feed's entities expand past {WEB_WATCH_FEED_PARSE_MAX_CHARS // 1_000_000} MB; "
                         "it is not read.")
    return "".join(parts)


def _safe_xml(text: str):
    """Expat tree, DTDs / entity decls refused. Raises ET.ParseError."""
    from xml.parsers import expat
    tb = ET.TreeBuilder()
    p = expat.ParserCreate(namespace_separator="}")
    p.buffer_text = True
    p.EntityDeclHandler = _refuse_entities
    p.StartDoctypeDeclHandler = _refuse_entities
    p.ExternalEntityRefHandler = lambda *_a: 0
    p.SetParamEntityParsing(expat.XML_PARAM_ENTITY_PARSING_NEVER)

    def tag(name: str) -> str:
        return "{" + name if "}" in name else name
    p.StartElementHandler = lambda name, attrs: tb.start(tag(name), {tag(k): v for k, v in attrs.items()})
    p.EndElementHandler = lambda name: tb.end(tag(name))
    p.CharacterDataHandler = tb.data
    try:
        p.Parse(text, True)
        return tb.close()
    except (expat.ExpatError, AssertionError, IndexError) as exc:
        raise ET.ParseError(str(exc)) from exc


def parse_feed(body: str, base_url: str = "") -> Dict[str, Any]:
    """Feed -> ``{title, items: [{id, title, link, published, summary}]}``, newest first.
    Security: DTDs / entities refused (XML bomb); size-capped.
    """
    text = str(body or "").lstrip("\ufeff").strip()
    if len(text) > WEB_WATCH_FEED_PARSE_MAX_CHARS:
        raise WatchError(f"The feed is larger than {WEB_WATCH_FEED_PARSE_MAX_CHARS // 1_000_000} MB; it is not read.")
    if text.startswith("{"):
        feed = _parse_json_feed(text, base_url)
        feed["items"] = _newest_first(feed["items"])
        return feed
    try:
        pro = _scan_prolog(text)
    except WatchError:
        raise WatchError(_DTD_REFUSED.format(at=_at(base_url)))
    defined = _subset_entities(pro.subset) if pro.start >= 0 else {}
    if pro.start >= 0:
        text = text[:pro.start] + text[pro.end:]
    text = _plain_entity_refs(text, defined)
    try:
        root = _safe_xml(text)
    except ET.ParseError as exc:
        if re.search(r"<!(?:ENTITY|DOCTYPE)\b", _SKIP_SECTIONS.sub("", text), re.I):
            raise WatchError(_DTD_REFUSED.format(at=_at(base_url))) from exc
        raise WatchError(_NOT_A_FEED) from exc
    except WatchError:
        raise WatchError(_DTD_REFUSED.format(at=_at(base_url)))
    kind = _local(root.tag)
    items: List[Dict[str, Any]] = []
    title = ""
    if kind == "feed":
        title = _text(root, "title")
        for entry in [c for c in root if _local(c.tag) == "entry"]:
            link = ""
            for ln in [c for c in entry if _local(c.tag) == "link"]:
                if (ln.get("rel") or "alternate") == "alternate" and ln.get("href"):
                    link = ln.get("href")
                    break
            summary = _text(entry, "summary") or _text(entry, "content")
            items.append({"id": _text(entry, "id") or link or _text(entry, "title"), "title": _text(entry, "title"),
                          "link": urljoin(base_url, link) if link else "",
                          "published": _text(entry, "published") or _text(entry, "updated"),
                          "summary": _plain(summary)})
    elif kind in ("rss", "rdf"):
        channel = _child(root, "channel")
        title = _text(channel, "title") if channel is not None else ""
        holder = channel if channel is not None and any(_local(c.tag) == "item" for c in channel) else root
        for item in [c for c in holder if _local(c.tag) == "item"]:
            link = _text(item, "link")
            items.append({"id": _text(item, "guid") or link or _text(item, "title"), "title": _text(item, "title"),
                          "link": urljoin(base_url, link) if link else "",
                          "published": _text(item, "pubdate") or _text(item, "date"),
                          "summary": _plain(_text(item, "description"))})
    else:
        raise WatchError(_NOT_A_FEED)
    for i in items:
        if i["link"] and urlparse(i["link"]).scheme not in ("http", "https"):
            i["link"] = ""
    return {"title": title, "items": _newest_first([i for i in items if i["id"]])}


def read_feed(url: str, limit: int = WEB_WATCH_FEED_ITEMS) -> Dict[str, Any]:
    body, _ct, final = fetch(url, accept="application/rss+xml, application/atom+xml, application/feed+json, "
                                         "application/xml, text/xml, application/json;q=0.9")
    feed = parse_feed(body, final)
    limit = max(1, min(int(limit or WEB_WATCH_FEED_ITEMS), WEB_WATCH_FEED_MAX_ITEMS))
    feed["items"] = feed["items"][:limit]
    feed["url"] = final
    return feed


# ── prices ────────────────────────────────────────────────────────────────

_CURRENCY_SIGNS = {"$": "USD", "€": "EUR", "£": "GBP", "¥": "JPY", "₹": "INR", "CHF": "CHF", "kr": "SEK"}
_PRICE_TEXT = re.compile(
    r"(?P<pre>[$€£¥₹]|\b(?:USD|EUR|GBP|CHF|CAD|AUD|JPY|SEK|NOK|DKK|PLN)\b)\s?(?P<num>\d[\d.,\s]{0,14}\d|\d)"
    r"|(?P<num2>\d[\d.,\s]{0,14}\d|\d)\s?(?P<post>[$€£¥₹]|\b(?:USD|EUR|GBP|CHF|CAD|AUD|JPY|SEK|NOK|DKK|PLN)\b)")


def parse_amount(raw: Any) -> Optional[Decimal]:
    """'1.299,00' / '1,299.00' / '1299' / 19.9 -> Decimal, None if unreadable."""
    if isinstance(raw, (int, float)) and not isinstance(raw, bool):
        return Decimal(str(raw))
    s = re.sub(r"[^\d.,]", "", str(raw or ""))
    if not s or not re.search(r"\d", s):
        return None
    if "," in s and "." in s:
        if s.rfind(",") > s.rfind("."):
            s = s.replace(".", "").replace(",", ".")
        else:
            s = s.replace(",", "")
    elif "," in s:
        whole, _, frac = s.rpartition(",")
        s = (whole.replace(",", "") + "." + frac) if len(frac) in (1, 2) else s.replace(",", "")
    elif s.count(".") > 1 or (s.count(".") == 1 and len(s.rpartition(".")[2]) == 3 and len(s) > 4):
        s = s.replace(".", "")
    try:
        return Decimal(s)
    except InvalidOperation:
        return None


def _jsonld_offers(node: Any, out: List[Tuple[Any, str]]) -> None:
    if isinstance(node, list):
        for n in node:
            _jsonld_offers(n, out)
        return
    if not isinstance(node, dict):
        return
    kind = node.get("@type")
    kinds = {str(k).lower() for k in (kind if isinstance(kind, list) else [kind]) if k}
    if kinds & {"offer", "aggregateoffer"}:
        price = node.get("price", node.get("lowPrice"))
        spec = node.get("priceSpecification")
        if price is None and isinstance(spec, dict):
            price = spec.get("price")
        if price is not None:
            currency = node.get("priceCurrency") or (spec.get("priceCurrency") if isinstance(spec, dict) else "")
            out.append((price, str(currency or "")))
    for key in ("offers", "@graph", "mainEntity", "itemOffered"):
        if key in node:
            _jsonld_offers(node[key], out)


def extract_price(html: str, selector: str = "") -> Optional[Dict[str, Any]]:
    """``{price, currency, source}`` from structured data, meta, selector or text; None if absent."""
    from bs4 import BeautifulSoup
    soup = BeautifulSoup(str(html or ""), "html.parser")
    title = (soup.title.get_text(" ").strip() if soup.title else "")[:200]

    def found(raw, currency, source):
        amount = parse_amount(raw)
        if amount is None:
            return None
        return {"price": amount, "currency": (currency or "").strip().upper()[:8], "source": source, "title": title}

    if selector:
        try:
            matches = soup.select(selector)
        except Exception as exc:  # noqa: BLE001
            raise WatchError(f"The CSS selector {selector!r} is not valid.") from exc
        if not matches:
            raise WatchError(f"The selector {selector!r} matched nothing on the page.")
        text = " ".join(m.get_text(" ") for m in matches)
        m = _PRICE_TEXT.search(text)
        if m:
            sign = m.group("pre") or m.group("post") or ""
            hit = found(m.group("num") or m.group("num2"), _CURRENCY_SIGNS.get(sign, sign), "selector")
        else:
            hit = found(text, "", "selector")
        if hit:
            return hit
    for script in soup.find_all("script", attrs={"type": re.compile("ld\\+json", re.I)}):
        try:
            data = json.loads(script.string or script.get_text() or "")
        except ValueError:
            continue
        offers: List[Tuple[Any, str]] = []
        _jsonld_offers(data, offers)
        for raw, currency in offers:
            hit = found(raw, currency, "structured data")
            if hit:
                return hit
    meta = {}
    for tag in soup.find_all("meta"):
        key = (tag.get("property") or tag.get("name") or tag.get("itemprop") or "").strip().lower()
        if key and tag.get("content") and key not in meta:
            meta[key] = tag.get("content")
    for amount_key, currency_key in (("product:price:amount", "product:price:currency"),
                                     ("og:price:amount", "og:price:currency"),
                                     ("price", "pricecurrency")):
        if meta.get(amount_key):
            hit = found(meta[amount_key], meta.get(currency_key, ""), "meta tags")
            if hit:
                return hit
    node = soup.find(attrs={"itemprop": "price"})
    if node is not None:
        cur = soup.find(attrs={"itemprop": "priceCurrency"})
        hit = found(node.get("content") or node.get_text(" "),
                    (cur.get("content") or cur.get_text(" ")) if cur is not None else "", "microdata")
        if hit:
            return hit
    for tag in soup(["script", "style", "noscript", "template"]):
        tag.decompose()
    m = _PRICE_TEXT.search(" ".join(soup.get_text(" ").split())[:200_000])
    if m:
        sign = m.group("pre") or m.group("post") or ""
        return found(m.group("num") or m.group("num2"), _CURRENCY_SIGNS.get(sign, sign), "page text")
    return None


def price_of(url: str, selector: str = "") -> Dict[str, Any]:
    body, _ct, final = fetch(url)
    hit = extract_price(body, selector)
    if hit is None:
        raise WatchError(f"No price found on {final}. Pass a CSS selector of the price.")
    hit["url"] = final
    return hit


def format_price(hit: Dict[str, Any]) -> str:
    amount = hit.get("price")
    text = f"{amount:,.2f}" if isinstance(amount, Decimal) else str(amount)
    return f"{text} {hit.get('currency') or ''}".strip()


# ── releases ──────────────────────────────────────────────────────────────

_REPO = re.compile(r"^[A-Za-z0-9_.-]{1,100}$")


def release_target(value: str) -> Tuple[str, str]:
    """``(kind, ref)`` for GitHub / HF URL or ``github:`` / ``hf:`` ref."""
    raw = str(value or "").strip()
    low = raw.lower()
    for prefix, kind in (("github:", "github"), ("gh:", "github"), ("hf:", "hf"), ("huggingface:", "hf")):
        if low.startswith(prefix):
            parts = [p for p in raw[len(prefix):].strip("/").split("/") if p]
            return _checked(kind, parts)
    if "://" not in low:
        raw = "https://" + raw
    parsed = urlparse(raw)
    host = (parsed.hostname or "").lower()
    parts = [p for p in parsed.path.split("/") if p]
    if host in ("github.com", "www.github.com"):
        return _checked("github", parts)
    if host in ("huggingface.co", "www.huggingface.co", "hf.co"):
        if parts and parts[0] in ("models", "api"):
            parts = parts[1:]
        return _checked("hf", parts)
    raise WatchError("Release checks take a github.com/<owner>/<repo> or huggingface.co/<org>[/<model>] address.")


def _checked(kind: str, parts: List[str]) -> Tuple[str, str]:
    if kind == "github":
        if len(parts) < 2 or not all(_REPO.match(p) for p in parts[:2]):
            raise WatchError("Name the GitHub project as owner/repo.")
        return "github", f"{parts[0]}/{parts[1]}"
    if not parts or not all(_REPO.match(p) for p in parts[:2]):
        raise WatchError("Name the Hugging Face model as org/model (or an org for its newest models).")
    if len(parts) == 1:
        return "hf_author", parts[0]
    return "hf", f"{parts[0]}/{parts[1]}"


def releases(target: str, limit: int = 5) -> Dict[str, Any]:
    """Newest releases ``{kind, name, url, items: [...]}``; public APIs."""
    kind, name = release_target(target)
    limit = max(1, min(int(limit or 5), 20))
    items: List[Dict[str, Any]] = []
    if kind == "github":
        page = f"https://github.com/{name}"
        data = _json(f"{GITHUB_API_BASE}/repos/{name}/releases?per_page={limit}")
        if isinstance(data, list) and data:
            for r in data[:limit]:
                if not isinstance(r, dict) or r.get("draft"):
                    continue
                tag = str(r.get("tag_name") or "")
                items.append({"id": tag or str(r.get("id") or ""), "name": str(r.get("name") or tag),
                              "published": str(r.get("published_at") or ""), "url": str(r.get("html_url") or page),
                              "prerelease": bool(r.get("prerelease")),
                              "notes": _plain(r.get("body") or "", WEB_WATCH_RELEASE_NOTES_CHARS)})
        else:
            tags = _json(f"{GITHUB_API_BASE}/repos/{name}/tags?per_page={limit}")
            for t in tags[:limit] if isinstance(tags, list) else []:
                if isinstance(t, dict) and t.get("name"):
                    items.append({"id": str(t["name"]), "name": str(t["name"]), "published": "",
                                  "url": f"{page}/releases/tag/{quote(str(t['name']))}", "notes": ""})
        return {"kind": "github", "name": name, "url": page + "/releases", "items": items}
    if kind == "hf":
        data = _json(f"{HUGGINGFACE_API_BASE}/models/{name}")
        if not isinstance(data, dict):
            raise WatchError(f"Hugging Face has no model {name}.")
        sha = str(data.get("sha") or "")
        when = str(data.get("lastModified") or "")
        items.append({"id": sha or when, "name": f"{name} @ {sha[:10]}" if sha else name, "published": when,
                      "url": f"https://huggingface.co/{name}", "downloads": data.get("downloads"),
                      "likes": data.get("likes"), "notes": ""})
        return {"kind": "hf", "name": name, "url": f"https://huggingface.co/{name}", "items": items}
    data = _json(f"{HUGGINGFACE_API_BASE}/models?author={quote(name)}&sort=lastModified&direction=-1&limit={limit}")
    for m in data[:limit] if isinstance(data, list) else []:
        if isinstance(m, dict) and (m.get("id") or m.get("modelId")):
            mid = str(m.get("id") or m.get("modelId"))
            items.append({"id": mid + "@" + str(m.get("lastModified") or m.get("sha") or ""), "name": mid,
                          "published": str(m.get("lastModified") or ""), "url": f"https://huggingface.co/{mid}",
                          "notes": ""})
    return {"kind": "hf_author", "name": name, "url": f"https://huggingface.co/{name}", "items": items}


# ── per-owner snapshots ───────────────────────────────────────────────────

def _file_name(okey: str) -> str:
    return hashlib.sha256(okey.encode("utf-8")).hexdigest()[:24] + ".json"


_SNAPSHOTS = OwnerFileStore(lambda: WEB_WATCH_DIR, _file_name, ensure_ascii=False)
register_owner_store("web_watch", _SNAPSHOTS)


def _load(owner: Optional[str]) -> Dict[str, Any]:
    data = _SNAPSHOTS.read(owner)
    return data if isinstance(data.get("keys"), dict) else {"keys": {}}


def _save(owner: Optional[str], data: Dict[str, Any]) -> None:
    keys = data.get("keys") or {}
    if len(keys) > WEB_WATCH_MAX_KEYS_PER_OWNER:
        # side-effect keys never evicted
        exempt = {k: v for k, v in keys.items() if k.startswith(EVICTION_EXEMPT_PREFIXES)}
        rest = [kv for kv in keys.items() if kv[0] not in exempt]
        ordered = sorted(rest, key=lambda kv: str(kv[1].get("checked_at") or ""))
        room = max(0, WEB_WATCH_MAX_KEYS_PER_OWNER - len(exempt))
        data["keys"] = {**dict(ordered[-room:] if room else []), **exempt}
    _SNAPSHOTS.write(owner, data)


def snapshot(owner: Optional[str], key: str) -> Dict[str, Any]:
    with _LOCK:
        return dict(_load(owner)["keys"].get(key) or {})


def remember(owner: Optional[str], key: str, **values: Any) -> None:
    with _LOCK:
        data = _load(owner)
        entry = dict(data["keys"].get(key) or {})
        entry.update(values)
        entry["checked_at"] = datetime.now(timezone.utc).replace(microsecond=0).isoformat()
        data["keys"][key] = entry
        _save(owner, data)


def _key(kind: str, target: str, extra: str = "") -> str:
    return f"{kind}:{target.strip()}" + (f"#{extra.strip()}" if extra and extra.strip() else "")


def new_since_last(owner: Optional[str], key: str, items: List[Dict[str, Any]], *,
                   save: bool = True, baseline: bool = True) -> Tuple[List[Dict[str, Any]], bool]:
    """(unseen items, first check?); ``baseline``: first check sees all as known."""
    prev = snapshot(owner, key)
    first = "seen" not in prev
    seen = set(prev.get("seen") or [])
    fresh = [] if first and baseline else [i for i in items if i.get("id") and i["id"] not in seen]
    if save:
        mark_seen(owner, key, [i["id"] for i in items if i.get("id")])
    return fresh, first


def mark_seen(owner: Optional[str], key: str, ids: List[str]) -> None:
    """Add ``ids`` to seen list (newest first, bounded)."""
    with _LOCK:
        prev = snapshot(owner, key)
        kept = list(ids) + [s for s in (prev.get("seen") or []) if s not in ids]
        remember(owner, key, seen=kept[:WEB_WATCH_MAX_SEEN_IDS])


def feed_check(owner: Optional[str], url: str, limit: int = WEB_WATCH_FEED_ITEMS, *, save: bool = True,
               namespace: str = ""):
    feed = read_feed(url, WEB_WATCH_FEED_MAX_ITEMS)
    fresh, first = new_since_last(owner, namespace + _key("feed", normalize_url(url)), feed["items"], save=save)
    feed["items"] = feed["items"][:max(1, min(int(limit or WEB_WATCH_FEED_ITEMS), WEB_WATCH_FEED_MAX_ITEMS))]
    return feed, fresh, first


def release_check(owner: Optional[str], target: str, *, save: bool = True, namespace: str = ""):
    info = releases(target)
    fresh, first = new_since_last(owner, namespace + _key("release", info["kind"] + ":" + info["name"]),
                                  info["items"], save=save)
    return info, fresh, first


def page_check(owner: Optional[str], url: str, selector: str = "", *, save: bool = True,
               namespace: str = "") -> Dict[str, Any]:
    """Page / selector text vs owner's last snapshot: ``{url, first, changed, value, diff}``."""
    from src.automations import monitor as automation_monitor
    body, content_type, final = fetch(url)
    try:
        value = automation_monitor.extract(body, content_type, {"selector": selector} if selector else {})
    except automation_monitor.ChangeCheckFailed as exc:
        raise WatchError(str(exc)) from exc
    value = value[:AUTOMATION_MONITOR_VALUE_MAX_CHARS]
    digest = hashlib.sha256(value.encode("utf-8")).hexdigest()
    key = namespace + _key("page", normalize_url(url), selector)
    prev = snapshot(owner, key)
    first = not prev.get("hash")
    changed = not first and prev.get("hash") != digest
    diff = automation_monitor.diff_text(prev.get("value") or "", value) if changed else ""
    if save and (first or changed):
        remember(owner, key, value=value, hash=digest)
    return {"url": final, "first": first, "changed": changed, "value": value, "diff": diff}


def price_check(owner: Optional[str], url: str, selector: str = "", *, save: bool = True,
                namespace: str = "") -> Dict[str, Any]:
    hit = price_of(url, selector)
    key = namespace + _key("price", normalize_url(url), selector)
    prev = snapshot(owner, key)
    previous = parse_amount(prev.get("price")) if prev.get("price") is not None else None
    hit["previous"] = previous
    hit["first"] = previous is None
    hit["changed"] = previous is not None and previous != hit["price"]
    if save:
        remember(owner, key, price=str(hit["price"]), currency=hit.get("currency") or "")
    return hit


# ── rendering (agent tool and automation results) ─────────────────────────

def _reported_mark(item: Dict[str, Any], reported: Optional[set]) -> str:
    """No repeats: an item this automation already reported (key = id, link or url)."""
    if not reported:
        return ""
    return " (already reported)" if {item.get("id"), item.get("link"), item.get("url")} & reported else ""


def render_feed(feed: Dict[str, Any], fresh: Optional[List[Dict[str, Any]]] = None, *, only_new: bool = False,
                reported: Optional[set] = None) -> str:
    fresh_ids = {i["id"] for i in (fresh or [])}
    items = list(fresh or []) if only_new else feed["items"]
    lines = [f"Feed: {feed.get('title') or feed.get('url')}"]
    for n, item in enumerate(items, 1):
        mark = (" (new)" if item["id"] in fresh_ids and not only_new else "") + _reported_mark(item, reported)
        head = f"{n}. {item.get('title') or '(no title)'}{mark}"
        if item.get("published"):
            head += f" — {item['published']}"
        lines.append(head)
        if item.get("link"):
            lines.append(f"   {item['link']}")
        if item.get("summary"):
            lines.append(f"   {item['summary']}")
    if not items:
        lines.append("No items.")
    return "\n".join(lines)


def render_releases(info: Dict[str, Any], fresh: Optional[List[Dict[str, Any]]] = None, *,
                    only_new: bool = False, reported: Optional[set] = None) -> str:
    fresh_ids = {i["id"] for i in (fresh or [])}
    items = list(fresh or []) if only_new else info["items"]
    label = {"github": "GitHub releases", "hf": "Hugging Face model", "hf_author": "Hugging Face models by"}
    lines = [f"{label.get(info['kind'], 'Releases')} {info['name']} ({info['url']})"]
    for item in items:
        mark = (" (new)" if item["id"] in fresh_ids and not only_new else "") + _reported_mark(item, reported)
        head = f"- {item.get('name') or item['id']}{mark}"
        if item.get("prerelease"):
            head += " [pre-release]"
        if item.get("published"):
            head += f" — {item['published']}"
        lines.append(head)
        if item.get("url"):
            lines.append(f"  {item['url']}")
        if item.get("notes"):
            lines.append(f"  {item['notes']}")
    if not items:
        lines.append("No releases found.")
    return "\n".join(lines)


def render_page(out: Dict[str, Any]) -> str:
    if out["first"]:
        value = out["value"]
        excerpt = value if len(value) <= 2000 else value[:2000] + "\n[...]"
        return (f"First check of {out['url']}: snapshot saved; later checks report what changed.\n\n{excerpt}")
    if not out["changed"]:
        return f"No change on {out['url']} since the last check."
    return f"{out['url']} changed since the last check:\n{out['diff']}"


def render_price(hit: Dict[str, Any]) -> str:
    text = f"Price on {hit.get('url')}: {format_price(hit)} (from {hit.get('source')})"
    if hit.get("title"):
        text += f"\nPage: {hit['title']}"
    if hit.get("previous") is not None:
        prev = {"price": hit["previous"], "currency": hit.get("currency")}
        text += ("\nUnchanged since the last check." if not hit.get("changed")
                 else f"\nWas {format_price(prev)} at the last check.")
    return text
