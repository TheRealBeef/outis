"""Chat "Branch from here" and "Save to wiki" actions."""

from __future__ import annotations

import json
import logging
import re
import uuid
from datetime import datetime, timezone
from typing import Any, Dict, List, Optional

import core.database as _database
from core import private_chats
from core.models import ChatMessage
from src.models.text_helpers import strip_think

logger = logging.getLogger(__name__)

_COPIED_COLUMNS = (
    "memory_extraction_enabled", "memory_injection_enabled", "skill_injection_enabled",
    "thinking_mode", "temperature_override", "folder", "cwd",
    "ref_pins", "mode",
)
_MEMORY_ATTRS = (
    "memory_extraction_enabled", "memory_injection_enabled", "skill_injection_enabled",
    "thinking_mode", "temperature_override", "folder", "cwd", "mode",
)
_META_DROP = ("_db_id",)
BRANCH_SUFFIX = " (branch)"


class BranchError(ValueError):
    """Branch point missing or chat not copyable."""


def _meta(msg) -> Dict[str, Any]:
    meta = getattr(msg, "metadata", None)
    return meta if isinstance(meta, dict) else {}


def cut_index(history: List[Any], *, message_id: Optional[str] = None,
              anchor: str = "", users_after: Optional[int] = None) -> int:
    """Count of history messages branch keeps (``message_id``, else ``anchor`` + ``users_after``)."""
    if message_id:
        for i, msg in enumerate(history):
            if str(_meta(msg).get("_db_id") or "") == str(message_id):
                if msg.role == "user":
                    return i + 1
                for j in range(i + 1, len(history)):
                    if history[j].role == "user":
                        return j
                return len(history)
        raise BranchError("That message is not in this chat")
    if anchor not in ("user", "ai") or users_after is None or users_after < 0:
        raise BranchError("No branch point given")
    user_idx = [i for i, m in enumerate(history) if m.role == "user"]
    if anchor == "ai":
        if users_after == 0:
            return len(history)
        if users_after > len(user_idx):
            raise BranchError("That message is not in this chat")
        return user_idx[-users_after]
    pos = users_after + 1
    if pos > len(user_idx):
        raise BranchError("That message is not in this chat")
    return user_idx[-pos] + 1


def _copy_summary(db, source_id: str, new_id: str, summary_id: str, owner) -> Optional[str]:
    """Copy summary record + archived turns into branch; new record id or None."""
    from core.database import ChatMessageArchive as DbArchive
    from core.database import ChatSummary as DbSummary
    row = (db.query(DbSummary)
           .filter(DbSummary.id == summary_id, DbSummary.session_id == source_id).first())
    if row is None:
        return None
    rid = str(uuid.uuid4())
    now = _database.utcnow_naive()
    db.add(DbSummary(id=rid, session_id=new_id, owner=owner, mode=row.mode, status="active",
                     content=row.content or "", focus=row.focus, edited=bool(row.edited),
                     summarized_count=row.summarized_count or 0, covers_until=row.covers_until,
                     taint=row.taint, created_at=now, updated_at=now))
    archived = (db.query(DbArchive)
                .filter(DbArchive.session_id == source_id, DbArchive.summary_id == summary_id).all())
    for arc in archived:
        db.add(DbArchive(id=str(uuid.uuid4()), session_id=new_id, summary_id=rid, role=arc.role,
                         content=arc.content or "", meta_data=arc.meta_data, timestamp=arc.timestamp,
                         archived_at=now))
    return rid


