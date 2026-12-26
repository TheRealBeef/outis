"""Offline test process: non-local DNS fails, proxy env dropped.

``OUTIS_TEST_NETWORK=1`` disables. Pytest process only, not subprocesses.
"""
from __future__ import annotations

import ipaddress
import os
import socket

PROXY_ENV_VARS = tuple(
    name
    for base in ("http_proxy", "https_proxy", "all_proxy", "ftp_proxy", "grpc_proxy", "ws_proxy", "wss_proxy")
    for name in (base, base.upper())
)
_LOCAL_NAMES = {"localhost", "localhost.localdomain", "ip6-localhost", "ip6-loopback"}
_installed = False


def _is_local(host) -> bool:
    if host is None:
        return True
    if isinstance(host, bytes):
        host = host.decode("ascii", "ignore")
    name = str(host).strip().rstrip(".").lower()
    if not name or name in _LOCAL_NAMES or name.endswith(".localhost"):
        return True
    try:
        ipaddress.ip_address(name.split("%", 1)[0])
        return True
    except ValueError:
        pass
    try:
        own = socket.gethostname().lower()
    except OSError:
        own = ""
    return bool(own) and name in {own, own.split(".", 1)[0]}


def _offline(host):
    return socket.gaierror(socket.EAI_AGAIN, f"Temporary failure in name resolution (tests are offline: {host!r})")


def install() -> None:
    global _installed
    if _installed or os.environ.get("OUTIS_TEST_NETWORK") == "1":
        return
    for name in PROXY_ENV_VARS:
        os.environ.pop(name, None)
    real_getaddrinfo = socket.getaddrinfo
    real_gethostbyname = socket.gethostbyname
    real_gethostbyname_ex = socket.gethostbyname_ex

    def getaddrinfo(host, *args, **kwargs):
        if not _is_local(host):
            raise _offline(host)
        return real_getaddrinfo(host, *args, **kwargs)

    def gethostbyname(host):
        if not _is_local(host):
            raise _offline(host)
        return real_gethostbyname(host)

    def gethostbyname_ex(host):
        if not _is_local(host):
            raise _offline(host)
        return real_gethostbyname_ex(host)

    getaddrinfo.__wrapped__ = real_getaddrinfo
    socket.getaddrinfo = getaddrinfo
    socket.gethostbyname = gethostbyname
    socket.gethostbyname_ex = gethostbyname_ex
    _installed = True
