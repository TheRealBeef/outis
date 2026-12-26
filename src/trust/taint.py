"""chat-level outside-content taint.

Server-set only. Never raises; DB error fails closed for security checks.
"""
from __future__ import annotations

import json
import logging
from datetime import datetime, timezone
from typing import Any, Dict, Iterable, Optional

logger = logging.getLogger(__name__)


def _parse(raw: Any) -> Optional[Dict[str, Any]]:
    if not raw:
        return None
    try:
        data = json.loads(raw) if isinstance(raw, str) else raw
    except (TypeError, ValueError):
        # unreadable = marked (fail closed)
        return {"at": "", "sources": []}
    if not isinstance(data, dict):
        return {"at": "", "sources": []}
    sources = [str(s) for s in (data.get("sources") or []) if str(s or "").strip()]
    out = {"at": str(data.get("at") or ""), "sources": sources}
    if data.get("msg"):
        out["msg"] = str(data["msg"])[:64]
    return out


def run_session() -> str:
    """Chat of run calling a tool now; "" outside run."""
    try:
        from src.tools.execution import _active_security_context
        return str(getattr(_active_security_context.get(), "session_id", "") or "")
    except Exception:
        return ""


def _pinned_turn(sid: str) -> Optional[str]:
    """Turn active run pinned at start, if in ``sid``."""
    try:
        from src.tools.execution import _active_security_context
        ctx = _active_security_context.get()
    except Exception:
        return None
    if ctx is None or str(getattr(ctx, "session_id", "") or "") != sid:
        return None
    msg = getattr(ctx, "turn_message_id", None)
    return str(msg) if msg else None


def turn_message_id(session_id: Any, connection: Any = None) -> Optional[str]:
    """DB id of user message run answers; None if none/error."""
    sid = str(session_id or "").strip()
    if not sid:
        return None
    pinned = _pinned_turn(sid)
    if pinned:
        return pinned
    sql = ("SELECT id FROM chat_messages WHERE session_id = :s AND role = 'user' "
           "ORDER BY timestamp DESC LIMIT 1")
    try:
        from sqlalchemy import text
        if connection is not None:
            row = connection.execute(text(sql), {"s": sid}).first()
        else:
            from core.database import SessionLocal
            with SessionLocal() as db:
                row = db.execute(text(sql), {"s": sid}).first()
        return str(row[0]) if row and row[0] else None
    except Exception:
        logger.debug("turn message not read for %s", sid, exc_info=True)
        return None


def run_turn(connection: Any = None) -> tuple:
    """(chat id, turn message id) of current run, or ("", None)."""
    sid = run_session()
    return (sid, turn_message_id(sid, connection)) if sid else ("", None)


def state(session_id: Any, *, strict: bool = False) -> Optional[Dict[str, Any]]:
    """``{"at", "sources"}`` if marked, else None. ``strict``: DB error = marked."""
    sid = str(session_id or "").strip()
    if not sid:
        return None
    try:
        from core.database import SessionLocal, Session as DBSession
        with SessionLocal() as db:
            row = db.query(DBSession.outside_content).filter(DBSession.id == sid).first()
    except Exception:
        logger.warning("chat taint not read for %s", sid, exc_info=True)
        return {"at": "", "sources": []} if strict else None
    return _parse(row[0]) if row is not None else None


def is_tainted(session_id: Any) -> bool:
    """Security check; fails closed; trusted sources don't count."""
    return effective(state(session_id, strict=True)) is not None


def _labels(sources: Iterable[Any]) -> list[str]:
    from src.constants import CHAT_TAINT_SOURCE
    out: list[str] = []
    for source in sources or ():
        label = " ".join(str(source or "").split())[:80]
        if label and label != CHAT_TAINT_SOURCE and label not in out:
            out.append(label)
    return out


def mark(session_id: Any, sources: Iterable[Any] = (), *, msg: Optional[str] = None) -> bool:
    """Mark chat or add sources; True if stored value changed."""
    sid = str(session_id or "").strip()
    if not sid:
        return False
    from src.constants import CHAT_TAINT_SOURCES_MAX
    labels = _labels(sources)
    try:
        from core.database import SessionLocal, Session as DBSession
        with SessionLocal() as db:
            row = db.query(DBSession).filter(DBSession.id == sid).first()
            if row is None:
                return False
            current = _parse(getattr(row, "outside_content", None))
            if current is None:
                current = {"at": datetime.now(timezone.utc).isoformat(timespec="seconds"), "sources": []}
                msg = msg or turn_message_id(sid)
                if msg:
                    current["msg"] = msg
                changed = True
            else:
                changed = False
            for label in labels:
                if label not in current["sources"] and len(current["sources"]) < CHAT_TAINT_SOURCES_MAX:
                    current["sources"].append(label)
                    changed = True
            if changed:
                row.outside_content = json.dumps(current)
                db.commit()
            return changed
    except Exception:
        logger.warning("chat taint not saved for %s", sid, exc_info=True)
        return False


