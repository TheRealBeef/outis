"""Does one of the user's own messages state a value? (QUESTIONS_QUALITY.md P1)

Extraction from a clean chat writes values the user's messages back as confirmed (no "Is this right?"
question); values only the assistant, outside content or inference brought stay unconfirmed. A value is backed
when ONE user message holds it: entity values = the entity's name (or an alias) and every word of the value;
memory / timeline lines = the fact check of Organise cards (numbers present, half the content words).
"""
from __future__ import annotations

import re
from contextlib import contextmanager
from contextvars import ContextVar
from typing import Any, Iterable, List, Optional

_TOKEN = re.compile(r"[^\W_]+", re.U)
_BACKING: ContextVar[Optional["Backing"]] = ContextVar("user_backing", default=None)


def _tokens(text: Any) -> List[str]:
    return [t.casefold() for t in _TOKEN.findall(str(text or ""))]


class Backing:
    """The user's messages of one extraction."""

    def __init__(self, texts: Iterable[Any]):
        from src.organise import cards
        self._msgs = []
        for t in texts:
            text = str(t or "")
            if text.strip():
                self._msgs.append((set(_tokens(text)), cards._nums(text),
                                   {w.casefold()[:5] for w in cards._WORD.findall(text)}, text))

    def __bool__(self) -> bool:
        return bool(self._msgs)

    @staticmethod
    def _has(words: set, token: str) -> bool:
        return token in words or (len(token) >= 5 and any(w.startswith(token[:5]) for w in words if len(w) >= 5))

    def entity_value(self, names: Iterable[Any], *values: Any) -> bool:
        """One message names the entity (every word of its name or one alias) and holds every value word."""
        keys = [k for k in (_tokens(n) for n in names) if k]
        want = [t for v in values for t in _tokens(v)]
        if not keys or not want:
            return False
        for words, _n, _s, _t in self._msgs:
            if any(all(self._has(words, t) for t in k) for k in keys) and all(self._has(words, t) for t in want):
                return True
        return False

    def line(self, text: Any) -> bool:
        """One message states the line (numbers present, at least half its content words)."""
        from src.organise import cards
        claim = str(text or "")
        if not claim.strip():
            return False
        return any(cards._supported(claim, raw, nums, stems) for _w, nums, stems, raw in self._msgs)


@contextmanager
def user_said(texts: Iterable[Any]):
    """Writes in the block check their values against these user messages (empty = none backed)."""
    token = _BACKING.set(Backing(texts))
    try:
        yield
    finally:
        _BACKING.reset(token)


def current() -> Optional[Backing]:
    b = _BACKING.get()
    return b if b else None


def user_messages(messages: Iterable[Any]) -> List[str]:
    """User-role texts of chat messages (dicts or objects; text blocks only)."""
    out = []
    for m in messages or []:
        role = m.get("role") if isinstance(m, dict) else getattr(m, "role", "")
        if role != "user":
            continue
        content = m.get("content") if isinstance(m, dict) else getattr(m, "content", "")
        if isinstance(content, list):
            content = " ".join(b.get("text", "") for b in content if isinstance(b, dict) and b.get("type") == "text")
        if str(content or "").strip():
            out.append(str(content))
    return out
