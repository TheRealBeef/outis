from __future__ import annotations

import logging
import re
import threading
from datetime import datetime, timedelta, timezone
from typing import Optional

from src.constants import (
    AUTOMATION_AUDIT_DEFAULT_DAY, AUTOMATION_AUDIT_DEFAULT_TIME, AUTOMATION_AUDIT_FILE, AUTOMATION_AUDIT_QUIET_RUNS,
    AUTOMATION_AUDIT_WINDOW_DAYS, AUTOMATION_OVERDUE_GRACE_MINUTES,
)
from core.json_store import OwnerKeyedStore, register_owner_store
from src.settings.read import setting, setting_bool, setting_int

logger = logging.getLogger(__name__)
_LOCK = threading.Lock()
_RECURRING = ("daily", "weekly", "monthly", "cron")
_CLOCK = re.compile(r"^([01]?\d|2[0-3]):([0-5]\d)$")
_DAYS = ("Monday", "Tuesday", "Wednesday", "Thursday", "Friday", "Saturday", "Sunday")


def _utcnow() -> datetime:
    return datetime.now(timezone.utc).replace(tzinfo=None)


def _naive(dt):
    if dt is None:
        return None
    if getattr(dt, "tzinfo", None) is not None:
        return dt.astimezone(timezone.utc).replace(tzinfo=None)
    return dt


def _iso(dt) -> Optional[str]:
    return _naive(dt).isoformat() + "Z" if dt else None


def _local(dt, tz_name: Optional[str]) -> str:
    """Naive-UTC datetime as automation-zone text."""
    if dt is None:
        return "never"
    dt = _naive(dt)
    try:
        from zoneinfo import ZoneInfo
        if tz_name:
            local = dt.replace(tzinfo=timezone.utc).astimezone(ZoneInfo(tz_name))
            return f"{local.strftime('%Y-%m-%d %H:%M')} {local.tzname() or tz_name}"
    except Exception:
        pass
    return f"{dt.strftime('%Y-%m-%d %H:%M')} UTC"


# ── Overdue ───────────────────────────────────────────────────────────────


def overdue_info(automation, *, now: Optional[datetime] = None, tz_name: Optional[str] = None,
                 acknowledged_at: Optional[datetime] = None) -> Optional[dict]:
    """{"expected_by", "since"} (naive UTC) when two runs missed, else None."""
    if (getattr(automation, "status", None) or "active") != "active":
        return None
    if (getattr(automation, "trigger_type", None) or "schedule") != "schedule":
        return None
    if getattr(automation, "schedule", None) not in _RECURRING:
        return None
    if setting_bool("automation_pause_all"):
        return None
    marks = [m for m in (_naive(getattr(automation, "last_success_at", None)), _naive(getattr(automation, "created_at", None)),
                         _naive(acknowledged_at))
             if m is not None]
    if not marks:
        return None
    from src.data.maintenance import last_window_end
    window_end = last_window_end()
    if window_end:
        marks.append(datetime.fromtimestamp(window_end, timezone.utc).replace(tzinfo=None))
    since = max(marks)
    now = _naive(now) or _utcnow()
    from src.automations.scheduler import compute_next_run
    try:
        args = (automation.schedule, getattr(automation, "scheduled_time", None), getattr(automation, "scheduled_day", None),
                getattr(automation, "scheduled_date", None))
        first = compute_next_run(*args, after=since, cron_expression=getattr(automation, "cron_expression", None),
                                 tz_name=tz_name)
        second = compute_next_run(*args, after=first, cron_expression=getattr(automation, "cron_expression", None),
                                  tz_name=tz_name) if first else None
    except Exception:
        logger.debug("overdue check failed for %s", getattr(automation, "id", "?"), exc_info=True)
        return None
    if second is None or second <= first:
        return None
    if now <= second + timedelta(minutes=AUTOMATION_OVERDUE_GRACE_MINUTES):
        return None
    return {"expected_by": second, "since": since}


def acknowledgements(db, automation_ids) -> dict:
    """{automation id: newest dismissed_at}."""
    from sqlalchemy import func
    from core.database import AutomationRun
    ids = [i for i in automation_ids or () if i]
    out: dict = {}
    from core.database import in_chunks
    for part in in_chunks(ids):
        out.update(dict(db.query(AutomationRun.automation_id, func.max(AutomationRun.dismissed_at)).filter(
            AutomationRun.automation_id.in_(part), AutomationRun.dismissed_at.isnot(None),
        ).group_by(AutomationRun.automation_id).all()))
    return out


