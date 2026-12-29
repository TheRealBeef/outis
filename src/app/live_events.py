"""app-wide change feed ("area X changed") for open web pages (SSE ``/api/live/events``) and phones.

Data is ``{area, ids, what}`` only, never content: clients refetch. Pings for one owner + area within
``LIVE_EVENTS_COALESCE_SECONDS`` merge into one. Database writes publish on commit (``install()`` listens on
every SQLAlchemy session, so stores, agents, jobs and other devices are covered); file stores without a row
(settings, skills usage, needs-you marks) call ``publish`` themselves. In-process (one uvicorn worker).
``publish`` is thread / loop safe and never raises.

Catch-up: every ping gets a sequence number; the last ``LIVE_EVENTS_CATCHUP_MAX`` stay in a ring.
"""
from __future__ import annotations

import asyncio
from collections import deque
from core.sse import format_sse as _frame
import logging
import secrets
import threading
from typing import Any, AsyncIterator, Callable, Dict, Iterable, List, Optional, Set, Tuple

from src import constants as C

logger = logging.getLogger(__name__)

EVENT = "live"
PHONE_EVENT = "live"
RESYNC = "*"
LIVE_TAGS_CUT = "tags-cut"
HEARTBEAT = ": hb\n\n"

TABLE_AREAS: Dict[str, Tuple[str, ...]] = {
    "vault_pages": ("wiki",),
    "gallery_images": ("gallery",),
    "gallery_albums": ("gallery",),
    "vault_links": ("wiki",),
    "vault_doc_links": ("wiki", "documents"),
    "documents": ("documents",),
    "document_versions": ("documents",),
    "document_folders": ("documents",),
    "document_comments": ("documents",),
    "document_share_links": ("documents",),
    "memories": ("memory", "needs_you"),
    "memory_index": ("memory",),
    "entity_index": ("entities",),
    "entity_rel_index": ("entities",),
    "entity_links": ("entities",),
    "entity_trashed_links": ("entities",),
    "entity_questions": ("entity_questions", "needs_you"),
    "item_questions": ("item_questions", "needs_you"),
    "knowledge_answers": ("knowledge_answers", "needs_you"),
    "timeline_index": ("timeline",),
    "user_messages": ("messages",),
    "user_questions": ("questions", "needs_you"),
    "task_folders": ("tasks",),
    "task_lists": ("tasks",),
    "task_columns": ("tasks",),
    "task_tags": ("tasks",),
    "task_items": ("tasks", "needs_you"),
    "task_attachments": ("tasks",),
    "calendars": ("calendar",),
    "calendar_events": ("calendar",),
    "automations": ("automations", "needs_you"),
    "automation_runs": ("automations", "needs_you", "status", "activity"),
    "automation_run_trash": ("automations",),
    "automation_trash": ("automations",),
    "automation_versions": ("automations",),
    "trust_marks": ("trust",),
    "research_projects": ("research", "needs_you", "status"),
    "research_sources": ("research",),
    "research_findings": ("research",),
    "research_drafts": ("research",),
    "research_events": ("research",),
    "pending_tool_approvals": ("needs_you",),
    "pending_drafts": ("needs_you",),
    "organise_cards": ("needs_you",),
    "wiki_rewrites": ("needs_you",),
    "chat_plans": ("needs_you", "status"),
    "decision_snoozes": ("needs_you",),
    "activity_events": ("activity",),
    "sessions": ("chats",),
    "chat_helpers": ("status",),
    "chat_wakeups": ("status",),
    "chat_goals": ("status",),
    "chat_autonomy": ("status",),
    "chat_queue_items": ("status",),
    "background_tool_jobs": ("status",),
    "notification_feed": ("notifications",),
}
STATUS_AREA = C.STATUS_PING_AREA
NOTIFICATIONS_AREA = C.NOTIFICATIONS_PING_AREA
SCOPED_ID_TABLES = frozenset({"chat_helpers", "chat_wakeups", "chat_goals", "chat_autonomy", "chat_queue_items",
                              "background_tool_jobs", "chat_plans",
                              "research_projects"})

