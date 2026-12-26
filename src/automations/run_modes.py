"""What a trigger does while its automation runs (run mode), and held triggers (one hold rule for debounce and
batches).

Run mode (event / webhook; ``Automation.run_mode``, NULL = AUTOMATION_RUN_MODE_DEFAULT), applied when a
trigger arrives while a run is going:
- single: the trigger is dropped; one "Already running" history row per run collects them (count, data).
- queued: the trigger waits (data queued, one follow-up run after; AUTOMATION_FOLLOWUP_MAX_PER_HOUR).
- restart: the run going is stopped (the Stop path; run "aborted", "Restarted ..."), then the trigger
  goes on as usual. Its taken data was not used up, so the new run gets it too.
A run still queued for the run slot has not read its input: a new trigger joins it in every mode.
Schedule triggers are not offered a mode: an occurrence due during a run is skipped by the next-run step.

Hold (``Automation.trigger_batch``, event / webhook), exactly one key:
- {"debounce_seconds": n}: start once no trigger came for n seconds; never later than the first held
  trigger + AUTOMATION_DEBOUNCE_MAX_FACTOR x n (a steady stream still runs);
- {"every_minutes": n}: collect n minutes from the first held trigger, then one run;
- {"at": ["08:00", ...]}: one run at the next of these times (Automations zone, wall clock).
``trigger_count`` >= 2 with a hold also starts the run once that many arrived. The held data is the
automation's trigger queue (``trigger_payload``) and the start time is ``next_run``: both stored, so
a server restart keeps them. The run gets the whole batch as its untrusted trigger data (a list).
"""
from __future__ import annotations

import asyncio
import json
import logging
import re
import uuid
from datetime import datetime, timedelta, timezone
from typing import Optional

logger = logging.getLogger(__name__)

TRIGGER_KINDS = ("event", "webhook")
_CLOCK = re.compile(r"^([01]\d|2[0-3]):([0-5]\d)$")
MODE_TEXT = {"single": "a trigger while it runs is dropped",
             "queued": "a trigger while it runs waits for the next run",
             "restart": "a trigger while it runs stops that run and starts again"}


def _utcnow() -> datetime:
    from src.automations import scheduler as _sched
    return _sched._utcnow()


def _trigger(automation) -> str:
    return getattr(automation, "trigger_type", None) or "schedule"


def run_mode(automation) -> str:
    from src.constants import AUTOMATION_RUN_MODE_DEFAULT, AUTOMATION_RUN_MODES
    if _trigger(automation) not in TRIGGER_KINDS:
        return "single"
    value = str(getattr(automation, "run_mode", None) or "").strip().lower()
    return value if value in AUTOMATION_RUN_MODES else AUTOMATION_RUN_MODE_DEFAULT


def normalise_run_mode(value, trigger_type: Optional[str]) -> Optional[str]:
    """Stored value (None = default); ValueError when wrong."""
    from src.constants import AUTOMATION_RUN_MODES
    if value in (None, ""):
        return None
    if not isinstance(value, str) or value.strip().lower() not in AUTOMATION_RUN_MODES:
        raise ValueError(f"run_mode must be one of {', '.join(AUTOMATION_RUN_MODES)}")
    if (trigger_type or "schedule") not in TRIGGER_KINDS:
        raise ValueError("run_mode works only with event and webhook triggers")
    return value.strip().lower()


def parse_batch(raw) -> Optional[dict]:
    if not raw:
        return None
    if isinstance(raw, str):
        try:
            raw = json.loads(raw)
        except ValueError:
            return None
    return raw if isinstance(raw, dict) and raw else None


