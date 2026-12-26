"""Who makes the changes the current context commits (a request handler, a tool call).

Features that keep a change history read it (automation versions: src/automations/versions.py); callers in
any layer set it without importing those features.
"""
from __future__ import annotations

import contextlib
from contextvars import ContextVar
from typing import Iterator, NamedTuple, Optional


class Source(NamedTuple):
    source: str
    note: str = ""
    session_id: str = ""


_SOURCE: ContextVar[Optional[Source]] = ContextVar("outis_change_source", default=None)


def set_source(source: str, note: str = "", session_id: Optional[str] = None) -> None:
    _SOURCE.set(Source(str(source or "system"), str(note or "")[:200], str(session_id or "")))


@contextlib.contextmanager
def as_source(source: str, note: str = "", session_id: Optional[str] = None) -> Iterator[None]:
    token = _SOURCE.set(Source(str(source or "system"), str(note or "")[:200], str(session_id or "")))
    try:
        yield
    finally:
        _SOURCE.reset(token)


def current() -> Optional[Source]:
    return _SOURCE.get()
