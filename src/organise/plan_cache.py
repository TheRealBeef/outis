"""Planned Organise steps kept until a run applies them.

A run stopped before its apply step (stall, Stop, restart) leaves the clusters / global batches it already
planned here; the next run over unchanged items reuses them instead of asking the model again. Key = the
items' card id + content hash + place + lead persona, so any change to an item re-plans its cluster. Entries
go once a run applies them, or after ``ORGANISE_PLAN_CACHE_DAYS``.
"""
from __future__ import annotations

import json
import logging
import os
import threading
import time
from typing import Any, Dict, Iterable, List, Optional

from core.json_store import JsonStore, register_owner_store
from src import constants as C

logger = logging.getLogger(__name__)

_LOCK = threading.RLock()


def _okey(owner) -> str:
    return str(owner or "")


def _journal() -> str:
    return C.ORGANISE_PLAN_CACHE_FILE + ".log"


# a cache: unreadable means re-plan, never wrong plans
_FILE = JsonStore(lambda: C.ORGANISE_PLAN_CACHE_FILE, on_corrupt="default")


def _snapshot() -> Dict[str, Any]:
    return _FILE.read()


def _apply(data: Dict[str, Any], owner_key: str, fp: str, entry: Dict[str, Any], cutoff: float) -> None:
    mine = data.get(owner_key) if isinstance(data.get(owner_key), dict) else {}
    mine = {k: v for k, v in mine.items() if isinstance(v, dict) and float(v.get("at") or 0) >= cutoff}
    mine[fp] = entry
    data[owner_key] = mine


def _all() -> Dict[str, Any]:
    """File plus journalled puts, in order. A put appends one line (whole-file rewrite per cluster was quadratic);
    torn last line skipped."""
    data = _snapshot()
    try:
        with open(_journal(), encoding="utf-8") as fh:
            for line in fh:
                try:
                    rec = json.loads(line)
                    _apply(data, rec["o"], rec["k"], rec["v"], float(rec["c"]))
                except (ValueError, KeyError, TypeError):
                    continue
    except OSError:
        pass
    return data


def _fold(data: Dict[str, Any]) -> None:
    """Journal gone first (a crash loses cached plans, never brings back dropped ones), then the file."""
    try:
        os.remove(_journal())
    except FileNotFoundError:
        pass
    except OSError:
        logger.warning("organise: plan cache journal not removed", exc_info=True)
        return
    _write(data)


def _write(data: Dict[str, Any]) -> None:
    try:
        _FILE.write(data)
    except OSError:
        logger.warning("organise: plan cache not saved", exc_info=True)


def key(kind: str, parts: Iterable[Any], lead: Any = None) -> str:
    """Fingerprint of one step's input (``parts``: JSON-able, order-free)."""
    from src.organise.cards import content_hash
    rows = sorted(json.dumps(p, sort_keys=True, default=str) for p in parts)
    return f"{kind}:" + content_hash(json.dumps([str(lead or ""), rows]))


def cluster_key(members: List[Dict[str, Any]], lead: Any = None) -> str:
    return key("local", ([m.get("id"), m.get("hash"), m.get("path"), m.get("folder")] for m in members), lead)


def load(owner, now: Optional[float] = None) -> Dict[str, Dict[str, Any]]:
    """Owner's live entries {key: {"at", "ops", "handoffs"}}."""
    now = time.time() if now is None else now
    cutoff = now - C.ORGANISE_PLAN_CACHE_DAYS * 86400
    with _LOCK:
        got = _all().get(_okey(owner))
    got = got if isinstance(got, dict) else {}
    return {k: v for k, v in got.items() if isinstance(v, dict) and float(v.get("at") or 0) >= cutoff}


def put(owner, fp: str, ops: List[Dict[str, Any]], handoffs: Optional[List[Dict[str, Any]]] = None,
        now: Optional[float] = None) -> None:
    """Keep one planned step (copied: apply may change the op dicts)."""
    now = time.time() if now is None else now
    cutoff = now - C.ORGANISE_PLAN_CACHE_DAYS * 86400
    try:
        entry = json.loads(json.dumps({"at": now, "ops": ops, "handoffs": handoffs or []}, default=str))
    except (TypeError, ValueError):
        return
    with _LOCK:
        line = json.dumps({"o": _okey(owner), "k": fp, "v": entry, "c": cutoff}) + "\n"
        try:
            folder = os.path.dirname(C.ORGANISE_PLAN_CACHE_FILE)
            if folder:
                os.makedirs(folder, exist_ok=True)
            with open(_journal(), "a", encoding="utf-8") as fh:
                fh.write(line)
                size = fh.tell()
        except OSError:
            logger.warning("organise: plan cache not saved", exc_info=True)
            return
        if size > C.ORGANISE_PLAN_CACHE_JOURNAL_BYTES:
            _fold(_all())


def drop(owner, fps: Iterable[str]) -> None:
    """Forget entries a run applied."""
    fps = set(fps)
    if not fps:
        return
    with _LOCK:
        data = _all()
        mine = data.get(_okey(owner))
        if not isinstance(mine, dict):
            return
        left = {k: v for k, v in mine.items() if k not in fps}
        if left:
            data[_okey(owner)] = left
        else:
            data.pop(_okey(owner), None)
        _fold(data)


def move_owner(old, new) -> int:
    """Owner's cached plans to ``new`` (``new``'s own win); ``new`` None drops them."""
    with _LOCK:
        data = _all()
        got = data.pop(_okey(old), None)
        if got is None:
            return 0
        if new is not None:
            data.setdefault(_okey(new), got)
        _fold(data)
    return 1


register_owner_store("organise_plan_cache", move_owner)
