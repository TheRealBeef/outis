"""Projects API, owner-scoped."""
import asyncio
import logging
from typing import Any, Dict, List, Optional

from fastapi import APIRouter, File, Form, HTTPException, Request, UploadFile
from fastapi.responses import StreamingResponse
from urllib.parse import quote

from src.projects import store as projects
from src import constants as C
from core.deps import owner_of
from core.request_body import json_object

logger = logging.getLogger(__name__)
_TASKS: set = set()


def _http(exc: Exception) -> HTTPException:
    return HTTPException(getattr(exc, "status", 400), str(exc))


async def _bounded_body(request: Request, limit: int) -> bytes:
    """Request body; 413 past ``limit``, checked before buffering."""
    from src.workspace.files import too_large_error
    too_big = HTTPException(413, str(too_large_error(limit)))
    try:
        declared = int(request.headers.get("content-length") or 0)
    except ValueError:
        declared = 0
    if declared > limit:
        raise too_big
    buf = bytearray()
    async for chunk in request.stream():
        buf.extend(chunk)
        if len(buf) > limit:
            raise too_big
    return bytes(buf)


async def _spooled_body(request: Request, limit: int):
    """Request body into a spooled temp file (disk past 1 MB); 413 past ``limit``."""
    import tempfile
    from src.workspace.files import too_large_error
    try:
        declared = int(request.headers.get("content-length") or 0)
    except ValueError:
        declared = 0
    if declared > limit:
        raise HTTPException(413, str(too_large_error(limit)))
    spool = tempfile.SpooledTemporaryFile(max_size=1024 * 1024)
    total = 0
    try:
        async for chunk in request.stream():
            total += len(chunk)
            if total > limit:
                raise HTTPException(413, str(too_large_error(limit)))
            await asyncio.to_thread(spool.write, chunk)
        spool.seek(0)
    except BaseException:
        spool.close()
        raise
    return spool


async def _run(fn, *args, **kwargs):
    try:
        return await asyncio.to_thread(fn, *args, **kwargs)
    except projects.ProjectError as exc:
        raise _http(exc)


def _spot():
    from src.projects import spot
    return spot


def _as_user(fn):
    """Vault writes inside ``fn`` are the user's (route threads)."""
    def _call(*args, **kwargs):
        from src.vault import history as vault_history
        if vault_history._ACTOR.get() is not None:
            return fn(*args, **kwargs)
        with vault_history.actor("user", reason="project"):
            return fn(*args, **kwargs)
    return _call


async def _spot_call(fn, *args, **kwargs):
    spot = _spot()
    try:
        return await asyncio.to_thread(fn, *args, **kwargs)
    except spot.SpotError as exc:
        raise HTTPException(exc.status, str(exc))
    except projects.ProjectError as exc:
        raise _http(exc)


