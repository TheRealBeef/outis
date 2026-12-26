"""SSRF-guarded sync HTTP fetch primitives."""

from __future__ import annotations

import ipaddress
import socket
import ssl
import time
import zlib
from typing import Callable
from urllib.parse import urljoin, urlparse

import httpx

from core.pinned_http import PinnedSyncBackend, PinnedTransport

from src.constants import (
    WEB_FETCH_HARD_MAX_BYTES,
    WEB_FETCH_SOFT_MAX_BYTES,
    WEB_FETCH_TOTAL_DEADLINE_SECONDS,
)
from src.trust.net_class import is_blocked_ip, is_internal_hostname, ssrf_blocked
from src.trust.url_safety import CREDENTIALED_URL_ERROR, has_embedded_credentials


def _resolve_hostname_ips(hostname: str) -> list[ipaddress._BaseAddress]:
    try:
        infos = socket.getaddrinfo(hostname, None)
    except Exception:
        return []
    out = []
    for info in infos:
        try:
            out.append(ipaddress.ip_address(info[4][0]))
        except Exception:
            continue
    return out


def _public_http_url(
    url: str,
    *,
    resolver: Callable[[str], list[ipaddress._BaseAddress]] | None = None,
) -> bool:
    resolver = resolver or _resolve_hostname_ips
    try:
        if has_embedded_credentials(url):
            return False
        parsed = urlparse(url)
        if parsed.scheme not in ("http", "https"):
            return False
        return not ssrf_blocked(parsed.hostname, resolver)
    except Exception:
        return False


def _resolve_public_ips(
    url: str,
    *,
    resolver: Callable[[str], list[ipaddress._BaseAddress]] | None = None,
) -> list[ipaddress._BaseAddress]:
    resolver = resolver or _resolve_hostname_ips
    if has_embedded_credentials(url):
        raise httpx.RequestError(CREDENTIALED_URL_ERROR)
    parsed = urlparse(url)
    if parsed.scheme not in ("http", "https") or not parsed.hostname:
        raise httpx.RequestError(f"Blocked non-public URL: {url}")
    host = (parsed.hostname or "").strip().lower()
    if is_internal_hostname(host):
        raise httpx.RequestError(f"Blocked non-public hostname: {host}")
    try:
        ip = ipaddress.ip_address(host)
        if is_blocked_ip(ip):
            raise httpx.RequestError(f"Blocked non-public IP literal: {host}")
        return [ip]
    except httpx.RequestError:
        raise
    except ValueError:
        pass
    addrs = resolver(host)
    if not addrs or any(is_blocked_ip(a) for a in addrs):
        raise httpx.RequestError(f"Blocked non-public URL: {url}")
    return addrs


class _PinnedBackend(PinnedSyncBackend):
    """Network backend connecting to the pre-resolved IP."""

    def __init__(self, ip: ipaddress._BaseAddress):
        super().__init__([ip])


class _PinnedTransport(PinnedTransport):
    """Pins every TCP connect to the pre-resolved IP; system CAs; lazy (capped) body."""

    def __init__(self, ip: ipaddress._BaseAddress, *, http2: bool = False):
        super().__init__([ip], ssl_context=ssl.create_default_context(), http2=http2, stream=True)


class BodyTooLargeError(Exception):
    """Declared body over hard fetch ceiling."""

    def __init__(self, url: str, declared_bytes: int):
        self.url = url
        self.declared_bytes = declared_bytes
        super().__init__(
            f"response body is {declared_bytes:,} bytes, over the "
            f"{WEB_FETCH_HARD_MAX_BYTES:,}-byte hard cap"
        )


class _CappedFetch:
    """Size-capped streaming GET result."""

    __slots__ = (
        "status_code",
        "headers",
        "content",
        "truncated",
        "declared_bytes",
        "encoding",
        "url",
    )

    def __init__(
        self,
        status_code,
        headers,
        content,
        truncated,
        declared_bytes,
        encoding,
        url,
    ):
        self.status_code = status_code
        self.headers = headers
        self.content = content
        self.truncated = truncated
        self.declared_bytes = declared_bytes
        self.encoding = encoding
        self.url = url

    @property
    def text(self) -> str:
        return self.content.decode(self.encoding or "utf-8", errors="replace")

    def raise_for_status(self):
        if self.status_code >= 400:
            request = httpx.Request("GET", self.url)
            raise httpx.HTTPStatusError(
                f"HTTP {self.status_code} for {self.url}",
                request=request,
                response=httpx.Response(self.status_code, request=request),
            )


class _BoundedDecoder:
    """Content-Encoding decoder, output capped per call. Bomb stops at cap."""

    _GZIP = ("gzip", "x-gzip")

    def __init__(self, encoding: str):
        codings = [c.strip() for c in (encoding or "").lower().split(",")]
        codings = [c for c in codings if c and c != "identity"]
        if len(codings) > 1:
            raise httpx.DecodingError(f"Unsupported stacked content-encoding: {encoding}")
        self._coding = codings[0] if codings else ""
        if self._coding in self._GZIP:
            self._z = zlib.decompressobj(zlib.MAX_WBITS | 16)
        elif self._coding == "deflate":
            self._z = zlib.decompressobj()
            self._deflate_first = True
        elif self._coding:
            # br/zstd unboundable: refuse
            raise httpx.DecodingError(f"Unsupported content-encoding: {encoding}")
        else:
            self._z = None
        self._pending = b""

    def feed(self, data: bytes, limit: int) -> bytes:
        if self._z is None:
            buf = self._pending + data
            self._pending = buf[limit:]
            return buf[:limit]
        buf = self._pending + data
        self._pending = b""
        if limit <= 0:
            self._pending = buf
            return b""
        try:
            out = self._z.decompress(buf, limit)
        except zlib.error as exc:
            if self._coding == "deflate" and getattr(self, "_deflate_first", False):
                self._deflate_first = False
                self._z = zlib.decompressobj(-zlib.MAX_WBITS)
                return self.feed(buf, limit)
            raise httpx.DecodingError(str(exc)) from exc
        self._deflate_first = False
        self._pending = self._z.unconsumed_tail
        return out

    def has_pending(self) -> bool:
        return bool(self._pending)


