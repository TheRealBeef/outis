"""Email routes: new-mail notification and email_received events."""

from core.off_loop import spawn
import asyncio
import sqlite3 as _sql3
import logging
from datetime import datetime
from ..route_helpers import SCHEDULED_DB

logger = logging.getLogger(__package__)


def _new_email_payload(account_id: str | None, folder: str, emails: list[dict]) -> tuple[str, str, str] | None:
    """new-mail push (title, body, link) or None."""
    from urllib.parse import quote
    from src.constants import NEW_EMAIL_NOTIFY_NAMED
    fresh = [e for e in emails if isinstance(e, dict) and not e.get("is_read") and not e.get("is_spam_verdict")]
    if not fresh:
        return None

    def sender(e):
        return str(e.get("from_name") or e.get("from_address") or e.get("from") or "Unknown sender").strip()[:120]

    def subject(e):
        return str(e.get("subject") or "(no subject)").strip()[:300]

    prefix = f"{account_id}::" if account_id else ""
    if len(fresh) == 1:
        e = fresh[0]
        uid = str(e.get("uid") or "")
        link = f"#email={quote(prefix + folder, safe=':')}:{uid}" if uid.isdigit() else "#open=email"
        return sender(e), subject(e), link
    lines = [f"{sender(e)}: {subject(e)}" for e in fresh[:NEW_EMAIL_NOTIFY_NAMED]]
    if len(fresh) > NEW_EMAIL_NOTIFY_NAMED:
        lines.append(f"…and {len(fresh) - NEW_EMAIL_NOTIFY_NAMED} more")
    return f"{len(fresh)} new emails", "\n".join(lines), "#open=email"


def _notify_new_email(owner: str, account_id: str | None, folder: str, emails: list[dict]) -> None:
    """"new_email" push for newly listed inbox mail. Never raises."""
    try:
        payload = _new_email_payload(account_id, folder, emails)
        if payload is None:
            return
        from src.mail.pollers import away_notifications_paused
        from src.settings.store import load_settings
        if away_notifications_paused(load_settings(), account_id):
            return
        from src.notify import notifications
        from src.constants import NEW_EMAIL_NOTIFY_CHANNELS, NOTIFY_CHANNELS
        title, body, link = payload
        notifications.spawn(
            "new_email", title, body, owner=owner or "", tags="email", ref=f"new-email:{account_id or ''}",
            exclude=tuple(c for c in NOTIFY_CHANNELS if c not in NEW_EMAIL_NOTIFY_CHANNELS), open=link,
        )
    except Exception:
        logger.debug("new-mail notification skipped", exc_info=True)


def _record_email_received_events(owner: str, account_id: str | None, folder: str, emails: list[dict]):
    """Baseline inbox, fire `email_received` for new arrivals."""
    if not account_id or (folder or "INBOX").upper() != "INBOX" or not emails:
        return
    try:
        from src.automations.event_bus import fire_event
        account_key = (account_id or "default").strip() or "default"
        now = datetime.utcnow().isoformat() + "Z"
        keys = []
        for e in emails:
            key = (e.get("message_id") or e.get("uid") or "").strip()
            if key and key not in keys:
                keys.append(key)
        if not keys:
            return

        conn = _sql3.connect(SCHEDULED_DB)
        try:
            conn.execute(
                "CREATE TABLE IF NOT EXISTS email_event_seen ("
                "owner TEXT NOT NULL, account_key TEXT NOT NULL, folder TEXT NOT NULL, "
                "message_key TEXT NOT NULL, first_seen_at TEXT NOT NULL, "
                "PRIMARY KEY (owner, account_key, folder, message_key))"
            )
            count = conn.execute(
                "SELECT COUNT(*) FROM email_event_seen WHERE owner=? AND account_key=? AND folder=?",
                (owner, account_key, folder),
            ).fetchone()[0]
            existing = set()
            if count:
                placeholders = ",".join("?" * len(keys))
                rows = conn.execute(
                    f"SELECT message_key FROM email_event_seen "
                    f"WHERE owner=? AND account_key=? AND folder=? AND message_key IN ({placeholders})",
                    (owner, account_key, folder, *keys),
                ).fetchall()
                existing = {r[0] for r in rows}
            new_keys = [k for k in keys if k not in existing]
            conn.executemany(
                "INSERT OR IGNORE INTO email_event_seen "
                "(owner, account_key, folder, message_key, first_seen_at) VALUES (?, ?, ?, ?, ?)",
                [(owner, account_key, folder, k, now) for k in keys],
            )
            conn.commit()
        finally:
            conn.close()

        if count and new_keys:
            # Event carries who/what (untrusted data)
            by_key = {}
            for e in emails:
                k = (e.get("message_id") or e.get("uid") or "").strip()
                if k and k not in by_key:
                    by_key[k] = e
            for key in new_keys[:50]:
                e = by_key.get(key) or {}
                fire_event("email_received", owner, data={
                    "account": account_key, "folder": folder,
                    "uid": str(e.get("uid") or ""),
                    "from": str(e.get("from") or e.get("sender") or e.get("from_addr")
                                or e.get("from_name") or e.get("from_address") or "")[:200],
                    "subject": str(e.get("subject") or "")[:300],
                    "date": str(e.get("date") or ""),
                })
            logger.info("Fired email_received for %d new message(s)", min(len(new_keys), 50))
            _notify_new_email(owner, account_id, folder, [by_key[k] for k in new_keys if k in by_key])
            try:
                loop = asyncio.get_running_loop()

                async def _run_away_reply_check():
                    try:
                        from ..pollers import _auto_summarize_pass
                        result = await _auto_summarize_pass(
                            days_back=1,
                            account_id=account_id,
                            max_process=min(max(len(new_keys), 1), 5),
                            away_only=True,
                        )
                        logger.info("Auto away-reply pass after email_received account=%s: %s", account_id, result)
                    except Exception:
                        logger.warning("Auto away-reply pass after email_received failed", exc_info=True)

                spawn(_run_away_reply_check(), loop=loop, name="mail-away-reply")
            except RuntimeError:
                logger.debug("No running event loop for immediate away-reply check")
    except Exception:
        logger.debug("email_received event detection skipped", exc_info=True)
