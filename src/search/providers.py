"""Search providers: SearXNG, Brave, DuckDuckGo, Google PSE, Tavily, Serper, You.com."""

import json
import logging
import os
import re
from contextvars import ContextVar
from typing import List, Optional
from urllib.parse import urljoin, urlparse, parse_qs

import httpx
from bs4 import BeautifulSoup

from src.constants import (
    APP_VERSION, SEARXNG_INSTANCE, REQUEST_TIMEOUT, WEB_FETCH_USER_AGENT, YOU_COM_FREE_MAX_RESULTS,
    YOU_COM_FREE_SEARCH_URL, YOU_COM_KEYED_MAX_RESULTS, YOU_COM_KEYED_SEARCH_URL,
)
from .analytics import RateLimitError, error_logger
from .query import build_enhanced_query

logger = logging.getLogger(__name__)

PROVIDER_INFO = {
    "searxng":  ("SearXNG",           False, True),
    "brave":    ("Brave Search",      True,  False),
    "duckduckgo": ("DuckDuckGo",      False, False),
    "google_pse": ("Google PSE",      True,  False),
    "tavily":   ("Tavily",            True,  False),
    "serper":   ("Serper",            True,  False),
    "you_com":  ("You.com",           False, False),
    "auto":     ("Auto",              False, False),
    "disabled": ("Disabled",          False, False),
}


_PROVIDER_FAILURE: ContextVar[Optional[str]] = ContextVar("outis_search_provider_failure", default=None)


def _failure_text(exc: BaseException) -> str:
    if isinstance(exc, httpx.HTTPStatusError):
        return f"HTTP {exc.response.status_code}"
    if isinstance(exc, httpx.TimeoutException):
        return "timed out"
    if isinstance(exc, (httpx.ConnectError, httpx.ProxyError, httpx.NetworkError, ConnectionError)):
        return f"unreachable ({type(exc).__name__})"
    return type(exc).__name__


def _note_failure(reason) -> None:
    _PROVIDER_FAILURE.set(_failure_text(reason) if isinstance(reason, BaseException) else str(reason))


def take_provider_failure() -> Optional[str]:
    """Why last provider call failed empty (then cleared)."""
    reason = _PROVIDER_FAILURE.get()
    _PROVIDER_FAILURE.set(None)
    return reason


def _get_search_settings() -> dict:
    """Search settings from admin config, env fallback."""
    try:
        from src.settings.store import load_settings
        settings = dict(load_settings())
    except Exception:
        settings = {}
    if str(settings.get("search_provider") or "").strip().lower() in _AUTO_VALUES:
        settings["search_provider"] = resolve_provider("auto")
        settings["_search_provider_auto"] = True
    return settings


_AUTO_VALUES = ("", "auto")


def resolve_provider(provider: str) -> str:
    """"auto" -> "searxng"; else unchanged."""
    provider = str(provider or "").strip().lower()
    return "searxng" if provider in _AUTO_VALUES else provider


def search_instance_for(settings: dict) -> str:
    """SearXNG URL: ``search_url``, else SEARXNG_INSTANCE."""
    url = (settings.get("search_url") or "").strip()
    if url:
        return url.rstrip("/")
    return SEARXNG_INSTANCE.rstrip("/")


def _get_search_instance() -> str:
    """Active SearXNG URL from saved settings."""
    return search_instance_for(_get_search_settings())


_PROVIDER_KEY_FIELDS = {
    "brave": "brave_api_key",
    "google_pse": "google_pse_key",
    "tavily": "tavily_api_key",
    "serper": "serper_api_key",
    "you_com": "ydc_api_key",
}


def _get_provider_key(provider: str) -> str:
    """Provider key from Settings, else its env var."""
    from src.settings.env import env_fallback
    field = _PROVIDER_KEY_FIELDS.get(provider, "")
    if not field:
        return ""
    val = (_get_search_settings().get(field) or "").strip()
    return val or env_fallback(field)


