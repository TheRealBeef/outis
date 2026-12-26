"""Vault read endpoints + rescan."""
import asyncio
from typing import Any, Dict, List, Optional

from fastapi import APIRouter, Depends, File, Form, HTTPException, Query, Request, UploadFile
from fastapi.responses import JSONResponse
from pydantic import BaseModel

from src.vault import (
    editor as vault_editor, extras as vault_extras, history as vault_history, store as vault_store,
    structure as vault_structure,
)
from core.deps import require_user, owner_of
from core.file_response import conditional_file_response
from core.json_body import rendered


class PageSave(BaseModel):
    path: str
    body: str = ""
    hash: str = ""
    set: Dict[str, Any] = {}
    remove: List[str] = []
    force_over: Optional[str] = None
    frontmatter_text: Optional[str] = None
    shown_keys: List[str] = []


class PageCreate(BaseModel):
    folder: Optional[str] = None
    title: str = "Untitled"
    body: str = ""
    set: Dict[str, Any] = {}
    template: Optional[str] = None


class MentionsAsk(BaseModel):
    path: str


class PageMove(BaseModel):
    path: str
    folder: Optional[str] = None
    title: Optional[str] = None


class PageCopy(BaseModel):
    path: str
    body: str = ""
    set: Dict[str, Any] = {}


class FolderCreate(BaseModel):
    path: str


class FolderMove(BaseModel):
    path: str
    to: str


class ManualCopy(BaseModel):
    path: str


class FileImport(BaseModel):
    path: str


class FilePaths(BaseModel):
    paths: List[str]


class DailyOpen(BaseModel):
    day: Optional[str] = None


class VersionRestore(BaseModel):
    id: str
    v: int
    hash: Optional[str] = None


class PageExtract(BaseModel):
    path: str
    hash: str
    start: int
    end: int
    title: str
    folder: Optional[str] = None
    text: Optional[str] = None  # the picked text (refused on mismatch)


class JobUndo(BaseModel):
    job: Optional[str] = None
    session: Optional[str] = None


class LinkQualify(BaseModel):
    name: str
    path: str
    sources: Optional[List[str]] = None


class VaultExport(BaseModel):
    include: List[str] = ["wiki"]
    folder: Optional[str] = None
    tag: Optional[str] = None
    format: Optional[str] = None


class GalleryInsert(BaseModel):
    image_id: str
    page: Optional[str] = None
    for_page: Optional[str] = None


def _vault_error(exc: Exception) -> HTTPException:
    return HTTPException(404 if "not found" in str(exc).lower() else 400, str(exc))


def _move_job() -> str:
    import uuid
    return f"move:{uuid.uuid4().hex[:12]}"


def _as_job(job: str, reason: str = "move"):
    """Request's author, writes under ``job`` (``POST /undo`` {job})."""
    cur = vault_history.current()
    author = cur.get("author") if cur.get("author") in vault_history.AUTHORS else "user"
    return vault_history.actor(author, session=cur.get("session"), job=job, reason=reason)


_RENDERED: Dict[Any, Any] = {}


def _rendered_per_generation(kind: str, owner, build):
    """whole-wiki views (graph, structure: 0.3-0.5 s at 10k pages) rendered once per wiki generation; untracked
    processes always build."""
    import time
    from src.constants import VAULT_TREE_CACHE_SECONDS
    if not vault_store.generation_tracked():
        return rendered(build())
    from core import database
    key = (kind, owner, str(vault_store.owner_root(owner)), id(database.SessionLocal))
    gen = vault_store.generation()
    hit = _RENDERED.get(key)
    if hit and hit[0] == gen and time.monotonic() - hit[1] < VAULT_TREE_CACHE_SECONDS:
        body = hit[2]
    else:
        body = rendered(build()).body
        if vault_store.generation() == gen:
            _RENDERED[key] = (gen, time.monotonic(), body)
    from starlette.responses import Response
    return Response(body, media_type="application/json")


_QUIET_POSTS = ("/moved-links/take", "/export")


