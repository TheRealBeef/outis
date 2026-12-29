import logging
from datetime import datetime, timedelta, timezone
from typing import Tuple, Dict, Any, Optional

logger = logging.getLogger(__name__)


def _utcnow() -> datetime:
    """Naive UTC, matching naive DateTime columns."""
    return datetime.now(timezone.utc).replace(tzinfo=None)


class CleanupConfig:
    """Cleanup thresholds."""
    ARCHIVE_AFTER_DAYS = 7
    DELETE_AFTER_DAYS = 14
    MIN_MESSAGES_TO_KEEP = 20
    PRESERVE_RECENT_COUNT = 10
    PROTECTED_KEYWORDS = ['important', 'remember', 'save this', 'keep', 'bookmark']
    ESTIMATED_MESSAGE_SIZE_BYTES = 512


def _apply_owner_filter(query, DbSession, owner: Optional[str]):
    """Restrict to owner's rows. SECURITY: null-owner rows never match."""
    if owner is None:
        return query
    return query.filter(DbSession.owner == owner)


def _short_chats(db, owner: Optional[str], cutoff: datetime) -> list:
    """(session, stored rows) of old archived chats under MIN_MESSAGES_TO_KEEP, counted from the messages."""
    from sqlalchemy import func
    from core.database import ChatMessage, ChatMessageArchive, Session as DbSession
    q = db.query(DbSession).filter(
        DbSession.archived == True,  # noqa: E712
        DbSession.last_accessed < cutoff,
        DbSession.is_important == False,  # noqa: E712
        DbSession.incognito.isnot(True),  # its messages are not stored, so none to count
    )
    sessions = _apply_owner_filter(q, DbSession, owner).all()
    counts: Dict[str, int] = {}
    for model in (ChatMessage, ChatMessageArchive):
        rows = db.query(model.session_id, func.count()).group_by(model.session_id)
        for sid, n in rows.all():
            counts[sid] = counts.get(sid, 0) + n
    return [(s, counts.get(s.id, 0)) for s in sessions if counts.get(s.id, 0) < CleanupConfig.MIN_MESSAGES_TO_KEEP]


async def archive_inactive_sessions(session_manager, owner: Optional[str] = None) -> int:
    """Archive sessions idle past ARCHIVE_AFTER_DAYS; returns count."""
    cutoff_date = _utcnow() - timedelta(days=CleanupConfig.ARCHIVE_AFTER_DAYS)
    archived_count = 0

    from core.database import SessionLocal, Session as DbSession
    from src.data import lifecycle
    with SessionLocal() as db:
        try:
            q = db.query(DbSession.id).filter(
                DbSession.last_accessed < cutoff_date,
                DbSession.archived == False
            )
            q = _apply_owner_filter(q, DbSession, owner)
            sids = [r[0] for r in q.all()]
        except Exception as e:
            logger.error(f"Error archiving sessions: {e}")
            sids = []

    for sid in sids:
        try:
            if lifecycle.archive_chat(owner, sid, by="server")["changed"]:
                archived_count += 1
        except Exception as e:
            logger.error(f"Error archiving session {sid}: {e}")
    if archived_count:
        logger.info(f"Archived {archived_count} inactive sessions")

    return archived_count

async def cleanup_old_sessions(session_manager, owner: Optional[str] = None) -> Tuple[int, float]:
    """Delete old archived small sessions; returns (count, MB freed)."""
    cutoff_date = _utcnow() - timedelta(days=CleanupConfig.DELETE_AFTER_DAYS)
    deleted_count = 0
    space_freed = 0

    from core.database import SessionLocal, Session as DbSession
    with SessionLocal() as db:
        try:
            recent_q = db.query(DbSession).order_by(DbSession.created_at.desc())
            recent_q = _apply_owner_filter(recent_q, DbSession, owner)
            all_sessions = recent_q.all()
            recent_session_ids = {session.id for session in all_sessions[:CleanupConfig.PRESERVE_RECENT_COUNT]}

            sessions_to_delete = []
            preserved_count = 0

            for session, message_count in _short_chats(db, owner, cutoff_date):
                if session.id in recent_session_ids:
                    preserved_count += 1
                    continue

                session_name_lower = session.name.lower() if session.name else ""
                if any(keyword in session_name_lower for keyword in CleanupConfig.PROTECTED_KEYWORDS):
                    preserved_count += 1
                    continue

                sessions_to_delete.append(session)
                space_freed += message_count * CleanupConfig.ESTIMATED_MESSAGE_SIZE_BYTES

            session_ids = [session.id for session in sessions_to_delete]
            if session_ids:
                db.query(DbSession).filter(DbSession.id.in_(session_ids)).delete(synchronize_session=False)
                deleted_count = len(session_ids)
                db.commit()

                for session_id in session_ids:
                    if session_id in session_manager.sessions:
                        del session_manager.sessions[session_id]

            if deleted_count > 0:
                space_freed_mb = space_freed / (1024 * 1024)
                logger.info(f"Deleted {deleted_count} old sessions, freeing approximately {space_freed_mb:.2f} MB")
                return deleted_count, space_freed_mb

        except Exception as e:
            logger.error(f"Error cleaning up old sessions: {e}")
            db.rollback()

    return deleted_count, 0.0