# Chat rows ping "chats" (other tabs mirror the open chat). Bookkeeping columns alone stay quiet (an opened
# chat bumps last_accessed: a ping there would loop refetch -> write -> ping).
CHAT_QUIET_COLUMNS = frozenset({
    "last_accessed", "updated_at", "last_prompt", "harvested_at", "harvest_hash", "extracted_count",
    "total_input_tokens", "total_output_tokens", "total_cost_usd", "outside_content", "tool_grants",
    "mcp_catalog",
})
CHAT_TYPE_COLUMNS = frozenset({"plan_state", "plan_approval", "plan_state_by"})  # also "status": phones follow it
CHAT_MESSAGE_COLUMNS = frozenset({"message_count", "last_message_at"})
QUIET_ROW_COLUMNS: Dict[str, frozenset] = {
    "chat_helpers": frozenset({"open_round", "run_state", "steps", "updated_at"}),
    "organise_cards": frozenset({"summary", "fm_summary", "facts", "vec", "vec_model", "marker", "neighbours",
                                 "links_in", "links_out", "built_at", "model", "model_tags", "model_entities"}),
}
RUN_PROGRESS_COLUMNS = frozenset({"result", "details", "waiting_reason", "steps", "tokens_used", "warnings",
                                  "model"})
NO_BULK_TABLES = frozenset({"sessions"})
WEB_ONLY_AREAS = frozenset({"chats"})

_LOCK = threading.Lock()
_SUBS: Set["Subscriber"] = set()
_LISTENERS: List[Callable[[str, str, Optional[List[str]], List[str]], None]] = []
_PENDING: Dict[Tuple[str, str], list] = {}
_TIMER: Dict[str, Any] = {"t": None}
_LAST_FLUSH = [-1e9]
_BOOT = secrets.token_hex(4)
_SEQ = [0]
_RING: "deque[Tuple[int, str, str, Optional[List[str]], List[str]]]" = deque(maxlen=C.LIVE_EVENTS_CATCHUP_MAX)
CURSOR_EVENT = "cursor"


def _owner(owner: Any) -> str:
    return str(owner or "").strip()


class Subscriber:
    """One web connection: bounded queue; overflow = one resync ping."""

    def __init__(self, owner: str, *, maxsize: Optional[int] = None) -> None:
        self.owner = owner
        self.queue: asyncio.Queue = asyncio.Queue(maxsize or C.LIVE_EVENTS_QUEUE_MAX)
        self.loop = asyncio.get_running_loop()
        self.closed = False
        self.head: List[str] = []

    def _offer(self, item: Any) -> None:
        """On the loop: SSE frame (str), ping dict or None (end)."""
        if self.closed and item is not None:
            return
        if isinstance(item, dict):
            item = format_sse(item)
        try:
            self.queue.put_nowait(item)
        except asyncio.QueueFull:
            while not self.queue.empty():
                self.queue.get_nowait()
            self.queue.put_nowait(_RESYNC_FRAME if item is not None else None)

    def offer(self, item: Any) -> None:
        from src.notify.app_events import _on_loop
        _on_loop(self.loop, self._offer, item)


def _deliver(items: List[Tuple["Subscriber", str]]) -> None:
    for sub, frame in items:
        sub._offer(frame)


def _cursor_locked() -> str:
    return f"{_BOOT}.{_SEQ[0]}"


def cursor() -> str:
    """Feed position now ("<boot>.<seq>")."""
    with _LOCK:
        return _cursor_locked()