def _get_pse_cx() -> str:
    from src.settings.env import env_fallback
    return (_get_search_settings().get("google_pse_cx") or "").strip() or env_fallback("google_pse_cx")


def _get_result_count() -> int:
    """Configured result count, default 5."""
    from src.settings.schema import read
    return int(read("search_result_count"))


def provider_configured(provider: str) -> bool:
    """Config readiness only; configured engine can still fail upstream."""
    if provider in {"searxng", "searxng_yep", "duckduckgo", "you_com"}:
        return True
    if provider not in {"brave", "google_pse", "tavily", "serper"}:
        return False
    if not _get_provider_key(provider):
        return False
    if provider == "google_pse":
        return bool(_get_pse_cx())
    return True


_SAFESEARCH_LEVELS = ("strict", "moderate", "off")


def _get_safesearch_level() -> str:
    """Configured SafeSearch level, canonical."""
    settings = _get_search_settings()
    raw = (settings.get("search_safesearch") or "strict").strip().lower()
    if raw in _SAFESEARCH_LEVELS:
        return raw
    aliases = {
        "on": "strict", "high": "strict", "2": "strict",
        "medium": "moderate", "1": "moderate", "default": "moderate",
        "none": "off", "disabled": "off", "0": "off",
    }
    return aliases.get(raw, "strict")


def _safesearch_for(provider: str) -> Optional[str]:
    """Canonical SafeSearch -> provider-specific values."""
    level = _get_safesearch_level()
    if provider == "searxng":
        return {"strict": "2", "moderate": "1", "off": "0"}[level]
    if provider in ("brave", "you_com"):
        return level
    if provider == "duckduckgo_lib":
        return {"strict": "on", "moderate": "moderate", "off": "off"}[level]
    if provider == "duckduckgo_html":
        return {"strict": "1", "moderate": "-1", "off": "-2"}[level]
    if provider == "google_pse":
        return None if level == "off" else "active"
    if provider == "serper":
        return None if level == "off" else "active"
    return None


_NEWS_HINTS = (
    "news", "nyheter", "headlines", "breaking", "idag",
    "current events", "what's happening", "what is happening",
)
_NEWS_EVENT_HINT_RE = re.compile(
    r"\b(?:deport(?:ation|ed|ing)?|arrest(?:ed|s)?|election(?:s)?|"
    r"evacuat(?:e|ed|ion)|flood(?:ing|s|ed)?|sanction(?:s|ed)?)\b",
    re.IGNORECASE,
)
_SOFTWARE_RELEASE_HINTS = (
    "github",
    "gitlab",
    "release",
    "releases",
    "version",
    "versions",
    "changelog",
    "change log",
    "pypi",
    "npm",
    "package",
)

_GENERAL_ENGINES = os.environ.get("SEARXNG_GENERAL_ENGINES", "google,brave,duckduckgo")


