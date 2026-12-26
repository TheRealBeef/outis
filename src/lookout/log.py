"""Lookout log; never raises."""
from __future__ import annotations

import logging
import threading
import time
from typing import Any, Dict, List

from core.json_store import JsonStore, register_owner_store
from src.constants import LOOKOUT_LOG_FILE, LOOKOUT_LOG_KEEP, LOOKOUT_LOG_TEXT_MAX

logger = logging.getLogger(__name__)
_LOCK = threading.RLock()

EVENTS = {
    "offered": "Suggested", "said": "Said", "accepted": "Accepted", "sent": "Sent to the agent",
    "told_agent": "Told the agent (automatic)", "sent_to_chat": "Sent to another chat", "ran": "Ran",
    "failed": "Run failed", "dismissed": "Dismissed", "fallback": "Fell back to the built-in instructions",
    "error": "Failed",
    "provider_failed": "Failed: the model provider failed (after one retry)",
    "no_json": "Failed: the answer had no usable JSON",
    "told_agent_live": "Told the agent during its turn", "restored": "Dismissal undone",
    "undone": "Undone",
    "stale": "Dropped: the answer already covered it", "trayed": "Missed the turn: back in the tray",
    "after": "Missed the turn: a note on that answer for the next message",
    "dropped": "Dropped: the chat moved on",
    "withdrawn": "Withdrawn", "deferred": "Not offered: checked only after the turn ends",
    "repeat": "Not offered: repeats an earlier card",
    "nothing": "Reviewed: nothing worth suggesting",
    "model_fallback": "Lookout role model not usable",
    # Note checked against the steps since its look (src/lookout/holds.py), annotated, never removed
    "rechecked": "Checked at delivery",
    "unknown_route": "Not offered: names no documented route",
}
RUN_NOTES = frozenset({"fallback", "error", "provider_failed", "no_json", "nothing", "model_fallback"})
USED = frozenset({"accepted", "sent", "told_agent", "told_agent_live", "sent_to_chat", "ran"})


def _path() -> str:
    from src import constants
    return getattr(constants, "LOOKOUT_LOG_FILE", LOOKOUT_LOG_FILE)


_LOG = JsonStore(_path, default=list, ensure_ascii=False)


def _read() -> List[Dict[str, Any]]:
    return [e for e in _LOG.read() if isinstance(e, dict)]


def _write(items: List[Dict[str, Any]]) -> None:
    _LOG.write(items[-LOOKOUT_LOG_KEEP:])


def record(owner: Any, event: str, *, card: str = "", kind: str = "", where: str = "", text: str = "",
           chat: str = "", round: Any = None) -> None:
    """Append one event."""
    if event not in EVENTS:
        return
    entry = {"t": time.time(), "owner": str(owner or ""), "event": event, "card": str(card or ""),
             "kind": str(kind or ""), "where": str(where or ""), "chat": str(chat or ""),
             "text": " ".join(str(text or "").split())[:LOOKOUT_LOG_TEXT_MAX]}
    if isinstance(round, int) and not isinstance(round, bool) and round > 0:
        entry["round"] = round
    try:
        with _LOCK:
            items = _read()
            items.append(entry)
            _write(items)
    except Exception as exc:  # never stops Lookout
        logger.debug("Lookout log not written: %s", exc)
    try:
        from src.lookout import effects
        effects.note_event(owner, event, entry["kind"], entry["where"], entry["t"])
    except Exception as exc:
        logger.debug("Lookout trends not counted: %s", exc)


def clear(owner: Any) -> int:
    """Drop owner's events; returns count."""
    key = str(owner or "")
    try:
        with _LOCK:
            items = _read()
            keep = [e for e in items if e.get("owner", "") != key]
            _write(keep)
            return len(items) - len(keep)
    except Exception as exc:
        logger.debug("Lookout log not cleared: %s", exc)
        return 0


def _undo_path() -> str:
    from src import constants
    return constants.LOOKOUT_LOG_UNDO_FILE


_UNDO = JsonStore(_undo_path, ensure_ascii=False)


def _undo_read(now: float) -> Dict[str, Dict[str, Any]]:
    from src.constants import LOOKOUT_LOG_UNDO_SECONDS
    data = _UNDO.read()
    out: Dict[str, Dict[str, Any]] = {}
    for tok, entry in data.items():
        if not isinstance(entry, dict) or not isinstance(entry.get("events"), list):
            continue
        try:
            at = float(entry.get("at") or 0)
        except (TypeError, ValueError):
            continue
        if 0 <= now - at <= LOOKOUT_LOG_UNDO_SECONDS:
            out[str(tok)] = {"owner": str(entry.get("owner") or ""), "at": at,
                             "events": [e for e in entry["events"] if isinstance(e, dict)]}
    return out


def _undo_write(buffer: Dict[str, Dict[str, Any]]) -> None:
    if buffer:
        _UNDO.write(buffer)
    else:
        _UNDO.remove()


