"""Session transcript search for UI and agent tools."""

from __future__ import annotations

import logging
import re
from dataclasses import dataclass
from datetime import datetime
from typing import Any, Iterable

from sqlalchemy import text

from core.database import ChatMessage as DBChatMessage
from core.database import Session as DBSession
from core.database import SessionLocal, contains, contains_words, phrase_first

logger = logging.getLogger(__name__)

SEARCH_ROLES = ("user", "assistant")


@dataclass(frozen=True)
class SessionSearchResult:
    message_id: str
    session_id: str
    session_name: str
    role: str
    content: str
    content_snippet: str
    timestamp: str | None
    context_before: list[dict[str, Any]]
    context_after: list[dict[str, Any]]

    def to_dict(self) -> dict[str, Any]:
        return {
            "message_id": self.message_id,
            "session_id": self.session_id,
            "session_name": self.session_name,
            "role": self.role,
            "content_snippet": self.content_snippet,
            "timestamp": self.timestamp,
            "context_before": self.context_before,
            "context_after": self.context_after,
        }


def _iso(value: datetime | None) -> str | None:
    return value.isoformat() if value else None


def _message_to_context(msg: DBChatMessage) -> dict[str, Any]:
    return {
        "message_id": msg.id,
        "role": msg.role,
        "content": msg.content or "",
        "timestamp": _iso(msg.timestamp),
    }


def _snippet(content: str, query: str, radius: int = 60) -> str:
    content = content or ""
    query = query or ""
    if not query:
        return content[: radius * 2]

    low = content.lower()
    found = [(low.find(t.lower()), len(t)) for t in (query, *_query_terms(query))]
    idx, size = found[0] if found[0][0] >= 0 else min((f for f in found if f[0] >= 0), default=(-1, 0))
    if idx == -1:
        return content[: radius * 2]

    start = max(0, idx - radius)
    end = min(len(content), idx + size + radius)
    return ("..." if start > 0 else "") + content[start:end] + ("..." if end < len(content) else "")


_TERM_RE = re.compile(r'"([^"]+)"|[\w][\w._-]*')


def _query_terms(query: str) -> list[str]:
    """Quoted phrases and words of ``query``, as typed."""
    terms = ((m.group(1) or m.group(0).strip("._-")).strip() for m in _TERM_RE.finditer(query))
    return [t for t in terms if t]


def _sanitize_fts_query(query: str) -> str | None:
    """Free text -> safe FTS5 MATCH query (words, quoted phrases)."""
    parts: list[str] = []
    for match in _TERM_RE.finditer(query):
        phrase = match.group(1)
        if phrase is not None:
            phrase = phrase.strip()
            if phrase:
                parts.append('"' + phrase.replace('"', '""') + '"')
            continue

        token = match.group(0).strip("._-")
        if not token:
            continue
        if any(ch in token for ch in "._-"):
            parts.append('"' + token.replace('"', '""') + '"')
        else:
            parts.append(token)

    if not parts:
        return None
    return " ".join(parts)


def _is_sqlite_session(db) -> bool:
    try:
        bind = db.get_bind()
        return getattr(getattr(bind, "dialect", None), "name", None) == "sqlite"
    except Exception:
        return False


def _has_fts_table(db) -> bool:
    if not _is_sqlite_session(db):
        return False
    try:
        row = db.execute(
            text("SELECT 1 FROM sqlite_master WHERE type='table' AND name='chat_messages_fts' LIMIT 1")
        ).first()
        return row is not None
    except Exception as e:
        logger.debug("chat_messages_fts availability check failed: %s", e)
        return False


def _owner_filter(query, owner: str | None, include_legacy_owner: bool):
    if owner is None:
        return query.filter(DBSession.owner.is_(None))
    if not include_legacy_owner:
        return query.filter(DBSession.owner == owner)
    return query.filter((DBSession.owner == owner) | (DBSession.owner.is_(None)))


def _context_for_message(db, msg: DBChatMessage, count: int) -> tuple[list[dict[str, Any]], list[dict[str, Any]]]:
    if count <= 0 or not msg.timestamp:
        return [], []

    before_rows = (
        db.query(DBChatMessage)
        .filter(
            DBChatMessage.session_id == msg.session_id,
            DBChatMessage.role.in_(SEARCH_ROLES),
            DBChatMessage.timestamp < msg.timestamp,
        )
        .order_by(DBChatMessage.timestamp.desc())
        .limit(count)
        .all()
    )
    after_rows = (
        db.query(DBChatMessage)
        .filter(
            DBChatMessage.session_id == msg.session_id,
            DBChatMessage.role.in_(SEARCH_ROLES),
            DBChatMessage.timestamp > msg.timestamp,
        )
        .order_by(DBChatMessage.timestamp.asc())
        .limit(count)
        .all()
    )
    before = [_message_to_context(row) for row in reversed(before_rows)]
    after = [_message_to_context(row) for row in after_rows]
    return before, after