def searxng_search_api(query: str, count: Optional[int] = None, categories: str = "general",
                       time_filter: Optional[str] = None, *, engines: Optional[str] = None) -> List[dict]:
    """SearXNG JSON API search. Returns [{title, url, snippet}]."""
    count = count if count is not None else _get_result_count()
    instance = _get_search_instance()
    api_key = ""
    headers = {"User-Agent": WEB_FETCH_USER_AGENT}
    if api_key:
        headers["Authorization"] = f"Bearer {api_key}"
    params = {
        "q": query,
        "format": "json",
        "language": "en",
        "safesearch": _safesearch_for("searxng"),
    }
    q_lc = query.lower()
    is_software_release_query = any(h in q_lc for h in _SOFTWARE_RELEASE_HINTS)
    is_news = (
        not is_software_release_query
        and (
            any(h in q_lc for h in _NEWS_HINTS)
            or bool(_NEWS_EVENT_HINT_RE.search(query))
            or (
                bool(re.search(r'\bdevelopments\b', query, re.I))
                and bool(re.search(r'\b(?:latest|recent|today|this\s+(?:week|month)|past\s+(?:week|month))\b', query, re.I))
            )
        )
    )
    if is_news and categories == "general":
        params["categories"] = "news"
        if time_filter in ("day", "week", "month", "year"):
            params["time_range"] = time_filter
    else:
        params["categories"] = categories
        if time_filter in ("day", "week", "month", "year"):
            params["time_range"] = time_filter
        if categories == "general" and _GENERAL_ENGINES:
            params["engines"] = _GENERAL_ENGINES
    if engines:
        params["categories"] = "general"
        params["engines"] = engines
    try:
        def _parse_results(results):
            return [
                {
                    "title": r.get("title", ""),
                    "url": r.get("url", ""),
                    "snippet": r.get("content", ""),
                    "provider": "searxng",
                    "engines": r.get("engines", []),
                    "published_date": r.get("publishedDate"),
                    "query": query,
                }
                for r in results[:count]
                if r.get("url")
            ]

        def _run(search_params):
            response = httpx.get(
                f"{instance}/search",
                params=search_params,
                headers=headers or None,
                timeout=15,
            )
            response.raise_for_status()
            data = response.json()
            return _parse_results(data.get("results", [])), data

        active_params = params
        parsed, data = _run(active_params)
        if not parsed and active_params.get("categories") == "news":
            fallback = {**active_params, "categories": "general"}
            if _GENERAL_ENGINES:
                fallback["engines"] = _GENERAL_ENGINES
            logger.info(
                "SearXNG news search returned 0 results for %r; retrying general engines",
                query,
            )
            active_params = fallback
            parsed, data = _run(active_params)
        if not parsed and active_params.get("language"):
            fallback = dict(active_params)
            fallback.pop("language", None)
            logger.info(
                "SearXNG language-pinned search returned 0 results for %r; retrying without language",
                query,
            )
            active_params = fallback
            parsed, data = _run(active_params)
        if not parsed and active_params.get("engines"):
            fallback = dict(active_params)
            fallback.pop("engines", None)
            logger.info(
                "SearXNG pinned engines returned 0 results for %r; retrying default engines",
                query,
            )
            parsed, data = _run(fallback)
        logger.info(f"SearXNG JSON API returned {len(parsed)} results for: {query}")
        if not parsed:
            unresponsive = data.get("unresponsive_engines") if isinstance(data, dict) else None
            if unresponsive:
                logger.info(f"SearXNG unresponsive engines for {query!r}: {unresponsive}")
        return parsed
    except Exception as e:
        logger.warning(f"SearXNG JSON API search failed: {e}")
        _note_failure(e)
        html_results = searxng_search(query, max_results=count, search_params=active_params)
        if html_results:
            logger.info(f"SearXNG HTML fallback returned {len(html_results)} results for: {query}")
        return html_results


def searxng_search(query, max_results=10, *, search_params=None):
    """SearXNG search via HTML parsing."""
    instance = _get_search_instance()
    api_key = ""
    req_headers = {"User-Agent": WEB_FETCH_USER_AGENT}
    if api_key:
        req_headers["Authorization"] = f"Bearer {api_key}"
    params = {key: value for key, value in (search_params or {}).items()
              if key in {'categories', 'engines', 'language', 'time_range'}}
    params.update({'q': query, 'safesearch': _safesearch_for('searxng')})
    try:
        response = httpx.get(
            f"{instance}/search",
            params=params,
            headers=req_headers,
            timeout=10,
        )
        if not response.is_success:
            _note_failure(f"HTTP {response.status_code}")
        if response.is_success:
            _PROVIDER_FAILURE.set(None)
            soup = BeautifulSoup(response.text, "html.parser")
            results = []
            for article in soup.select("article.result")[:max_results]:
                title_elem = article.select_one("h3 a")
                if not title_elem:
                    continue
                title = title_elem.get_text(strip=True)
                url = title_elem.get("href", "")
                snippet_elem = article.select_one("p.content")
                snippet = snippet_elem.get_text(strip=True) if snippet_elem else ""
                results.append({"title": title, "url": url, "snippet": snippet})
            logger.info(f"SearXNG search (HTML) returned {len(results)} results")
            return results
    except Exception as e:
        logger.error(f"SearXNG search failed: {e}")
        _note_failure(e)
    return []


