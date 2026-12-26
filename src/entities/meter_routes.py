"""Entity meters (src/entities/meters.py): /api/entities/{id}/meters, /api/meters/*.

The webhook route ``POST /api/meters/{id}/webhook/{token}`` is session-exempt (app.py AUTH_EXEMPT_PATTERNS): the
path token is the credential, as for automation webhooks; a wrong token or meter = 404. Body: JSON
``{"value": n, "note"?}``, a bare JSON number, or the number as plain text.
"""
from __future__ import annotations

import asyncio
import json
from typing import Any, Optional

from fastapi import APIRouter, HTTPException, Request

from core.deps import require_user


async def _call(fn, *args, **kwargs):
    from src.entities.store import EntityError
    try:
        return await asyncio.to_thread(fn, *args, **kwargs)
    except EntityError as e:
        raise HTTPException(404 if "not found" in str(e) else 400, str(e))


def _source(request: Request) -> str:
    """Agent loopback writes as agent, else the user."""
    try:
        from src.tools.runtime.authority import is_internal_tool_request
        return "agent" if is_internal_tool_request(request) else "user"
    except Exception:
        return "agent"


def _webhook_value(raw: bytes, content_type: Optional[str]) -> tuple[Any, str]:
    text = raw.decode("utf-8", errors="replace").strip()
    if not text:
        raise HTTPException(400, "value is required")
    try:
        data = json.loads(text)
    except ValueError:
        return text, ""
    if isinstance(data, dict):
        return data.get("value"), str(data.get("note") or "")
    return data, ""


def setup_meter_routes() -> APIRouter:
    from src.constants import ENTITY_METER_WEBHOOK_MAX_BYTES
    from src.entities import meters
    router = APIRouter(tags=["entities"])

    def _webhook_url(request: Request, out: dict) -> dict:
        token = out.pop("token", None)
        if token:
            root = (request.scope.get("root_path") or "").rstrip("/")
            out["webhook_path"] = f"{root}/api/meters/{out['id']}/webhook/{token}"
        return out

    @router.get("/api/entities/{entity_id}/meters")
    async def list_meters(entity_id: str, request: Request):
        owner = require_user(request)
        return {"meters": await _call(meters.list_meters, owner, entity_id)}

    @router.post("/api/entities/{entity_id}/meters")
    async def create_meter(entity_id: str, request: Request, body: Optional[dict] = None):
        owner = require_user(request)
        b = dict(body or {})
        return await _call(meters.create_meter, owner, entity_id, name=b.get("name"), unit=b.get("unit") or "",
                           value=b.get("value"), every=b.get("every"), margin=b.get("margin"),
                           serviced_value=b.get("serviced_value"), source=_source(request), note=b.get("note") or "")

    @router.get("/api/meters/{meter_id}")
    async def get_meter(meter_id: str, request: Request):
        owner = require_user(request)
        return await _call(meters.get_meter, owner, meter_id)

    @router.patch("/api/meters/{meter_id}")
    async def update_meter(meter_id: str, request: Request, body: Optional[dict] = None):
        owner = require_user(request)
        b = dict(body or {})
        fields = {k: b[k] for k in ("name", "unit", "every", "margin") if k in b}
        return await _call(meters.update_meter, owner, meter_id, **fields)

    @router.delete("/api/meters/{meter_id}")
    async def delete_meter(meter_id: str, request: Request):
        owner = require_user(request)
        await _call(meters.delete_meter, owner, meter_id)
        return {"ok": True}

    @router.post("/api/meters/{meter_id}/reading")
    async def add_reading(meter_id: str, request: Request, body: Optional[dict] = None):
        owner = require_user(request)
        b = dict(body or {})
        return await _call(meters.record, owner, meter_id, b.get("value"), source=_source(request),
                           note=b.get("note") or "")

    @router.post("/api/meters/{meter_id}/serviced")
    async def mark_serviced(meter_id: str, request: Request, body: Optional[dict] = None):
        owner = require_user(request)
        b = dict(body or {})
        return await _call(meters.serviced, owner, meter_id, value=b.get("value"), source=_source(request),
                           note=b.get("note") or "")

    @router.get("/api/meters/{meter_id}/history")
    async def meter_history(meter_id: str, request: Request, limit: Optional[int] = None):
        owner = require_user(request)
        return {"history": await _call(meters.history, owner, meter_id, limit)}

    @router.post("/api/meters/{meter_id}/webhook-token")
    async def meter_token(meter_id: str, request: Request, body: Optional[dict] = None):
        """{on: true} (default) = a new token (the old URL stops working); {on: false} = webhook off.
        Human only: the agent never sees or mints a meter's token."""
        owner = require_user(request)
        if _source(request) != "user":
            raise HTTPException(403, "Only you can create a meter's webhook URL")
        on = (body or {}).get("on", True) is not False
        out = await _call(meters.set_token, owner, meter_id, on=on)
        return _webhook_url(request, out)

    @router.post("/api/meters/{meter_id}/webhook/{token}")
    async def meter_webhook(meter_id: str, token: str, request: Request):
        """Path token is the credential (session-exempt); body = the new value."""
        raw = b""
        async for chunk in request.stream():
            raw += chunk
            if len(raw) > ENTITY_METER_WEBHOOK_MAX_BYTES:
                raise HTTPException(413, "Body too large")
        value, note = _webhook_value(raw, request.headers.get("content-type"))
        out = await _call(meters.webhook_record, meter_id, token, value, note)
        return {"ok": True, "value": out["value"], "due": out["due"]}

    return router
