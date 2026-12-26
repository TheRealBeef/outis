"""Speech packs (admin download) and the files browsers load from this server."""
import asyncio
import mimetypes

from fastapi import APIRouter, HTTPException, Request
from fastapi.responses import FileResponse

from core.deps import require_authenticated_request as require_user
from core.middleware import require_admin
from src.speech import assets

_TYPES = {".wasm": "application/wasm", ".mjs": "text/javascript", ".js": "text/javascript",
          ".json": "application/json", ".onnx": "application/octet-stream", ".txt": "text/plain"}


def setup_speech_asset_routes():
    router = APIRouter(prefix="/api/speech", tags=["speech"])

    @router.get("/packs")
    async def list_packs(request: Request):
        require_user(request)
        return {"packs": await asyncio.to_thread(assets.status)}

    @router.post("/packs/{pack_id}/download")
    async def download_pack(pack_id: str, request: Request):
        require_admin(request)
        try:
            return assets.start_download(pack_id, owner=getattr(request.state, "current_user", None))
        except assets.PackError as exc:
            raise HTTPException(404, str(exc))

    @router.post("/packs/{pack_id}/cancel")
    async def cancel_pack(pack_id: str, request: Request):
        require_admin(request)
        assets.cancel(pack_id)
        return {"ok": True}

    @router.delete("/packs/{pack_id}")
    async def delete_pack(pack_id: str, request: Request):
        require_admin(request)
        try:
            await asyncio.to_thread(assets.delete, pack_id)
        except assets.PackError as exc:
            raise HTTPException(404, str(exc))
        return {"ok": True}

    @router.api_route("/assets/{rel:path}", methods=["GET", "HEAD"])
    async def get_asset(rel: str, request: Request):
        require_user(request)
        path = await asyncio.to_thread(assets.resolve, rel)
        if path is None:
            raise HTTPException(404, "Not on this server: an admin downloads speech models in Settings > Voice.")
        suffix = path.suffix.lower()
        media = _TYPES.get(suffix) or mimetypes.guess_type(path.name)[0] or "application/octet-stream"
        return FileResponse(path, media_type=media, headers={"Cache-Control": "private, max-age=31536000, immutable"})

    return router
