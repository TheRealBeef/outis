"""Dated entity facts -> ``entity_date`` trigger anchors (scan: src/tasks/events.py).

A fact may carry a structured date (fact dict ``date`` YYYY-MM-DD, ``date_kind`` from ENTITY_FACT_DATE_KINDS,
``repeat`` "yearly"; on the page in the fact line's meta comment, never read from the fact text). The entity's
``birthday`` field counts as a yearly fact "Birthday". A date fires from AUTOMATION_DATE_ANCHOR_HOUR in the
automation zone; yearly ones recur on their month and day (29 Feb -> 28 Feb in other years).
"""
from __future__ import annotations

import re
from datetime import date, datetime, time, timedelta, timezone
from typing import Any, Iterable, Optional

from src.constants import AUTOMATION_DATE_ANCHOR_HOUR, ENTITY_FACT_DATE_KINDS, ENTITY_FACT_REPEATS

_DAY = re.compile(r"^(\d{4})-(\d{2})-(\d{2})$")
_MONTH_DAY = re.compile(r"^-{0,2}(\d{2})-(\d{2})$")


def clean_date(value: Any) -> Optional[str]:
    """``YYYY-MM-DD`` or None (empty); ValueError on anything else."""
    text = str(value or "").strip()
    if not text:
        return None
    m = _DAY.match(text)
    try:
        if not m:
            raise ValueError
        date(int(m.group(1)), int(m.group(2)), int(m.group(3)))
    except ValueError:
        raise ValueError(f"date must be YYYY-MM-DD (got {text[:40]!r})")
    return text


def clean_meta(date_value: Any = None, date_kind: Any = None, repeat: Any = None) -> dict:
    """Checked ``{date, date_kind, repeat}`` for a fact (keys with no value left out); ValueError."""
    out: dict = {}
    d = clean_date(date_value)
    kind = str(date_kind or "").strip().lower()
    rep = str(repeat or "").strip().lower()
    if kind and kind not in ENTITY_FACT_DATE_KINDS:
        raise ValueError(f"date_kind must be one of {', '.join(ENTITY_FACT_DATE_KINDS)}")
    if rep and rep not in ENTITY_FACT_REPEATS:
        raise ValueError(f"repeat must be one of {', '.join(ENTITY_FACT_REPEATS)} (or empty)")
    if (kind or rep) and not d:
        raise ValueError("date_kind / repeat need a date (YYYY-MM-DD)")
    if d:
        out["date"] = d
        if kind:
            out["date_kind"] = kind
        if rep:
            out["repeat"] = rep
    return out


def _birthday(value: Any) -> Optional[tuple[int, int, int]]:
    text = str(value or "").strip()
    m = _DAY.match(text)
    if m:
        return int(m.group(1)), int(m.group(2)), int(m.group(3))
    m = _MONTH_DAY.match(text)
    return (0, int(m.group(1)), int(m.group(2))) if m else None


def _on(year: int, month: int, day: int) -> Optional[date]:
    try:
        return date(year, month, day)
    except ValueError:
        return date(year, 2, 28) if (month, day) == (2, 29) else None


def dated(entity: dict) -> Iterable[dict]:
    """``{key, fact, date, date_kind, repeat}`` for each dated fact (and a birthday) of an entity dict."""
    from src.entities.facts import fact_id
    for fact in entity.get("facts") or []:
        if not isinstance(fact, dict) or not fact.get("date"):
            continue
        m = _DAY.match(str(fact["date"]).strip())
        if not m:
            continue
        yield {"key": fact_id(fact), "fact": str(fact.get("text") or "")[:500],
               "date": (int(m.group(1)), int(m.group(2)), int(m.group(3))),
               "date_kind": str(fact.get("date_kind") or ""), "repeat": str(fact.get("repeat") or "")}
    bday = _birthday(entity.get("birthday"))
    if bday:
        yield {"key": "birthday", "fact": "Birthday", "date": bday, "date_kind": "birthday", "repeat": "yearly"}


def anchors(db, owner_key: str, now: datetime, reach_minutes: int, tz) -> list:
    """[(item id, anchor naive UTC, payload)] for owner's dated facts whose occurrence lies within reach of now."""
    from core.database import EntityIndex
    from core.jsonutil import loads_or
    from src.entities.store import _visible
    reach = timedelta(minutes=reach_minutes) + timedelta(days=2)
    rows = (_visible(db.query(EntityIndex), EntityIndex, owner_key)
            .filter(EntityIndex.archived_at.is_(None), EntityIndex.data.isnot(None)).all())
    at = time(AUTOMATION_DATE_ANCHOR_HOUR, 0)
    years = range(now.year - 2, now.year + 3)
    out = []
    for row in rows:
        data = loads_or(row.data, {})
        if not isinstance(data, dict):
            continue
        base = {"entity_id": row.id, "entity": str(data.get("name") or row.name or "")[:200],
                "entity_kind": str(data.get("kind") or row.kind or ""),
                "summary": str(data.get("summary") or "")[:500], "page": row.path or ""}
        for d in dated(data):
            y, m, day = d["date"]
            if d["repeat"] == "yearly":
                days = [x for x in (_on(yr, m, day) for yr in years) if x is not None]
            elif y:
                days = [x for x in (_on(y, m, day),) if x is not None]
            else:
                days = []
            for when in days:
                anchor = datetime.combine(when, at, tz).astimezone(timezone.utc).replace(tzinfo=None)
                if abs(anchor - now) > reach:
                    continue
                payload = dict(base, fact=d["fact"], fact_id=d["key"], date_kind=d["date_kind"],
                               repeat=d["repeat"] or "once", date=when.isoformat())
                if d["repeat"] == "yearly" and y:
                    payload["since"] = f"{y:04d}-{m:02d}-{day:02d}"
                    payload["years"] = when.year - y
                out.append((f"{row.id}#{d['key']}", anchor, payload))
    return out
