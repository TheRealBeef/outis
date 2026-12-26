"""Fuzzy Timeline dates. ``when`` = ``YYYY | YYYY-Qn | YYYY-MM | YYYY-MM-DD``; labels in EU order."""
from __future__ import annotations

import calendar
import re
from datetime import date, datetime
from typing import Any, Dict, Optional, Tuple

_WHEN = re.compile(r"^(\d{4})(?:-[Qq]([1-4])|-(0[1-9]|1[0-2])(?:-(0[1-9]|[12]\d|3[01]))?)?$")
_APPROX = "~"


def normalise(value: Any) -> Optional[str]:
    """``when`` in canonical form, or None when it isn't one."""
    text = str(value or "").strip()
    m = _WHEN.match(text)
    if not m:
        return None
    year, quarter, month, day = m.groups()
    if int(year) < 1:
        return None
    if quarter:
        return f"{year}-Q{quarter}"
    if day:
        try:
            date(int(year), int(month), int(day))
        except ValueError:
            return None
        return f"{year}-{month}-{day}"
    return f"{year}-{month}" if month else year


def parse(when: Any) -> Tuple[str, str, str]:
    """(first day, last day, precision) of ``when``; ValueError when it isn't one."""
    norm = normalise(when)
    if norm is None:
        raise ValueError(f"not a date: {when!r} (YYYY, YYYY-Qn, YYYY-MM or YYYY-MM-DD)")
    year = int(norm[:4])
    if len(norm) == 4:
        return f"{year:04d}-01-01", f"{year:04d}-12-31", "year"
    if norm[5] == "Q":
        q = int(norm[6])
        first, last = 3 * q - 2, 3 * q
        return (f"{year:04d}-{first:02d}-01",
                f"{year:04d}-{last:02d}-{calendar.monthrange(year, last)[1]:02d}", "quarter")
    month = int(norm[5:7])
    if len(norm) == 7:
        return (f"{year:04d}-{month:02d}-01",
                f"{year:04d}-{month:02d}-{calendar.monthrange(year, month)[1]:02d}", "month")
    return norm, norm, "day"


def span(when: Any, end: Any = None) -> Tuple[str, str, str]:
    """(first day of ``when``, last day of ``end`` or ``when``, precision of ``when``)."""
    start, last, precision = parse(when)
    if end:
        last = parse(end)[1]
    return start, last, precision


def clean_fuzzy(value: Any) -> str:
    """Memory ``from:`` / ``until:`` value: optional ``~`` + ``when``; "" when not one."""
    text = str(value or "").strip()
    approx = text.startswith(_APPROX)
    norm = normalise(text[1:] if approx else text)
    return f"{_APPROX if approx else ''}{norm}" if norm else ""


def split_fuzzy(value: Any) -> Tuple[Optional[str], bool]:
    """(when, approx) of a ``clean_fuzzy`` value."""
    text = clean_fuzzy(value)
    if not text:
        return None, False
    return (text[1:], True) if text.startswith(_APPROX) else (text, False)


def from_date(value: Any) -> Optional[str]:
    """``YYYY-MM-DD`` of a date / datetime / ISO string (date part as written), or None."""
    if isinstance(value, datetime):
        return value.date().isoformat()
    if isinstance(value, date):
        return value.isoformat()
    text = str(value or "").strip()[:10]
    return normalise(text) if len(text) == 10 else None


def _month(m: int) -> str:
    from src.constants import DISPLAY_MONTHS
    return DISPLAY_MONTHS[m - 1][:3]


def when_label(when: Any) -> str:
    """"" when not a date."""
    norm = normalise(when)
    if norm is None:
        return ""
    if len(norm) == 4:
        return norm
    if norm[5] == "Q":
        return f"{norm[:4]} {norm[5:]}"
    if len(norm) == 7:
        return f"{_month(int(norm[5:7]))} {norm[:4]}"
    return f"{int(norm[8:10])} {_month(int(norm[5:7]))} {norm[:4]}"


def label(entry: Dict[str, Any]) -> str:
    text = when_label(entry.get("when"))
    if not text:
        return ""
    end = when_label(entry.get("end")) if entry.get("end") else ""
    if entry.get("approx"):
        text = _APPROX + text
    if end and end != when_label(entry.get("when")):
        text = f"{text} – {_APPROX if entry.get('approx') else ''}{end}"
    rel = str(entry.get("rel") or "at")
    return text if rel == "at" else f"{rel} {text}"
