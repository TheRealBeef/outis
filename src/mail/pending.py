"""Agent emails awaiting user OK. Approve only via user's own request."""
from __future__ import annotations

import logging
import sqlite3
from datetime import datetime, timedelta, timezone
from typing import Any, Dict, List, Optional

logger = logging.getLogger(__name__)

KINDS = {"agent_send": "send", "agent_reply": "reply", "agent_unsubscribe": "unsubscribe"}

_COLUMNS = ("id, to_addr, cc, bcc, subject, body, in_reply_to, references_hdr, created_at, "
            "account_id, outis_kind")


def _db_path(db_path=None) -> str:
    if db_path:
        return str(db_path)
    from src import constants
    return str(constants.SCHEDULED_EMAILS_DB)


def _utcnow() -> datetime:
    return datetime.now(timezone.utc).replace(tzinfo=None)


def cutoff_iso(now: Optional[datetime] = None) -> str:
    """Cutoff, naive UTC ISO like ``created_at``."""
    from src.constants import AGENT_EMAIL_DRAFT_EXPIRE_DAYS
    return ((now or _utcnow()) - timedelta(days=AGENT_EMAIL_DRAFT_EXPIRE_DAYS)).isoformat()


def expires_at(created_at: str) -> str:
    from src.constants import AGENT_EMAIL_DRAFT_EXPIRE_DAYS
    try:
        return (datetime.fromisoformat(str(created_at)) + timedelta(days=AGENT_EMAIL_DRAFT_EXPIRE_DAYS)).isoformat()
    except ValueError:
        return ""


def kind_of(outis_kind: Any, in_reply_to: Any = None) -> str:
    kind = KINDS.get(str(outis_kind or ""))
    if kind:
        return kind
    return "reply" if in_reply_to else "send"


def _connect(db_path=None):
    path = _db_path(db_path)
    conn = sqlite3.connect(path)
    conn.row_factory = sqlite3.Row
    return conn


def _table_ok(conn) -> bool:
    ok = conn.execute("SELECT 1 FROM sqlite_master WHERE type='table' AND name='scheduled_emails'").fetchone() is not None
    if ok:
        try:
            from src.mail.route_helpers import ensure_outis_kind_column
            if ensure_outis_kind_column(conn):
                conn.commit()
        except Exception:
            logger.debug("scheduled_emails kind column check failed", exc_info=True)
    return ok


def expire_stale(conn, now: Optional[datetime] = None) -> int:
    """Expire old agent drafts, all owners."""
    cur = conn.execute("UPDATE scheduled_emails SET status = 'expired' "
                       "WHERE status = 'agent_draft' AND created_at < ?", (cutoff_iso(now),))
    conn.commit()
    return cur.rowcount or 0


def _row(r: sqlite3.Row) -> Dict[str, Any]:
    return {
        "id": r["id"], "to_addr": r["to_addr"] or "", "cc": r["cc"] or "", "bcc": r["bcc"] or "",
        "subject": r["subject"] or "", "body": r["body"] or "",
        "in_reply_to": r["in_reply_to"] or "", "references": r["references_hdr"] or "",
        "created_at": r["created_at"] or "", "expires_at": expires_at(r["created_at"] or ""),
        "account_id": r["account_id"] or "", "kind": kind_of(r["outis_kind"], r["in_reply_to"]),
    }


def waiting(owner: Any, *, db_path=None, expire: bool = True,
            now: Optional[datetime] = None) -> List[Dict[str, Any]]:
    """Owner's unexpired staged emails, newest first."""
    try:
        conn = _connect(db_path)
    except sqlite3.Error:
        return []
    try:
        if not _table_ok(conn):
            return []
        if expire:
            expire_stale(conn, now)
        rows = conn.execute(
            f"SELECT {_COLUMNS} FROM scheduled_emails "
            "WHERE status = 'agent_draft' AND owner = ? AND created_at >= ? ORDER BY created_at DESC",
            (str(owner or ""), cutoff_iso(now)),
        ).fetchall()
        return [_row(r) for r in rows]
    finally:
        conn.close()


def get(sid: str, owner: Any, *, db_path=None) -> Optional[Dict[str, Any]]:
    """One owner row (any status) or None; ``status`` "expired" past cutoff."""
    try:
        conn = _connect(db_path)
    except sqlite3.Error:
        return None
    try:
        if not _table_ok(conn):
            return None
        r = conn.execute(f"SELECT {_COLUMNS}, status FROM scheduled_emails WHERE id = ? AND owner = ?",
                         (str(sid or ""), str(owner or ""))).fetchone()
        if r is None:
            return None
        out = _row(r)
        status = r["status"] or ""
        if status == "agent_draft" and (r["created_at"] or "") < cutoff_iso():
            status = "expired"
        out["status"] = status
        return out
    finally:
        conn.close()


def for_account(account_id: str, *, db_path=None) -> Dict[str, int]:
    """Unsent rows of one account: {scheduled: pending sends, drafts: agent drafts awaiting OK}."""
    out = {"scheduled": 0, "drafts": 0}
    if not account_id:
        return out
    try:
        conn = _connect(db_path)
    except sqlite3.Error:
        return out
    try:
        if not _table_ok(conn):
            return out
        for status, n in conn.execute(
            "SELECT status, COUNT(*) FROM scheduled_emails WHERE account_id = ? "
            "AND status IN ('pending', 'agent_draft') GROUP BY status", (str(account_id),),
        ).fetchall():
            out["scheduled" if status == "pending" else "drafts"] = int(n or 0)
        return out
    finally:
        conn.close()


def fail_for_account(account_id: str, reason: str, *, db_path=None) -> Dict[str, int]:
    """Mark one account's unsent rows failed with `reason` (drops them from Needs you); counts."""
    out = {"scheduled": 0, "drafts": 0}
    if not account_id:
        return out
    conn = _connect(db_path)
    try:
        if not _table_ok(conn):
            return out
        for status, key in (("pending", "scheduled"), ("agent_draft", "drafts")):
            cur = conn.execute("UPDATE scheduled_emails SET status = 'failed', error = ? "
                               "WHERE account_id = ? AND status = ?", (reason, str(account_id), status))
            out[key] = cur.rowcount or 0
        conn.commit()
        return out
    finally:
        conn.close()
