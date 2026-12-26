"""WebExplorer fetch pipeline; output untrusted.

Every hop checked (http(s), denylist, public IPs only) and pinned to checked IP.
"""

from __future__ import annotations

import contextlib
import dataclasses
import datetime as dt
import http.cookiejar
import ipaddress
import json
import logging
import re
import socket
import threading
import time
from dataclasses import dataclass, field
from pathlib import Path
from urllib.parse import urldefrag, urljoin, urlparse

import httpx

from . import config, feed
from .access import BLOCK_STATUSES, detect_challenge, shell_reason
from .sanitize import CleanStats, clean_text, flag_suspicious, html_to_clean_text

logger = logging.getLogger(__name__)

USER_AGENT = ("Mozilla/5.0 (Windows NT 10.0; Win64; x64) AppleWebKit/537.36 "
              "(KHTML, like Gecko) Chrome/141.0.0.0 Safari/537.36")
NAV_HEADERS = {
    "Accept-Language": "en-US,en;q=0.9",
    "Upgrade-Insecure-Requests": "1",
    "Sec-Fetch-Dest": "document",
    "Sec-Fetch-Mode": "navigate",
    "Sec-Fetch-Site": "none",
    "Sec-Fetch-User": "?1",
}
# Feed types too (feed.py refuses non-feeds)
ALLOWED_CTYPES = ("text/html", "application/xhtml+xml", "text/plain") + feed.FEED_CTYPES
PDF_CTYPES = ("application/pdf", "application/x-pdf", "application/octet-stream")


# ── safe fetch ────────────────────────────────────────────────────────────

class FetchError(Exception):
    pass


_HOSTNAME = re.compile(r"[a-z0-9.-]{1,253}")
_MEDIA = re.compile(r"[a-z0-9!#$&^_.+-]{1,60}/[a-z0-9!#$&^_.+-]{1,60}")


def _host(h: str) -> str:
    """Hostname safe for error text (attacker names can carry text)."""
    h = (h or "").lower()
    return h if _HOSTNAME.fullmatch(h) else "(invalid host)"


def canonical_url_or(url: str) -> str:
    try:
        return canonical_url(url)
    except FetchError:
        return url


def safe_error(msg) -> str:
    """Error text defanged: URLs replaced, printable ASCII, short."""
    s = str(msg or "").splitlines()[0] if str(msg or "") else ""
    s = re.sub(r"[a-z][a-z0-9+.-]*://\S+", "<url>", s, flags=re.I)
    s = re.sub(r"[^\x20-\x7e]", "", s)
    s = re.sub(r"\s+", " ", s).strip()
    return s[:160] or "error"


class BlockedError(FetchError):
    """Site refused (bot wall, 403/429/503): archive-retryable."""

    def __init__(self, msg: str, status: int = 0, wall: str | None = None):
        super().__init__(msg)
        self.status, self.wall = status, wall


def load_denylist(path: str | Path | None) -> set[str]:
    if not path or not Path(path).is_file():
        return set()
    lines = Path(path).read_text(encoding="utf-8").splitlines()
    return {norm_host(l.strip().lstrip(".")) for l in lines if l.strip() and not l.startswith("#")}


def norm_host(host: str) -> str:
    """Denylist form: lower case, no trailing dots, IDNA."""
    host = (host or "").strip().lower().rstrip(".")
    try:
        return host.encode("idna").decode("ascii")
    except UnicodeError:
        return host


def _denied_host(host: str, deny: set[str]) -> bool:
    host = norm_host(host)
    return bool(host) and any(host == d or host.endswith("." + d) for d in deny)


def page_denied(final_url: str, deny: set[str]) -> bool:
    """Denylist check for page, incl. site inside archive URL."""
    orig = archived_original(final_url) if final_url else None
    return is_denied(final_url, deny) or (orig is not None and is_denied(orig, deny))


def is_denied(url: str, deny: set[str]) -> bool:
    try:
        url = canonical_url(url)
    except FetchError:
        return bool(deny)  # unparseable: refuse rather than guess
    return _denied_host(urlparse(url).hostname or "", deny)


def archived_original(snapshot_url: str) -> str | None:
    """Original URL inside Wayback URL, normalised."""
    from urllib.parse import unquote
    m = re.match(r"https?://web\.archive\.org/web/[^/]*/(.+)$", snapshot_url, re.I)
    if not m:
        return None
    u = m.group(1).strip()
    decoded = False
    # decode only until scheme separator, never inside host
    for _ in range(3):
        if re.match(r"^[a-z][a-z0-9+.-]*:/", u, re.I):
            break
        u2 = unquote(u)
        if u2 == u:
            break
        u, decoded = u2, True
    if decoded and re.search(r"[@\\]", u):
        return None
    u = re.sub(r"^([a-z][a-z0-9+.-]*):/+", r"\1://", u, flags=re.I)
    if "://" not in u:
        u = "http://" + u
    authority = u.split("://", 1)[1].split("/", 1)[0].split("?", 1)[0].split("#", 1)[0]
    if "%" in authority or "@" in authority or "\\" in authority:
        return None  # ambiguous host: refuse rather than guess
    return u


def _remove_dot_segments(path: str) -> str:
    """RFC 3986 5.2.4 dot-segment removal, as httpx/servers do."""
    out: list[str] = []
    segs = path.split("/")
    for i, seg in enumerate(segs):
        if seg == "..":
            if len(out) > 1:
                out.pop()
            if i == len(segs) - 1:
                out.append("")
        elif seg == ".":
            if i == len(segs) - 1:
                out.append("")
        else:
            out.append(seg)
    res = "/".join(out)
    return res if res.startswith("/") else "/" + res