def setup_project_routes(session_manager) -> APIRouter:
    router = APIRouter(prefix="/api/projects", tags=["projects"])
    from src.projects import guided

    def _chat(pid: str, owner: str, session_id: str):
        # Chat must be in this owner's project.
        info = projects.project_of_session(session_id, owner)
        if info is None or info["id"] != pid:
            raise HTTPException(404, "That chat is not in this project.")
        try:
            return session_manager.get_session(session_id)
        except KeyError:
            raise HTTPException(404, "Session not found")

    @router.get("")
    async def list_projects(request: Request, status: str = "active", board: bool = False):
        owner = owner_of(request, empty="")
        rows = await _run(projects.list_projects, owner, status)
        if rows and board:
            from src.projects import board as project_board
            await asyncio.to_thread(project_board.decorate, owner, rows)
            from src.projects import page as project_page
            waiting = await asyncio.to_thread(project_page.needs_counts, owner)
            for p in rows:
                p["needs"] = waiting.get(p["id"], 0)
        if board:
            from src.projects import board as project_board
            return {"projects": rows, "board": {"stale_days": C.PROJECT_BOARD_STALE_DAYS,
                                                "sizes": list(C.PROJECT_CODE_SIZES),
                                                "section_words": C.PROJECT_SECTION_WORDS,
                                                "default_category": C.PROJECT_DEFAULT_CATEGORY,
                                                "activity_weeks": C.PROJECT_ACTIVITY_WEEKS,
                                                "refreshing": project_board.refreshing(owner)}}
        return {"projects": rows, "settings": {**projects.settings(),
                                               "section_templates": {k: list(v) for k, v in C.PROJECT_SECTION_TEMPLATES.items()},
                                               "section_words": C.PROJECT_SECTION_WORDS,
                                               "default_category": C.PROJECT_DEFAULT_CATEGORY}}

    @router.get("/card-facts")
    async def card_facts(request: Request):
        """Settings > Projects: the facts a Detailed card can show and the project types (setting ``project_card_facts``)."""
        owner_of(request, empty="")
        return {"facts": C.PROJECT_CARD_FACTS,
                "types": {t: C.PROJECT_SECTION_WORDS.get(t, "All projects") for t in C.PROJECT_CARD_FACT_TYPES}}

    @router.post("")
    async def create_project(request: Request):
        """``{name?, goals?, session_id?, from?}``. No name: one is suggested from the goals. ``session_id`` joins as a member chat. ``from``: New project
        from a repo / folder / email / research run (human only; ``from_source.check`` then ``attach``).
        """
        from src.projects import naming
        owner = owner_of(request, empty="")
        data = await json_object(request, required=False)
        goals = str(data.get("goals") or "").strip()
        name = " ".join(str(data.get("name") or "").split())
        suggested = False
        if not name and goals:
            name, suggested = await naming.suggest_name(owner, goals), True
        sid = str(data.get("session_id") or "").strip()
        template = str(data.get("template") or "").strip().lower()
        if template and template not in C.PROJECT_SECTION_TEMPLATES:
            raise HTTPException(400, f"Template is one of {', '.join(C.PROJECT_SECTION_TEMPLATES)}.")
        source, attached = None, None
        if data.get("from") is not None:
            from core.deps import require_human
            from src.projects import from_source
            require_human(request, message="New project from is the owner's (not agent tools or API tokens).")
            try:
                source = await asyncio.to_thread(from_source.check, owner, data["from"])
            except from_source.FromError as exc:
                raise HTTPException(exc.status, str(exc))
        out = await _run(_as_user(projects.create), owner, name, goals=goals,
                         delete_days=data.get("delete_days"),
                         category=str(data.get("category") or "").strip() or None,
                         folder=str(data.get("folder") or "").strip() or None,
                         one_off=True if data.get("one_off") is True else None)
        pid = out["id"]
        try:
            if template:
                from src.projects import sections as project_sections
                try:
                    await asyncio.to_thread(project_sections.apply_template, owner, pid, template)
                except project_sections.SectionError as exc:
                    raise HTTPException(exc.status, str(exc))
            if sid:
                await _run(projects.add_chat, owner, pid, sid)
            if source is not None:
                try:
                    attached = await asyncio.to_thread(from_source.attach, owner, pid, source)
                except from_source.FromError as exc:
                    raise HTTPException(exc.status, str(exc))
        except BaseException:
            if attached:
                await asyncio.to_thread(from_source.undo, owner, pid, attached)
            from src.projects import compose
            await asyncio.to_thread(compose.drop_new, owner, pid, sid=sid, keep_folder=bool(data.get("folder")))
            raise
        out = await _run(projects.get, owner, pid, detail=False)
        out["name_suggested"] = suggested
        if attached:
            out["from"] = {k: attached[k] for k in ("kind", "message", "warnings")}
        return out

    @router.get("/events")
    async def project_events_stream(request: Request):
        from core.deps import require_human
        from src.projects import events as project_events
        owner = owner_of(request, empty="")
        require_human(request, message="Only the signed-in page can open the project events stream.")
        sub = project_events.subscribe(owner)
        return StreamingResponse(project_events.stream(sub), media_type="text/event-stream", headers={
            "Cache-Control": "no-cache, no-transform", "X-Accel-Buffering": "no"})

    @router.get("/by-session/{session_id}")
    async def by_session(request: Request, session_id: str):
        owner = owner_of(request, empty="")
        info = await asyncio.to_thread(projects.project_of_session, session_id, owner)
        if info is None or info["status"] == projects.TRASHED:
            return {"project": None}
        return {"project": await _run(projects.get, owner, info["id"], detail=False)}

    @router.get("/categories")
    async def list_categories(request: Request):
        from src.projects import spot
        return {"categories": await asyncio.to_thread(spot.categories, owner_of(request, empty="")),
                "default": C.PROJECT_DEFAULT_CATEGORY, "stages": list(C.PROJECT_STAGES),
                "on_delete": list(C.PROJECT_WIKI_ON_DELETE), "archive_folder": C.PROJECT_ARCHIVE_FOLDER}

    @router.post("/categories")
    async def add_category(request: Request):
        data = await json_object(request, required=False)
        return await _spot_call(_as_user(_spot().add_category), owner_of(request, empty=""), data.get("name"))

    @router.get("/spot-move")
    async def spot_move_status(request: Request):
        from src.projects import spot_move
        owner = owner_of(request, empty="")
        from core.middleware import is_admin_request
        return await asyncio.to_thread(spot_move.status, owner or None, admin=is_admin_request(request))

    @router.post("/spot-move")
    async def spot_move_run(request: Request):
        from core.deps import require_human
        from core.middleware import require_admin
        from src.projects import spot_move
        require_human(request, message="The project folder move is the owner's.")
        require_admin(request)
        return await asyncio.to_thread(spot_move.apply)

    @router.get("/{pid}")
    async def get_project(request: Request, pid: str):
        return await _run(projects.get, owner_of(request, empty=""), pid)

    @router.patch("/{pid}")
    async def update_project(request: Request, pid: str):
        """``{name?, delete_days?, review_every? (week | month | year | never, "" = the usual rhythm), stage? (active | paused | done), category?, one_off? (false = keep a one-off as a normal project), target? (date, "" clears),
        priority?, progress? ({note?, on?} = one more mark + its Log line, null takes the last one and its Log line back), waiting? ({text, since?}, null clears), picture? (Gallery image id, "" clears), folder? (an existing wiki folder the project joins)}``; a category
        change moves the wiki folder (``moved.job`` = Undo, POST /api/vault/undo)."""
        owner = owner_of(request, empty="")
        data = await json_object(request, required=False)
        kwargs = {k: data[k] for k in ("name", "delete_days", "stage", "category", "folder", "target") if k in data}
        def _save():
            if data.get("one_off") is False:
                from src.projects import one_off
                one_off.keep(owner, pid)
            from src.projects import marks as m
            marks = {}
            for key in ("progress", "waiting"):
                if data.get(key) is not None and not isinstance(data[key], dict):
                    raise projects.ProjectError(f"{key} is an object or null.")
            p = data.get("progress")
            if p is not None:
                m.progress(p.get("note"), p.get("on"), by="user")
            if "waiting" in data:
                w = data["waiting"] or {}
                now = projects.get(owner, pid, detail=False)["waiting"]
                marks["waiting"] = m.waiting(w.get("text"), w.get("since"), by="user", now=now)
            if "priority" in data:
                marks["priority"] = m.priority(data["priority"])
            if "picture" in data:
                marks["picture"] = m.picture(owner, data["picture"])
            if "review_every" in data:
                from src.projects import nav
                try:
                    nav.set_review(owner, pid, every=str(data["review_every"] or ""))
                except nav.NavError as exc:
                    raise projects.ProjectError(str(exc), exc.status)
            out = projects.update(owner, pid, marks=marks, **kwargs)
            if "progress" not in data:
                return out
            from src.projects import log_book, record
            if p is not None:
                record.note(owner, pid, p.get("note"), kind=C.PROJECT_LOG_PROGRESS, by="user", on=p.get("on"))
            else:
                log_book.take_back(owner, pid)
            return {**out, **{k: v for k, v in projects.get(owner, pid, detail=False).items() if k in ("progress", "progress_marks")}}
        return await _spot_call(_as_user(_save))

    @router.post("/{pid}/archive")
    async def archive_project(request: Request, pid: str):
        return await _run(projects.archive, owner_of(request, empty=""), pid)

    @router.post("/{pid}/restore")
    async def restore_project(request: Request, pid: str):
        return await _run(projects.restore, owner_of(request, empty=""), pid)

    @router.get("/{pid}/purge-sort")
    async def purge_sort_list(request: Request, pid: str, suggest: bool = False):
        """``{items: [{path, dir, group, why, unclear, repo, chosen, suggested?, size, files}], groups, wiki,
        archive, forge}``; ``suggest``: unclear items get the utility model's group (fails to other)."""
        from src.projects import purge_sort
        owner = owner_of(request, empty="")
        out = await _run(projects.purge_sort_view, owner, pid)
        if suggest:
            hints = await purge_sort.suggest(owner or None, [i for i in out["items"] if not i.get("chosen")])
            for it in out["items"]:
                if it["path"] in hints:
                    it.update(group=hints[it["path"]], suggested=True)
        return out

    @router.put("/{pid}/purge-plan")
    async def purge_plan(request: Request, pid: str):
        """``{plan: {path: group}}``: the user's groups, used when the project is deleted for good."""
        data = await json_object(request)
        return await _run(projects.set_purge_plan, owner_of(request, empty=""), pid, data.get("plan"))

    @router.delete("/{pid}")
    async def delete_project(request: Request, pid: str, wiki: str = "keep"):
        """To the Trash; ``wiki`` = what happens to the project's wiki folder: keep (default) | archive |
        delete (wiki Trash)."""
        return await _run(_as_user(projects.delete_project), owner_of(request, empty=""), pid, wiki=wiki)

    @router.get("/{pid}/log")
    async def get_log(request: Request, pid: str):
        from src.projects import spot
        owner = owner_of(request, empty="")
        await _run(projects.get, owner, pid, detail=False)
        def _read():
            where = spot.spot_path(owner, pid, create=False)
            return {"path": spot.log_file(owner, where), "entries": spot.in_order(spot.entries(owner, pid))}
        return await _spot_call(_read)

    @router.post("/{pid}/log")
    async def post_log(request: Request, pid: str):
        """``{text, kind?, when?}``: one dated entry in the project's Log.md; kind Progress marks the card too."""
        data = await json_object(request, required=False)
        owner = owner_of(request, empty="")
        await _run(projects.active_row_for_write, owner, pid)
        from src.projects import record
        return await _spot_call(_as_user(record.note), owner, pid, data.get("text"), kind=data.get("kind"), by="user", on=data.get("when"))

    @router.post("/{pid}/pull")
    async def post_pull(request: Request, pid: str):
        """``{paths: [...], how: move | link}``: pages / files / folders into the project (one Undo: ``job``)."""
        from core.deps import require_human
        require_human(request, message="Pull into project is the owner's; the agent proposes (manage_project).")
        data = await json_object(request, required=False)
        owner = owner_of(request, empty="")
        await _run(projects.active_row_for_write, owner, pid)
        paths = data.get("paths") if isinstance(data.get("paths"), list) else []
        return await _spot_call(_as_user(_spot().pull), owner, pid, paths, how=str(data.get("how") or "move"))

    @router.post("/{pid}/attach")
    async def post_attach(request: Request, pid: str):
        """``{folder}``: an existing wiki folder becomes the project's folder."""
        from core.deps import require_human
        require_human(request, message="Attaching a wiki folder is the owner's.")
        data = await json_object(request, required=False)
        owner = owner_of(request, empty="")
        await _run(projects.active_row_for_write, owner, pid)
        return await _spot_call(_as_user(_spot().attach), owner, pid, data.get("folder"))

    @router.get("/{pid}/pull-proposals")
    async def get_pull_proposals(request: Request, pid: str):
        return {"proposals": await _spot_call(_spot().proposals, owner_of(request, empty=""), pid)}

    @router.post("/{pid}/pull-proposals/{prid}")
    async def decide_pull_proposal(request: Request, pid: str, prid: str):
        """``{approve: [paths], how?}``; empty ``approve`` = dismiss."""
        from core.deps import require_human
        require_human(request, message="Only the owner decides a pull proposal.")
        data = await json_object(request, required=False)
        approve = data.get("approve") if isinstance(data.get("approve"), list) else []
        how = str(data.get("how") or "").strip() or None
        return await _spot_call(_as_user(_spot().decide), owner_of(request, empty=""), pid, prid,
                                approve=approve, how=how)

    @router.get("/{pid}/chats")
    async def list_chats(request: Request, pid: str):
        return {"chats": await _run(projects.chats, owner_of(request, empty=""), pid)}

    @router.post("/{pid}/chats")
    async def add_chat(request: Request, pid: str):
        owner = owner_of(request, empty="")
        sid = str((await json_object(request, required=False)).get("session_id") or "")
        if not sid:
            raise HTTPException(400, "session_id is required")
        return {"chats": await _run(projects.add_chat, owner, pid, sid)}

    @router.delete("/{pid}/chats/{session_id}")
    async def remove_chat(request: Request, pid: str, session_id: str):
        return {"chats": await _run(projects.remove_chat, owner_of(request, empty=""), pid, session_id)}

    @router.get("/{pid}/files")
    async def list_files(request: Request, pid: str):
        owner = owner_of(request, empty="")
        await _run(projects.get, owner, pid, detail=False)
        return {"files": await asyncio.to_thread(projects.list_files, pid)}

    @router.post("/{pid}/files")
    async def upload_files(request: Request, pid: str, files: List[UploadFile] = File(...),
                           folder: Optional[str] = Form(None), paths: Optional[List[str]] = Form(None),
                           unzip: bool = Form(True)):
        """Workspace upload path: spooled parts streamed in, .zip unpacked when ``unzip``;
        ``paths[i]`` = relative path of ``files[i]``. Skipped files come back in ``errors``.
        """
        owner = owner_of(request, empty="")
        try:
            names = list(paths or [])
            items = [((names[i] if i < len(names) and names[i] else f.filename) or "file", f.file)
                     for i, f in enumerate(files)]
            return await _run(projects.upload, owner, pid, items, folder=folder or "", unzip=bool(unzip))
        finally:
            for f in files:
                await f.close()

    @router.post("/{pid}/files/rename")
    async def rename_file(request: Request, pid: str):
        data = await json_object(request, required=False)
        return await _run(projects.rename_file, owner_of(request, empty=""), pid, data.get("path"), data.get("to"))

    @router.post("/{pid}/files/to-wiki")
    async def file_to_wiki(request: Request, pid: str):
        data = await json_object(request, required=False)
        return await _run(projects.file_to_wiki, owner_of(request, empty=""), pid, data.get("path"))

    @router.get("/{pid}/files/{path:path}")
    async def get_file(request: Request, pid: str, path: str, download: bool = False):
        file, rel = await _run(projects.file_path, owner_of(request, empty=""), pid, path)
        kind = projects.file_kind(file.name)
        inline = not download and kind in ("image", "pdf") and file.suffix.lower() != ".svg"
        try:
            fh, size = await asyncio.to_thread(projects.open_snapshot, file)
        except FileNotFoundError:
            raise HTTPException(404, "No such file in this project.")
        disposition = "inline" if inline else "attachment"
        quoted = quote(file.name)
        disposition += (f"; filename*=utf-8''{quoted}" if quoted != file.name else f'; filename="{file.name}"')
        return StreamingResponse(
            projects.iter_snapshot(fh, size), media_type=projects.mime_of(file) if inline else "application/octet-stream",
            headers={"Content-Length": str(size), "Content-Disposition": disposition,
                     "X-Content-Type-Options": "nosniff", "Cache-Control": "no-store"})

    @router.put("/{pid}/files/{path:path}")
    async def put_file(request: Request, pid: str, path: str):
        owner = owner_of(request, empty="")
        from src.workspace.files import upload_max_bytes
        limit = upload_max_bytes()
        if (request.headers.get("content-type") or "").startswith("application/json"):
            import json as _json
            limit = min(limit, projects.C.PROJECT_TEXT_PUT_MAX_BYTES)
            try:
                data = _json.loads(await _bounded_body(request, limit * 2 + 1024) or b"{}")
            except ValueError:
                data = {}
            if not isinstance(data, dict) or not isinstance(data.get("content"), str):
                raise HTTPException(400, "content (text) is required")
            raw = data["content"].encode("utf-8")
            if len(raw) > limit:
                from src.workspace.files import too_large_error
                raise HTTPException(413, str(too_large_error(limit)))
            return await _run(projects.write_file, owner, pid, path, raw)
        spool = await _spooled_body(request, limit)
        try:
            return await _run(projects.write_file, owner, pid, path, spool)
        finally:
            spool.close()

    @router.delete("/{pid}/files/{path:path}")
    async def delete_file(request: Request, pid: str, path: str):
        return await _run(projects.delete_file, owner_of(request, empty=""), pid, path)

    @router.get("/{pid}/main")
    async def get_main(request: Request, pid: str):
        return await _run(projects.main_of, owner_of(request, empty=""), pid)

    @router.put("/{pid}/main")
    async def put_main(request: Request, pid: str):
        """PROJECT.md (workspace notes): ``{content, base_hash?}``."""
        data = await json_object(request, required=False)
        if not isinstance(data.get("content"), str):
            raise HTTPException(400, "content (text) is required")
        base = str(data["base_hash"]) if data.get("base_hash") is not None else None
        return await _run(projects.write_main, owner_of(request, empty=""), pid, data["content"], base_hash=base, source="user")

    @router.get("/{pid}/state")
    async def get_state(request: Request, pid: str):
        return await _run(projects.state_of, owner_of(request, empty=""), pid)

    @router.put("/{pid}/state")
    async def put_state(request: Request, pid: str):
        """``{goals, base_hash?}``: replace the project page's Goals (history goes to the Log)."""
        data = await json_object(request, required=False)
        def _s(key):
            return str(data[key]) if data.get(key) is not None else None
        if _s("goals") is None:
            raise HTTPException(400, "goals is required")
        return await _run(projects.write_state, owner_of(request, empty=""), pid, goals=_s("goals"),
                          base_hash=_s("base_hash"), source="user")

    @router.get("/{pid}/main/history")
    async def main_history(request: Request, pid: str):
        return {"versions": await _run(projects.history, owner_of(request, empty=""), pid)}

    @router.get("/{pid}/main/history/{vid}")
    async def main_version(request: Request, pid: str, vid: str):
        return await _run(projects.history_version, owner_of(request, empty=""), pid, vid)

    @router.post("/{pid}/main/history/{vid}/restore")
    async def restore_main_version(request: Request, pid: str, vid: str):
        return await _run(projects.restore_version, owner_of(request, empty=""), pid, vid)

    @router.post("/{pid}/recap")
    async def recap(request: Request, pid: str):
        """Log entries from a project chat; ``auto`` = only when due, background."""
        owner = owner_of(request, empty="")
        data = await json_object(request, required=False)
        sid = str(data.get("session_id") or "")
        if not sid:
            info = await _run(projects.get, owner, pid, detail=True)
            live = [c for c in info["chats"] if not c["trashed"]]
            live.sort(key=lambda c: c["last_message_at"] or "", reverse=True)
            if not live:
                raise HTTPException(409, "This project has no chats to recap yet.")
            sid = live[0]["id"]
        session = await asyncio.to_thread(_chat, pid, owner, sid)
        if data.get("auto"):
            if projects.recap_running(pid, session.id):
                return {"started": False, "reason": "running"}
            if not await asyncio.to_thread(projects.recap_due, pid, session):
                return {"started": False, "reason": "not_due"}

            async def _go():
                try:
                    await projects.recap(owner, pid, session)
                except Exception as exc:
                    logger.warning("Automatic project recap failed for %s: %s", pid, exc)
            from core.off_loop import spawn
            spawn(_go(), keep=_TASKS)
            return {"started": True}
        try:
            return await projects.recap(owner, pid, session)
        except projects.ProjectError as exc:
            raise _http(exc)
        except Exception as exc:
            logger.error("Project recap failed for %s: %s", pid, exc)
            raise HTTPException(502, "The summary model did not answer; try again in a moment.")

    def _consent(request: Request) -> None:
        # every action on a run is the user's own: never a tool loopback or an API token
        from core.deps import is_delegated_credential
        from src.tools.runtime.authority import require_user_approval_request
        require_user_approval_request(request)
        if is_delegated_credential(request):
            raise HTTPException(403, "API tokens cannot act on a review.")

    async def _review(owner: str, pid: str) -> dict:
        """``{run, review_walk}``: the review or Restructure run (``guided.view``); ``review_walk`` = the walk of a
        review the user walks alone, with ``ahead`` (its questions: ready | preparing | off), prepared meanwhile."""
        from src.projects import review_ahead, review_lists, review_walk

        def _read():
            row = projects.get(owner, pid, detail=False)
            run = guided.view(owner, pid)
            if not review_lists.self_walk(review_lists.list_of_kind(row.get("kind"))):
                return row, run, None
            walk = review_walk.load(owner, pid)
            return row, run, {**review_walk.view_of(walk, owner), "ahead": review_ahead.state(owner, pid, walk)}
        row, run, alone = await asyncio.to_thread(_read)
        if alone and alone["active"] and row["status"] == projects.ACTIVE:
            review_ahead.kick(owner, pid)
        return {"run": run, "review_walk": alone}

    @router.post("/restructure")
    async def restructure_wiki(request: Request):
        """Library > Wiki Restructure: the owner's Wiki structure project (by kind) made and started, opened
        while its run works, or continued -> ``{project_id, action: started | opened | resumed}``."""
        from src.projects import restructure
        owner = owner_of(request, empty="")
        _consent(request)
        try:
            return await restructure.start(owner)
        except guided.RunError as exc:
            raise _http(exc)
        except projects.ProjectError as exc:
            raise _http(exc)

    @router.post("/review")
    async def review_slice_start(request: Request):
        """"Review this..." ``{kind, value, name?}``: the slice's review project made and started, opened while its
        run works, or continued -> ``{project_id, action, slice, pages}``."""
        from src.projects import review_slice
        from src.vault.store import VaultError
        owner = owner_of(request, empty="")
        _consent(request)
        data = await json_object(request, required=False)
        try:
            return await review_slice.start(owner, data)
        except VaultError as exc:
            raise HTTPException(400, str(exc))
        except guided.RunError as exc:
            raise _http(exc)
        except projects.ProjectError as exc:
            raise _http(exc)

    @router.get("/review/lists")
    async def review_lists_view(request: Request):
        """Review… dialogs: each list review's filters, counts and value choices."""
        from src.projects import review_lists
        owner = owner_of(request, empty="")
        try:
            which = str(request.query_params.get("list") or "").strip().lower() or None
            return {"lists": await asyncio.to_thread(review_lists.lists_view, owner, which)}
        except review_lists.ReviewListError as exc:
            raise HTTPException(400, str(exc))

    def _tell(owner: str, pid: str, text: Optional[str]) -> None:
        """The user's walk / ripple click as their message, so the walking agent wakes on it. None: a walk without the
        agent reached its end, so its run closes."""
        run = guided.active(owner, pid)
        if run is None:
            return
        try:
            if text is None:
                guided.close_walked(run["session_id"])
            else:
                guided.tell(owner, pid, text)
        except guided.RunError:
            pass

    _walk_timers: Dict[str, Any] = {}

    def _walk_steer(owner: str, pid: str, text: Optional[str]) -> None:
        """The walk steer after ``WIKI_REVIEW_WALK_STEER_DELAY`` s; a newer click replaces it."""
        from src.constants import WIKI_REVIEW_WALK_STEER_DELAY
        old = _walk_timers.pop(pid, None)
        if old is not None:
            old.cancel()

        async def _later():
            await asyncio.sleep(WIKI_REVIEW_WALK_STEER_DELAY)
            _walk_timers.pop(pid, None)
            await asyncio.to_thread(_tell, owner, pid, text)
        _walk_timers[pid] = asyncio.get_running_loop().create_task(_later())

    @router.post("/{pid}/review/walk")
    async def review_walk_move(request: Request, pid: str):
        """Review tab walk ``{go: start | next | skip | back | goto, path?, at?}`` (the run's Pause holds it);
        ``at`` = the item on screen: a click on one already left moves nothing."""
        from src.projects import review_lists, review_slice, review_walk
        owner = owner_of(request, empty="")
        _consent(request)
        data = await json_object(request, required=False)
        go = str(data.get("go") or "").strip().lower()
        try:
            if go == "start":
                sl = await asyncio.to_thread(review_slice.slice_for_project, owner, pid)
                if sl is None:
                    raise review_walk.WalkError("Not a wiki review project.")
                walk = await asyncio.to_thread(review_walk.start, owner, pid, sl)
            else:
                walk = await asyncio.to_thread(review_walk.move, owner, pid, go, data.get("path"), at=data.get("at"))
        except review_walk.WalkError as exc:
            raise HTTPException(400, str(exc))
        cur = review_walk.current(walk)
        rest = len(review_walk.left_open(walk))
        where = f"now {review_walk._name(cur)}" if cur else "everything walked" + (
            f", {rest} left with an open question" if rest else "")
        said = {"start": "Start the walk", "next": "Next page (this one is checked)", "skip": "Skip this page",
                "back": "Back to the previous page", "goto": "Go to this page"}.get(go, go)
        # A page with nothing to ask doesn't wake the agent (a model turn each); quick clicks coalesce into one
        # steer, the last position wins
        if review_walk.needs_agent(walk, go) or pid in _walk_timers:
            _walk_steer(owner, pid, None if review_lists.self_walk(walk.get("list")) else f"Walk: {said}; {where}.")
        return await _review(owner, pid)

    @router.post("/{pid}/review/ripple/{rid}")
    async def review_ripple(request: Request, pid: str, rid: str):
        """Ripple batch ``{paths: [...]}`` = apply those rows (one bulk run, Undo) | ``{dismiss}``."""
        from src.projects import review_walk
        from src.tools.impl import review as review_tool
        owner = owner_of(request, empty="")
        _consent(request)
        data = await json_object(request, required=False)
        try:
            if data.get("dismiss"):
                review_walk.get_ripple(owner, pid, rid)
                await asyncio.to_thread(review_walk.finish_ripple, owner, pid, rid, "dismissed")
                text = f"Ripple {rid}: I dismissed it; leave those pages as they are."
                out = {}
            else:
                paths = [str(p) for p in data.get("paths") or [] if str(p or "").strip()]
                if not paths:
                    raise review_walk.WalkError("Tick at least one page, or Dismiss.")
                out = await asyncio.to_thread(review_tool.apply_ripple, owner, pid, rid, paths)
                text = f"Ripple {rid}: I applied the ticked fixes.\n" + out["response"]
        except review_walk.WalkError as exc:
            raise HTTPException(400, str(exc))
        await asyncio.to_thread(_tell, owner, pid, text)
        view = await _review(owner, pid)
        if out.get("undo"):
            view["ripple_undo"] = out["undo"]
        return view

    @router.get("/{pid}/review/run")
    async def review_run(request: Request, pid: str):
        owner = owner_of(request, empty="")
        await _run(projects.get, owner, pid, detail=False)
        return await _review(owner, pid)

    @router.get("/{pid}/review/run/tree")
    async def review_run_tree(request: Request, pid: str):
        """Resulting wiki tree of the plan's table over the wiki now."""
        try:
            return await asyncio.to_thread(guided.tree, owner_of(request, empty=""), pid)
        except guided.RunError as exc:
            raise _http(exc)

    @router.post("/{pid}/review/run/{action}")
    async def review_run_action(request: Request, pid: str, action: str):
        """start | stop | pause | resume | restart ``{message?}`` | change ``{message, exclude?: [{kind move | merge |
        folder | page, ...}]}`` | tell ``{message}``."""
        owner = owner_of(request, empty="")
        _consent(request)
        data = await json_object(request, required=False)
        calls = {"start": (guided.start,), "stop": (guided.stop,), "pause": (guided.pause,), "resume": (guided.resume,),
                 "restart": (guided.restart, data.get("message")), "tell": (guided.tell, data.get("message")),
                 "change": (guided.change, data.get("message"), data.get("exclude"))}
        if action not in calls:
            raise HTTPException(404, "Not found")
        fn, *args = calls[action]
        try:
            await asyncio.to_thread(fn, owner, pid, *args)
        except guided.RunError as exc:
            raise _http(exc)
        return await _review(owner, pid)

    return router
