"""Optional curl_cffi transport, browser TLS fingerprint.

DNS pin kept via CURLOPT_RESOLVE: SNI and cert use real name.
"""

from __future__ import annotations

import ipaddress
import time

import httpx

_DROP_REQ = {"host", "content-length", "accept-encoding", "connection", "transfer-encoding"}
# curl decodes gzip/br/zstd; httpx must not decode twice
_DROP_RESP = {"content-encoding", "content-length", "transfer-encoding", "connection"}


def available() -> bool:
    try:
        import curl_cffi  # noqa: F401
        return True
    except ImportError:
        return False


_HOST_RE = __import__("re").compile(r"[A-Za-z0-9.-]{1,253}")


def _HOST_OK(h: str) -> bool:
    """Only plain DNS names go into CURLOPT_RESOLVE ("host:port:ip" syntax)."""
    return bool(_HOST_RE.fullmatch(h))


def _is_ip(host: str) -> bool:
    try:
        ipaddress.ip_address(host.strip("[]"))
        return True
    except ValueError:
        return False


def _map_error(e: Exception, request: httpx.Request) -> httpx.HTTPError:
    """curl_cffi exceptions -> httpx ones."""
    msg = str(e).splitlines()[0][:200] if str(e) else type(e).__name__
    name = type(e).__name__
    low = msg.lower()
    if name == "Timeout" or "timed out" in low or "timeout" in low or "too slow" in low:
        return httpx.ReadTimeout(msg, request=request)
    if name in ("IncompleteRead", "ChunkedEncodingError") or "(18)" in msg or "(56)" in msg:
        return httpx.RemoteProtocolError(msg, request=request)
    if name == "ContentDecodingError":
        return httpx.DecodingError(msg, request=request)
    return httpx.ConnectError(msg, request=request)


class _Abort(Exception):
    pass


# hard caps; buffered: stream mode loses connection reuse
MAX_BODY = 30_000_000
MAX_SECONDS = 90


class CurlTransport(httpx.BaseTransport):
    """httpx transport backed by curl_cffi impersonation.

    pin=True: no proxy. One session per (scheme, host, port, IP): pins never mix.
    Redirects, HTTP/3, Alt-Svc off: curl never connects elsewhere.
    """

    MAX_SESSIONS = 16

    def __init__(self, impersonate: str = "chrome", pin: bool = True, default_headers: bool = True):
        from curl_cffi import requests as cr  # noqa: F401
        self.impersonate = impersonate
        self.pin = pin
        self.default_headers = default_headers
        self._sessions: dict = {}

    def _session(self, key, opts):
        from curl_cffi import requests as cr
        entry = self._sessions.get(key)
        if entry is None or entry[1]:
            sess = cr.Session(impersonate=self.impersonate, trust_env=not self.pin,
                              curl_options=opts, default_headers=self.default_headers)
            if entry is None:
                if len(self._sessions) >= self.MAX_SESSIONS:
                    old_key = next((k for k, v in self._sessions.items() if not v[1]), None)
                    if old_key is not None:
                        self._sessions.pop(old_key)[0].close()
                if len(self._sessions) < self.MAX_SESSIONS:
                    entry = self._sessions[key] = [sess, False]
                else:
                    return sess, lambda: sess.close()
            else:
                return sess, lambda: sess.close()
        else:
            self._sessions.pop(key)
            self._sessions[key] = entry
        entry[1] = True

        def release(e=entry):
            e[1] = False
        return entry[0], release

    def close(self):
        for sess, _ in self._sessions.values():
            try:
                sess.close()
            except Exception:  # noqa: BLE001
                pass
        self._sessions.clear()

    def handle_request(self, request: httpx.Request) -> httpx.Response:
        from curl_cffi import CurlOpt

        url = request.url
        host_hdr = request.headers.get("host", "")
        sni = request.extensions.get("sni_hostname")
        opts: dict = {}
        if self.pin:
            opts[CurlOpt.PROXY] = ""
        # Alt-Svc needs CURLOPT_ALTSVC (never set); HTTP/3 off via http_version
        target = url
        port = url.port or (443 if url.scheme == "https" else 80)
        real = None
        if _is_ip(url.host) and (sni or host_hdr):
            real = sni
            if not real and host_hdr and not host_hdr.startswith("["):
                real = host_hdr.rsplit(":", 1)[0]
            if real and (_is_ip(real) or not _HOST_OK(real)):
                real = None
            if real:
                ip = url.host
                ip_part = f"[{ip}]" if ":" in ip else ip
                opts[CurlOpt.RESOLVE] = [f"{real}:{port}:{ip_part}"]
                target = url.copy_with(host=real)
        headers = [(k, v) for k, v in request.headers.multi_items()
                   if k.lower() not in _DROP_REQ
                   and not (k.lower() == "user-agent" and v.startswith("python-httpx/"))]
        t = request.extensions.get("timeout") or {}
        connect = t.get("connect") or 15
        read = t.get("read") or 15
        key = (url.scheme, real or url.host, port, url.host, self.default_headers)
        session, release = self._session(key, opts)
        body = bytearray()
        deadline = time.monotonic() + MAX_SECONDS
        why = []

        def on_data(chunk):
            body.extend(chunk)
            if len(body) > MAX_BODY:
                why.append("response larger than transport limit")
                raise _Abort()
            if time.monotonic() > deadline:
                why.append("download took too long")
                raise _Abort()
            return len(chunk)
        try:
            resp = session.request(
                request.method, str(target), headers=headers,
                data=request.read() or None, allow_redirects=False,
                timeout=(connect, read), accept_encoding="gzip, deflate, br, zstd",
                discard_cookies=True, content_callback=on_data,
                # plain http: HTTP/1.1 only (no "Upgrade: h2c"); https: h2 or 1.1, never h3
                http_version="v1" if url.scheme == "http" else "v2tls")
        except Exception as e:  # noqa: BLE001
            if why:
                exc = httpx.ReadTimeout if "long" in why[0] else httpx.RemoteProtocolError
                raise exc(why[0], request=request) from e
            raise _map_error(e, request) from e
        finally:
            release()
        out_headers = []
        for k, v in resp.headers.multi_items():
            if k.lower() not in _DROP_RESP:
                out_headers.append((k, v))
        return httpx.Response(resp.status_code, headers=out_headers,
                              content=bytes(body), request=request,
                              extensions={"http_version": b"HTTP/1.1"})