def _hidden_dot_segment(seg: str) -> bool:
    """Segment decoding to '.' or '..' (any escape form)?"""
    from urllib.parse import unquote
    v = seg
    for _ in range(4):
        v2 = re.sub(r"%u([0-9a-fA-F]{4})", lambda m: chr(int(m.group(1), 16)), v)
        v2 = re.sub(r"%(c0|e0%80)%ae", ".", v2, flags=re.I)
        v2 = unquote(v2)
        if v2 == v:
            break
        v = v2
    v = v.replace("\x00", "")
    return any(part in (".", "..") for part in re.split(r"[/\\;]", v))


def canonical_url(url: str) -> str:
    """Single URL form for every check and request.
    Dot segments resolved, so check and fetch see same path; ambiguous forms refused."""
    from urllib.parse import urlsplit, urlunsplit
    url = (url or "").strip()
    if len(url) > 2048:
        raise FetchError("URL too long")
    if re.search(r"[\\\x00-\x20\x7f]", url):
        raise FetchError("unsupported URL form (backslash, space or control character)")
    try:
        p = urlsplit(url)
        port = p.port
    except ValueError as e:
        raise FetchError("bad URL") from e
    if p.scheme.lower() not in ("http", "https") or not p.hostname:
        raise FetchError(f"blocked scheme/host: {(p.scheme or 'none')[:10]}")
    if p.username is not None or p.password is not None or "@" in p.netloc:
        raise FetchError("unsupported URL form (user info)")
    for seg in p.path.split("/"):
        if seg in (".", ".."):
            continue
        if _hidden_dot_segment(seg):
            raise FetchError("unsupported URL form (encoded dot segment)")
    scheme = p.scheme.lower()
    host = norm_host(p.hostname)
    if ":" in host:
        host = f"[{host}]"
    default = 443 if scheme == "https" else 80
    netloc = host if port in (None, default) else f"{host}:{port}"
    return urlunsplit((scheme, netloc, _remove_dot_segments(p.path or "/"), p.query, ""))


def check_url(url: str, deny: set[str]) -> list[str]:
    """Refuse non-http, denylisted, non-public IPs. Returns validated IPs:
    connect ONLY to these; re-resolving reopens DNS rebinding."""
    if len(url) > 2048:
        raise FetchError("URL too long")
    p = urlparse(url)
    if p.scheme not in ("http", "https") or not p.hostname:
        raise FetchError(f"blocked scheme/host: {(p.scheme or 'none')[:10]}")
    host = p.hostname.lower()
    if _denied_host(host, deny):
        raise FetchError(f"denylisted domain: {_host(host)}")
    try:
        port = p.port or (443 if p.scheme == "https" else 80)
    except ValueError as e:
        raise FetchError("bad port") from e
    try:
        infos = socket.getaddrinfo(host, port, type=socket.SOCK_STREAM)
    except socket.gaierror as e:
        raise FetchError(f"DNS failed: {_host(host)}") from e
    ips = []
    for info in infos:
        ip = ipaddress.ip_address(info[4][0].split("%")[0])
        if not ip.is_global:
            raise FetchError(f"blocked non-public address {ip} for {_host(host)}")
        if str(ip) not in ips:
            ips.append(str(ip))
    if not ips:
        raise FetchError(f"no addresses for {_host(host)}")
    return ips


def _ascii_host(host: str) -> str:
    try:
        return host.encode("idna").decode("ascii")
    except UnicodeError:
        return host


def pinned_target(url: str, ip: str) -> tuple[str, str, str]:
    """URL to connect to `ip`; Host/SNI and cert use real name."""
    p = urlparse(url)
    host = _ascii_host(p.hostname or "")
    default = 443 if p.scheme == "https" else 80
    port = p.port or default
    ip_part = f"[{ip}]" if ":" in ip else ip
    netloc = ip_part if port == default else f"{ip_part}:{port}"
    target = p._replace(netloc=netloc, fragment="").geturl()
    hh = f"[{host}]" if ":" in host else host
    host_header = hh if port == default else f"{hh}:{port}"
    return target, host_header, host


def open_pinned(client: httpx.Client, method: str, url: str, deny: set[str], pin: bool = True,
                headers: dict | None = None, content: bytes | None = None):
    """Validate, then connect to exactly validated IP. pin=False: check only."""
    url = canonical_url(url)
    ips = check_url(url, deny)
    if not pin:
        return client.stream(method, url, headers=headers, content=content)
    target, host_header, sni = pinned_target(url, ips[0])
    h = {k: v for k, v in (headers or {}).items() if k.lower() != "host"}
    h["Host"] = host_header
    ext = {"sni_hostname": sni} if url.lower().startswith("https") else {}
    return client.stream(method, target, headers=h, content=content, extensions=ext)


def media_type(ctype: str) -> str:
    """Bare lower-case media type (exact comparison)."""
    return (ctype or "").split(";", 1)[0].strip().lower()


def resolve_impersonate(setting) -> str | None:
    """WEBEXPLORER_IMPERSONATE: "auto", "off", or curl_cffi target."""
    v = str(setting if setting is not None else "auto").strip().lower()
    if v in ("off", "false", "no", "none", "0", ""):
        return None
    from . import impersonate
    if not impersonate.available():
        if v != "auto":
            logger.warning("impersonate=%r needs curl_cffi; using plain httpx", v)
        return None
    return "chrome" if v == "auto" else v


class _NoCookies(http.cookiejar.CookieJar):
    """Never stores cookies: pinned jar would replay them across sites on one IP."""

    def set_cookie(self, cookie):
        pass

    def extract_cookies(self, response, request):
        pass


