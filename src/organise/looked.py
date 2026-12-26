"""What a Tidy looked at and when, per owner: an unchanged item rests ``organise_review_days`` before the next
look, so a run spends its time on what is new or was not reached."""
from __future__ import annotations

import hashlib
import logging
import time
from typing import Iterable, Optional, Set

from core.json_store import OwnerKeyedStore, register_owner_store
from src import constants as C

logger = logging.getLogger(__name__)

# lost = looked at again
_STORE = OwnerKeyedStore(lambda: C.ORGANISE_LOOKED_FILE, on_corrupt="default")
register_owner_store("organise_looked", _STORE)


def sig(texts: Iterable[str]) -> str:
    return hashlib.sha1("\0".join(sorted(texts)).encode("utf-8", errors="replace")).hexdigest()[:20]


def _live(owner, kind: str, now: float) -> dict:
    from src.organise.config import review_days
    days = review_days()
    got = _STORE.get(owner)
    marks = got.get(kind) if isinstance(got, dict) else None
    return {k: at for k, at in (marks or {}).items() if not days or at > now - days * 86400}


def fresh(owner, kind: str, now: Optional[float] = None) -> Set[str]:
    """Keys of ``kind`` still resting."""
    return set(_live(owner, kind, time.time() if now is None else now))


def note(owner, kind: str, keys: Iterable[str], now: Optional[float] = None) -> None:
    now = time.time() if now is None else now
    got = _STORE.get(owner)
    try:
        _STORE.put(owner, {**(got if isinstance(got, dict) else {}),
                           kind: {**_live(owner, kind, now), **{k: now for k in keys}}})
    except OSError:
        logger.warning("organise: looked-at marks not saved", exc_info=True)
