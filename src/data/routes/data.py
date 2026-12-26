"""Settings > Data routes.

Admin only; never tool loopback or API token.
"""
from __future__ import annotations

import asyncio
import logging
import os
import uuid
from typing import Any, Dict, Optional

from fastapi import APIRouter, HTTPException, Request
from fastapi.responses import FileResponse

from core.middleware import require_admin
from src.data import (
    archive as data_archive, backup_schedule as data_backup_schedule, backups as data_backups,
    maintenance as data_maintenance, registry as data_registry, reset as data_reset,
)
from core.deps import get_current_user
from core.request_body import json_object

logger = logging.getLogger(__name__)


def _gate(request: Request) -> Optional[str]:
    require_admin(request)
    from core.deps import require_human
    require_human(request, message="Only you can export, import or reset data, from Settings > Data.")
    return get_current_user(request)


async def _body(request: Request) -> Dict[str, Any]:
    ctype = str(request.headers.get("content-type") or "").split(";")[0].strip().lower()
    if ctype != "application/json":
        return {}
    return await json_object(request, required=False)


def _passphrase(body: Dict[str, Any]) -> Optional[str]:
    value = body.get("passphrase")
    if value is None or value == "":
        return None
    if not isinstance(value, str) or len(value) < 8 or len(value) > 1024:
        raise HTTPException(400, "The passphrase must be 8 to 1024 characters.")
    return value


def _area_ids(body: Dict[str, Any]) -> list:
    ids = body.get("areas")
    if ids is None:
        return data_registry.default_export_ids()
    if not isinstance(ids, list) or not all(isinstance(i, str) for i in ids):
        raise HTTPException(400, "areas must be a list of area ids")
    unknown = [i for i in ids if i not in data_registry.AREA_IDS]
    if unknown:
        raise HTTPException(400, f"Unknown area: {unknown[0]}")
    if not ids:
        raise HTTPException(400, "Pick at least one area.")
    return ids


def _source_path(source: Any) -> str:
    if not isinstance(source, dict):
        raise HTTPException(400, "source must be {upload: id} or {backup: id}")
    try:
        if source.get("upload"):
            return str(data_backups.upload_path(str(source["upload"])))
        if source.get("backup"):
            return str(data_backups.path_for(str(source["backup"])))
    except FileNotFoundError:
        raise HTTPException(404, "That file is gone; upload it again.")
    raise HTTPException(400, "source must be {upload: id} or {backup: id}")


def _start(kind: str, fn, user: Optional[str] = None) -> Dict[str, Any]:
    busy = data_backups.job_status()
    if busy["running"]:
        raise HTTPException(409, f"A {busy['job']['kind']} is already running.")
    key = _status_start(kind, user)
    try:
        return data_backups.start_job(kind, _followed(kind, fn, key, user))
    except data_backups.JobBusy as exc:
        _status_end(key, "failed", str(exc))
        raise HTTPException(409, str(exc))


def _status_start(kind: str, user: Optional[str]) -> Optional[str]:
    """Running-list record of an export / backup / import (src/app/status.py in-memory jobs)."""
    from src.constants import DATA_JOB_STATUS, DATA_JOB_TITLES
    if kind not in DATA_JOB_STATUS:
        return None
    status_kind, base = DATA_JOB_STATUS[kind]
    try:
        from src.app import status
        return status.job_start(status_kind, uuid.uuid4().hex[:12], user, title=DATA_JOB_TITLES[kind], base=base,
                                href="#open=settings&page=data")
    except Exception:
        logger.debug("data job status record not started", exc_info=True)
        return None


def _status_end(key: Optional[str], state: str, detail: str = "") -> None:
    if not key:
        return
    try:
        from src.app import status
        status.job_end(key, state, detail)
    except Exception:
        logger.debug("data job status record not ended", exc_info=True)


def _followed(kind: str, fn, key: Optional[str], user: Optional[str]):
    """``fn`` with its steps and end on the status record; a reset (no record) pings ``status`` on each step."""
    def run(say):
        from src.app import status

        def step(text):
            say(text)
            if key:
                status.job_step(key, str(text), count=False)
            else:
                status.changed(user or "", what=f"data_{kind}")
        try:
            out = fn(step)
        except Exception as exc:
            from core.disk_full import message_for
            _status_end(key, "failed", message_for(exc))
            if not key:
                status.changed(user or "", what=f"data_{kind}")
            raise
        _status_end(key, "done")
        if not key:
            status.changed(user or "", what=f"data_{kind}")
        return out
    return run