def make_client(pin: bool = True, timeout: float = 15, accept: str | None = None,
                navigate: bool = False, impersonate: str | None = None,
                user_agent: str | None = None) -> httpx.Client:
    """Client for untrusted fetches. Pinning ignores system proxy (would re-resolve)."""
    headers = {}
    if user_agent or not impersonate:
        headers["User-Agent"] = user_agent or USER_AGENT
    if navigate:
        headers.update(NAV_HEADERS)
    if accept:
        headers["Accept"] = accept
    transport = None
    if impersonate:
        from .impersonate import CurlTransport
        transport = CurlTransport(impersonate, pin=pin, default_headers=navigate)
    return httpx.Client(follow_redirects=False, timeout=timeout, headers=headers,
                        trust_env=not pin, transport=transport, cookies=_NoCookies())


def _charset(name: str | None) -> str | None:
    """Server charset if browser would use it (WHATWG only)."""
    from .staticcss import whatwg_codec
    return whatwg_codec(name)


def _read(r, limit: int, deadline: float) -> tuple[bytes, bool]:
    """Read up to limit -> (data, over_limit). Deadline total wall-clock (drip-proof)."""
    chunks, size = [], 0
    for chunk in r.iter_bytes():
        chunks.append(chunk)
        size += len(chunk)
        if size > limit:
            return _joined(chunks), True
        if time.monotonic() > deadline:
            raise FetchError("download took too long")
    return _joined(chunks), False


def _joined(chunks: list) -> bytes:
    return chunks[0] if len(chunks) == 1 and type(chunks[0]) is bytes else b"".join(chunks)


def fetch(url: str, client: httpx.Client, deny: set[str],
          max_bytes: int = 3_000_000, max_redirects: int = 5,
          pdf_max_bytes: int = 0, pin: bool = True,
          total_timeout: float = 60, allow_hop=None, ctypes=None) -> tuple[str, bytes, str | None, str]:
    """-> (final_url, body, charset, media_type). Every hop re-checked + pinned."""
    deadline = time.monotonic() + total_timeout
    with _watchdog(client, total_timeout + 1):
        return _fetch_hops(url, client, deny, max_bytes, max_redirects, pdf_max_bytes, pin, deadline,
                           allow_hop, ctypes)


@contextlib.contextmanager
def _watchdog(client, seconds: float):
    """Close pool at deadline: httpx timeouts restart per read."""
    fired = []
    timer = None
    if isinstance(getattr(client, "_transport", None), httpx.HTTPTransport):
        import threading

        def _kill():
            fired.append(1)
            try:
                client._transport.close()
            except Exception:  # noqa: BLE001
                pass
        timer = threading.Timer(seconds, _kill)
        timer.daemon = True
        timer.start()
    try:
        yield
    except httpx.HTTPError as e:
        if fired:
            raise FetchError("download took too long") from e
        raise
    finally:
        if timer is not None:
            timer.cancel()


def _fetch_hops(url, client, deny, max_bytes, max_redirects, pdf_max_bytes, pin, deadline,
                allow_hop=None, ctypes=None):
    for _ in range(max_redirects + 1):
        if time.monotonic() > deadline:
            raise FetchError("download took too long")
        url = canonical_url(urldefrag(url)[0])  # fragments never sent; may carry injected text
        if allow_hop is not None and not allow_hop(url):
            raise FetchError("redirect left the allowed site")
        with open_pinned(client, "GET", url, deny, pin) as r:
            if r.is_redirect:
                loc = r.headers.get("location")
                if not loc:
                    raise FetchError("redirect without location")
                url = urljoin(url, loc)
                continue
            if r.status_code >= 400:
                head, _ = _read(r, 150_000, min(deadline, time.monotonic() + 15))
                wall = detect_challenge(bytes(head), r.status_code, dict(r.headers))
                if wall or r.status_code in BLOCK_STATUSES:
                    why = f"{wall} (HTTP {r.status_code})" if wall else f"HTTP {r.status_code}"
                    raise BlockedError(f"blocked: {why}", r.status_code, wall)
                raise FetchError(f"HTTP {r.status_code}")
            ctype = r.headers.get("content-type", "")
            mt = media_type(ctype)
            is_pdf = pdf_max_bytes > 0 and mt in PDF_CTYPES
            if mt not in (ctypes or ALLOWED_CTYPES) and not is_pdf:
                shown = mt if _MEDIA.fullmatch(mt or "") else ("none" if not mt else "(invalid)")
                raise FetchError(f"unsupported content-type: {shown}")
            limit = pdf_max_bytes if is_pdf else max_bytes
            buf, over = _read(r, limit, deadline)
            if over:
                if is_pdf:  # truncated PDF useless: refuse
                    raise FetchError(f"PDF larger than {limit // 1_000_000} MB limit")
                buf = buf[:limit]
            if is_pdf and not buf.startswith(b"%PDF-"):
                raise FetchError(f"not a PDF despite content-type {mt}")
            return url, bytes(buf), _charset(r.charset_encoding), ("application/pdf" if is_pdf else mt)
    raise FetchError("too many redirects")


TRUNCATED = "[…truncated]"
HTML_CTYPES = ("text/html", "application/xhtml+xml")


@dataclass
class Page:
    url: str
    final_url: str = ""
    text: str = ""
    error: str = ""
    stats: CleanStats = field(default_factory=CleanStats)
    pdf_info: dict | None = None
    blocked: str = ""  # bot wall / refusal seen on the live site
    archived: dict | None = None
    ctype: str = ""
    sheets_missing: int = 0
    incomplete: str = ""
    render: dict | None = None
    feed: dict | None = None
    images: list = field(default_factory=list)
    pictures: list = field(default_factory=list)


def _cap(text: str, max_chars: int) -> str:
    if len(text) > max_chars:
        return text[:max_chars].rsplit(" ", 1)[0] + " " + TRUNCATED
    return text


def _classify(body: bytes, ctype: str) -> str:
    """text/html feed read as feed (root <rss>, <feed>, <rdf:RDF>)."""
    return "application/xml" if ctype in HTML_CTYPES and feed.sniff(body) else ctype