async def get_cleanup_preview(owner: Optional[str] = None) -> Dict[str, Any]:
    """Dry-run preview of archive / delete."""
    cutoff_archive = _utcnow() - timedelta(days=CleanupConfig.ARCHIVE_AFTER_DAYS)
    cutoff_delete = _utcnow() - timedelta(days=CleanupConfig.DELETE_AFTER_DAYS)

    sessions_to_archive = []
    sessions_to_delete = []
    estimated_space_freed = 0
    preserved_sessions = []

    from core.database import SessionLocal, Session as DbSession
    with SessionLocal() as db:
        try:
            archive_q = db.query(DbSession).filter(
                DbSession.last_accessed < cutoff_archive,
                DbSession.archived == False
            )
            archive_q = _apply_owner_filter(archive_q, DbSession, owner)
            archive_candidates = archive_q.all()

            for session in archive_candidates:
                sessions_to_archive.append({
                    "id": session.id,
                    "name": session.name,
                    "last_accessed": session.last_accessed.isoformat() if session.last_accessed else "Unknown",
                    "message_count": session.message_count
                })

            recent_q = db.query(DbSession).order_by(DbSession.created_at.desc())
            recent_q = _apply_owner_filter(recent_q, DbSession, owner)
            all_sessions = recent_q.all()
            recent_session_ids = {session.id for session in all_sessions[:CleanupConfig.PRESERVE_RECENT_COUNT]}

            for session, message_count in _short_chats(db, owner, cutoff_delete):
                if session.id in recent_session_ids:
                    preserved_sessions.append({
                        "id": session.id,
                        "name": session.name,
                        "reason": f"part of last {CleanupConfig.PRESERVE_RECENT_COUNT} sessions",
                        "last_accessed": session.last_accessed.isoformat() if session.last_accessed else "Unknown",
                        "message_count": message_count
                    })
                    continue

                session_name_lower = session.name.lower() if session.name else ""
                matching_keywords = [keyword for keyword in CleanupConfig.PROTECTED_KEYWORDS if keyword in session_name_lower]
                if matching_keywords:
                    preserved_sessions.append({
                        "id": session.id,
                        "name": session.name,
                        "reason": f"contains keyword: {matching_keywords[0]}",
                        "last_accessed": session.last_accessed.isoformat() if session.last_accessed else "Unknown",
                        "message_count": message_count
                    })
                    continue

                session_space = message_count * CleanupConfig.ESTIMATED_MESSAGE_SIZE_BYTES
                estimated_space_freed += session_space

                sessions_to_delete.append({
                    "id": session.id,
                    "name": session.name,
                    "last_accessed": session.last_accessed.isoformat() if session.last_accessed else "Unknown",
                    "message_count": message_count,
                    "estimated_size_kb": round(session_space / 1024, 2)
                })

        except Exception as e:
            logger.error(f"Error generating cleanup preview: {e}")

    return {
        "sessions_to_archive": sessions_to_archive,
        "sessions_to_delete": sessions_to_delete,
        "preserved_sessions": preserved_sessions,
        "estimated_space_freed_mb": round(estimated_space_freed / (1024 * 1024), 2)
    }

async def cleanup_sessions(session_manager, owner: Optional[str] = None) -> Tuple[int, int, float]:
    """Archive then delete; returns (archived, deleted, MB freed)."""
    archived_count = 0
    deleted_count = 0
    space_freed_mb = 0.0

    try:
        archived_count = await archive_inactive_sessions(session_manager, owner=owner)
    except Exception as e:
        logger.error(f"Archive operation failed: {e}")

    try:
        deleted_count, space_freed_mb = await cleanup_old_sessions(session_manager, owner=owner)
    except Exception as e:
        logger.error(f"Delete operation failed: {e}")

    return archived_count, deleted_count, space_freed_mb
