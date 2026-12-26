"""JSON Canvas routes (src/vault/canvas.py): read, create, hash-conditional save."""
from typing import Any, Dict, Optional

from fastapi import APIRouter, Depends, Request
from fastapi.responses import JSONResponse
from pydantic import BaseModel

from core.deps import owner_of
from src.vault import canvas as vault_canvas
from src.vault import history as vault_history
from src.vault import store as vault_store
from src.vault.routes.vault import _announce_writes, _vault_error


class CanvasCreate(BaseModel):
    folder: Optional[str] = None
    title: str = "Untitled canvas"
    canvas: Optional[Dict[str, Any]] = None


class CanvasSave(BaseModel):
    path: str
    hash: str
    canvas: Dict[str, Any]


def setup_canvas_routes():
    router = APIRouter(prefix="/api/vault/canvas", tags=["vault"],
                       dependencies=[Depends(vault_history.as_user), Depends(_announce_writes)])

    @router.get("")
    def get_canvas(request: Request, path: str):
        try:
            return vault_canvas.read(owner_of(request), path)
        except vault_store.VaultError as exc:
            raise _vault_error(exc)

    @router.get("/list")
    def get_list(request: Request):
        return {"items": vault_canvas.list_canvases(owner_of(request))}

    @router.post("")
    def post_canvas(request: Request, body: CanvasCreate):
        try:
            return vault_canvas.create(owner_of(request), body.folder, body.title, body.canvas)
        except vault_store.VaultError as exc:
            raise _vault_error(exc)

    @router.put("")
    def put_canvas(request: Request, body: CanvasSave):
        try:
            return vault_canvas.save(owner_of(request), body.path, body.canvas, base_hash=body.hash)
        except vault_store.VaultConflict as exc:
            return JSONResponse(status_code=409, content={"detail": str(exc), "disk": getattr(exc, "note", None)})
        except vault_store.VaultError as exc:
            raise _vault_error(exc)

    return router

