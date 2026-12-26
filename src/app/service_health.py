"""Service probes (``GET /api/diagnostics/services``): search, page reader, notifications, mail, providers, vectors.

Probe -> {"name", "status": "ok"|"degraded"|"down"|"disabled", "detail", "meta"}; safe to poll.
"""
from __future__ import annotations

import asyncio
import logging
import concurrent.futures
import socket
import ssl
from datetime import datetime, timezone
from typing import Any, Callable, Dict, List, Optional
from urllib.parse import urlparse

logger = logging.getLogger(__name__)


_SEVERITY = {"ok": 0, "degraded": 1, "down": 2}

OK = "ok"
DEGRADED = "degraded"
DOWN = "down"
DISABLED = "disabled"

_PROBE_TIMEOUT = 4
_PROBE_CONCURRENCY = 8
_FANOUT_BUDGET = 8
_SUBSYSTEM_DEADLINE = 10
_AGGREGATE_DEADLINE = 14

_ERROR_DETAIL = {
    "timeout": "probe timed out",
    "connection_refused": "connection refused",
    "dns_error": "host could not be resolved",
    "tls_error": "TLS handshake failed",
    "network_error": "network error",
    "http_error": "server returned an error response",
    "auth_or_protocol_error": "authentication or protocol error",
    "no_models": "endpoint returned no models",
    "no_host": "no host configured",
    "error": "probe failed",
}


def _svc(name: str, status: str, detail: str, **meta: Any) -> Dict[str, Any]:
    return {"name": name, "status": status, "detail": detail, "meta": dict(meta)}


def _safe_url(url: Optional[str]) -> str:
    """Strip userinfo, query, fragment; "<redacted>" when no host."""
    if not url:
        return ""
    raw = url.strip()
    try:
        p = urlparse(raw if "://" in raw else "//" + raw)
        host = p.hostname or ""
        if not host:
            return "<redacted>"
        netloc = f"{host}:{p.port}" if p.port else host
        path = (p.path or "").rstrip("/")
        scheme = f"{p.scheme}://" if p.scheme else ""
        return f"{scheme}{netloc}{path}"
    except Exception:
        return "<redacted>"


def _classify_error(exc: BaseException) -> str:
    """Exception -> secret-free category; never ``str(exc)`` (may embed creds)."""
    if isinstance(exc, (asyncio.TimeoutError, concurrent.futures.TimeoutError,
                        TimeoutError, socket.timeout)):
        return "timeout"
    name = type(exc).__name__
    mod = (type(exc).__module__ or "")
    if isinstance(exc, ssl.SSLError) or "SSL" in name or "Certificate" in name:
        return "tls_error"
    if isinstance(exc, socket.gaierror) or name in ("gaierror", "herror"):
        return "dns_error"
    if isinstance(exc, ConnectionRefusedError) or "ConnectionRefused" in name \
            or name in ("ConnectError",):
        return "connection_refused"
    if "Timeout" in name:
        return "timeout"
    if mod.startswith("imaplib") or name in ("error", "abort", "readonly"):
        return "auth_or_protocol_error"
    if name == "HTTPStatusError":
        return "http_error"
    if name in ("ConnectTimeout", "ReadTimeout", "ReadError", "WriteError",
                "PoolTimeout", "RemoteProtocolError", "NetworkError",
                "ProxyError", "ProtocolError"):
        return "network_error"
    if isinstance(exc, OSError):
        return "network_error"
    return "error"


def _detail_for(category: str) -> str:
    return _ERROR_DETAIL.get(category, _ERROR_DETAIL["error"])


def _http_get(url: str, timeout: float = _PROBE_TIMEOUT):
    """Single HTTP entry point (monkeypatched in tests)."""
    import httpx
    return httpx.get(url, timeout=timeout)


