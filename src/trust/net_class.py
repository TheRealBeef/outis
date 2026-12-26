"""One host classifier for SSRF blocks and "is this a local model server".

Internal by name: loopback names, cloud metadata, Docker host alias, single-label names,
LAN / tailnet suffixes. Internal by address: anything not globally routable (private,
loopback, link-local, CGNAT / Tailscale, reserved, multicast, unspecified); IPv4-mapped
IPv6 and NAT64 well-known prefix (``64:ff9b::/96``) judged by the embedded IPv4.

Two outbound URL policies, the only ones:
- ``internet_url_ok``: public internet only. Agent- or content-picked URLs (search,
  web_fetch, gallery result images, skills import, webhooks).
- ``configured_endpoint_ok``: user-configured endpoints (model hosts, notify webhooks,
  integrations, key vault): loopback and LAN allowed; link-local, cloud metadata,
  multicast, reserved, unspecified refused.
"""
from __future__ import annotations

import ipaddress
import socket
from typing import Callable, Iterable, List, Optional, Tuple, Union
from urllib.parse import urlparse

from src.constants import METADATA_ADDRESSES, METADATA_HOSTNAMES

IPAddress = Union[ipaddress.IPv4Address, ipaddress.IPv6Address]

INTERNAL_HOSTNAMES = frozenset({"localhost", "host.docker.internal"}) | METADATA_HOSTNAMES
INTERNAL_SUFFIXES = (".localhost", ".local", ".internal", ".lan", ".intranet", ".home",
                     ".home.arpa", ".ts.net")
_BLOCKED_NETWORKS = tuple(ipaddress.ip_network(n) for n in (
    "0.0.0.0/8", "10.0.0.0/8", "100.64.0.0/10", "127.0.0.0/8", "169.254.0.0/16", "172.16.0.0/12",
    "192.168.0.0/16", "::/128", "::1/128", "fc00::/7", "fe80::/10",
))


def norm_host(host: Optional[str]) -> str:
    """Lower-case host, no trailing dot, no IPv6 brackets or zone id."""
    h = str(host or "").strip().lower().rstrip(".")
    if h.startswith("[") and h.endswith("]"):
        h = h[1:-1]
    return h.split("%", 1)[0]


def ip_literal(host: Optional[str]) -> Optional[IPAddress]:
    try:
        return ipaddress.ip_address(norm_host(host))
    except ValueError:
        return None


_NAT64_WELL_KNOWN = ipaddress.ip_network("64:ff9b::/96")
_METADATA_IPS = frozenset(ipaddress.ip_address(a) for a in METADATA_ADDRESSES)


def nat64_embedded_ipv4(addr) -> Optional[ipaddress.IPv4Address]:
    """IPv4 inside the NAT64 well-known prefix ``64:ff9b::/96``, else None."""
    if isinstance(addr, ipaddress.IPv6Address) and addr in _NAT64_WELL_KNOWN:
        return ipaddress.IPv4Address(int(addr) & 0xFFFFFFFF)
    return None


def _unwrap(addr: IPAddress) -> IPAddress:
    if isinstance(addr, ipaddress.IPv6Address) and addr.ipv4_mapped is not None:
        return addr.ipv4_mapped
    return nat64_embedded_ipv4(addr) or addr


def is_blocked_ip(addr: IPAddress) -> bool:
    """Not a public internet address (SSRF block). NAT64 judged by its IPv4 target."""
    addr = _unwrap(addr)
    return (not addr.is_global or addr.is_private or addr.is_loopback or addr.is_link_local
            or addr.is_reserved or addr.is_multicast or addr.is_unspecified
            or any(addr in net for net in _BLOCKED_NETWORKS))


def is_internal_hostname(host: Optional[str]) -> bool:
    """Name that only means something inside a LAN / host / tailnet. IP literals: False."""
    h = norm_host(host)
    if not h or ip_literal(h) is not None:
        return False
    return h in INTERNAL_HOSTNAMES or h.endswith(INTERNAL_SUFFIXES) or "." not in h


LOOPBACK_NAMES = frozenset({"localhost", "host.docker.internal"})


def host_is_local(host: Optional[str], *, lan_names: bool = True) -> bool:
    """Local / LAN / tailnet host (no DNS). Empty host: False.

    IP literal: any non-global address (private, loopback, link-local, CGNAT / Tailscale).
    Name: ``lan_names`` = every internal name (single-label, .local, .lan, .ts.net ...);
    False = loopback names only (model-server slot probing and endpoint category, where a bare
    name may be a remote proxy)."""
    h = norm_host(host)
    if not h:
        return False
    ip = ip_literal(h)
    if ip is not None:
        return is_blocked_ip(ip)
    return is_internal_hostname(h) if lan_names else (h in LOOPBACK_NAMES or h.endswith(".localhost"))


