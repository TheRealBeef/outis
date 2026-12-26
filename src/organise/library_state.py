"""per-owner knowledge library state (``KNOWLEDGE_STATE_FILE``): re-look log, open re-look questions, last
lift, always-on size, rule lines the user wants left alone. Small JSON; an unreadable file falls back to its backup."""
from __future__ import annotations

import logging
import threading
import time
import uuid
from typing import Any, Dict, List, Optional

from core.json_store import JsonStore, register_owner_store
from src import constants as C

logger = logging.getLogger(__name__)

_LOCK = threading.RLock()
_WEEK_S = 7 * 86400


def _key(owner) -> str:
    return str(owner or "") or "_shared"


_FILE = JsonStore(lambda: C.KNOWLEDGE_STATE_FILE)


def _load() -> Dict[str, Any]:
    return _FILE.read()


def _save(data: Dict[str, Any]) -> None:
    _FILE.write(data)


def get(owner) -> Dict[str, Any]:
    with _LOCK:
        entry = _load().get(_key(owner))
    return entry if isinstance(entry, dict) else {}


def _update(owner, fn) -> Any:
    with _LOCK:
        data = _load()
        entry = data.get(_key(owner))
        entry = entry if isinstance(entry, dict) else {}
        out = fn(entry)
        data[_key(owner)] = entry
        _save(data)
    return out


def relooked_this_week(owner, now: Optional[float] = None) -> List[Dict[str, Any]]:
    now = time.time() if now is None else now
    return [r for r in get(owner).get("relooked") or [] if isinstance(r, dict)
            and float(r.get("at") or 0) > now - _WEEK_S]


def note_relooked(owner, page_ids: List[str], now: Optional[float] = None) -> None:
    now = time.time() if now is None else now

    def fn(entry):
        keep = [r for r in entry.get("relooked") or [] if isinstance(r, dict) and float(r.get("at") or 0) > now - _WEEK_S]
        keep += [{"id": pid, "at": now} for pid in page_ids if pid]
        entry["relooked"] = keep
    _update(owner, fn)


def _live(a: Dict[str, Any], now: float) -> bool:
    return isinstance(a, dict) and not a.get("closed") and \
        float(a.get("at") or 0) > now - C.KNOWLEDGE_RELOOK_ASK_KEEP_DAYS * 86400


def asks(owner, now: Optional[float] = None) -> List[Dict[str, Any]]:
    """Open questions (not closed, not lapsed), oldest first."""
    now = time.time() if now is None else now
    return [dict(a) for a in get(owner).get("asks") or [] if _live(a, now)]


def ask_allowed(owner, now: Optional[float] = None) -> bool:
    """Needs-you budget: no open question and the last one at least KNOWLEDGE_RELOOK_ASK_GAP_DAYS ago."""
    now = time.time() if now is None else now
    every = [a for a in get(owner).get("asks") or [] if isinstance(a, dict)]
    if any(_live(a, now) for a in every):
        return False
    last = max([float(a.get("at") or 0) for a in every] or [0.0])
    return now - last >= C.KNOWLEDGE_RELOOK_ASK_GAP_DAYS * 86400


def add_ask(owner, page: Dict[str, Any], question: str, now: Optional[float] = None) -> Dict[str, Any]:
    now = time.time() if now is None else now
    item = {"id": uuid.uuid4().hex[:12], "page_id": page.get("id") or "", "path": page.get("path") or "",
            "title": page.get("title") or "", "question": question, "hash": page.get("hash") or "", "at": now}
    if "body" in page:
        from src.vault import store as vs
        item["user_hash"] = vs.user_hash(page.get("fm") or {}, page.get("body") or "", item["path"])

    def fn(entry):
        old = [a for a in entry.get("asks") or [] if isinstance(a, dict)
               and float(a.get("at") or 0) > now - 4 * C.KNOWLEDGE_RELOOK_ASK_KEEP_DAYS * 86400]
        entry["asks"] = old + [item]
    _update(owner, fn)
    return item