class RefusedBeforeRequest(httpx.RequestError):
    """Requested URL refused before any request."""


def _get_public_url(
    url: str,
    headers: dict,
    timeout: int,
    max_redirects: int = 5,
    max_bytes: int | None = None,
    *,
    resolve_public_ips: Callable[[str], list[ipaddress._BaseAddress]] | None = None,
    transport_factory: Callable[[ipaddress._BaseAddress], httpx.BaseTransport] | None = None,
    deadline_seconds: float | None = None,
) -> _CappedFetch:
    """Capped streaming GET, SSRF-guarded DNS-pinned redirects. ``deadline_seconds`` bounds whole fetch."""
    resolve_public_ips = resolve_public_ips or _resolve_public_ips
    transport_factory = transport_factory or _PinnedTransport
    cap = min(max_bytes or WEB_FETCH_SOFT_MAX_BYTES, WEB_FETCH_HARD_MAX_BYTES)
    deadline_seconds = deadline_seconds or WEB_FETCH_TOTAL_DEADLINE_SECONDS
    deadline = time.monotonic() + deadline_seconds

    def _check_deadline() -> None:
        if time.monotonic() > deadline:
            raise httpx.ReadTimeout(f"Fetch exceeded {deadline_seconds:g}s total: {current}")

    current = url
    for _ in range(max_redirects + 1):
        _check_deadline()
        try:
            ips = resolve_public_ips(current)
        except httpx.RequestError as exc:
            if current == url and not isinstance(exc, RefusedBeforeRequest):
                # Requested URL refused, nothing sent
                raise RefusedBeforeRequest(str(exc)) from exc
            raise
        req_headers = dict(headers or {})
        if not any(k.lower() == "accept-encoding" for k in req_headers):
            req_headers["Accept-Encoding"] = "gzip, deflate"
        hop_timeout = max(0.1, min(float(timeout), deadline - time.monotonic()))

        with httpx.Client(
            headers=req_headers,
            timeout=hop_timeout,
            follow_redirects=False,
            transport=transport_factory(ips[0]),
        ) as client:
            with client.stream("GET", current) as response:
                if response.status_code in (301, 302, 303, 307, 308):
                    location = response.headers.get("location")
                    if not location:
                        return _CappedFetch(
                            response.status_code,
                            response.headers,
                            b"",
                            False,
                            None,
                            response.encoding,
                            str(response.url),
                        )
                    current = urljoin(str(response.url), location)
                    continue

                enc = (response.headers.get("content-encoding") or "").strip().lower()

                declared = None
                raw_len = response.headers.get("content-length")
                if raw_len and raw_len.isdigit():
                    declared = int(raw_len)

                if (
                    (not enc or enc == "identity")
                    and declared is not None
                    and declared > WEB_FETCH_HARD_MAX_BYTES
                ):
                    raise BodyTooLargeError(current, declared)

                decoder = _BoundedDecoder(enc)
                chunks = []
                read = 0
                truncated = False
                for raw in response.iter_raw():
                    _check_deadline()
                    out = decoder.feed(raw, cap - read + 1)
                    while True:
                        read += len(out)
                        if read > cap:
                            keep = cap - (read - len(out))
                            if keep > 0:
                                chunks.append(out[:keep])
                            truncated = True
                            break
                        chunks.append(out)
                        if not decoder.has_pending():
                            break
                        _check_deadline()
                        out = decoder.feed(b"", cap - read + 1)
                    if truncated:
                        break

                return _CappedFetch(
                    response.status_code,
                    response.headers,
                    b"".join(chunks),
                    truncated,
                    declared,
                    response.encoding,
                    str(response.url),
                )

    raise httpx.RequestError(
        "Too many redirects", request=httpx.Request("GET", current)
    )


class BlockedOutboundURL(ValueError):
    """Not public HTTPS address; nothing contacted."""


def post_public_form(
    url: str,
    form: dict,
    timeout: float,
    *,
    resolve_public_ips: Callable[[str], list[ipaddress._BaseAddress]] | None = None,
    transport_factory: Callable[[ipaddress._BaseAddress], httpx.BaseTransport] | None = None,
) -> int:
    """SSRF-guarded DNS-pinned HTTPS form POST; returns status. RFC 8058 unsubscribe. Raises BlockedOutboundURL."""
    resolve_public_ips = resolve_public_ips or _resolve_public_ips
    transport_factory = transport_factory or _PinnedTransport
    if urlparse(url or "").scheme != "https":
        raise BlockedOutboundURL("Blocked non-HTTPS URL")
    try:
        ips = resolve_public_ips(url)
    except httpx.RequestError as exc:
        raise BlockedOutboundURL(str(exc)) from exc
    with httpx.Client(
        timeout=timeout,
        follow_redirects=False,
        transport=transport_factory(ips[0]),
    ) as client:
        with client.stream("POST", url, data=form) as response:
            return response.status_code
