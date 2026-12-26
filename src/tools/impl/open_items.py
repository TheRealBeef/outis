"""``manage_open_items`` tool (logic src/vault/open_items*.py).

Own tool, apart from the wiki tools. Each change = one vault job + one undo run (journal,
Activity, Undo on the chat card); ``schedule`` adds its new task to the run (Undo moves it to Trash).
"""
from __future__ import annotations

import asyncio
import logging
import json
from typing import Any, Dict, Optional

from src import constants as C
from src.tools.impl._common import tool_args
from src.tools.utils import invalid_args

logger = logging.getLogger(__name__)

TOOL = "manage_open_items"
READ_ACTIONS = frozenset({"query"})
WRITE_ACTIONS = frozenset({"tick", "untick", "answer", "move", "schedule", "unschedule"})
ACTIONS = READ_ACTIONS | WRITE_ACTIONS


def _query(owner, args: Dict[str, Any]) -> Dict[str, Any]:
    from src.vault import open_items_store as ois
    res = ois.query(owner or None, type=args.get("type") or None, status=str(args.get("status") or "open"),
                    folder=args.get("folder") or None, project=args.get("project") or None,
                    tag=args.get("tag") or None, who=args.get("who") or None, before=args.get("before") or None,
                    after=args.get("after") or None, dated=bool(args.get("dated")), text=args.get("text") or None,
                    limit=int(args.get("limit") or 0))
    return {"response": ois.query_text(res), "exit_code": 0, "items": res["items"], "total": res["total"],
            "own_data_result": True}


def _write(owner, action: str, args: Dict[str, Any]) -> Dict[str, Any]:
    from src.vault import open_items_links as links, open_items_store as ois
    ref = args.get("handle")
    if action in ("tick", "untick"):
        out = ois.tick(owner or None, ref, done=action == "tick")
    elif action == "answer":
        out = ois.answer(owner or None, ref, args.get("answer") or "", statement=args.get("as") or "",
                         to=args.get("to") or None, heading=args.get("heading") or None)
    else:
        out = ois.move(owner or None, ref, args.get("to"), args.get("heading") or None)
    links.sync(owner or None)
    return out


# ── schedule / unschedule ─────────────────────────────────────────────────

async def schedule(owner, ref: Any, when: Any, *, duration: Any = None, task_list: Any = None,
                   title: Any = None, mirror: bool = False) -> Dict[str, Any]:
    """Tasks item for an open wiki task line (``when`` in the user's words or ISO). Already scheduled =
    the task's date moves. ``mirror``: also in TickTick (default Outis only). Returns {text, task_id, path, created}."""
    from src.tools.impl import todos
    from src.vault import open_items as oi, open_items_links as links, open_items_store as ois
    path, _anchor, page, _items, item = await asyncio.to_thread(ois.resolve, owner, ref)
    if item["type"] != "task" or item["status"] != "open":
        raise oi.ItemError("Only an open task line can be scheduled.")
    if item.get("form") == "fm":
        raise oi.ItemError("A page to-do (frontmatter todo) can't be scheduled; move it into the page first.")
    when_text = str(when or "").strip()
    if not when_text:
        raise oi.ItemError("schedule needs when (a date or date and time).")
    try:
        moment, _all_day, _tz = todos.parse_when(when_text)
    except ValueError as exc:
        raise oi.ItemError(str(exc))
    from src.vault import stale
    from datetime import timezone
    day = moment.replace(tzinfo=timezone.utc).astimezone(stale.user_tz()).strftime("%Y-%m-%d")
    towner = links._task_owner(owner)
    linked = await asyncio.to_thread(ois.linked_tasks, owner)
    have = linked.get(item.get("block") or "")
    args: Dict[str, Any] = {"start": when_text, "duration": str(duration)} if duration else {"due": when_text}
    if mirror:
        args["mirror"] = "on"
    if have:
        res = await todos.run_task_action(json.dumps({"action": "update", "id": have["id"], **args}), towner)
        if res.get("error"):
            raise oi.ItemError(str(res["error"]))
        await asyncio.to_thread(ois.mark_line, owner, ref, lambda body, it: oi.schedule_line(body, it, day)[0])
        return {"text": f"Rescheduled task {have['id'][:8]} to {when_text}: {item['text']}", "task_id": have["id"],
                "path": path, "created": False}
    block = item.get("block") or oi.new_block_id()
    add = {"action": "add", "title": (str(title or "").strip() or item["text"])[:C.OPEN_ITEMS_TEXT_CHARS], **args}
    add["list"] = str(task_list) if task_list else await asyncio.to_thread(_wiki_list, towner)
    res = await todos.run_task_action(json.dumps(add), towner)
    if res.get("error") or not res.get("id"):
        raise oi.ItemError(str(res.get("error") or "the task was not made"))
    task_id = res["id"]

    def _line(body, it):
        return oi.schedule_line(body, it, day)[0] if it.get("block") else _with_block(body, it, block, day)

    try:
        await asyncio.to_thread(ois.mark_line, owner, ref, _line)
        await asyncio.to_thread(_set_link, towner, task_id, {"page": page.get("id"), "path": path, "block": block,
                                                             "done": False, "prev_due": item.get("due")},
                                {"k": "wiki", "pg": page.get("id"), "b": block, "p": path})
    except Exception:
        await todos.run_task_action(json.dumps({"action": "delete", "id": task_id}), towner)
        raise
    return {"text": f"Scheduled {when_text} as task {task_id[:8]}: {item['text']}", "task_id": task_id,
            "path": path, "created": True}