def setup_data_routes(*, session_manager=None, preset_manager=None, skills_manager=None,
                      automation_scheduler=None) -> APIRouter:
    data_reset.configure(session_manager=session_manager, preset_manager=preset_manager,
                         skills_manager=skills_manager, automation_scheduler=automation_scheduler)
    router = APIRouter(prefix="/api/data", tags=["data"])

    @router.get("")
    async def data_overview(request: Request):
        user = _gate(request)
        await asyncio.to_thread(data_backups.prune_uploads)
        return {
            "areas": data_registry.describe(),
            "backups": await asyncio.to_thread(data_backups.list_backups),
            "storage": await asyncio.to_thread(data_backups.storage),
            "reset": await asyncio.to_thread(data_reset.preflight),
            "maintenance": data_maintenance.status(),
            "interrupted": await asyncio.to_thread(data_reset.interrupted_notice),
            "knowledge_migration": await asyncio.to_thread(_migration_status),
            "schedule": await asyncio.to_thread(_schedule, user),
            **data_backups.job_status(),
        }

    def _migration_status() -> Dict[str, Any]:
        from src.data import knowledge_migration as migrate
        out = migrate.status()
        try:
            out["pending"] = migrate.pending()
        except Exception:
            out["pending"] = False
        return out

    def _schedule(user: Optional[str]) -> Dict[str, Any]:
        """Scheduled backups card."""
        out = data_backup_schedule.public_config()
        try:
            data_backup_schedule.folder()
            out["folder_error"] = ""
        except data_backup_schedule.FolderMissing as exc:
            out["folder_error"] = str(exc)
        out["automation"] = data_backup_schedule.automation_info(user)
        out["can_set_up"] = out["automation"] is None and bool(user) and automation_scheduler is not None
        return out

    @router.post("/schedule/set-up")
    async def data_schedule_set_up(request: Request):
        """Seed built-in automations (idempotent)."""
        user = _gate(request)
        if not user or automation_scheduler is None:
            raise HTTPException(400, "Scheduled backups need a signed-in account.")
        await automation_scheduler.ensure_defaults(user)
        out = await asyncio.to_thread(_schedule, user)
        if out.get("automation") is None:
            raise HTTPException(409, "The Data Backup automation could not be added for this account.")
        return out

    @router.post("/schedule")
    async def data_schedule(request: Request):
        user = _gate(request)
        body = await _body(request)
        passphrase = body.get("passphrase")
        if passphrase is not None and not isinstance(passphrase, str):
            raise HTTPException(400, "The passphrase must be text.")
        folder = body.get("folder")
        if folder is not None and not isinstance(folder, str):
            raise HTTPException(400, "folder must be text")
        try:
            await asyncio.to_thread(
                data_backup_schedule.save_config, folder=folder, keep=body.get("keep"),
                include_vectors=body.get("include_vectors"), passphrase=passphrase or None,
                clear_passphrase=body.get("clear_passphrase") is True, max_gb=body.get("max_gb"))
        except ValueError as exc:
            raise HTTPException(400, str(exc))
        return await asyncio.to_thread(_schedule, user)

    @router.get("/job")
    async def data_job(request: Request):
        _gate(request)
        return data_backups.job_status()

    @router.post("/export")
    async def data_export(request: Request):
        user = _gate(request)
        body = await _body(request)
        ids, passphrase = _area_ids(body), _passphrase(body)
        return _start("export", lambda say: data_backups.create("export", area_ids=ids, user=user,
                                                                passphrase=passphrase, progress=say), user)

    @router.post("/backups")
    async def data_backup(request: Request):
        user = _gate(request)
        opts = data_backup_schedule.full_backup_options(_passphrase(await _body(request)))
        return _start("backup", lambda say: data_reset.make_backup(user=user, say=say, **opts), user)

    @router.get("/backups/{backup_id}")
    async def data_download(backup_id: str, request: Request):
        _gate(request)
        try:
            path = data_backups.path_for(backup_id)
        except FileNotFoundError:
            raise HTTPException(404, "No such backup")
        return FileResponse(str(path), media_type="application/zip", filename=path.name)

    @router.post("/backups/prune")
    async def data_prune(request: Request):
        _gate(request)
        removed = await asyncio.to_thread(data_backups.prune)
        return {"removed": removed, "storage": await asyncio.to_thread(data_backups.storage)}

    @router.delete("/purge-copies/{copy_id}")
    async def data_purge_copy_delete(copy_id: str, request: Request):
        _gate(request)
        try:
            await asyncio.to_thread(data_backups.delete_purge_copy, copy_id)
        except FileNotFoundError:
            raise HTTPException(404, "No such copy")
        return {"deleted": copy_id}

    @router.delete("/backups/{backup_id}")
    async def data_delete(backup_id: str, request: Request):
        _gate(request)
        try:
            await asyncio.to_thread(data_backups.delete, backup_id)
        except FileNotFoundError:
            raise HTTPException(404, "No such backup")
        return {"deleted": backup_id}

    @router.post("/import/upload")
    async def data_upload(request: Request):
        _gate(request)
        from src.constants import DATA_UPLOAD_MAX_BYTES
        length = request.headers.get("content-length")
        if length and length.isdigit() and int(length) > DATA_UPLOAD_MAX_BYTES:
            raise HTTPException(413, "The file is too large.")
        upload_id, path = data_backups.new_upload()
        size = 0
        fd = os.open(path, os.O_WRONLY | os.O_CREAT | os.O_TRUNC, 0o600)
        try:
            with os.fdopen(fd, "wb") as out:
                async for chunk in request.stream():
                    size += len(chunk)
                    if size > DATA_UPLOAD_MAX_BYTES:
                        raise HTTPException(413, "The file is too large.")
                    await asyncio.to_thread(out.write, chunk)
            if not size:
                raise HTTPException(400, "The upload is empty.")
            prev = await asyncio.to_thread(_preview, str(path), None)
        except BaseException:
            try:
                os.remove(path)
            except OSError:
                pass
            raise
        return {"upload": upload_id, "name": request.headers.get("x-file-name", "")[:200], "preview": prev}

    def _preview(path: str, passphrase: Optional[str]) -> Dict[str, Any]:
        try:
            with data_archive.Archive(path) as arc:
                return data_archive.preview(arc, passphrase=passphrase)
        except data_archive.ArchiveError as exc:
            raise HTTPException(400, str(exc))

    @router.post("/import/preview")
    async def data_import_preview(request: Request):
        _gate(request)
        body = await _body(request)
        return await asyncio.to_thread(_preview, _source_path(body.get("source")), _passphrase(body))

    @router.post("/import")
    async def data_import(request: Request):
        user = _gate(request)
        body = await _body(request)
        path = _source_path(body.get("source"))
        passphrase = _passphrase(body)
        if body.get("dry_run"):
            return {"dry_run": True, "preview": await asyncio.to_thread(_preview, path, passphrase)}
        ids = _area_ids(body)
        modes = body.get("modes") if isinstance(body.get("modes"), dict) else {}
        bad = [m for m in modes.values() if m not in data_archive.MODES]
        if bad:
            raise HTTPException(400, "modes must be replace or merge")
        name = str(body.get("name") or "")[:80]
        uploaded = bool((body.get("source") or {}).get("upload"))

        def run(say):
            out = data_reset.run_import(path, user=user, area_ids=ids, modes=modes, passphrase=passphrase,
                                        name=name, say=say)
            if uploaded:
                try:
                    os.remove(path)
                except OSError:
                    pass
            return out
        return _start("import", run, user)

    @router.get("/knowledge-migration")
    async def knowledge_migration_status(request: Request):
        _gate(request)
        from src.data import knowledge_migration as migrate
        found = await asyncio.to_thread(migrate.scan)
        return {**migrate.status(), "pending": migrate.pending(found),
                "left": {k: (len(v) if isinstance(v, (list, dict)) else v) for k, v in found.items()}}

    @router.post("/knowledge-migration/plan")
    async def knowledge_migration_plan(request: Request):
        _gate(request)
        from src.data import knowledge_migration as migrate
        try:
            state = await migrate.plan(state=migrate.load_state())
        except Exception as exc:
            raise HTTPException(409, f"Plan failed: {exc}")
        return {"counts": state.get("counts") or {}, "memories": state["plan"]["memories"]}

    @router.post("/knowledge-migration/apply")
    async def knowledge_migration_apply(request: Request):
        _gate(request)
        from src.data import knowledge_migration as migrate
        try:
            state = await migrate.apply()
        except migrate.MigrationError as exc:
            raise HTTPException(409, str(exc))
        return migrate.status() | {"status": state.get("status")}

    @router.post("/reset")
    async def data_reset_route(request: Request):
        user = _gate(request)
        body = await _body(request)
        if body.get("confirm") is not True:
            raise HTTPException(400, "Confirm the reset in the Reset data popup.")
        pre = await asyncio.to_thread(data_reset.preflight)
        if pre["blocked"]:
            raise HTTPException(409, " ".join(pre["blocked"]))
        backup_id = str(body.get("backup") or "") or None
        opts = data_backup_schedule.full_backup_options(_passphrase(body))
        return _start("reset", lambda say: data_reset.run_reset(user=user, backup_id=backup_id, say=say, **opts),
                      user)

    return router