def branch(manager, source_id: str, *, owner=None, message_id: Optional[str] = None,
           anchor: str = "", users_after: Optional[int] = None,
           empty: bool = False) -> Dict[str, Any]:
    """Make branch chat. Caller checked owner. ``empty`` keeps no messages."""
    if private_chats.has(source_id):
        raise BranchError(private_chats.NO_COPY)
    try:
        source = manager.get_session(source_id)
    except KeyError:
        source = None
    if source is None:
        raise BranchError("Chat not found")
    history = list(source.history)
    cut = 0 if empty else cut_index(history, message_id=message_id, anchor=anchor, users_after=users_after)
    keep = history[:cut]
    point = next((str(_meta(m).get("_db_id")) for m in reversed(keep) if _meta(m).get("_db_id")), None)

    new_id = str(uuid.uuid4())
    name = (source.name or "Chat").strip()
    if not name.endswith(BRANCH_SUFFIX):
        name += BRANCH_SUFFIX
    src_owner = getattr(source, "owner", None)
    branch_sess = manager.create_session(
        session_id=new_id, name=name, endpoint_url=source.endpoint_url, model=source.model,
        owner=src_owner,
        headers=getattr(source, "headers", None), endpoint_id=getattr(source, "endpoint_id", None),
    )
    origin = {"session_id": source_id, "name": source.name or "", "message_id": point,
              "at": datetime.now(timezone.utc).isoformat()}

    db = _database.SessionLocal()
    summary_map: Dict[str, Optional[str]] = {}
    try:
        src_row = db.query(_database.Session).filter(_database.Session.id == source_id).first()
        new_row = db.query(_database.Session).filter(_database.Session.id == new_id).first()
        if src_row is not None and new_row is not None:
            for col in _COPIED_COLUMNS:
                if hasattr(src_row, col):
                    setattr(new_row, col, getattr(src_row, col))
            new_row.branch_of = json.dumps(origin)
        for msg in keep:
            sid = _meta(msg).get("summary_id")
            if sid and sid not in summary_map:
                summary_map[sid] = _copy_summary(db, source_id, new_id, str(sid), src_owner)
        db.commit()
    except Exception:
        db.rollback()
        if hasattr(manager, "delete_session"):
            manager.delete_session(new_id)
        raise
    finally:
        db.close()

    for attr in _MEMORY_ATTRS:
        if hasattr(source, attr):
            try:
                setattr(branch_sess, attr, getattr(source, attr))
            except Exception:
                pass

    for msg in keep:
        meta = remap_summary({k: v for k, v in _meta(msg).items() if k not in _META_DROP}, summary_map)
        content = msg.content
        if isinstance(content, list):
            content = json.loads(json.dumps(content))
        branch_sess.add_message(ChatMessage(msg.role, content, meta or None))
        link_summary_message(branch_sess, meta)
    from src.trust import chat_grants
    chat_grants.inherit(source_id, new_id, keep)
    from src.mcp_host import chat_servers
    chat_servers.inherit(source_id, new_id)

    try:
        from src.automations.event_bus import fire_event
        fire_event("session_created", src_owner)
    except Exception:
        logger.debug("session_created event dispatch failed", exc_info=True)
    return {"id": new_id, "name": name, "kept": len(keep), "branch_of": origin}


def copy_summaries(source_id: str, new_id: str, keep: List[Any], owner) -> Dict[str, Optional[str]]:
    """Copy summary records into chat ``new_id``. Old id -> new id; {} on DB error."""
    ids = list(dict.fromkeys(str(_meta(m).get("summary_id")) for m in keep if _meta(m).get("summary_id")))
    if not ids:
        return {}
    with _database.SessionLocal() as db:
        try:
            out = {sid: _copy_summary(db, source_id, new_id, sid, owner) for sid in ids}
            db.commit()
            return out
        except Exception:
            db.rollback()
            logger.warning("summaries not copied from %s to %s", source_id, new_id, exc_info=True)
            return {}


def remap_summary(meta: Dict[str, Any], summary_map: Dict[str, Optional[str]]) -> Dict[str, Any]:
    """``meta`` with summary id remapped to copy's (dropped if not copied)."""
    old_sid = meta.get("summary_id")
    if old_sid:
        if summary_map.get(str(old_sid)):
            meta["summary_id"] = summary_map[str(old_sid)]
        else:
            meta.pop("summary_id", None)
    return meta


def link_summary_message(session, meta: Dict[str, Any]) -> None:
    """Point copied compaction record at its new message."""
    new_sid = meta.get("summary_id")
    db_id = (session.history[-1].metadata or {}).get("_db_id") if session.history else None
    if new_sid and db_id and meta.get("compacted"):
        _set_summary_message(new_sid, db_id)


def _set_summary_message(summary_id: str, message_id: str) -> None:
    from core.database import ChatSummary as DbSummary
    with _database.SessionLocal() as db:
        row = db.query(DbSummary).filter(DbSummary.id == summary_id).first()
        if row is not None:
            row.message_id = message_id
            db.commit()


