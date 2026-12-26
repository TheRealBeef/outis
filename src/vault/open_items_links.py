"""Wiki open items <-> Tasks (scheduling), @me question cards, Needs you (knowledge.md "Open items").

Schedule: a Tasks item (task engine, so TickTick syncs it) with ``wiki:<Page>#^<block>`` in its notes and
``task_items.wiki_link`` {page, path, block, done, prev_due, off}; the line gets ``📅 date`` and a block id, so
the link survives edits, moves and renames. ``sync(owner)`` (each reminder tick via ``tasks.tick``, and right
after a local change) settles both sides: a tick on either side ticks the other (``done`` = the last agreed
state); a deleted task un-schedules the line (date back to what it was, app block id dropped; line stays open),
a restored one links again. A line that is gone leaves the task alone.
"""
from __future__ import annotations

import json
import logging
import threading
from typing import Any, Dict, List, Optional

from src import constants as C
from src.vault import open_items as oi
from src.vault import open_items_store as ois

logger = logging.getLogger(__name__)

_LOCKS: Dict[str, threading.Lock] = {}
_LOCKS_GUARD = threading.Lock()
_DIRTY: set = set()


def _lock(owner: str) -> threading.Lock:
    with _LOCKS_GUARD:
        return _LOCKS.setdefault(owner, threading.Lock())


def note_changed(owner) -> None:
    """A page's items changed: the next tick looks at links and @me questions of this owner."""
    with _LOCKS_GUARD:
        _DIRTY.add(str(owner or ""))


def _task_owner(owner) -> str:
    from src.tasks.store import task_owner
    return task_owner(owner or None)


def _locations(owner) -> Dict[str, Dict[str, Any]]:
    """block id -> {page_id, path, item} over the owner's tracked pages."""
    out: Dict[str, Dict[str, Any]] = {}
    for pid, path, _title, _fm, items in ois._page_rows(owner):
        for it in items:
            if it.get("block"):
                out.setdefault(it["block"], {"page_id": pid, "path": path, "item": it})
    return out


def _sync_actor():
    from src.vault import history as vault_history
    return vault_history.default_actor("system", reason="task sync")


# ── sync ──────────────────────────────────────────────────────────────────

def sync(owner) -> Dict[str, int]:
    """Settle every linked line / task pair of ``owner`` and the @me question cards. Never raises."""
    key = str(owner or "")
    lock = _lock(key)
    if not lock.acquire(blocking=False):
        return {}
    try:
        with _LOCKS_GUARD:
            _DIRTY.discard(key)
        out = _sync_links(owner)
        out["questions"] = _sync_questions(owner)
        return out
    except Exception:
        logger.warning("open items sync for %r failed", key, exc_info=True)
        return {}
    finally:
        lock.release()


def _sync_links(owner) -> Dict[str, int]:
    from core.database import SessionLocal, TaskItem
    towner = _task_owner(owner)
    with SessionLocal() as db:
        rows = [(r.id, json.loads(r.wiki_link or "{}") or {}, r.deleted_at is not None, int(r.status or 0))
                for r in db.query(TaskItem).filter(TaskItem.owner == towner, TaskItem.wiki_link.isnot(None)).all()]
    if not rows:
        return {"lines": 0, "tasks": 0}
    where = _locations(owner)
    lines = tasks = 0
    links: Dict[str, Dict[str, Any]] = {}
    task_done: Dict[str, bool] = {}
    with _sync_actor():
        for tid, link, deleted, status in rows:
            found = where.get(str(link.get("block") or ""))
            new = dict(link)
            if deleted:
                if found and not link.get("off") and found["item"]["status"] == "open":
                    ref = oi.handle(found["path"], found["item"])
                    try:
                        ois.mark_line(owner, ref, lambda body, it, p=link.get("prev_due"): oi.unschedule_line(body, it, p))
                        lines += 1
                    except Exception:
                        logger.info("line of deleted task %s not unscheduled", tid, exc_info=True)
                new["off"] = True
            elif found:
                new.pop("off", None)
                new["path"] = found["path"]
                new["page"] = found["page_id"]
                it = found["item"]
                t_done = status == 2
                l_done = it["status"] in ("done", "cancelled")
                last = bool(link.get("done"))
                if t_done != last and l_done == last:
                    try:
                        ois.tick(owner, oi.handle(found["path"], it), done=t_done)
                        lines += 1
                    except Exception:
                        logger.info("line of task %s not ticked", tid, exc_info=True)
                        continue
                    new["done"] = t_done
                elif l_done != last and t_done == last:
                    task_done[tid] = l_done
                    new["done"] = l_done
                elif t_done != last:
                    new["done"] = t_done
            if new != link:
                links[tid] = new
    if links or task_done:
        from src.tasks import external, write
        with write.owner_lock(towner):
            with SessionLocal() as db:
                for tid, done in task_done.items():
                    try:
                        write.set_done(db, towner, tid, done)
                        tasks += 1
                    except write.TodoError:
                        pass
                for tid, link in links.items():
                    row = db.get(TaskItem, tid)
                    if row is not None:
                        row.wiki_link = json.dumps(link, ensure_ascii=False)
                db.commit()
        if task_done:
            try:
                external.changed(towner)
            except Exception:
                logger.debug("task sync push not queued", exc_info=True)
    return {"lines": lines, "tasks": tasks}


