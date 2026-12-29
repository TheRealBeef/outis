"""Shutdown: the server waits for open requests before it lets the app save, and an event stream never ends by
itself. They are ended at the signal."""
from __future__ import annotations

import asyncio
import logging
import signal
import threading
from typing import Any

logger = logging.getLogger(__name__)

_STREAMS: set = set()
_ENDING = False


def _is_stream(message: dict) -> bool:
    return message.get("type") == "http.response.start" and any(
        k.lower() == b"content-type" and v.startswith(b"text/event-stream") for k, v in message.get("headers") or ())


class EndStreamsMiddleware:
    """Outermost: knows the open event streams of real connections."""

    def __init__(self, app):
        self.app = app

    async def __call__(self, scope, receive, send):
        # the app's own in-process calls carry no spec_version; their turns end with the app
        if scope["type"] != "http" or "spec_version" not in (scope.get("asgi") or {}):
            return await self.app(scope, receive, send)
        task, mine = asyncio.current_task(), False

        async def watched(message):
            nonlocal mine
            if not mine and _is_stream(message):
                mine = True
                _STREAMS.add(task)
            await send(message)
            if mine and _ENDING:
                raise asyncio.CancelledError()
        try:
            await self.app(scope, receive, watched)
        except asyncio.CancelledError:
            if not (mine and _ENDING):
                raise
            await send({"type": "http.response.body", "body": b"", "more_body": False})
        finally:
            _STREAMS.discard(task)


def end_streams() -> int:
    global _ENDING
    _ENDING = True
    tasks = [t for t in list(_STREAMS) if not t.done()]
    for t in tasks:
        t.cancel()
    return len(tasks)


def watch_signals() -> None:
    """Startup, in the server's loop: its own signal handlers still run."""
    global _ENDING
    _ENDING = False
    if threading.current_thread() is not threading.main_thread():
        return
    loop = asyncio.get_running_loop()

    def chain(before: Any):
        def handler(sig, frame):
            loop.call_soon_threadsafe(end_streams)
            before(sig, frame)
        return handler
    for sig in (signal.SIGTERM, signal.SIGINT):
        before = signal.getsignal(sig)
        if callable(before):
            signal.signal(sig, chain(before))
