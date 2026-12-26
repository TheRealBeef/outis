"""web_fetch / api_call with Vault ``secrets``.

Values bound per call; redirects same host only, never https->http.
"""
from __future__ import annotations

import html
import json
import re
from typing import Any, Dict, Optional, Tuple
from urllib.parse import urljoin, urlsplit

MAX_REDIRECTS = 5
_REDIRECTS = frozenset({301, 302, 303, 307, 308})
_TAGS_RE = re.compile(r"(?is)<(script|style|noscript)\b.*?</\1>|<[^>]+>")


def integration_base_url(name: Any) -> Tuple[str, Optional[str]]:
    """(base URL, refusal) of api_call's integration."""
    from src.integrations.store import load_integrations
    name = str(name or "").strip()
    intg = next((i for i in load_integrations() if i.get("id") == name
                 or str(i.get("name") or "").lower() == name.lower()), None)
    if not intg or not name:
        return "", f"api_call: no integration matching '{name}'."
    return str(intg.get("base_url") or ""), None


def _host_port(url: str) -> Tuple[str, Optional[str], str]:
    parts = urlsplit(url)
    return (parts.hostname or "").lower().rstrip("."), (str(parts.port) if parts.port else None), parts.scheme.lower()


def api_call_headers(integration: Dict[str, Any]) -> Tuple[Optional[Dict[str, str]], Optional[str]]:
    """(headers, refusal) for api_call ``secrets``; host must be in every entry's list."""
    from src.trust.keyvault.store import active_http
    binding = active_http()
    if binding is None:
        return None, "api_call: secrets were not bound to this call (it was not checked by Keys); not sent."
    try:
        host, port, scheme = _host_port(str(integration.get("base_url") or ""))
    except ValueError:
        host, port, scheme = "", None, ""
    if not host or scheme not in ("http", "https") or not binding.allows(host, port):
        return None, (f"api_call: integration host {host or '?'} is outside Keys entry hosts; "
                      "the secrets were not sent.")
    if scheme == "http" and not binding.allows_plain_http(host, port):
        return None, (f"api_call: integration {host} is plain http; Keys entry is sent there only when "
                      "its hosts name host:port exactly. The secrets were not sent.")
    # Refuse header clash
    from src.integrations.store import integration_auth_header
    own = (integration_auth_header(integration) or "").lower()
    clash = [h for h in binding.headers if own and h.lower() == own]
    if clash:
        return None, (f"api_call: the integration already sets {clash[0]} with its own key; Keys entry "
                      "was not sent (use web_fetch, or an integration without auth).")
    return dict(binding.headers), None


async def _send(url: str, headers: Dict[str, str], pinned_ips, max_bytes: int):
    """(status, headers, body, cut) of one GET, no redirects."""
    import httpx
    from core.pinned_http import PinnedAsyncTransport
    async with httpx.AsyncClient(timeout=30.0, transport=PinnedAsyncTransport(pinned_ips),
                                 follow_redirects=False) as client:
        async with client.stream("GET", url, headers=headers) as resp:
            body = bytearray()
            cut = False
            async for chunk in resp.aiter_bytes():
                body.extend(chunk)
                if len(body) > max_bytes:
                    del body[max_bytes:]
                    cut = True
                    break
            return resp.status_code, dict(resp.headers), bytes(body), cut


def _check(url: str) -> Tuple[Any, Optional[str]]:
    from src.integrations.store import _validated_ips
    from src.trust.net_class import configured_endpoint_ok
    from src.trust.url_safety import _default_resolver
    seen = []

    def _resolver(host):
        ips = _default_resolver(host)
        seen[:] = ips
        return ips
    ok, reason = configured_endpoint_ok(url, resolve=_resolver, refuse_credentials=True)
    if not ok:
        return None, f"URL rejected: {reason}"
    pinned = _validated_ips(seen)
    if not pinned:
        return None, "URL rejected: host did not resolve to a usable address"
    return pinned, None


def _text(body: bytes, ctype: str) -> str:
    text = body.decode("utf-8", "replace")
    if "json" in ctype:
        try:
            return json.dumps(json.loads(text), indent=2, ensure_ascii=False)
        except ValueError:
            return text
    if "html" in ctype:
        return re.sub(r"\n\s*\n+", "\n\n", html.unescape(_TAGS_RE.sub(" ", text))).strip()
    if ctype and not ctype.startswith("text/") and "xml" not in ctype:
        return f"[{len(body)} bytes of {ctype.split(';')[0]} not shown]"
    return text