def close_ask(owner, ask_id: str, why: str = "closed") -> bool:
    def fn(entry):
        hit = False
        for a in entry.get("asks") or []:
            if isinstance(a, dict) and a.get("id") == ask_id and not a.get("closed"):
                a["closed"] = why
                hit = True
        return hit
    return bool(_update(owner, fn))


def drop_ask(owner, ask_id: str) -> bool:
    """Remove a question outright (Undo of the run that asked it)."""
    def fn(entry):
        before = list(entry.get("asks") or [])
        entry["asks"] = [a for a in before if not (isinstance(a, dict) and a.get("id") == ask_id)]
        return len(entry["asks"]) != len(before)
    return bool(_update(owner, fn))


def last_lift(owner) -> float:
    try:
        return float(get(owner).get("lift_at") or 0)
    except (TypeError, ValueError):
        return 0.0


def note_lift(owner, now: Optional[float] = None) -> None:
    now = time.time() if now is None else now

    def fn(entry):
        entry["lift_at"] = now
    _update(owner, fn)


def note_always_on(owner, chars: int, now: Optional[float] = None) -> None:
    """Always-on rules + preferences size after a write: over the target -> ``{chars, at}`` (``at`` kept
    while it stays over); 0 = back under, cleared. Crossing over sends one ``system_status`` notification."""
    now = time.time() if now is None else now
    chars = int(chars or 0)
    cur = get(owner).get("always_on")
    if not chars and not cur:
        return

    def fn(entry):
        if not chars:
            entry.pop("always_on", None)
            return False
        prev = entry.get("always_on") if isinstance(entry.get("always_on"), dict) else {}
        entry["always_on"] = {"chars": chars, "at": float(prev.get("at") or now)}
        return not prev.get("at")
    if _update(owner, fn):
        _notify_always_on(owner, chars)


def _notify_always_on(owner, chars: int) -> None:
    try:
        from urllib.parse import quote
        from src.notify import notifications
        from src.vault import library
        body = "The next Tidy merges and shortens them and moves what only some tasks need. Undo is in Activity."
        notifications.spawn("system_status", f"Rules and preferences are {chars:,} chars; aim for about "
                            f"{library.target_label()}", body, owner=str(owner or "") or None, ref="rules-size",
                            open="#open=library&tab=wiki&page=" + quote(library.rules_rel(), safe=""))
    except Exception:
        logger.debug("rules size notification not sent", exc_info=True)


def always_on_over(owner) -> Dict[str, Any]:
    """``{chars, at}`` while the last write left the always-on set over its target; else {}."""
    got = get(owner).get("always_on")
    return dict(got) if isinstance(got, dict) and got.get("chars") else {}


def keep_lines(owner) -> Dict[str, float]:
    """{line id: at} of rule lines whose change the user undid: Tidy leaves them (a changed line has a new id)."""
    got = get(owner).get("keep_lines")
    return dict(got) if isinstance(got, dict) else {}


def note_keep_lines(owner, line_ids, now: Optional[float] = None) -> None:
    ids = [str(i) for i in line_ids or () if i]
    if not ids:
        return
    now = time.time() if now is None else now

    def fn(entry):
        entry.pop("trim_rejected", None)
        got = entry.get("keep_lines") if isinstance(entry.get("keep_lines"), dict) else {}
        got.update({i: now for i in ids})
        keep = sorted(got.items(), key=lambda kv: kv[1])[-C.ORGANISE_TRIM_KEEP_MAX:]
        entry["keep_lines"] = dict(keep)
    _update(owner, fn)


def move_owner(old, new) -> int:
    """Owner rename / purge (``new`` None)."""
    with _LOCK:
        data = _load()
        entry = data.pop(_key(old), None)
        if entry is None:
            return 0
        if new is not None:
            data[_key(new)] = entry
        _save(data)
    return 1


register_owner_store("knowledge_state", move_owner)
