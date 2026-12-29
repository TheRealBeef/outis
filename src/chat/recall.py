"""Agent recall of past turns (search_chats, read_chat).

Owner-scoped, read-only. Output untrusted (READ_PRIVATE, external).
"""

from __future__ import annotations

import json
import logging
from typing import Any, Dict, List, Optional

from core.database import ChatMessage as DbChatMessage
from core.database import ChatMessageArchive as DbArchive
from core.database import Session as DbSession
from core.database import contains
import core.database as _database
from src.constants import TOOL_OUTPUT_SPILL_MAX_AGE_DAYS
from core.timefmt import iso_utc, to_user

logger = logging.getLogger(__name__)

_ROLES = ("user", "assistant")


def _owner_ok(query, owner: Optional[str]):
    if owner is None:
        return query.filter(DbSession.owner.is_(None))
    return query.filter((DbSession.owner == owner) | (DbSession.owner.is_(None)))


def owned_session(db, session_id: str, owner: Optional[str]):
    return _owner_ok(db.query(DbSession), owner).filter(DbSession.id == session_id).first()


def _meta(raw) -> Dict[str, Any]:
    try:
        meta = json.loads(raw) if raw else {}
    except (TypeError, ValueError):
        meta = {}
    return meta if isinstance(meta, dict) else {}


def _clip(text: str, limit: int) -> str:
    from core.text_clip import clip
    return clip(text, limit, flat=True) if limit < 400 else clip(str(text or "").strip(), limit)


def _tool_lines(meta: Dict[str, Any], limit: int) -> List[str]:
    out = []
    for event in meta.get("tool_events") or []:
        if not isinstance(event, dict):
            continue
        name = event.get("tool") or "tool"
        what = event.get("command") or event.get("desc") or ""
        result = event.get("output") or ""
        line = f"tool {name}: {_clip(what, 300)}"
        if result:
            line += f" -> {_clip(result, limit)}"
        spill = event.get("spill_path")
        if isinstance(spill, str) and spill.strip():
            line += (f" [result saved to {_clip(spill.strip(), 300)}; read it with read_file"
                     f" offset/limit or grep (files are kept {TOOL_OUTPUT_SPILL_MAX_AGE_DAYS} days)]")
        out.append(line)
    return out


def _snippet(content: str, meta: Dict[str, Any], terms: List[str], radius: int = 90) -> str:
    low = (content or "").lower()
    for term in terms:
        idx = low.find(term)
        if idx >= 0:
            start, end = max(0, idx - radius), min(len(content), idx + len(term) + radius)
            return ("…" if start else "") + " ".join(content[start:end].split()) + ("…" if end < len(content) else "")
    for line in _tool_lines(meta, 400):
        if any(t in line.lower() for t in terms):
            return line
    return _clip(content, radius * 2)


def _row_matches(row, terms: List[str], any_term: bool) -> bool:
    """LIKE hit only via prompt_manifest is not a match."""
    raw = row.meta_data or ""
    if "prompt_manifest" not in raw:
        return True
    meta = dict(_meta(raw))
    meta.pop("prompt_manifest", None)
    hay = ((row.content or "") + "\n" + json.dumps(meta, ensure_ascii=False)).lower()
    found = [t in hay for t in terms]
    return any(found) if any_term else all(found)


def _like_rows(db, table, terms: List[str], owner, session_id: Optional[str], limit: int, any_term: bool):
    from sqlalchemy import and_, or_
    clauses = []
    for term in terms:
        clauses.append(or_(contains(table.content, term), contains(table.meta_data, term)))
    q = (db.query(table, DbSession.name, DbSession.archived)
         .join(DbSession, table.session_id == DbSession.id)
         .filter(table.role.in_(_ROLES), (or_ if any_term else and_)(*clauses)))
    q = _owner_ok(q, owner).filter(~DbSession.name.like("SFT trace batch%"))
    if session_id:
        q = q.filter(table.session_id == session_id)
    return q.order_by(table.timestamp.desc()).limit(limit).all()


