"""expected-but-missing trigger (``event_missing``).

An automation watches one event kind (``trigger_expect.watch``) through its ``event_filter``. Every matching
event the bus sees stamps ``expect_state.seen``; the Tasks reminder tick (src/tasks/events.py ``collect``, the
same 30 s scan as calendar / dated triggers) fires ``event_missing`` once per missed period:

- ``every`` day / week / month: period = that day / week (Monday) / month up to its deadline (``at``, weekday or
  month day, in the automation zone; day 31 = the month's last day). Met when a match arrived inside the period.
  A period that began before the expectation was armed never fires (events before it were not watched).
- ``every`` hours: deadline = last match (else arming) + N h, then every N h while still silent.

Fires are recorded in ``todo_event_seen`` (item = automation id, key = the deadline), so a restart fires nothing
twice; a deadline missed while Outis was down still fires up to AUTOMATION_CALENDAR_CATCHUP_MINUTES late.
A changed expectation or filter re-arms (``cfg`` hash in the state).
"""
from __future__ import annotations

import calendar
import hashlib
import json
import logging
from datetime import date, datetime, time, timedelta, timezone
from typing import Optional

from src.constants import AUTOMATION_CALENDAR_CATCHUP_MINUTES, AUTOMATION_EXPECT_SEEN_FIELDS

logger = logging.getLogger(__name__)

EVENT = "event_missing"


def _utcnow() -> datetime:
    return datetime.now(timezone.utc).replace(tzinfo=None)


def _iso(dt: Optional[datetime]) -> str:
    from core.database import utc_iso
    return utc_iso(dt, z=True, timespec="seconds") if dt else ""


def _parse(text) -> Optional[datetime]:
    if not text:
        return None
    try:
        dt = datetime.fromisoformat(str(text).replace("Z", "+00:00"))
    except ValueError:
        return None
    return dt.astimezone(timezone.utc).replace(tzinfo=None) if dt.tzinfo else dt


def _json(text) -> dict:
    try:
        v = json.loads(text) if text else {}
    except (TypeError, ValueError):
        return {}
    return v if isinstance(v, dict) else {}


def _cfg(row) -> str:
    raw = f"{row.trigger_expect or ''}|{row.event_filter or ''}"
    return hashlib.sha1(raw.encode("utf-8")).hexdigest()[:12]


def state(row, now: datetime) -> tuple[dict, bool]:
    """(state, changed): a new or changed expectation is armed now."""
    st = _json(getattr(row, "expect_state", None))
    if st.get("cfg") != _cfg(row) or not st.get("armed"):
        return {"cfg": _cfg(row), "armed": _iso(now)}, True
    return st, False


def _brief(data) -> dict:
    """A few scalar payload fields of the last match (shown in the next alert)."""
    out = {}
    for k, v in (data or {}).items() if isinstance(data, dict) else ():
        if isinstance(v, (str, int, float)) and not isinstance(v, bool) and str(v).strip():
            out[str(k)[:40]] = str(v)[:160]
        if len(out) >= AUTOMATION_EXPECT_SEEN_FIELDS:
            break
    return out


def _rows(db, owner=None, *, any_owner: bool = False):
    from core.database import Automation
    q = db.query(Automation).filter(Automation.trigger_type == "event", Automation.trigger_event == EVENT,
                                    Automation.status == "active")
    if not any_owner:
        q = q.filter(Automation.owner == owner) if owner else q.filter(Automation.owner.is_(None))
    return q.all()


def observe(event_name: str, owner: Optional[str], data, now: Optional[datetime] = None) -> int:
    """Stamp ``seen`` on owner's expectations this event meets. Returns how many. Never raises."""
    if event_name == EVENT:
        return 0
    from core.database import SessionLocal
    from src.automations.triggers import matches, watched_event
    now = now or _utcnow()
    n = 0
    try:
        with SessionLocal() as db:
            for row in _rows(db, owner):
                if watched_event(row.trigger_expect) != event_name or not matches(row.event_filter, data):
                    continue
                st, _ = state(row, now)
                st.update(seen=_iso(now), seen_data=_brief(data))
                row.expect_state = json.dumps(st, ensure_ascii=False)
                n += 1
            if n:
                db.commit()
    except Exception:
        logger.debug("expectation observe failed for %s", event_name, exc_info=True)
    return n


