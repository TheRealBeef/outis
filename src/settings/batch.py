"""Settings page reads in one request (field search draws every card at once).

Each listed GET runs through the whole app (middleware, auth, the route) as the calling user, from the
caller's own connection (client address, headers): a batch can read only what its caller could read alone.
"""
from __future__ import annotations

import asyncio
import json
import logging
import re
from typing import Any, Dict, List
from urllib.parse import urlsplit

logger = logging.getLogger(__name__)

_QUERY_OK = re.compile(r"^[A-Za-z0-9_.,=&%+\-]*$")
# Caller headers a sub-read must not inherit (body, caching, compression of the outer request).
_DROP_HEADERS = frozenset({b"content-length", b"content-type", b"accept-encoding", b"if-none-match",
                           b"if-modified-since", b"transfer-encoding", b"expect"})


def allowed(url: Any) -> bool:
    """Listed path, plain query, no fragment."""
    from src.constants import SETTINGS_BATCH_PATHS
    if not isinstance(url, str) or len(url) > 300 or not url.startswith("/"):
        return False
    parts = urlsplit(url)
    return (not parts.scheme and not parts.netloc and not parts.fragment and parts.path in SETTINGS_BATCH_PATHS
            and bool(_QUERY_OK.match(parts.query)))


async def _read(app, scope: Dict[str, Any], url: str) -> Dict[str, Any]:
    parts = urlsplit(url)
    sub = {k: v for k, v in scope.items() if k in ("type", "asgi", "http_version", "scheme", "server", "client",
                                                    "root_path", "app")}
    sub.update({"method": "GET", "path": parts.path, "raw_path": parts.path.encode(),
                "query_string": parts.query.encode(), "state": {},
                "headers": [(k, v) for k, v in scope.get("headers") or [] if k.lower() not in _DROP_HEADERS]})
    status = [0]
    chunks: List[bytes] = []
    ctype = [b""]

    async def receive():
        return {"type": "http.request", "body": b"", "more_body": False}

    async def send(msg):
        if msg["type"] == "http.response.start":
            status[0] = msg["status"]
            for k, v in msg.get("headers") or []:
                if k.lower() == b"content-type":
                    ctype[0] = v
        elif msg["type"] == "http.response.body":
            chunks.append(msg.get("body") or b"")

    await app(sub, receive, send)
    if b"json" not in ctype[0].lower():
        return {"status": status[0]}
    try:
        return {"status": status[0], "body": json.loads(b"".join(chunks) or b"null")}
    except ValueError:
        return {"status": status[0]}


async def run(app, scope: Dict[str, Any], urls: List[Any]) -> Dict[str, Any]:
    """{url: {status, body?}} for each allowed url; a read past the time limit is left out (the page reads it
    itself)."""
    from src.constants import SETTINGS_BATCH_TIMEOUT_SECONDS
    want = []
    for url in urls:
        if allowed(url) and url not in want:
            want.append(url)

    async def one(url):
        try:
            return url, await asyncio.wait_for(_read(app, scope, url), SETTINGS_BATCH_TIMEOUT_SECONDS)
        except asyncio.TimeoutError:
            return url, None
        except Exception:
            logger.debug("settings batch read failed: %s", url, exc_info=True)
            return url, None

    done = await asyncio.gather(*(one(u) for u in want))
    return {url: res for url, res in done if res is not None and "body" in res}
