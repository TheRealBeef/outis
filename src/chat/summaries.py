"""Summary records for compaction and /recap.


"""

from __future__ import annotations

import json
import logging
import uuid
from typing import Any, Dict, List, Optional

from core.database import ChatMessage as DbChatMessage
from core.database import ChatMessageArchive as DbArchive
from core.database import ChatSummary as DbSummary
from core.database import utcnow_naive
import core.database as _database
from core.models import ChatMessage

logger = logging.getLogger(__name__)

MODES = ("auto", "manual", "recap")


def _iso(value) -> Optional[str]:
    from core.database import utc_iso
    return utc_iso(value, z=True)


def to_dict(row: DbSummary) -> Dict[str, Any]:
    return {
        "id": row.id,
        "session_id": row.session_id,
        "mode": row.mode,
        "status": row.status,
        "content": row.content or "",
        "focus": row.focus or "",
        "edited": bool(row.edited),
        "summarized_count": int(row.summarized_count or 0),
        "message_id": row.message_id,
        "created_at": _iso(row.created_at),
        "updated_at": _iso(row.updated_at),
    }


def _manager():
    try:
        from core.models import get_session_manager_instance
        return get_session_manager_instance()
    except Exception:
        return None


def get(session_id: str, summary_id: str) -> Optional[Dict[str, Any]]:
    with _database.SessionLocal() as db:
        row = db.query(DbSummary).filter(DbSummary.id == summary_id, DbSummary.session_id == session_id).first()
        return to_dict(row) if row else None


def list_for(session_id: str) -> List[Dict[str, Any]]:
    with _database.SessionLocal() as db:
        rows = (db.query(DbSummary).filter(DbSummary.session_id == session_id)
                .order_by(DbSummary.created_at).all())
        return [to_dict(r) for r in rows]


def latest_draft(session_id: str) -> Optional[Dict[str, Any]]:
    with _database.SessionLocal() as db:
        row = (db.query(DbSummary)
               .filter(DbSummary.session_id == session_id, DbSummary.status == "draft")
               .order_by(DbSummary.created_at.desc()).first())
        return to_dict(row) if row else None


def _create(session_id: str, owner, *, mode: str, status: str, content: str, focus: str = "",
            summarized_count: int = 0, covers_until=None, taint=None) -> Optional[str]:
    """Write record; None for unsaved chat."""
    with _database.SessionLocal() as db:
        try:
            rid = str(uuid.uuid4())
            now = utcnow_naive()
            db.add(DbSummary(id=rid, session_id=session_id, owner=owner, mode=mode, status=status,
                             content=content, focus=focus or None, edited=False,
                             summarized_count=summarized_count, covers_until=covers_until,
                             taint=json.dumps(taint) if taint else None, created_at=now, updated_at=now))
            db.commit()
            return rid
        except Exception as exc:
            db.rollback()
            logger.debug("No summary record for session %s: %s", session_id, exc)
            return None


def _set(summary_id: str, **fields) -> None:
    with _database.SessionLocal() as db:
        row = db.query(DbSummary).filter(DbSummary.id == summary_id).first()
        if row is None:
            return
        for key, value in fields.items():
            setattr(row, key, value)
        row.updated_at = utcnow_naive()
        db.commit()


def _supersede(session_id: str, message_ids: List[str], new_id: Optional[str]) -> None:
    """Mark summaries merged into ``new_id`` superseded."""
    if not message_ids:
        return
    with _database.SessionLocal() as db:
        rows = db.query(DbSummary).filter(DbSummary.session_id == session_id,
                                          DbSummary.message_id.in_(message_ids)).all()
        for row in rows:
            if row.id != new_id:
                row.status = "superseded"
                row.updated_at = utcnow_naive()
        db.commit()


