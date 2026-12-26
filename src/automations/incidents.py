"""Automation failure alerts grouped into incidents."""
from __future__ import annotations

import logging
import os
import re
import threading
from datetime import datetime, timedelta, timezone

from src.constants import AUTOMATION_ALERT_REPEAT_HOURS, AUTOMATION_INCIDENTS_FILE
from core.json_store import JsonStore

logger = logging.getLogger(__name__)
_LOCK = threading.Lock()

_URL = re.compile(r"\b[a-z][a-z0-9+.-]*://\S+", re.IGNORECASE)
_UUID = re.compile(r"\b[0-9a-f]{8}-[0-9a-f]{4}-[0-9a-f]{4}-[0-9a-f]{4}-[0-9a-f]{12}\b", re.IGNORECASE)
_HEX = re.compile(r"\b(?:0x)?[0-9a-f]{6,}\b", re.IGNORECASE)
_QUOTED = re.compile(r"'[^']{0,200}'|\"[^\"]{0,200}\"|`[^`]{0,200}`")
_NUMBER = re.compile(r"\d+(?:\.\d+)?")
_RETRY_NOTE = re.compile(r"\n?(?:retrying in|not retried:).*$", re.IGNORECASE | re.DOTALL)
_SPACE = re.compile(r"\s+")


def normalize_error(text: str | None) -> str:
    """Error core without run-to-run values."""
    value = _RETRY_NOTE.sub("", str(text or ""))
    for pattern, repl in ((_URL, "<url>"), (_UUID, "<id>"), (_QUOTED, "<v>"), (_HEX, "<id>"), (_NUMBER, "#")):
        value = pattern.sub(repl, value)
    value = _SPACE.sub(" ", value).strip().lower()
    return value[:200] or "unknown error"


def _now() -> datetime:
    return datetime.now(timezone.utc)


_STORE = JsonStore(lambda: AUTOMATION_INCIDENTS_FILE, indent=1)


def _load() -> dict:
    return _STORE.read()


def _save(data: dict) -> None:
    try:
        _STORE.write(data)
    except OSError:
        logger.warning("automation incidents not saved", exc_info=True)


def _parse(value) -> datetime | None:
    try:
        when = datetime.fromisoformat(str(value))
    except (TypeError, ValueError):
        return None
    return when if when.tzinfo else when.replace(tzinfo=timezone.utc)


def record_failure(automation_id: str | None, error_text: str | None, *, now: datetime | None = None,
                   repeat_hours: float | None = None, per_streak: bool = False) -> dict:
    """Register failed run; {"alert", "count", "since", "repeat"}.

    ``per_streak``: any open incident holds the alert (new error text, time) until a success closes it.
    """
    if not automation_id:
        return {"alert": True, "count": 1, "since": None, "repeat": False}
    now = now or _now()
    hours = AUTOMATION_ALERT_REPEAT_HOURS if repeat_hours is None else repeat_hours
    key = normalize_error(error_text)
    with _LOCK:
        data = _load()
        inc = data.get(automation_id) if isinstance(data.get(automation_id), dict) else None
        if inc is None or (inc.get("key") != key and not per_streak):
            inc = {"key": key, "opened_at": now.isoformat(), "last_alert_at": now.isoformat(), "count": 1}
            data[automation_id] = inc
            _save(data)
            return {"alert": True, "count": 1, "since": inc["opened_at"], "repeat": False}
        inc["count"] = int(inc.get("count") or 0) + 1
        last = _parse(inc.get("last_alert_at"))
        alert = not per_streak and (last is None or now - last >= timedelta(hours=hours))
        if alert:
            inc["last_alert_at"] = now.isoformat()
        _save(data)
        return {"alert": alert, "count": inc["count"], "since": inc.get("opened_at"), "repeat": alert}


def record_success(automation_id: str | None) -> dict | None:
    """Close open incident; return it (with "count") or None."""
    if not automation_id:
        return None
    with _LOCK:
        if not os.path.exists(AUTOMATION_INCIDENTS_FILE):
            return None
        data = _load()
        inc = data.pop(automation_id, None)
        if inc is None:
            return None
        _save(data)
    return inc if isinstance(inc, dict) else None


def forget(automation_id: str | None) -> None:
    """Drop deleted automation's incident."""
    if automation_id:
        record_success(automation_id)


def prune(existing_ids) -> int:
    keep = {str(i) for i in (existing_ids or ())}
    with _LOCK:
        if not os.path.exists(AUTOMATION_INCIDENTS_FILE):
            return 0
        data = _load()
        stale = [k for k in data if k not in keep]
        if not stale:
            return 0
        for k in stale:
            data.pop(k, None)
        _save(data)
    return len(stale)


def open_incidents() -> dict:
    """Copy of open incidents."""
    with _LOCK:
        if not os.path.exists(AUTOMATION_INCIDENTS_FILE):
            return {}
        data = _load()
    return {k: dict(v) for k, v in data.items() if isinstance(v, dict)}


# ── alert gate and one resolve ────────────────────────────────────────────


def alert_kind(automation) -> str:
    """``agent`` / ``action`` / ``watch`` / ``infra``: picks the alert-after default."""
    kind = getattr(automation, "automation_type", None) or "llm"
    if kind == "action":
        from src.constants import AUTOMATION_INFRA_ACTIONS
        return "infra" if (getattr(automation, "action", None) or "") in AUTOMATION_INFRA_ACTIONS else "action"
    if getattr(automation, "monitor_json", None) or getattr(automation, "research_watch", None):
        return "watch"
    return "agent"