def _wiki_list(towner: str) -> str:
    from core.database import SessionLocal
    from src.tasks import store as task_store
    with SessionLocal() as db:
        row = task_store.ensure_local_list(db, towner, C.TASK_LIST_WIKI)
        db.commit()
        return row.id


def _with_block(body: str, item: Dict[str, Any], block: str, day: str) -> str:
    """``schedule_line`` with a chosen block id (the one the task's link names)."""
    from src.vault import open_items as oi
    lines = body.split("\n")
    idx = item["line"] - 1
    pre, line = oi._quote_prefix(lines[idx])
    lines[idx] = pre + oi._with_field(line, oi._DUE_RES, day, "📅").rstrip() + f" ^{block}"
    return "\n".join(lines)


def _set_link(towner: str, task_id: str, link: Optional[Dict[str, Any]],
              meta: Optional[Dict[str, Any]] = None) -> None:
    from core.database import SessionLocal, TaskItem
    from src.tasks import write
    with write.owner_lock(towner), SessionLocal() as db:
        row = db.get(TaskItem, task_id)
        if row is None or row.owner != towner:
            raise ValueError("task not found")
        row.wiki_link = json.dumps(link, ensure_ascii=False) if link else None
        if meta is not None:
            row.outis_meta = json.dumps(meta, ensure_ascii=False)
            if row.remote_id and row.sync_pending not in ("create", "delete", "purge"):
                row.sync_pending = "update"
        db.commit()


async def unschedule(owner, ref: Any) -> Dict[str, Any]:
    """Delete the line's task (to Trash) and take the date off the line. Returns {text, task_id, path}."""
    from src.tools.impl import todos
    from src.vault import open_items as oi, open_items_links as links, open_items_store as ois
    path, _anchor, _page, _items, item = await asyncio.to_thread(ois.resolve, owner, ref)
    linked = await asyncio.to_thread(ois.linked_tasks, owner)
    have = linked.get(item.get("block") or "")
    if not have:
        raise oi.ItemError("That line has no scheduled task.")
    res = await todos.run_task_action(json.dumps({"action": "delete", "id": have["id"]}), links._task_owner(owner))
    if res.get("error"):
        raise oi.ItemError(str(res["error"]))
    await asyncio.to_thread(links.sync, owner)
    return {"text": f"Unscheduled (task {have['id'][:8]} in Trash): {item['text']}", "task_id": have["id"],
            "path": path}


async def run_change(owner, action: str, args: Dict[str, Any]) -> Dict[str, Any]:
    """One change under its own vault job + undo run; {text, undo keys...}. Raises ItemError / VaultError."""
    from src.data import bulk_tidy
    from src.tools import list_forms
    run_id = bulk_tidy._new_run_id()
    steps = []
    with bulk_tidy._vault_run(run_id, f"open item {action}"):
        if action == "schedule":
            out = await schedule(owner or None, args.get("handle"), args.get("when") or args.get("due"),
                                       duration=args.get("duration") or None, task_list=args.get("list") or None,
                                       title=args.get("title") or None,
                                       mirror=args.get("mirror") is True or str(args.get("mirror")).lower() in ("true", "on"))
            if out.get("created"):
                steps.append({"op": "discard", "source": "tasks", "id": out["task_id"]})
        elif action == "unschedule":
            out = await unschedule(owner or None, args.get("handle"))
            steps.append({"op": "trash", "source": "tasks", "id": out["task_id"]})
        else:
            out = await asyncio.to_thread(_write, owner, action, args)
    if out.get("unchanged"):
        return {"text": out["text"]}
    undo = list_forms.single_undo(TOOL, action, out.get("path") or str(args.get("handle") or ""), steps,
                                  owner=owner, run_id=run_id, vault_job=True)
    return {"text": out["text"], **undo}


async def do_manage_open_items(content: str, owner: Optional[str] = None,
                               session_id: Optional[str] = None) -> Dict[str, Any]:
    from src.vault import open_items as oi, store as vs
    try:
        args = tool_args(content)
    except ValueError as exc:
        return {"error": str(exc), "exit_code": 1}
    action = str(args.get("action") or "query").replace("-", "_").strip().lower()
    undo = str(args.get("undo") or "").strip()
    if undo:
        from src.tools import list_forms
        return await asyncio.to_thread(list_forms.undo, owner, undo)
    if action not in ACTIONS:
        return invalid_args(f"Unknown action: {action}. manage_open_items actions: {', '.join(sorted(ACTIONS))}.")
    try:
        if action == "query":
            return await asyncio.to_thread(_query, owner, args)
        if not str(args.get("handle") or "").strip():
            return invalid_args(f"{action} needs handle (from a query).")
        if action == "schedule":
            from src.tools.impl import todos
            when_text = str(args.get("when") or args.get("due") or "").strip()
            if not when_text:
                return invalid_args("schedule needs when (a date or date and time).")
            try:
                todos.parse_when(when_text)
            except ValueError as exc:
                return invalid_args(str(exc))
        out = await run_change(owner, action, args)
        text = out.pop("text")
        hint = out.pop("undo_hint", "")
        return {"response": text + ("\n" + hint if hint else ""), "exit_code": 0, **out}
    except (oi.ItemError, vs.VaultError) as exc:
        return {"error": str(exc), "exit_code": 1}
    except Exception as exc:
        logger.error("manage_open_items error: %s", exc, exc_info=True)
        return {"error": str(exc), "exit_code": 1}
