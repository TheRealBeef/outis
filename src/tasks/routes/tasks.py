"""/api/todos, Tasks panel API. TickTick sync: src/integrations/routes/ticktick.py."""
from __future__ import annotations

from core.off_loop import off_loop
import asyncio
import logging
from typing import List, Optional, Union

from fastapi import APIRouter, Depends, File, HTTPException, Query, Request, UploadFile
from pydantic import BaseModel

from core.deps import require_user
from src.settings.user_time import browser_timezone, user_timezone
from core.request_body import json_object

logger = logging.getLogger(__name__)


class ItemBody(BaseModel):
    """Agent-tool fields; dates natural or ISO."""
    title: Optional[str] = None
    new_title: Optional[str] = None
    list: Optional[str] = None
    content: Optional[str] = None
    kind: Optional[str] = None
    due: Optional[str] = None
    start: Optional[str] = None
    duration: Optional[str] = None
    all_day: Optional[bool] = None
    repeat: Optional[str] = None
    repeat_from: Optional[str] = None
    reminders: Optional[List[str]] = None
    priority: Optional[str] = None
    tags: Optional[List[str]] = None
    checklist: Optional[List] = None
    parent: Optional[str] = None
    column: Optional[str] = None
    draft: Optional[bool] = None
    mirror: Optional[str] = None
    mirror_list: Optional[str] = None
    # Outis-only data (pinned: never synced; the rest rides as ids in the ```outis block)
    pinned: Optional[bool] = None
    project: Optional[str] = None
    blocked_by: Optional[List[str]] = None
    estimate: Optional[Union[int, str]] = None


class DraftsBody(BaseModel):
    """Unedited drafts to drop; none = all."""
    ids: Optional[List[str]] = None


class ListBody(BaseModel):
    name: Optional[str] = None
    kind: Optional[str] = None
    color: Optional[str] = None
    closed: Optional[bool] = None
    folder_id: Optional[str] = None
    view_mode: Optional[str] = None
    icon: Optional[str] = None
    local_only: Optional[bool] = None


class OrderBody(BaseModel):
    ids: List[str] = []


class WontDoBody(BaseModel):
    on: bool = True


class NameBody(BaseModel):
    name: str = ""
    color: Optional[str] = None


