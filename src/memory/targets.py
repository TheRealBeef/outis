"""chat-only targets (knowledge.md "Chat-only targets").

A target that matters only in one chat is stored with scope ``chat:<sid>`` and ``expires`` (YYYY-MM-DD UTC,
``memory_chat_target_days`` after capture). It is recalled only in that chat and never folded. Expired ones are
not deleted: they wait in the Memory window's review (counted in the one memory Needs-you roll-up) for Keep lasting / Keep
for this chat / Move to Trash. When the chat is deleted for good its chat-only targets go to the memory Trash.
Targets saved before the scope existed (``MEMORY_CHAT_SCOPE_SINCE``) that came from a chat get one review too.
"""
from __future__ import annotations

import logging
from typing import Any, Dict, Iterable, List, Optional

logger = logging.getLogger(__name__)

ACTIONS = ("lasting", "chat", "extend", "trash")


def review(manager, owner: Optional[str], now: Optional[float] = None) -> Dict[str, Any]:
    """``{expired, unsorted, days}``: owner's targets to look at (annotated with ``from``)."""
    from src.constants import MEMORY_TARGET_REVIEW_MAX
    from src.memory import sources
    from src.memory.context import chat_target_days, targets_to_review
    got = targets_to_review(manager.load(owner=owner), now)
    rows = {k: v[:MEMORY_TARGET_REVIEW_MAX] for k, v in got.items()}
    sources.annotate(owner, rows["expired"] + rows["unsorted"])
    return {**rows, "days": chat_target_days()}


def counts(manager, owner: Optional[str], now: Optional[float] = None) -> Dict[str, int]:
    from src.memory.context import targets_to_review
    got = targets_to_review(manager.load(owner=owner), now)
    return {k: len(v) for k, v in got.items()}


def settle(manager, owner: Optional[str], ids: Iterable[str], action: str, *, vector=None,
           now: Optional[float] = None) -> Dict[str, Any]:
    """``action`` on owner's targets ``ids``: lasting (scope dropped, kept out of the one-off review), chat
    (only the chat it was saved in, fresh expiry), extend (fresh expiry), trash (memory Trash, Undo).
    -> ``{changed, ids, skipped, undo?}``. ValueError on a bad action."""
    from src.memory import trash as memory_trash
    from src.memory.context import (EXPIRES_KEY, SCOPE_CHECKED_KEY, expiry_from, kind_of, scope_chat)
    from src.memory.store import MEMORY_STORE_LOCK
    from src.vault import history as vault_history
    if action not in ACTIONS:
        raise ValueError(f"action is one of {', '.join(ACTIONS)}")
    want = {str(i) for i in ids or () if str(i or "").strip()}
    if action == "trash":
        mine = [m for m in manager.load(owner=owner) if m.get("id") in want and kind_of(m) == "target"]
        gone = memory_trash.trash_many(owner, [m["id"] for m in mine]) if mine else []
        done = sorted(m["id"] for m in gone)
        return {"changed": len(done), "ids": done, "skipped": len(want) - len(done),
                "undo": {"source": "memories", "ids": done}}
    changed: List[str] = []
    with MEMORY_STORE_LOCK:
        entries = manager.load_all_for_update()
        for e in entries:
            if e.get("id") not in want or kind_of(e) != "target" or (owner and e.get("owner") != owner):
                continue
            if action == "lasting":
                if scope_chat(e):
                    e.pop("scope", None)
                e.pop(EXPIRES_KEY, None)
                e[SCOPE_CHECKED_KEY] = True
            elif action == "chat":
                if not e.get("session_id"):
                    continue
                e["scope"] = f"chat:{e['session_id']}"
                e[EXPIRES_KEY] = expiry_from(now)
            else:
                if not scope_chat(e):
                    continue
                e[EXPIRES_KEY] = expiry_from(now)
            changed.append(e["id"])
        if changed:
            with vault_history.actor("user", reason="review chat-only targets"):
                manager.save(entries)
    return {"changed": len(changed), "ids": sorted(changed), "skipped": len(want) - len(changed)}


def on_chat_purged(owner: Optional[str], sid: str) -> int:
    """The chat is gone for good: its chat-only targets go to the memory Trash. -> how many."""
    from src.memory import trash as memory_trash
    if not str(sid or "").strip():
        return 0
    return memory_trash.trash_scope(owner, f"chat:{sid}", reason="chat deleted")


def expired_count(manager, owner: Optional[str], now: Optional[float] = None) -> int:
    """Expired chat-only targets waiting for review (the memory Needs-you roll-up adds them; the one-off
    review of older targets stays in the Memory window only)."""
    try:
        return counts(manager, owner, now)["expired"]
    except Exception:
        logger.debug("target review counts failed", exc_info=True)
        return 0