def _load_malloc_trim():
    try:
        import ctypes
        return ctypes.CDLL("libc.so.6").malloc_trim
    except (OSError, AttributeError):
        return None


_MALLOC_TRIM = _load_malloc_trim()


def release_memory() -> None:
    """Hand freed heap back to the OS; glibc keeps it per thread arena otherwise."""
    if _MALLOC_TRIM is not None:
        _MALLOC_TRIM(0)


class ExtractBudget:
    """Estimated extraction memory in use; big jobs wait in arrival order.

    MAX_CONCURRENCY alone lets four 20 MB pages (~0.5 GB each) run at once.
    """

    def __init__(self, capacity_mb: int, ungated_mb: int, wait_s: float):
        self.capacity = capacity_mb * 1_000_000
        self.ungated = ungated_mb * 1_000_000
        self.wait_s = wait_s
        self.used = 0
        self._queue: list[object] = []
        self._cond = threading.Condition()

    @staticmethod
    def estimate(ctype: str, size: int) -> int:
        if ctype == "application/pdf":
            return config.EXTRACT_PDF_BASE_MB * 1_000_000 + config.EXTRACT_PDF_FACTOR * size
        return config.EXTRACT_HTML_FACTOR * size

    @contextlib.contextmanager
    def hold(self, need: int):
        if need < self.ungated:
            yield
            return
        need = min(need, self.capacity)
        me = object()
        deadline = time.monotonic() + self.wait_s
        with self._cond:
            self._queue.append(me)
            try:
                while self._queue[0] is not me or self.used + need > self.capacity:
                    left = deadline - time.monotonic()
                    if left <= 0:
                        raise FetchError("WebExplorer is busy with other large pages; try again later")
                    self._cond.wait(left)
            finally:
                self._queue.remove(me)
                self._cond.notify_all()
            self.used += need
        try:
            yield
        finally:
            release_memory()
            with self._cond:
                self.used -= need
                self._cond.notify_all()


EXTRACT_BUDGET = ExtractBudget(config.EXTRACT_MEMORY_MB, config.EXTRACT_UNGATED_MB, config.EXTRACT_QUEUE_SECONDS)


def _extract(body: bytes, charset: str | None, ctype: str, max_chars: int, pc: dict,
             page: Page, sheets: list[str] | None = None, base: str = "") -> tuple[str, CleanStats]:
    """Bytes of one fetched document -> (clean text, stats)."""
    with EXTRACT_BUDGET.hold(ExtractBudget.estimate(ctype, len(body))):
        return _extract_now(body, charset, ctype, max_chars, pc, page, sheets, base)


def _extract_now(body: bytes, charset: str | None, ctype: str, max_chars: int, pc: dict,
                 page: Page, sheets: list[str] | None = None, base: str = "") -> tuple[str, CleanStats]:
    if ctype == "application/pdf":
        from .pdfsift import PDFError, run_pdf_job
        if not body.startswith(b"%PDF-"):
            raise FetchError("PDF: not a PDF")
        timeout = float(pc["timeout"])
        try:
            info, text, stats = run_pdf_job("pdf_page", (body, int(pc["max_pages"]), timeout * 0.8, max_chars),
                                            timeout)
        except PDFError as e:
            raise FetchError(f"PDF: {e}") from e
        page.pdf_info = info
        return text, stats
    if not body.strip():
        return "", CleanStats()
    charset = _charset(charset)
    if ctype in feed.FEED_CTYPES or ctype == "text/plain":
        args = (body, charset, ctype, max_chars, base or page.url)
        if len(body) < config.HTML_CHILD_MIN_BYTES:
            text, stats, feed_info = _text_extract(*args)
        else:
            text, stats, feed_info = _in_worker("text", args)
        if feed_info is not None:
            page.feed = feed_info
        return text, stats
    missing = page.sheets_missing if sheets is not None else None
    args = (body, charset, max_chars, ctype, sheets, missing, base or page.url)
    if len(body) < config.HTML_CHILD_MIN_BYTES:
        text, stats, page.images, page.pictures = _html_extract(*args)
    else:
        text, stats, page.images, page.pictures = _in_worker("html", args)
    return text, stats


def _in_worker(job: str, args: tuple) -> tuple:
    """Big body: worker process, service loop keeps its GIL."""
    from . import workers
    try:
        status, payload = workers.run(job, args, config.HTML_CHILD_TIMEOUT)
    except workers.WorkerTimeout as e:
        raise FetchError(f"page extraction exceeded {config.HTML_CHILD_TIMEOUT}s, aborted") from e
    except workers.WorkerCrashed as e:
        raise FetchError("page extraction crashed") from e
    if status != "ok":
        raise payload
    return payload


def _text_extract(body, charset, ctype, max_chars, base) -> tuple:
    """Feed or text/plain -> (text, stats, feed info or None)."""
    stats = CleanStats()
    feed_info = None
    if ctype in feed.FEED_CTYPES:
        text, feed_info = feed.parse(body, charset, ctype, base, stats)
    else:
        from .staticcss import decode_html
        text = decode_html(body, charset, is_html=False)[0]
    text = _cap(clean_text(text, stats), max_chars)
    flag_suspicious(text, stats)
    return text, stats, feed_info


def text_job(*args) -> tuple:
    """Worker job: ("ok", (text, stats, feed)) or ("exc", exception)."""
    try:
        return ("ok", _text_extract(*args))
    except Exception as e:  # noqa: BLE001
        return ("exc", e)


def _html_extract(body, charset, max_chars, ctype, sheets, missing, base) -> tuple:
    """-> (text, stats, images, pictures)."""
    text, stats = html_to_clean_text(body, charset, max_chars, ctype, sheets, missing)
    try:
        from .figures import extract_images, page_pictures
        from .staticcss import decode_html
        html_text = decode_html(body, charset)[0]
        images, pictures = extract_images(html_text, base), page_pictures(html_text, base)
    except Exception:  # noqa: BLE001
        images, pictures = [], []
    return text, stats, images, pictures