def _missed_locked(owner: str, since: str) -> Optional[List[dict]]:
    """Pings for ``owner`` after ``since``, merged per area; None = gap not covered (other boot, ring cut)."""
    boot, _, num = str(since or "").partition(".")
    try:
        seq = int(num)
    except ValueError:
        return None
    if boot != _BOOT or seq < 0 or seq > _SEQ[0]:
        return None
    if _RING and _RING[0][0] > seq + 1:
        return None
    merged: Dict[str, list] = {}
    for n, own, area, ids, whats in _RING:
        if n <= seq or (own and own != owner):
            continue
        slot = merged.setdefault(area, [set(), set()])
        if ids is None or slot[0] is None or (not own and owner):
            slot[0] = None
        else:
            slot[0].update(ids)
            if len(slot[0]) > C.LIVE_EVENTS_IDS_MAX:
                slot[0] = None
        slot[1].update(whats)
    out = []
    for area, (ids, whats) in merged.items():
        if sum(1 for w in whats if ":" in w) > C.LIVE_EVENTS_TAGS_MAX:
            whats = {w for w in whats if ":" not in w} | {LIVE_TAGS_CUT}
        out.append({"area": area, "ids": sorted(ids) if ids is not None else None, "what": sorted(whats)})
    return out


def subscribe(owner: str, *, maxsize: Optional[int] = None, since: Optional[str] = None) -> Subscriber:
    """On the event loop. ``since``: cursor of the page's last frame. ``head``: frames the stream sends first:
    what the page missed (or one resync when that is unknown), then the cursor."""
    sub = Subscriber(_owner(owner), maxsize=maxsize)
    with _LOCK:
        _SUBS.add(sub)
        now = _cursor_locked()
        missed = _missed_locked(sub.owner, since) if since else []
    if missed is None:
        sub.head.append(format_sse({"area": RESYNC, "ids": None, "what": [], "cursor": now}))
    else:
        sub.head.extend(format_sse(dict(ping, cursor=now)) for ping in missed)
    sub.head.append(_frame({"cursor": now}, event=CURSOR_EVENT, compact=True))
    return sub


def unsubscribe(sub: Subscriber) -> None:
    with _LOCK:
        _SUBS.discard(sub)
    sub.closed = True
    sub.offer(None)


def subscribers(owner: Optional[str] = None) -> int:
    with _LOCK:
        return sum(1 for s in _SUBS if owner is None or s.owner == _owner(owner))


def on_publish(fn: Callable[[str, str, Optional[List[str]], List[str]], None]) -> Callable[[], None]:
    """In-process listener ``fn(owner, area, ids, whats)`` per ping, before coalescing; returns remover."""
    with _LOCK:
        _LISTENERS.append(fn)

    def remove() -> None:
        with _LOCK:
            if fn in _LISTENERS:
                _LISTENERS.remove(fn)
    return remove


def _wanted(owner: str) -> bool:
    with _LOCK:
        if _SUBS:
            return True
    try:
        from src.notify import app_events
        return app_events.has_connections(owner or None) or (not owner and app_events.has_connections())
    except Exception:
        return False


def publish(owner: Any, area: str, ids: Optional[Iterable[Any]] = None, what: Optional[str] = None, *,
            phone: bool = True, whats: Optional[Iterable[str]] = None) -> None:
    """``area`` of ``owner`` changed (``ids`` = which items, None = unknown / many). Owner "" = shared rows:
    every page hears it, without ids unless its owner is "" too. Never raises."""
    try:
        owner = _owner(owner)
        area = str(area or "").strip()[:40]
        if not area:
            return
        id_list = None if ids is None else [str(i)[:200] for i in ids if i not in (None, "")]
        whats = sorted({str(w)[:40] for w in ([what] if what else []) + list(whats or []) if w})
        with _LOCK:
            listeners = list(_LISTENERS)
        for fn in listeners:
            try:
                fn(owner, area, id_list, whats)
            except Exception:
                logger.debug("live listener failed", exc_info=True)
        wanted = _wanted(owner)
        with _LOCK:
            # ring and pending in one hold: a flush's cursor never runs ahead of the pings it carries
            _SEQ[0] += 1
            _RING.append((_SEQ[0], owner, area, id_list, whats))
            if not wanted:
                return
            slot = _PENDING.get((owner, area))
            if slot is None:
                slot = _PENDING[(owner, area)] = [set(), set(), False]
            if id_list is None or slot[0] is None:
                slot[0] = None
            else:
                slot[0].update(id_list)
                if len(slot[0]) > C.LIVE_EVENTS_IDS_MAX:
                    slot[0] = None
            slot[1].update(whats)
            if sum(1 for w in slot[1] if ":" in w) > C.LIVE_EVENTS_TAGS_MAX:
                slot[1] = {w for w in slot[1] if ":" not in w} | {LIVE_TAGS_CUT}
            slot[2] = slot[2] or phone
            if _TIMER["t"] is None:
                import time as _time
                since = _time.monotonic() - _LAST_FLUSH[0]
                delay = (C.LIVE_EVENTS_FIRST_DELAY_SECONDS if since >= C.LIVE_EVENTS_COALESCE_SECONDS
                         else C.LIVE_EVENTS_COALESCE_SECONDS - since)
                t = threading.Timer(delay, flush)
                t.daemon = True
                _TIMER["t"] = t
                t.start()
    except Exception:
        logger.debug("live ping not sent", exc_info=True)


