"""Visual tools' result text shown once per chat.

A note, a level explanation or an output explanation the model already read in this chat is not repeated (the
same text again is counted on one line); a changed text is new and shown. Keyed by the chat's session id and the
exact text (no parsing of prose). In memory, bounded (``VISUAL_SEEN_NOTES_*``); no session id = everything shown.
"""
from __future__ import annotations

import hashlib
import threading
from collections import OrderedDict
from contextvars import ContextVar
from typing import Iterable, List, Optional, Tuple

TOOL: ContextVar[str] = ContextVar("visual_tool", default="draw_custom")
_LOCK = threading.Lock()
_SEEN: "OrderedDict[str, OrderedDict[str, None]]" = OrderedDict()

_ABOUT_ROUTES = {
    "cutout": "cutout_l1", "cutout_animation": "cutout_l1", "rig": "cutout_l1", "rigs": "cutout_l1",
    "motion": "cutout_l1", "motions": "cutout_l1", "guide_cutout": "cutout_l1",
    "scene": "scene", "guide_scenes": "scene", "svg": "svg", "recipe": "recipe", "recipes": "recipe",
    "mermaid": "mermaid", "frames": "frames", "manim": "manim", "guide_manim": "manim", "python": "python",
    "guide_code": "python", "storyboard": "storyboard",
}


def about_route(about) -> Optional[str]:
    """The route a help topic is about, None when it names none (then no hint)."""
    return _ABOUT_ROUTES.get(str(about or "").strip().lower().replace("-", "_").replace(" ", "_"))


def _key(text: str) -> str:
    return hashlib.sha1(" ".join(str(text).split()).encode("utf-8")).hexdigest()[:16]


def fresh(session_id: Optional[str], texts: Iterable[str]) -> Tuple[List[str], int]:
    """(texts not yet shown in this chat, how many were shown before); the fresh ones count as shown now."""
    from src.constants import VISUAL_SEEN_NOTES_CHATS, VISUAL_SEEN_NOTES_PER_CHAT
    items = [t for t in texts if str(t).strip()]
    if not session_id:
        return items, 0
    out, again = [], 0
    with _LOCK:
        seen = _SEEN.pop(session_id, None) or OrderedDict()
        _SEEN[session_id] = seen
        while len(_SEEN) > VISUAL_SEEN_NOTES_CHATS:
            _SEEN.popitem(last=False)
        for t in items:
            k = _key(t)
            if k in seen:
                again += 1
                continue
            seen[k] = None
            out.append(t)
        while len(seen) > VISUAL_SEEN_NOTES_PER_CHAT:
            seen.popitem(last=False)
    return out, again


def once(session_id: Optional[str], text: str) -> bool:
    """True when ``text`` has not been shown in this chat yet (and marks it shown)."""
    return bool(fresh(session_id, [text])[0])


def forget(session_id: Optional[str] = None) -> None:
    """Drop the record of one chat (all chats with no id); tests and chat deletion."""
    with _LOCK:
        if session_id:
            _SEEN.pop(session_id, None)
        else:
            _SEEN.clear()