def search(query: str, *, owner: Optional[str], session_id: Optional[str] = None,
           limit: Optional[int] = 0) -> List[Dict[str, Any]]:
    """Message hits, best first. ``limit=None`` = every match."""
    from src.constants import CHAT_RECALL_SEARCH_LIMIT
    from src.chat import session_search
    if limit is not None:
        limit = limit or CHAT_RECALL_SEARCH_LIMIT
    query = (query or "").strip()
    terms = [t.lower() for t in query.split() if t][:8]
    if not terms:
        return []
    hits: List[Dict[str, Any]] = []
    seen = set()

    def add(hit):
        if hit["message_id"] not in seen:
            seen.add(hit["message_id"])
            hits.append(hit)

    with _database.SessionLocal() as db:
        try:
            ranked = session_search.search_session_messages(
                query, limit=100 if session_id and limit is not None else limit, owner=owner,
                include_archived=True,
                context_messages=1, db=db)
        except Exception as exc:  # noqa: BLE001
            logger.debug("ranked chat search failed: %s", exc)
            ranked = []
        for r in ranked:
            if session_id and r.session_id != session_id:
                continue
            add({"message_id": r.message_id, "session_id": r.session_id, "session_name": r.session_name,
                 "role": r.role, "snippet": r.content_snippet, "timestamp": r.timestamp,
                 "before": r.context_before, "after": r.context_after, "compacted": False,
                 "archived_chat": None})
        for any_term in (False, True):
            for table, compacted in ((DbChatMessage, False), (DbArchive, True)):
                try:
                    rows = _like_rows(db, table, terms, owner, session_id, limit, any_term)
                except Exception as exc:  # noqa: BLE001
                    logger.debug("chat recall LIKE search failed: %s", exc)
                    rows = []
                for row, name, archived in rows:
                    if not _row_matches(row, terms, any_term):
                        continue
                    add({"message_id": row.id, "session_id": row.session_id, "session_name": name or "Untitled",
                         "role": row.role, "snippet": _snippet(row.content or "", _meta(row.meta_data), terms),
                         "timestamp": iso_utc(row.timestamp),
                         "before": [], "after": [], "compacted": compacted, "archived_chat": bool(archived)})
            if hits:
                break
        ids = {h["session_id"] for h in hits if h["archived_chat"] is None}
        if ids:
            flags = dict(db.query(DbSession.id, DbSession.archived).filter(DbSession.id.in_(ids)).all())
            for h in hits:
                if h["archived_chat"] is None:
                    h["archived_chat"] = bool(flags.get(h["session_id"]))
    return hits if limit is None else hits[:max(limit, 1) * 3]


def format_hits(query: str, hits: List[Dict[str, Any]], current_session_id: Optional[str],
                *, everything: bool = False) -> str:
    """``everything`` = no cuts; else note omitted matches."""
    from src.constants import CHAT_RECALL_HITS_PER_SESSION, CHAT_RECALL_SEARCH_LIMIT
    per_chat = None if everything else CHAT_RECALL_HITS_PER_SESSION
    groups: Dict[str, List[Dict[str, Any]]] = {}
    for hit in hits:
        group = groups.setdefault(hit["session_id"], [])
        if per_chat is None or len(group) < per_chat:
            group.append(hit)
    total = sum(len(g) for g in groups.values())
    lines = [f"Found {total} match(es) in {len(groups)} chat(s) for \"{query}\":\n"]
    shown = 0
    for sid, group in groups.items():
        first = group[0]
        labels = []
        if sid == current_session_id:
            labels.append("this chat")
        if first.get("archived_chat"):
            labels.append("archived chat")
        label = f" ({', '.join(labels)})" if labels else ""
        lines.append(f"- [**{first['session_name']}**](#session-{sid}){label}")
        lines.append(f"  Open: [Open chat](#session-{sid})")
        for hit in group:
            note = ", compacted away (archived turn)" if hit.get("compacted") else ""
            when = f", {hit['timestamp'][:16]}" if hit.get("timestamp") else ""
            lines.append(f"  Match ({hit['role']}): {hit['snippet']} [msg {hit['message_id']}{when}{note}]")
            if hit.get("before"):
                before = hit["before"][-1]
                lines.append(f"  Before ({before['role']}): {_clip(before['content'], 180)}")
            if hit.get("after"):
                after = hit["after"][0]
                lines.append(f"  After ({after['role']}): {_clip(after['content'], 180)}")
            shown += 1
        lines.append("")
        if not everything and shown >= CHAT_RECALL_SEARCH_LIMIT:
            break
    if not everything and (shown < len(hits)):
        lines.append(f"(Only the best {shown} of {len(hits)}+ matches are shown; limit=0 lists every match.)")
    lines.append("For the full exchange with tool calls: read_chat session_id=<id> around=<msg id> "
                 "(a line ending in … is an excerpt).")
    return "\n".join(lines)