async def web_fetch(payload: Dict[str, Any]) -> Dict[str, Any]:
    """web_fetch with ``secrets``: one authenticated GET."""
    from src.constants import WEB_FETCH_HARD_MAX_BYTES, WEB_FETCH_SOFT_MAX_BYTES
    from src.tools.budget import current as _budget
    from src.trust.keyvault.store import active_http
    binding = active_http()
    if binding is None:
        return {"error": "web_fetch: secrets were not bound to this call (it was not checked by Keys); "
                         "nothing was fetched.", "exit_code": 1, "nothing_read": True}
    url = str(payload.get("url") or "").strip()
    if url and "://" not in url:
        url = "https://" + url
    max_bytes = WEB_FETCH_HARD_MAX_BYTES if payload.get("full") is True else WEB_FETCH_SOFT_MAX_BYTES
    names = ", ".join(sorted(set(binding.labels.values())))
    first = url
    for _hop in range(MAX_REDIRECTS + 1):
        try:
            host, port, scheme = _host_port(url)
        except ValueError:
            host, port, scheme = "", None, ""
        # Hop 0 refusal read nothing
        refused = {"nothing_read": True} if _hop == 0 else {}
        if scheme not in ("http", "https") or not host:
            return {"error": f"web_fetch: {url[:120]} is not an http(s) URL.", "exit_code": 1, **refused}
        if not binding.allows(host, port):
            where = "redirected to" if url != first else "goes to"
            return {"error": (f"web_fetch: the request {where} {host}{':' + port if port else ''}, outside the "
                              f"hosts of Keys entry {names}; not sent there."), "exit_code": 1, **refused}
        if scheme == "http" and not binding.allows_plain_http(host, port):
            return {"error": (f"web_fetch: Keys entry {names} is not sent over plain http to "
                              f"{host}{':' + port if port else ''}; use https."), "exit_code": 1, **refused}
        pinned, why = _check(url)
        if why:
            return {"error": f"web_fetch: {why}", "exit_code": 1, **refused}
        try:
            status, headers, body, cut = await _send(url, binding.headers, pinned, max_bytes)
        except Exception as exc:
            return {"error": f"web_fetch: {url}: {type(exc).__name__}", "exit_code": 1}
        lower = {k.lower(): v for k, v in headers.items()}
        if status in _REDIRECTS and lower.get("location"):
            nxt = urljoin(url, lower["location"])
            if scheme == "https" and nxt.lower().startswith("http://"):
                return {"error": "web_fetch: redirected from https to http; not followed with Keys entry.",
                        "exit_code": 1}
            try:
                nhost, nport, _ns = _host_port(nxt)
            except ValueError:
                nhost, nport = "", None
            if (nhost, nport) != (host, port):
                return {"error": (f"web_fetch: redirected to {nhost or '?'}{':' + nport if nport else ''}, "
                                  f"another host than {host}; not followed with Keys entry {names}."),
                        "exit_code": 1}
            url = nxt
            continue
        break
    else:
        return {"error": f"web_fetch: more than {MAX_REDIRECTS} redirects.", "exit_code": 1}
    text = _text(body, lower.get("content-type", "").lower())
    query = str(payload.get("query") or "").strip()
    # Page inside untrusted block
    from src.trust.prompt_security import HEADER_RESEARCH, guarded_block, neutralize_text
    head = f"Source: {first} (HTTP {status}; sent with Keys entry {names})\n"
    if cut:
        head += f"[partial content: download stopped at {max_bytes:,} bytes]\n"
    inner = f"Final URL: {neutralize_text(url, untrusted=True)[:500]}\n\n" if url != first else ""
    body = neutralize_text(text, untrusted=True)
    room = max(0, _budget().result_chars - len(head) - len(inner) - 400)
    if len(body) > room:
        body = body[:room] + "\n\n[...truncated]"
    output = head + "\n" + guarded_block(inner + body, header=HEADER_RESEARCH)
    result = {"output": output, "exit_code": 0 if status < 400 else 1, "status": status,
              "untrusted_content": True}
    if query:
        result["note"] = "query is not applied to an authenticated fetch."
    return result