def clear_with_undo(owner: Any) -> Dict[str, Any]:
    """Clear owner's events, keep for Undo -> {"cleared", "undo", "until"}."""
    import secrets
    from src.constants import LOOKOUT_LOG_UNDO_SECONDS
    key = str(owner or "")
    try:
        with _LOCK:
            now = time.time()
            buffer = _undo_read(now)
            items = _read()
            gone = [e for e in items if e.get("owner", "") == key]
            token = secrets.token_urlsafe(12) if gone else ""
            if token:
                buffer[token] = {"owner": key, "at": now, "events": gone}
            # Buffer first: crash between writes never loses events.
            _undo_write(buffer)
            _write([e for e in items if e.get("owner", "") != key])
            return {"cleared": len(gone), "undo": token,
                    "until": (now + LOOKOUT_LOG_UNDO_SECONDS) if token else 0}
    except Exception as exc:
        logger.debug("Lookout log not cleared: %s", exc)
        return {"cleared": 0, "undo": "", "until": 0}


def pending_undo(owner: Any) -> Dict[str, Any]:
    """Owner's newest undoable Clear, or {}."""
    from src.constants import LOOKOUT_LOG_UNDO_SECONDS
    key = str(owner or "")
    with _LOCK:
        mine = [(e["at"], tok, len(e["events"])) for tok, e in _undo_read(time.time()).items()
                if e["owner"] == key]
    if not mine:
        return {}
    at, tok, n = max(mine)
    return {"undo": tok, "cleared": n, "until": at + LOOKOUT_LOG_UNDO_SECONDS}


def restore(owner: Any, token: str) -> int:
    """Undo a Clear -> count. KeyError: unknown, expired or foreign token."""
    key = str(owner or "")
    with _LOCK:
        buffer = _undo_read(time.time())
        entry = buffer.get(str(token or ""))
        if not entry or entry["owner"] != key:
            raise KeyError(token)
        events = entry["events"]
        items = _read()
        merged = sorted(items + events, key=lambda e: float(e.get("t") or 0))
        _write(merged)
        buffer.pop(str(token), None)
        _undo_write(buffer)
        return len(events)


def view(owner: Any, limit: int = 120) -> Dict[str, Any]:
    """Owner's log for Settings: rows, notes, tally."""
    key = str(owner or "")
    events = [e for e in _read() if e.get("owner", "") == key]
    rows: Dict[str, Dict[str, Any]] = {}
    order: List[str] = []
    notes: List[Dict[str, Any]] = []
    tally: Dict[str, Dict[str, int]] = {}
    for e in events:
        ev = e.get("event")
        if ev in RUN_NOTES:
            notes.append({"t": e.get("t"), "event": ev, "label": EVENTS[ev], "where": e.get("where"),
                          "text": e.get("text")})
            continue
        cid = e.get("card") or f"_{len(order)}"
        row = rows.get(cid)
        if row is None:
            row = {"card": cid, "t": e.get("t"), "kind": e.get("kind"), "where": e.get("where"),
                   "text": e.get("text"), "outcomes": []}
            rows[cid] = row
            order.append(cid)
        if ev in ("offered", "said"):
            row.update({"t": e.get("t"), "text": e.get("text") or row["text"], "kind": e.get("kind") or row["kind"]})
            t = tally.setdefault(row["kind"] or "?", {"offered": 0, "used": 0, "dismissed": 0})
            t["offered"] += 1
        else:
            label = EVENTS[ev] + (f" at round {e['round']}" if isinstance(e.get("round"), int) else "")
            row["outcomes"].append({"event": ev, "label": label, "t": e.get("t"), "round": e.get("round")})
            t = tally.setdefault(row["kind"] or "?", {"offered": 0, "used": 0, "dismissed": 0})
            if ev in USED:
                t["used"] += 1
            elif ev == "dismissed":
                t["dismissed"] += 1
    out_rows = [rows[c] for c in reversed(order)][:max(1, int(limit))]
    out = {"rows": out_rows, "notes": notes[::-1][:20], "tally": tally, "events": EVENTS}
    try:
        out["undo"] = pending_undo(key)
    except Exception as exc:
        logger.debug("Lookout log undo not read: %s", exc)
        out["undo"] = {}
    return out


def move_owner(old: Any, new: Any) -> int:
    """Owner's events and Clear-undo buffers to ``new``; ``new`` None drops them."""
    okey, nkey = str(old or ""), (None if new is None else str(new or ""))
    with _LOCK:
        items = _read()
        moved = [e for e in items if e.get("owner", "") == okey]
        if nkey is None:
            items = [e for e in items if e.get("owner", "") != okey]
        else:
            for e in moved:
                e["owner"] = nkey
        buffer = _undo_read(time.time())
        tokens = [t for t, e in buffer.items() if e["owner"] == okey]
        for t in tokens:
            if nkey is None:
                buffer.pop(t)
            else:
                buffer[t]["owner"] = nkey
        if moved:
            _write(items)
        if tokens:
            _undo_write(buffer)
        return len(moved)


register_owner_store("lookout_log", move_owner)