def html_job(*args) -> tuple:
    """Worker job (workers.py): ("ok", (text, stats, images, pictures)) or ("exc", exception)."""
    try:
        return ("ok", _html_extract(*args))
    except Exception as e:  # noqa: BLE001
        return ("exc", e)


def pdf_page_job(body: bytes, max_pages: int, budget_s: float, max_chars: int) -> tuple:
    """Worker job: PDF visible text + cleanup -> ("ok", (info, text, stats)) or ("err", reason)."""
    from .pdfsift import pdf_job
    status, info = pdf_job(body, max_pages, budget_s)
    if status != "ok":
        return status, info
    try:
        stats = CleanStats()
        text = _cap(clean_text(info["text"], stats), max_chars)
        flag_suspicious(text, stats)
        stats.flags = info["flags"] + stats.flags
    except Exception as e:  # noqa: BLE001
        return ("err", f"{type(e).__name__}: {str(e)[:150]}")
    return ("ok", (info, text, stats))


# ── stylesheets (static path) ─────────────────────────────────────────────

_LINK = re.compile(rb"<link\b[^>]*>", re.I)
_ATTR = re.compile(rb"""([a-zA-Z-]+)\s*=\s*(?:"([^"]*)"|'([^']*)'|([^\s>]+))""")
_SHEET_CACHE: dict[str, str] = {}
_SHEET_CACHE_LOCK = threading.Lock()
MAX_SHEETS, MAX_SHEET_BYTES, MAX_SHEETS_TOTAL = 8, 500_000, 1_500_000


def load_stylesheets(page_url: str, raw: bytes, client, deny: set[str], pin: bool,
                     archive_ts: str | None = None) -> tuple[list[str], int]:
    """Linked stylesheets for class-based hiding -> (texts, failed count)."""
    if client is None:
        return [], 0
    hrefs = []
    for tag in _LINK.findall(raw[:500_000]):
        attrs = {m.group(1).decode("ascii", "replace").lower():
                 (m.group(2) or m.group(3) or m.group(4) or b"").decode("utf-8", "replace")
                 for m in _ATTR.finditer(tag)}
        if "stylesheet" not in attrs.get("rel", "").lower().split() or not attrs.get("href"):
            continue
        media = attrs.get("media", "").lower()
        if media and "print" in media and "screen" not in media and "all" not in media:
            continue
        hrefs.append(urljoin(page_url, attrs["href"]))
    texts, failed, total = [], 0, 0
    for href in hrefs[:MAX_SHEETS]:
        try:
            href = canonical_url(urldefrag(href)[0])
        except FetchError:
            failed += 1
            continue
        key = f"{archive_ts}|{href}"
        css = _SHEET_CACHE.get(key)
        if css is None:
            target = f"https://web.archive.org/web/{archive_ts}cs_/{href}" if archive_ts else href
            try:
                _f, b, cs, _ct = fetch(target, client, deny, max_bytes=MAX_SHEET_BYTES, pin=pin,
                                       total_timeout=10, ctypes=("text/css",),
                                       allow_hop=(lambda u: u.startswith("https://web.archive.org/web/"))
                                       if archive_ts else None)
                from .staticcss import decode_html
                css = decode_html(b, cs, is_html=False)[0]
            except (FetchError, httpx.HTTPError, ValueError):
                failed += 1
                continue
            with _SHEET_CACHE_LOCK:
                _SHEET_CACHE[key] = css
                while len(_SHEET_CACHE) > 256:
                    _SHEET_CACHE.pop(next(iter(_SHEET_CACHE)))
        total += len(css)
        if total > MAX_SHEETS_TOTAL:
            failed += 1
            break
        texts.append(css)
    failed += max(0, len(hrefs) - MAX_SHEETS)
    return texts, failed

# ── archive fallback ──────────────────────────────────────────────────────

WAYBACK_API = "https://archive.org/wayback/available?url="


def get_json(url: str, client: httpx.Client, deny: set[str], pin: bool = True,
             max_bytes: int = 200_000):
    """Small JSON GET via checked + pinned path (no redirects)."""
    with _watchdog(client, 25), \
            open_pinned(client, "GET", url, deny, pin, headers={"Accept": "application/json"}) as r:
        if r.status_code != 200:
            raise FetchError(f"HTTP {r.status_code}")
        buf, over = _read(r, max_bytes, time.monotonic() + 20)
        if over:
            raise FetchError("JSON response too large")
    try:
        return json.loads(bytes(buf))
    except ValueError as e:
        raise FetchError("bad JSON") from e


_ARCHIVE_ANY = re.compile(r"^https://web\.archive\.org/web/\d{14}(?:id_|if_|im_|js_|cs_|oe_|fw_)?/.+$")
_ARCHIVE_URL = re.compile(r"^https://web\.archive\.org/web/(\d{14})(?:id_|if_)?/(.+)$")
# credential-like params: never sent to archive.org
_SECRET_PARAM = re.compile(r"(^|[_-])(sig|signature|token|key|secret|auth|session|sessionid|sid|password|pass|"
                           r"pwd|code|credential|access|apikey|jwt|otp|nonce|hmac|ticket|verifier|oauth|"
                           r"phpsessid|jsessionid|aspsessionid|email|mail|hash|state|grant|bearer)([_-]|$)|"
                           r"^x-(amz|goog|ms)-|^key-pair-id$", re.I)
_JWT = re.compile(r"^eyJ[\w-]{8,}\.[\w-]{8,}")