def _rows_to_results(db, rows: Iterable[tuple[DBChatMessage, str, str]], query: str, context_messages: int) -> list[SessionSearchResult]:
    results: list[SessionSearchResult] = []
    for msg, session_name, snippet in rows:
        before, after = _context_for_message(db, msg, context_messages)
        content = msg.content or ""
        results.append(
            SessionSearchResult(
                message_id=msg.id,
                session_id=msg.session_id,
                session_name=session_name or "Untitled",
                role=msg.role,
                content=content,
                content_snippet=snippet or _snippet(content, query),
                timestamp=_iso(msg.timestamp),
                context_before=before,
                context_after=after,
            )
        )
    return results


def _trigram_match(query: str) -> str | None:
    """FTS5 MATCH for every trigram of ``query`` (or an inline-media row); None under 3 chars.

    Any message whose text holds ``query`` (case aside) holds each of its trigrams, so the hits are a
    superset of the LIKE matches; the index folds case at least as widely as LIKE, and inline-media rows
    are indexed as the placeholder, so they always come back as candidates."""
    from src.constants import CHAT_SEARCH_MEDIA_PLACEHOLDER

    def grams(s: str) -> str:
        found = sorted({s[i:i + 3] for i in range(len(s) - 2)})
        return " AND ".join('"' + g.replace('"', '""') + '"' for g in found)

    if len(query) < 3 or "\x00" in query:
        return None
    return f"({grams(query)}) OR ({grams(CHAT_SEARCH_MEDIA_PLACEHOLDER)})"


def _trigram_candidates(db, query: str) -> list[str] | None:
    """Message ids that may hold ``query``; None = scan everything (no index, short query, too many candidates)."""
    from src.constants import CHAT_TRIGRAM_MAX_CANDIDATES, CHAT_TRIGRAM_TABLE
    match = _trigram_match(query)
    if match is None or not _is_sqlite_session(db):
        return None
    try:
        if db.execute(text("SELECT 1 FROM sqlite_master WHERE type='table' AND name=:t"),
                      {"t": CHAT_TRIGRAM_TABLE}).first() is None:
            return None
        hits = f"SELECT rowid FROM {CHAT_TRIGRAM_TABLE} WHERE {CHAT_TRIGRAM_TABLE} MATCH :m"
        params = {"m": match, "cap": CHAT_TRIGRAM_MAX_CANDIDATES + 1}
        n = db.execute(text(f"SELECT count(*) FROM ({hits} LIMIT :cap)"), params).scalar() or 0
        if n > CHAT_TRIGRAM_MAX_CANDIDATES:
            return None
        if not n:
            return []
        rows = db.execute(
            text(f"SELECT f.message_id FROM chat_messages_fts f WHERE f.rowid IN ({hits} LIMIT :cap)"), params
        ).fetchall()
    except Exception as e:
        logger.debug("trigram candidates unavailable; scanning: %s", e)
        return None
    return [r[0] for r in rows]


def _search_like(
    db,
    query: str,
    limit: int,
    owner: str | None,
    include_archived: bool,
    context_messages: int,
    restrict_owner: bool,
    include_legacy_owner: bool,
) -> list[SessionSearchResult]:
    candidates = _trigram_candidates(db, query)
    if candidates is not None and not candidates:
        return []
    q = (
        db.query(DBChatMessage, DBSession.name)
        .join(DBSession, DBChatMessage.session_id == DBSession.id)
        .filter(
            contains(DBChatMessage.content, query),
            DBChatMessage.role.in_(SEARCH_ROLES),
        )
    )
    if candidates is not None:
        q = q.filter(DBChatMessage.id.in_(candidates))
    if not include_archived:
        q = q.filter(DBSession.archived == False)
    q = q.filter(~DBSession.name.like("SFT trace batch%"))
    if restrict_owner:
        q = _owner_filter(q, owner, include_legacy_owner)
    rows = q.order_by(DBChatMessage.timestamp.desc()).limit(limit).all()
    shaped = ((msg, session_name, _snippet(msg.content or "", query)) for msg, session_name in rows)
    return _rows_to_results(db, shaped, query, context_messages)


def search_session_titles(
    query: str,
    limit: int = 20,
    owner: str | None = None,
    include_archived: bool = False,
    context_messages: int = 1,
    include_legacy_owner: bool = True,
    db=None,
) -> list[SessionSearchResult]:
    """Find transcripts by session title; owner / archived scoped."""
    query = (query or "").strip()
    if not query:
        return []

    limit = None if limit is None else max(1, int(limit or 20))
    context_messages = max(0, min(int(context_messages or 0), 3))
    owns_db = db is None
    if owns_db:
        db = SessionLocal()
    try:
        from src.documents import item_tags
        tag_like = item_tags.like_pattern(query)
        name_cond = contains_words(query, DBSession.name)
        if tag_like:
            name_cond = name_cond | DBSession.tags.ilike(tag_like, escape="\\")
        sessions = db.query(DBSession).filter(
            name_cond,
            ~DBSession.name.like("SFT trace batch%"),
        )
        if not include_archived:
            sessions = sessions.filter(DBSession.archived == False)
        sessions = _owner_filter(sessions, owner, include_legacy_owner)
        sessions = sessions.order_by(phrase_first(query, DBSession.name), DBSession.updated_at.desc()).limit(limit).all()

        rows = []
        for session in sessions:
            message = (
                db.query(DBChatMessage)
                .filter(
                    DBChatMessage.session_id == session.id,
                    DBChatMessage.role.in_(SEARCH_ROLES),
                )
                .order_by(DBChatMessage.timestamp.desc())
                .first()
            )
            if message is not None:
                rows.append((message, session.name, _snippet(message.content or "", query)))
        return _rows_to_results(db, rows, query, context_messages)
    finally:
        if owns_db:
            db.close()