def _runs_often(automation) -> bool:
    """Runs at least every AUTOMATION_ALERT_FREQUENT_MINUTES (event / webhook triggers: unknown, counted)."""
    from src.constants import AUTOMATION_ALERT_FREQUENT_MINUTES
    if (getattr(automation, "trigger_type", None) or "schedule") != "schedule":
        return True
    try:
        from src.automations.scheduler.timing import compute_next_run
        args = (getattr(automation, "schedule", None), getattr(automation, "scheduled_time", None),
                getattr(automation, "scheduled_day", None), getattr(automation, "scheduled_date", None))
        cron = getattr(automation, "cron_expression", None)
        first = compute_next_run(*args, after=_now().replace(tzinfo=None), cron_expression=cron)
        second = compute_next_run(*args, after=first, cron_expression=cron) if first else None
    except Exception:
        return False
    return bool(first and second and second - first <= timedelta(minutes=AUTOMATION_ALERT_FREQUENT_MINUTES))


def alert_after_default(automation) -> int:
    from src.constants import AUTOMATION_ALERT_AFTER_DEFAULTS
    value = int(AUTOMATION_ALERT_AFTER_DEFAULTS.get(alert_kind(automation), 1))
    return value if value <= 1 or _runs_often(automation) else 1


def alert_after(automation) -> int:
    """Failed runs in a row before the first alert (own value, else the kind's default)."""
    from src.constants import AUTOMATION_ALERT_AFTER_MAX
    own = getattr(automation, "alert_after_failures", None)
    try:
        value = int(own) if own is not None else alert_after_default(automation)
    except (TypeError, ValueError):
        value = alert_after_default(automation)
    return max(1, min(AUTOMATION_ALERT_AFTER_MAX, value))


def _naive(dt):
    if dt is not None and getattr(dt, "tzinfo", None) is not None:
        return dt.astimezone(timezone.utc).replace(tzinfo=None)
    return dt


def muted(automation, now: datetime | None = None) -> bool:
    """Alerts muted: until the next good run, or until a time."""
    if getattr(automation, "mute_until_success", None):
        return True
    until = _naive(getattr(automation, "mute_until", None))
    now = _naive(now) or _now().replace(tzinfo=None)
    return bool(until and until > now)


def mute_state(automation, now: datetime | None = None) -> dict | None:
    """``{"mode": "success"}`` / ``{"mode": "until", "until": iso}`` while muted, else None."""
    if not muted(automation, now):
        return None
    if getattr(automation, "mute_until_success", None):
        return {"mode": "success"}
    return {"mode": "until", "until": _naive(automation.mute_until).isoformat() + "Z"}


def resolve(automation_id: str | None, owner: str | None, *, reason: str = "dismissed") -> dict:
    """One resolve for a failure: the automation's unread alert entries read, its incident closed, its
    failed runs out of Activity New. ``dismissed`` also marks the newest finished run dismissed and
    restarts the streak (and the unreached grace). ``recovered``: a good run (the run path reset the
    streak). Own session: callers commit first. Returns ``{"incident", "feed_ids", "runs", "run_id", "streak"}``
    (``streak``: the one it cleared, for an Undo)."""
    out = {"incident": None, "feed_ids": [], "runs": [], "run_id": None, "streak": 0}
    if not automation_id:
        return out
    out["incident"] = record_success(automation_id)
    try:
        from src.notify import feed
        out["feed_ids"] = feed.read_alerts_of(owner, automation_id)
    except Exception:
        logger.debug("alert entries not marked read", exc_info=True)
    try:
        from datetime import timedelta as _td
        from core.database import Automation, AutomationRun, SessionLocal, utcnow_naive
        from src.automations.results import BAD_STATUSES, mark_seen
        from src.constants import AUTOMATION_RESULTS_WINDOW_DAYS
        with SessionLocal() as db:
            since = utcnow_naive() - _td(days=AUTOMATION_RESULTS_WINDOW_DAYS)
            bad = [r[0] for r in db.query(AutomationRun.id).filter(
                AutomationRun.automation_id == automation_id, AutomationRun.finished_at.isnot(None),
                AutomationRun.finished_at >= since,
                AutomationRun.status.in_(BAD_STATUSES) | AutomationRun.delivery_status.like("failed%")).all()]
            if reason == "dismissed":
                last = (db.query(AutomationRun).filter(AutomationRun.automation_id == automation_id,
                                                       AutomationRun.status.notin_(("queued", "running")))
                        .order_by(AutomationRun.started_at.desc()).first())
                if last is not None:
                    out["run_id"] = last.id
                    if last.dismissed_at is None:
                        out["runs"].append(last.id)
                    last.dismissed_at = utcnow_naive()
                auto = db.query(Automation).filter(Automation.id == automation_id).first()
                if auto is not None:
                    out["streak"] = int(auto.consecutive_failures or 0)
                    auto.consecutive_failures = 0
                    auto.unreachable_since = None
            db.commit()
        if bad or out["run_id"]:
            mark_seen(owner or "", bad + ([out["run_id"]] if out["run_id"] else []))
    except Exception:
        logger.warning("automation failure not resolved", exc_info=True)
    return out