def flush() -> int:
    """Send the coalesced pings now; returns pings sent."""
    with _LOCK:
        pending = dict(_PENDING)
        _PENDING.clear()
        import time as _time
        _LAST_FLUSH[0] = _time.monotonic()
        t, _TIMER["t"] = _TIMER["t"], None
        subs = list(_SUBS)
        now = _cursor_locked()
    if t is not None and t is not threading.current_thread():
        t.cancel()
    batches: Dict[Any, List[Tuple[Subscriber, str]]] = {}
    for (owner, area), (ids, whats, phone) in pending.items():
        ids_out = sorted(ids) if ids is not None else None
        data = {"area": area, "ids": ids_out, "what": sorted(whats), "cursor": now}
        own = shared = None
        for s in subs:
            if owner and s.owner != owner:
                continue
            if s.owner == owner:
                own = own or format_sse(data)
                frame = own
            else:
                shared = shared or format_sse(dict(data, ids=None))
                frame = shared
            batches.setdefault(s.loop, []).append((s, frame))
        if phone:
            try:
                from src.notify import app_events
                app_events.publish(owner or None, PHONE_EVENT, {"area": area, "ids": ids_out, "what": sorted(whats)})
            except Exception:
                logger.debug("live ping not sent to the app", exc_info=True)
    from src.notify.app_events import _on_loop
    for loop, items in batches.items():
        _on_loop(loop, _deliver, items)
    return len(pending)


RUN_START = "run_start"
RUN_END = "run_end"


def _chat_owner(session_id: str) -> Optional[str]:
    from core.database import Session as DbSession, SessionLocal
    with SessionLocal() as db:
        row = db.query(DbSession.id, DbSession.owner).filter(DbSession.id == session_id).first()
    return None if row is None else _owner(row[1])


def _chat_project(session_id: Any) -> Optional[str]:
    if not session_id:
        return None
    try:
        from src.projects import events as project_events
        hit = project_events.project_of_chat(str(session_id))
        return hit[1] if hit else None
    except Exception:
        return None


def chat_run(session_id: Any, running: bool) -> None:
    """Run of chat ``session_id`` started / ended: web tabs of the chat ("chats") and status records ("status",
    phone too). Owner looked up off the loop; never raises."""
    sid = str(session_id or "").strip()
    if not sid:
        return
    try:
        from src.app import status
        status.note_turn(sid, running)
    except Exception:
        logger.debug("turn clock not noted for %s", sid, exc_info=True)
    if not _wanted(""):
        return

    def _work() -> None:
        try:
            owner = _chat_owner(sid)
        except Exception:
            logger.debug("chat owner lookup failed for %s", sid, exc_info=True)
            return
        if owner is not None:
            publish(owner, "chats", [sid], RUN_START if running else RUN_END, phone=False)
            publish(owner, STATUS_AREA, [i for i in (sid, _chat_project(sid)) if i], "chat_turn")

    try:
        loop = asyncio.get_running_loop()
    except RuntimeError:
        _work()
        return
    from core.off_loop import spawn
    spawn(asyncio.to_thread(_work), loop=loop)


