"""Run control: run now, triggers, monitors, model wait, live state, continuations, stop."""

import asyncio
import json
import logging
import time
import uuid
from datetime import timedelta
from src.automations import scheduler as _sched
from .context import _GATE_FREE_SOURCES, _new_row, _set_cols
from .outcomes import _advance_schedule

logger = logging.getLogger(__name__)


class _ControlMixin:
    """Manual runs, triggers, live state and stopping."""

    async def run_automation_now(self, automation_id: str, *, force: bool = False, source: str = "manual", hop: int = 0,
                           params: dict | None = None, run_id: str | None = None, dry_run: bool = False,
                           replay: dict | None = None, prompt: str | None = None, compare: dict | None = None):
        """Manually trigger automation run.

        One path for every trigger. Busy automation: trigger counted, returns False. hop = automation chain
        depth; params run even paused; run_id pre-names row. dry_run = "Test (no changes)"; replay =
        {"run_id", "items"}: that run's trigger data, queue untouched. prompt (dry runs only) = instructions
        used instead of the saved ones (Compare); compare = {id, side}.
        """
        next_hops = self._attr("_next_hop", dict)
        if hop > 0:
            next_hops[automation_id] = max(int(next_hops.get(automation_id, 0)), int(hop))
        elif source == "manual":
            next_hops.pop(automation_id, None)
        if await asyncio.to_thread(self._automation_is_draft, automation_id):
            logger.info("Run of automation %s refused: it is an unfinished draft", automation_id)
            return False  # Autosaved drafts never run
        from src.data import maintenance as data_maintenance
        if data_maintenance.active():
            logger.info("Run of automation %s refused: %s", automation_id, data_maintenance.status().get("reason"))
            return False
        from core import app_pause
        if app_pause.paused():
            if source in ("webhook", "chain"):
                await asyncio.to_thread(self._make_due, automation_id, True)
            logger.info("Run of automation %s (%s) held: %s", automation_id, source, app_pause.blocks())
            return False
        if source in ("webhook", "event", "chain", "schedule") and _sched._pause_all():
            if source == "webhook":
                trigger = await asyncio.to_thread(self._automation_trigger_type, automation_id)
                if trigger != "webhook":
                    return False
            if source in ("webhook", "chain"):
                await asyncio.to_thread(self._make_due, automation_id, True)
            logger.info("Run of automation %s (%s) held: all automations are paused; it runs on resume",
                        automation_id, source)
            return False
        if source in ("webhook", "event", "chain"):
            from src.overnight.automations import defer_start
            if await asyncio.to_thread(defer_start, automation_id, source):
                return True
        if source in ("webhook", "event"):
            trigger = await asyncio.to_thread(self._automation_trigger_type, automation_id)
            if trigger != source:
                logger.info("Ignoring %s start for automation %s (its trigger is %s)", source, automation_id, trigger)
                return False
            async with self._executing_guard():
                busy = automation_id in self._executing
            if busy:
                if not await asyncio.to_thread(self._drops_while_running, automation_id):
                    await asyncio.to_thread(self.note_pending_trigger, automation_id)
                return False
        if source in ("event", "chain"):
            decision = await self._gate_decision_for(automation_id)
            if not decision.get("start", True):
                async with self._executing_guard():
                    if automation_id in self._executing:
                        return False
                if source == "chain":
                    await asyncio.to_thread(self._make_due, automation_id)
                self._attr("_deferred_since", dict).setdefault(automation_id, time.monotonic())
                self._last_gate = decision
                return True
            self._attr("_gate_passed", dict)[automation_id] = (time.monotonic(), False)
        async with self._executing_guard():
            if automation_id in self._executing:
                return False
            self._executing.add(automation_id)
        self._attr("_deferred_since", dict).pop(automation_id, None)
        if params is not None:
            self._attr("_run_params", dict)[automation_id] = dict(params)
        if dry_run or replay:
            opts = {"dry_run": bool(dry_run)}
            if replay:
                opts.update(replay_of=str(replay.get("run_id") or "") or None, items=list(replay.get("items") or []))
            if dry_run and prompt:
                opts["prompt"] = str(prompt)
            if compare:
                opts["compare"] = dict(compare)
            self._attr("_run_opts", dict)[automation_id] = opts
        self._spawn(self._execute_automation(automation_id, source=source, run_id=run_id))
        return True

    def _take_trigger_payload(self, automation, run=None) -> list:
        """Pick queued trigger items; ids remembered for consumption.

        Replay: the stored items, queue untouched. Dry run: queued items shown, never used up.
        ``run``: the run row records what it was given (Run again with this input)."""
        automation_id = getattr(automation, "id", None)
        opts = self.run_opts(automation_id)
        try:
            from src.automations import trigger_payload as _tp
            if "items" in opts:
                items = shown = [i for i in opts["items"] if isinstance(i, dict)]
            else:
                items = _tp.load(automation)
                shown = _tp.select_for_run(items, _tp.run_char_limit(automation))
        except Exception:
            logger.warning("Automation '%s': trigger data unavailable", getattr(automation, "name", "?"), exc_info=True)
            return []
        keep_queue = "items" in opts or opts.get("dry_run")
        self._attr("_payload_items", dict)[automation_id] = shown
        self._attr("_payload_taken", dict)[automation_id] = [] if keep_queue else _tp.item_ids(shown)
        self._attr("_payload_unshown", dict)[automation_id] = 0 if keep_queue else len(items) - len(shown)
        if not keep_queue:
            from src.automations import run_modes
            if run_modes.batching(automation):
                automation.trigger_counter = 0
        self._note_run_input(run, shown, opts)
        return shown

    def run_opts(self, automation_id) -> dict:
        """This run's dry-run / replay options ({} = a normal run)."""
        return self._attr("_run_opts", dict).get(automation_id) or {}

    def is_dry_run(self, automation_id) -> bool:
        return bool(self.run_opts(automation_id).get("dry_run"))

    @staticmethod
    def _note_run_input(run, items: list, opts: dict) -> None:
        """The run row keeps its trigger data (replayable), dry-run and replay marks."""
        if run is None:
            return
        from .context import _json_obj_or_empty
        details = _json_obj_or_empty(getattr(run, "details", None))
        if items:
            _set_cols(run, trigger_input=json.dumps(items, ensure_ascii=False))
            details["input"] = len(items)
        if opts.get("dry_run"):
            _set_cols(run, dry_run=True)
        if opts.get("replay_of"):
            _set_cols(run, replay_of=opts["replay_of"])
        if opts.get("compare"):
            details["compare"] = opts["compare"]
        if details:
            _set_cols(run, details=json.dumps(details, ensure_ascii=False))

    def _drops_while_running(self, automation_id: str) -> bool:
        """Run mode single and a run is going."""
        from src.automations import run_modes
        if not run_modes.is_running(self, automation_id):
            return False
        from core.database import SessionLocal, Automation
        with SessionLocal() as db:
            automation = db.query(Automation).filter(Automation.id == automation_id).first()
            return automation is not None and run_modes.run_mode(automation) == "single"

    async def stop_for_restart(self, automation_id: str, reason: str = "Restarted: a newer trigger arrived") -> bool:
        """Run mode restart (and the overnight queue yielding): stop the run going (Stop path) with ``reason`` and wait
        for its clean-up."""
        from src.constants import AUTOMATION_RESTART_WAIT_SECONDS
        handle = self._automation_handles.get(automation_id)
        if handle is None or handle.done() or handle is asyncio.current_task():
            return False
        self._attr("_stop_reasons", dict)[automation_id] = reason
        if not handle.cancelling():
            handle.cancel()
        await asyncio.wait({handle}, timeout=AUTOMATION_RESTART_WAIT_SECONDS)
        if not handle.done():
            logger.warning("Automation %s: the stopped run is still cleaning up; the new trigger waits", automation_id)
        return True

    def _settle_trigger_payload(self, automation, *, consume: bool) -> None:
        """Drop handled items at run end; unshown owe follow-up."""
        automation_id = getattr(automation, "id", None)
        taken = self._attr("_payload_taken", dict).pop(automation_id, None)
        unshown = self._attr("_payload_unshown", dict).pop(automation_id, 0)
        if not consume:
            return
        if taken:
            from src.automations import trigger_payload as _tp
            _tp.consume_ids(automation, taken)
        if unshown and getattr(automation, "trigger_payload", None):
            _set_cols(automation, pending_trigger=int(getattr(automation, "pending_trigger", 0) or 0) + 1)

    def _schedule_follow_up(self, automation) -> None:
        """One follow-up for triggers during run; AUTOMATION_FOLLOWUP_MAX_PER_HOUR cap."""
        from src.automations import run_modes
        if run_modes.rearm(automation):
            return
        if ((getattr(automation, "trigger_type", None) or "schedule") not in ("webhook", "event")
                or (getattr(automation, "status", None) or "active") != "active"
                or int(getattr(automation, "pending_trigger", 0) or 0) <= 0):
            return
        from src.constants import AUTOMATION_FOLLOWUP_MAX_PER_HOUR
        now = time.monotonic()
        times = [t for t in self._attr("_follow_ups", dict).get(automation.id, []) if now - t < 3600]
        delay = 0.0
        if len(times) >= AUTOMATION_FOLLOWUP_MAX_PER_HOUR:
            delay = max(1.0, 3600 - (now - times[-AUTOMATION_FOLLOWUP_MAX_PER_HOUR]))
            logger.warning("Automation '%s': %d follow-up runs this hour; next one in %.0f min",
                           getattr(automation, "name", automation.id), len(times), delay / 60)
        times.append(now + delay)
        self._attr("_follow_ups", dict)[automation.id] = times
        _set_cols(automation, pending_trigger=0)
        automation.next_run = _sched._utcnow() + timedelta(seconds=delay)

    @staticmethod
    def _run_monitor_check(automation, run_info: dict, source: str) -> None:
        """Note automation's change check for this run."""
        from src.automations import monitor as automation_monitor
        cfg = automation_monitor.config_of(automation)
        if cfg:
            run_info["monitor"] = {"pending": {"cfg": cfg, "state": automation_monitor.state_of(automation),
                                               "automation": automation if cfg.get("kind") == "script" else None},
                                   "label": automation_monitor.describe(cfg),
                                   "raw": getattr(automation, "monitor_json", None)}

    @staticmethod
    def _save_monitor_state(db, automation_id, mon: dict) -> bool:
        """Store baseline only if check config unchanged."""
        from sqlalchemy import update
        from core.database import Automation
        try:
            res = db.execute(update(Automation)
                             .where(Automation.id == automation_id)
                             .where(Automation.monitor_json == mon.get("raw"))
                             .values(monitor_state=mon["state"]))
            db.commit()
            return bool(getattr(res, "rowcount", 0))
        except Exception:
            logger.warning("Automation %s: change-check baseline not saved", automation_id, exc_info=True)
            try:
                db.rollback()
            except Exception:
                pass
            return False

    @staticmethod
    async def _monitor_result(pending: dict) -> dict:
        """Run check; failure fails run (normal error path)."""
        from src.automations import monitor as automation_monitor
        cfg, prev = pending["cfg"], pending.get("state") or {}
        actions = None
        if cfg.get("kind") == "script":
            from src.automations import script_check
            result, actions = await script_check.run(
                pending.get("automation"), cfg, **({"allow_empty": True} if automation_monitor.raw_mode(cfg) else {}))
        else:
            result = await automation_monitor.run_check(cfg)
        out = {"cfg": cfg, "old": prev.get("value") if prev.get("hash") else None,
               "new": result.value, "unchanged": prev.get("hash") == result.hash,
               "state": automation_monitor.new_state(result)}
        if actions is not None:
            out["check_actions"] = len(actions)
        return out

    def _trigger_context(self, automation) -> dict | None:
        """run's trigger data as untrusted context message."""
        try:
            from src.automations import trigger_payload as _tp
            items = self._attr("_payload_items", dict).get(getattr(automation, "id", None))
            if items is None:
                items = self._take_trigger_payload(automation)
            if not items:
                return None
            pending = self._attr("_payload_unshown", dict).get(getattr(automation, "id", None), 0)
            return _tp.context_message(items, pending=pending)
        except Exception:
            logger.warning("Automation '%s': trigger data unavailable", getattr(automation, "name", "?"), exc_info=True)
            return None

    @staticmethod
    def _model_wait_mode(source: str, automation_id: str | None = None) -> str:
        """local-model wait mode. Requested runs never wait; nor does a run the overnight queue started while idle when
        it may load its model (``overnight_allow_model_swap``)."""
        if source in _GATE_FREE_SOURCES:
            return "never"
        if automation_id:
            from src.overnight.automations import may_swap
            if may_swap(automation_id):
                return "never"
        try:
            from src.automations.run_gate import foreground_policy
            policy = foreground_policy()
        except Exception:
            policy = "smart"
        return {"alongside": "queue", "smart": "slots", "delay": "wait"}.get(policy, "cancel")

    def _note_model_wait(self, automation_id: str, run_id: str, reason: str | None) -> None:
        """Model call started / stopped waiting."""
        waiting = self._attr("_waiting_model", dict)
        if reason:
            waiting[automation_id] = reason
        else:
            waiting.pop(automation_id, None)
        from .context import _RUN_INFO
        from .watchdog import note_model_wait
        info = _RUN_INFO.get()
        if isinstance(info, dict) and info.get("run_id") == run_id:
            note_model_wait(info, bool(reason))

        def _persist():
            try:
                from core.database import SessionLocal, AutomationRun
                with SessionLocal() as db:
                    run = db.query(AutomationRun).filter(AutomationRun.id == run_id).first()
                    if run is not None and run.status == "running":
                        _set_cols(run, waiting_reason=reason or None)
                        db.commit()
            except Exception:
                logger.debug("waiting reason not saved", exc_info=True)
        from core.off_loop import fire
        fire(_persist)

    WAITING_REASON_TEXT = {"foreground": "waiting for the model: you're using Outis"}

    def waiting_reason(self, automation_id: str) -> str | None:
        """user-facing wait reason, None if not waiting."""
        reason = self._attr("_waiting_model", dict).get(automation_id)
        if not reason:
            return None
        return self.WAITING_REASON_TEXT.get(reason, reason)

    @staticmethod
    def _automation_trigger_type(automation_id: str) -> str | None:
        from core.database import SessionLocal, Automation
        with SessionLocal() as db:
            row = db.query(Automation.trigger_type).filter(Automation.id == automation_id).first()
            return (row[0] or "schedule") if row else None

    @staticmethod
    def _automation_is_draft(automation_id: str) -> bool:
        from core.database import SessionLocal, Automation
        col = getattr(Automation, "is_draft", None)
        if col is None:
            return False
        with SessionLocal() as db:
            row = db.query(col).filter(Automation.id == automation_id).first()
            return bool(row and row[0])

    def is_busy(self, automation_id: str) -> bool:
        """Automation running or queued."""
        return automation_id in (getattr(self, "_executing", None) or set())

    @staticmethod
    def note_pending_trigger(automation_id: str) -> None:
        """Trigger while busy: owe follow-up (see _schedule_follow_up)."""
        from core.database import SessionLocal, Automation
        with SessionLocal() as db:
            try:
                automation = db.query(Automation).filter(Automation.id == automation_id).first()
                if automation is not None:
                    _set_cols(automation, pending_trigger=int(getattr(automation, "pending_trigger", 0) or 0) + 1)
                    db.commit()
            except Exception:
                logger.debug("could not note a pending trigger for %s", automation_id, exc_info=True)

    @staticmethod
    def paused() -> bool:
        """All automations paused (automation_pause_all)."""
        return _sched._pause_all()

    @staticmethod
    def _make_due(automation_id: str, held: bool = False) -> None:
        """next_run = now for automation held at gate / pause-all."""
        from core.database import SessionLocal, Automation
        with SessionLocal() as db:
            try:
                automation = db.query(Automation).filter(Automation.id == automation_id).first()
                if automation and automation.status == "active":
                    changed = False
                    if automation.next_run is None or automation.next_run > _sched._utcnow():
                        automation.next_run = _sched._utcnow()
                        changed = True
                    if held:
                        _set_cols(automation, pending_trigger=int(getattr(automation, "pending_trigger", 0) or 0) + 1)
                        changed = True
                    if changed:
                        db.commit()
            except Exception:
                logger.debug("could not leave chained automation %s due", automation_id, exc_info=True)

    async def _gate_decision_for(self, automation_id: str) -> dict:
        from core.database import SessionLocal, Automation
        with SessionLocal() as db:
            automation = db.query(Automation).filter(Automation.id == automation_id).first()
            if not automation:
                return {"start": True}
            return await self._gate_decision(db, automation)

    async def preempt_for_foreground(self, *, reason: str = "Outis became active") -> int:
        """Foreground activity effect; only "cancel" policy stops runs."""
        from src.automations.run_gate import foreground_policy
        if foreground_policy() != "cancel":
            return 0
        return await self.stop_automations_for_foreground(reason=reason)


    def live_state(self, automation_id: str, held: dict | None = None) -> str:
        """"running" | "queued" | "waiting_idle" | "held" | "idle".

        ``held`` = pre-read held_calls.snapshot()."""
        if automation_id in self._attr("_running_now", set):
            return "running"
        if automation_id in (getattr(self, "_executing", None) or set()):
            return "queued"
        if automation_id in self._attr("_deferred_since", dict):
            return "waiting_idle"
        try:
            if held is not None:
                if held.get(str(automation_id)):
                    return "held"
            else:
                from src.automations import held_calls
                if held_calls.get(automation_id):
                    return "held"
        except Exception:
            pass
        return "idle"

    async def gate_status(self, owner: str | None = None) -> dict:
        """Foreground policy and model-slot picture for idle-state.

        ``owner`` = whose Background tasks endpoint to probe."""
        from src.automations import run_gate
        from src.models.interactive_gate import foreground_activity_reasons
        policy = run_gate.foreground_policy()
        endpoint = model = None
        try:
            from src.models.task_endpoint import resolve_task_endpoint
            endpoint, model = (await asyncio.to_thread(resolve_task_endpoint, None, None, None, owner=owner))[:2]
        except Exception:
            pass
        slots = await run_gate.probe_slots(endpoint, model)
        busy = run_gate.foreground_model_work() + self._model_running_count()
        if slots.get("busy") is not None:
            busy = max(busy, slots["busy"])
        return {
            "policy": policy,
            "reasons": list(foreground_activity_reasons()),
            "slots_total": slots.get("total"),
            "slots_busy": busy,
            "slots_source": slots.get("source"),
            "endpoint": endpoint,
            "max_wait_seconds": int(run_gate.max_wait_seconds()),
            "last_decision": dict(getattr(self, "_last_gate", None) or {}),
        }

    def schedule_continuation(self, automation_id: str, delay_seconds: int | float, notes: str = "",
                              done: bool = False) -> dict:
        """Automation carries notes to its later run.

        done=True clears continuation. Safe from automation's own loop.
        """
        from core.database import SessionLocal, Automation, AutomationRun
        from src.constants import (AUTOMATION_CONTINUATION_MIN_DELAY_SECONDS, AUTOMATION_DEFAULT_MAX_HOPS,
                                   AUTOMATION_STATE_JSON_MAX_BYTES)
        notes = str(notes or "")
        raw = notes.encode("utf-8")
        if len(raw) > AUTOMATION_STATE_JSON_MAX_BYTES:
            notes = raw[:AUTOMATION_STATE_JSON_MAX_BYTES].decode("utf-8", "ignore")
        running = automation_id in self._attr("_running_now", set)
        with SessionLocal() as db:
            automation = db.query(Automation).filter(Automation.id == automation_id).first()
            if not automation:
                return {"ok": False, "error": "Automation not found"}
            hop = int(getattr(automation, "hop_count", 0) or 0)
            max_hops = int(getattr(automation, "max_hops", None) or AUTOMATION_DEFAULT_MAX_HOPS)
            once = automation.schedule == "once" and (automation.trigger_type or "schedule") == "schedule"
            if done or hop >= max_hops:
                limit = not done
                _set_cols(automation, state_json=None, hop_count=0)
                if once:
                    automation.status = "completed"
                    automation.next_run = None
                else:
                    _advance_schedule(db, automation)
                note = ""
                if limit:
                    note = (f"\n\n[Hop limit reached ({hop}/{max_hops}); the automation stopped continuing.]"
                            + (f"\nNotes: {notes}" if notes else ""))
                    if not running:
                        now = _sched._utcnow()
                        db.add(_new_row(AutomationRun, id=str(uuid.uuid4()), automation_id=automation.id, started_at=now,
                                        finished_at=now, status="partial", result=note.strip(),
                                        error="hop limit reached", duration_ms=0))
                        self.add_notification(automation.name, "partial", automation.id, owner=automation.owner, body=note.strip())
                db.commit()
                if running:
                    self._attr("_continuations", dict)[automation_id] = {"done": True, "hop_limit": limit, "note": note}
                return {"ok": not limit, "done": True, "hop_limit_reached": limit,
                        "hop_count": hop, "max_hops": max_hops,
                        "status": automation.status,
                        "next_run": automation.next_run.isoformat() + "Z" if automation.next_run else None}
            delay = max(AUTOMATION_CONTINUATION_MIN_DELAY_SECONDS, int(delay_seconds or 0))
            when = (_sched._utcnow() + timedelta(seconds=delay)).replace(microsecond=0)
            _set_cols(automation, state_json=notes or None, hop_count=hop + 1)
            automation.next_run = when
            if automation.schedule == "once":
                automation.scheduled_date = when
            paused = automation.status == "paused"
            if automation.status in ("completed", "failed"):
                automation.status = "active"
            db.commit()
            if running:
                self._attr("_continuations", dict)[automation_id] = {"done": False}
            return {"ok": True, "done": False, "hop_count": hop + 1, "max_hops": max_hops,
                    "delay_seconds": delay, "next_run": when.isoformat() + "Z",
                    **({"paused": True} if paused else {})}

    async def stop_automation(self, automation_id: str) -> bool:
        """Cancel running/queued automation, mark run aborted."""
        handle = self._automation_handles.get(automation_id)
        stopped = False
        if handle and not handle.done():
            # second cancel would interrupt first's DB cleanup
            if not handle.cancelling():
                handle.cancel()
            stopped = True
        async with self._executing_guard():
            if automation_id in self._executing:
                self._executing.discard(automation_id)
                stopped = True

        stopped = await asyncio.to_thread(self._mark_run_aborted, automation_id) or stopped
        return stopped

    async def stop_automations_for_foreground(self, *, reason: str = "Outis became active") -> int:
        """Cancel all in-process automation runs: user is active."""
        async with self._executing_guard():
            automation_ids = list(self._executing)
        stopped = 0
        for automation_id in automation_ids:
            handle = self._automation_handles.get(automation_id)
            if handle and not handle.done():
                if not handle.cancelling():
                    handle.cancel()
                stopped += 1
        # cancel before persistence: SQLite must not stall loop
        for automation_id in automation_ids:
            if await asyncio.to_thread(self._mark_run_aborted, automation_id):
                stopped += 1
        if stopped:
            logger.info("Stopped %d automation run(s): %s", stopped, reason)
        return stopped
