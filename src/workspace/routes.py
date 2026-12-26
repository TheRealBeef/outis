"""Workspace API: tool workspace folder.

Workspace window file routes. Signed-in user only; API tokens and tool loopback refused.
"""
import asyncio
import os
from typing import Any, Dict, List, Optional
from urllib.parse import quote

from fastapi import APIRouter, File, Form, Request, HTTPException, Query, UploadFile
from fastapi.responses import StreamingResponse

from src import constants as C
from core.deps import get_current_user
from src.trust.security import owner_is_admin_or_single_user
from core.request_body import json_object

_MAX_BROWSE_DIRS = 500


def setup_workspace_routes():
    router = APIRouter(prefix="/api/workspace", tags=["workspace"])

    @router.get("/browse")
    def browse(request: Request, path: str = Query(default="")):
        """List subdirectories of `path`. Admin only: maps host filesystem."""
        owner = get_current_user(request)
        if not owner_is_admin_or_single_user(owner):
            raise HTTPException(status_code=403, detail="Workspace browsing is admin-only")

        target = os.path.realpath(os.path.expanduser(path.strip() or "~"))
        if not os.path.isdir(target):
            target = os.path.realpath(os.path.expanduser("~"))

        dirs = []
        try:
            with os.scandir(target) as it:
                for entry in it:
                    try:
                        if entry.is_dir(follow_symlinks=False) and not entry.name.startswith("."):
                            dirs.append({"name": entry.name, "path": os.path.join(target, entry.name)})
                    except OSError:
                        continue
        except (PermissionError, OSError):
            dirs = []

        dirs_sorted = sorted(dirs, key=lambda d: d["name"].lower())
        truncated = len(dirs_sorted) > _MAX_BROWSE_DIRS
        parent = os.path.dirname(target)
        from src.tools.execution import vet_workspace
        return {
            "path": target,
            "parent": parent if parent and parent != target else None,
            "dirs": dirs_sorted[:_MAX_BROWSE_DIRS],
            "truncated": truncated,
            "selectable": vet_workspace(target) is not None,
        }

    @router.get("/vet")
    def vet(request: Request, path: str = Query(default="")):
        """Validate workspace path without binding; returns canonical path. Admin only."""
        owner = get_current_user(request)
        if not owner_is_admin_or_single_user(owner):
            raise HTTPException(status_code=403, detail="Workspace selection is admin-only")
        from src.tools.execution import vet_workspace
        resolved = vet_workspace(path)
        return {"ok": resolved is not None, "path": resolved}

    @router.get("/default")
    def default_workspace(request: Request):
        """Explicitly configured backend workspace, if usable."""
        owner = get_current_user(request)
        if not owner_is_admin_or_single_user(owner):
            raise HTTPException(status_code=403, detail="Workspace default is admin-only")

        configured = os.environ.get("OUTIS_WORKSPACE_DEFAULT", "").strip()
        if not configured:
            return {"ok": False, "path": None}

        from src.tools.execution import vet_workspace
        from src.workspace.paths import backend_workspace_path

        resolved = vet_workspace(backend_workspace_path(configured))
        return {"ok": resolved is not None, "path": resolved}

    _register_file_routes(router)
    return router


# ── workspace files ───────────────────────────────────────────────────────

def _files_owner(request: Request) -> str:
    from core.deps import effective_user, require_human, require_user
    require_user(request)
    require_human(request, message="Tool requests cannot use the workspace file routes.")
    return effective_user(request) or ""


def _fail(exc: Exception) -> HTTPException:
    return HTTPException(getattr(exc, "status", 400), str(exc))


async def _call(fn, *args, **kwargs):
    from src.workspace import files as wf
    try:
        return await asyncio.to_thread(fn, *args, **kwargs)
    except wf.WorkspaceError as exc:
        raise _fail(exc)


async def _root(request: Request, owner: str, session_id: Optional[str], root: Optional[str]):
    from src.workspace import files as wf
    return await _call(wf.resolve_root, owner, session_id=session_id or None, root=root or None)


def _paths(data: Dict[str, Any]) -> List[str]:
    raw = data.get("paths")
    if isinstance(raw, str):
        raw = [raw]
    return [str(p) for p in (raw or []) if isinstance(p, (str, int))][:5000]


def _disposition(kind: str, name: str) -> str:
    quoted = quote(name)
    return kind + (f"; filename*=utf-8''{quoted}" if quoted != name else f'; filename="{name}"')


