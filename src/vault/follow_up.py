"""Page follow-up date (frontmatter ``follow_up``) -> ``note_follow_up`` trigger anchors.

Value ``YYYY-MM-DD`` (counts from AUTOMATION_DATE_ANCHOR_HOUR) or ``YYYY-MM-DDTHH:MM`` (wall time), both in the
automation zone. Set from the property card / wiki editor or by the agent (``write_wiki
set_props``); never read from the body. The scan (src/tasks/events.py) reads the page index, so an edit moves
the run and a cleared date or deleted page cancels it; after a run the date is cleared or moved by the run or
the user.
"""
from __future__ import annotations

import json
import re
from datetime import date, datetime, time, timedelta, timezone
from typing import Any, Optional

from src.constants import AUTOMATION_DATE_ANCHOR_HOUR, AUTOMATION_NOTE_PAYLOAD_CHARS, VAULT_FOLLOW_UP_KEY

_VALUE = re.compile(r"^(\d{4})-(\d{2})-(\d{2})(?:[T ](\d{2}):(\d{2})(?::\d{2})?)?$")


def parse(value: Any) -> Optional[tuple[date, Optional[time]]]:
    """(day, wall time or None) of a follow-up value; None when empty / unreadable."""
    if isinstance(value, datetime):
        return value.date(), value.time().replace(second=0, microsecond=0)
    if isinstance(value, date):
        return value, None
    m = _VALUE.match(str(value or "").strip())
    if not m:
        return None
    try:
        day = date(int(m.group(1)), int(m.group(2)), int(m.group(3)))
        at = time(int(m.group(4)), int(m.group(5))) if m.group(4) else None
    except ValueError:
        return None
    return day, at


def clean(value: Any) -> Optional[str]:
    """Stored text (``YYYY-MM-DD`` / ``YYYY-MM-DDTHH:MM``) or None for empty; ValueError otherwise."""
    if value in (None, ""):
        return None
    got = parse(value)
    if got is None:
        raise ValueError(f"{VAULT_FOLLOW_UP_KEY} must be YYYY-MM-DD or YYYY-MM-DDTHH:MM (got {str(value)[:40]!r})")
    day, at = got
    return day.isoformat() + (f"T{at.hour:02d}:{at.minute:02d}" if at else "")


def anchor_of(value: Any, tz) -> Optional[datetime]:
    got = parse(value)
    if got is None:
        return None
    day, at = got
    local = datetime.combine(day, at or time(AUTOMATION_DATE_ANCHOR_HOUR, 0), tz)
    return local.astimezone(timezone.utc).replace(tzinfo=None)


def anchors(db, owner_key: str, now: datetime, reach_minutes: int, tz) -> list:
    """[(item id, anchor naive UTC, payload)] for owner's pages whose follow-up lies within reach of now."""
    from core.database import VaultPage
    from src.vault.store import _owner_filter
    reach = timedelta(minutes=reach_minutes) + timedelta(days=2)
    rows = (_owner_filter(db.query(VaultPage), VaultPage.owner, owner_key)
            .filter(VaultPage.frontmatter.like(f'%"{VAULT_FOLLOW_UP_KEY}"%')).all())
    out = []
    for row in rows:
        try:
            fm = json.loads(row.frontmatter or "{}")
            tags = json.loads(row.tags or "[]")
        except (TypeError, ValueError):
            continue
        value = fm.get(VAULT_FOLLOW_UP_KEY) if isinstance(fm, dict) else None
        anchor = anchor_of(value, tz)
        if anchor is None or abs(anchor - now) > reach:
            continue
        path = str(row.path or "")
        folder = path.rsplit("/", 1)[0] if "/" in path else ""
        out.append((str(row.id), anchor, {
            "id": row.id, "path": path, "title": str(row.title or "")[:300], "folder": folder,
            "tags": [str(t)[:60] for t in tags if isinstance(t, str)][:20] if isinstance(tags, list) else [],
            "follow_up": clean(value) or str(value)[:40]}))
    return out


def with_content(owner_key: str, payload: dict) -> dict:
    """Payload plus the page text (untrusted trigger data) and how to clear / move the date."""
    from src.vault import store
    out = dict(payload)
    try:
        page = store.read_page(owner_key or None, payload["path"])
        body = str(page.get("body") or "")
    except Exception:
        body = ""
    if len(body) > AUTOMATION_NOTE_PAYLOAD_CHARS:
        body = body[:AUTOMATION_NOTE_PAYLOAD_CHARS] + f"\n[... {len(body) - AUTOMATION_NOTE_PAYLOAD_CHARS} more cut]"
    out["content"] = body
    out["after"] = (f"move the date: write_wiki set_props path=\"{payload['path']}\" "
                    f"props={{\"{VAULT_FOLLOW_UP_KEY}\": \"YYYY-MM-DD\"}}; clear it: remove=[\"{VAULT_FOLLOW_UP_KEY}\"]")
    return out