def _bounded_map(items: List[Any], worker: Callable[[int, Any], Dict[str, Any]],
                 *, budget: float = _FANOUT_BUDGET,
                 concurrency: int = _PROBE_CONCURRENCY) -> List[Optional[Dict[str, Any]]]:
    """Run ``worker(index, item)`` on bounded pool, in order.
    Unfinished within ``budget`` stay ``None``; ``wait=False``: stragglers never block.
    """
    n = len(items)
    out: List[Optional[Dict[str, Any]]] = [None] * n
    if n == 0:
        return out
    ex = concurrent.futures.ThreadPoolExecutor(max_workers=max(1, min(concurrency, n)))
    futures = {ex.submit(worker, i, items[i]): i for i in range(n)}
    try:
        for fut in concurrent.futures.as_completed(futures, timeout=budget):
            i = futures[fut]
            try:
                out[i] = fut.result()
            except Exception as e:
                out[i] = {"ok": False, "error": _classify_error(e)}
    except concurrent.futures.TimeoutError:
        pass
    finally:
        ex.shutdown(wait=False, cancel_futures=True)
    return out


def chromadb_health(memory_vector: Any) -> Dict[str, Any]:
    """Memory vector store via ``.healthy``."""
    from src.models.vector_switches import memory_vectors_enabled
    if not memory_vectors_enabled():
        return _svc("chromadb", DISABLED,
                    "Vector memory is turned off (memories use keyword matching).",
                    memory=None, off=True)
    if memory_vector is None:
        return _svc("chromadb", DISABLED, "Vector memory is not initialized.", memory=None)
    # Probe never connects lazy store.
    if getattr(memory_vector, "initialized", True) is False:
        return _svc("chromadb", DISABLED,
                    "Vector memory connects on first use (not started yet).",
                    memory=None, pending=True)
    if getattr(memory_vector, "healthy", False):
        return _svc("chromadb", OK, "Vector memory healthy.", memory=True)
    return _svc("chromadb", DOWN, "Vector memory is unavailable.", memory=False)


def _searxng_instance(settings: Dict[str, Any]) -> str:
    """Same precedence as search."""
    from src.search.providers import search_instance_for
    return search_instance_for(settings)


def searxng_health(settings: Dict[str, Any],
                   *, http_get: Callable = _http_get) -> Dict[str, Any]:
    """SearXNG reachability, no query run."""
    provider = (settings.get("search_provider") or "searxng")
    if provider in ("auto", "mcp"):
        from src.search.providers import resolve_provider
        provider = resolve_provider(provider)
    if provider != "searxng":
        return _svc("searxng", DISABLED,
                    f"Search provider is '{provider}', not SearXNG.",
                    provider=provider)
    instance = _searxng_instance(settings)
    if not instance:
        return _svc("searxng", DISABLED, "No SearXNG instance configured.")
    safe_instance = _safe_url(instance)
    last_category = "error"
    for path, accept in (("/healthz", lambda c: 200 <= c < 300),
                         ("/", lambda c: 0 < c < 500)):
        try:
            r = http_get(instance + path, timeout=_PROBE_TIMEOUT)
            code = getattr(r, "status_code", 0)
            if accept(code):
                return _svc("searxng", OK, f"Reachable (HTTP {code}).",
                            instance=safe_instance, probed=path, http_status=code)
            last_category = "http_error"
        except Exception as e:  # refused, DNS, timeout
            last_category = _classify_error(e)
    return _svc("searxng", DOWN, f"Unreachable ({_detail_for(last_category)}).",
                instance=safe_instance, error=last_category)


def webexplorer_health(settings: Dict[str, Any], *, probe: Optional[Callable] = None) -> Dict[str, Any]:
    """Page-reader container: disabled on built-in fetcher, else /health."""
    from src.search import webexplorer_client as wx
    if wx.backend(settings) != "webexplorer":
        return _svc("webexplorer", DISABLED, "Pages are read by the built-in fetcher.")
    result = (probe or wx.health_sync)(force=True)
    if result.get("ok"):
        info = result.get("info") or {}
        if info.get("render") is not True:
            js = " JavaScript rendering: not available in this WebExplorer image (or WEBEXPLORER_RENDER=0)."
        elif not wx.render_allowed(settings):
            js = " JavaScript rendering: off (setting below)."
        else:
            js = " JavaScript rendering: on."
        return _svc("webexplorer", OK, "Reachable; web_fetch (pages, PDFs, digests) and Research read pages through it."
                    + js,
                    **{k: v for k, v in (result.get("info") or {}).items()})
    return _svc("webexplorer", DOWN, f"Web reading unavailable: {result.get('reason') or 'not reachable'}.",
                configured=bool(result.get("configured")))


