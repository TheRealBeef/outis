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
        from src.agent import lead
        rows = await _run(projects.list_projects, owner, status)
        if rows:
            roles = await asyncio.to_thread(lead.project_roles, owner, [p["id"] for p in rows])
            for p in rows:
                p["lead"] = roles.get(p["id"])
            if board:
                from src.projects import board as project_board
                await asyncio.to_thread(project_board.decorate, owner, rows)
        if board:
            from src.projects import board as project_board
            return {"projects": rows, "board": {"stale_days": C.PROJECT_BOARD_STALE_DAYS,
                                                "sizes": list(C.PROJECT_CODE_SIZES),
                                                "section_words": C.PROJECT_SECTION_WORDS,
                                                "default_category": C.PROJECT_DEFAULT_CATEGORY,
                                                "activity_weeks": C.PROJECT_ACTIVITY_WEEKS,
                                                "refreshing": project_board.refreshing(owner)}}
        return {"projects": rows, "settings": {**projects.settings(), "lead_limits": lead.default_limits(),
                                               "lead_limit_caps": lead.limit_caps(),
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
        """``{name?, goals?, session_id?, hand_off?: {goal, done_when?, limits?: {hours, turns, chats}}, from?}``.
        No name: one is suggested from the goal. ``session_id`` joins as a member chat. ``from``: New project
        from a repo / folder / email / research run (human only; ``from_source.check`` then ``attach``).
        ``hand_off``: a new lead chat starts at once; a failed hand-off removes the new project.
        """
        from src.projects import naming
        owner = owner_of(request, empty="")
        data = await json_object(request, required=False)
        hand = data.get("hand_off")
        if hand is not None:
            _consent(request)
            if not isinstance(hand, dict) or not str(hand.get("goal") or "").strip():
                raise HTTPException(400, "Say what the project should reach (goal).")
        goal = str((hand or {}).get("goal") or "").strip()
        done_when = str((hand or {}).get("done_when") or "").strip()
        goals = str(data.get("goals") or "").strip() or (goal + (f"\n\nDone when: {done_when}" if done_when else ""))
        name = " ".join(str(data.get("name") or "").split())
        suggested = False
        if not name and (goal or goals):
            name, suggested = await naming.suggest_name(owner, goal or goals), True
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
                         folder=str(data.get("folder") or "").strip() or None)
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
            if hand is not None:
                from src.agent import lead
                raw = hand.get("limits") if isinstance(hand.get("limits"), dict) else {}
                try:
                    await lead.hand_off(owner, pid, goal=goal, done_when=done_when, persona=hand.get("persona"),
                                        limits={k: raw.get(k) for k in ("hours", "turns", "chats") if raw.get(k)})
                except lead.LeadError as exc:
                    raise _lead_http(exc)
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
        if hand is not None:
            out["lead"] = await _lead_view(owner, pid)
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
            return {"project": None, "role": None}
        from src.agent import lead
        role = await asyncio.to_thread(lead.chat_role, owner, info["id"], session_id, info["name"])
        return {"project": await _run(projects.get, owner, info["id"], detail=False), "role": role}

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
        """``{name?, delete_days?, review_every? (week | month | year | never, "" = the usual rhythm), stage? (active | paused | done), category?, target? (date, "" clears),
        priority?, progress? ({note?, on?} = one more mark + its Log line, null takes the last one and its Log line back), waiting? ({text, since?}, null clears), picture? (Gallery image id, "" clears), folder? (an existing wiki folder the project joins)}``; a category
        change moves the wiki folder (``moved.job`` = Undo, POST /api/vault/undo)."""
        owner = owner_of(request, empty="")
        data = await json_object(request, required=False)
        kwargs = {k: data[k] for k in ("name", "delete_days", "stage", "category", "folder", "target") if k in data}
        def _save():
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
            return {"path": spot.log_file(owner, where), "entries": spot.in_order(spot.log_entries(owner, where))}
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

    def _lead_http(exc):
        return HTTPException(getattr(exc, "status", 400), str(exc))

    def _consent(request: Request) -> None:
        # every lead action is the user's own: never a tool loopback or an API token
        from core.deps import is_delegated_credential
        from src.tools.runtime.authority import require_user_approval_request
        require_user_approval_request(request)
        if is_delegated_credential(request):
            raise HTTPException(403, "API tokens cannot act on a project lead.")

    async def _walk_alone(owner: str, pid: str) -> Optional[dict]:
        """The walk of a project review (None for any other project); its next questions are prepared meanwhile."""
        from src.projects import review_ahead, review_lists, review_walk

        def _read():
            row = projects.get(owner, pid, detail=False)
            if not review_lists.self_walk(review_lists.list_of_kind(row.get("kind"))):
                return None, None
            walk = review_walk.load(owner, pid)
            return row, {**review_walk.view_of(walk, owner), "ahead": review_ahead.state(owner, pid, walk)}
        row, view = await asyncio.to_thread(_read)
        if view and view["active"] and row["status"] == projects.ACTIVE:
            review_ahead.kick(owner, pid)
        return view

    async def _lead_view(owner: str, pid: str, rid: Optional[str] = None) -> dict:
        """Overview: the project's ``runs`` (active first, then ended) and the picked run's full view (``rid``,
        else the newest active, else the newest). ``review_walk`` = the walk of a review the user walks alone, with
        ``ahead`` (its questions: ready | preparing | off)."""
        from src.agent import lead
        from src.plans import store as plans_store
        alone = await _walk_alone(owner, pid)
        runs = await asyncio.to_thread(lead.runs_for_project, owner, pid)
        pick = rid if rid and any(r["id"] == rid for r in runs) else (runs[0]["id"] if runs else None)
        run = await asyncio.to_thread(lead.run_in_project, owner, pid, pick) if pick else None
        plans = await asyncio.to_thread(lead.member_plans, owner, pid)
        from src.agent import lead_board
        seen = await asyncio.to_thread(lead_board.seen_at, owner, pid)
        if run is None:
            return lead_board.decorate({"run": None, "runs": runs, "plan": None, "slots": None, "review_walk": alone,
                                        "limits": lead.default_limits(), "limit_caps": lead.limit_caps(),
                                        "paused": [], "plans": plans}, seen=seen)
        plan = await asyncio.to_thread(plans_store.current, owner or None, run["session_id"])
        if plan and plan.get("kind") == "plan":
            plan = await asyncio.to_thread(lead.plan_tree, owner, plan, run["workers"])
        slots = await lead.slots(run) if run["status"] == "active" else None
        paused = await asyncio.to_thread(lead.paused_chats, run) if run["status"] == "active" else []
        outs = await asyncio.to_thread(lead_board.outputs, owner, pid, run["workers"])
        return lead_board.decorate({"run": run, "runs": runs, "plan": plan, "slots": slots, "review_walk": alone,
                                    "limits": lead.default_limits(), "limit_caps": lead.limit_caps(),
                                    "paused": paused, "plans": plans}, seen=seen, outputs=outs)

    async def _own_run(owner: str, pid: str, rid: str) -> dict:
        """The owner's run ``rid`` of project ``pid`` (404 otherwise)."""
        from src.agent import lead
        await _run(projects.get, owner, pid, detail=False)
        run = await asyncio.to_thread(lead.run_in_project, owner, pid, rid)
        if run is None:
            raise HTTPException(404, "No such run in this project.")
        return run

    @router.get("/{pid}/lead")
    async def lead_get(request: Request, pid: str, run: str = ""):
        """Overview: ``runs`` + the picked run (``?run=<id>``, else the newest active, else the newest)."""
        owner = owner_of(request, empty="")
        await _run(projects.get, owner, pid, detail=False)
        return await _lead_view(owner, pid, run or None)

    @router.post("/{pid}/lead/seen")
    async def lead_seen(request: Request, pid: str):
        """Since you last looked: marker = ``{at, run?}`` (the view's ``server_now`` on screen) or now."""
        from src.agent import lead_board
        owner = owner_of(request, empty="")
        _consent(request)
        await _run(projects.get, owner, pid, detail=False)
        data = await json_object(request, required=False)
        await asyncio.to_thread(lead_board.mark_seen, owner, pid, data.get("at"))
        return await _lead_view(owner, pid, str(data.get("run") or "") or None)

    @router.post("/{pid}/lead/worker_mode")
    async def lead_worker_mode(request: Request, pid: str):
        """``{mode: serial | parallel, run?}``: workers one at a time keep the local model's cache (the project's
        setting: every run)."""
        from src.agent import lead
        owner = owner_of(request, empty="")
        _consent(request)
        await _run(projects.get, owner, pid, detail=False)
        data = await json_object(request, required=False)
        try:
            await asyncio.to_thread(lead.set_worker_mode, pid, str(data.get("mode") or ""))
        except ValueError as exc:
            raise HTTPException(400, str(exc))
        for rid in await asyncio.to_thread(lead.active_run_ids, owner, pid):
            await lead.schedule(rid)
        return await _lead_view(owner, pid, str(data.get("run") or "") or None)

    @router.post("/{pid}/lead")
    async def lead_hand_off(request: Request, pid: str):
        """Hand off ``{goal, done_when, session_id?, hours?, turns?, chats?, persona?}``: a new run (a project
        may run several leads at once); the view picks it."""
        from src.agent import lead
        owner = owner_of(request, empty="")
        _consent(request)
        data = await json_object(request, required=False)
        try:
            run = await lead.hand_off(owner, pid, goal=data.get("goal"), done_when=data.get("done_when"),
                                      session_id=data.get("session_id"), persona=data.get("persona"),
                                      limits={k: data.get(k) for k in ("hours", "turns", "chats") if data.get(k)})
        except lead.LeadError as exc:
            raise _lead_http(exc)
        return await _lead_view(owner, pid, (run or {}).get("id"))

    @router.post("/{pid}/lead/{rid}/steer")
    async def lead_steer(request: Request, pid: str, rid: str):
        from src.agent import lead
        owner = owner_of(request, empty="")
        _consent(request)
        await _own_run(owner, pid, rid)
        data = await json_object(request, required=False)
        try:
            if data.get("worker"):
                out = await asyncio.to_thread(lead.user_steer_worker, owner, rid, str(data["worker"]), data.get("message"))
            else:
                out = await asyncio.to_thread(lead.user_steer, owner, rid, data.get("message"))
        except lead.LeadError as exc:
            raise _lead_http(exc)
        return {"delivered": out["delivered"], **(await _lead_view(owner, pid, rid))}

    @router.get("/{pid}/lead/{rid}/detail")
    async def lead_detail(request: Request, pid: str, rid: str, step: int = 0, worker: str = ""):
        """Step panel ``?step=<n>`` or ``?worker=<id>`` (Other work)."""
        from src.agent import lead_board
        owner = owner_of(request, empty="")
        await _own_run(owner, pid, rid)
        view = await _lead_view(owner, pid, rid)
        out = await asyncio.to_thread(lead_board.detail, owner, pid, view, step=step or None,
                                      worker=(worker or None) if not step else None)
        if out is None:
            raise HTTPException(404, "No such step or worker in the lead plan.")
        return out

    @router.get("/{pid}/lead/{rid}/outputs")
    async def lead_outputs(request: Request, pid: str, rid: str, limit: int = 0):
        """All outputs of the run's workers, newest first (Show more)."""
        from src.agent import lead_board
        from src.constants import LEAD_OUTPUTS_MAX
        owner = owner_of(request, empty="")
        run = await _own_run(owner, pid, rid)
        n = max(1, min(int(limit or LEAD_OUTPUTS_MAX), LEAD_OUTPUTS_MAX))
        return await asyncio.to_thread(lead_board.outputs, owner, pid, run["workers"], limit=n)

    @router.post("/restructure")
    async def restructure_wiki(request: Request):
        """Library > Wiki Restructure: the owner's Wiki structure project (by kind) made and handed off, opened
        while its lead works, or continued -> ``{project_id, action: started | opened | continued}``."""
        from src.agent import lead
        from src.projects import restructure
        owner = owner_of(request, empty="")
        _consent(request)
        try:
            return await restructure.start(owner)
        except lead.LeadError as exc:
            raise _lead_http(exc)
        except projects.ProjectError as exc:
            raise _http(exc)

    @router.post("/review")
    async def review_slice_start(request: Request):
        """"Review this..." ``{kind, value, name?}``: the slice's review project made and handed off, opened while its
        lead works, or continued -> ``{project_id, action, slice, pages}``."""
        from src.agent import lead
        from src.projects import review_slice
        from src.vault.store import VaultError
        owner = owner_of(request, empty="")
        _consent(request)
        data = await json_object(request, required=False)
        try:
            return await review_slice.start(owner, data)
        except VaultError as exc:
            raise HTTPException(400, str(exc))
        except lead.LeadError as exc:
            raise _lead_http(exc)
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

    def _tell_lead(owner: str, pid: str, text: Optional[str]) -> None:
        """The user's walk / ripple click as a steer, so the walking lead wakes on it (a review project runs
        one lead: `lead._one_run_kind`). None: a walk without the lead reached its end, so its run closes."""
        from src.agent import lead
        for rid in lead.active_run_ids(owner, pid)[:1]:
            try:
                if text is None:
                    lead.close_walked(lead.get(owner, rid)["session_id"])
                else:
                    lead.user_steer(owner, rid, text)
            except lead.LeadError:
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
            await asyncio.to_thread(_tell_lead, owner, pid, text)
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
        where = f"now {review_walk._name(cur)}" if cur else "everything walked"
        said = {"start": "Start the walk", "next": "Next page (this one is checked)", "skip": "Skip this page",
                "back": "Back to the previous page", "goto": "Go to this page"}.get(go, go)
        # A page with nothing to ask doesn't wake the lead (a model turn each); quick clicks coalesce into one
        # steer, the last position wins
        if review_walk.needs_lead(walk, go) or pid in _walk_timers:
            _walk_steer(owner, pid, None if review_lists.self_walk(walk.get("list")) else f"Walk: {said}; {where}.")
        return await _lead_view(owner, pid)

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
        await asyncio.to_thread(_tell_lead, owner, pid, text)
        view = await _lead_view(owner, pid)
        if out.get("undo"):
            view["ripple_undo"] = out["undo"]
        return view

    def _limits_arg(data: dict) -> Optional[dict]:
        raw = data.get("limits") if isinstance(data.get("limits"), dict) else None
        return {k: raw.get(k) for k in ("hours", "turns", "chats") if raw.get(k)} if raw else None

    async def _run_action(request: Request, pid: str, rid: str, fn, *args, **kw) -> dict:
        """One user action on run ``rid`` (consent, ownership, LeadError -> HTTP), then the view of that run."""
        from src.agent import lead
        owner = owner_of(request, empty="")
        _consent(request)
        await _own_run(owner, pid, rid)
        try:
            await asyncio.to_thread(fn, owner, rid, *args, **kw)
        except lead.LeadError as exc:
            raise _lead_http(exc)
        return await _lead_view(owner, pid, rid)

    @router.post("/{pid}/lead/{rid}/start")
    async def lead_start(request: Request, pid: str, rid: str):
        """Start on the brief (projects whose lead waits for it, e.g. Wiki structure)."""
        from src.agent import lead
        return await _run_action(request, pid, rid, lead.user_start)

    @router.post("/{pid}/lead/{rid}/change")
    async def lead_change(request: Request, pid: str, rid: str):
        """Change on the brief ``{message, exclude?: [{kind move | merge | folder | page, ...}]}``: the lead
        revises it; Start still waits."""
        from src.agent import lead
        data = await json_object(request, required=False)
        return await _run_action(request, pid, rid, lead.user_change, data.get("message"), data.get("exclude"))

    @router.get("/{pid}/lead/{rid}/tree")
    async def lead_tree(request: Request, pid: str, rid: str):
        """Resulting wiki tree of the brief's proposal (Restructure / review moves) over the wiki now."""
        from src.agent import lead
        owner = owner_of(request, empty="")
        await _own_run(owner, pid, rid)
        try:
            return await asyncio.to_thread(lead.tree_view, owner, rid)
        except lead.LeadError as exc:
            raise _lead_http(exc)

    @router.post("/{pid}/lead/{rid}/workers/{wid}/stop")
    async def lead_stop_worker(request: Request, pid: str, rid: str, wid: str):
        from src.agent import lead
        return await _run_action(request, pid, rid, lead.user_stop_worker, wid)

    @router.post("/{pid}/lead/{rid}/stop")
    async def lead_stop(request: Request, pid: str, rid: str):
        """Stop this run (the project and its other runs go on)."""
        from src.agent import lead
        return await _run_action(request, pid, rid, lead.user_stop)

    @router.post("/{pid}/lead/{rid}/pause")
    async def lead_pause(request: Request, pid: str, rid: str):
        """Hold the run (no new lead / worker turn or worker start) until Resume."""
        from src.agent import lead
        return await _run_action(request, pid, rid, lead.user_pause)

    @router.post("/{pid}/lead/{rid}/resume")
    async def lead_resume(request: Request, pid: str, rid: str):
        """Resume any pause, or end the lead's wait ``{reset?, limits?: {hours, turns, chats}}`` (Reset & resume:
        counts afresh and / or raised limits; a limit pause needs one or the other, else 409)."""
        from src.agent import lead
        data = await json_object(request, required=False)
        return await _run_action(request, pid, rid, lead.user_resume, _limits_arg(data), bool(data.get("reset")))

    @router.post("/{pid}/lead/{rid}/restart")
    async def lead_restart(request: Request, pid: str, rid: str):
        """Reopen an ended run ``{message?, limits?}`` (same goal, brief and plan; counts afresh; the message = the
        user's words to the lead)."""
        from src.agent import lead
        data = await json_object(request, required=False)
        return await _run_action(request, pid, rid, lead.restart, message=data.get("message"),
                                 limits=_limits_arg(data))

    @router.post("/{pid}/lead/{rid}/report")
    async def lead_report(request: Request, pid: str, rid: str):
        """Report now (also sent as a notification)."""
        from src.agent import lead
        owner = owner_of(request, empty="")
        _consent(request)
        await _own_run(owner, pid, rid)
        rep = await asyncio.to_thread(lead.send_report, rid)
        return {"report": rep, **(await _lead_view(owner, pid, rid))}

    return router
