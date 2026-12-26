"""one-shot re-check of chat marks under one-hop rules. Never raises."""
from __future__ import annotations

import json
import logging
import os
from typing import Any, List

logger = logging.getLogger(__name__)


def keep_label(label: Any) -> bool:
    """Stored chat-mark label still marks chat."""
    from src.trust.source_trust import label_secondhand, source_for_label
    if label_secondhand(label):
        return False
    return source_for_label(label) != "own"


def recheck_marks() -> int:
    from core.database import SessionLocal, Session as DBSession
    changed = 0
    with SessionLocal() as db:
        rows = db.query(DBSession).filter(DBSession.outside_content.isnot(None)).all()
        for row in rows:
            raw = row.outside_content
            try:
                data = json.loads(raw) if isinstance(raw, str) else raw
            except (TypeError, ValueError):
                continue
            if not isinstance(data, dict):
                continue
            sources: List[str] = [str(s) for s in (data.get("sources") or []) if str(s or "").strip()]
            if not sources:
                continue  # no labels: fail closed
            left = [s for s in sources if keep_label(s)]
            if left == sources:
                continue
            row.outside_content = json.dumps({**data, "sources": left}) if left else None
            changed += 1
        if changed:
            db.commit()
    return changed


def run_once() -> int:
    from src.constants import TRUST_ONEHOP_DONE_FILE
    try:
        if os.path.exists(TRUST_ONEHOP_DONE_FILE):
            return 0
        n = recheck_marks()
        try:
            with open(TRUST_ONEHOP_DONE_FILE, "w", encoding="utf-8") as fh:
                fh.write("1\n")
        except OSError:
            logger.warning("one-hop trust re-check: marker not written", exc_info=True)
        if n:
            logger.info("One-hop trust re-check: %d chat mark(s) narrowed or cleared", n)
        return n
    except Exception:
        logger.warning("one-hop trust re-check failed", exc_info=True)
        return 0