def secrets_health() -> Dict[str, Any]:
    """Does the key file read the stored passwords and API keys?"""
    from core.secret_storage import key_report
    report = key_report()
    status = OK if report["ok"] else DOWN if report["unreadable"] == report["total"] else DEGRADED
    return _svc("secrets", status, report["detail"], total=report["total"], unreadable=report["unreadable"],
                where=report["where"])


def email_health(accounts: Optional[List[Dict[str, Any]]],
                 *, connect: Optional[Callable] = None) -> Dict[str, Any]:
    """IMAP connect+logout per account, concurrent. ``None``: the list could not be read."""
    if accounts is None:
        return _svc("email", DOWN, "The list of email accounts could not be read.", error="not_read")
    if not accounts:
        return _svc("email", DISABLED, "No email accounts configured.")
    if connect is None:
        from src.mail.route_helpers import _imap_connect
        connect = lambda aid: _imap_connect(aid, timeout=_PROBE_TIMEOUT)  # noqa: E731

    def _label(acc: Dict[str, Any]) -> str:
        return acc.get("account_name") or acc.get("account_id") or "account"

    def _check(_i: int, acc: Dict[str, Any]) -> Dict[str, Any]:
        name = _label(acc)
        if not (acc.get("imap_host") or ""):
            return {"name": name, "ok": False, "error": "no_host"}
        try:
            conn = connect(acc.get("account_id"))
            try:
                conn.logout()
            except Exception:
                pass
            return {"name": name, "ok": True, "error": None}
        except Exception as e:
            return {"name": name, "ok": False, "error": _classify_error(e)}

    raw = _bounded_map(accounts, _check, budget=_FANOUT_BUDGET,
                       concurrency=_PROBE_CONCURRENCY)
    per_account = [r if r is not None
                   else {"name": _label(accounts[i]), "ok": False, "error": "timeout"}
                   for i, r in enumerate(raw)]
    return _rollup_items("email", "mailbox(es)", per_account)


def providers_health(endpoints: Optional[List[Dict[str, Any]]],
                     *, probe: Optional[Callable] = None) -> Dict[str, Any]:
    """Probe enabled endpoints' model lists, concurrent; never exposes api_key. ``None``: list not read."""
    if endpoints is None:
        return _svc("providers", DOWN, "The list of model endpoints could not be read.", error="not_read")
    if not endpoints:
        return _svc("providers", DISABLED, "No model endpoints configured.")
    if probe is None:
        from src.models.routes.models import _probe_endpoint as probe

    def _label(ep: Dict[str, Any]) -> str:
        return ep.get("name") or _safe_url(ep.get("base_url")) or "endpoint"

    def _check(_i: int, ep: Dict[str, Any]) -> Dict[str, Any]:
        name = _label(ep)
        try:
            models = probe(ep.get("base_url"), ep.get("api_key"),
                           timeout=_PROBE_TIMEOUT) or []
        except Exception as e:
            return {"name": name, "ok": False, "model_count": 0,
                    "error": _classify_error(e)}
        count = len(models)
        return {"name": name, "ok": bool(count), "model_count": count,
                "error": None if count else "no_models"}

    raw = _bounded_map(endpoints, _check, budget=_FANOUT_BUDGET,
                       concurrency=_PROBE_CONCURRENCY)
    per_endpoint = [r if r is not None
                    else {"name": _label(endpoints[i]), "ok": False,
                          "model_count": 0, "error": "timeout"}
                    for i, r in enumerate(raw)]
    return _rollup_items("providers", "endpoint(s)", per_endpoint, key="endpoints")


