"""Fixed text of the server's own turn rows: whole once, a short form while the whole text is still in the context.

A row keeps what was shortened under ``ONCE_KEY``; ``restore`` (at send) puts the whole text back when its earlier copy
is gone (compaction, trimming), so the rules are never missing."""
from __future__ import annotations

from typing import Any, Dict, List, NamedTuple, Optional, Sequence

from src.constants import SAID_ONCE_KEY as ONCE_KEY



class Piece(NamedTuple):
    whole: str
    short: str
    head: str = ""  # a state: only its newest copy (the last row holding ``head``) counts


def _fixed() -> List[Piece]:
    from src.agent import autonomy, goals
    return [Piece(goals.FRAME, goals.FRAME_AGAIN), Piece(goals.NO_POINTS, goals.NO_POINTS_AGAIN),
            Piece(autonomy.PLAN_GO_ON, autonomy.PLAN_GO_ON_AGAIN)]


def _server_text(row: Any) -> Optional[str]:
    if not isinstance(row, dict) or not isinstance(row.get("content"), str):
        return None
    if row.get("role") == "system":
        return row["content"]
    if row.get("role") != "user":
        return None
    from src.agent.stopped_turn import TRAIL_MARK
    from src.models.ninfer_wire import TURN_CONTEXT_KEY
    meta = row.get("metadata") or {}
    if row.get("_agent_injected") or TURN_CONTEXT_KEY in meta or TRAIL_MARK in meta:
        return row["content"]
    return None


def _in_context(rows: Sequence[Any], piece: Piece, skip: Any = None) -> bool:
    for row in reversed(rows):
        text = _server_text(row) if row is not skip else None
        if text is not None and (piece.head or piece.whole) in text:
            return piece.whole in text
    return False


def shorten(row: Dict[str, Any], rows: Sequence[Any], pieces: Optional[Sequence[Piece]] = None) -> Dict[str, Any]:
    """``row`` with every piece (default: the fixed rules) that ``rows`` already hold in its short form."""
    text = row.get("content")
    if not isinstance(text, str):
        return row
    done = []
    for piece in (_fixed() if pieces is None else pieces):
        if piece.whole and piece.whole in text and _in_context(rows, piece, skip=row):
            text = text.replace(piece.whole, piece.short)
            done.append(piece)
    return {**row, "content": text, ONCE_KEY: [*(row.get(ONCE_KEY) or ()), *done]} if done else row


def restore(messages: List[Dict[str, Any]]) -> List[Dict[str, Any]]:
    out = messages
    for i, row in enumerate(messages or ()):
        if not isinstance(row, dict) or not row.get(ONCE_KEY):
            continue
        text = row["content"]
        for piece in (Piece(*p) for p in row[ONCE_KEY]):  # a saved turn's are plain lists
            if piece.short in text and not _in_context(out[:i], piece):
                text = text.replace(piece.short, piece.whole, 1)
        if text != row["content"]:
            if out is messages:
                out = list(messages)
            out[i] = {**row, "content": text}
    return out
