"""Is any mail account set up?"""
from __future__ import annotations

import logging
import os
import threading
from typing import Dict

logger = logging.getLogger(__name__)

_STATE: Dict[str, bool] = {}
_LOCK = threading.Lock()


def fixture_enabled() -> bool:
    return os.environ.get("OUTIS_EMAIL_FIXTURE") == "1"


def _account_rows_exist(owner: str) -> bool:
    from sqlalchemy import and_, or_
    from core.database import EmailAccount, SessionLocal
    with SessionLocal() as db:
        q = db.query(EmailAccount.id).filter(EmailAccount.enabled == True)  # noqa: E712
        if owner:
            unowned = or_(EmailAccount.owner == None, EmailAccount.owner == "")  # noqa: E711
            same_mailbox = or_(EmailAccount.imap_user == owner, EmailAccount.from_address == owner)
            q = q.filter(or_(EmailAccount.owner == owner, and_(unowned, same_mailbox)))
        return q.first() is not None


def email_configured(owner: str = "") -> bool:
    """Owner has usable mail account (see module doc)."""
    if fixture_enabled():
        return True
    try:
        if _account_rows_exist(str(owner or "")):
            return True
    except Exception:
        logger.debug("email account lookup failed", exc_info=True)
    return False


def note_state(key: str, ok: bool, message: str) -> None:
    """Warn once when ``key`` turns not-configured."""
    with _LOCK:
        before = _STATE.get(key)
        _STATE[key] = bool(ok)
    if not ok and before is not False:
        logger.warning(message)
    elif ok and before is False:
        logger.info("%s: configured now", key)


def reset_states() -> None:
    """Forget logged states (tests)."""
    with _LOCK:
        _STATE.clear()
