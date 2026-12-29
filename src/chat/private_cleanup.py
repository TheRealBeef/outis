"""Which incognito chats Outis may delete by itself, and which it leaves out of the chat lists: the same ones."""
from __future__ import annotations

import logging
import os
import time
from typing import Any, Iterable, List, Set, Tuple

from core import private_chats

logger = logging.getLogger(__name__)


def disposable(db, session_ids: Iterable[Any]) -> Set[str]:
    """Those of ``session_ids`` nobody could miss: private from their start, not renamed, starred, filed or archived,
    with nothing saved that belongs to them and nothing pending."""
    from core import database as D
    ids = {str(s) for s in session_ids if private_chats.is_temp(s)}
    if not ids:
        return set()
    S = D.Session
    found: Set[str] = set()
    for part in D.in_chunks(list(ids)):
        found |= {r[0] for r in db.query(S.id).filter(
            S.id.in_(part), S.incognito.is_(True), S.incognito_temp.is_(True), S.is_important.isnot(True),
            S.archived.isnot(True), S.trashed_at.is_(None), S.folder.is_(None))}
        for cls in (D.ChatMessage, D.ChatMessageArchive, D.Document, D.GalleryImage, D.ProjectChat, D.Automation,
                    D.ResearchProject, D.UserTool, D.Memory):
            found -= {r[0] for r in db.query(cls.session_id).filter(cls.session_id.in_(part)).distinct()}
        for cls, over in _pending(D):
            found -= {r[0] for r in db.query(cls.session_id).filter(
                cls.session_id.in_(part), cls.status.notin_(over)).distinct()}
    found -= _job_chats() if found else set()
    return {sid for sid in found if not _has_files(sid)}


def _pending(D) -> tuple:
    """(table, statuses that are over): a row with any other status waits or runs, a status added later too."""
    from src.agent import chat_queue, subagents
    return ((D.ChatWakeup, ("fired", "missed", "failed", "cancelled")), (D.ChatHelper, subagents.TERMINAL),
            (D.ChatQueueItem, chat_queue.TERMINAL), (D.UserQuestion, ("answered", "dismissed", "closed")),
            (D.ChatGoal, ("met", "limit", "stopped")), (D.ChatPlan, ("approved", "done", "dropped")),
            (D.PendingToolApprovalRow, ("rejected",)),
            (D.PendingDraft, ("saved", "discarded", "expired", "failed")),
            (D.BackgroundToolJob, ("delivered", "discarded", "failed")))


def _job_chats() -> Set[str]:
    """Chats with a background command that runs, or whose result is not told yet."""
    from src.sandbox import bg_jobs
    return {str(r.get("session_id")) for r in bg_jobs._load().values()
            if r.get("status") == "running" or not r.get("followed_up")}


def _has_files(session_id: str) -> bool:
    """Files in the chat's workspace folder. Unreadable counts as yes."""
    from src.constants import WORKSPACE_CHAT_MARKER
    from src.workspace import files
    try:
        root = files.default_root()
        rel = files.find_chat_folder(root, session_id) if root is not None else None
        if not rel:
            return False

        def unread(exc):
            raise exc
        return any(set(names) - {WORKSPACE_CHAT_MARKER}
                   for _dir, _sub, names in os.walk(os.path.join(root.path, rel), onerror=unread))
    except Exception:
        logger.debug("files of chat %s not read", session_id, exc_info=True)
        return True


def _in_use(session_id: str) -> bool:
    """Another device may have it open: written to lately, or working."""
    from src.agent import runs
    from src.chat.request import incognito_touched_at
    from src.constants import INCOGNITO_IDLE_SECONDS
    return runs.is_busy(session_id) or time.time() - incognito_touched_at(session_id) < INCOGNITO_IDLE_SECONDS


def purge_old(user: Any, open_id: str = "") -> int:
    """Delete ``user``'s disposable ones unused for a while, one by one, each in its own transaction with the chat purge's
    hooks. Returns how many went."""
    from datetime import timedelta
    from core.database import Session, SessionLocal, utcnow_naive
    from core.deps import owner_filter
    from src.constants import INCOGNITO_IDLE_SECONDS
    from src.data import trash
    cutoff = utcnow_naive() - timedelta(seconds=INCOGNITO_IDLE_SECONDS)
    with SessionLocal() as db:
        old: List[Tuple[str, Any]] = owner_filter(db.query(Session.id, Session.owner), Session, user).filter(
            Session.incognito_temp.is_(True), Session.created_at < cutoff).all()
        may = disposable(db, [sid for sid, _o in old])
    n = 0
    for sid, owner in old:
        if sid not in may or sid == open_id or _in_use(sid):
            continue
        try:
            trash.purge_chat(owner or None, sid)
            n += 1
        except Exception:
            logger.debug("incognito chat %s not purged", sid, exc_info=True)
    return n
