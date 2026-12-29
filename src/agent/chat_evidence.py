"""The chat's evidence ledger: what a tool call observed, by id.

A record is an observation, never a claim: a visual-tool render (its render report + frames of the delivered
file, ``render_report.evidence``), an inspect_media look at a Gallery visual / video (same file hash), or a
read-only call while acceptance points are open. Alt text, the spec and the agent's own notes are never recorded.
A visual record holds the observed file's sha256: once the item is re-rendered (new hash) the record is stale.
Acceptance ticks (src/plans/acceptance.py) cite these ids.
"""
from __future__ import annotations

import json
import logging
import uuid
from typing import Any, Dict, Iterable, List, Optional

from core.jsonutil import loads_or
from src.constants import PLAN_TOOLS
from src.constants import VISUAL_MAKE_TOOLS

logger = logging.getLogger(__name__)

VISUAL_TOOLS = VISUAL_MAKE_TOOLS | {"render_video"}
LOOK_TOOLS = frozenset({"inspect_media"})
NOT_EVIDENCE = frozenset({"propose_plan", "request_tools", "ask_user", "schedule_wakeup",
                          "use_tool", "ask_main", "ask_lookout", "update_goal", "set_delivery", "send_user",
                          "continue_later"}) | PLAN_TOOLS


def _db():
    from core.database import SessionLocal
    return SessionLocal()


def _owner_q(q, model, owner):
    return q.filter(model.owner == owner) if owner else q


def new_id() -> str:
    from src.constants import EVIDENCE_ID_PREFIX
    return EVIDENCE_ID_PREFIX + uuid.uuid4().hex[:6]


def _view(row) -> Dict[str, Any]:
    return {"id": row.id, "kind": row.kind, "tool": row.tool, "subject": row.subject,
            "file_hash": row.file_hash or "", "times": loads_or(row.times, []) or [],
            "notes": loads_or(row.notes, []) or [], "summary": row.summary or "",
            "at": row.created_at.isoformat() + "Z" if row.created_at else None}


def record(owner: Any, session_id: Optional[str], *, kind: str, tool: str, subject: str, summary: str,
           file_hash: str = "", times: Iterable[float] = (), notes: Iterable[str] = ()) -> Optional[str]:
    """Store one observation; its id, or None without a saved chat."""
    from core.database import ChatEvidence, Session
    from src.constants import EVIDENCE_NOTES_MAX, EVIDENCE_PER_CHAT_MAX, EVIDENCE_TEXT_MAX
    if not session_id:
        return None
    db = _db()
    try:
        if db.query(Session.id).filter(Session.id == session_id).first() is None:
            return None
        rid = new_id()
        db.add(ChatEvidence(id=rid, session_id=session_id, owner=owner or None, kind=kind, tool=str(tool)[:80],
                            subject=str(subject)[:300], file_hash=file_hash or None,
                            times=json.dumps([round(float(t), 3) for t in times][:60]),
                            notes=json.dumps([str(n)[:300] for n in notes][:EVIDENCE_NOTES_MAX]),
                            summary=" ".join(str(summary or "").split())[:EVIDENCE_TEXT_MAX]))
        db.commit()
        ids = [r[0] for r in db.query(ChatEvidence.id).filter(ChatEvidence.session_id == session_id)
               .order_by(ChatEvidence.created_at.desc()).offset(EVIDENCE_PER_CHAT_MAX).all()]
        if ids:
            db.query(ChatEvidence).filter(ChatEvidence.id.in_(ids)).delete(synchronize_session=False)
            db.commit()
        return rid
    except Exception:
        db.rollback()
        logger.warning("evidence not recorded for %s", session_id, exc_info=True)
        return None
    finally:
        db.close()


def get_many(owner: Any, session_id: Optional[str], ids: Iterable[str]) -> Dict[str, Dict[str, Any]]:
    """{id: record} of this chat's records among ``ids`` (unknown ids left out)."""
    from core.database import ChatEvidence
    want = [str(i).strip() for i in ids if str(i or "").strip()]
    if not session_id or not want:
        return {}
    db = _db()
    try:
        rows = _owner_q(db.query(ChatEvidence), ChatEvidence, owner).filter(
            ChatEvidence.session_id == session_id, ChatEvidence.id.in_(want)).all()
        return {r.id: _view(r) for r in rows}
    finally:
        db.close()


def for_chat(owner: Any, session_id: Optional[str], *, limit: int = 60) -> List[Dict[str, Any]]:
    """Newest first."""
    from core.database import ChatEvidence
    if not session_id:
        return []
    db = _db()
    try:
        rows = (_owner_q(db.query(ChatEvidence), ChatEvidence, owner).filter(ChatEvidence.session_id == session_id)
                .order_by(ChatEvidence.created_at.desc()).limit(limit).all())
        return [_view(r) for r in rows]
    finally:
        db.close()


def gallery_hash(owner: Any, image_id: str) -> Optional[str]:
    """Current file hash of the owner's active Gallery item; None when gone / in the Trash."""
    try:
        from src.tools.impl.media_refs import _gallery_row
        row = _gallery_row(owner, image_id=str(image_id).removeprefix("gallery:"))
    except Exception:
        return None
    if row is None or not getattr(row, "is_active", True):
        return None
    return row.file_hash or ""


