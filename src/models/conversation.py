"""Which conversation a model call belongs to: the chat, or an agent working inside it (helper, teacher).

An agent inside a chat has its own prompt, so its own kept request, compaction fork, server slot and KV booking.
Its key names the chat, so chat-level views (status, ledger, forget) still find it.
"""
from __future__ import annotations

import contextvars
from typing import Optional

_MARK = "#agent:"
_CURRENT: "contextvars.ContextVar[Optional[str]]" = contextvars.ContextVar("outis_conversation", default=None)


def key_for(session_id: Optional[str], name: str) -> str:
    return f"{session_id or 'none'}{_MARK}{name}"


def current() -> Optional[str]:
    """Key of the agent running inside a chat, None in the chat itself."""
    return _CURRENT.get()


def resolve(session_id: Optional[str]) -> Optional[str]:
    return _CURRENT.get() or (str(session_id) if session_id else None)


def chat_of(key: Optional[str]) -> str:
    """Chat id of a key ("" = no chat); a chat id is its own chat."""
    chat = str(key or "").split(_MARK, 1)[0]
    return "" if chat == "none" and _MARK in str(key or "") else chat


class own_conversation:
    """Model calls inside the block belong to ``key`` (``with`` / ``async with``); sets the slot key too.
    ``chat_waits``: the chat's turn stands still meanwhile."""

    def __init__(self, key: str, *, chat_waits: bool = False):
        from src.models.llm.request_shape import cache_affinity
        self._key, self._token, self._affinity = str(key), None, cache_affinity(key)
        self._wait = None
        if chat_waits:
            from src.models.kv_admission import waits_for_agents
            self._wait = waits_for_agents(chat_of(key))

    def __enter__(self):
        if self._wait is not None:
            self._wait.__enter__()
        self._token = _CURRENT.set(self._key)
        self._affinity.__enter__()
        return self

    def __exit__(self, *exc):
        if self._wait is not None:
            self._wait.__exit__(None, None, None)
        self._affinity.__exit__(*exc)
        try:
            _CURRENT.reset(self._token)
        except ValueError:  # generator closed from another context
            old = self._token.old_value
            _CURRENT.set(None if old is contextvars.Token.MISSING else old)
        return False

    async def __aenter__(self):
        return self.__enter__()

    async def __aexit__(self, *exc):
        return self.__exit__(*exc)