def brave_search(query: str, count: Optional[int] = None, time_filter: Optional[str] = None) -> List[dict]:
    """Brave API search; key from admin settings or env."""
    count = count if count is not None else _get_result_count()
    api_key = _get_provider_key("brave")
    return _brave_search_impl(query, count, time_filter, search_config={"brave_api_key": api_key})


def _brave_search_impl(query: str, count: int, time_filter: Optional[str] = None, search_config: dict = None) -> List[dict]:
    """Core Brave API call; [] on failure."""
    enhanced_query = build_enhanced_query(query, time_filter)
    config = search_config or {}

    brave_api_key = config.get("brave_api_key") or _get_provider_key("brave")

    if not brave_api_key:
        logger.warning("Brave API key not found, returning empty results for fallback")
        return []

    headers = {"X-Subscription-Token": brave_api_key, "Accept": "application/json"}
    params = {
        "q": enhanced_query,
        "count": count,
        "safesearch": _safesearch_for("brave"),
    }
    if time_filter:
        time_map = {"day": "day", "week": "week", "month": "month", "year": "year"}
        if time_filter in time_map:
            params["freshness"] = time_map[time_filter]

    logger.info(f"Executing Brave search with query: {enhanced_query}")
    try:
        response = httpx.get(
            "https://api.search.brave.com/res/v1/web/search",
            headers=headers,
            params=params,
            timeout=REQUEST_TIMEOUT,
        )
        if response.status_code == 429:
            raise RateLimitError("Brave rate limit hit")
        response.raise_for_status()
    except httpx.RequestError as e:
        _note_failure(e)
        error_logger.error(f"NetworkError during Brave search: {e}")
        return []
    except RateLimitError as e:
        error_logger.error(str(e))
        _note_failure("rate limited")
        return []

    try:
        data = response.json()
    except json.JSONDecodeError as e:
        logger.error(f"Failed to parse Brave API response: {e}")
        return []

    results = []
    if "web" in data and "results" in data["web"]:
        for item in data["web"]["results"][:count]:
            url = item.get("url", "")
            if not url:
                continue
            results.append({
                "title": item.get("title", ""),
                "url": url,
                "snippet": item.get("description", "") or item.get("content", ""),
                "age": item.get("date", "") if item.get("date") else "",
            })

    logger.info(f"Brave search returned {len(results)} results")
    return results


def _is_duckduckgo_host(host: str) -> bool:
    """True only for duckduckgo.com and subdomains."""
    host = (host or "").lower()
    return host == "duckduckgo.com" or host.endswith(".duckduckgo.com")


def _resolve_ddg_redirect(raw: str) -> str:
    """DuckDuckGo /l/?uddg= redirect -> destination."""
    if not raw:
        return raw
    resolved = raw
    if resolved.startswith("//"):
        resolved = "https:" + resolved
    elif resolved.startswith("/"):
        resolved = urljoin("https://html.duckduckgo.com", resolved)
    try:
        parsed = urlparse(resolved)
        if _is_duckduckgo_host(parsed.hostname) and parsed.path.rstrip("/") == "/l":
            qs = parse_qs(parsed.query)
            if "uddg" in qs:
                return qs["uddg"][0]
    except Exception:
        pass
    return resolved