def apply_summary(session, archived: List[Any], text: str, *, mode: str = "auto", taint=None,
                  summarized_count: Optional[int] = None, record_id: Optional[str] = None,
                  owner=None, extra_meta: Optional[Dict[str, Any]] = None,
                  stats: Optional[Dict[str, Any]] = None,
                  out: Optional[Dict[str, Any]] = None, task: str = "",
                  before: Any = None) -> Optional[str]:
    """Replace ``archived`` with ``text``; returns id (None = memory only).

    ``stats`` saves marker row into ``out["marker"]``.
    """
    from src.agent.context.compactor import (
        SUMMARY_TASK_KEY, frame_summary, is_compaction_summary, normalize_compaction_summary,
    )
    session_id = getattr(session, "id", None)
    owner = owner if owner is not None else getattr(session, "owner", None)
    count = summarized_count if summarized_count is not None else sum(
        1 for m in archived if not is_compaction_summary(m))
    rid = record_id
    if session_id and rid is None:
        rid = _create(session_id, owner, mode=mode, status="active", content=text,
                      summarized_count=count, taint=taint)
    meta = {"compacted": True, "summarized_count": count, "summary_mode": mode, **(taint or {}),
            **(extra_meta or {})}
    if rid:
        meta["summary_id"] = rid
    if task:
        meta[SUMMARY_TASK_KEY] = task
    event_msg = None
    if stats:
        stats = {**stats, "summary_id": rid or ""}
        meta["compaction"] = stats
        from src.constants import COMPACTION_MARKER_SOURCE
        event_msg = ChatMessage(role="system", content=normalize_compaction_summary(text), metadata={
            "source": COMPACTION_MARKER_SOURCE, "compaction_event": True, "compaction": stats})
    summary_msg = ChatMessage(role="system", content=frame_summary(text, task), metadata=meta)
    manager = _manager()

    def _done(result):
        if event_msg is not None and out is not None:
            out["marker"] = {"role": "system", "content": event_msg.content,
                             "metadata": dict(event_msg.metadata or {})}
        return result

    merged_ids = [str(m.metadata.get("_db_id")) for m in archived
                  if is_compaction_summary(m) and (getattr(m, "metadata", None) or {}).get("_db_id")]
    persisted = any((getattr(m, "metadata", None) or {}).get("_db_id") for m in archived)
    if manager and session_id and persisted and rid:
        if manager.compact_history(session_id, archived, summary_msg, summary_id=rid,
                                   event_message=event_msg, before=before):
            _set(rid, status="active", message_id=summary_msg.metadata.get("_db_id"),
                 summarized_count=count, content=text)
            _supersede(session_id, merged_ids, rid)
            return _done(rid)
        logger.warning("Could not archive compacted messages of %s; changing memory only", session_id)
    gone = {id(m) for m in archived}
    new_history, placed = [], False
    for m in session.history:
        if id(m) in gone:
            if not placed:
                new_history.append(summary_msg)
                placed = True
            continue
        new_history.append(m)
    if not placed:
        new_history.insert(0, summary_msg)
    if before is not None and any(m is before for m in new_history):
        at = next(i for i, m in enumerate(new_history) if m is before)
        own = next(i for i, m in enumerate(new_history) if m is summary_msg)
        if own > at:
            new_history.insert(at, new_history.pop(own))
    if event_msg is not None:
        from core.session_manager import marker_insert_index
        new_history.insert(marker_insert_index(new_history), event_msg)
    session.history = new_history
    if rid:
        _set(rid, status="active", summarized_count=count, content=text)
    return _done(rid)


def originals(session_id: str, summary_id: str) -> List[Dict[str, Any]]:
    """Archived messages a summary replaced, oldest first."""
    with _database.SessionLocal() as db:
        rows = (db.query(DbArchive)
                .filter(DbArchive.session_id == session_id, DbArchive.summary_id == summary_id)
                .order_by(DbArchive.timestamp).all())
        out = []
        for row in rows:
            try:
                meta = json.loads(row.meta_data) if row.meta_data else {}
            except (TypeError, ValueError):
                meta = {}
            out.append({"id": row.id, "role": row.role, "content": row.content or "",
                        "timestamp": _iso(row.timestamp), "summary_id": (meta or {}).get("summary_id"),
                        "compacted": bool((meta or {}).get("compacted")),
                        "tools": [str(e.get("tool") or "") for e in (meta or {}).get("tool_events") or []
                                  if isinstance(e, dict)]})
        return out


def _context_parts(session):
    from src.agent.context.compactor import is_compaction_summary
    messages = session.get_context_messages()
    summaries = [m for m in messages if is_compaction_summary(m)]
    convo = [m for m in messages if m.get("role") != "system"]
    return summaries, convo