def _changed_columns(obj: Any) -> Set[str]:
    from sqlalchemy import inspect as sa_inspect
    return {a.key for a in sa_inspect(obj).attrs if a.history.has_changes()}


BOOKKEEPING = C.LIVE_BOOKKEEPING_WHAT


def _bookkeeping_page(obj: Any) -> bool:
    """Page row now at the text of a bookkeeping write (link / tag / summary / timeline index upkeep, provenance
    comments; src/vault/history.py ``bookkeeping``): its "wiki" ping says ``bookkeeping`` (an open editor
    still follows the page; New / Changed watchers skip it)."""
    try:
        from src.vault import history as vault_history
        digest = vault_history.bookkeeping_hash(getattr(obj, "id", None))
    except Exception:
        return False
    return digest is not None and digest == getattr(obj, "hash", None)


def _bookkeeping_block() -> bool:
    try:
        from src.vault import history as vault_history
        return vault_history.bookkeeping_kind() is not None
    except Exception:
        return False


def _row_ping(obj: Any, out: Dict[Tuple[str, str], list], dirty: bool = False,
              quiet_pages: frozenset = frozenset()) -> None:
    table = getattr(obj, "__tablename__", None)
    areas = TABLE_AREAS.get(table or "")
    if not areas:
        return
    owner = _owner(getattr(obj, "owner", None))
    ids: List[str] = []
    extra: List[str] = []
    what = table
    if table == "automation_runs" and dirty:
        try:
            cols = _changed_columns(obj)
        except Exception:
            cols = set()
        if cols and cols <= RUN_PROGRESS_COLUMNS:
            areas, what = ("automations", "status"), "progress"
    if table == "sessions":
        ids = [str(getattr(obj, "id", "") or "")]
        if dirty:
            try:
                cols = _changed_columns(obj)
            except Exception:
                cols = set()
            if cols and cols <= CHAT_QUIET_COLUMNS:
                return
            if cols & CHAT_MESSAGE_COLUMNS:
                what = "messages"
            if cols & CHAT_TYPE_COLUMNS:
                slot = out.setdefault((owner, STATUS_AREA), [set(), set()])
                if slot[0] is not None:
                    slot[0].update(ids)
                slot[1].add("chat_type")
    elif table == "vault_pages":
        path = str(getattr(obj, "path", "") or "")
        ids = [str(obj.id or ""), path]
        if dirty and _bookkeeping_page(obj):
            what = BOOKKEEPING
        top = path.split("/", 1)[0].casefold()
        if top == C.VAULT_SKILLS_FOLDER.casefold():
            extra.append("skills")
        try:
            from sqlalchemy import inspect as sa_inspect
            if sa_inspect(obj).attrs.trust.history.has_changes():
                extra.append("trust")
        except Exception:
            pass
    elif table == "task_attachments":
        ids = [str(getattr(obj, "item_id", "") or "")]
    elif table in ("vault_links", "vault_doc_links"):
        ids = [str(getattr(obj, "src_id", "") or "")]
        if ids[0] in quiet_pages or _bookkeeping_block():
            what = BOOKKEEPING
    else:
        quiet = QUIET_ROW_COLUMNS.get(table or "")
        if dirty and quiet:
            try:
                cols = _changed_columns(obj)
            except Exception:
                cols = set()
            if cols and cols <= quiet:
                return
        for attr in ("id", "draft_id", "approval_id", "document_id", "project_id", "automation_id"):
            v = getattr(obj, attr, None)
            if isinstance(v, (str, int)) and v != "":
                ids.append(str(v))
                break
        if table in SCOPED_ID_TABLES:
            for attr in ("session_id", "project_id"):
                v = getattr(obj, attr, None)
                if isinstance(v, str) and v and v not in ids:
                    ids.append(v)
            if not getattr(obj, "project_id", None):
                pid = _chat_project(getattr(obj, "session_id", None))
                if pid and pid not in ids:
                    ids.append(pid)
    for area in tuple(areas) + tuple(extra):
        slot = out.setdefault((owner, area), [set(), set()])
        if slot[0] is not None:
            slot[0].update(i for i in ids if i)
        slot[1].add(what)


