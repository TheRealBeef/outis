"""The one reader of a route's JSON object body.

Malformed JSON or a non-object -> 400. ``required=False``: no body (or ``null``) -> ``{}``; a body that
is there but bad still gets 400, never a silent ``{}``.
"""
from __future__ import annotations

from typing import Any, Dict

from core.jsonutil import clean_text

NOT_JSON = "Body must be valid JSON"
NOT_OBJECT = "Body must be a JSON object"


async def _blank(request) -> bool:
    """True when the request carried no body bytes (fakes without ``body()`` count as blank)."""
    read = getattr(request, "body", None)
    if not callable(read):
        return True
    try:
        raw = await read()
    except Exception:
        return False
    return not bytes(raw or b"").strip()


async def json_object(request, *, required: bool = True, not_json: str = NOT_JSON,
                      not_object: str = NOT_OBJECT) -> Dict[str, Any]:
    """Request body as a dict. 400 on malformed JSON / non-object; ``required=False`` allows no body.
    ``not_json`` / ``not_object``: a route's own wording for the two refusals."""
    from fastapi import HTTPException
    try:
        data = await request.json()
    except Exception:
        if not required and await _blank(request):
            return {}
        raise HTTPException(400, not_json)
    if data is None and not required:
        return {}
    if not isinstance(data, dict):
        raise HTTPException(400, not_object)
    return clean_text(data)
