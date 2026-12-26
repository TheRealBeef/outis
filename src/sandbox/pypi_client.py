"""PyPI lookups for package browser and ``package_info``.

PyPI content untrusted: page gets nh3-sanitized HTML; agent gets plain text.
"""
from __future__ import annotations

import html
import json
import logging
import os
import re
import threading
import time
from typing import Any, Dict, List, Optional, Tuple

from src import constants as C

logger = logging.getLogger(__name__)

_LOCK = threading.Lock()
_INDEX_FETCH = threading.Lock()
_INFO_CACHE: Dict[Tuple[str, str], Tuple[float, Dict[str, Any]]] = {}
_INFO_SIZES: Dict[Tuple[str, str], int] = {}
_INDEX: Dict[str, Any] = {"at": 0.0, "names": [], "failed_at": 0.0}
_NAME_RE = re.compile(r"^[A-Za-z0-9](?:[A-Za-z0-9._-]*[A-Za-z0-9])?$")
_VERSION_RE = re.compile(r"^[A-Za-z0-9.+!_-]{1,64}$")
_REDIRECTS = (301, 302, 303, 307, 308)


class PyPIError(RuntimeError):
    def __init__(self, message: str, status: int = 502):
        super().__init__(message)
        self.status = status


def _redirect_target(current: str, location: str) -> str:
    """Redirect target: same host and port, https only."""
    from urllib.parse import urljoin, urlsplit
    nxt = urljoin(current, location or "")
    a, b = urlsplit(current), urlsplit(nxt)
    if b.scheme != "https" or (b.hostname or "").lower() != (a.hostname or "").lower() \
            or (b.port or 443) != (a.port or (443 if a.scheme == "https" else 80)) or b.username or b.password:
        raise PyPIError("PyPI redirected elsewhere (refused).", 502)
    return nxt


def _get(path: str, *, accept: str = "application/json", max_bytes: int = C.PYPI_INFO_MAX_BYTES,
         deadline: Optional[float] = None) -> bytes:
    """GET ``PYPI_BASE_URL + path``; body capped in size and total time (``deadline`` s)."""
    import httpx
    url = C.PYPI_BASE_URL + path
    end = time.monotonic() + (C.PYPI_FETCH_DEADLINE_SECONDS if deadline is None else deadline)

    def _late() -> None:
        if time.monotonic() > end:
            raise PyPIError("PyPI took too long.", 504)

    try:
        with httpx.Client(timeout=C.PYPI_TIMEOUT_SECONDS, follow_redirects=False, trust_env=True,
                          headers={"Accept": accept, "User-Agent": "Outis python-packages"}) as client:
            for _hop in range(C.PYPI_REDIRECTS_MAX + 1):
                with client.stream("GET", url) as resp:
                    _late()
                    if resp.status_code in _REDIRECTS:
                        url = _redirect_target(url, resp.headers.get("location", ""))
                        continue
                    if resp.status_code == 404:
                        raise PyPIError("Not found on PyPI.", 404)
                    if resp.status_code >= 400:
                        raise PyPIError(f"PyPI answered HTTP {resp.status_code}.", 502)
                    body = bytearray()
                    for chunk in resp.iter_bytes():
                        body += chunk
                        if len(body) > max_bytes:
                            raise PyPIError("PyPI answer too large.", 502)
                        _late()
                    return bytes(body)
            raise PyPIError("PyPI redirected too often.", 502)
    except PyPIError:
        raise
    except httpx.HTTPError as exc:
        raise PyPIError(f"PyPI unreachable: {type(exc).__name__}", 504) from None


def _check_name(name: Any) -> str:
    name = str(name or "").strip()
    if not _NAME_RE.match(name) or len(name) > 100:
        raise PyPIError("Not a package name.", 400)
    return name


def _canonical(name: str) -> str:
    return re.sub(r"[-_.]+", "-", name).lower()


# ── description ───────────────────────────────────────────────────────────