def _register_file_routes(router: APIRouter) -> None:
    from src.workspace import files as wf, space

    def _writable(r):
        try:
            wf.require_writable(r)
        except wf.WorkspaceError as exc:
            raise _fail(exc)

    def _changed(owner: str, r, out):
        space.forget(r.path)
        wf.notify_changed(owner, root=r)
        return out

    @router.get("/files/list")
    async def files_list(request: Request, path: str = "", session_id: Optional[str] = None,
                         root: Optional[str] = None, chat_id: Optional[str] = None, hidden: bool = False):
        owner = _files_owner(request)
        r = await _root(request, owner, session_id, root)
        from src.trust import security as trust_security
        admin = trust_security.owner_is_admin_or_single_user(owner)
        out = await _call(wf.list_dir, owner, r, path, hidden=bool(hidden and admin))
        out["hidden_allowed"] = admin
        if chat_id:
            out["chat_same_root"] = await _call(wf.same_root, owner, r, chat_id)
        return out

    @router.get("/files/find")
    async def files_find(request: Request, q: str = "", session_id: Optional[str] = None, root: Optional[str] = None,
                         under: str = "", kind: str = "", days: Optional[int] = Query(None, ge=0, le=C.WORKSPACE_FIND_DAYS_MAX)):
        """Find (file browser find box): whole root or ``under`` one folder; ``kind`` / ``days`` filters."""
        owner = _files_owner(request)
        r = await _root(request, owner, session_id, root)
        return await _call(wf.find, owner, r, q, under=under, kind=kind, days=days)

    @router.get("/files/shell-dir")
    async def files_shell_dir(request: Request, path: str = "", session_id: Optional[str] = None,
                              root: Optional[str] = None):
        """Sandbox path of a folder for the terminal (admin, like /api/shell/exec)."""
        from src.sandbox.routes.shell import _require_admin
        _require_admin(request)
        owner = _files_owner(request)
        r = await _root(request, owner, session_id, root)
        return await _call(wf.shell_dir, r, path)

    @router.get("/files/tree")
    async def files_tree(request: Request, session_id: Optional[str] = None, root: Optional[str] = None,
                         path: Optional[str] = None):
        """Whole folder list; with ``path``  only that folder's sub-folders."""
        owner = _files_owner(request)
        r = await _root(request, owner, session_id, root)
        if path is not None:
            return await _call(wf.tree_children, r, path)
        return await _call(wf.tree, r)

    @router.get("/files/places")
    async def files_places(request: Request, session_id: Optional[str] = None, root: Optional[str] = None):
        """Sidebar Places (this chat's own folder, Shared, Projects)."""
        owner = _files_owner(request)
        r = await _root(request, owner, session_id, root)
        return await _call(wf.places, owner, r)

    @router.get("/files/space")
    async def files_space(request: Request, path: str = "", view: str = "tree", hidden: bool = False,
                          months: int = Query(0, ge=0, le=C.WORKSPACE_SPACE_MONTHS_MAX), fresh: bool = False,
                          session_id: Optional[str] = None, root: Optional[str] = None):
        """What takes space under ``path``: ``view`` tree (sizes by folder) | files (biggest, unchanged for
        ``months``); ``fresh`` measures again."""
        owner = _files_owner(request)
        r = await _root(request, owner, session_id, root)
        from src.trust import security as trust_security
        return await _call(space.view, owner, r, path, files=view == "files", months=months, fresh=fresh,
                           hidden=bool(hidden and trust_security.owner_is_admin_or_single_user(owner)))

    @router.get("/files/preview")
    async def files_preview(request: Request, path: str, session_id: Optional[str] = None,
                            root: Optional[str] = None):
        owner = _files_owner(request)
        r = await _root(request, owner, session_id, root)
        return await _call(wf.preview, owner, r, path)

    @router.get("/files/file")
    async def files_file(request: Request, path: str, download: bool = False,
                         session_id: Optional[str] = None, root: Optional[str] = None):
        """One file. Images, PDFs inline; text as text/plain; rest downloads
        (nothing runs in app origin).
        """
        owner = _files_owner(request)
        r = await _root(request, owner, session_id, root)
        fh, size, file, _rel = await _call(wf.open_file, r, path)
        from src.projects.store import file_kind, mime_of
        kind = file_kind(file.name)
        ext = file.suffix.lower()
        media = "application/octet-stream"
        inline = False
        if not download and kind in ("image", "pdf") and ext != ".svg":
            media, inline = mime_of(file), True
        elif not download and kind == "text" and ext not in (".html", ".htm", ".svg", ".xml"):
            media, inline = "text/plain; charset=utf-8", True
        return StreamingResponse(wf.iter_handle(fh, size), media_type=media, headers={
            "Content-Length": str(size),
            "Content-Disposition": _disposition("inline" if inline else "attachment", file.name),
            "X-Content-Type-Options": "nosniff", "Cache-Control": "no-store",
            "Content-Security-Policy": "sandbox; default-src 'none'"})

    @router.get("/files/media")
    async def files_media(request: Request, ref: str, session_id: Optional[str] = None):
        """A picture / video / audio shown in a chat (src/workspace/media.py); seekable."""
        from fastapi.responses import Response
        from src.workspace import media as wm
        owner = _files_owner(request)
        ref = wm.clean_ref(ref)
        wiki = await _call(wm.wiki_path, owner, ref)
        if wiki is not None:
            from core.file_response import conditional_file_response
            from src.vault import extras as vault_extras
            from src.vault.store import VaultError
            await _call(wm.require_media, wiki)
            try:
                path, _served = await asyncio.to_thread(vault_extras.file_for, owner or None, wiki)
            except VaultError as exc:
                raise HTTPException(getattr(exc, "status", 404), str(exc))
            media, headers = wm.headers_for(path.name)
            return conditional_file_response(request, path, media, headers)
        fh, size, file = await _call(wm.open_media, owner, ref, session_id)
        media, headers = wm.headers_for(file.name)
        headers["Accept-Ranges"] = "bytes"
        try:
            span = wm.byte_range(request.headers.get("range"), size)
        except ValueError:
            fh.close()
            return Response(status_code=416, headers={"Content-Range": f"bytes */{size}"})
        first, last = span or (0, size - 1)
        headers["Content-Length"] = str(last - first + 1)
        if span:
            headers["Content-Range"] = f"bytes {first}-{last}/{size}"
        return StreamingResponse(wm.iter_range(fh, first, last), status_code=206 if span else 200,
                                 media_type=media, headers=headers)

    @router.get("/files/thumb")
    async def files_thumb(request: Request, path: str, size: Optional[int] = None,
                          session_id: Optional[str] = None, root: Optional[str] = None):
        """Grid thumbnail of an image / a PDF's first page (cached per version)."""
        from fastapi.responses import Response
        owner = _files_owner(request)
        r = await _root(request, owner, session_id, root)
        body, media = await _call(wf.thumb, r, path, size)
        return Response(body, media_type=media, headers={
            "X-Content-Type-Options": "nosniff", "Cache-Control": "private, max-age=300",
            "Content-Security-Policy": "sandbox; default-src 'none'"})

    @router.get("/files/trash")
    async def files_trash(request: Request, session_id: Optional[str] = None, root: Optional[str] = None):
        """in-window Trash: items deleted from this root."""
        owner = _files_owner(request)
        r = await _root(request, owner, session_id, root)
        return await _call(wf.trash_items, owner, r)

    @router.post("/files/trash/restore")
    async def files_trash_restore(request: Request):
        """Put Trash items ``ids`` of this root back."""
        owner = _files_owner(request)
        data = await json_object(request, required=False)
        r = await _root(request, owner, data.get("session_id"), data.get("root"))
        _writable(r)
        ids = _ids(data)
        return _changed(owner, r, await _call(wf.trash_restore_here, owner, r, ids))

    @router.post("/files/trash/purge")
    async def files_trash_purge(request: Request):
        """Delete Trash items ``ids`` of this root forever."""
        owner = _files_owner(request)
        data = await json_object(request, required=False)
        r = await _root(request, owner, data.get("session_id"), data.get("root"))
        _writable(r)
        return await _call(wf.trash_purge_here, owner, r, _ids(data))

    def _ids(data: Dict[str, Any]) -> List[str]:
        raw = data.get("ids")
        if isinstance(raw, str):
            raw = [raw]
        ids = [str(i) for i in (raw or []) if isinstance(i, str)][:5000]
        if not ids:
            raise HTTPException(400, "ids is required")
        return ids

    @router.get("/files/zip")
    async def files_zip(request: Request, path: str = "", session_id: Optional[str] = None,
                        root: Optional[str] = None, paths: Optional[List[str]] = Query(None)):
        """Folder (default: whole workspace) as streamed zip; ``paths`` = several items in one zip."""
        owner = _files_owner(request)
        r = await _root(request, owner, session_id, root)
        if paths:
            members, name = await _call(wf.zip_selection, r, paths[:C.WORKSPACE_ZIP_DOWNLOAD_MAX_FILES])
        else:
            members, name = await _call(wf.zip_members, r, path)
        return StreamingResponse(wf.iter_zip(members), media_type="application/zip", headers={
            "Content-Disposition": _disposition("attachment", f"{name}.zip"),
            "X-Content-Type-Options": "nosniff", "Cache-Control": "no-store"})

    @router.post("/files/upload")
    async def files_upload(request: Request, files: List[UploadFile] = File(...),
                           paths: Optional[List[str]] = Form(None), folder: Optional[str] = Form(None),
                           session_id: Optional[str] = Form(None), root: Optional[str] = Form(None),
                           outside: bool = Form(False), unzip: bool = Form(True),
                           chat_folder: bool = Form(False), chat_id: Optional[str] = Form(None)):
        """Upload. ``paths[i]`` = relative path of ``files[i]``; ``outside`` = untrusted."""
        owner = _files_owner(request)
        try:
            r = await _root(request, owner, session_id, root)
            _writable(r)
            target = folder or ""
            if chat_folder:
                if not session_id:
                    raise HTTPException(400, "chat_folder needs session_id")
                if r.kind == "project":
                    target = await _call(wf.chat_folder, owner, r, session_id, base=C.WORKSPACE_UPLOADS_FOLDER)
                else:
                    target = await _call(wf.chat_folder, owner, r, session_id)
                    target = f"{target}/{C.WORKSPACE_UPLOADS_FOLDER}"
            names = list(paths or [])
            items = [((names[i] if i < len(names) and names[i] else f.filename) or "file", f.file)
                     for i, f in enumerate(files)]
            out = await _call(wf.upload, owner, r, items, folder=target, outside=bool(outside), unzip=bool(unzip))
            _changed(owner, r, out)
            if chat_id and out.get("chip") and not await _call(wf.same_root, owner, r, chat_id):
                out["chip"] = None
            return out
        finally:
            for f in files:
                await f.close()

    @router.post("/files/folder")
    async def files_folder(request: Request):
        owner = _files_owner(request)
        data = await json_object(request, required=False)
        r = await _root(request, owner, data.get("session_id"), data.get("root"))
        _writable(r)
        return _changed(owner, r, await _call(wf.make_folder, r, data.get("path")))

    @router.post("/files/rename")
    async def files_rename(request: Request):
        owner = _files_owner(request)
        data = await json_object(request, required=False)
        r = await _root(request, owner, data.get("session_id"), data.get("root"))
        _writable(r)
        return _changed(owner, r, await _call(wf.rename, owner, r, data.get("path"), data.get("name")))

    @router.post("/files/move")
    async def files_move(request: Request):
        owner = _files_owner(request)
        data = await json_object(request, required=False)
        r = await _root(request, owner, data.get("session_id"), data.get("root"))
        _writable(r)
        mode = await _call(wf.conflict_mode, data.get("on_conflict"))
        await _ask_clashes(r, data, mode)
        return _changed(owner, r, await _call(wf.move_items, owner, r, _paths(data), data.get("to") or "",
                                              "keep_both" if mode == "ask" else mode))

    async def _ask_clashes(r, data, mode):
        """on_conflict=ask: 409 naming the clashes, nothing done."""
        if mode != "ask":
            return
        names = await _call(wf.clashes, r, _paths(data), data.get("to") or "")
        if names:
            raise HTTPException(409, {"message": f"{len(names)} item{'s' if len(names) != 1 else ''} with that name already there.",
                                      "clashes": names[:200]})

    @router.post("/files/copy")
    async def files_copy(request: Request):
        """Copy / duplicate ``paths`` into ``to``; on_conflict keep_both | replace | skip | ask."""
        owner = _files_owner(request)
        data = await json_object(request, required=False)
        r = await _root(request, owner, data.get("session_id"), data.get("root"))
        _writable(r)
        paths = _paths(data)
        if not paths:
            raise HTTPException(400, "paths is required")
        mode = await _call(wf.conflict_mode, data.get("on_conflict"))
        await _ask_clashes(r, data, mode)
        return _changed(owner, r, await _call(wf.copy_items, owner, r, paths, data.get("to") or "",
                                              "keep_both" if mode == "ask" else mode))

    @router.put("/files/text")
    async def files_text(request: Request):
        """Save a text file from the editor. {path, content, base_mtime?, create?}; 409 when changed."""
        owner = _files_owner(request)
        data = await json_object(request, required=False)
        r = await _root(request, owner, data.get("session_id"), data.get("root"))
        _writable(r)
        return _changed(owner, r, await _call(wf.write_text, owner, r, data.get("path"), data.get("content"),
                                              base_mtime=data.get("base_mtime"), create=bool(data.get("create"))))

    @router.post("/files/delete")
    async def files_delete(request: Request):
        """Move to Trash; ``undo`` restores."""
        owner = _files_owner(request)
        data = await json_object(request, required=False)
        r = await _root(request, owner, data.get("session_id"), data.get("root"))
        _writable(r)
        paths = _paths(data)
        if not paths:
            raise HTTPException(400, "paths is required")
        return _changed(owner, r, await _call(wf.trash_paths, owner, r, paths, hidden_rebuildable=True))

    @router.post("/files/undo")
    async def files_undo(request: Request):
        owner = _files_owner(request)
        data = await json_object(request, required=False)
        r = await _root(request, owner, data.get("session_id"), data.get("root"))
        _writable(r)
        steps = data.get("undo") if isinstance(data.get("undo"), list) else []
        return _changed(owner, r, await _call(wf.undo, owner, r, steps))

    @router.get("/files/cleanup")
    async def files_cleanup_preview(request: Request, session_id: Optional[str] = None,
                                    root: Optional[str] = None, days: Optional[int] = Query(None, ge=0, le=3650)):
        owner = _files_owner(request)
        r = await _root(request, owner, session_id, root)
        return await _call(wf.cleanup_preview, owner, r, days=days)

    @router.post("/files/cleanup")
    async def files_cleanup_run(request: Request):
        """Clean up kept ``paths`` from preview (required)."""
        owner = _files_owner(request)
        data = await json_object(request, required=False)
        if not isinstance(data.get("paths"), (list, str)):
            raise HTTPException(400, "paths is required: the preview items to apply")
        r = await _root(request, owner, data.get("session_id"), data.get("root"))
        _writable(r)
        days = data.get("days")
        try:
            days = None if days is None else max(0, min(3650, int(days)))
        except (TypeError, ValueError):
            raise HTTPException(400, "days must be a number")
        return _changed(owner, r, await _call(wf.cleanup_run, owner, r, paths=_paths(data), days=days))

    @router.post("/files/to-library")
    async def files_to_library(request: Request):
        """Add to Library: import, no model."""
        from core.deps import require_privilege
        owner = _files_owner(request)
        require_privilege(request, "can_use_documents")
        data = await json_object(request, required=False)
        r = await _root(request, owner, data.get("session_id"), data.get("root"))
        return await _call(wf.add_to_library, owner, r, _paths(data), session_id=data.get("session_id"))

    @router.post("/files/file-into-library")
    async def files_file_into_library(request: Request):
        """Import, then Organise run on those documents (run card, per-change Undo)."""
        from core.deps import require_privilege
        owner = _files_owner(request)
        require_privilege(request, "can_use_documents")
        data = await json_object(request, required=False)
        r = await _root(request, owner, data.get("session_id"), data.get("root"))
        try:
            return await wf.file_into_library(owner, r, _paths(data), session_id=data.get("session_id"))
        except wf.WorkspaceError as exc:
            raise _fail(exc)

    @router.post("/files/ask-agent")
    async def files_ask_agent(request: Request):
        """Composer chip for these files."""
        owner = _files_owner(request)
        data = await json_object(request, required=False)
        r = await _root(request, owner, data.get("session_id"), data.get("root"))
        # Chip paths must mean same files there.
        if data.get("chat_id") and not await _call(wf.same_root, owner, r, data.get("chat_id")):
            raise HTTPException(409, "That chat works in a different workspace folder, so these paths would not reach it.")
        return await _call(wf.ask_agent, r, _paths(data))