async def _announce_writes(request: Request):
    """After any vault write request: caches drop, open trees refetch (file-only changes too)."""
    yield
    if request.method not in ("GET", "HEAD", "OPTIONS") and not request.url.path.endswith(_QUIET_POSTS):
        owner = require_user(request) or None
        await asyncio.to_thread(vault_store.files_changed, owner)


def setup_notes_vault_routes():
    from src.vault import seen_list as _vault_seen  # noqa: F401
    router = APIRouter(prefix="/api/vault", tags=["vault"],
                       dependencies=[Depends(vault_history.as_user), Depends(_announce_writes)])

    @router.post("/rescan")
    async def rescan(request: Request):
        import uuid
        from src.app import status as app_status
        from src.constants import WIKI_RESCAN_STATUS_LABEL
        owner = owner_of(request)
        key = app_status.job_start("wiki_rescan", uuid.uuid4().hex[:12], owner, title="Wiki rescan",
                                   base=WIKI_RESCAN_STATUS_LABEL, href="#open=library&tab=wiki")
        try:
            vault_store.owner_root(owner, create=True)
            stats = await asyncio.to_thread(vault_store.scan_owner, owner)
        except BaseException as exc:
            app_status.job_end(key, "failed", str(exc)[:200] if isinstance(exc, Exception) else "")
            raise
        app_status.job_end(key, "done", ", ".join(f"{stats.get(k, 0)} {k}" for k in ("added", "changed", "removed")))
        return {"ok": True, **stats, "status_key": key}

    @router.get("/tree")
    def get_tree(request: Request, since: int = 0):
        owner = owner_of(request)
        from src.vault.manual import installer as manual_installer
        manual_installer.ensure(owner)
        from src.vault import trash as vault_trash
        return rendered({**vault_editor.tree_delta(owner, since),
                         "folder_rules": {**vault_trash.folder_rules(),
                                          "internal": list(vault_structure.internal_folders()),
                                          "no_pages": list(vault_structure.page_move_refused())}})

    @router.get("/page")
    def get_page(request: Request, path: str = "", id: str = ""):
        owner = owner_of(request)
        if not path and not id:
            raise HTTPException(400, "path or id is required")
        from src.vault.manual import installer as manual_installer
        if path and manual_installer.in_manual(path):
            manual_installer.ensure(owner)
        from src.constants import VAULT_PROFILE_FOLDER
        if path and path.startswith(VAULT_PROFILE_FOLDER + "/") and path.count("/") == 1:
            from src.vault import library as vault_library
            vault_library.ensure_pages(owner)
        try:
            return vault_editor.page_view(owner, path or None, id or None)
        except vault_store.VaultError as exc:
            raise _vault_error(exc)

    @router.get("/resolve")
    def get_resolve(request: Request, targets: List[str] = Query(default=[])):
        owner = owner_of(request)
        wanted = [str(t or "").strip() for t in targets if str(t or "").strip()][:100]
        return {"items": vault_editor.resolve_many(owner, wanted)}

    @router.get("/backlinks")
    def get_backlinks(request: Request, id: str):
        owner = owner_of(request)
        return {"items": vault_editor.backlinks(owner, id)}

    # ── editor API ────────────────────────────────────────────────────────────

    @router.get("/names")
    def get_names(request: Request):
        return rendered(vault_editor.names(owner_of(request)))

    @router.get("/headings")
    def get_headings(request: Request, target: str, source: str = ""):
        return {"items": vault_editor.headings(owner_of(request), target, source)}

    @router.get("/tags")
    def get_tags(request: Request):
        return {"items": vault_editor.tags(owner_of(request))}

    @router.get("/blocks")
    def get_blocks(request: Request, target: str, source: str = ""):
        return {"items": vault_editor.blocks(owner_of(request), target, source)}

    # Links pane "Related pages" (section vectors; never linked by itself)
    @router.get("/related")
    async def get_related(request: Request, path: str = "", id: str = ""):
        owner = owner_of(request)
        from src.vault import search as vault_search
        if not id:
            try:
                id = (await asyncio.to_thread(vault_editor.page_view, owner, path)).get("id") or ""
            except vault_store.VaultError as exc:
                raise _vault_error(exc)
        return await asyncio.to_thread(vault_search.related, owner, id)

    @router.post("/mentions")
    async def post_mentions(request: Request, body: MentionsAsk):
        from src.vault import mentions as vault_mentions
        try:
            return await vault_mentions.find_mentions(owner_of(request), body.path)
        except vault_mentions.MentionsError as exc:
            raise HTTPException(503, str(exc))
        except vault_store.VaultError as exc:
            raise _vault_error(exc)

    @router.get("/page-templates")
    def get_templates(request: Request):
        return {"items": vault_extras.templates(owner_of(request))}

    @router.get("/page-template")
    def get_template(request: Request, path: str, title: str = "", folder: str = ""):
        try:
            props, body = vault_extras.template_text(owner_of(request), path, title=title, folder=folder)
        except vault_store.VaultError as exc:
            raise _vault_error(exc)
        return {"frontmatter": props, "body": body}

    @router.get("/link-title")
    async def get_link_title(request: Request, url: str):
        from src.constants import LINK_TITLE_MAX_CHARS
        from src.search import webexplorer_client as wx
        owner_of(request)
        if not url.lower().startswith(("http://", "https://")):
            raise HTTPException(400, "Only web links have a page title")
        res = await wx.fetch_page(url, max_chars=2000, render="never")
        page = res.get("page") if isinstance(res.get("page"), dict) else {}
        title = str(page.get("title") or "")
        if not title:
            first = next((ln.strip().lstrip("#").strip() for ln in str(page.get("text") or "").splitlines()
                          if ln.strip().lstrip("#").strip()), "")
            title = first if len(first) <= LINK_TITLE_MAX_CHARS else ""
        title = " ".join(title.split())[:LINK_TITLE_MAX_CHARS]
        if not title:
            raise HTTPException(404 if not res.get("unavailable") else 503,
                                res.get("error") or "That page has no title")
        return {"url": url, "title": title}

    @router.get("/lint")
    async def get_lint(request: Request, folder: str = ""):
        """Vault lint report ``{folder, pages, clipped, findings}``."""
        owner = owner_of(request)
        from src.vault import maintenance as vault_maintenance
        try:
            report = await asyncio.to_thread(vault_maintenance.lint, owner, folder)
        except vault_store.VaultError as exc:
            raise _vault_error(exc)
        return vault_maintenance.trimmed(report)

    @router.get("/search")
    def get_search(request: Request, q: str = "", tag: str = "", limit: int = 50):
        return {"items": vault_editor.search(owner_of(request), q, tag, limit)}

    @router.put("/page")
    def put_page(request: Request, body: PageSave):
        owner = owner_of(request)
        try:
            return vault_editor.save_page(owner, body.path, body=body.body, base_hash=body.hash,
                                          set_props=body.set, remove_props=body.remove,
                                          force_over=body.force_over, frontmatter_text=body.frontmatter_text,
                                          shown_keys=body.shown_keys)
        except vault_store.VaultConflict as exc:
            return JSONResponse(status_code=409, content={"detail": str(exc), "disk": exc.note})
        except vault_store.VaultError as exc:
            raise _vault_error(exc)

    @router.delete("/page")
    def delete_page(request: Request, id: str):
        from src.vault import notes as vault_notes, trash as vault_trash
        from src.vault.manual import installer as manual_installer
        owner = owner_of(request)
        page = vault_notes.get_note(id, vault_notes.ANY if owner is None else owner)
        if page is None:
            raise HTTPException(404, "Page not found")
        try:
            manual_installer.guard(page.owner, page.vault_path)
            vault_notes.delete_note(page.id, page.owner)
        except vault_store.VaultError as exc:
            raise HTTPException(409, str(exc))
        return {"ok": True, "emptied_folder": vault_trash.emptied_folder(page.owner, page.vault_path)}

    @router.post("/page")
    def post_page(request: Request, body: PageCreate):
        owner = owner_of(request)
        try:
            text, props = body.body, dict(body.set or {})
            if body.template:  # New page from template; given properties win
                t_props, t_body = vault_extras.template_text(owner, body.template, title=body.title,
                                                             folder=body.folder or "")
                text, props = (t_body + ("\n" + body.body if body.body else "")), {**t_props, **props}
            return vault_editor.create_page(owner, body.folder, body.title, text, props)
        except vault_store.VaultError as exc:
            raise _vault_error(exc)

    @router.post("/page/extract")
    def post_page_extract(request: Request, body: PageExtract):
        owner = owner_of(request)
        import uuid
        job = f"extract:{uuid.uuid4().hex[:12]}"
        try:
            with _as_job(job, reason="extract to page"):
                out = vault_editor.extract_to_page(owner, body.path, base_hash=body.hash, start=body.start,
                                                   end=body.end, title=body.title, folder=body.folder,
                                                   picked=body.text)
            return {**out, "job": job}
        except vault_store.VaultConflict as exc:
            return JSONResponse(status_code=409, content={"detail": str(exc), "disk": exc.note})
        except vault_store.VaultError as exc:
            raise _vault_error(exc)

    @router.post("/page/copy")
    def post_page_copy(request: Request, body: PageCopy):
        owner = owner_of(request)
        try:
            return vault_editor.save_copy(owner, body.path, body=body.body, set_props=body.set)
        except vault_store.VaultError as exc:
            raise _vault_error(exc)

    @router.post("/manual/copy")
    def post_manual_copy(request: Request, body: ManualCopy):
        from src.vault.manual import installer as manual_installer
        try:
            return manual_installer.personal_copy(owner_of(request), body.path)
        except vault_store.VaultError as exc:
            raise _vault_error(exc)

    @router.post("/qualify")
    def post_qualify(request: Request, body: LinkQualify):
        from src.vault import ambiguity as vault_ambiguity
        try:
            return vault_ambiguity.qualify_everywhere(owner_of(request), body.name, body.path, sources=body.sources)
        except vault_store.VaultError as exc:
            raise _vault_error(exc)

    @router.post("/moved-links/take")
    def post_moved_links_take(request: Request):
        return {"moved_links": vault_store.take_outside_moves(owner_of(request))}

    @router.post("/move")
    def post_move(request: Request, body: PageMove):
        owner = owner_of(request)
        job = _move_job()
        try:
            from src.vault import structure as vault_structure
            vault_structure.refuse_page_into(body.path, body.folder)
            with _as_job(job):
                return {**vault_editor.move_page(owner, body.path, folder=body.folder, title=body.title), "job": job}
        except vault_store.VaultError as exc:
            raise _vault_error(exc)

    @router.post("/folder/delete")
    def post_folder_delete(request: Request, body: FolderCreate):
        from src.vault import trash as vault_trash
        try:
            return {"source": "folders", **vault_trash.delete_folder(owner_of(request), body.path)}
        except vault_trash.VaultTrashError as exc:
            raise HTTPException(404 if "not found" in str(exc).lower() else 400, str(exc))

    @router.post("/folder")
    def post_folder(request: Request, body: FolderCreate):
        owner = owner_of(request)
        try:
            return vault_editor.make_folder(owner, body.path)
        except vault_store.VaultError as exc:
            raise _vault_error(exc)

    # rename/move folder, rewrites links; internal folders and Manual/ refused.
    @router.post("/folder/move")
    def post_folder_move(request: Request, body: FolderMove):
        try:
            return vault_structure.move_folder(owner_of(request), body.path, body.to)
        except vault_store.VaultError as exc:
            raise _vault_error(exc)

    @router.get("/structure")
    def get_structure(request: Request):
        owner = owner_of(request)
        return _rendered_per_generation("structure", owner, lambda: vault_structure.overview(owner))

    @router.get("/review")
    def get_review(request: Request):
        from src.vault import review as vault_review
        return vault_review.view(owner_of(request))


    @router.get("/graph")
    def get_graph(request: Request):
        owner = owner_of(request)
        return _rendered_per_generation("graph", owner, lambda: vault_extras.graph(owner))

    @router.get("/page/export")
    async def get_page_export(request: Request, path: str, format: str = "docx"):
        from starlette.responses import Response
        from src.vault import page_export
        try:
            data, name, media = await page_export.export_page(owner_of(request), path, format)
        except page_export.ExportError as exc:
            raise HTTPException(exc.status, str(exc))
        from urllib.parse import quote
        ascii_name = name.encode("ascii", "replace").decode().replace('"', "_").replace("?", "_")
        return Response(data, media_type=media, headers={
            "Content-Disposition": f"attachment; filename=\"{ascii_name}\"; filename*=UTF-8''{quote(name)}"})

    @router.get("/embed")
    def get_embed(request: Request, raw: str, source: str = ""):
        return vault_extras.embed(owner_of(request), raw, source=source)

    @router.get("/file")
    def get_file(request: Request, path: str, thumb: int = 0, download: int = 0):
        from src.vault import file_types
        owner = owner_of(request)
        try:
            abs_path, media = vault_extras.file_for(owner, path)
        except vault_store.VaultError as exc:
            raise _vault_error(exc)
        media, headers = file_types.serving(abs_path.name, download=bool(download))
        if thumb and media.startswith("image/") and not download:
            from src.vault import gallery as vault_gallery
            hit = vault_gallery.thumb_for(abs_path)
            if hit is not None:
                abs_path, media = hit
        return conditional_file_response(request, abs_path, media, headers)

    # Preview card data (table / text / track / archive listing / used in); never the raw file
    @router.get("/file/preview")
    def get_file_preview(request: Request, path: str):
        from src.vault import file_preview
        try:
            return file_preview.preview(owner_of(request), path)
        except vault_store.VaultError as exc:
            raise _vault_error(exc)

    @router.post("/file/usage")
    def post_file_usage(request: Request, body: FilePaths):
        from src.constants import VAULT_FILE_DELETE_MAX
        from src.vault import trash as vault_trash
        if len(body.paths) > VAULT_FILE_DELETE_MAX:
            raise HTTPException(400, f"At most {VAULT_FILE_DELETE_MAX} files at a time")
        return {"usage": vault_trash.files_usage(owner_of(request), body.paths)}

    @router.post("/file/delete")
    def post_file_delete(request: Request, body: FilePaths):
        from src.constants import VAULT_FILE_DELETE_MAX
        from src.vault import trash as vault_trash
        if len(body.paths) > VAULT_FILE_DELETE_MAX:
            raise HTTPException(400, f"At most {VAULT_FILE_DELETE_MAX} files at a time")
        if not vault_store.enabled():
            raise HTTPException(400, "The wiki is turned off.")
        out = vault_trash.delete_files(owner_of(request), body.paths)
        if not out["moved"] and out["failed"]:
            raise HTTPException(400, out["failed"][0]["error"])
        return {"source": "wiki_images", **out}

    @router.post("/file/import-document")
    async def post_file_import_document(request: Request, body: FileImport):
        from src.vault import file_preview
        try:
            return await asyncio.to_thread(file_preview.import_document, owner_of(request), body.path)
        except vault_store.VaultError as exc:
            raise _vault_error(exc)

    @router.post("/daily")
    def post_daily(request: Request, body: DailyOpen):
        try:
            return vault_extras.daily(owner_of(request), body.day)
        except vault_store.VaultError as exc:
            raise _vault_error(exc)

    # ── per-file history, restore, undo ───────────────────────────────────────

    @router.get("/history")
    def get_history(request: Request, id: str, limit: int = 200):
        return vault_history.history(owner_of(request), id, limit=limit)

    @router.get("/version")
    def get_version(request: Request, id: str, v: int):
        try:
            return vault_history.version(owner_of(request), id, v)
        except vault_history.HistoryError as exc:
            raise HTTPException(404, str(exc))

    @router.get("/deleted")
    def get_deleted(request: Request, limit: int = 100):
        return {"items": vault_history.deleted_pages(owner_of(request), limit=limit)}

    @router.post("/restore")
    def post_restore(request: Request, body: VersionRestore):
        try:
            return vault_history.restore(owner_of(request), body.id, body.v, base_hash=body.hash or None)
        except vault_store.VaultConflict as exc:
            return JSONResponse(status_code=409, content={"detail": str(exc)})
        except (vault_history.HistoryError, vault_store.VaultError) as exc:
            raise HTTPException(400, str(exc))

    @router.post("/undo")
    def post_undo(request: Request, body: JobUndo):
        if not body.job and not body.session:
            raise HTTPException(400, "job or session is required")
        try:
            return vault_history.undo(owner_of(request), job=body.job or None, session=body.session or None)
        except vault_history.HistoryError as exc:
            raise HTTPException(404, str(exc))

    @router.post("/import")
    async def import_files(request: Request, files: List[UploadFile] = File(...), name: str = Form(""),
                           tidy: bool = Form(True), restore: bool = Form(False)):
        from src.automations import notebook_jobs
        from src.constants import NOTEBOOK_IMPORT_UPLOAD_MAX_BYTES
        owner = owner_of(request)
        if not vault_store.enabled():
            raise HTTPException(400, "The wiki is turned off.")
        vault_store.owner_root(owner, create=True)
        payload = []
        total = 0
        for f in files[:50]:
            f.file.seek(0, 2)
            total += f.file.tell()
            f.file.seek(0)
            if total > NOTEBOOK_IMPORT_UPLOAD_MAX_BYTES:
                raise HTTPException(413, "The import is too large.")
            payload.append((f.filename or "file", f.file))
        try:
            out = await asyncio.to_thread(notebook_jobs.import_files, owner, payload, name=name, restore=restore)
        except (notebook_jobs.JobError, vault_store.VaultError) as exc:
            raise HTTPException(400, str(exc))
        run = None
        if tidy and not restore:
            from src.organise import entry as organise_entry
            try:
                run = await organise_entry.start(owner, {"area": "wiki", "folder": out["folder"]})
            except organise_entry.EntryError as exc:
                out["note"] = str(exc)
        return {**out, "run": run}

    @router.post("/attach")
    async def post_attach(request: Request, file: UploadFile = File(...), page: str = Form("")):
        from src.vault import attachments as vault_attachments, gallery as vault_gallery
        owner = owner_of(request)
        if not vault_store.enabled():
            raise HTTPException(400, "The wiki is turned off.")
        name = (file.filename or "Pasted image.png").replace("\\", "/").rsplit("/", 1)[-1]
        data = await file.read(vault_gallery._max_bytes(name) + 1)
        try:
            if page:
                vault_store.confine(vault_store.owner_root(owner), page)
            return await asyncio.to_thread(vault_attachments.place, owner, page or None, name, data)
        except vault_store.VaultError as exc:
            raise _vault_error(exc)

    # ── export for Obsidian ───────────────────────────────────────────────────
    @router.post("/export")
    def post_export(request: Request, body: VaultExport):
        from fastapi.responses import StreamingResponse
        from src.vault import export as vault_export
        owner = owner_of(request)
        fmt = str(body.format or "obsidian").strip().lower()
        if fmt not in ("obsidian", "okf"):
            raise HTTPException(400, "format is obsidian or okf")
        try:
            files = vault_export.plan(owner, include=body.include, folder=body.folder or "",
                                      tag=body.tag or "")
        except vault_store.VaultError as exc:
            if "too large" in str(exc):
                raise HTTPException(413, str(exc))
            raise _vault_error(exc)
        if fmt == "okf":
            return _okf_response(owner, files)
        name = vault_export.archive_name()
        return StreamingResponse(vault_export.stream(files, name), media_type="application/zip", headers={
            "Content-Disposition": f'attachment; filename="{name}.zip"',
            "X-Export-Files": str(len(files)),
            "Cache-Control": "no-store",
        })

    def _okf_response(owner, files):
        from fastapi.responses import StreamingResponse
        from src.vault import export as vault_export
        bundle = vault_export.OkfBundle(owner, files)
        name = vault_export.okf_archive_name()
        return StreamingResponse(vault_export.okf_stream(bundle, name), media_type="application/zip", headers={
            "Content-Disposition": f'attachment; filename="{name}.zip"',
            "X-Export-Files": str(len(files)),
            "X-Export-Report": vault_export.okf_report_line(bundle.report).encode("ascii", "replace").decode(),
            "Cache-Control": "no-store",
        })

    @router.get("/export/okf")
    def get_export_okf(request: Request, folder: str = "", tag: str = "", include: str = "wiki"):
        from src.vault import export as vault_export
        owner = owner_of(request)
        try:
            files = vault_export.plan(owner, include=[p for p in include.split(",") if p.strip()],
                                      folder=folder, tag=tag)
        except vault_store.VaultError as exc:
            if "too large" in str(exc):
                raise HTTPException(413, str(exc))
            raise _vault_error(exc)
        return _okf_response(owner, files)

    # ── Gallery <-> wiki (src/vault/gallery.py) ───────────────────────────────

    _CALLER = object()

    def _gallery_row(request: Request, image_id: str, owner=_CALLER):
        from core.database import GalleryImage, SessionLocal
        if owner is _CALLER:
            owner = owner_of(request)
        with SessionLocal() as db:
            img = db.get(GalleryImage, image_id)
            if img is None or not img.is_active or (img.owner or None) != owner:
                raise HTTPException(404, "Image not found")
            db.expunge(img)
            return img

    @router.post("/gallery/insert")
    def post_gallery_insert(request: Request, body: GalleryInsert):
        """Gallery image's wiki location; ``page`` appends ``![[file]]``."""
        from src.vault import gallery as vault_gallery
        owner = owner_of(request)
        img = _gallery_row(request, body.image_id)
        try:
            out = vault_gallery.embed_for(owner, img)
            note = body.page or body.for_page
            if note:
                from src.vault import attachments as vault_attachments
                rel = vault_attachments.adopt(owner, note, out["path"])
                if vault_attachments.has_home(note):
                    out = {"path": rel, "embed": rel}
            if body.page:
                out["page"] = vault_gallery.insert_into_page(owner, body.page, out["embed"])
        except vault_store.VaultConflict as exc:
            return JSONResponse(status_code=409, content={"detail": str(exc)})
        except vault_store.VaultError as exc:
            raise _vault_error(exc)
        return out

    @router.get("/gallery/image/{image_id}")
    def get_gallery_image(request: Request, image_id: str, thumb: int = 0):
        """Gallery image by stable row id. ``thumb=1``: the grid's cached still."""
        from src.vault import gallery as vault_gallery
        if getattr(request.state, "api_token", False):
            from core.deps import effective_user
            owner = effective_user(request) or None
        else:
            owner = owner_of(request)
        try:
            img = _gallery_row(request, image_id, owner)
        except HTTPException:
            img = None
        for attempt in (0, 1):
            if img is not None and img.source == vault_gallery.WIKI_SOURCE and img.vault_path:
                try:
                    abs_path, media = vault_extras.file_for(owner, img.vault_path)
                    break
                except vault_store.VaultError:
                    pass
            if attempt or not vault_gallery.may_force_sync(owner):
                raise HTTPException(404, "Image not found")
            vault_gallery.sync_owner(owner, force=True)
            img = _gallery_row(request, image_id, owner)
        if thumb and media.startswith("image/"):
            hit = vault_gallery.thumb_for(abs_path)
            if hit is not None:
                abs_path, media = hit
        from src.constants import FILE_SANDBOX_CSP
        return conditional_file_response(request, abs_path, media, {
            "X-Content-Type-Options": "nosniff",
            "Content-Security-Policy": FILE_SANDBOX_CSP,
            "Cache-Control": "private, no-cache",
        })

    @router.get("/gallery/usage")
    def get_gallery_usage(request: Request, image_id: str):
        from src.vault import gallery as vault_gallery
        owner = owner_of(request)
        img = _gallery_row(request, image_id)
        if not img.vault_path:
            return {"vault_path": None, "pages": []}
        return {"vault_path": img.vault_path, "source": img.source or "gallery",
                "pages": vault_gallery.usage(owner, img.vault_path, copies=True)}

    return router