def tick() -> None:
    """``tasks.tick``: owners with linked tasks or changed pages."""
    from core.database import SessionLocal, TaskItem
    try:
        with SessionLocal() as db:
            owners = {o or "" for (o,) in db.query(TaskItem.owner).filter(TaskItem.wiki_link.isnot(None)).distinct()}
    except Exception:
        owners = set()
    with _LOCKS_GUARD:
        owners |= set(_DIRTY)
    for owner in owners:
        sync(owner or None)


def on_tasks_changed(owner) -> None:
    """``tasks.changed``: a local task write; settle its links now (off the caller's thread)."""
    from core import off_loop
    try:
        off_loop.fire(sync, owner or None)
    except Exception:
        logger.debug("open items sync not started", exc_info=True)


# ── @me questions -> question cards ───────────────────────────────────────

def _me(item: Dict[str, Any]) -> bool:
    return any(o.casefold() in C.OPEN_ITEM_ME for o in item.get("owners") or [])


def _cards(owner) -> List[Any]:
    from core.database import SessionLocal, UserQuestion
    with SessionLocal() as db:
        rows = db.query(UserQuestion).filter(UserQuestion.owner == str(owner or ""),
                                             UserQuestion.source == C.OPEN_ITEMS_QUESTION_SOURCE).all()
        for r in rows:
            db.expunge(r)
    return rows


def _sync_questions(owner) -> int:
    """Open @me questions get one card each (once: an answered / dismissed card is not made again); a card
    whose question was answered or removed on the page closes."""
    from src.questions import form as qform, store as qstore
    open_qs, chats = {}, {}
    for _pid, path, _title, fm, items in ois._page_rows(owner):
        for it in items:
            if it["type"] == "question" and it["status"] == "open" and _me(it):
                open_qs[(path, it["text"])] = it
                chats[path] = str(fm.get("session") or "").strip() or None
    made = 0
    known = {}
    for r in _cards(owner):
        title = (json.loads(r.form or "{}") or {}).get("title") or ""
        known[(r.page or "", title)] = r
    stale = [r.id for (key, r) in known.items() if r.status == "open" and key not in open_qs]
    if stale:
        qstore.close(stale, "answered or removed on the page")
    for (path, text), it in open_qs.items():
        if (path, text) in known:
            continue
        try:
            form = qform.clean_form({"question": text, "about": {"kind": "page", "path": path}})
            qstore.create(str(owner or ""), session_id=chats.get(path), form=form, blocking=False, asker="wiki",
                          asker_label=path[:-3].rsplit("/", 1)[-1], source=C.OPEN_ITEMS_QUESTION_SOURCE,
                          page=path, notify=False)
            made += 1
        except Exception:
            logger.info("question card for %s not made", path, exc_info=True)
    return made


def question_answered(card: Dict[str, Any]) -> str:
    """A wiki question card was answered: the line is settled in place (``Q → answer``; user actor, page
    history = Undo). Returns the message for the asking chat (the agent that wrote the page), "" when none."""
    from src.vault import history as vault_history
    owner = card.get("owner_key") or None
    rows = (card.get("answer") or {}).get("answers") or []
    value = rows[0].get("value") if rows else ""
    text = " ".join(str(v) for v in value) if isinstance(value, list) else str(value or "")
    note = rows[0].get("note") if rows else ""
    text = (text + (f" ({note})" if note else "")).strip()
    path, title = card.get("page") or "", card.get("title") or ""
    if not (path and text):
        return ""
    page = ois.vs.read_page(owner, path)
    for it in oi.parse(page["body"], page["frontmatter"]):
        if it["type"] == "question" and it["status"] == "open" and it["text"] == title:
            with vault_history.actor("user", reason="answered a question card"):
                out = ois.answer(owner, oi.handle(path, it), text)
            return ANSWERED_NOTE.format(page=path[:-3], question=title, answer=text, line=out["line"],
                                        handle=out["handle"]) if card.get("session_id") else ""
    logger.info("question %r not found on %s; answer kept on the card only", title, path)
    return ""


ANSWERED_NOTE = ("The user answered your question on [[{page}]] ({question}): {answer}\n"
                 "The line now reads: {line}\nIf it belongs elsewhere (a decision -> the project page's ## Notes, "
                 "a fact -> its subject page), move it: manage_open_items action=move handle=\"{handle}\" to=\"<Page>\".")


# ── Needs you ─────────────────────────────────────────────────────────────

def overdue(owner, limit: int) -> tuple:
    """(count, items) of open dated / scheduled wiki items before today."""
    from datetime import date, timedelta
    yesterday = (date.fromisoformat(ois._today()) - timedelta(days=1)).isoformat()
    res = ois.query(owner, status="open", before=yesterday, dated=True, limit=C.OPEN_ITEMS_QUERY_MAX)
    items = [{"id": r["handle"], "title": r["text"],
              "detail": f"{r['title']} · due {r.get('due') or r.get('scheduled')}",
              "link": {"kind": "vault_page", "path": r["path"]}} for r in res["items"][:limit]]
    return res["total"], items
