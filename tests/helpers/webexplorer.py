"""WebExplorer test helpers (fake DNS, mock client)."""
from __future__ import annotations

import socket
import types

import httpx

PUBLIC_IP = "93.184.216.34"
ARTICLE = (b"<html><body><article><p>" + b"Heat pumps move heat instead of making it. " * 40
           + b"</p></article></body></html>")


def fake_dns(monkeypatch):
    from webexplorer import fetcher

    table: dict = {}
    calls: list = []

    def getaddrinfo(host, port, *a, **k):
        calls.append(host)
        v = table.get(host)
        if v is None:
            raise socket.gaierror("no such host")
        ip = v.pop(0) if isinstance(v, list) and len(v) > 1 else (v[0] if isinstance(v, list) else v)
        fam = socket.AF_INET6 if ":" in ip else socket.AF_INET
        return [(fam, socket.SOCK_STREAM, 6, "", (ip, port))]

    monkeypatch.setattr(fetcher.socket, "getaddrinfo", getaddrinfo)
    return types.SimpleNamespace(table=table, calls=calls)


def mock_client(handler) -> httpx.Client:
    from webexplorer import fetcher

    return httpx.Client(transport=httpx.MockTransport(handler), follow_redirects=False,
                        cookies=fetcher._NoCookies())