def health_fields(automation, *, now: Optional[datetime] = None, tz_name: Optional[str] = None,
                  acknowledged_at: Optional[datetime] = None) -> dict:
    """Health signals added to ``automation_health`` (JSON-ready)."""
    over = overdue_info(automation, now=now, tz_name=tz_name, acknowledged_at=acknowledged_at)
    return {
        "last_success_at": _iso(getattr(automation, "last_success_at", None)),
        "consecutive_failures": int(getattr(automation, "consecutive_failures", 0) or 0),
        "overdue": bool(over),
        "overdue_expected_by": _iso(over["expected_by"]) if over else None,
    }


def health_lines(automation, *, now: Optional[datetime] = None, tz_name: Optional[str] = None,
                 acknowledged_at: Optional[datetime] = None) -> list:
    """Reply lines for find_automations get."""
    lines = []
    last = getattr(automation, "last_success_at", None)
    streak = int(getattr(automation, "consecutive_failures", 0) or 0)
    lines.append(f"Last good run: {_local(last, tz_name)}"
                 + (f"; {streak} failed run{'s' if streak != 1 else ''} in a row" if streak else ""))
    over = overdue_info(automation, now=now, tz_name=tz_name, acknowledged_at=acknowledged_at)
    if over:
        lines.append(f"OVERDUE: expected a good run by {_local(over['expected_by'], tz_name)}")
    return lines


# ── Missed runs while down ────────────────────────────────────────────────


def missed_runs_text(items: list, tz_by_automation: Optional[dict] = None) -> str:
    """One message for runs skipped while Outis was down."""
    tz_by_automation = tz_by_automation or {}
    n = len(items)
    lines = [f"Outis was not running when {n} automation run{'s were' if n != 1 else ' was'} due; "
             f"{'they were' if n != 1 else 'it was'} skipped (older than the catch-up window):"]
    for it in items[:30]:
        tz = tz_by_automation.get(it.get("automation_id"))
        lines.append(f"- {it.get('name') or 'Untitled'}: due {_local(it.get('missed'), tz)}, "
                     f"next {_local(it.get('next'), tz)}")
    if n > 30:
        lines.append(f"- and {n - 30} more")
    return "\n".join(lines)


# ── Weekly ────────────────────────────────────────────────────────────────


def _owner_filter(query, column, owner):
    return query.filter(column == owner) if owner else query


def build_report(db, owner: Optional[str], *, now: Optional[datetime] = None,
                 days: int = AUTOMATION_AUDIT_WINDOW_DAYS, quiet_runs: int = AUTOMATION_AUDIT_QUIET_RUNS) -> dict:
    from core.database import Automation, AutomationRun
    from src.automations.scheduler import (_resolve_automation_timezone, automation_timezone_for,
                                          default_automation_timezone, is_quiet_run, listed)
    now = _naive(now) or _utcnow()
    since = now - timedelta(days=days)
    automations = listed(_owner_filter(db.query(Automation), Automation.owner, owner)
                         .order_by(Automation.name.asc()).all())
    try:
        from src.automations import incidents as automation_incidents
        incidents = automation_incidents.open_incidents()
    except Exception:
        incidents = {}
    try:
        from src.automations import held_calls
        held = held_calls.snapshot()
    except Exception:
        held = {}
    default_tz = automation_timezone_for(owner) if owner else default_automation_timezone()
    acks = acknowledgements(db, [t.id for t in automations])
    rows, totals = [], {"ok": 0, "failed": 0, "skipped": 0, "partial": 0, "held": 0}
    for t in automations:
        try:
            tz_name = _resolve_automation_timezone(db, t)
        except Exception:
            tz_name = default_tz
        runs = db.query(AutomationRun).filter(AutomationRun.automation_id == t.id, AutomationRun.started_at >= since,
                                              AutomationRun.dry_run.isnot(True)).all()  # Dry runs never count
        counts = {"ok": 0, "failed": 0, "skipped": 0, "partial": 0, "held": 0}
        for r in runs:
            key = {"success": "ok", "error": "failed", "failed": "failed", "skipped": "skipped",
                   "partial": "partial", "needs_approval": "held"}.get(r.status or "")
            if key:
                counts[key] += 1
        for k, v in counts.items():
            totals[k] += v
        recent = (db.query(AutomationRun).filter(AutomationRun.automation_id == t.id, AutomationRun.dry_run.isnot(True),
                                           AutomationRun.status.in_(("success", "partial", "error")))
                  .order_by(AutomationRun.started_at.desc()).limit(max(1, quiet_runs)).all())
        always_quiet = (len(recent) >= quiet_runs > 0
                        and all(r.status == "success" and is_quiet_run(r) for r in recent))
        inc = incidents.get(t.id)
        entry = held.get(str(t.id)) if isinstance(held, dict) else None
        over = overdue_info(t, now=now, tz_name=tz_name, acknowledged_at=acks.get(t.id))
        last_fail = (db.query(AutomationRun.started_at).filter(AutomationRun.automation_id == t.id,
                                                               AutomationRun.dry_run.isnot(True),
                                                               AutomationRun.status.in_(("error", "failed")))
                     .order_by(AutomationRun.started_at.desc()).first())
        ack = _naive(acks.get(t.id))
        fail_acked = bool(ack and last_fail and last_fail[0] and ack >= _naive(last_fail[0]))
        rows.append({
            "id": t.id, "name": t.name or "Untitled", "status": t.status or "active",
            "builtin": (getattr(t, "automation_type", None) == "action"),
            "timezone": tz_name,
            "counts": counts,
            "last_success_at": _iso(getattr(t, "last_success_at", None)),
            "consecutive_failures": int(getattr(t, "consecutive_failures", 0) or 0),
            "incident": ({"since": inc.get("opened_at"), "count": int(inc.get("count") or 0),
                          "error": inc.get("key")} if isinstance(inc, dict) else None),
            "held": ({"tool": entry.get("tool", ""), "since": entry.get("held_at")}
                     if isinstance(entry, dict) and not entry.get("approved") else None),
            "always_quiet": always_quiet,
            "overdue": ({"expected_by": _iso(over["expected_by"])} if over else None),
            "failures_acknowledged": fail_acked,
        })
    return {"owner": owner or "", "generated_at": _iso(now), "since": _iso(since), "days": days,
            "quiet_runs": quiet_runs, "timezone": default_tz or "UTC", "totals": totals,
            "automations": rows}


