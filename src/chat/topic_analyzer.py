"""Conversation topic analysis (/api/conversations/topics, memory extract fallback)."""

import re
from typing import Dict, Any, List

TOPIC_KEYWORDS: Dict[str, List[str]] = {
    "Technology": ["ai", "machine learning", "python", "code", "programming", "computer", "software", "hardware", "algorithm"],
    "Science": ["science", "physics", "chemistry", "biology", "math", "mathematics", "research", "experiment"],
    "Work": ["work", "job", "career", "project", "task", "deadline", "meeting", "colleague", "manager"],
    "Personal": ["personal", "family", "friend", "relationship", "health", "wellness", "exercise", "diet"],
    "Learning": ["learn", "study", "education", "course", "tutorial", "guide", "how to", "explain"],
    "Creativity": ["write", "story", "create", "design", "art", "music", "draw", "paint"],
    "Planning": ["plan", "schedule", "organize", "arrange", "coordinate", "timeline", "calendar"],
    "Troubleshooting": ["error", "bug", "fix", "problem", "issue", "debug", "troubleshoot"],
}


_KW_RE = {kw: re.compile(rf"\b{re.escape(kw)}\b") for kws in TOPIC_KEYWORDS.values() for kw in kws}
_ANY_RE = re.compile(r"\b(?:" + "|".join(re.escape(k) for k in sorted(_KW_RE, key=len, reverse=True)) + r")\b")


def _bulk_histories(session_ids: List[str]):
    """Every chat's messages in one query per 500 chats (was a full session load per chat: 600 statements, seconds
    on a big install). None when the database can't be read."""
    try:
        from core.database import ChatMessage, SessionLocal
        db = SessionLocal()
    except Exception:
        return None
    out: Dict[str, list] = {}
    try:
        from core.database import in_chunks
        for part in in_chunks(session_ids):
            rows = (db.query(ChatMessage.session_id, ChatMessage.role, ChatMessage.content)
                    .filter(ChatMessage.session_id.in_(part))
                    .order_by(ChatMessage.session_id, ChatMessage.timestamp).all())
            for sid, role, content in rows:
                out.setdefault(sid, []).append({"role": role, "content": content})
        return out
    except Exception:
        return None
    finally:
        db.close()


def analyze_topics(session_manager, owner: str = None) -> Dict[str, Any]:
    """Topic frequency over owner's non-archived sessions.

    Empty owner -> empty result (no cross-tenant leak). Returns {"topics", "total_topics"}.
    """
    if not owner:
        return {"topics": [], "total_topics": 0}

    topic_counts: Dict[str, int] = {t: 0 for t in TOPIC_KEYWORDS}
    topic_matches: Dict[str, list] = {t: [] for t in TOPIC_KEYWORDS}

    mine = []
    for session_id, session_data in session_manager.sessions.items():
        if session_data.get("archived", False):
            continue
        # strict ownership; ownerless sessions never included
        sess_owner = session_data.get("owner") or getattr(session_data, "owner", None)
        if sess_owner == owner:
            mine.append((session_id, session_data))
    bulk = _bulk_histories([sid for sid, _d in mine]) if hasattr(session_manager, "get_session") else None

    for session_id, session_data in mine:
        if bulk is not None:
            history = bulk.get(session_id, [])
        elif hasattr(session_manager, "get_session"):
            hydrated_session = session_manager.get_session(session_id)
            history = hydrated_session.history
        else:
            hydrated_session = session_data
            history = session_data.get("history", [])

        for msg in history:
            content_raw = msg.get("content") if isinstance(msg, dict) else getattr(msg, "content", None)
            if not content_raw:
                continue

            content = str(content_raw).lower()
            role = msg.get("role") if isinstance(msg, dict) else getattr(msg, "role", "")
            session_name = session_data.get("name", f"Session {session_id[:6]}")

            present = {m.group(0) for m in _ANY_RE.finditer(content)}
            if not present:
                continue
            for topic, keywords in TOPIC_KEYWORDS.items():
                if present.isdisjoint(keywords):
                    continue
                for kw in keywords:
                    kw_re = _KW_RE[kw]
                    if kw_re.search(content):
                        topic_counts[topic] += 1
                        sentences = re.split(r'[.!?]', str(content_raw))
                        for sentence in sentences:
                            if kw_re.search(sentence.lower()):
                                topic_matches[topic].append({
                                    "session_id": session_id,
                                    "session_name": session_name,
                                    "role": role,
                                    "snippet": sentence.strip(),
                                    "keyword": kw,
                                })
                                break

    results = []
    for topic, count in topic_counts.items():
        if count == 0:
            continue
        matches = topic_matches[topic]
        unique, seen = [], set()
        for m in matches:
            key = f"{m['session_id']}-{m['snippet'][:50]}"
            if key not in seen:
                seen.add(key)
                unique.append(m)
        results.append({
            "topic": topic,
            "frequency": count,
            "examples": unique[:5],
            "session_count": len({m["session_id"] for m in unique}),
        })

    results.sort(key=lambda x: x["frequency"], reverse=True)
    return {"topics": results, "total_topics": len(results)}