def normalise_batch(value, trigger_type: Optional[str]) -> Optional[str]:
    """Stored JSON (None = off); ValueError when wrong."""
    from src.constants import (AUTOMATION_BATCH_AT_MAX, AUTOMATION_BATCH_EVERY_MAX_MINUTES,
                               AUTOMATION_DEBOUNCE_MAX_SECONDS)
    if value in (None, "", {}):
        return None
    if not isinstance(value, dict):
        raise ValueError("trigger_batch must be an object: {debounce_seconds}, {every_minutes} or {at: [HH:MM]}")
    if (trigger_type or "schedule") not in TRIGGER_KINDS:
        raise ValueError("trigger_batch works only with event and webhook triggers")
    keys = [k for k in ("debounce_seconds", "every_minutes", "at") if value.get(k) not in (None, "", [])]
    extra = set(value) - {"debounce_seconds", "every_minutes", "at"}
    if extra:
        raise ValueError(f"Unknown trigger_batch keys: {', '.join(sorted(extra))}")
    if len(keys) != 1:
        raise ValueError("trigger_batch takes exactly one of debounce_seconds, every_minutes, at")
    key = keys[0]
    raw = value[key]
    if key == "at":
        times = raw if isinstance(raw, list) else None
        if not times or len(times) > AUTOMATION_BATCH_AT_MAX or not all(
                isinstance(t, str) and _CLOCK.match(t.strip()) for t in times):
            raise ValueError(f"trigger_batch at must be 1..{AUTOMATION_BATCH_AT_MAX} times as HH:MM")
        return json.dumps({"at": sorted({t.strip() for t in times})})
    if isinstance(raw, bool) or not isinstance(raw, (int, float)) or int(raw) != raw:
        raise ValueError(f"trigger_batch {key} must be a whole number")
    n = int(raw)
    top = AUTOMATION_DEBOUNCE_MAX_SECONDS if key == "debounce_seconds" else AUTOMATION_BATCH_EVERY_MAX_MINUTES
    low = 1
    if not low <= n <= top:
        raise ValueError(f"trigger_batch {key} must be {low}..{top}")
    return json.dumps({key: n})


def _span(seconds: int) -> str:
    if seconds % 3600 == 0:
        h = seconds // 3600
        return f"{h} h"
    if seconds % 60 == 0:
        return f"{seconds // 60} min"
    return f"{seconds} s"


def describe_batch(raw, trigger_count=None) -> str:
    batch = parse_batch(raw)
    if not batch:
        return ""
    if batch.get("debounce_seconds"):
        text = f"Waits until no trigger came for {_span(int(batch['debounce_seconds']))}, then one run with all of them"
    elif batch.get("every_minutes"):
        text = f"Collects triggers for {_span(int(batch['every_minutes']) * 60)} from the first, then one run"
    else:
        text = f"Collects triggers and runs once at {', '.join(batch.get('at') or [])}"
    n = int(trigger_count or 0)
    if n >= 2:
        text += f", or as soon as {n} arrived"
    return text


def batching(automation) -> bool:
    return _trigger(automation) in TRIGGER_KINDS and parse_batch(getattr(automation, "trigger_batch", None)) is not None


def threshold(automation) -> float:
    """Triggers that start a run at once: trigger_count (default 1); with a hold only a count of 2 or more."""
    n = int(getattr(automation, "trigger_count", None) or 1)
    if batching(automation):
        return float(n) if n >= 2 else float("inf")
    return float(n)


def _next_clock(times: list, now: datetime, tz_name: Optional[str]) -> Optional[datetime]:
    """Next of ``times`` (HH:MM, zone wall clock) after ``now`` (naive UTC), as naive UTC."""
    from zoneinfo import ZoneInfo
    try:
        zone = ZoneInfo(tz_name) if tz_name else timezone.utc
    except Exception:
        zone = timezone.utc
    local_now = now.replace(tzinfo=timezone.utc).astimezone(zone)
    best = None
    for day in range(0, 3):
        date = (local_now + timedelta(days=day)).date()
        for t in times:
            hh, mm = (int(x) for x in t.split(":"))
            cand = datetime(date.year, date.month, date.day, hh, mm, tzinfo=zone)
            utc = cand.astimezone(timezone.utc).replace(tzinfo=None)
            if utc > now and (best is None or utc < best):
                best = utc
        if best is not None:
            return best
    return best


def hold_until(automation, now: Optional[datetime] = None) -> Optional[datetime]:
    """When held triggers start their run (naive UTC); None = no hold."""
    if not batching(automation):
        return None
    from src.automations import trigger_payload as _tp
    from src.constants import AUTOMATION_DEBOUNCE_MAX_FACTOR
    batch = parse_batch(automation.trigger_batch)
    now = now or _utcnow()
    first = _tp.first_at(_tp.load(automation)) or now
    if batch.get("debounce_seconds"):
        secs = int(batch["debounce_seconds"])
        return min(now + timedelta(seconds=secs), first + timedelta(seconds=secs * AUTOMATION_DEBOUNCE_MAX_FACTOR))
    if batch.get("every_minutes"):
        return max(now, first + timedelta(minutes=int(batch["every_minutes"])))
    from src.automations import scheduler as _sched
    return _next_clock(batch.get("at") or [], now, _sched.automation_timezone_for(getattr(automation, "owner", None)))