def _parse_iso(value) -> Optional[datetime]:
    if not value:
        return None
    try:
        return _naive(datetime.fromisoformat(str(value).replace("Z", "+00:00")))
    except ValueError:
        return None


def format_report(report: dict) -> str:
    """Plain text for notifications / panel."""
    tz = report.get("timezone")
    rows = report.get("automations") or []
    totals = report.get("totals") or {}
    since, gen = _parse_iso(report.get("since")), _parse_iso(report.get("generated_at"))
    active = sum(1 for r in rows if r["status"] == "active")
    lines = [f"Automations audit, {_local(since, tz)[:10]} to {_local(gen, tz)[:10]}",
             f"{len(rows)} automation{'s' if len(rows) != 1 else ''} ({active} active): "
             f"{totals.get('ok', 0)} ok, {totals.get('failed', 0)} failed, {totals.get('skipped', 0)} skipped"
             + (f", {totals['partial']} partial" if totals.get("partial") else "")
             + (f", {totals['held']} held for approval" if totals.get("held") else "") + "."]
    attention = []
    for r in rows:
        bits = []
        if r.get("failures_acknowledged"):
            pass
        elif r.get("incident"):
            inc = r["incident"]
            bits.append(f"failing since {_local(_parse_iso(inc.get('since')), r.get('timezone'))} "
                        f"({inc.get('count')} failed run{'s' if inc.get('count') != 1 else ''})")
        elif r.get("consecutive_failures"):
            bits.append(f"{r['consecutive_failures']} failed run{'s' if r['consecutive_failures'] != 1 else ''} in a row")
        if r.get("overdue"):
            bits.append(f"overdue (expected a good run by "
                        f"{_local(_parse_iso(r['overdue']['expected_by']), r.get('timezone'))})")
        if r.get("held"):
            bits.append(f"waiting for your approval ({r['held'].get('tool') or 'a tool call'})")
        if bits:
            last = _local(_parse_iso(r.get("last_success_at")), r.get("timezone"))
            attention.append(f"- {r['name']}: {'; '.join(bits)}; last good run {last}")
    if attention:
        lines += ["", "Needs attention:"] + attention
    quiet = [r["name"] for r in rows if r.get("always_quiet")]
    if quiet:
        lines += ["", f"Always quiet (the last {report.get('quiet_runs')} runs had nothing to report):"]
        lines += [f"- {n}" for n in quiet]
    ran = [r for r in rows if any((r.get("counts") or {}).values())]
    if ran:
        lines += ["", "Runs:"]
        for r in ran:
            c = r["counts"]
            extra = "".join(f", {c[k]} {label}" for k, label in (("partial", "partial"), ("held", "held"))
                            if c.get(k))
            lines.append(f"- {r['name']}: {c['ok']} ok, {c['failed']} failed, {c['skipped']} skipped{extra}")
    idle = [r["name"] for r in rows if r["status"] == "active" and not any((r.get("counts") or {}).values())]
    if idle:
        lines += ["", f"No runs this period: {', '.join(idle[:20])}" + (" …" if len(idle) > 20 else "")]
    if not attention:
        lines += ["", "Nothing needs attention."]
    return "\n".join(lines)


