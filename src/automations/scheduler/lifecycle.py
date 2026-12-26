"""Scheduler loop: start / stop, due checks, run gate, restart recovery."""

import asyncio
import contextlib
import contextvars
import logging
import threading
import time
import uuid
from datetime import timedelta, timezone
from typing import Dict
from src.settings.read import setting, setting_int
from src.automations import scheduler as _sched
from .context import _RUN_INFO, _alert_text, _is_sft_fixture_owner, _new_row, _set_cols
from .watchdog import _store_run_changes
from .outcomes import _advance_schedule, _raw_check_mode, is_infra_action, reset_continuation
from .tools import _normalize_chat_endpoint

logger = logging.getLogger(__name__)


class _LifecycleMixin:
    """Scheduler state, background loop, due checks and gate."""

    def __init__(self, session_manager):
        self._session_manager = session_manager
        self._running = False
        self._task = None
        self._executing = set()
        self._executing_lock = threading.RLock()
        self._pending_notifications = []
        self._held_runs: set = set()
        self._prewoken: dict = {}
        self._deferred_since: dict = {}
        self._last_defer_reasons: list = []
        self._automation_defer_counts = {}
        self._run_semaphore = asyncio.Semaphore(1)
        self._concurrency_cap = 1
        self._automation_handles = {}
        self._running_now: set = set()
        self._continuations: dict = {}
        self._last_gate: dict = {}
        self._running_model: set = set()
        self._gate_passed: dict = {}
        self._bg_tasks: set = set()

    def _attr(self, name, factory):
        """Lazy runtime state (``__new__`` tests, upgrades)."""
        value = self.__dict__.get(name)
        if value is None:
            value = factory()
            setattr(self, name, value)
        return value

    def _spawn(self, coro):
        """create_task kept referenced until done.

        Empty context: chat context would deny every tool.
        """
        from core.off_loop import spawn
        return spawn(coro, keep=self._attr("_bg_tasks", set), context=contextvars.Context())

    def _model_running_count(self) -> int:
        return len(self._attr("_running_model", set))

    def _note_run_model(self, model) -> None:
        """Record run's resolved model."""
        self._last_run_model = model
        info = _RUN_INFO.get()
        if info is not None:
            info["model"] = model

    @contextlib.asynccontextmanager
    async def _executing_guard(self):
        # RLock: loop-agnostic; guarded sections never await
        lock = self._executing_lock
        if hasattr(lock, "__aenter__"):
            async with lock:
                yield
            return
        with lock:
            yield

    def _set_run_progress(self, run_id: str, message: str):
        """Persist live progress text for Activity."""
        if not run_id:
            return
        try:
            from core.database import SessionLocal, AutomationRun
            with SessionLocal() as db:
                run = db.query(AutomationRun).filter(AutomationRun.id == run_id).first()
                if run and run.status in ("queued", "running"):
                    run.result = (message or "")[:4000]
                    db.commit()
        except Exception:
            logger.debug("Automation progress update failed", exc_info=True)

    def _mark_run_aborted(self, automation_id: str, run_id: str | None = None, message: str = "Stopped by user") -> bool:
        """Mark active run aborted (stop/cancel)."""
        try:
            from core.database import SessionLocal, AutomationRun
            with SessionLocal() as db:
                q = db.query(AutomationRun)
                if run_id:
                    q = q.filter(AutomationRun.id == run_id)
                else:
                    q = q.filter(
                        AutomationRun.automation_id == automation_id,
                        AutomationRun.status.in_(("queued", "running")),
                    ).order_by(AutomationRun.started_at.desc())
                run = q.first()
                if not run or run.status not in ("queued", "running"):
                    return False
                run.status = "aborted"
                run.error = message
                run.result = run.result or message
                run.finished_at = _sched._utcnow()
                db.commit()
                return True
        except Exception:
            logger.debug("Automation abort marker failed for %s", automation_id, exc_info=True)
            return False

    def _finish_cancelled_run(self, automation_id: str, run_id: str, message: str, foreground: bool,
                              continuation_before: tuple | None = None, run_info: dict | None = None):
        """Persist cancellation with worker-owned session."""
        from core.database import SessionLocal, Automation, AutomationRun
        self._attr("_continuations", dict).pop(automation_id, None)
        with SessionLocal() as db:
            run = db.query(AutomationRun).filter(AutomationRun.id == run_id).first()
            if run:
                run.status = 'aborted'
                run.error = message
                run.result = run.result or message
                run.finished_at = _sched._utcnow()
                _store_run_changes(run, run_info)
            automation = db.query(Automation).filter(Automation.id == automation_id).first()
            if (run_info or {}).get("dry_run"):
                automation = None
            if automation:
                automation.last_run = _sched._utcnow()
                if foreground:
                    automation.next_run = _sched._utcnow() + timedelta(minutes=15)
                    if continuation_before is not None:
                        _set_cols(automation, state_json=continuation_before[0], hop_count=continuation_before[1])
                else:
                    _advance_schedule(db, automation)
                    _set_cols(automation, retry_attempt=0)
                    reset_continuation(automation)
            db.commit()

    def recover_interrupted_runs(self) -> Dict[str, int]:
        """Startup: abort cut-off runs; owed trigger runs fire after a minute.

        Returns {"aborted": n, "redispatched": n}.
        """
        out = {"aborted": 0, "redispatched": 0}
        interrupted: set = set()
        try:
            from core.database import SessionLocal, AutomationRun
            with SessionLocal() as db:
                stale = db.query(AutomationRun).filter(
                    AutomationRun.status.in_(("running", "queued"))
                ).all()
                if stale:
                    now = _sched._utcnow()
                    for r in stale:
                        interrupted.add(r.automation_id)
                        old_status = r.status or "running"
                        r.status = "aborted"
                        r.error = "Server restarted while automation was " + old_status
                        r.finished_at = now
                    db.commit()
                    out["aborted"] = len(stale)
                    logger.info(f"Cleared {len(stale)} stale automation_runs from previous run")
        except Exception as e:
            logger.warning(f"Could not clear stale automation_runs on startup: {e}")

        try:
            from core.database import SessionLocal as _SL, Automation
            db = _SL()
            try:
                now = _sched._utcnow()
                owed = db.query(Automation).filter(
                    Automation.status == "active",
                    Automation.trigger_type.in_(("webhook", "event")),
                    Automation.next_run.is_(None),
                    _sched._background_owner_filter(Automation.owner),
                ).all()
                n = 0
                for t in owed:
                    if int(getattr(t, "pending_trigger", 0) or 0) > 0 or (
                            t.id in interrupted and getattr(t, "trigger_payload", None)):
                        t.next_run = now + timedelta(seconds=60)
                        n += 1
                if n:
                    db.commit()
                    out["redispatched"] = n
                    logger.info("Re-dispatching %d webhook/event automation(s) owed a run after restart", n)
            finally:
                db.close()
        except Exception as e:
            logger.warning(f"Could not re-dispatch owed webhook/event automations on startup: {e}")

        return out

    async def start(self):
        self.recover_interrupted_runs()

        try:
            from core.database import SessionLocal as _SL
            from src.automations.triggers import convert_stored_filters
            with _SL() as db:
                if convert_stored_filters(db):
                    db.commit()
        except Exception:
            logger.debug("could not convert old event filters", exc_info=True)

        try:
            from core.database import SessionLocal as _SL, Automation
            from src.automations import incidents as automation_incidents
            db = _SL()
            try:
                ids = [row[0] for row in db.query(Automation.id).all()]
            finally:
                db.close()
            dropped = automation_incidents.prune(ids)
            if dropped:
                logger.info("Dropped %d failure incident(s) of deleted automations", dropped)
        except Exception:
            logger.debug("could not prune automation incidents", exc_info=True)

        try:
            from core.database import SessionLocal as _SL, Automation
            db = _SL()
            try:
                now = _sched._utcnow()
                overdue = db.query(Automation).filter(
                    Automation.status == "active",
                    Automation.next_run.isnot(None),
                    Automation.next_run < now,
                    _sched._background_owner_filter(Automation.owner),
                ).all()
                if overdue:
                    missed: list = []
                    skipped = self._skip_stale_occurrences(db, overdue, now, collect=missed)
                    for t in overdue:
                        if t.id not in skipped:
                            t.next_run = now + timedelta(seconds=60)
                    db.commit()
                    self._alert_missed_runs(missed)
                    logger.info(
                        "Pushed next_run forward by 60s for %d overdue active automations on startup"
                        " (skipped %d stale occurrence(s))",
                        len(overdue) - len(skipped), len(skipped),
                    )
            finally:
                db.close()
        except Exception as e:
            logger.warning(f"Could not advance overdue next_run on startup: {e}")

        self._running = True
        self._task = asyncio.create_task(self._loop())
        logger.info(f"Automation scheduler started (concurrency cap: {self._concurrency_cap})")
        try:
            from core.database import SessionLocal, Automation
            with SessionLocal() as db:
                rows = db.query(Automation).filter(
                    Automation.status == "active",
                    Automation.trigger_type == "schedule",
                    Automation.next_run.isnot(None),
                    _sched._background_owner_filter(Automation.owner),
                ).all()
                buckets: Dict[str, list] = {}
                for r in rows:
                    if not r.next_run:
                        continue
                    key = r.next_run.strftime("%H:%M")
                    buckets.setdefault(key, []).append(r.name or r.id)
                clusters = {k: v for k, v in buckets.items() if len(v) > 1}
                if clusters:
                    summary = ", ".join(f"{k} ({len(v)})" for k, v in sorted(clusters.items()))
                    logger.info(f"Automation scheduling clusters (>1 automation/minute): {summary}")
        except Exception as e:
            logger.debug(f"Cluster audit skipped: {e}")

    def _alert_missed_runs(self, missed: list) -> None:
        """One alert per owner listing runs skipped while down."""
        if not missed:
            return
        try:
            from src.automations.audit import missed_runs_text
        except Exception:
            return
        by_owner: dict = {}
        for item in missed:
            by_owner.setdefault(item.get("owner"), []).append(item)
        for owner, items in by_owner.items():
            text = missed_runs_text(items, {i["automation_id"]: i.get("tz") for i in items})
            title = f"{len(items)} automation run{'s' if len(items) != 1 else ''} missed"
            fid = self.add_notification("Missed automation runs", "missed", None, owner=owner, body=text)
            self._push_alert("failures", title, _alert_text(text, 1500), owner=owner,
                             priority="default", tags="warning", feed_id=fid)

    def _skip_stale_after_pause(self) -> None:
        """catch-up window for automations overdue during pause-all."""
        from core.database import SessionLocal, Automation
        with SessionLocal() as db:
            try:
                now = _sched._utcnow()
                overdue = db.query(Automation).filter(
                    Automation.status == "active",
                    Automation.next_run.isnot(None),
                    Automation.next_run < now,
                    _sched._background_owner_filter(Automation.owner),
                ).all()
                if overdue and self._skip_stale_occurrences(db, overdue, now, reason="paused"):
                    db.commit()
            except Exception:
                logger.warning("Could not apply the catch-up window after resume", exc_info=True)

    def _skip_stale_occurrences(self, db, overdue, now, reason: str = "down", collect: list | None = None) -> set:
        """Skip recurring occurrence missed > automation_catchup_max_minutes.

        Returns skipped ids.
        """
        limit = setting_int("automation_catchup_max_minutes", 0)
        if not limit:
            return set()
        from core.database import AutomationRun
        skipped = set()
        for t in overdue:
            if ((getattr(t, "trigger_type", None) or "schedule") != "schedule"
                    or getattr(t, "schedule", None) not in ("daily", "weekly", "monthly", "cron")
                    or int(getattr(t, "retry_attempt", 0) or 0) > 0
                    or int(getattr(t, "hop_count", 0) or 0) > 0
                    or int(getattr(t, "pending_trigger", 0) or 0) > 0):
                continue
            late_min = (now - t.next_run).total_seconds() / 60.0
            if late_min <= limit:
                continue
            missed = t.next_run
            _advance_schedule(db, t)
            if t.next_run is None:
                t.next_run = now + timedelta(seconds=60)  # can't compute; upstream catch-up
                continue
            tz_name = _sched._resolve_automation_timezone(db, t)

            def _fmt(dt, _tz=tz_name):
                try:
                    from zoneinfo import ZoneInfo
                    if _tz:
                        local = dt.replace(tzinfo=timezone.utc).astimezone(ZoneInfo(_tz))
                        return f"{local.strftime('%Y-%m-%d %H:%M')} {local.tzname() or _tz}"
                except Exception:
                    pass
                return f"{dt.strftime('%Y-%m-%d %H:%M')} UTC"

            why = "automations were paused" if reason == "paused" else "Outis was not running"
            reason_text = (f"Skipped: {why} at {_fmt(missed)} "
                      f"({int(late_min)} min ago, more than the {limit} min catch-up window). "
                      f"Next run {_fmt(t.next_run)}.")
            db.add(_new_row(AutomationRun, id=str(uuid.uuid4()), automation_id=t.id, started_at=now, finished_at=now,
                            status="skipped", result=reason_text, error=None, duration_ms=0))
            skipped.add(t.id)
            if collect is not None and not is_infra_action(t):
                collect.append({"automation_id": t.id, "owner": getattr(t, "owner", None), "name": t.name,
                                "missed": missed, "next": t.next_run, "tz": tz_name})
            logger.info("Automation '%s': %s", getattr(t, "name", t.id), reason_text)
        return skipped

    async def stop(self):
        self._running = False
        if self._task:
            self._task.cancel()
            try:
                await self._task
            except asyncio.CancelledError:
                pass
        logger.info("Automation scheduler stopped")

    def _known_automation_owners(self) -> list:
        """Distinct non-empty automation owners for background scanners."""
        from core.database import SessionLocal, Automation
        with SessionLocal() as db:
            try:
                owners = set()
                for r in db.query(Automation.owner).distinct().all():
                    if r[0] and not _is_sft_fixture_owner(r[0]):
                        owners.add(r[0])
                return sorted(owners)
            except Exception:
                return []

    async def _prewake_upcoming_automations(self):
        """pre-wake local model server before LLM automation is due.

        Avoids cold-start timeouts. Minutes, 0 = off.
        """
        try:
            minutes = max(0, min(30, int(setting("automation_prewake_minutes") or 0)))
        except (TypeError, ValueError):
            minutes = 0
        if not minutes or _sched._pause_all():
            return
        from core.database import SessionLocal, Automation
        now = _sched._utcnow()
        with SessionLocal() as db:
            upcoming = db.query(Automation).filter(
                Automation.status == "active",
                Automation.next_run.isnot(None),
                Automation.next_run > now,
                Automation.next_run <= now + timedelta(minutes=minutes),
                _sched._background_owner_filter(Automation.owner),
            ).all()
            targets = []
            upcoming_ids = {t.id: t.next_run for t in upcoming}
            for tid in list(self._prewoken):
                if upcoming_ids.get(tid) != self._prewoken[tid]:
                    self._prewoken.pop(tid, None)
            for automation in upcoming:
                if (automation.automation_type or "llm") not in ("llm", "research"):
                    continue
                if _raw_check_mode(automation):
                    continue
                if self._prewoken.get(automation.id) == automation.next_run:
                    continue
                self._prewoken[automation.id] = automation.next_run
                url, model, headers = self._resolve_automation_model(db, automation)
                if url and model:
                    targets.append((automation.name, url, model, headers))
        for name, url, model, headers in targets:
            self._spawn(self._prewake(name, url, model, headers))

    async def _weekly_audit(self) -> int:
        from src.automations import audit as automation_audit
        owners = await asyncio.to_thread(self._known_automation_owners)
        return await automation_audit.run_weekly(self, owners or [""])

    async def _prewake(self, name, url, model, headers):
        from src.models.status import model_state
        state = await model_state(url, model, timeout=10)
        if state in ("ready", "unknown"):
            return
        logger.info("Pre-waking %s for automation '%s' (model %s)", url, name, state)
        try:
            from src.models.llm_core import llm_call_async
            await llm_call_async(
                _normalize_chat_endpoint(url), model, [{"role": "user", "content": "ok"}],
                max_tokens=1, temperature=0.0, headers=headers, timeout=300, max_retries=1,
                workload="background",
            )
        except Exception as exc:
            logger.warning("Pre-wake for automation '%s' failed: %s", name, exc)

    async def _loop(self):
        await asyncio.sleep(10)
        while self._running:
            try:
                await self._check_due_automations()
            except Exception:
                logger.exception("Error in automation scheduler loop")
            try:
                await self._prewake_upcoming_automations()
            except Exception:
                logger.exception("Error in automation pre-wake")
            try:
                await self._weekly_audit()
            except Exception:
                logger.exception("Error in the weekly automations audit")
            sleep_for = 60.0
            waiting = list(self._attr("_deferred_since", dict))
            try:
                from core.database import SessionLocal as _SL, Automation
                _db = _SL()
                try:
                    next_run = _db.query(Automation.next_run).filter(
                        Automation.status == "active",
                        Automation.next_run.isnot(None),
                        _sched._background_owner_filter(Automation.owner),
                        Automation.id.notin_(waiting) if waiting else True,
                    ).order_by(Automation.next_run.asc()).first()
                    if next_run and next_run[0]:
                        delta = (next_run[0] - _sched._utcnow()).total_seconds()
                        sleep_for = max(1.0, min(60.0, delta))
                finally:
                    _db.close()
            except Exception:
                pass
            if waiting:
                sleep_for = min(sleep_for, 15.0)
            await asyncio.sleep(sleep_for)

    def _automation_needs_model(self, automation) -> bool:
        if _raw_check_mode(automation):
            return False
        if (getattr(automation, "automation_type", None) or "llm") != "action":
            return True
        return (getattr(automation, "action", "") or "") in self._MODEL_BACKED_ACTIONS

    async def _gate_decision(self, db, automation, *, policy=None, running_automations=None) -> dict:
        """May due automation start now (src/automations/run_gate.py)?"""
        from types import SimpleNamespace
        from src.automations import run_gate
        snap = SimpleNamespace(**{k: getattr(automation, k, None)
                                  for k in ("endpoint_url", "model", "owner")})

        def endpoint():
            from core.database import SessionLocal
            with SessionLocal() as own_db:
                try:
                    return tuple(self._resolve_automation_model(own_db, snap)[:2])
                except Exception:
                    return None
        running = self._model_running_count() if running_automations is None else running_automations
        try:
            return await run_gate.start_decision(
                endpoint, needs_model=self._automation_needs_model(automation), running_automations=running, policy=policy)
        except Exception:
            logger.debug("automation start gate failed; starting", exc_info=True)
            return {"start": True, "policy": policy or "", "reasons": []}

    async def _check_due_automations(self):
        """Dispatch due automations.

        Gate decides at start only; waiting automation re-checked each tick.
        """
        from core.database import SessionLocal, Automation
        from src.automations import run_gate
        from core import app_pause
        if _sched._pause_all() or app_pause.paused():
            self._was_paused = True
            return
        if getattr(self, "_was_paused", False):
            self._was_paused = False
            await asyncio.to_thread(self._skip_stale_after_pause)
        policy = run_gate.foreground_policy()
        max_wait = run_gate.max_wait_seconds()
        deferred_since = self._attr("_deferred_since", dict)
        with SessionLocal() as db:
            now = _sched._utcnow()
            async with self._executing_guard():
                executing_snapshot = set(self._executing)
            due = db.query(Automation).filter(
                Automation.status == "active",
                Automation.next_run <= now,
                _sched._background_owner_filter(Automation.owner),
                Automation.id.notin_(executing_snapshot) if executing_snapshot else True,
            ).all()
            mono = time.monotonic()
            running = self._model_running_count()
            gate_passed = self._attr("_gate_passed", dict)
            to_dispatch = []
            from src.overnight import automations as overnight_runs
            due = sorted(due, key=overnight_runs.rank)
            for automation in due:
                if automation.id in executing_snapshot:
                    continue
                from src.automations.triggers import window_opens
                opens = window_opens(automation, now)
                if opens is not None:
                    automation.next_run = opens
                    db.commit()
                    continue
                if overnight_runs.wants_queue(automation) and await asyncio.to_thread(
                        overnight_runs.enqueue_due, automation) is not None:
                    _advance_schedule(db, automation)
                    db.commit()
                    continue
                decision = await self._gate_decision(db, automation, policy=policy, running_automations=running)
                self._last_gate = decision
                forced = False
                if not decision.get("start", True):
                    since = deferred_since.setdefault(automation.id, mono)
                    if not (max_wait > 0 and mono - since >= max_wait):
                        if since == mono:
                            logger.info("Deferring automation '%s' (%s policy): %s",
                                        automation.name, decision.get("policy"), "; ".join(decision.get("reasons") or []))
                        self._last_defer_reasons = decision.get("reasons") or []
                        continue
                    forced = True
                    logger.warning("Running automation '%s' after %.0fs of waiting (still busy: %s)",
                                   automation.name, mono - since, "; ".join(decision.get("reasons") or []))
                deferred_since.pop(automation.id, None)
                gate_passed[automation.id] = (mono, forced)
                async with self._executing_guard():
                    if automation.id in self._executing:
                        continue
                    self._executing.add(automation.id)
                if self._automation_needs_model(automation):
                    running += 1
                to_dispatch.append(automation.id)
            due_ids = {t.id for t in due}
            for tid in list(deferred_since):
                if tid not in due_ids and tid not in executing_snapshot:
                    deferred_since.pop(tid, None)
            for automation_id in to_dispatch:
                self._spawn(self._execute_automation(automation_id, source="schedule"))