async def create_recap(session, owner, focus: str = "") -> Dict[str, Any]:
    """Draft recap card of whole chat; changes nothing else."""
    from src.agent.context.compactor import summarize
    summaries, convo = _context_parts(session)
    if len([m for m in convo if m.get("role") in ("user", "assistant")]) < 2:
        raise ValueError("Not enough in this chat to recap yet")
    text = await summarize(
        convo, summaries, owner=owner, endpoint_url=session.endpoint_url, model=session.model,
        headers=session.headers, recap_focus=focus or "")
    with _database.SessionLocal() as db:
        newest = (db.query(DbChatMessage.timestamp).filter(DbChatMessage.session_id == session.id)
                  .order_by(DbChatMessage.timestamp.desc()).first())
        for row in db.query(DbSummary).filter(DbSummary.session_id == session.id, DbSummary.status == "draft"):
            row.status = "dismissed"
        db.commit()
    rid = _create(session.id, owner, mode="recap", status="draft", content=text, focus=focus,
                  summarized_count=len(convo), covers_until=newest[0] if newest else None)
    if not rid:
        raise ValueError("This chat is not saved yet")
    return get(session.id, rid)


class Plan:
    """Manual compaction plan: messages to archive, taint, count."""

    def __init__(self, archived=(), taint=None, count=0, *, reason="", task="", task_steps=0,
                 task_message=None, before=None, messages=None, summaries=None):
        self.archived = list(archived)
        self.taint = taint or {}
        self.count = count
        self.reason = reason
        self.task = task
        self.task_steps = task_steps
        self.task_message = task_message
        self.before = before
        self.messages = messages
        self.summaries = summaries or []

    def __iter__(self):
        return iter((self.archived, self.taint, self.count))


def _plan(session, *, covers_until=None) -> Plan:
    """Compaction plan; keep tail, archive rest."""
    from src.constants import COMPACTION_MANUAL_TAIL_FRACTION
    from src.agent.context.compactor import _history_matches, split_plan, summary_taint, task_start
    from src.models.context import get_context_length
    summaries, convo = _context_parts(session)
    try:
        ctx = int(get_context_length(session.endpoint_url, session.model) or 0)
    except Exception:
        ctx = 0
    split = split_plan(convo, ctx or 32768, tail_fraction=COMPACTION_MANUAL_TAIL_FRACTION)
    if split.start is None:
        return Plan(reason=split.reason)
    older = split.older(convo)
    pinned = [convo[i] for i in split.pinned]
    if covers_until is not None:
        with _database.SessionLocal() as db:
            covered = {r[0] for r in db.query(DbChatMessage.id).filter(
                DbChatMessage.session_id == session.id, DbChatMessage.timestamp <= covers_until)}
        cut = next((i for i, m in enumerate(older)
                    if (m.get("metadata") or {}).get("_db_id") and (m.get("metadata") or {}).get("_db_id") not in covered),
                   len(older))
        older = older[:cut]
    if not older:
        return Plan(reason="nothing is older than the recap")
    pool = older + summaries
    ids = [str((m.get("metadata") or {}).get("_db_id")) for m in pool if (m.get("metadata") or {}).get("_db_id")]
    archived = _history_matches(session, {"archived_ids": ids, "older": pool, "pinned": pinned})
    if not split.in_turn:
        return Plan(archived, summary_taint(pool), len(older))
    pinned_ids = {str((m.get("metadata") or {}).get("_db_id")) for m in pinned
                  if (m.get("metadata") or {}).get("_db_id")}
    before = next((m for m in session.history
                   if str((getattr(m, "metadata", None) or {}).get("_db_id") or "") in pinned_ids), None)
    steps = max(0, len(older) - (len(split.older(convo)) - split.task_steps()))
    return Plan(archived, summary_taint(pool), len(older), task=task_start(split.task),
                task_steps=steps, task_message=split.task, before=before, messages=older,
                summaries=summaries)


