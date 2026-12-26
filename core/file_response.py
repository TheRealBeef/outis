"""File responses that answer a matching If-None-Match with 304 (Starlette's FileResponse sends an ETag but
never checks it, so every revalidation re-sent the whole file)."""
from __future__ import annotations

import os
from typing import Mapping, Optional

from starlette.requests import Request
from starlette.responses import FileResponse, Response

_NOT_MODIFIED_KEEP = ("etag", "last-modified", "cache-control", "vary", "content-location", "expires")


def _opaque(tag: str) -> str:
    tag = tag.strip()
    return tag[2:] if tag.startswith("W/") else tag


def conditional_file_response(request: Request, path, media_type: Optional[str] = None,
                              headers: Optional[Mapping[str, str]] = None, **kwargs) -> Response:
    """``FileResponse``, or 304 when ``If-None-Match`` names its ETag (weak comparison) or ``*``."""
    resp = FileResponse(path, media_type=media_type, headers=dict(headers or {}), stat_result=os.stat(path),
                        **kwargs)
    wanted = (getattr(request, "headers", None) or {}).get("if-none-match")
    tag = resp.headers.get("etag")
    if wanted and tag:
        tags = {_opaque(t) for t in wanted.split(",")}
        if "*" in tags or _opaque(tag) in tags:
            return Response(status_code=304,
                            headers={k: v for k, v in resp.headers.items() if k in _NOT_MODIFIED_KEEP})
    return resp
