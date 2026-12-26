"""Android shade actions via in-process web paths."""
from __future__ import annotations

import asyncio
import json
import logging
from typing import Any, Optional
from urllib.parse import urlencode

from src import constants as C

logger = logging.getLogger(__name__)

# Caller credentials + CSRF headers only, never tool-internal ones.
_FORWARD = (b"authorization", b"cookie", b"origin", b"referer", b"user-agent", b"host",
            b"x-forwarded-for", b"x-forwarded-proto", b"x-forwarded-host", b"x-real-ip")
_PENDING: set = set()
_BODY_MAX = 16384


def android_context() -> str:
    return json.dumps({"surface": C.SURFACE_ANDROID})


async def call(request, method: str, path: str, *, form: Optional[dict] = None,
               json_body: Optional[dict] = None, timeout: Optional[float] = None) -> dict:
    """Run ``method path`` as caller. Returns {"status", "headers", "json"}; status 0 = not started."""
    if form is not None:
        body = urlencode({k: str(v) for k, v in form.items() if v is not None}).encode()
        ctype = b"application/x-www-form-urlencoded"
    else:
        body = json.dumps(json_body or {}).encode()
        ctype = b"application/json"
    headers = [(k, v) for k, v in request.scope.get("headers") or [] if k.lower() in _FORWARD]
    headers += [(b"content-type", ctype), (b"content-length", str(len(body)).encode())]
    scope = {
        "type": "http", "asgi": {"version": "3.0", "spec_version": "2.3"}, "http_version": "1.1",
        "method": method.upper(), "scheme": request.scope.get("scheme", "http"),
        "path": path, "raw_path": path.encode(), "query_string": b"", "root_path": "",
        "headers": headers, "client": request.scope.get("client"), "server": request.scope.get("server"),
        # Server-side only, never header.
        "state": {"outis_app_action": True},
    }
    started: asyncio.Future = asyncio.get_running_loop().create_future()
    finished = asyncio.Event()
    leave = asyncio.Event()
    state: dict[str, Any] = {"status": 0, "headers": {}, "body": b"", "sent": False}

    async def receive():
        if not state["sent"]:
            state["sent"] = True
            return {"type": "http.request", "body": body, "more_body": False}
        await leave.wait()
        return {"type": "http.disconnect"}

    async def send(message):
        kind = message.get("type")
        if kind == "http.response.start":
            state["status"] = int(message.get("status") or 0)
            state["headers"] = {k.decode("latin-1").lower(): v.decode("latin-1")
                                for k, v in message.get("headers") or []}
            if state["status"] < 300 and not started.done():
                started.set_result(True)
        elif kind == "http.response.body":
            if state["status"] >= 300 and len(state["body"]) < _BODY_MAX:
                state["body"] += message.get("body") or b""
            if not message.get("more_body"):
                finished.set()
                if not started.done():
                    started.set_result(True)

    async def run():
        try:
            await request.app(scope, receive, send)
        except Exception:
            logger.warning("in-process %s %s failed", method, path, exc_info=True)
        finally:
            finished.set()
            leave.set()
            if not started.done():
                started.set_result(False)

    from core.off_loop import spawn
    spawn(run(), keep=_PENDING)
    try:
        await asyncio.wait_for(asyncio.shield(started), timeout or C.APP_ACTION_START_TIMEOUT_SECONDS)
    except asyncio.TimeoutError:
        started.add_done_callback(lambda _f: leave.set())
        return {"status": 0, "headers": {}, "json": {}}
    if state["status"] >= 300:
        try:
            await asyncio.wait_for(finished.wait(), 5)
        except asyncio.TimeoutError:
            pass
    leave.set()
    data: Any = {}
    if state["body"]:
        try:
            data = json.loads(state["body"].decode("utf-8", "replace"))
        except ValueError:
            data = {"detail": state["body"].decode("utf-8", "replace")[:300]}
    return {"status": state["status"], "headers": state["headers"], "json": data if isinstance(data, dict) else {}}


def error_text(result: dict) -> str:
    data = result.get("json") or {}
    detail = data.get("detail") or data.get("error") or data.get("message")
    if isinstance(detail, dict):
        detail = detail.get("message") or detail.get("detail")
    return str(detail or f"HTTP {result.get('status')}")[:300]


async def start_chat_turn(request, form: dict) -> dict:
    """Detached chat_stream post as caller. ``{"ok", "status", "run_id"?, "error"?}``."""
    fields = {"client_runtime_context": android_context(), **form}
    result = await call(request, "POST", "/api/chat_stream", form=fields)
    status = result["status"]
    if status == 0:
        return {"ok": True, "status": 202, "run_id": None}
    if status >= 300:
        return {"ok": False, "status": status, "error": error_text(result)}
    return {"ok": True, "status": 200, "run_id": result["headers"].get("x-outis-run-id")}