async def compact_now(session, owner) -> Dict[str, Any]:
    """/compact: summarize all but recent tail."""
    from src.agent.context.compactor import summarize, is_compaction_summary
    plan = _plan(session)
    archived, taint, count = plan
    if not count:
        raise ValueError(f"Nothing to compact: {plan.reason}" if plan.reason
                         else "Nothing old enough to compact")
    older = [m.to_dict() if hasattr(m, "to_dict") else m for m in archived]
    convo_older = [m for m in older if not is_compaction_summary(m)]
    earlier = [m for m in older if is_compaction_summary(m)]
    if plan.messages is not None:
        convo_older, earlier = plan.messages, plan.summaries
    text = await summarize(convo_older, earlier, owner=owner, endpoint_url=session.endpoint_url,
                           model=session.model, headers=session.headers,
                           task_steps=plan.task_steps, task=plan.task_message)
    from src.agent.context.compactor import summary_model_name
    stats = _manual_stats(session, "manual", older, text, count,
                          summary_model_name(owner, session.endpoint_url, session.model, session.headers))
    rid = apply_summary(session, archived, text, mode="manual", taint=taint, summarized_count=count,
                        stats=stats, task=plan.task, before=plan.before)
    from src.mcp_host import chat_servers
    chat_servers.forget_catalog(session.id)
    kept = sum(1 for m in session.history if not (getattr(m, "metadata", None) or {}).get("compaction_event"))
    return {"summary_id": rid, "summarized": count, "kept": kept - 1}


def _manual_stats(session, kind: str, older: List[Dict[str, Any]], text: str, count: int,
                  model: str = "") -> Dict[str, Any]:
    """Marker figures for /compact or recap-as-context."""
    from src.agent.context.compactor import compaction_stats, frame_summary
    from src.models.context import estimate_tokens, get_context_length
    summaries, convo = _context_parts(session)
    before = estimate_tokens(summaries + convo)
    after = max(0, before - estimate_tokens(older)
                + estimate_tokens([{"role": "system", "content": frame_summary(text)}]))
    try:
        window = int(get_context_length(session.endpoint_url, session.model) or 0)
    except Exception:
        window = 0
    return compaction_stats(kind, tokens_before=before, tokens_after=after, window=window,
                            messages_before=len(convo) + len(summaries),
                            messages_after=max(1, len(convo) - count + 1), folded=count,
                            model=model)


def use_recap(session, summary_id: str) -> Dict[str, Any]:
    """Use as context: draft recap replaces covered turns."""
    record = get(session.id, summary_id)
    if not record or record["mode"] != "recap" or record["status"] != "draft":
        raise ValueError("This recap can no longer be used")
    with _database.SessionLocal() as db:
        row = db.query(DbSummary).filter(DbSummary.id == summary_id).first()
        covers_until = row.covers_until if row else None
    plan = _plan(session, covers_until=covers_until)
    archived, taint, count = plan
    if not count:
        raise ValueError("Nothing old enough to replace yet; the recap stays as a card")
    older = [m.to_dict() if hasattr(m, "to_dict") else m for m in archived]
    stats = _manual_stats(session, "recap", older, record["content"], count)
    rid = apply_summary(session, archived, record["content"], mode="recap", taint=taint,
                        summarized_count=count, record_id=summary_id, stats=stats, task=plan.task,
                        before=plan.before)
    from src.mcp_host import chat_servers
    chat_servers.forget_catalog(session.id)
    return {"summary_id": rid, "summarized": count}


def edit(session, summary_id: str, content: str) -> Dict[str, Any]:
    """Save user edit; active summary's system message follows."""
    from src.agent.context.compactor import frame_summary
    from src.trust.prompt_security import _escape_guard_markers
    content = (content or "").strip()
    if not content:
        raise ValueError("A summary cannot be empty")
    record = get(session.id, summary_id)
    if not record or record["status"] not in ("draft", "active"):
        raise ValueError("Summary not found")
    content = _escape_guard_markers(content)
    _set(summary_id, content=content, edited=True)
    if record["status"] == "active" and record.get("message_id"):
        manager = _manager()
        if manager:
            from src.agent.context.compactor import SUMMARY_TASK_KEY
            row = next((m for m in getattr(session, "history", None) or []
                        if str((getattr(m, "metadata", None) or {}).get("_db_id") or "") == record["message_id"]),
                       None)
            task = str(((getattr(row, "metadata", None) or {}).get(SUMMARY_TASK_KEY)) or "")
            manager.update_message_content(session.id, record["message_id"], frame_summary(content, task),
                                           {"summary_edited": True})
    return get(session.id, summary_id)


def dismiss(session_id: str, summary_id: str) -> bool:
    record = get(session_id, summary_id)
    if not record or record["status"] != "draft":
        return False
    _set(summary_id, status="dismissed")
    return True
