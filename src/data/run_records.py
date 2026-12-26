"""Undo claims for run records, so of two concurrent undos exactly one applies.

``claim_undo``: in-process claim for records kept in JSON (run details, journals); the caller
re-reads the record inside the claim and refuses when it is undone already.
``claim_column``: conditional UPDATE for records with their own "undone" column.
"""
from __future__ import annotations

import threading
from contextlib import contextmanager
from datetime import datetime, timezone
from typing import Any, Hashable, Iterator, Optional

_CLAIMS: set = set()
_GUARD = threading.Lock()


class UndoBusy(Exception):
    """Another undo of the same record is running."""


@contextmanager
def claim_undo(kind: str, key: Hashable, busy: Optional[Exception] = None) -> Iterator[None]:
    """Hold the undo claim on ``(kind, key)``; raises ``busy`` (or UndoBusy) when held."""
    token = (str(kind), key)
    with _GUARD:
        if token in _CLAIMS:
            raise busy if busy is not None else UndoBusy(f"{kind} {key} is being undone")
        _CLAIMS.add(token)
    try:
        yield
    finally:
        with _GUARD:
            _CLAIMS.discard(token)


def claim_column(db, model, row_id: Any, column: str = "undone_at", value: Any = None) -> bool:
    """``UPDATE model SET column = value WHERE id = row_id AND column IS NULL``; True when this call won."""
    col = getattr(model, column)
    if value is None:
        value = datetime.now(timezone.utc).replace(tzinfo=None)
    won = (db.query(model).filter(model.id == row_id, col.is_(None))
           .update({column: value}, synchronize_session=False))
    return won == 1