def duckduckgo_search(query: str, count: Optional[int] = None, time_filter: Optional[str] = None) -> List[dict]:
    """DuckDuckGo search via duckduckgo-search library; no key."""
    count = count if count is not None else _get_result_count()
    def _html_fallback() -> List[dict]:
        try:
            response = httpx.get(
                "https://html.duckduckgo.com/html/",
                params={"q": query, "kp": _safesearch_for("duckduckgo_html")},
                headers={"User-Agent": WEB_FETCH_USER_AGENT},
                # Last resort without ``ddgs``; short so blocked endpoint can't eat SLA.
                timeout=min(REQUEST_TIMEOUT, 5),
            )
            response.raise_for_status()
            soup = BeautifulSoup(response.text, "html.parser")
            parsed = []
            for result in soup.select(".result")[:count]:
                link = result.select_one(".result__a")
                if not link:
                    continue
                url = _resolve_ddg_redirect(link.get("href", ""))
                if not url:
                    continue
                snippet_el = result.select_one(".result__snippet")
                parsed.append({
                    "title": link.get_text(" ", strip=True),
                    "url": url,
                    "snippet": snippet_el.get_text(" ", strip=True) if snippet_el else "",
                })
            logger.info(f"DuckDuckGo HTML search returned {len(parsed)} results")
            _PROVIDER_FAILURE.set(None)
            return parsed
        except Exception as e:
            logger.warning(f"DuckDuckGo HTML search failed: {e}")
            _note_failure(e)
            return []

    try:
        from ddgs import DDGS
    except ImportError:
        logger.warning("duckduckgo-search package not installed; using HTML fallback")
        return _html_fallback()

    wait = ddgs_backoff_remaining()
    if wait > 0:
        raise RateLimitError(f"DuckDuckGo rate limited; skipped for {int(wait)} s more")

    timelimit = None
    if time_filter:
        time_map = {"day": "d", "week": "w", "month": "m", "year": "y"}
        timelimit = time_map.get(time_filter)

    try:
        ddgs = DDGS()
        raw = ddgs.text(
            query,
            max_results=count,
            timelimit=timelimit,
            safesearch=_safesearch_for("duckduckgo_lib"),
        )
        results = []
        for item in raw:
            url = item.get("href", "")
            if not url:
                continue
            results.append({
                "title": item.get("title", ""),
                "url": url,
                "snippet": item.get("body", ""),
            })
        logger.info(f"DuckDuckGo search returned {len(results)} results")
        _DDGS_BACKOFF["seconds"] = 0
        return results or _html_fallback()
    except Exception as e:
        if _is_ddgs_rate_limit(e):
            seconds = _start_ddgs_backoff()
            logger.warning("DuckDuckGo rate limited; backing off %d s", seconds)
            raise RateLimitError(f"DuckDuckGo rate limited; backing off {seconds} s") from e
        logger.warning(f"DuckDuckGo search failed: {e}")
        return _html_fallback()


_DDGS_BACKOFF = {"until": 0.0, "seconds": 0}


def _is_ddgs_rate_limit(exc: BaseException) -> bool:
    name = type(exc).__name__.lower()
    text = str(exc).lower()
    return "ratelimit" in name or "ratelimit" in text or "rate limit" in text or " 429" in f" {text}"


def _now() -> float:
    import time
    return time.monotonic()


def _start_ddgs_backoff() -> int:
    from src.constants import DDGS_BACKOFF_MAX_SECONDS, DDGS_BACKOFF_START_SECONDS
    previous = int(_DDGS_BACKOFF.get("seconds") or 0)
    seconds = min(DDGS_BACKOFF_MAX_SECONDS, previous * 2 if previous else DDGS_BACKOFF_START_SECONDS)
    _DDGS_BACKOFF["seconds"] = seconds
    _DDGS_BACKOFF["until"] = _now() + seconds
    return seconds


def ddgs_backoff_remaining() -> float:
    return max(0.0, float(_DDGS_BACKOFF.get("until") or 0.0) - _now())