# ── Stored reports + weekly slot ──────────────────────────────────────────


_STORE = OwnerKeyedStore(lambda: AUTOMATION_AUDIT_FILE, indent=1)
register_owner_store("automation_audit", _STORE)


def _load() -> dict:
    return _STORE.read()


def _save(data: dict) -> None:
    try:
        _STORE.write(data)
    except OSError:
        logger.warning("automations audit not saved", exc_info=True)


def last_report(owner: Optional[str]) -> Optional[dict]:
    """Owner's last stored report ({"report", "text", "delivered", "source"})."""
    with _LOCK:
        entry = _load().get(owner or "")
    return entry if isinstance(entry, dict) and entry.get("text") else None


def _store(owner: Optional[str], **values) -> None:
    with _LOCK:
        data = _load()
        entry = data.get(owner or "") if isinstance(data.get(owner or ""), dict) else {}
        entry.update(values)
        data[owner or ""] = entry
        _save(data)


# ── Acknowledge ───────────────────────────────────────────────────────────


def attention_ids(report: dict) -> list:
    """Automations with a "Needs attention" line that Acknowledge can clear."""
    return [r["id"] for r in report.get("automations") or []
            if ((r.get("incident") or r.get("consecutive_failures")) and not r.get("failures_acknowledged"))
            or r.get("overdue")]


def acknowledge(owner: Optional[str], ids: list, *, now: Optional[datetime] = None) -> dict:
    """Clear failure / overdue lines of ``ids``: the one failure resolve (src/automations/incidents.py) per
    automation; returns {"acknowledged", "prev": undo data}. Held calls stay."""
    from core.database import Automation, SessionLocal
    from src.automations import incidents
    with SessionLocal() as db:
        q = db.query(Automation.id).filter(Automation.id.in_([str(i) for i in ids or []]))
        owned = [i for (i,) in _owner_filter(q, Automation.owner, owner).all()]
    prev = {"runs": [], "feed_ids": [], "streaks": {}}
    for aid in owned:
        done = incidents.resolve(aid, owner, reason="dismissed")
        prev["runs"] += done["runs"]
        prev["feed_ids"] += done["feed_ids"]
        if done["streak"]:
            prev["streaks"][aid] = done["streak"]
    return {"acknowledged": owned, "prev": prev}


def unacknowledge(owner: Optional[str], prev: dict) -> None:
    """Undo of ``acknowledge``: runs undismissed, streaks back, alert entries unread (closed incidents stay
    closed)."""
    from core.database import Automation, AutomationRun, SessionLocal
    prev = prev if isinstance(prev, dict) else {}
    with SessionLocal() as db:
        q = (db.query(AutomationRun).join(Automation, Automation.id == AutomationRun.automation_id)
             .filter(AutomationRun.id.in_([str(i) for i in prev.get("runs") or []])))
        for run in _owner_filter(q, Automation.owner, owner).all():
            run.dismissed_at = None
        streaks = prev.get("streaks") if isinstance(prev.get("streaks"), dict) else {}
        if streaks:
            q = db.query(Automation).filter(Automation.id.in_([str(i) for i in streaks]))
            for auto in _owner_filter(q, Automation.owner, owner).all():
                auto.consecutive_failures = int(streaks.get(auto.id) or 0)
        db.commit()
    if prev.get("feed_ids"):
        from src.notify import feed
        feed.mark_unread(owner or None, list(prev["feed_ids"]))


def schedule_settings() -> tuple[bool, int, str]:
    """(enabled, day 0=Monday..6, "HH:MM") from Settings, cleaned."""
    enabled = setting_bool("automation_audit_enabled")
    day = setting_int("automation_audit_day")
    day = day if 0 <= day <= 6 else AUTOMATION_AUDIT_DEFAULT_DAY
    clock = str(setting("automation_audit_time") or "").strip()
    return enabled, day, clock if _CLOCK.match(clock) else AUTOMATION_AUDIT_DEFAULT_TIME