_TAGS = {"a", "p", "br", "hr", "h1", "h2", "h3", "h4", "h5", "h6", "ul", "ol", "li", "strong", "em", "b", "i",
         "code", "pre", "blockquote", "table", "thead", "tbody", "tr", "th", "td", "del", "sup", "sub", "dl",
         "dt", "dd"}
_IMG_MD = re.compile(r"!\[([^\]]*)\]\([^)]*\)")
_IMG_HTML = re.compile(r"<img\b[^>]*?(?:alt\s*=\s*\"([^\"]*)\"[^>]*)?>", re.I)


def description_html(text: str, content_type: str) -> str:
    """Sanitized info-panel HTML. No images loaded."""
    text = str(text or "")[:C.PYPI_DESCRIPTION_MAX_CHARS]
    kind = str(content_type or "").split(";")[0].strip().lower()
    if kind == "text/markdown":
        import markdown
        import nh3
        text = _IMG_MD.sub(lambda m: f"[image: {m.group(1)}]" if m.group(1) else "[image]", text)
        text = _IMG_HTML.sub(lambda m: f"[image: {m.group(1)}]" if m.group(1) else "[image]", text)
        rendered = markdown.markdown(text, extensions=["fenced_code", "tables"])
        return nh3.clean(rendered, tags=_TAGS, attributes={"a": {"href", "title"}},
                         url_schemes={"http", "https"}, link_rel="noopener noreferrer nofollow",
                         set_tag_attribute_values={"a": {"target": "_blank"}},
                         clean_content_tags={"script", "style", "iframe", "object", "embed", "svg", "math",
                                             "template", "noscript"})
    return f'<pre class="pypi-desc-text">{html.escape(text)}</pre>'


def description_text(text: str, limit: int) -> str:
    """Plain-text description for agent."""
    text = re.sub(r"<[^>]+>", "", _IMG_MD.sub("", str(text or "")))
    text = re.sub(r"\n{3,}", "\n\n", text).strip()
    return text[:limit] + (" [...]" if len(text) > limit else "")


# ── info ──────────────────────────────────────────────────────────────────

def _version_key(v: str):
    try:
        from packaging.version import Version
        return (1, Version(v))
    except Exception:
        return (0, v)


def _links(info: Dict[str, Any]) -> List[Dict[str, str]]:
    out: List[Dict[str, str]] = []
    seen = set()
    pairs = [("Homepage", info.get("home_page"))] + list((info.get("project_urls") or {}).items())
    for label, url in pairs:
        url = str(url or "").strip()
        if not re.match(r"^https?://[^\s\"'<>]+$", url) or url in seen:
            continue
        seen.add(url)
        out.append({"label": str(label or "Link")[:60], "url": url[:500]})
    return out[:12]


def info(name: Any, version: Any = None) -> Dict[str, Any]:
    """One project's PyPI data (``version``: that release), cached 1 h."""
    name = _check_name(name)
    ver = str(version or "").strip()
    if ver and not _VERSION_RE.match(ver):
        raise PyPIError("Not a version.", 400)
    key = (_canonical(name), ver)
    now = time.time()
    with _LOCK:
        hit = _INFO_CACHE.get(key)
        if hit and now - hit[0] < C.PYPI_INFO_TTL_SECONDS:
            return hit[1]
    raw = _get(f"/pypi/{name}/{ver}/json" if ver else f"/pypi/{name}/json")
    try:
        data = json.loads(raw.decode("utf-8", "replace"))
    except ValueError:
        raise PyPIError("PyPI answer is not JSON.", 502) from None
    i = data.get("info") or {}
    releases = data.get("releases") or {}
    versions = sorted((v for v in releases if _VERSION_RE.match(str(v))), key=_version_key, reverse=True)
    if not versions and i.get("version"):
        versions = [str(i["version"])]
    files = data.get("urls") or []
    upload = ""
    if files:
        upload = str(files[0].get("upload_time_iso_8601") or files[0].get("upload_time") or "")
    kinds = {str(f.get("packagetype") or "") for f in files if isinstance(f, dict)}
    first = min((str(f.get("upload_time_iso_8601") or f.get("upload_time") or "")
                 for rel in releases.values() if isinstance(rel, list) for f in rel
                 if isinstance(f, dict) and (f.get("upload_time_iso_8601") or f.get("upload_time"))),
                default="")
    license_text = str(i.get("license_expression") or i.get("license") or "").strip()
    if len(license_text) > 120:
        license_text = license_text.splitlines()[0][:120] + " [...]"
    out = {
        "name": str(i.get("name") or name),
        "version": str(i.get("version") or ver),
        "summary": str(i.get("summary") or "")[:500],
        "author": str(i.get("author") or i.get("maintainer") or "")[:200],
        "license": license_text,
        "links": _links(i),
        "requires_python": str(i.get("requires_python") or "")[:100],
        "requires_dist": [str(r)[:200] for r in (i.get("requires_dist") or [])][:100],
        "versions": versions[:C.PYPI_VERSIONS_MAX],
        "upload_time": upload[:40],
        "first_upload_time": first[:40],
        "wheel": "bdist_wheel" in kinds,
        "sdist": "sdist" in kinds,
        "yanked": bool(i.get("yanked")),
        "description_content_type": str(i.get("description_content_type") or ""),
        "description": str(i.get("description") or "")[:C.PYPI_STORED_DESCRIPTION_MAX_CHARS],
        "package_url": f"https://pypi.org/project/{name}/",
        "source": "PyPI (Internet, untrusted)",
    }
    _cache_info(key, now, out)
    return out


