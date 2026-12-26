"""Httpx transports whose TCP connects go only to pre-validated IPs (anti DNS-rebinding).

URL authority, Host header and TLS SNI stay the URL's; only the socket destination is pinned.
"""
from __future__ import annotations

import ipaddress
import ssl
import time
from typing import Iterable, List, Optional

import httpcore
import httpx

HTTPCORE_TO_HTTPX_EXC = {
    httpcore.ConnectError: httpx.ConnectError,
    httpcore.ConnectTimeout: httpx.ConnectTimeout,
    httpcore.LocalProtocolError: httpx.LocalProtocolError,
    httpcore.NetworkError: httpx.NetworkError,
    httpcore.PoolTimeout: httpx.PoolTimeout,
    httpcore.ProtocolError: httpx.ProtocolError,
    httpcore.ProxyError: httpx.ProxyError,
    httpcore.ReadError: httpx.ReadError,
    httpcore.ReadTimeout: httpx.ReadTimeout,
    httpcore.RemoteProtocolError: httpx.RemoteProtocolError,
    httpcore.TimeoutException: httpx.TimeoutException,
    httpcore.UnsupportedProtocol: httpx.UnsupportedProtocol,
    httpcore.WriteError: httpx.WriteError,
    httpcore.WriteTimeout: httpx.WriteTimeout,
}


def map_httpcore_exc(exc: Exception) -> Exception:
    """httpx twin of an httpcore error; other errors unchanged."""
    mapped = HTTPCORE_TO_HTTPX_EXC.get(type(exc))
    return mapped(str(exc)) if mapped is not None else exc


def core_request(request: httpx.Request) -> httpcore.Request:
    """httpx request as httpcore request (URL authority kept)."""
    return httpcore.Request(
        method=request.method,
        url=httpcore.URL(
            scheme=request.url.raw_scheme,
            host=request.url.raw_host,
            port=request.url.port,
            target=request.url.raw_path,
        ),
        headers=request.headers.raw,
        content=request.stream,
        extensions=request.extensions,
    )


class PinnedAsyncBackend(httpcore.AsyncNetworkBackend):
    """Connects only to the given IPs in order, sharing one connect budget; never re-resolves."""

    def __init__(self, ips: Iterable[ipaddress._BaseAddress]):
        self._ips = [str(ip) for ip in ips]
        self._real = httpcore.AnyIOBackend()

    async def connect_tcp(self, host, port, timeout=None, local_address=None, socket_options=None):
        deadline = None if timeout is None else time.monotonic() + timeout
        last_exc: Optional[Exception] = None
        for ip in self._ips:
            remaining = None if deadline is None else max(0.0, deadline - time.monotonic())
            try:
                return await self._real.connect_tcp(ip, port, remaining, local_address, socket_options)
            except (httpcore.ConnectError, httpcore.ConnectTimeout) as exc:
                last_exc = exc
                if deadline is not None and time.monotonic() >= deadline:
                    break
        raise last_exc or httpcore.ConnectError("no validated address available")

    async def connect_unix_socket(self, path, timeout=None, socket_options=None):
        return await self._real.connect_unix_socket(path, timeout, socket_options)

    async def sleep(self, seconds: float) -> None:
        return await self._real.sleep(seconds)