def _rollup_items(name: str, noun: str, items: List[Dict[str, Any]],
                  key: str = "accounts") -> Dict[str, Any]:
    """ok / degraded / down rollup of per-item results."""
    total = len(items)
    ok_count = sum(1 for it in items if it.get("ok"))
    if ok_count == total:
        status, detail = OK, f"{ok_count}/{total} {noun} reachable."
    elif ok_count == 0:
        status, detail = DOWN, f"No {noun} reachable."
    else:
        status, detail = DEGRADED, f"{ok_count}/{total} {noun} reachable."
    return _svc(name, status, detail, **{key: items})


def _rollup(services: List[Dict[str, Any]]) -> str:
    worst = OK
    for s in services:
        sev = _SEVERITY.get(s.get("status"))
        if sev is not None and sev > _SEVERITY[worst]:
            worst = s["status"]
    return worst


def _gather_inputs() -> Dict[str, Any]:
    """Live config / accounts / endpoints; each lookup fails soft (a list that could not be read is ``None``)."""
    settings: Dict[str, Any] = {}
    accounts: Optional[List[Dict[str, Any]]] = None
    endpoints: Optional[List[Dict[str, Any]]] = None
    try:
        from src.settings.store import load_settings
        settings = load_settings() or {}
    except Exception as e:
        logger.debug(f"service_health: settings load failed: {e}")
    try:
        from core.database import SessionLocal, EmailAccount
        with SessionLocal() as db:
            rows = db.query(EmailAccount).filter(EmailAccount.enabled == True).all()  # noqa: E712
            accounts = [{"account_id": r.id, "account_name": r.name, "imap_host": r.imap_host} for r in rows]
    except Exception as e:
        logger.warning(f"service_health: email accounts load failed: {e}")
    try:
        from core.database import SessionLocal, ModelEndpoint
        with SessionLocal() as db:
            rows = db.query(ModelEndpoint).filter(
                ModelEndpoint.is_enabled == True).all()  # noqa: E712
            endpoints = [{"name": r.name, "base_url": r.base_url,
                          "api_key": r.api_key} for r in rows]
    except Exception as e:
        logger.warning(f"service_health: endpoint load failed: {e}")
    return {"settings": settings,
            "accounts": accounts, "endpoints": endpoints}


async def _run_subsystem(name: str, fn: Callable, *args: Any) -> Dict[str, Any]:
    """Sync probe in thread under ``_SUBSYSTEM_DEADLINE``; overrun / raise -> controlled down."""
    try:
        return await asyncio.wait_for(asyncio.to_thread(fn, *args),
                                      timeout=_SUBSYSTEM_DEADLINE)
    except asyncio.TimeoutError:
        return _svc(name, DOWN, _detail_for("timeout"), error="timeout")
    except Exception as e:
        category = _classify_error(e)
        return _svc(name, DOWN, _detail_for(category), error=category)


async def collect_service_health(memory_vector: Any = None) -> Dict[str, Any]:
    """All probes -> {overall, services, timestamp}."""
    inputs = _gather_inputs()
    settings = inputs["settings"]

    chroma = chromadb_health(memory_vector)

    names = ["searxng", "webexplorer", "email", "providers", "secrets"]
    coros = [
        _run_subsystem("searxng", searxng_health, settings),
        _run_subsystem("webexplorer", webexplorer_health, settings),
        _run_subsystem("email", email_health, inputs["accounts"]),
        _run_subsystem("providers", providers_health, inputs["endpoints"]),
        _run_subsystem("secrets", secrets_health),
    ]
    try:
        results = await asyncio.wait_for(asyncio.gather(*coros),
                                         timeout=_AGGREGATE_DEADLINE)
    except asyncio.TimeoutError:
        results = [_svc(n, DOWN, _detail_for("timeout"), error="timeout")
                   for n in names]

    services = [chroma, *results]
    return {
        "overall": _rollup(services),
        "services": services,
        "timestamp": datetime.now(timezone.utc).isoformat(),
    }