def _cache_info(key: Tuple[str, str], now: float, out: Dict[str, Any]) -> None:
    """Keep ``out``; evict oldest past PYPI_INFO_CACHE_MAX_BYTES (JSON size) or 500 entries."""
    size = len(json.dumps(out, default=str))
    with _LOCK:
        _INFO_CACHE[key] = (now, out)
        _INFO_SIZES[key] = size
        for k in sorted(_INFO_CACHE, key=lambda k: _INFO_CACHE[k][0]):
            if sum(_INFO_SIZES.get(x, 0) for x in _INFO_CACHE) <= C.PYPI_INFO_CACHE_MAX_BYTES \
                    and len(_INFO_CACHE) <= 500:
                break
            if k == key:
                continue
            _INFO_CACHE.pop(k, None)
            _INFO_SIZES.pop(k, None)


def cached_info(name: Any, version: Any = None) -> Optional[Dict[str, Any]]:
    """Fresh cached ``info`` or None; never fetches (sync gate paths)."""
    try:
        key = (_canonical(_check_name(name)), str(version or "").strip())
    except PyPIError:
        return None
    with _LOCK:
        hit = _INFO_CACHE.get(key)
    if hit and time.time() - hit[0] < C.PYPI_INFO_TTL_SECONDS:
        return hit[1]
    return None


def info_cache_bytes() -> int:
    with _LOCK:
        return sum(_INFO_SIZES.get(k, 0) for k in _INFO_CACHE)


def info_for_page(name: Any, version: Any = None) -> Dict[str, Any]:
    data = dict(info(name, version))
    data["description_html"] = description_html(data.pop("description"), data["description_content_type"])
    return data


def info_for_agent(name: Any, version: Any = None) -> Dict[str, Any]:
    data = dict(info(name, version))
    data["description"] = description_text(data["description"], C.PYPI_AGENT_DESCRIPTION_CHARS)
    data["versions"] = data["versions"][:15]
    return data


# ── search ────────────────────────────────────────────────────────────────

def _index_file() -> str:
    return os.path.join(C.PYPI_CACHE_DIR, "simple-index.json")


def _index_fresh(now: float) -> Optional[List[str]]:
    with _LOCK:
        if _INDEX["names"] and now - _INDEX["at"] < C.PYPI_INDEX_TTL_SECONDS:
            return _INDEX["names"]
    return None