class _SecretValue:
    """JWTs, long random tokens; not article slugs."""

    @staticmethod
    def match(v: str) -> bool:
        if _JWT.match(v):
            return True
        if len(v) < 20 or not re.fullmatch(r"[A-Za-z0-9_\-]+", v) or v.count("-") > 3:
            return False
        if re.fullmatch(r"[0-9a-fA-F]{24,}", v):
            return True
        return bool(re.search(r"\d", v) and re.search(r"[a-z]", v) and re.search(r"[A-Z]", v))


_SECRET_VALUE = _SecretValue()


def archive_skip_reason(url: str, status: int) -> str | None:
    """Why URL must not go to archive.org (logins, credentials), or None."""
    from urllib.parse import parse_qsl, urlsplit
    if status == 401:
        return "needs a login"
    try:
        q = parse_qsl(urlsplit(url).query, keep_blank_values=True)
    except ValueError:
        return "unparseable query"
    def names(k: str):
        return [k] + re.findall(r"[A-Z]?[a-z]+|[A-Z]+(?![a-z])|\d+", k)
    if any(_SECRET_PARAM.search(n) for k, _ in q for n in names(k)):
        return "URL carries credentials"
    if any(_SECRET_VALUE.match(v) for _, v in q):
        return "URL carries credentials"
    path = urlsplit(url).path
    if ";" in path and re.search(r";\s*(jsessionid|sid|session)", path, re.I):
        return "URL carries credentials"
    if any(_SECRET_VALUE.match(seg) for seg in path.split("/")):
        return "URL looks like a private link"
    if re.search(r"/(s|share|shared|invite|unsubscribe|confirm|verify|magic|reset|activate|"
                 r"auth|token|download|dl|private|secret)/[^/]{6,}", path, re.I):
        return "URL looks like a private link"
    public = re.compile(r"^(v|id|p|page|q|query|search|list|lang|hl|sort|tab|utm_\w+)$", re.I)
    for _k, v in q:
        if public.match(_k) and "@" not in v:
            continue
        if "@" in v or (len(v) >= 8 and re.fullmatch(r"[A-Za-z0-9_\-=+/.]+", v)
                        and re.search(r"\d", v) and re.search(r"[A-Za-z]", v)):
            return "URL carries credentials"
    return None


def _same_site(a: str, b: str) -> bool:
    ha = norm_host(urlparse(a).hostname or "").removeprefix("www.")
    hb = norm_host(urlparse(b).hostname or "").removeprefix("www.")
    return bool(ha) and ha == hb


def archive_identity(final: str, requested: str) -> tuple[str, str]:
    """(timestamp, original) of Wayback URL; must be requested site."""
    m = _ARCHIVE_URL.match(final)
    orig = archived_original(final) if m else None
    if not m or not orig:
        raise FetchError("archive answered with something that isn't a snapshot")
    try:
        orig = canonical_url(orig)
    except FetchError as e:
        raise FetchError("archive snapshot of an unsupported URL") from e
    if not _same_site(orig, requested):
        raise FetchError("archived copy redirects to another site")
    return m.group(1), orig


def archive_lookup(url: str, client: httpx.Client, deny: set[str], pin: bool = True) -> str:
    """Closest validated Wayback snapshot timestamp, or FetchError."""
    from urllib.parse import quote
    data = get_json(WAYBACK_API + quote(url, safe=""), client, deny, pin)
    snap = ((data if isinstance(data, dict) else {}).get("archived_snapshots") or {})
    snap = snap.get("closest") if isinstance(snap, dict) else None
    if not isinstance(snap, dict) or snap.get("available") is not True:
        raise FetchError("no archived snapshot")
    if "status" in snap and str(snap.get("status")) != "200":
        raise FetchError("no archived snapshot")
    ts = str(snap.get("timestamp") or "")
    try:
        when = dt.datetime.strptime(ts, "%Y%m%d%H%M%S")
    except ValueError as e:
        raise FetchError("no archived snapshot") from e
    if not (dt.datetime(1996, 1, 1) <= when <= dt.datetime.now() + dt.timedelta(days=1)):
        raise FetchError("no archived snapshot")
    return ts


def fetch_archived(url: str, ts: str, client: httpx.Client, deny: set[str], pin: bool = True,
                   pdf_max_bytes: int = 0):
    """Snapshot's original bytes; every hop same-site snapshot, live web untouched."""
    raw = f"https://web.archive.org/web/{ts}id_/{url}"

    def hop_ok(u: str) -> bool:
        try:
            archive_identity(u, url)
            return True
        except FetchError:
            return False
    return fetch(raw, client, deny, pdf_max_bytes=pdf_max_bytes, pin=pin, allow_hop=hop_ok)


# ── one page ──────────────────────────────────────────────────────────────


@dataclass
class FetchSettings:
    """Network and extraction settings for one service instance."""
    pin: bool = True
    impersonate: str | None = None
    user_agent: str | None = None
    archive: bool = True
    min_chars: int = config.SHELL_MIN_CHARS
    pdf_enabled: bool = True
    pdf_max_bytes: int = config.PDF_MAX_BYTES
    pdf_max_pages: int = config.PDF_MAX_PAGES
    pdf_timeout: float = config.PDF_TIMEOUT

    @classmethod
    def from_config(cls) -> FetchSettings:
        return cls(pin=not config.USE_SYSTEM_PROXY,
                   impersonate=resolve_impersonate(config.IMPERSONATE),
                   user_agent=config.USER_AGENT or None,
                   archive=config.ARCHIVE_FALLBACK,
                   pdf_enabled=config.PDF_ENABLED)

    @property
    def pdf_cfg(self) -> dict:
        return {"enabled": self.pdf_enabled, "max_bytes": self.pdf_max_bytes,
                "max_pages": self.pdf_max_pages, "timeout": self.pdf_timeout}

    def cache_variant(self, archive: bool) -> dict:
        """Everything that changes what text a page yields."""
        return {"archive": archive, "ua": self.user_agent, "pdf": self.pdf_enabled,
                "pdf_pages": self.pdf_max_pages}

    def client(self, timeout: float = 15) -> httpx.Client:
        return make_client(self.pin, timeout=timeout, navigate=True, impersonate=self.impersonate,
                           user_agent=self.user_agent,
                           accept="text/html,application/xhtml+xml,text/plain;q=0.9,"
                                  "application/pdf;q=0.8,*/*;q=0.5")