def _zone(owner):
    from zoneinfo import ZoneInfo
    try:
        from src.automations.scheduler import automation_timezone_for
        name = automation_timezone_for(owner)
        return ZoneInfo(name) if name else timezone.utc
    except Exception:
        return timezone.utc


def _utc(local: datetime) -> datetime:
    return local.astimezone(timezone.utc).replace(tzinfo=None)


def last_deadline(expect: dict, now: datetime, tz) -> Optional[tuple[datetime, datetime]]:
    """(deadline, period start), naive UTC, of the latest calendar period whose deadline is <= ``now``."""
    every = expect.get("every")
    hh, mm = (int(x) for x in str(expect.get("at") or "09:00").split(":"))
    at = time(hh, mm)
    today = now.replace(tzinfo=timezone.utc).astimezone(tz).date()

    def period(k: int) -> tuple[datetime, datetime]:
        if every == "day":
            d = today - timedelta(days=k)
            start = d
        elif every == "week":
            start = today - timedelta(days=today.weekday()) - timedelta(weeks=k)
            d = start + timedelta(days=int(expect.get("day") or 0))
        else:
            y, m = today.year, today.month - k
            while m < 1:
                y, m = y - 1, m + 12
            start = date(y, m, 1)
            d = date(y, m, min(int(expect.get("day") or 1), calendar.monthrange(y, m)[1]))
        return (_utc(datetime.combine(d, at, tz)), _utc(datetime.combine(start, time.min, tz)))
    if every not in ("day", "week", "month"):
        return None
    for k in range(3):
        deadline, start = period(k)
        if deadline <= now:
            return deadline, start
    return None


def due(expect: dict, st: dict, now: datetime, tz) -> Optional[tuple[datetime, datetime]]:
    """(deadline, period start) when a missed period's deadline passed within the catch-up window, else None."""
    catchup = timedelta(minutes=AUTOMATION_CALENDAR_CATCHUP_MINUTES)
    armed, seen = _parse(st.get("armed")), _parse(st.get("seen"))
    if armed is None:
        return None
    if expect.get("every") == "hours":
        span = timedelta(hours=int(expect.get("hours") or 0))
        if span <= timedelta(0):
            return None
        base = max(t for t in (armed, seen) if t is not None)
        if now < base + span:
            return None
        k = int((now - base) / span)
        deadline = base + k * span
        return (deadline, deadline - span) if now - deadline <= catchup else None
    found = last_deadline(expect, now, tz)
    if found is None:
        return None
    deadline, start = found
    if now - deadline > catchup or armed > start or (seen is not None and seen >= start):
        return None
    return deadline, start


def collect(db, now: Optional[datetime] = None) -> list:
    """[(owner, data)] for expectations missed now; records each fire and arms new ones. Commits."""
    from core.database import TodoEventSeen
    from src.automations.triggers import describe_expect, describe_filter
    now = now or _utcnow()
    out = []
    for row in _rows(db, any_owner=True):
        expect = _json(row.trigger_expect)
        if not expect.get("watch"):
            continue
        st, changed = state(row, now)
        if changed:
            row.expect_state = json.dumps(st, ensure_ascii=False)
            continue
        hit = due(expect, st, now, _zone(row.owner))
        if hit is None:
            continue
        deadline, start = hit
        owner_key = row.owner or ""
        key = (owner_key, row.id, EVENT, _iso(deadline))
        if db.get(TodoEventSeen, key) is not None:
            continue
        db.add(TodoEventSeen(owner=owner_key, item_id=row.id, event=EVENT, key=_iso(deadline), seen_at=now))
        data = {"automation_id": row.id, "watched": expect["watch"], "expected": describe_expect(expect),
                "period_start": _iso(start), "deadline": _iso(deadline), "last_seen": st.get("seen") or "never"}
        only = describe_filter(row.event_filter, EVENT, expect)
        if only:
            data["filter"] = only
        if st.get("seen_data"):
            data["last_seen_event"] = st["seen_data"]
        out.append((row.owner, data))
    db.commit()
    return out


def last_seen(row) -> Optional[str]:
    """ISO time the expectation was last met (detail pages), else None."""
    st = _json(getattr(row, "expect_state", None))
    return st.get("seen") if st.get("cfg") == _cfg(row) else None
