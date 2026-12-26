"""Search tools: search_chats."""
import logging
from typing import Dict

logger = logging.getLogger(__name__)


def _mark_outside_chats(result, session_ids) -> Dict:
    """Tainted chat text is outside content. Fails closed."""
    if not isinstance(result, dict) or result.get("error"):
        return result
    try:
        from src.trust import taint
        outside = any(taint.is_tainted(sid) for sid in session_ids if sid)
    except Exception:
        outside = True
    if outside:
        result = {**result, "untrusted_content": True}
        result.pop("own_data_result", None)
    return result


async def do_search_chats(
    query: str,
    limit: int | None = 20,
    owner: str | None = None,
    exclude_session_id: str | None = None,
    scope: str | None = None,
    current_session_id: str | None = None,
) -> Dict:
    """Search transcripts of calling user's sessions only.

    Owner filter blocks cross-user leak; no owner -> null-owner rows only.
    """
    try:
        from src.chat import recall as chat_recall

        scope = (scope or "all").strip()
        restrict = None
        if scope == "this_chat":
            if not current_session_id:
                return {"results": "No current chat to search; use scope=all."}
            restrict = current_session_id
        elif scope not in ("", "all"):
            restrict = scope
        hits = chat_recall.search(query, owner=owner, session_id=restrict, limit=limit)
        if exclude_session_id and not restrict:
            hits = [h for h in hits if h["session_id"] != exclude_session_id]
        searched = ""
        if not hits and not restrict:
            searched = "chat titles (no message matched)"
            from src.chat.session_search import search_session_titles

            titled = search_session_titles(query, limit=limit, owner=owner, include_archived=True)
            hits = [{"message_id": r.message_id, "session_id": r.session_id, "session_name": r.session_name,
                     "role": r.role, "snippet": r.content_snippet, "timestamp": r.timestamp,
                     "before": r.context_before, "after": r.context_after, "compacted": False,
                     "archived_chat": None} for r in titled
                    if not exclude_session_id or r.session_id != exclude_session_id]
        if not hits:
            words = [word for word in query.split() if word]
            for width in (4, 3):
                if len(words) <= width:
                    continue
                hits = chat_recall.search(" ".join(words[:width]), owner=owner, session_id=restrict, limit=limit)
                if exclude_session_id and not restrict:
                    hits = [h for h in hits if h["session_id"] != exclude_session_id]
                if hits:
                    searched = f'the first {width} words only ("{" ".join(words[:width])}")'
                    break
        if not hits:
            where = " in this chat" if scope == "this_chat" else ""
            return {"results": f"No chats found matching \"{query}\"{where}.", "own_data_result": True}
        out = {"results": chat_recall.format_hits(query, hits, current_session_id, everything=limit is None)}
        if searched:
            from src.tools import outcome as _outcome
            _outcome.set_outcome(out, "changed", "broader search")
            _outcome.add_note(out, "changed", f'nothing matched "{query}" as asked; these hits are from {searched}')
        return _mark_outside_chats(out, {h.get("session_id") for h in hits})
    except Exception as e:
        logger.error(f"search_chats failed: {e}")
        return {"error": str(e), "exit_code": 1}


async def do_read_chat(content: str, owner: str | None = None, current_session_id: str | None = None) -> Dict:
    """Read part of user's chat, archived turns included."""
    try:
        from src.chat import recall as chat_recall

        args = chat_recall.parse_read_args(content)
        sid = str(args.get("session_id") or "").strip()
        if sid in ("", "current", "this_chat"):
            sid = current_session_id or ""
        if not sid:
            from src.tools.utils import invalid_args
            return invalid_args("read_chat needs a session_id (from search_chats or list_sessions).")

        def _int(key):
            try:
                return int(args[key]) if args.get(key) not in (None, "") else None
            except (TypeError, ValueError):
                return None

        from src.tools.turn_contract import turn_counters
        _turn = turn_counters("read_chat_seen")
        seen = _turn.setdefault("seen", {}) if _turn is not None else None
        result = chat_recall.read(sid, owner=owner, around=(str(args.get("around") or "").strip() or None),
                                  start=_int("start"), end=_int("end"), last=_int("last"),
                                  current_session_id=current_session_id, seen=seen)
        return _mark_outside_chats(result, {sid})
    except Exception as e:
        logger.error(f"read_chat failed: {e}")
        return {"error": str(e), "exit_code": 1}