def branch_info(session_id: str) -> Optional[Dict[str, Any]]:
    """Parent chat (with current name), or None."""
    with _database.SessionLocal() as db:
        row = db.query(_database.Session).filter(_database.Session.id == session_id).first()
        raw = getattr(row, "branch_of", None) if row is not None else None
        if not raw:
            return None
        try:
            origin = json.loads(raw)
        except (TypeError, ValueError):
            return None
        if not isinstance(origin, dict):
            return None
        parent = (db.query(_database.Session)
                  .filter(_database.Session.id == origin.get("session_id")).first())
        same_owner = parent is not None and (parent.owner or None) == (row.owner or None)
        origin["exists"] = bool(same_owner)
        if same_owner:
            origin["name"] = parent.name
        return origin


_HEADING = re.compile(r"^\s{0,3}#{1,6}\s+(.+?)\s*#*\s*$", re.M)


def answer_text(manager, session_id: str, message_id: Optional[str], fallback: str = "") -> str:
    """Saved text of this chat's assistant message by id, else page's text."""
    if message_id:
        try:
            sess = manager.get_session(session_id)
        except KeyError:
            sess = None
        for msg in list(getattr(sess, "history", None) or []):
            if str(_meta(msg).get("_db_id") or "") == str(message_id):
                if msg.role != "assistant":
                    raise BranchError("Only an answer can be saved")
                content = msg.content
                if isinstance(content, list):
                    content = "\n".join(str(p.get("text") or "") for p in content
                                        if isinstance(p, dict) and p.get("type") == "text")
                return strip_think(str(content or ""), prompt_echo=False)
    return strip_think(str(fallback or ""), prompt_echo=False)


def heading_title(text: str) -> str:
    m = _HEADING.search(text or "")
    if not m:
        return ""
    return re.sub(r"[*_`]", "", m.group(1)).strip()[:120]


def line_title(text: str) -> str:
    for line in (text or "").splitlines():
        line = re.sub(r"^[\s>*\-#\d.]+", "", line).strip()
        line = re.sub(r"[*_`\[\]]", "", line)
        if line:
            return (line[:60].rsplit(" ", 1)[0] if len(line) > 60 else line).rstrip(" .,:;")
    return "Saved answer"


async def model_title(text: str, owner) -> str:
    """Short utility-model title; '' when unset or failing."""
    try:
        from src.models.endpoints import resolve_endpoint
        from src.models.llm_core import llm_call_async
        url, model, headers = resolve_endpoint("utility", owner=owner)
        if not url or not model:
            return ""
        out = await llm_call_async(
            url, model,
            [{"role": "system", "content": "Give a short title (3 to 7 words) for the note below. "
                                           "Reply with the title only, no quotes or punctuation at the end."},
             {"role": "user", "content": text[:4000]}],
            temperature=0.2, max_tokens=40, headers=headers, timeout=20,
            thinking_mode="off", reasoning_fallback=False)
        title = strip_think(str(out or ""), prompt_echo=False).splitlines()[0] if out else ""
        return title.strip(" \"'#*.").strip()[:120]
    except Exception as exc:
        logger.debug("Note title from the utility model failed: %s", exc)
        return ""


async def save_answer(owner, session_id: str, text: str) -> Dict[str, Any]:
    """Write ``text`` as a wiki page: the project's wiki folder in a project chat, else ``Inbox/`` (filed nightly)."""
    from src.vault import editor as vault_editor, library
    from src.constants import VAULT_INBOX_FOLDER
    if not text.strip():
        raise BranchError("Nothing to save")
    folder = VAULT_INBOX_FOLDER
    try:
        from src.projects import store as projects
        proj = projects.project_of_session(session_id, owner)
        if proj and str(proj.get("name") or "").strip():
            folder = library.project_spot(owner, proj.get("id"), proj["name"])
    except Exception:
        logger.debug("save answer: project of %s not read", session_id, exc_info=True)
    title = heading_title(text) or await model_title(text, owner) or line_title(text)
    props = {"type": "note", "source": "chat", "session": session_id,
             "created": datetime.now(timezone.utc).replace(microsecond=0).isoformat()}
    import uuid
    from src.vault import history as vault_history
    job = "save-answer-" + uuid.uuid4().hex[:12]
    with vault_history.actor("user", session=session_id, job=job, reason="saved from a chat answer"):
        page = vault_editor.create_page(owner, folder, title, text.rstrip() + "\n", props=props)
    return {"title": page.get("title") or title, "path": page.get("path"), "id": page.get("id"), "job": job}