def setup_todo_routes() -> APIRouter:
    router = APIRouter(prefix="/api/todos", tags=["todos"], dependencies=[Depends(browser_timezone)])

    @router.get("/reminders")
    async def reminders_status(request: Request):
        """Effective task-reminder state (Settings > Notifications)."""
        owner = require_user(request)
        from src.tasks import external, reminders

        def _read():
            return {"reminders": bool(reminders.reminders_enabled(owner)),
                    "reminders_allowed": bool(reminders.reminders_allowed(owner)),
                    "synced": bool(external.synced(owner))}
        return await asyncio.to_thread(_read)

    @router.get("/lists")
    async def get_lists(request: Request, include_closed: bool = False):
        owner = require_user(request)
        from core.database import SessionLocal
        from src.tasks import store

        def _read():
            with SessionLocal() as db:
                counts = store.open_counts(db, owner)
                return [store.list_dict(l, open_count=counts.get(l.id, 0))
                        for l in store.load_lists(db, owner, include_closed=include_closed)]
        import asyncio
        return {"lists": await asyncio.to_thread(_read)}

    @router.get("/items")
    async def get_items(request: Request, view: str = "today", list_id: Optional[str] = None,
                        days: int = 7, q: Optional[str] = None, tag: Optional[str] = None,
                        limit: Optional[int] = Query(None, ge=1, le=500), offset: int = Query(0, ge=0),
                        filter_id: Optional[str] = None, project: Optional[str] = None):
        owner = require_user(request)
        from core.database import SessionLocal
        from src.tasks import store
        tz = user_timezone()

        def _read():
            with SessionLocal() as db:
                lists = store.lists_by_id(db, owner)
                if view == "filter":
                    from src.tasks import filters as task_filters
                    saved = task_filters.find(owner, filter_id or "")
                    if saved is None:
                        raise HTTPException(404, "Filter not found")
                    rows = task_filters.query(db, owner, saved, viewer_tz=tz, search=q)
                    rows = rows[offset:offset + limit] if limit else rows[:500]
                    return store.annotate(db, owner, store.serialize(rows, lists, tz))
                if project:
                    from src.tasks.write import task_meta
                    rows = [r for v in ("all", "completed") for r in
                            store.query_items(db, owner, v, viewer_tz=tz, search=q, limit=None)
                            if task_meta(r)["project"] == project]
                    return store.annotate(db, owner, store.serialize(rows[:500], lists, tz))
                if limit is None:
                    rows = store.query_items(db, owner, view, list_id=list_id, days=days, viewer_tz=tz, search=q,
                                             tag=tag)
                else:
                    rows = store.query_items(db, owner, view, list_id=list_id, days=days, viewer_tz=tz, search=q,
                                             tag=tag, limit=None)[offset:offset + limit]
                return store.annotate(db, owner, store.serialize(rows, lists, tz))
        import asyncio
        return {"view": view, "items": await asyncio.to_thread(_read)}

    @router.get("/counts")
    async def get_counts(request: Request, days: int = 7):
        """Open task counts of Today / Next N days (phone drawer), no item bodies."""
        owner = require_user(request)
        from core.database import SessionLocal
        from src.tasks import store
        tz = user_timezone()

        def _read():
            with SessionLocal() as db:
                return {view: len(store.query_items(db, owner, view, days=days, viewer_tz=tz, limit=None))
                        for view in ("today", "upcoming")}
        import asyncio
        return await asyncio.to_thread(_read)

    @router.get("/calendar")
    async def calendar(request: Request, start: str, end: str, include_done: bool = True):
        """Dated tasks for calendar view. ISO start/end."""
        owner = require_user(request)
        from datetime import datetime, timezone
        from core.database import SessionLocal
        from src.tasks import store

        def _utc(value: str):
            try:
                moment = datetime.fromisoformat(value.replace("Z", "+00:00"))
            except ValueError:
                raise HTTPException(400, "start/end must be ISO dates")
            if moment.tzinfo is None:
                moment = moment.replace(tzinfo=user_timezone())
            return moment.astimezone(timezone.utc).replace(tzinfo=None)
        lo, hi = _utc(start), _utc(end)
        if hi <= lo or (hi - lo).days > 400:
            raise HTTPException(400, "range must be positive and at most 400 days")
        tz = user_timezone()

        def _read():
            with SessionLocal() as db:
                return store.calendar_feed(db, owner, lo, hi, viewer_tz=tz, include_done=include_done)
        import asyncio
        return {"events": await asyncio.to_thread(_read)}

    @router.post("/import-ics")
    async def import_ics(request: Request, file: UploadFile = File(...), list_id: str = ""):
        """.ics events -> dated tasks, dedup on title + start."""
        import json as _json
        import re as _re
        from datetime import datetime as _dt
        from icalendar import Calendar as _ICalendar
        from core.database import SessionLocal, TaskItem
        from src.mail.calendar_import import task_args_from_event, without_repeat
        from src.tools.impl.todos import run_task_action, parse_when
        from src.documents.upload_limits import ICS_MAX_BYTES, read_upload_limited
        owner = require_user(request)
        raw = await read_upload_limited(file, ICS_MAX_BYTES, "ICS file")
        try:
            cal = _ICalendar.from_ical(raw)
        except Exception as exc:
            raise HTTPException(400, f"Invalid ICS file: {exc}")
        added, skipped, skipped_reasons = [], 0, []
        for comp in cal.walk():
            if comp.name != "VEVENT" or not comp.get("dtstart"):
                continue
            start = comp.get("dtstart").dt
            end = comp.get("dtend").dt if comp.get("dtend") else None
            args = task_args_from_event(
                summary=str(comp.get("summary") or ""), dtstart=start.isoformat(),
                dtend=end.isoformat() if end is not None else None, all_day=not isinstance(start, _dt),
                description=str(comp.get("description") or ""), location=str(comp.get("location") or ""),
                rrule=comp.get("rrule").to_ical().decode() if comp.get("rrule") else "",
                timezone=getattr(getattr(start, "tzinfo", None), "key", None))
            if args.get("repeat") == "none":
                args.pop("repeat")
            if list_id:
                args["list"] = list_id
            try:
                start_at = parse_when(args["start"])[0]
            except ValueError:
                skipped += 1
                continue

            def _exists():
                with SessionLocal() as db:
                    return db.query(TaskItem).filter(TaskItem.owner == owner, TaskItem.deleted_at.is_(None),
                                                     TaskItem.title == args["title"],
                                                     TaskItem.start_at == start_at).first() is not None
            if await asyncio.to_thread(_exists):
                skipped += 1
                continue
            out = await run_task_action(_json.dumps({"action": "add", **args}), owner=owner)
            if out.get("exit_code") and args.get("repeat"):
                out = await run_task_action(_json.dumps({"action": "add", **without_repeat(args)}), owner=owner)
            if out.get("exit_code"):
                skipped += 1
                skipped_reasons.append({"title": args.get("title") or "",
                                        "reason": str(out.get("error") or "could not add")[:200]})
                continue
            found = _re.search(r"\(id: ([0-9a-f]{32})\)", out.get("output") or "")
            if found:
                added.append(found.group(1))
        return {"ok": True, "added": len(added), "skipped": skipped, "ids": added,
                "skipped_reasons": skipped_reasons}

    @router.get("/items/{item_id}/subtasks")
    @off_loop
    async def get_subtasks(request: Request, item_id: str):
        """Subtasks, open and done."""
        owner = require_user(request)
        from core.database import SessionLocal, TaskItem
        from src.tasks import store
        tz = user_timezone()
        with SessionLocal() as db:
            rows = db.query(TaskItem).filter(TaskItem.owner == owner, TaskItem.parent_id == item_id,
                                             TaskItem.deleted_at.is_(None)).all()
            rows.sort(key=lambda r: (int(r.status or 0) != 0, int(r.sort_order or 0)))
            return {"items": store.serialize(rows, store.lists_by_id(db, owner), tz)}

    @router.get("/items/{item_id}")
    @off_loop
    async def get_item(request: Request, item_id: str):
        owner = require_user(request)
        from core.database import SessionLocal, TaskItem
        from src.tasks import store
        with SessionLocal() as db:
            row = db.get(TaskItem, item_id)
            if row is None or row.owner != owner or row.deleted_at is not None:
                raise HTTPException(404, "Task not found")
            return store.annotate(db, owner, [store.item_dict(row, store.lists_by_id(db, owner),
                                                             viewer_tz=user_timezone())])[0]

    # ── writes (local first, then pushed) ─────────────────────────────────────
    async def _tool(owner: str, args: dict, *, draft: bool = False) -> dict:
        import json as _json
        from src.tools.impl.todos import run_task_action
        out = await run_task_action(_json.dumps(args), owner=owner, draft=draft)
        if out.get("exit_code"):
            raise HTTPException(400, out.get("error") or "invalid request")
        return out

    def _args(body: ItemBody) -> dict:
        return {k: v for k, v in body.model_dump().items() if v is not None}

    def _entity_scan(request: Request, owner: str, item_id: str) -> None:
        """Saved task feeds Entities; worker thread, never raises."""
        try:
            import json as _json
            from core.database import SessionLocal, TaskItem
            from src.entities.extraction import item_text, schedule_from_request
            with SessionLocal() as db:
                row = db.query(TaskItem).filter(TaskItem.owner == owner, TaskItem.id == item_id,
                                                TaskItem.deleted_at.is_(None)).first()
                if row is None:
                    return
                checklist = []
                try:
                    checklist = [c.get("title") for c in _json.loads(row.checklist or "[]") if isinstance(c, dict)]
                except Exception:
                    checklist = []
                text = item_text(row.title, "\n".join(x for x in (row.content, getattr(row, "desc", None)) if x),
                                 checklist)
            schedule_from_request(request, owner, "task", item_id, text)
        except Exception:
            logger.debug("Entity scan of a saved task not started", exc_info=True)

    @router.post("/items")
    async def create_item(request: Request, body: ItemBody):
        owner = require_user(request)
        args = _args(body)
        draft = bool(args.pop("draft", False))
        out = await _tool(owner, {"action": "add", **args}, draft=draft)
        import re as _re
        added = _re.search(r"#todo-([A-Za-z0-9_-]+)\)", out.get("output") or "")
        if added and not draft:
            await asyncio.to_thread(_entity_scan, request, owner, added.group(1))
        return {"ok": True, "message": out.get("output"), "id": added.group(1) if added else None}

    @router.post("/drafts/discard")
    async def discard_drafts(request: Request, body: DraftsBody):
        """Purge unedited Calendar "+ New" drafts."""
        owner = require_user(request)
        from core.database import SessionLocal
        from src.tasks import write

        def _run():
            with write.owner_lock(owner), SessionLocal() as db:
                n = write.discard_drafts(db, owner, ids=body.ids)
                db.commit()
                return n
        n = await asyncio.to_thread(_run)
        return {"ok": True, "discarded": n}

    @router.get("/runs")
    async def list_task_runs(request: Request):
        from src.tasks import batches
        from src.tasks.store import task_owner
        owner = task_owner(require_user(request))
        return {"runs": await asyncio.to_thread(batches.recent, owner)}

    @router.get("/runs/{run_id}")
    async def get_task_run(request: Request, run_id: str):
        from src.tasks import batches
        from src.tasks.store import task_owner
        owner = task_owner(require_user(request))
        try:
            return await asyncio.to_thread(batches.get, owner, run_id)
        except batches.BatchError as exc:
            raise HTTPException(exc.status, str(exc))

    @router.post("/runs/{run_id}/undo")
    async def undo_task_run(request: Request, run_id: str):
        from core.deps import is_delegated_credential
        from src.tasks import batches
        from src.tasks.store import task_owner
        from src.tools.runtime.authority import require_user_approval_request
        owner = task_owner(require_user(request))
        require_user_approval_request(request)
        if is_delegated_credential(request):
            raise HTTPException(403, "API tokens cannot undo task changes.")
        try:
            return await asyncio.to_thread(batches.undo, owner, run_id)
        except batches.BatchError as exc:
            raise HTTPException(exc.status, str(exc))

    def _require_item(owner: str, item_id: str) -> None:
        """Gone id -> 404, not 400, so Calendar can recreate draft."""
        from core.database import SessionLocal, TaskItem
        with SessionLocal() as db:
            row = db.get(TaskItem, item_id)
            if row is None or row.owner != (owner or "") or row.deleted_at is not None:
                raise HTTPException(404, "Task not found")

    @router.patch("/items/{item_id}")
    async def update_item(request: Request, item_id: str, body: ItemBody):
        owner = require_user(request)
        await asyncio.to_thread(_require_item, owner, item_id)
        args = _args(body)
        args.pop("draft", None)
        pinned = args.pop("pinned", None)
        if pinned is not None:
            await _write(owner, lambda db, w: w.set_pinned(db, owner, item_id, bool(pinned)).id)
            if not args:
                return {"ok": True, "message": "Pinned" if pinned else "Unpinned"}
        if "title" in args:
            args["new_title"] = args.pop("title")
        out = await _tool(owner, {"action": "update", "id": item_id, **args})
        if any(k in args for k in ("new_title", "content", "desc", "checklist")):
            await asyncio.to_thread(_entity_scan, request, owner, item_id)
        return {"ok": True, "message": out.get("output")}

    @router.post("/items/{item_id}/complete")
    async def complete_item(request: Request, item_id: str, done: bool = True):
        owner = require_user(request)
        await asyncio.to_thread(_require_item, owner, item_id)
        await _tool(owner, {"action": "complete" if done else "reopen", "id": item_id})
        return {"ok": True}

    @router.post("/items/{item_id}/wont-do")
    async def wont_do_item(request: Request, item_id: str, body: WontDoBody):
        """Won't do (status -1) on / off."""
        owner = require_user(request)
        await asyncio.to_thread(_require_item, owner, item_id)
        await _write(owner, lambda db, w: w.set_wont_do(db, owner, item_id, body.on).id)
        return {"ok": True}

    @router.post("/items/order")
    async def order_items(request: Request, body: OrderBody):
        """Board lane order (synced sort_order)."""
        owner = require_user(request)
        ids = await _write(owner, lambda db, w: [r.id for r in w.reorder_items(db, owner, body.ids)])
        return {"ok": True, "ids": ids}

    @router.post("/items/{item_id}/checklist/{item_key}")
    async def check_item(request: Request, item_id: str, item_key: str, done: bool = True):
        owner = require_user(request)
        await _tool(owner, {"action": "check_item" if done else "uncheck_item", "id": item_id, "item": item_key})
        return {"ok": True}

    @router.delete("/items/{item_id}")
    async def delete_item(request: Request, item_id: str):
        owner = require_user(request)
        await _tool(owner, {"action": "delete", "id": item_id})
        return {"ok": True, "undo": {"source": "tasks", "id": item_id}}

    @router.post("/items/{item_id}/dismiss-conflict")
    async def dismiss_conflict(request: Request, item_id: str):
        owner = require_user(request)
        import asyncio
        from core.database import SessionLocal
        from src.tasks import write as tasks_write

        def _run():
            with tasks_write.owner_lock(owner), SessionLocal() as db:
                tasks_write.dismiss_conflict(db, owner, item_id)
                db.commit()
        await asyncio.to_thread(_run)
        return {"ok": True}

    async def _list_write(owner: str, fn):
        import asyncio
        from core.database import SessionLocal
        from src.tasks import external, store as tasks_store, write as tasks_write

        def _run():
            with tasks_write.owner_lock(owner), SessionLocal() as db:
                row = fn(db, tasks_write)
                db.commit()
                return tasks_store.list_dict(row) if row is not None else None
        try:
            result = await asyncio.to_thread(_run)
        except tasks_write.TodoError as exc:
            raise HTTPException(400, str(exc))
        external.changed(owner)
        return result

    @router.post("/lists")
    async def create_list(request: Request, body: ListBody):
        owner = require_user(request)
        return await _list_write(owner, lambda db, w: w.create_list(db, owner, body.name or "", kind=body.kind or "task",
                                                                     color=body.color, icon=body.icon,
                                                                     folder_id=body.folder_id,
                                                                     local_only=bool(body.local_only)))

    @router.patch("/lists/{list_id}")
    async def update_list(request: Request, list_id: str, body: ListBody):
        owner = require_user(request)
        return await _list_write(owner, lambda db, w: w.update_list(db, owner, list_id, name=body.name,
                                                                     color=body.color, closed=body.closed,
                                                                     folder_id=body.folder_id,
                                                                     view_mode=body.view_mode, icon=body.icon,
                                                                     local_only=body.local_only))

    def _delete_info(owner: str, list_id: str) -> dict:
        from core.database import SessionLocal
        from src.tasks import store as tasks_store
        with SessionLocal() as db:
            info = tasks_store.list_delete_info(db, owner, list_id)
        if info is None:
            raise HTTPException(404, "List not found")
        return info

    @router.get("/lists/{list_id}/delete-info")
    async def list_delete_info(request: Request, list_id: str):
        """delete-confirm counts for list."""
        owner = require_user(request)
        return await asyncio.to_thread(_delete_info, owner, list_id)

    @router.delete("/lists/{list_id}")
    async def delete_list(request: Request, list_id: str, confirm: bool = False):
        """Delete list + tasks; no confirm=true -> 409 with counts."""
        owner = require_user(request)
        info = await asyncio.to_thread(_delete_info, owner, list_id)
        if not confirm:
            raise HTTPException(409, {**info, "confirm_required": True})
        await _list_write(owner, lambda db, w: w.delete_list(db, owner, list_id))
        return {"ok": True, "undo": {"source": "task_lists", "id": list_id}}

    # ── folders, columns, tags ────────────────────────────────────────────────
    async def _write(owner: str, fn):
        import asyncio
        from core.database import SessionLocal
        from src.tasks import external, write as tasks_write

        def _run():
            with tasks_write.owner_lock(owner), SessionLocal() as db:
                out = fn(db, tasks_write)
                db.commit()
                return out
        try:
            result = await asyncio.to_thread(_run)
        except tasks_write.TodoError as exc:
            raise HTTPException(400, str(exc))
        external.changed(owner)
        return result

    @router.get("/folders")
    @off_loop
    async def get_folders(request: Request):
        owner = require_user(request)
        from core.database import SessionLocal, TaskFolder
        with SessionLocal() as db:
            rows = db.query(TaskFolder).filter(TaskFolder.owner == owner, TaskFolder.deleted_at.is_(None)).all()
            return {"folders": [{"id": f.id, "name": f.name, "sort_order": int(f.sort_order or 0)}
                                for f in sorted(rows, key=lambda f: (int(f.sort_order or 0), f.name or ""))]}

    @router.post("/folders")
    async def create_folder(request: Request, body: NameBody):
        owner = require_user(request)
        return await _write(owner, lambda db, w: {"id": w.create_folder(db, owner, body.name).id, "name": body.name})

    @router.patch("/folders/{folder_id}")
    async def rename_folder(request: Request, folder_id: str, body: NameBody):
        owner = require_user(request)
        return await _write(owner, lambda db, w: {"id": w.rename_folder(db, owner, folder_id, body.name).id,
                                                  "name": body.name})

    @router.delete("/folders/{folder_id}")
    async def delete_folder(request: Request, folder_id: str):
        owner = require_user(request)
        undo = await _write(owner, lambda db, w: w.delete_folder(db, owner, folder_id))
        return {"ok": True, "undo": undo}

    @router.post("/folders/restore")
    async def restore_folder(request: Request):
        """Undo folder delete; place and lists restored."""
        owner = require_user(request)
        body = await json_object(request)
        undo = (body or {}).get("undo") if isinstance(body, dict) else None
        return await _write(owner, lambda db, w: {"id": w.restore_folder(db, owner, undo).id})

    def _column_dict(c) -> dict:
        # ``synced``: TickTick API can't delete sections
        return {"id": c.id, "name": c.name, "sort_order": int(c.sort_order or 0),
                "synced": bool(c.remote_id), "sync_pending": c.sync_pending}

    @router.get("/lists/{list_id}/columns")
    @off_loop
    async def get_columns(request: Request, list_id: str):
        owner = require_user(request)
        from core.database import SessionLocal, TaskColumn
        with SessionLocal() as db:
            rows = db.query(TaskColumn).filter(TaskColumn.owner == owner, TaskColumn.list_id == list_id,
                                               TaskColumn.sync_pending.is_distinct_from("delete")).all()
            return {"columns": [_column_dict(c) for c in sorted(rows, key=lambda c: int(c.sort_order or 0))]}

    @router.post("/lists/order")
    async def order_lists(request: Request, body: OrderBody):
        owner = require_user(request)
        rows = await _write(owner, lambda db, w: [r.id for r in w.reorder_lists(db, owner, body.ids)])
        return {"ok": True, "ids": rows}

    @router.post("/lists/{list_id}/columns")
    async def create_column(request: Request, list_id: str, body: NameBody):
        owner = require_user(request)
        return await _write(owner, lambda db, w: _column_dict(w.create_column(db, owner, list_id, body.name)))

    @router.post("/lists/{list_id}/columns/order")
    async def order_columns(request: Request, list_id: str, body: OrderBody):
        owner = require_user(request)
        rows = await _write(owner, lambda db, w: [r.id for r in w.reorder_columns(db, owner, list_id, body.ids)])
        return {"ok": True, "ids": rows}

    @router.patch("/columns/{column_id}")
    async def rename_column(request: Request, column_id: str, body: NameBody):
        owner = require_user(request)
        return await _write(owner, lambda db, w: _column_dict(w.rename_column(db, owner, column_id, body.name)))

    @router.delete("/columns/{column_id}")
    async def delete_column(request: Request, column_id: str):
        owner = require_user(request)
        undo = await _write(owner, lambda db, w: w.delete_column(db, owner, column_id))
        return {"ok": True, "undo": undo}

    @router.post("/columns/restore")
    async def restore_column(request: Request):
        """Undo section delete; place and tasks restored."""
        owner = require_user(request)
        body = await json_object(request)
        undo = (body or {}).get("undo") if isinstance(body, dict) else None
        return await _write(owner, lambda db, w: _column_dict(w.restore_column(db, owner, undo)))

    @router.get("/tags")
    @off_loop
    async def get_tags(request: Request):
        owner = require_user(request)
        from core.database import SessionLocal, TaskItem, TaskTag
        from src.tasks.fields import clean_color
        from core.jsonutil import loads_or
        with SessionLocal() as db:
            counts: dict[str, int] = {}
            for (raw,) in db.query(TaskItem.tags).filter(TaskItem.owner == owner, TaskItem.status == 0,
                                                         TaskItem.deleted_at.is_(None)).all():
                for tag in loads_or(raw, []):
                    counts[str(tag).lower()] = counts.get(str(tag).lower(), 0) + 1
            rows = {t.name: t for t in db.query(TaskTag).filter(TaskTag.owner == owner).all()}
            names = sorted(set(rows) | set(counts))
            return {"tags": [{"name": n, "label": (rows[n].label if n in rows else n),
                              "color": (clean_color(rows[n].color) if n in rows else None), "open_count": counts.get(n, 0)}
                             for n in names]}

    @router.post("/tags")
    async def create_tag(request: Request, body: NameBody):
        owner = require_user(request)
        return await _write(owner, lambda db, w: {"name": w.create_tag(db, owner, body.name, color=body.color).name})

    from src.tasks.routes.parity import add_parity_routes
    add_parity_routes(router)
    from src.tasks.routes.extras import add_extras_routes
    add_extras_routes(router)
    return router