def hold(automation, now: Optional[datetime] = None) -> Optional[datetime]:
    """Held trigger arrived (counted, data queued): set its start. Debounce slides; batches keep the
    earliest. Caller commits."""
    when = hold_until(automation, now)
    if when is None:
        return None
    batch = parse_batch(automation.trigger_batch) or {}
    if batch.get("debounce_seconds") or automation.next_run is None or automation.next_run > when:
        automation.next_run = when
    return automation.next_run


def rearm(automation, now: Optional[datetime] = None) -> bool:
    """After a run: triggers held during it (or still queued) start at their hold. Caller commits."""
    if not batching(automation) or (getattr(automation, "status", None) or "active") != "active":
        return False
    from src.automations import trigger_payload as _tp
    if not _tp.load(automation) and int(getattr(automation, "pending_trigger", 0) or 0) <= 0:
        return False
    automation.next_run = hold_until(automation, now)
    automation.pending_trigger = 0
    return True


def is_running(scheduler, automation_id) -> bool:
    """A run has started (not just queued for the run slot)."""
    try:
        return automation_id in scheduler._attr("_running_now", set)
    except Exception:
        return False


async def on_arrival(db, automation, scheduler, kind: str, data) -> Optional[str]:
    """Before a trigger is counted: "drop" (single, logged), "restarted" (restart: run stopped), None."""
    if scheduler is None or not is_running(scheduler, automation.id):
        return None
    mode = run_mode(automation)
    if mode == "single":
        await asyncio.to_thread(note_dropped, automation.id, kind, data)
        return "drop"
    if mode == "restart":
        if db is not None:
            db.commit()
        stopped = await scheduler.stop_for_restart(automation.id)
        if db is not None:
            db.expire(automation)
        return "restarted" if stopped else None
    return None


def dropped_text(count: int) -> str:
    return (f"Already running: {count} trigger{'s' if count != 1 else ''} dropped "
            "(run mode Single). Run again with this input to use one.")


def note_dropped(automation_id: str, kind: str, data) -> None:
    """Single mode: log the dropped trigger on one "Already running" row per running run."""
    from core.database import SessionLocal, AutomationRun
    from src.automations import trigger_payload as _tp
    from src.automations.scheduler.context import _ACTIVE_RUN_IDS
    from src.constants import AUTOMATION_DROPPED_KEEP_ITEMS
    during = _ACTIVE_RUN_IDS.get(automation_id)
    item = _tp.make_item(kind, data) if data not in (None, "", {}, []) else None
    now = _utcnow()
    with SessionLocal() as db:
        try:
            row = (db.query(AutomationRun).filter(AutomationRun.automation_id == automation_id)
                   .order_by(AutomationRun.started_at.desc()).first())
            details = _json_obj(row.details) if row is not None else {}
            drop = details.get("dropped") if row is not None and row.status == "skipped" else None
            if isinstance(drop, dict) and drop.get("during") == during:
                drop["count"] = int(drop.get("count") or 0) + 1
                items = _json_list(row.trigger_input)
            else:
                drop = {"count": 1, "during": during}
                details, items = {"dropped": drop}, []
                row = AutomationRun(id=str(uuid.uuid4()), automation_id=automation_id, started_at=now,
                                    status="skipped", duration_ms=0)
                db.add(row)
            if item is not None:
                items = (items + [item])[-AUTOMATION_DROPPED_KEEP_ITEMS:]
                row.trigger_input = json.dumps(items, ensure_ascii=False)
            details["dropped"] = drop
            if items:
                details["input"] = len(items)
            row.details = json.dumps(details, ensure_ascii=False)
            row.result = dropped_text(drop["count"])
            row.finished_at = now
            db.commit()
        except Exception:
            db.rollback()
            logger.warning("Dropped trigger of automation %s not logged", automation_id, exc_info=True)


def _json_obj(raw) -> dict:
    try:
        value = json.loads(raw) if raw else {}
    except (TypeError, ValueError):
        return {}
    return value if isinstance(value, dict) else {}


def _json_list(raw) -> list:
    try:
        value = json.loads(raw) if raw else []
    except (TypeError, ValueError):
        return []
    return [i for i in value if isinstance(i, dict)] if isinstance(value, list) else []


def run_input(raw) -> list:
    """A run's stored trigger items."""
    return _json_list(raw)


def describe(automation) -> str:
    """Detail line: run mode (event / webhook)."""
    if _trigger(automation) not in TRIGGER_KINDS:
        return ""
    mode = run_mode(automation)
    return f"{mode.capitalize()}: {MODE_TEXT[mode]}"