def read(session_id: str, *, owner: Optional[str], around: Optional[str] = None,
         start: Optional[int] = None, end: Optional[int] = None, last: Optional[int] = None,
         current_session_id: Optional[str] = None, seen: Optional[Dict[Any, int]] = None) -> Dict[str, Any]:
    """Stretch of one chat, archived turns marked, with tool calls. No range (around / start / end) = since the
    summary: turns a compaction folded (archived) are left out with one line saying how to read them; in the
    reader's own chat its summary row too (already in context). ``seen`` (per turn): same call on an
    unchanged chat -> a one-line pointer to the earlier result."""
    from src.constants import CHAT_RECALL_MESSAGE_CHARS
    from src.tools.budget import current as _tool_budget
    with _database.SessionLocal() as db:
        sess = owned_session(db, session_id, owner)
        if sess is None:
            return {"error": f"No chat {session_id} found for you.", "exit_code": 1}
        live = db.query(DbChatMessage).filter(DbChatMessage.session_id == session_id).all()
        archived = db.query(DbArchive).filter(DbArchive.session_id == session_id).all()
        rows = [(r, False) for r in live] + [(r, True) for r in archived]
        rows.sort(key=lambda item: (item[0].timestamp is None, item[0].timestamp))
        entries = []
        for row, is_archived in rows:
            meta = _meta(row.meta_data)
            if row.role == "system" and not meta.get("compacted"):
                continue
            if meta.get("source") == "slash":
                continue
            entries.append((row, is_archived, meta))
        n = len(entries)
        if not n:
            return {"results": f"Chat \"{sess.name}\" has no messages."}
        key = (session_id, around, start, end, last, n, entries[-1][0].id)
        if seen is not None:
            if key in seen:
                return {"results": f"Same messages as read_chat call {seen[key]} of this turn (the chat has not "
                                   "changed since): use that result; another range needs start / end or around."}
            seen[key] = len(seen) + 1
        folded_note = ""
        if around:
            idx = next((i for i, e in enumerate(entries) if e[0].id == around), None)
            if idx is None:
                return {"error": f"Message {around} is not in this chat.", "exit_code": 1}
            picks = list(range(max(0, idx - 4), min(n, idx + 6)))
        elif start is not None or end is not None:
            lo = max(0, int(start or 0))
            picks = list(range(lo, min(n, int(end) + 1 if end is not None else lo + 20)))
        else:
            own = bool(current_session_id) and session_id == current_session_id
            delta = [i for i, (_row, is_archived, meta) in enumerate(entries)
                     if not is_archived and not (own and meta.get("compacted"))]
            folded = [i for i, e in enumerate(entries) if e[1]]
            picks = delta[-max(1, int(last or 20)):]
            if folded:
                where = "the summary in your context" if own else "its summary row"
                folded_note = (f"{len(folded)} earlier message(s) (#{folded[0]}-#{folded[-1]}) were folded into "
                               f"{where} and are left out; read them with start / end (0 = oldest) or "
                               "around=<msg id>.\n")
        span = f"messages {picks[0]}-{picks[-1]} of {n}" if picks else f"no messages since the summary ({n} in all)"
        lines = [f"Chat \"{sess.name}\" (#session-{session_id}){' [archived chat]' if sess.archived else ''}: "
                 f"{span} (0 = oldest).\n" + folded_note]
        for i in picks:
            row, is_archived, meta = entries[i]
            when = to_user(row.timestamp).strftime("%Y-%m-%d %H:%M") if row.timestamp else ""
            tags = []
            if is_archived:
                tags.append("compacted away, archived")
            if meta.get("compacted"):
                tags.append("summary of earlier turns")
            tag = f" [{'; '.join(tags)}]" if tags else ""
            lines.append(f"#{i} {row.role.upper()} (msg {row.id}, {when}){tag}:")
            text = row.content or ""
            if text.strip():
                lines.append(_clip(text, CHAT_RECALL_MESSAGE_CHARS))
            for tool_line in _tool_lines(meta, _tool_budget().result_chars):
                lines.append("  " + tool_line)
            lines.append("")
        return {"results": "\n".join(lines)}


def parse_read_args(content: str) -> Dict[str, Any]:
    """read_chat args: JSON, or session_id line then `key: value` lines."""
    content = (content or "").strip()
    try:
        data = json.loads(content)
        if isinstance(data, dict):
            return data
    except (TypeError, ValueError):
        pass
    lines = [ln.strip() for ln in content.splitlines() if ln.strip()]
    out: Dict[str, Any] = {}
    for i, line in enumerate(lines):
        if ":" in line and line.split(":", 1)[0].strip() in ("session_id", "around", "start", "end", "last"):
            key, value = line.split(":", 1)
            out[key.strip()] = value.strip()
        elif i == 0:
            out["session_id"] = line
    return out