def index_names() -> List[str]:
    """All index names, refreshed daily ([] when unreachable). Single flight, backoff after failure."""
    now = time.time()
    hit = _index_fresh(now)
    if hit is not None:
        return hit
    with _INDEX_FETCH:
        now = time.time()
        hit = _index_fresh(now)
        if hit is not None:
            return hit
        cached = None
        try:
            with open(_index_file(), encoding="utf-8") as fh:
                cached = json.load(fh)
            if now - float(cached.get("at") or 0) < C.PYPI_INDEX_TTL_SECONDS and cached.get("names"):
                with _LOCK:
                    _INDEX.update(at=float(cached["at"]), names=list(cached["names"]))
                return _INDEX["names"]
        except (OSError, ValueError, TypeError, AttributeError):
            cached = None
        stale = list((cached or {}).get("names") or []) if isinstance(cached, dict) else []
        with _LOCK:
            stale = stale or list(_INDEX["names"])
            if now - float(_INDEX.get("failed_at") or 0) < C.PYPI_INDEX_RETRY_SECONDS:
                return stale
        try:
            raw = _get("/simple/", accept="application/vnd.pypi.simple.v1+json", max_bytes=C.PYPI_INDEX_MAX_BYTES,
                       deadline=C.PYPI_INDEX_DEADLINE_SECONDS)
            projects = json.loads(raw.decode("utf-8", "replace")).get("projects") or []
            names = [str(p.get("name")) for p in projects if isinstance(p, dict) and p.get("name")]
        except (PyPIError, ValueError, AttributeError) as exc:
            logger.info("PyPI index unavailable (next try in %ss): %s", C.PYPI_INDEX_RETRY_SECONDS, exc)
            with _LOCK:
                _INDEX["failed_at"] = now
            return stale
        with _LOCK:
            _INDEX.update(at=now, names=names, failed_at=0.0)
        try:
            os.makedirs(C.PYPI_CACHE_DIR, exist_ok=True)
            tmp = _index_file() + f".{os.getpid()}.tmp"
            with open(tmp, "w", encoding="utf-8") as fh:
                json.dump({"at": now, "names": names}, fh)
            os.replace(tmp, _index_file())
        except OSError as exc:
            logger.info("PyPI index cache not written: %s", exc)
        return names


def search(query: Any, limit: int = C.PYPI_SEARCH_MAX) -> Dict[str, Any]:
    """Names matching ``query``: exact (with summary), prefix, substring, close."""
    q = str(query or "").strip()
    if not q or len(q) > 100 or not re.match(r"^[A-Za-z0-9._ -]+$", q):
        raise PyPIError("Search with letters, digits, '.', '_' or '-'.", 400)
    cq = _canonical(q.replace(" ", "-"))
    results: List[Dict[str, Any]] = []
    seen = set()
    exact = None
    if _NAME_RE.match(q.replace(" ", "-")):
        try:
            exact = info(q.replace(" ", "-"))
        except PyPIError as exc:
            if exc.status not in (404, 400):
                logger.info("PyPI exact lookup failed: %s", exc)
    if exact:
        results.append({"name": exact["name"], "version": exact["version"], "summary": exact["summary"],
                        "exact": True})
        seen.add(_canonical(exact["name"]))
    names = index_names()
    prefix, sub = [], []
    for n in names:
        cn = _canonical(n)
        if cn in seen:
            continue
        if cn.startswith(cq):
            prefix.append(n)
        elif cq in cn:
            sub.append(n)
    prefix.sort(key=lambda n: (len(n), n.lower()))
    sub.sort(key=lambda n: (len(n), n.lower()))
    picked = prefix + sub
    if len(picked) < 5 and names and len(cq) >= 3:
        import difflib
        by_canon = {}
        for n in names:
            cn = _canonical(n)
            if cn[:1] == cq[:1] and abs(len(cn) - len(cq)) <= 3:
                by_canon[cn] = n
        close = difflib.get_close_matches(cq, list(by_canon), n=10, cutoff=0.8)
        picked += [by_canon[c] for c in close if c not in seen and by_canon.get(c) not in picked]
    for n in picked:
        if len(results) >= limit:
            break
        seen.add(_canonical(n))
        results.append({"name": n, "exact": False})
    return {"query": q, "results": results, "index": bool(names), "source": "PyPI (Internet, untrusted)"}
