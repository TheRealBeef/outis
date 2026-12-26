"""Outbound URL helpers (SSRF hardening). Policies live in ``src.trust.net_class``."""

import ipaddress
import socket
from typing import Callable, List, Optional, Tuple
from urllib.parse import urlparse

from src.trust.net_class import (address_problem, configured_endpoint_ok, default_resolve, internet_url_ok,
                                 norm_host)

# No userinfo in model / user URLs (leaks creds).
CREDENTIALED_URL_ERROR = "URLs with embedded credentials are refused"


def has_embedded_credentials(url) -> bool:
    try:
        return "@" in (urlparse(str(url or "").strip()).netloc or "")
    except Exception:
        return False


def local_workspace_path(url) -> str | None:
    """/workspace path web_fetch reads locally, else None."""
    text = str(url or "").strip()
    if text.lower().startswith("file:///workspace/"):
        text = text[7:]
    return text if text.startswith("/workspace/") else None


def normalize_fetch_url(url) -> str | None:
    """URL fetcher requests for model value; None if not http(s)."""
    text = str(url or "").strip()
    if not text or any(c.isspace() for c in text):
        return None
    low = text.lower()
    if "://" in low:
        return text if low.startswith(("http://", "https://")) else None
    return "https://" + text


def redact_userinfo(url) -> str:
    """``url`` with userinfo masked (log-safe)."""
    text = str(url or "")
    try:
        parsed = urlparse(text.strip())
    except Exception:
        return text
    if "@" not in (parsed.netloc or ""):
        return text
    return parsed._replace(netloc="***@" + parsed.netloc.rsplit("@", 1)[1]).geturl()


def _default_resolver(host: str) -> List[str]:
    return default_resolve(host)


def check_outbound_url(
    url: str,
    *,
    block_private: bool = False,
    resolver: Optional[Callable[[str], List[str]]] = None,
    refuse_credentials: bool = False,
) -> Tuple[bool, str]:
    """Picks one of the two net_class policies. ``block_private`` = internet only (``internet_url_ok``, credentials
    always refused), else ``configured_endpoint_ok``. Returns ``(ok, reason)``."""
    resolve = resolver or _default_resolver
    if block_private:
        return internet_url_ok(url, resolve=resolve)
    return configured_endpoint_ok(url, resolve=resolve, refuse_credentials=refuse_credentials)


def result_url_ok(url: str, *, endpoint_url: str, block_private: bool = False,
                  resolver: Optional[Callable[[str], List[str]]] = None) -> Tuple[bool, str]:
    """URL named in an endpoint's reply (generated image): internet only, unless on the endpoint's own host, which
    gets the endpoint's policy."""
    try:
        same = bool(endpoint_url) and norm_host(urlparse(url).hostname) == norm_host(urlparse(endpoint_url).hostname)
    except Exception:
        same = False
    if same:
        return check_outbound_url(url, block_private=block_private, resolver=resolver)
    ok, reason = internet_url_ok(url, resolve=resolver or _default_resolver)
    if not ok:
        reason += " (a reply URL must be public internet or on the endpoint's own host)"
    return ok, reason


class OutboundAddressBlocked(PermissionError):
    """Non-HTTP host resolves into disallowed range."""


def connect_outbound_tcp(
    host: str,
    port: int,
    *,
    timeout=socket._GLOBAL_DEFAULT_TIMEOUT,
    block_private: bool = False,
    source_address=None,
    resolver: Optional[Callable[..., list]] = None,
) -> socket.socket:
    """TCP connect to *host* under address policy; resolves once (anti-rebinding)."""
    resolve = resolver or socket.getaddrinfo
    infos = resolve(host, port, 0, socket.SOCK_STREAM)
    for _family, _type, _proto, _canon, sockaddr in infos:
        ip = ipaddress.ip_address(str(sockaddr[0]).split("%")[0])
        reason = address_problem(ip, internet_only=block_private)
        if reason:
            raise OutboundAddressBlocked(reason)
    last_error: Optional[OSError] = None
    for family, socktype, proto, _canon, sockaddr in infos:
        sock = socket.socket(family, socktype, proto)
        try:
            if timeout is not socket._GLOBAL_DEFAULT_TIMEOUT:
                sock.settimeout(timeout)
            if source_address:
                sock.bind(source_address)
            sock.connect(sockaddr)
            return sock
        except OSError as exc:
            last_error = exc
            sock.close()
    if last_error is not None:
        raise last_error
    raise socket.gaierror(socket.EAI_NONAME, f"{host} did not resolve to an address")