def note_messages(session_id: Any, messages: Iterable[dict]) -> bool:
    """Mark chat if prompt carries outside content; True if changed."""
    from src.trust.capabilities import ToolRunSecurityContext
    ctx = ToolRunSecurityContext()
    ctx.session_id = str(session_id or "")
    try:
        ctx.observe_messages(list(messages or ()))
    except Exception:
        logger.debug("chat taint: messages not observed", exc_info=True)
        return False
    return ctx.chat_taint_marked and bool(ctx.chat_taint_saved)


def effective(st: Optional[Dict[str, Any]]) -> Optional[Dict[str, Any]]:
    """Mark minus now-trusted sources; None if all trusted."""
    if not st or not st.get("sources"):
        return st
    try:
        from src.trust.source_trust import label_trusted
        left = [s for s in st["sources"] if not label_trusted(s)]
    except Exception:
        return st
    return {**st, "sources": left} if left else None


def public(session_id: Any) -> Dict[str, Any]:
    """Display payload for GET /api/session/{id}/outside-content."""
    st = effective(state(session_id))
    out = {"outside_content": bool(st), "at": (st or {}).get("at") or None,
           "sources": list((st or {}).get("sources") or [])}
    if st:
        out["fp"] = fingerprint(session_id)
    return out


def fingerprint(session_id: Any) -> str:
    """sha256 of stored mark; "" if none/unreadable."""
    sid = str(session_id or "").strip()
    if not sid:
        return ""
    try:
        import hashlib
        from core.database import SessionLocal, Session as DBSession
        with SessionLocal() as db:
            row = db.query(DBSession.outside_content).filter(DBSession.id == sid).first()
    except Exception:
        logger.warning("chat taint fingerprint not read for %s", sid, exc_info=True)
        return ""
    raw = row[0] if row is not None else None
    return hashlib.sha256(str(raw).encode("utf-8", "replace")).hexdigest() if raw else ""


def marked_by(session_id: Any, when: Any) -> bool:
    """May text written at ``when`` carry outside content? Fails closed."""
    sid = str(session_id or "").strip()
    if not sid:
        return True
    st = effective(state(sid, strict=True))
    if st is None:
        return False
    if not isinstance(when, datetime):
        return True
    try:
        at = datetime.fromisoformat(str(st.get("at") or ""))
    except ValueError:
        return True
    if at.tzinfo is None:
        at = at.replace(tzinfo=timezone.utc)
    if when.tzinfo is None:
        when = when.replace(tzinfo=timezone.utc)
    return at <= when


def clear(session_id: Any, expected: Any) -> Optional[str]:
    """compare-and-set drop of mark; returns value for Undo.

    Callers: user-only Trust routes only.
    """
    sid = str(session_id or "").strip()
    if not sid or not expected:
        return None
    try:
        from core.database import SessionLocal, Session as DBSession
        with SessionLocal() as db:
            n = (db.query(DBSession).filter(DBSession.id == sid, DBSession.outside_content == str(expected))
                 .update({DBSession.outside_content: None}, synchronize_session=False))
            db.commit()
            return str(expected) if n else None
    except Exception:
        logger.warning("chat taint not cleared for %s", sid, exc_info=True)
        return None


def restore(session_id: Any, prev: Any) -> bool:
    """Undo ``clear``, merged with any newer mark."""
    old = _parse(prev)
    if old is None:
        return False
    sid = str(session_id or "").strip()
    try:
        from core.database import SessionLocal, Session as DBSession
        from src.constants import CHAT_TAINT_SOURCES_MAX
        with SessionLocal() as db:
            row = db.query(DBSession).filter(DBSession.id == sid).first()
            if row is None:
                return False
            now = _parse(getattr(row, "outside_content", None))
            if now is not None:
                for label in now["sources"]:
                    if label not in old["sources"] and len(old["sources"]) < CHAT_TAINT_SOURCES_MAX:
                        old["sources"].append(label)
            row.outside_content = json.dumps(old)
            db.commit()
            return True
    except Exception:
        logger.warning("chat taint not restored for %s", sid, exc_info=True)
        return False