def _after_flush(session, _ctx) -> None:
    try:
        pend = session.info.setdefault("_live_pending", {})
        dirty = [obj for obj in session.dirty if getattr(obj, "__tablename__", None) in TABLE_AREAS
                 and session.is_modified(obj, include_collections=False)]
        quiet = frozenset(str(o.id) for o in dirty
                          if getattr(o, "__tablename__", None) == "vault_pages" and _bookkeeping_page(o))
        for obj in list(session.new) + list(session.deleted):
            _row_ping(obj, pend, quiet_pages=quiet)
        for obj in dirty:
            _row_ping(obj, pend, dirty=True, quiet_pages=quiet)
    except Exception:
        logger.debug("live flush scan failed", exc_info=True)


LINK_TABLES = frozenset({"vault_links", "vault_doc_links"})
BULK_AREAS: Dict[str, Tuple[str, ...]] = {"vault_doc_links": ("wiki",)}
QUIET_BULK_COLUMNS: Dict[str, frozenset] = {"vault_pages": frozenset({"trust", "trust_hash"})}


def _set_columns(stmt) -> Set[str]:
    vals = getattr(stmt, "_values", None) or {}
    return {str(getattr(k, "key", None) or getattr(k, "name", None) or k) for k in vals}


def _where_values(stmt, names) -> Dict[str, List[str]]:
    """``{column: [values]}`` of simple ``col == x`` / ``col IN (...)`` terms in ``stmt``'s WHERE."""
    out: Dict[str, List[str]] = {}
    where = getattr(stmt, "whereclause", None)
    if where is None:
        return out
    from sqlalchemy.sql import operators, visitors
    from sqlalchemy.sql.elements import BinaryExpression, BindParameter
    for el in visitors.iterate(where):
        if not isinstance(el, BinaryExpression):
            continue
        name = getattr(el.left, "name", None)
        if name not in names or el.operator not in (operators.eq, operators.in_op):
            continue
        right = el.right
        val = getattr(right, "effective_value", None) if isinstance(right, BindParameter) else None
        if val is None:
            continue
        vals = val if isinstance(val, (list, tuple, set)) else [val]
        out.setdefault(name, []).extend(str(v) for v in vals if isinstance(v, (str, int)) and v != "")
    return out


def _orm_execute(state):
    """Bulk ``query.update`` / ``delete``: owner + ids when the WHERE names them, else whole area, owner unknown."""
    try:
        if not (state.is_update or state.is_delete):
            return None
        table = getattr(getattr(state.statement, "table", None), "name", None)
        areas = BULK_AREAS.get(table or "") or TABLE_AREAS.get(table or "")
        if not areas or table in NO_BULK_TABLES:
            return None
        upkeep = table in LINK_TABLES and _bookkeeping_block()
        quiet = QUIET_BULK_COLUMNS.get(table or "")
        if quiet and state.is_update:
            cols = _set_columns(state.statement)
            if cols and cols <= quiet:
                return None
        key = "src_id" if table in LINK_TABLES else "id"
        found = _where_values(state.statement, ("owner", key))
    except Exception:
        logger.debug("live bulk scan failed", exc_info=True)
        return None
    result = state.invoke_statement()
    if getattr(result, "rowcount", 1) == 0:
        return result
    try:
        owners = found.get("owner") or []
        owner = owners[0] if len(owners) == 1 else ""
        ids = found.get(key) or None
        pend = state.session.info.setdefault("_live_pending", {})
        for area in areas:
            slot = pend.setdefault((owner, area), [set(), set()])
            if ids is None or slot[0] is None:
                slot[0] = None
            else:
                slot[0].update(ids)
            slot[1].add(BOOKKEEPING if upkeep else table)
    except Exception:
        logger.debug("live bulk scan failed", exc_info=True)
    return result