def google_pse_search(query: str, count: Optional[int] = None, time_filter: Optional[str] = None) -> List[dict]:
    """Google PSE search. Needs google_pse_key + google_pse_cx (or env)."""
    count = count if count is not None else _get_result_count()
    api_key = _get_provider_key("google_pse")
    cx = _get_pse_cx()

    if not api_key or not cx:
        logger.warning("Google PSE: missing API key or CX ID")
        return []

    params = {
        "key": api_key,
        "cx": cx,
        "q": query,
        "num": min(count, 10),
    }
    safe = _safesearch_for("google_pse")
    if safe:
        params["safe"] = safe
    if time_filter:
        time_map = {"day": "d1", "week": "w1", "month": "m1", "year": "y1"}
        if time_filter in time_map:
            params["dateRestrict"] = time_map[time_filter]

    try:
        response = httpx.get(
            "https://www.googleapis.com/customsearch/v1",
            params=params,
            timeout=REQUEST_TIMEOUT,
        )
        if response.status_code == 429:
            raise RateLimitError("Google PSE rate limit hit")
        response.raise_for_status()
    except httpx.RequestError as e:
        _note_failure(e)
        error_logger.error(f"Google PSE search failed: {e}")
        return []
    except RateLimitError as e:
        error_logger.error(str(e))
        _note_failure("rate limited")
        return []

    try:
        data = response.json()
    except json.JSONDecodeError as e:
        error_logger.error(f"Google PSE returned invalid JSON: {e}")
        return []

    results = []
    for item in data.get("items", [])[:count]:
        url = item.get("link", "")
        if not url:
            continue
        results.append({
            "title": item.get("title", ""),
            "url": url,
            "snippet": item.get("snippet", ""),
        })

    logger.info(f"Google PSE returned {len(results)} results")
    return results


def tavily_search(query: str, count: Optional[int] = None, time_filter: Optional[str] = None) -> List[dict]:
    """Tavily API search; tavily_api_key or env TAVILY_API_KEY."""
    count = count if count is not None else _get_result_count()
    api_key = _get_provider_key("tavily")
    if not api_key:
        logger.warning("Tavily: no API key configured")
        return []

    payload = {
        "query": query,
        "max_results": count,
        "include_answer": False,
    }
    if time_filter:
        time_map = {"day": "day", "week": "week", "month": "month", "year": "year"}
        if time_filter in time_map:
            payload["days"] = {"day": 1, "week": 7, "month": 30, "year": 365}[time_filter]

    try:
        response = httpx.post(
            "https://api.tavily.com/search",
            json=payload,
            headers={"Authorization": f"Bearer {api_key}", "Content-Type": "application/json"},
            timeout=REQUEST_TIMEOUT,
        )
        if response.status_code == 429:
            raise RateLimitError("Tavily rate limit hit")
        response.raise_for_status()
    except httpx.RequestError as e:
        _note_failure(e)
        error_logger.error(f"Tavily search failed: {e}")
        return []
    except RateLimitError as e:
        error_logger.error(str(e))
        _note_failure("rate limited")
        return []

    try:
        data = response.json()
    except json.JSONDecodeError as e:
        error_logger.error(f"Tavily returned invalid JSON: {e}")
        return []

    results = []
    for item in data.get("results", [])[:count]:
        url = item.get("url", "")
        if not url:
            continue
        results.append({
            "title": item.get("title", ""),
            "url": url,
            "snippet": item.get("content", ""),
            "age": item.get("published_date", ""),
        })

    logger.info(f"Tavily returned {len(results)} results")
    return results


