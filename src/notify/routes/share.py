""""Share to Outis" from phone apps.

``POST /share``: auth-exempt; handler checks cookie, stores nothing signed out.
``POST /api/share``: native clients; ``{ok, id}``, 400 empty, 413 too large.
"""
import asyncio
import logging
from urllib.parse import quote

from fastapi import APIRouter, Depends, HTTPException, Request
from fastapi.responses import FileResponse, RedirectResponse

from src.notify import share_inbox
from src.vault import history as vault_history
from core.deps import get_current_user
from src.constants import FILE_SANDBOX_CSP, SHARE_MAX_FILES, SHARE_MAX_TOTAL_BYTES

logger = logging.getLogger(__name__)

def _redirect(request: Request, path: str) -> RedirectResponse:
    from core.middleware import with_asgi_root_path
    return RedirectResponse(url=with_asgi_root_path(request.scope, path), status_code=303)


def _signed_in_owner(request: Request):
    """(signed_in, owner) for request past auth middleware."""
    from core.owner_identity import auth_disabled
    if auth_disabled():
        return True, None
    auth = getattr(request.app.state, "auth_manager", None)
    from src.app.routes.auth import session_token
    token = session_token(request)
    if auth is not None and token and auth.validate_token(token):
        return True, auth.get_username_for_token(token)
    return False, None


def setup_share_routes():
    router = APIRouter(tags=["share"], dependencies=[Depends(vault_history.as_user)])

    @router.post("/share")
    async def receive_share(request: Request):
        signed_in, owner = _signed_in_owner(request)
        if not signed_in:
            return _redirect(request, "/login?notice=share")
        length = request.headers.get("content-length")
        try:
            if length is None:
                raise share_inbox.ShareError("The share had no size")
            if int(length) > SHARE_MAX_TOTAL_BYTES + 1_000_000:
                raise share_inbox.ShareTooLarge("The shared files are too large")
            form = await request.form(max_files=SHARE_MAX_FILES * 2, max_fields=20)
            files = []
            for item in form.getlist("files"):
                if hasattr(item, "read"):
                    data = await item.read()
                    files.append((item.filename or "", item.content_type or "", data))
            fields = {k: (form.get(k) if isinstance(form.get(k), str) else "") for k in ("title", "text", "url")}
            share_id = await asyncio.to_thread(share_inbox.accept, owner, files=files, **fields)
        # Code in URL, not text (no injection)
        except share_inbox.ShareTooLarge:
            return _redirect(request, "/?share_error=too_large")
        except share_inbox.ShareError as exc:
            return _redirect(request, "/?share_error=" + ("empty" if isinstance(exc, share_inbox.ShareEmpty)
                                                          else "unreadable"))
        except ValueError:
            return _redirect(request, "/?share_error=unreadable")
        return _redirect(request, "/?share=" + quote(share_id))

    @router.post("/api/share")
    async def receive_share_api(request: Request):
        import base64
        import binascii
        from fastapi.responses import JSONResponse

        def _fail(status: int, error: str):
            return JSONResponse(status_code=status, content={"ok": False, "error": error, "detail": error})

        owner = get_current_user(request)
        length = request.headers.get("content-length")
        try:
            if length is not None and int(length) > SHARE_MAX_TOTAL_BYTES * 4 // 3 + 1_000_000:
                raise share_inbox.ShareTooLarge("The shared files are too large")
            files, fields = [], {"title": "", "text": "", "url": ""}
            ctype = (request.headers.get("content-type") or "").split(";")[0].strip().lower()
            if ctype == "application/json":
                body = await request.json()
                if not isinstance(body, dict):
                    raise share_inbox.ShareError("The share must be a JSON object")
                fields = {k: (body.get(k) if isinstance(body.get(k), str) else "") for k in fields}
                raw = body.get("files") or []
                if not isinstance(raw, list) or len(raw) > SHARE_MAX_FILES * 2:
                    raise share_inbox.ShareError("files must be a list")
                for item in raw:
                    if not isinstance(item, dict):
                        raise share_inbox.ShareError("Each file must be an object")
                    try:
                        data = base64.b64decode(str(item.get("data") or ""), validate=True)
                    except (binascii.Error, ValueError):
                        raise share_inbox.ShareError("A file's data is not base64") from None
                    files.append((str(item.get("name") or ""), str(item.get("content_type") or ""), data))
            else:
                form = await request.form(max_files=SHARE_MAX_FILES * 2, max_fields=20)
                for item in form.getlist("files"):
                    if hasattr(item, "read"):
                        files.append((item.filename or "", item.content_type or "", await item.read()))
                fields = {k: (form.get(k) if isinstance(form.get(k), str) else "") for k in fields}
            share_id = await asyncio.to_thread(share_inbox.accept, owner, files=files, **fields)
        except share_inbox.ShareTooLarge as exc:
            return _fail(413, str(exc) or "The shared files are too large")
        except share_inbox.ShareEmpty as exc:
            return _fail(400, str(exc) or "Nothing was shared")
        except (share_inbox.ShareError, ValueError) as exc:
            return _fail(400, str(exc) or "The share could not be read")
        return {"ok": True, "id": share_id}

    @router.get("/api/share/{share_id}")
    async def get_share(request: Request, share_id: str):
        share = share_inbox.get(get_current_user(request), share_id)
        if share is None:
            raise HTTPException(404, "This share has expired")
        return share

    @router.get("/api/share/{share_id}/files/{index}")
    async def get_share_file(request: Request, share_id: str, index: int):
        found = share_inbox.file_for(get_current_user(request), share_id, index)
        if found is None:
            raise HTTPException(404, "Not found")
        path, name, ctype = found
        return FileResponse(path, media_type=ctype, filename=name,
                            headers={"Cache-Control": "no-store", "X-Content-Type-Options": "nosniff",
                                     "Content-Security-Policy": FILE_SANDBOX_CSP})

    @router.post("/api/share/{share_id}/notebook")
    async def save_share(request: Request, share_id: str):
        try:
            page = await asyncio.to_thread(share_inbox.save_to_notebook, get_current_user(request), share_id)
        except share_inbox.ShareError as exc:
            raise HTTPException(400, str(exc))
        return {"page": {"id": page.get("id"), "path": page.get("path"), "title": page.get("title")}}

    @router.delete("/api/share/{share_id}")
    async def discard_share(request: Request, share_id: str):
        return {"ok": share_inbox.discard(get_current_user(request), share_id)}

    return router