def _after_bulk_delete(ctx) -> None:
    """Doc links removed in bulk: documents hear it only when rows went."""
    try:
        table = getattr(getattr(getattr(ctx, "query", None), "statement", None), "table", None)
        name = getattr(table, "name", None) or getattr(getattr(ctx, "primary_table", None), "name", None)
        if name != "vault_doc_links" or not getattr(ctx.result, "rowcount", 0):
            return
        pend = ctx.session.info.setdefault("_live_pending", {})
        slot = pend.setdefault(("", "documents"), [None, set()])
        slot[0] = None
        slot[1].add(name)
    except Exception:
        logger.debug("live bulk delete scan failed", exc_info=True)


def _fold_links(pend: Dict[Tuple[str, str], list]) -> None:
    """Owner-less link-table slots join the same transaction's owned slot of that area (page row ping)."""
    for (owner, area), (ids, whats) in list(pend.items()):
        if owner or not whats or not whats <= LINK_TABLES:
            continue
        owned = [k for k in pend if k[1] == area and k[0]]
        if len(owned) != 1:
            continue
        target = pend[owned[0]]
        if ids is not None and target[0] is not None:
            target[0].update(ids)
        target[1].update(whats)
        del pend[(owner, area)]


from src.constants import LIVE_QUIET_COMMIT as QUIET_COMMIT


def add_on_commit(session, owner: Any, area: str, ids: Iterable[Any], what: str) -> None:
    """``what`` (and ``ids``) joins this session's ``area`` ping at commit (one ping, not two); dropped on
    rollback."""
    slot = session.info.setdefault("_live_pending", {}).setdefault((_owner(owner), area), [set(), set()])
    if slot[0] is not None:
        slot[0].update(str(i) for i in ids if i not in (None, ""))
    slot[1].add(str(what)[:40])


def _after_commit(session) -> None:
    pend = session.info.pop("_live_pending", None)
    if session.info.pop(QUIET_COMMIT, False) or not pend:
        return
    _fold_links(pend)
    for (owner, area), (ids, whats) in pend.items():
        publish(owner, area, None if ids is None else sorted(ids), whats=sorted(whats),
                phone=area not in WEB_ONLY_AREAS)


def _after_rollback(session) -> None:
    session.info.pop("_live_pending", None)


_INSTALLED = [False]


def install() -> None:
    """Listen on every SQLAlchemy session (idempotent)."""
    if _INSTALLED[0]:
        return
    from sqlalchemy import event
    from sqlalchemy.orm import Session
    event.listen(Session, "after_flush", _after_flush)
    event.listen(Session, "do_orm_execute", _orm_execute)
    event.listen(Session, "after_bulk_delete", _after_bulk_delete)
    event.listen(Session, "after_commit", _after_commit)
    event.listen(Session, "after_rollback", _after_rollback)
    _INSTALLED[0] = True


def format_sse(data: dict) -> str:
    return _frame(data, event=EVENT, compact=True)


_RESYNC_FRAME = format_sse({"area": RESYNC, "ids": None, "what": []})


async def stream(sub: Subscriber, *, heartbeat_seconds: Optional[float] = None) -> AsyncIterator[str]:
    beat = float(heartbeat_seconds or C.LIVE_EVENTS_HEARTBEAT_SECONDS)
    try:
        yield "retry: 3000\n\n"
        yield ": open\n\n"
        if sub.head:
            yield "".join(sub.head)
            sub.head = []
        while not sub.closed:
            try:
                item = await asyncio.wait_for(sub.queue.get(), timeout=beat)
            except asyncio.TimeoutError:
                yield HEARTBEAT
                continue
            if item is None:
                break
            frames = [item]
            while not sub.queue.empty():
                nxt = sub.queue.get_nowait()
                if nxt is None:
                    sub.closed = True
                    break
                frames.append(nxt)
            yield "".join(frames)
    finally:
        unsubscribe(sub)