def process(url: str, client: httpx.Client, deny: set[str], max_chars: int,
            settings: FetchSettings | None = None, archive: bool | None = None) -> Page:
    """Fetch + clean one page; archive fallback when `archive`. Never raises: Page.error."""
    fs = settings or FetchSettings()
    archive = fs.archive if archive is None else archive
    page = Page(url)
    try:
        url = canonical_url(urldefrag(url)[0])
    except FetchError as e:
        page.error = safe_error(e)
        return page
    page.url = url
    pc = fs.pdf_cfg
    pdf_bytes = int(pc["max_bytes"]) if pc.get("enabled", True) else 0
    pin = fs.pin
    try:
        result = None
        static_err = None
        try:
            result = fetch(url, client, deny, max_bytes=config.PAGE_MAX_BYTES, pdf_max_bytes=pdf_bytes,
                           pin=pin, total_timeout=config.PAGE_TOTAL_TIMEOUT)
        except BlockedError as e:
            static_err = e
        except (httpx.TimeoutException, httpx.NetworkError, httpx.RemoteProtocolError) as e:
            if not archive:
                raise
            why = "direct fetch timed out" if isinstance(e, httpx.TimeoutException) else "direct fetch failed"
            static_err = BlockedError(f"blocked: {why} ({type(e).__name__})", 0)
        final, body, charset, ctype = result if result else (url, b"", None, "")
        ctype = _classify(body, ctype)
        text, stats = ("", CleanStats())
        wall = None
        if result:
            sheets = None
            if ctype in HTML_CTYPES:
                sheets, page.sheets_missing = load_stylesheets(final, body, client, deny, pin)
            text, stats = _extract(body, charset, ctype, max_chars, pc, page, sheets, final)
            if ctype in HTML_CTYPES:
                wall = detect_challenge(body, 200, None, text)
                if not wall:
                    page.incomplete = shell_reason(body, text, fs.min_chars) or ""

        if static_err is None and wall:
            static_err = BlockedError(f"blocked: {wall}", 200, wall)
        if static_err is not None:
            page.blocked = str(static_err).removeprefix("blocked: ")
            if not archive:
                raise static_err
            skip = archive_skip_reason(url, getattr(static_err, "status", 0))
            if skip:
                raise FetchError(f"{static_err}; archive not asked ({skip})")
            try:
                ts = archive_lookup(url, client, deny, pin)
                final, body, charset, ctype = fetch_archived(url, ts, client, deny, pin=pin,
                                                             pdf_max_bytes=pdf_bytes)
                snap_ts, orig = archive_identity(final, url)
                ctype = _classify(body, ctype)
            except FetchError as e:
                raise FetchError(f"{static_err}; archive.org fallback also failed: {e}") from e
            if is_denied(orig, deny):
                raise FetchError("archive snapshot is of a denylisted domain")
            page.archived = {"timestamp": snap_ts, "original": orig}
            page.incomplete, page.feed = "", None
            sheets = None
            if ctype in HTML_CTYPES:
                sheets, page.sheets_missing = load_stylesheets(orig, body, client, deny, pin, snap_ts)
            text, stats = _extract(body, charset, ctype, max_chars, pc, page, sheets, orig)
            if not text.strip() or detect_challenge(body, 200, None, text):
                raise FetchError(f"{static_err}; archive snapshot had no usable text")
        page.final_url = final
        page.ctype = feed.FORMAT_CTYPE[page.feed["format"]] if page.feed else ctype
        page.text, page.stats = text, stats
    except (FetchError, httpx.HTTPError, ValueError) as e:
        page.error = safe_error(e)
    except Exception as e:  # noqa: BLE001  # one bad page must never take the service down
        logger.warning("webexplorer: internal error on a page (%s)", type(e).__name__)
        page.error = f"internal error while processing page ({type(e).__name__})"
    if page.error:
        page.text, page.feed = "", None
    return page


def extract_pdf(data: bytes, max_chars: int, settings: FetchSettings | None = None) -> Page:
    """Visible text of caller-supplied PDF (same checks)."""
    fs = settings or FetchSettings()
    page = Page("", ctype="application/pdf")
    try:
        if len(data) > fs.pdf_max_bytes:
            raise FetchError(f"PDF larger than {fs.pdf_max_bytes // 1_000_000} MB limit")
        if not data.startswith(b"%PDF-"):
            raise FetchError("not a PDF")
        page.text, page.stats = _extract(data, None, "application/pdf", max_chars, fs.pdf_cfg, page)
    except (FetchError, ValueError) as e:
        page.error = safe_error(e)
    except Exception as e:  # noqa: BLE001
        page.error = f"internal error while processing PDF ({type(e).__name__})"
    if page.error:
        page.text = ""
    return page


# ── JS render result ──────────────────────────────────────────────────────


_STAT_INTS = ("dropped_tags", "dropped_hidden", "injection_hits", "invisible_chars", "role_tokens")


def _add_stats(into: CleanStats, d: dict | None) -> None:
    if not isinstance(d, dict):
        return
    for k in _STAT_INTS:
        v = d.get(k)
        if isinstance(v, int) and not isinstance(v, bool):
            setattr(into, k, getattr(into, k) + v)
    into.flags.extend(str(f) for f in (d.get("flags") or ()) if isinstance(f, str))
    into.risky.extend(str(f) for f in (d.get("risky") or ()) if isinstance(f, str))