def ssrf_blocked(host: Optional[str], resolve: Optional[Callable[[str], Iterable[IPAddress]]] = None) -> bool:
    """SSRF decision for ``host``; ``resolve(host)`` -> addresses runs only for public-looking names.
    No host, no address, resolver error = blocked."""
    h = norm_host(host)
    if not h or host_is_local(h):
        return True
    if ip_literal(h) is not None:
        return False
    try:
        resolved = list(resolve(h) or ()) if resolve else []
    except Exception:
        return True
    return not resolved or any(is_blocked_ip(a) for a in resolved)


def address_problem(addr: IPAddress, *, internet_only: bool) -> Optional[str]:
    """Why ``addr`` is refused under a policy, or None. NAT64 targets are always judged strictly."""
    if isinstance(addr, ipaddress.IPv6Address) and addr.ipv4_mapped is not None:
        addr = addr.ipv4_mapped
    else:
        v4 = nat64_embedded_ipv4(addr)
        if v4 is not None:
            reason = address_problem(v4, internet_only=True)
            return f"NAT64 translated destination blocked: {reason}" if reason else None
    if addr.is_link_local or addr in _METADATA_IPS:
        return f"link-local / cloud metadata address blocked: {addr}"
    if addr.is_loopback:
        return f"private/shared/loopback address blocked: {addr}" if internet_only else None
    if addr.is_multicast or addr.is_reserved or addr.is_unspecified:
        return f"disallowed address: {addr}"
    if internet_only and is_blocked_ip(addr):
        return f"private/shared/loopback address blocked: {addr}"
    return None


def host_problem(host: Optional[str], *, internet_only: bool) -> Optional[str]:
    """Why the host *name* is refused under a policy, or None. IP literals: None."""
    h = norm_host(host)
    if not h or ip_literal(h) is not None:
        return None
    if h in METADATA_HOSTNAMES:
        return f"cloud metadata host name blocked: {h}"
    if internet_only and is_internal_hostname(h):
        return f"private/internal host name blocked: {h}"
    return None


def default_resolve(host: str) -> List[str]:
    """Every address ``host`` resolves to (system DNS)."""
    return [info[4][0] for info in socket.getaddrinfo(host, None)]


def _check_url(url, *, internet_only: bool, resolve, refuse_credentials: bool, allow_unresolved: bool = False) -> Tuple[bool, str]:
    if not isinstance(url, str):
        return False, "URL must be a string"
    if not url.strip():
        return False, "URL is required"
    try:
        parsed = urlparse(url.strip())
    except Exception as exc:  # pragma: no cover
        return False, f"unparseable URL: {exc}"
    if refuse_credentials and "@" in (parsed.netloc or ""):
        from src.trust.url_safety import CREDENTIALED_URL_ERROR
        return False, CREDENTIALED_URL_ERROR
    if parsed.scheme.lower() not in ("http", "https"):
        return False, f"scheme must be http or https, got '{parsed.scheme or '(none)'}'"
    host = parsed.hostname
    if not host:
        return False, "URL has no host"
    try:
        raw = list((resolve or default_resolve)(host) or ())
    except Exception as exc:
        raw, unresolved = [], f"host does not resolve: {exc}"
    else:
        unresolved = "" if raw else "host does not resolve"
    if unresolved:
        reason = host_problem(host, internet_only=internet_only) if allow_unresolved else unresolved
        return (False, reason) if reason else (True, "ok")
    saw_ip = False
    for value in raw:
        if isinstance(value, (ipaddress.IPv4Address, ipaddress.IPv6Address)):
            addr = value
        elif isinstance(value, str):
            try:
                addr = ipaddress.ip_address(value.split("%")[0])
            except ValueError:
                continue
        else:
            continue
        saw_ip = True
        reason = address_problem(addr, internet_only=internet_only)
        if reason:
            return False, reason
    if not saw_ip:
        return False, "host does not resolve to an IP"
    reason = host_problem(host, internet_only=internet_only)
    return (False, reason) if reason else (True, "ok")


def internet_url_ok(url, *, resolve=None) -> Tuple[bool, str]:
    """Strict policy: public internet only; credentialed URLs refused. ``(ok, reason)``."""
    return _check_url(url, internet_only=True, resolve=resolve, refuse_credentials=True)


def configured_endpoint_ok(url, *, resolve=None, refuse_credentials: bool = False,
                           allow_unresolved: bool = False) -> Tuple[bool, str]:
    """User-configured endpoint: loopback / LAN ok; link-local, metadata, special ranges refused.
    ``allow_unresolved``: a name without DNS right now passes (saving a host that is asleep)."""
    return _check_url(url, internet_only=False, resolve=resolve, refuse_credentials=refuse_credentials,
                      allow_unresolved=allow_unresolved)