def stale_reason(owner: Any, ev: Dict[str, Any]) -> str:
    """'' when the record still describes the current file; else why not."""
    subject = str(ev.get("subject") or "")
    if not subject.startswith("gallery:") or not ev.get("file_hash"):
        return ""
    now = gallery_hash(owner, subject)
    if now is None:
        return f"{subject} is gone or in the Trash"
    if now != ev["file_hash"]:
        return f"{subject} was re-rendered after it (file {ev['file_hash'][:8]} -> {now[:8]})"
    return ""


def line(rid: str, ev_text: str) -> str:
    """The one line a tool result carries for the model."""
    from src.agent.subagents import current_helper
    use = ("put the id in your report: the main assistant cites it" if current_helper() is not None
           else "cite it in update_acceptance ticks evidence")
    return f"Evidence id {rid}: {ev_text} ({use})."


# ── recording from tool results ───────────────────────────────────────────

def _report_facts(owner: Any, image_id: str) -> tuple:
    """(file_hash, picks times, report note texts) of a Gallery visual; ('', [], []) when unknown."""
    try:
        from src.gallery.visuals import render_report as RR
        ev = RR.evidence(owner, image_id, images=False)
    except Exception:
        return gallery_hash(owner, image_id) or "", [], []
    rep = ev.get("report") or {}
    times = [float(p.get("t") or 0) for p in rep.get("picks") or [] if isinstance(p, dict)]
    notes = [str(n.get("text") or "") for n in rep.get("notes") or [] if isinstance(n, dict) and n.get("text")]
    return ev.get("file_hash") or "", times, notes


def wanted(owner: Any, session_id: Optional[str]) -> bool:
    """Read-only calls are recorded only while the chat's plan / checklist has open acceptance points."""
    try:
        from src.plans import acceptance
        return bool(acceptance.open_items(acceptance.target(owner, session_id)))
    except Exception:
        return False


def after_tool(owner: Any, session_id: Optional[str], tool: str, content: Any, result: Dict[str, Any],
               *, read_only: bool) -> Optional[str]:
    """Record what a successful call observed; sets ``result["evidence_line"]`` (and ``evidence_id``) for the
    model and reopens acceptance ticks a re-render invalidated. Returns the id."""
    if not session_id or not isinstance(result, dict) or tool in NOT_EVIDENCE:
        return None
    if result.get("exit_code") not in (None, 0) or result.get("error"):
        return None
    rid, text, lines = None, "", []
    if tool in VISUAL_MAKE_TOOLS and result.get("image_id"):
        iid = str(result["image_id"])
        fhash, times, notes = _report_facts(owner, iid)
        where = ", ".join(f"{t:g}s" for t in times[:12])
        text = (f"render of gallery:{iid} (file {fhash[:8]}): its Measured lines"
                + (f", {len(notes)} report note(s)" if notes else ", no report notes")
                + (f" and frames of the delivered file at {where}" if where else ""))
        rid = record(owner, session_id, kind="render", tool=tool, subject=f"gallery:{iid}", summary=text,
                     file_hash=fhash, times=times, notes=notes)
        lines += _retract(owner, session_id, iid, fhash)
    elif tool == "render_video" and result.get("gallery_id"):
        iid = str(result["gallery_id"]).removeprefix("gallery:")
        fhash = gallery_hash(owner, iid) or ""
        text = f"video render gallery:{iid} (file {fhash[:8]}) finished; no frames seen yet"
        rid = record(owner, session_id, kind="render", tool=tool, subject=f"gallery:{iid}", summary=text,
                     file_hash=fhash)
        lines += _retract(owner, session_id, iid, fhash)
    elif tool in LOOK_TOOLS and isinstance(result.get("evidence_source"), dict):
        src = result["evidence_source"]
        iid = str(src.get("image_id") or "")
        times = [float(t) for t in src.get("times") or []]
        fhash = str(src.get("file_hash") or "")
        notes = [str(n) for n in src.get("notes") or []]
        where = ", ".join(f"{t:g}s" for t in times[:12])
        text = (f"look at gallery:{iid} (file {fhash[:8]})" + (f": frames at {where}" if where else "")
                + (" + its render report" if src.get("report") else ""))
        rid = record(owner, session_id, kind="look", tool=tool, subject=f"gallery:{iid}", summary=text,
                     file_hash=fhash, times=times, notes=notes)
    elif read_only and wanted(owner, session_id):
        from src.tools.runtime.server_check import summarize_args
        args = summarize_args(content)
        text = f"{tool}" + (f" {args}" if args else "") + " (read-only call, this result)"
        rid = record(owner, session_id, kind="read", tool=tool, subject=tool, summary=text)
    if not rid:
        return None
    result["evidence_id"] = rid
    result["evidence_line"] = "\n".join([line(rid, text), *lines])
    return rid


def _retract(owner: Any, session_id: str, image_id: str, file_hash: str) -> List[str]:
    try:
        from src.plans import acceptance
        return acceptance.on_render(owner, session_id, image_id, file_hash)
    except Exception:
        logger.warning("acceptance not rechecked after a render", exc_info=True)
        return []


def has_record(owner: Any, session_id: Optional[str], subject: str, file_hash: str) -> bool:
    """A look or render record of exactly this file exists in the chat."""
    from core.database import ChatEvidence
    if not session_id or not file_hash:
        return False
    db = _db()
    try:
        return _owner_q(db.query(ChatEvidence.id), ChatEvidence, owner).filter(
            ChatEvidence.session_id == session_id, ChatEvidence.subject == subject,
            ChatEvidence.file_hash == file_hash).first() is not None
    finally:
        db.close()