class PinnedAsyncTransport(httpx.AsyncBaseTransport):
    """httpx async transport pinned to ``ips``. HTTP/1.1. ``ssl_context``: default httpx's CA
    bundle (certifi); webhooks pass ``ssl.create_default_context()`` (system CAs)."""

    def __init__(self, ips: Iterable[ipaddress._BaseAddress], *, ssl_context: Optional[ssl.SSLContext] = None):
        self._pinned_ips: List[ipaddress._BaseAddress] = list(ips)
        self._pool = httpcore.AsyncConnectionPool(
            ssl_context=ssl_context or httpx.create_ssl_context(),
            http1=True,
            http2=False,
            network_backend=PinnedAsyncBackend(self._pinned_ips),
        )

    async def handle_async_request(self, request: httpx.Request) -> httpx.Response:
        try:
            core_resp = await self._pool.handle_async_request(core_request(request))
            content = b"".join([chunk async for chunk in core_resp.aiter_stream()])
            await core_resp.aclose()
        except Exception as exc:
            mapped = map_httpcore_exc(exc)
            if mapped is not exc:
                raise mapped from exc
            raise
        return httpx.Response(
            status_code=core_resp.status,
            headers=core_resp.headers,
            content=content,
            extensions=core_resp.extensions,
        )

    async def aclose(self) -> None:
        await self._pool.aclose()


class PinnedSyncBackend(httpcore.NetworkBackend):
    """Sync twin of ``PinnedAsyncBackend``: pinned IPs in order, one connect budget, never re-resolves."""

    def __init__(self, ips: Iterable[ipaddress._BaseAddress]):
        self._ips = [str(ip) for ip in ips]
        self._real = httpcore.SyncBackend()

    def connect_tcp(self, host, port, timeout=None, local_address=None, socket_options=None):
        deadline = None if timeout is None else time.monotonic() + timeout
        last_exc: Optional[Exception] = None
        for ip in self._ips:
            remaining = None if deadline is None else max(0.0, deadline - time.monotonic())
            try:
                return self._real.connect_tcp(ip, port, remaining, local_address, socket_options)
            except (httpcore.ConnectError, httpcore.ConnectTimeout) as exc:
                last_exc = exc
                if deadline is not None and time.monotonic() >= deadline:
                    break
        raise last_exc or httpcore.ConnectError("no validated address available")

    def connect_unix_socket(self, path, timeout=None, socket_options=None):
        return self._real.connect_unix_socket(path, timeout, socket_options)

    def sleep(self, seconds: float) -> None:
        return self._real.sleep(seconds)


class _CoreByteStream(httpx.SyncByteStream):
    """Lazy httpcore body, httpcore errors mapped."""

    def __init__(self, core_resp):
        self._resp = core_resp

    def __iter__(self):
        try:
            for part in self._resp.stream:
                yield part
        except Exception as exc:
            mapped = map_httpcore_exc(exc)
            if mapped is exc:
                raise
            raise mapped from exc

    def close(self) -> None:
        self._resp.close()


class PinnedTransport(httpx.BaseTransport):
    """Sync httpx transport pinned to ``ips``. ``ssl_context`` as ``PinnedAsyncTransport``.
    ``stream``: lazy body (caller caps it) instead of reading it whole."""

    def __init__(self, ips: Iterable[ipaddress._BaseAddress], *, ssl_context: Optional[ssl.SSLContext] = None,
                 http2: bool = False, stream: bool = False):
        self._pinned_ips: List[ipaddress._BaseAddress] = list(ips)
        self._stream = stream
        self._pool = httpcore.ConnectionPool(
            ssl_context=ssl_context or httpx.create_ssl_context(),
            http1=True,
            http2=http2,
            network_backend=PinnedSyncBackend(self._pinned_ips),
        )

    def handle_request(self, request: httpx.Request) -> httpx.Response:
        core_resp = None
        try:
            core_resp = self._pool.handle_request(core_request(request))
            if self._stream:
                return httpx.Response(status_code=core_resp.status, headers=core_resp.headers,
                                      stream=_CoreByteStream(core_resp), extensions=core_resp.extensions)
            content = b"".join(core_resp.stream)
        except Exception as exc:
            mapped = map_httpcore_exc(exc)
            if mapped is not exc:
                raise mapped from exc
            raise
        finally:
            if core_resp is not None and not self._stream:
                core_resp.close()
        return httpx.Response(status_code=core_resp.status, headers=core_resp.headers,
                              content=content, extensions=core_resp.extensions)

    def close(self) -> None:
        self._pool.close()