RENDER_NO_GAIN = "render found no more text than the static read"


def render_retry_worthy(page: Page) -> bool:
    """Render failed (busy, cap, crash): don't cache."""
    r = page.render
    return isinstance(r, dict) and not r.get("used") and bool(r.get("error")) and r.get("error") != RENDER_NO_GAIN


def merge_render(page: Page, res: dict, why: str, replace: bool) -> None:
    """Fold render result into ``page``.

    replace=True: render is the read; else used only if longer. Render texts untrusted.
    """
    res = res if isinstance(res, dict) else {}
    sections = [s for s in (res.get("sections") or ()) if isinstance(s, dict)]
    load = next((s for s in sections if s.get("kind") == "load"), None)
    info = {"used": False, "why": why, "error": safe_error(res.get("error")) if res.get("error") else "",
            "steps": [], "links": [], "elements": [], "net": res.get("net") if isinstance(res.get("net"), dict) else {},
            "stopped": str(res.get("stopped") or "")[:60]}
    if not res.get("ok") or load is None:
        info["error"] = info["error"] or "render failed"
        page.render = info
        return
    text = str(load.get("text") or "")
    if not replace and len(text.strip()) <= len(page.text.strip()):
        info["error"] = RENDER_NO_GAIN
        page.render = info
        return
    stats = CleanStats()
    _add_stats(stats, load.get("stats"))
    steps = []
    for s in sections:
        if s is load:
            continue
        _add_stats(stats, s.get("stats"))
        steps.append({"n": int(s.get("step") or 0), "kind": str(s.get("kind") or ""),
                      "what": str(s.get("what") or "")[:120], "label": str(s.get("label") or "")[:80],
                      "url": str(s.get("url") or "")[:2048], "ok": bool(s.get("ok")),
                      "error": str(s.get("error") or "")[:200], "text": str(s.get("text") or ""),
                      "navigated": bool(s.get("navigated"))})
    stats.flags = stats.flags[:20]
    info.update(used=True, steps=steps,
                links=[ln for ln in (res.get("links") or ()) if isinstance(ln, dict)][:config.RENDER_MAX_LINKS],
                elements=[e for e in (res.get("elements") or ()) if isinstance(e, dict)][:config.RENDER_MAX_ELEMENTS])
    page.render = info
    if res.get("pictures"):
        from .figures import clean_pictures
        share = [p for p in page.pictures if p.get("kind") == "og"]
        page.pictures = clean_pictures([*share, *(p for p in res["pictures"] if isinstance(p, dict)), *page.pictures])
    page.text, page.stats = text, stats
    page.final_url = str(load.get("url") or page.final_url or page.url)
    page.ctype = "text/html"
    page.incomplete = ""
    page.sheets_missing = 0
    page.error = ""


# ── JSON shape ────────────────────────────────────────────────────────────


def page_to_cache(p: Page) -> dict:
    return {"final_url": p.final_url, "text": p.text, "stats": dataclasses.asdict(p.stats),
            "pdf_info": p.pdf_info, "blocked": p.blocked, "archived": p.archived,
            "ctype": p.ctype, "sheets_missing": p.sheets_missing, "incomplete": p.incomplete,
            "render": p.render, "feed": p.feed, "images": p.images,
            "pictures": p.pictures}


def page_from_cache(url: str, d: dict) -> Page:
    return Page(url, final_url=d["final_url"], text=d["text"], stats=CleanStats(**d["stats"]),
                pdf_info=d.get("pdf_info"), blocked=d.get("blocked", ""), archived=d.get("archived"),
                ctype=d.get("ctype", ""), sheets_missing=d.get("sheets_missing", 0),
                incomplete=d.get("incomplete", ""), render=d.get("render"), feed=d.get("feed"),
                images=list(d.get("images") or []), pictures=list(d.get("pictures") or []))


def _archive_json(p: Page) -> dict | None:
    if not p.archived:
        return None
    ts = p.archived.get("timestamp", "")
    date = f"{ts[:4]}-{ts[4:6]}-{ts[6:8]}" if len(ts) >= 8 else ""
    return {"timestamp": ts, "date": date, "original": p.archived.get("original", "")}


def page_json(p: Page, cached_age: float | None = None) -> dict:
    """API page object. All but `ok`, counts, dates untrusted."""
    s = p.stats
    pdf = None
    if p.pdf_info:
        pdf = {k: p.pdf_info.get(k) for k in ("pages_total", "pages_read", "hidden", "info", "method")}
    flags = list(s.flags)
    unjudged = list(dict.fromkeys(s.risky))
    suspicious = bool(s.injection_hits or s.role_tokens or flags)
    return {
        "ok": not p.error,
        "url": p.url,
        "final_url": p.final_url,
        "content_type": p.ctype,
        "text": p.text,
        "chars": len(p.text),
        "truncated": p.text.endswith(TRUNCATED),
        "error": p.error,
        "blocked": p.blocked,
        "archived": _archive_json(p),
        "incomplete": p.incomplete,
        "render": p.render,
        "pdf": pdf,
        "feed": p.feed,
        "images": p.images,  # [{url, caption, kind}], untrusted
        "pictures": p.pictures,  # [{url, alt, kind}], untrusted
        "injection": {
            "suspicious": suspicious,
            "instruction_hits": s.injection_hits,
            "role_tokens_removed": s.role_tokens,
            "invisible_chars_removed": s.invisible_chars,
            "hidden_elements_removed": s.dropped_hidden,
            "flags": flags[:20],
            "unjudged": unjudged,
            "stylesheets_missing": p.sheets_missing,
        },
        "cache": {"hit": cached_age is not None,
                  "age_seconds": round(cached_age, 1) if cached_age is not None else None},
    }