def latest_slot(now: datetime, day: int, clock: str, tz_name: Optional[str]) -> datetime:
    """Latest weekly slot at or before ``now`` (naive UTC)."""
    from zoneinfo import ZoneInfo
    try:
        tz = ZoneInfo(tz_name) if tz_name else timezone.utc
    except Exception:
        tz = timezone.utc
    local_now = _naive(now).replace(tzinfo=timezone.utc).astimezone(tz)
    hour, minute = (int(p) for p in clock.split(":"))
    days_back = (local_now.weekday() - day) % 7
    target_date = (local_now - timedelta(days=days_back)).date()
    slot = datetime(target_date.year, target_date.month, target_date.day, hour, minute, tzinfo=tz)
    if slot > local_now:
        target_date = target_date - timedelta(days=7)
        slot = datetime(target_date.year, target_date.month, target_date.day, hour, minute, tzinfo=tz)
    return slot.astimezone(timezone.utc).replace(tzinfo=None)


def describe_schedule() -> str:
    enabled, day, clock = schedule_settings()
    return f"weekly, {_DAYS[day]} {clock}" if enabled else "off"


def due_owners(owners: list, *, now: Optional[datetime] = None) -> list:
    enabled, day, clock = schedule_settings()
    if not enabled:
        return []
    from src.automations.scheduler import automation_timezone_for
    now = _naive(now) or _utcnow()
    due = []
    with _LOCK:
        data = _load()
        changed = False
        for owner in owners:
            slot = latest_slot(now, day, clock, automation_timezone_for(owner))
            entry = data.get(owner or "") if isinstance(data.get(owner or ""), dict) else None
            if entry is None or not entry.get("slot"):
                data[owner or ""] = {**(entry or {}), "slot": _iso(slot)}
                changed = True
                continue
            done = _parse_iso(entry.get("slot"))
            if done is None or done < slot:
                due.append(owner)
        if changed:
            _save(data)
    return due


async def deliver(scheduler, owner: Optional[str], text: str) -> list:
    """Deliver report to push channels, else panel; return where it went."""
    title = "Automations audit"
    went = []
    try:
        from src.notify import notifications
        result = await notifications.notify("failures", title, text, owner=owner, priority="default",
                                            tags="clipboard", exclude=("browser", "app"))
        went.extend(result.get("sent") or [])
        for channel, error in (result.get("errors") or {}).items():
            logger.warning("automations audit: %s delivery failed: %s", channel, error)
    except Exception:
        logger.warning("automations audit: delivery failed", exc_info=True)
    app_on = False
    try:
        from src.notify import notifications as _n
        app_on = "app" in _n.enabled_channels()
    except Exception:
        pass
    if (not went or app_on) and scheduler is not None:
        try:
            fid = scheduler.add_notification(title, "audit", None, owner=owner or None, body=text)
            went.append("panel")
            if app_on and fid:
                went.append("app")
        except Exception:
            logger.warning("automations audit: panel notification failed", exc_info=True)
    return went


def run_audit_sync(owner: Optional[str], *, now: Optional[datetime] = None) -> dict:
    """Build, format, store owner's report (no delivery)."""
    from core.database import SessionLocal
    with SessionLocal() as db:
        report = build_report(db, owner, now=now)
    text = format_report(report)
    _store(owner, report=report, text=text, generated_at=report["generated_at"], delivered=[], source="on demand")
    return {"report": report, "text": text}


async def run_weekly(scheduler, owners: list, *, now: Optional[datetime] = None) -> int:
    import asyncio
    from src.automations.scheduler import automation_timezone_for
    now = _naive(now) or _utcnow()
    due = due_owners(owners, now=now)
    if not due:
        return 0
    _, day, clock = schedule_settings()
    for owner in due:
        slot = latest_slot(now, day, clock, automation_timezone_for(owner))
        try:
            result = await asyncio.to_thread(run_audit_sync, owner, now=now)
            went = await deliver(scheduler, owner, result["text"])
            _store(owner, slot=_iso(slot), delivered=went, source="weekly")
            logger.info("Automations audit for %r delivered to %s", owner or "(single user)", ", ".join(went) or "nowhere")
        except Exception:
            logger.warning("automations audit failed for %r", owner, exc_info=True)
            _store(owner, slot=_iso(slot))
    return len(due)