def serper_search(query: str, count: Optional[int] = None, time_filter: Optional[str] = None) -> List[dict]:
    """Serper.dev API search; serper_api_key or env SERPER_API_KEY."""
    count = count if count is not None else _get_result_count()
    api_key = _get_provider_key("serper")
    if not api_key:
        logger.warning("Serper: no API key configured")
        return []

    payload = {
        "q": query,
        "num": count,
    }
    safe = _safesearch_for("serper")
    if safe:
        payload["safe"] = safe
    if time_filter:
        time_map = {"day": "qdr:d", "week": "qdr:w", "month": "qdr:m", "year": "qdr:y"}
        if time_filter in time_map:
            payload["tbs"] = time_map[time_filter]

    try:
        response = httpx.post(
            "https://google.serper.dev/search",
            json=payload,
            headers={"X-API-KEY": api_key, "Content-Type": "application/json"},
            timeout=REQUEST_TIMEOUT,
        )
        if response.status_code == 429:
            raise RateLimitError("Serper rate limit hit")
        response.raise_for_status()
    except httpx.RequestError as e:
        _note_failure(e)
        error_logger.error(f"Serper search failed: {e}")
        return []
    except RateLimitError as e:
        error_logger.error(str(e))
        _note_failure("rate limited")
        return []

    try:
        data = response.json()
    except json.JSONDecodeError as e:
        error_logger.error(f"Serper returned invalid JSON: {e}")
        return []

    results = []
    for item in data.get("organic", [])[:count]:
        url = item.get("link", "")
        if not url:
            continue
        results.append({
            "title": item.get("title", ""),
            "url": url,
            "snippet": item.get("snippet", ""),
            "age": item.get("date", ""),
        })

    logger.info(f"Serper returned {len(results)} results")
    return results


def _you_com_results(data, count: int) -> List[dict]:
    """``results.web``, else ``results.news``, as our result rows."""
    block = data.get("results") if isinstance(data, dict) else None
    block = block if isinstance(block, dict) else {}
    items = next((rows for rows in (block.get("web"), block.get("news")) if isinstance(rows, list) and rows), [])
    results = []
    for item in items:
        url = item.get("url") if isinstance(item, dict) else None
        if not isinstance(url, str) or not url.strip():
            continue
        snippets = item.get("snippets")
        snippets = snippets if isinstance(snippets, list) else []
        snippet = " ".join(s.strip() for s in snippets[:2] if isinstance(s, str) and s.strip())
        results.append({
            "title": str(item.get("title") or ""),
            "url": url.strip(),
            "snippet": snippet or str(item.get("description") or ""),
            "age": str(item.get("page_age") or ""),
        })
    return results[:count]


def _you_com_refusal(status: int, keyed: bool) -> str:
    if status in (402, 429) and not keyed:
        return f"HTTP {status}: free daily limit reached; add a You.com API key for more"
    if status == 429:
        return "rate limited"
    if status == 402:
        return "HTTP 402: the You.com account is out of credits"
    if status in (401, 403):
        return f"HTTP {status}: " + ("the You.com API key was refused" if keyed else "free search refused")
    return f"HTTP {status}"


def you_com_search(query: str, count: Optional[int] = None, time_filter: Optional[str] = None) -> List[dict]:
    """You.com search: free endpoint, or the Search API with ydc_api_key / env YDC_API_KEY."""
    api_key = _get_provider_key("you_com")
    count = count if count is not None else _get_result_count()
    count = max(1, min(count, YOU_COM_KEYED_MAX_RESULTS if api_key else YOU_COM_FREE_MAX_RESULTS))
    payload = {"query": query, "count": count, "safesearch": _safesearch_for("you_com")}
    if time_filter in ("day", "week", "month", "year"):
        payload["freshness"] = time_filter
    headers = {
        "Accept": "application/json",
        "Content-Type": "application/json",
        "User-Agent": f"Outis/{APP_VERSION}",
    }
    if api_key:
        headers["X-API-Key"] = api_key

    try:
        response = httpx.post(
            YOU_COM_KEYED_SEARCH_URL if api_key else YOU_COM_FREE_SEARCH_URL,
            json=payload,
            headers=headers,
            timeout=REQUEST_TIMEOUT,
        )
    except httpx.RequestError as e:
        _note_failure(e)
        error_logger.error(f"You.com search failed: {e}")
        return []
    if not response.is_success:
        reason = _you_com_refusal(response.status_code, bool(api_key))
        _note_failure(reason)
        error_logger.error(f"You.com search failed: {reason}")
        return []

    try:
        data = response.json()
    except ValueError as e:
        _note_failure("invalid JSON in the answer")
        error_logger.error(f"You.com returned invalid JSON: {e}")
        return []

    results = _you_com_results(data, count)
    logger.info(f"You.com returned {len(results)} results")
    return results