def _fetch_messages_by_id(db, message_ids):
    """(message, session_name) for many ids in one IN query (no N+1)."""
    if not message_ids:
        return {}
    rows = (
        db.query(DBChatMessage, DBSession.name)
        .join(DBSession, DBChatMessage.session_id == DBSession.id)
        .filter(DBChatMessage.id.in_(message_ids))
        .all()
    )
    return {msg.id: (msg, session_name) for msg, session_name in rows}


def _search_fts(
    db,
    query: str,
    limit: int,
    owner: str | None,
    include_archived: bool,
    context_messages: int,
    restrict_owner: bool,
    include_legacy_owner: bool,
) -> list[SessionSearchResult] | None:
    fts_query = _sanitize_fts_query(query)
    if not fts_query or not _has_fts_table(db):
        return None

    archived_clause = "" if include_archived else "AND s.archived = 0"
    if not restrict_owner:
        owner_clause = ""
    elif owner is None:
        owner_clause = "AND s.owner IS NULL"
    elif not include_legacy_owner:
        owner_clause = "AND s.owner = :owner"
    else:
        owner_clause = "AND (s.owner = :owner OR s.owner IS NULL)"
    params: dict[str, Any] = {"fts_query": fts_query, "limit": -1 if limit is None else limit}
    if restrict_owner and owner is not None:
        params["owner"] = owner

    sql = text(
        f"""
        SELECT
            m.id AS message_id,
            snippet(chat_messages_fts, 0, '', '', '...', 24) AS content_snippet
        FROM chat_messages_fts
        JOIN chat_messages m ON m.id = chat_messages_fts.message_id
        JOIN sessions s ON s.id = m.session_id
        WHERE chat_messages_fts MATCH :fts_query
          {archived_clause}
          {owner_clause}
          AND s.name NOT LIKE 'SFT trace batch%'
          AND m.role IN ('user', 'assistant')
        ORDER BY bm25(chat_messages_fts), m.timestamp DESC
        LIMIT :limit
        """
    )

    try:
        hits = db.execute(sql, params).fetchall()
    except Exception as e:
        logger.debug("FTS session search failed; falling back to LIKE: %s", e)
        return None

    if not hits:
        return None

    by_id = _fetch_messages_by_id(db, [hit[0] for hit in hits])
    rows = []
    for hit in hits:
        found = by_id.get(hit[0])
        if found:
            msg, session_name = found
            rows.append((msg, session_name, hit[1] or ""))
    return _rows_to_results(db, rows, query, context_messages)


def search_session_messages(
    query: str,
    limit: int = 20,
    owner: str | None = None,
    include_archived: bool = False,
    context_messages: int = 1,
    restrict_owner: bool = True,
    include_legacy_owner: bool = True,
    db=None,
) -> list[SessionSearchResult]:
    """Transcript search, FTS5 when available. ``owner=None`` = null-owner scope."""
    query = (query or "").strip()
    if not query:
        return []

    limit = None if limit is None else max(1, int(limit or 20))
    context_messages = max(0, min(int(context_messages or 0), 3))

    owns_db = db is None
    if owns_db:
        db = SessionLocal()
    try:
        fts_results = _search_fts(
            db,
            query,
            limit,
            owner,
            include_archived,
            context_messages,
            restrict_owner,
            include_legacy_owner,
        )
        if fts_results is not None and limit is not None and len({r.message_id for r in fts_results}) >= limit:
            fts_only: list[SessionSearchResult] = []
            for result in fts_results:
                if all(r.message_id != result.message_id for r in fts_only):
                    fts_only.append(result)
            return fts_only[:limit]
        if fts_results is not None:
            like_results = _search_like(
                db,
                query,
                limit,
                owner,
                include_archived,
                context_messages,
                restrict_owner,
                include_legacy_owner,
            )
            merged: list[SessionSearchResult] = []
            seen: set[str] = set()
            for result in [*fts_results, *like_results]:
                if result.message_id in seen:
                    continue
                seen.add(result.message_id)
                merged.append(result)
                if limit is not None and len(merged) >= limit:
                    break
            return merged
        return _search_like(
            db,
            query,
            limit,
            owner,
            include_archived,
            context_messages,
            restrict_owner,
            include_legacy_owner,
        )
    finally:
        if owns_db:
            db.close()
