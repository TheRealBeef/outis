"""One automation run: dispatch, locked execution, retries, self-delete, run pruning."""

import asyncio
import json
import logging
import time
import uuid
from src.constants import AUTOMATION_DEFAULT_OUTPUT_TARGET, AUTOMATION_OWNER_TRASHED_RECHECK_SECONDS
from datetime import timedelta
from src.automations.action_policy import is_admin_only_automation_action
from src.automations import scheduler as _sched
from .context import (
    HOUSEKEEPING_STALL_ACTIONS,
    _ACTIVE_RUN_IDS,
    _GATE_FREE_SOURCES,
    _RETRYABLE_PARTIAL,
    _RUN_INFO,
    _alert_text,
    _chain_max_hops,
    _is_placeholder_answer,
    _json_obj_or_empty,
    _new_row,
    _partial_reason_text,
    _set_cols,
    run_delivery,
    run_open_link,
)
from .watchdog import (
    _research_timeout_seconds,
    _retries_enabled,
    _run_history_limit,
    _run_keep_days,
    _store_run_changes,
    _with_run_timeout,
    _with_run_watchdog,
    _with_stall_watchdog,
)
from .outcomes import (
    _advance_schedule,
    _automation_retry_policy,
    _held_approval_data,
    _note_run_health,
    is_infra_action,
)
from .tools import _marked_cut
from .defaults import HOUSEKEEPING_DEFAULTS, QUIET_NOOP_ACTIONS

logger = logging.getLogger(__name__)


def _sent_messages(run) -> bool:
    """The run sent the user a message (send_user)."""
    try:
        from src.automations import messages
        return bool(messages.messages_of(getattr(run, "details", None)))
    except Exception:
        return False


def _message_or_run_link(run, run_link: str) -> str:
    """An entry that carries the run's message opens that message (Messages), else the run."""
    try:
        from src.automations import messages
        return messages.message_link(getattr(run, "details", None)) or run_link
    except Exception:
        return run_link


def _run_pictures(run) -> list:
    """Messages with pictures: picture items the run's messages carry (send_user attach)."""
    try:
        from src.automations import messages
        return messages.run_pictures(getattr(run, "details", None))
    except Exception:
        return []


def _asks(run) -> str:
    """Questions in messages: "2 questions · " before the run's notification text."""
    try:
        from src.automations import messages
        n = messages.questions_count(getattr(run, "details", None))
    except Exception:
        n = 0
    return f"{n} question{'s' if n != 1 else ''} · " if n else ""


def _pictures_data(pictures, data=None):
    """Feed entry data with the pictures as clients draw them (app notification picture)."""
    if not pictures:
        return data
    from src.messages.attachments import card
    return {**(data or {}), "attachments": card(pictures)}


def _quiet_done(run, owner) -> bool:
    """Finished run sent the user no message (send_user) and source ``automation_done`` is off: its Inbox entry
    stays, no push / desktop notice."""
    if _sent_messages(run):
        return False
    try:
        from src.notify import notifications
        return not notifications.source_enabled("automation_done", owner=owner)
    except Exception:
        return False


def _owner_in_trash(owner) -> bool:
    """The automation's owner is a removed user still in the Trash (in-memory check)."""
    try:
        from src.data import trash
        return bool(owner) and trash.owner_in_trash(owner)
    except Exception:
        logger.debug("Owner Trash check failed", exc_info=True)
        return False


def _run_zone(automation):
    """run's zone = automation timezone, else the owner's stored zone (tools read times there)."""
    from src.settings.user_time import owner_zone_scope
    return owner_zone_scope(owner=getattr(automation, "owner", None), name=_sched.default_automation_timezone())


class _ExecuteMixin:
    """Runs one automation end to end."""

    async def _execute_automation(self, automation_id: str, *, bypass_model_slot: bool = False, release_executing: bool = True,
                            source: str = "schedule", run_id: str | None = None):
        from core.database import SessionLocal, AutomationRun
        current = asyncio.current_task()
        if current:
            self._automation_handles[automation_id] = current
        run_id = run_id or str(uuid.uuid4())
        with SessionLocal() as _q_db:
            try:
                run = AutomationRun(
                    id=run_id,
                    automation_id=automation_id,
                    started_at=_sched._utcnow(),
                    status="queued",
                    result="Queued — waiting for another automation's run to finish…",
                )
                _q_db.add(run)
                _q_db.commit()
            except Exception:
                logger.exception(f"Failed to create queued run row for automation {automation_id}")

        try:
            from src.automations.run_gate import foreground_policy
            gate = (foreground_policy() == "cancel" and source not in _GATE_FREE_SOURCES
                    and not bypass_model_slot)
        except Exception:
            gate = False
        try:
            if bypass_model_slot or not self._automation_needs_model_slot(automation_id):
                await self._execute_automation_locked(
                    automation_id,
                    run_id,
                    release_executing=release_executing,
                    gate_foreground=gate,
                    source=source,
                )
                return

            _slot_wait = time.monotonic()
            async with self._run_semaphore:
                from src.models import time_ledger as _tl
                _waited = time.monotonic() - _slot_wait
                _tl.record_wait("automation_slot", _tl.wall_ago(_waited), _waited)
                await self._execute_automation_locked(
                    automation_id,
                    run_id,
                    release_executing=release_executing,
                    gate_foreground=gate,
                    source=source,
                )
        except asyncio.CancelledError:
            # cancelled while queued: row never updated
            await asyncio.to_thread(self._mark_run_aborted, automation_id, run_id)
            await asyncio.to_thread(
                self._defer_immediately_due_automation, automation_id, delay=timedelta(minutes=15),
            )
            raise
        finally:
            handle = self._automation_handles.get(automation_id)
            if handle is current:
                self._automation_handles.pop(automation_id, None)
            if release_executing:
                async with self._executing_guard():
                    self._executing.discard(automation_id)

    def _defer_immediately_due_automation(self, automation_id: str, *, delay: timedelta):
        """Advance cancelled queued automation so it isn't re-dispatched each tick."""
        try:
            from core.database import SessionLocal, Automation
            with SessionLocal() as db:
                automation = db.query(Automation).filter(Automation.id == automation_id).first()
                if (
                    automation
                    and automation.status == "active"
                    and automation.next_run is not None
                    and automation.next_run <= _sched._utcnow()
                ):
                    automation.next_run = _sched._utcnow() + delay
                    db.commit()
        except Exception:
            logger.debug("Failed to defer cancelled queued automation %s", automation_id, exc_info=True)

    async def _execute_automation_locked(
        self,
        automation_id: str,
        run_id: str,
        *,
        release_executing: bool = True,
        gate_foreground: bool = True,
        source: str = "schedule",
    ):
        from core.database import SessionLocal, Automation, AutomationRun

        db = SessionLocal()
        started_mono = time.monotonic()
        run_hop = int(self._attr("_next_hop", dict).pop(automation_id, 0) or 0)
        self._attr("_run_hop", dict)[automation_id] = run_hop
        running_now = self._attr("_running_now", set)
        running_model = self._attr("_running_model", set)
        attempt = 1
        outcome_committed = finalized = False
        run_info: dict = {}
        try:
            automation = db.query(Automation).filter(Automation.id == automation_id).first()
            with_params = automation_id in self._attr("_run_params", dict)
            on_demand = with_params or source == "manual"
            if not automation or (automation.status != "active" and not (on_demand and automation.status == "paused")):
                # paused/deleted while queued: record, don't leave "queued"
                stale = db.query(AutomationRun).filter(AutomationRun.id == run_id).first()
                if stale and stale.status == "queued":
                    stale.status = "skipped"
                    stale.finished_at = _sched._utcnow()
                    stale.error = f"Automation no longer active (status={automation.status if automation else 'deleted'})"
                    db.commit()
                return

            if _owner_in_trash(automation.owner):
                db.query(AutomationRun).filter(AutomationRun.id == run_id,
                                               AutomationRun.status == "queued").delete(synchronize_session=False)
                if automation.next_run is not None and automation.next_run <= _sched._utcnow():
                    automation.next_run = _sched._utcnow() + timedelta(seconds=AUTOMATION_OWNER_TRASHED_RECHECK_SECONDS)
                db.commit()
                logger.info("Automation %s not run: its owner is in the Trash", automation_id)
                return

            if (
                is_admin_only_automation_action(automation.automation_type, automation.action)
                and not _sched.owner_has_admin_automation_privileges(automation.owner)
            ):
                msg = f"Action '{automation.action}' requires admin privileges"
                blocked = db.query(AutomationRun).filter(AutomationRun.id == run_id).first()
                if blocked:
                    blocked.status = "error"
                    blocked.result = msg
                    blocked.error = msg
                    blocked.finished_at = _sched._utcnow()
                automation.status = "paused"
                automation.next_run = None
                automation.last_run = _sched._utcnow()
                logger.warning(
                    "Paused admin-only automation %s for non-admin owner %r",
                    automation_id,
                    automation.owner,
                )
                db.commit()
                return

            output_target = getattr(automation, "output_target", None) or AUTOMATION_DEFAULT_OUTPUT_TARGET
            gate_passed = self._attr("_gate_passed", dict).pop(automation_id, None)

            if gate_foreground:
                fresh = gate_passed is not None and (gate_passed[1] or time.monotonic() - gate_passed[0] < 5)
                if not fresh:
                    waiting = db.query(AutomationRun).filter(AutomationRun.id == run_id).first()
                    if waiting and waiting.status == "queued":
                        waiting.result = "Queued — waiting for Outis to be idle…"
                        db.commit()
                    from src.models.interactive_gate import wait_for_interactive_quiet
                    from src.automations.run_gate import max_wait_seconds
                    _bound = max_wait_seconds()
                    try:
                        await asyncio.wait_for(wait_for_interactive_quiet(f"automation {automation.name}"),
                                               _bound if _bound > 0 else None)
                    except asyncio.TimeoutError:
                        logger.warning("Automation '%s' starting after %.0fs of waiting for idle", automation.name, _bound)

            attempt = 1 if source == "manual" else int(getattr(automation, "retry_attempt", 0) or 0) + 1

            run = db.query(AutomationRun).filter(AutomationRun.id == run_id).first()
            if run:
                run.status = "running"
                run.started_at = _sched._utcnow()
                run.result = "Starting…"
                _set_cols(run, attempt=attempt)
                db.commit()
            else:
                run = _new_row(AutomationRun, id=run_id, automation_id=automation.id, started_at=_sched._utcnow(),
                               status="running", result="Starting…", attempt=attempt)
                db.add(run)
                db.commit()
            started_mono = time.monotonic()
            running_now.add(automation_id)
            _ACTIVE_RUN_IDS[automation_id] = run_id
            continuation_before = (getattr(automation, "state_json", None), int(getattr(automation, "hop_count", 0) or 0))
            self._take_trigger_payload(automation, run=run)
            try:
                from src.automations import versions as _versions
                _set_cols(run, version=_versions.pin(db, automation))
            except Exception:
                logger.warning("Automation '%s': version not pinned", automation.name, exc_info=True)
            if int(getattr(automation, "pending_trigger", 0) or 0) and not self.is_dry_run(automation_id):
                _set_cols(automation, pending_trigger=0)
            db.commit()

            automation_type = automation.automation_type or "llm"
            if self._automation_needs_model(automation):
                running_model.add(automation_id)

            from src.automations.builtin_actions import AutomationDeferred, AutomationNoop, AutomationSkipped

            # reset so action automations don't inherit previous model
            self._last_run_model = None
            run_info = {"model": None, "automation_id": automation_id, "output_target": output_target, "changed": False,
                        "run_id": run_id, "warnings": [], "hop": run_hop,
                        # Refusals name automation
                        "automation_name": str(getattr(automation, "name", "") or ""),
                        # "Test (no changes)": read-only tools, never delivered
                        "dry_run": self.is_dry_run(automation_id),
                        "prompt_override": self.run_opts(automation_id).get("prompt") or None}
            info_token = _RUN_INFO.set(run_info)
            from core import run_steps
            steps_rec, steps_tokens = run_steps.enter(run_id)
            foreground_cancel = {"hit": False}
            foreground_monitor = None
            if gate_foreground:
                current_task = asyncio.current_task()

                async def _cancel_if_foreground_active():
                    await asyncio.sleep(0.1)
                    from src.models.interactive_gate import foreground_snapshot, has_new_foreground_activity
                    baseline = foreground_snapshot()
                    while True:
                        await asyncio.sleep(0.25)
                        if has_new_foreground_activity(baseline):
                            foreground_cancel["hit"] = True
                            logger.info("Automation '%s' interrupted because Outis became active", automation.name)
                            if current_task and not current_task.cancelling():
                                current_task.cancel()
                            return

                foreground_monitor = asyncio.create_task(_cancel_if_foreground_active())
            outcome, outcome_reason, tool_failures = "success", "", []
            steps = tokens = None
            server_check = []
            timeout = _sched._run_timeout_seconds()
            # Started run never pauses for foreground
            from src.models.interactive_gate import started_automation_run
            started_ctx = started_automation_run(model_wait=self._model_wait_mode(source, automation_id),
                                           on_wait=lambda reason: self._note_model_wait(automation_id, run_id, reason))
            from src.models.sharing import model_consumer
            share_ctx = model_consumer(None if source in _GATE_FREE_SOURCES else "automations")
            try:
                with started_ctx, share_ctx, _run_zone(automation):
                    if automation_type == "action":
                        action_run = self._execute_action(automation, run_id=run_id)
                        if (getattr(automation, "action", "") or "") in HOUSEKEEPING_STALL_ACTIONS:
                            result, success = await _with_stall_watchdog(action_run, run_info)
                        elif (getattr(automation, "action", "") or "") in self._MODEL_BACKED_ACTIONS:
                            result, success = await _with_run_timeout(action_run, timeout)
                        else:
                            result, success = await action_run
                        outcome = "success" if success else "error"
                    elif automation_type == "research":
                        result = await _with_run_timeout(self._execute_research_automation(automation, db),
                                                         _research_timeout_seconds())
                        if _is_placeholder_answer(result):
                            outcome, outcome_reason = "partial", "no_output"
                    else:
                        # LLM automation: agent loop for tools. Monitor check first; no change = no model run
                        # value untrusted
                        self._run_monitor_check(automation, run_info, source)
                        monitor_info = run_info.get("monitor")
                        if isinstance(monitor_info, dict) and "pending" in monitor_info:
                            monitor_info.update(await self._monitor_result(monitor_info.pop("pending")))
                            if monitor_info.get("unchanged") and source != "manual":
                                raise AutomationNoop(f"No change: {monitor_info.get('label')}")
                        from src.automations import monitor as _tm
                        raw = _tm.raw_mode(monitor_info.get("cfg")) if isinstance(monitor_info, dict) else ""
                        if raw:
                            result, run_info["delivery"] = _tm.raw_result(monitor_info)
                            run_info["raw_delivery"] = raw
                        else:
                            result, info = await _with_run_watchdog(self._run_llm_automation(automation, db), timeout,
                                                                    _sched._idle_timeout_seconds(), run_info)
                            outcome = info.get("outcome") or "success"
                            outcome_reason = info.get("reason") or ""
                            tool_failures = info.get("tool_failures") or []
                            steps, tokens = info.get("steps"), info.get("tokens")
                            server_check = info.get("server_check") or []
            except AutomationDeferred as defer:
                count = self._automation_defer_counts.get(automation_id, 0) + 1
                self._automation_defer_counts[automation_id] = count
                delay_seconds = int(getattr(defer, "delay_seconds", 20 * 60) or (20 * 60))
                if count > 2:
                    delay_seconds = max(delay_seconds, 40 * 60)
                when = _sched._utcnow() + timedelta(seconds=delay_seconds)
                logger.info(
                    "Automation '%s' deferred for %ss after %s quiet-window hit(s): %s",
                    automation.name, delay_seconds, count, defer,
                )
                run_obj = db.query(AutomationRun).filter(AutomationRun.id == run_id).first()
                if run_obj:
                    db.delete(run_obj)
                automation.next_run = when
                db.commit()
                return
            except asyncio.CancelledError:
                msg = (
                    "Paused because Outis became active"
                    if foreground_cancel.get("hit")
                    else self._attr("_stop_reasons", dict).pop(automation_id, None) or "Stopped by user"
                )
                logger.info("Automation '%s' %s", automation.name, msg)
                db.close()
                await asyncio.to_thread(
                    self._finish_cancelled_run, automation_id, run_id, msg,
                    bool(foreground_cancel.get('hit')), continuation_before, run_info,
                )
                steps_rec.close_open()
                await asyncio.to_thread(steps_rec.flush)
                return
            except AutomationNoop as noop:
                logger.info(f"Automation '{automation.name}' no-op: {noop}")
                if run_info.get("dry_run"):
                    self._finish_dry_run(db, run, started_mono, status="skipped", result=str(noop))
                    await asyncio.to_thread(steps_rec.flush)
                    finalized = True
                    return
                if (getattr(automation, "action", "") or "") in QUIET_NOOP_ACTIONS:
                    db.delete(run)
                    from src.constants import LIVE_QUIET_COMMIT as QUIET_COMMIT
                    db.info[QUIET_COMMIT] = True
                else:
                    run.status = "skipped"
                    run.result = str(noop)
                    run.finished_at = _sched._utcnow()
                    _set_cols(run, duration_ms=int((time.monotonic() - started_mono) * 1000))
                self._settle_trigger_payload(automation, consume=True)
                automation.last_run = _sched._utcnow()
                _trouble = (int(getattr(automation, "consecutive_failures", 0) or 0) > 0
                            or getattr(automation, "unreachable_since", None) is not None)
                _set_cols(automation, last_success_at=automation.last_run, consecutive_failures=0,
                          unreachable_since=None, mute_until_success=None)
                _advance_schedule(db, automation)
                _set_cols(automation, retry_attempt=0)
                db.commit()
                if (getattr(automation, "action", "") or "") not in QUIET_NOOP_ACTIONS:
                    await asyncio.to_thread(steps_rec.flush)
                self._prune_automation_runs(db, automation_id)
                if _trouble:
                    self._note_recovery(automation)
                finalized = True
                return
            except AutomationSkipped as skipped:
                logger.info("Automation '%s' skipped: %s", automation.name, skipped)
                self._finish_skipped(db, automation, run, skipped, attempt=attempt, source=source,
                                     started_mono=started_mono)
                await asyncio.to_thread(steps_rec.flush)
                finalized = True
                return
            finally:
                _RUN_INFO.reset(info_token)
                run_steps.leave(steps_rec, steps_tokens, flush=False)
                if foreground_monitor and not foreground_monitor.done():
                    foreground_monitor.cancel()
                    try:
                        await foreground_monitor
                    except asyncio.CancelledError:
                        pass

            # Work done; stop must not abort / re-run it rescind late cancel (Python >= 3.13)
            current = asyncio.current_task()
            if self._automation_handles.get(automation_id) is current:
                self._automation_handles.pop(automation_id, None)
            late_cancel = False
            if current is not None and current.cancelling():
                late_cancel = True
                while current.cancelling():
                    current.uncancel()

            # Failed only because a dependency was not reached (noted by its client) = skipped
            _unreached = run_info.get("unreachable") if outcome == "error" else None
            if isinstance(_unreached, dict) and not run_info.get("changed"):
                from src.automations.builtin_actions import AutomationUnreachable
                self._finish_skipped(db, automation, run, AutomationUnreachable(
                    str(_unreached.get("dependency") or "a service"), str(_unreached.get("detail") or "")),
                    attempt=attempt, source=source, started_mono=started_mono)
                steps_rec.close_open()
                await asyncio.to_thread(steps_rec.flush)
                finalized = True
                return

            _held_set = self._attr("_held_runs", set)
            _held = automation_id in _held_set
            _held_set.discard(automation_id)
            if _held:
                outcome = "needs_approval"
            run.status = outcome
            choice = run_delivery(run_info) if automation_type == "llm" else {"mode": "normal"}
            if choice["mode"] != "normal":
                _details = _json_obj_or_empty(getattr(run, "details", None))
                _details["delivery"] = choice["mode"]
                _set_cols(run, details=json.dumps(_details, ensure_ascii=False))
            _store_run_changes(run, run_info)
            run.result = str(result) if result is not None else ""
            if outcome == "error":
                run.error = (outcome_reason or run.result or "Automation failed")[:2000]
            elif outcome == "partial":
                run.error = _partial_reason_text(outcome_reason)
            from src.automations import messages as _automsg
            result = run.result = _automsg.settle_run(run, run_info, run.result, automation_type=automation_type,
                                                      outcome=outcome, quiet=choice["mode"] == "quiet")
            checks_failed = outcome == "partial" and outcome_reason == "checks_failed"
            if run_info.get("quality"):
                _details = _json_obj_or_empty(getattr(run, "details", None))
                _details["quality"] = run_info["quality"]
                _set_cols(run, details=json.dumps(_details, ensure_ascii=False))
                if checks_failed and run_info["quality"].get("failed"):
                    run.error = f"{run.error}: " + "; ".join(run_info["quality"]["failed"])[:1500]
            model_used = run_info.get("model") or getattr(self, "_last_run_model", None)
            if model_used:
                run.model = model_used
            if run_info.get("fallback_from") and run_info["fallback_from"] != model_used:
                _details = _json_obj_or_empty(getattr(run, "details", None))
                _details["fallback_from"] = str(run_info["fallback_from"])[:200]
                _set_cols(run, details=json.dumps(_details, ensure_ascii=False))
            _set_cols(run, tool_failures=json.dumps(tool_failures[:20]) if tool_failures else None)
            if run_info.get("warnings"):
                _set_cols(run, warnings=json.dumps(run_info["warnings"][:20]))
            _set_cols(run, waiting_reason=None)
            if tokens is not None:
                _set_cols(run, tokens_used=int(tokens))
            if outcome in ("error", "partial"):
                steps_rec.add("error" if outcome == "error" else "warn",
                              "Run failed" if outcome == "error" else "Partial result",
                              detail=outcome_reason or run.result, ok=False if outcome == "error" else None)
            for _w in (run_info.get("warnings") or [])[:20]:
                steps_rec.add("warn", _w if isinstance(_w, str) else (_w or {}).get("message") or str(_w))
            if steps is not None or steps_rec.items or steps_rec.dropped:
                steps_rec.pause()  # No timed write racing this one (it would drop rounds)
                _set_cols(run, steps=json.dumps(steps_rec.payload(steps), ensure_ascii=False))

            if run_info.get("dry_run"):
                self._finish_dry_run(db, run, started_mono)
                finalized = True
                return

            continuation = self._attr("_continuations", dict).pop(automation_id, None)
            if continuation and continuation.get("hop_limit"):
                result = f"{result or ''}{continuation.get('note') or ''}"
                run.result = result

            max_retries, delays = _automation_retry_policy(automation)
            retryable = outcome == "error" or (outcome == "partial" and outcome_reason in _RETRYABLE_PARTIAL)
            if automation_type == "action" and (getattr(automation, "action", "") or "") in HOUSEKEEPING_DEFAULTS:
                retryable = False
            will_retry = retryable and source != "manual" and attempt <= max_retries
            if will_retry:
                skip = self._retry_blocker(continuation, run_info)
                if skip:
                    will_retry = False
                    run.error = ((run.error or "") + f"\n{skip}").strip()

            db.commit()
            outcome_committed = True

            delivery = ""
            self._attr("_delivery_recs", dict)[automation_id] = {
                "job": run_info.get("changes_job") or f"run:{run_id}", "recs": []}
            try:
                if outcome == "success":
                    delivery = await self._deliver_safely(automation, result, db, model_used, choice=choice,
                                                          server_check=server_check)
                elif (outcome == "partial" and not will_retry and automation.output_target == "session"
                      and not checks_failed):
                    delivery = await self._deliver_safely(
                        automation, f"[Partial result: {_partial_reason_text(outcome_reason)}]\n\n{result}", db,
                        model_used, output_override="session", server_check=server_check)
            except asyncio.CancelledError:
                late_cancel = True
                delivery = "failed: stopped during delivery"
                try:
                    db.rollback()
                except Exception:
                    pass
            _set_cols(run, delivery_status=delivery or "")
            _drecs = (self._attr("_delivery_recs", dict).pop(automation_id, None) or {}).get("recs") or []
            if _drecs:
                from src.automations import run_changes as _run_changes
                _details = _json_obj_or_empty(getattr(run, "details", None))
                _details.setdefault("changes_job", run_info.get("changes_job") or f"run:{run_id}")
                if _run_changes.add_records(_details, _drecs):
                    _set_cols(run, details=json.dumps(_details, ensure_ascii=False))
            undelivered = (outcome == "success" and not late_cancel
                           and str(delivery or "").startswith("failed"))

            _mon = run_info.get("monitor") if isinstance(run_info, dict) else None
            if (outcome == "success" and not late_cancel and isinstance(_mon, dict)
                    and _mon.get("state") and not str(delivery or "").startswith("failed")):
                self._save_monitor_state(db, automation_id, _mon)

            run.finished_at = _sched._utcnow()
            _set_cols(run, duration_ms=int((time.monotonic() - started_mono) * 1000))

            from sqlalchemy.exc import InvalidRequestError
            from sqlalchemy.orm.exc import ObjectDeletedError
            try:
                db.refresh(automation)
            except (ObjectDeletedError, InvalidRequestError):
                db.commit()
                finalized = True
                logger.info("Automation %s was deleted while running", automation_id)
                return

            automation.last_run = _sched._utcnow()
            automation.run_count = (getattr(automation, "run_count", None) or 0) + 1
            _trouble = (int(getattr(automation, "consecutive_failures", 0) or 0) > 0
                        or getattr(automation, "unreachable_since", None) is not None)
            _note_run_health(automation, "undelivered" if undelivered else "check_failed" if checks_failed else outcome,
                             final=not will_retry)
            from src.automations import reported as _reported
            _reported.remember(automation, run_info)
            self._attr("_automation_defer_counts", dict).pop(automation_id, None)
            if will_retry:
                delay = delays[min(attempt - 1, len(delays) - 1)]
                automation.next_run = _sched._utcnow() + timedelta(minutes=delay)
                _set_cols(automation, retry_attempt=attempt)
                run.error = ((run.error or "") + f"\nRetrying in {delay} min (attempt {attempt + 1} of "
                             f"{max_retries + 1}).").strip()
                logger.info("Automation '%s' %s; retry %d/%d in %d min", automation.name, outcome, attempt, max_retries, delay)
            else:
                _set_cols(automation, retry_attempt=0)
                self._settle_trigger_payload(automation, consume=outcome != "needs_approval")
                if continuation is None:
                    _advance_schedule(db, automation, failed=outcome == "error")
                    if int(getattr(automation, "hop_count", 0) or 0) or getattr(automation, "state_json", None):
                        _set_cols(automation, hop_count=0, state_json=None)
                    self._schedule_follow_up(automation)

            db.commit()
            finalized = True
            self._prune_automation_runs(db, automation_id)
            logger.info(f"Automation '{automation.name}' finished: {outcome} (run {run_id}, attempt {attempt})")
            output = automation.output_target or AUTOMATION_DEFAULT_OUTPUT_TARGET
            should_notify = (
                (automation.automation_type or "llm") in {"llm", "research"}
                and getattr(automation, "notifications_enabled", True)
            )
            run_link = run_open_link(automation_id, run_id)
            if _held and getattr(automation, "notifications_enabled", True):
                _held_ev = _held_approval_data(automation)
                fid = self.add_notification(
                    automation.name, "needs_approval", automation_id, owner=automation.owner, body=run.result, open=run_link,
                    **({"kind": "approval", "data": _held_ev, "item_id": _held_ev["approval_id"]} if _held_ev else {}),
                )
                self._push_alert("approvals", f"Automation needs approval: {automation.name}",
                                 _alert_text(run.result, 600), owner=automation.owner, priority="high", tags="warning",
                                 feed_id=fid)
            elif will_retry:
                pass
            elif outcome == "error":
                self._notify_failure(automation, run.error or run.result, attempt, run_id=run_id)
            elif checks_failed:
                self._notify_failure(automation, run.error or run.result, attempt, run_id=run_id)
            elif undelivered:
                self._notify_failure(automation, f"The result was saved but not delivered: {delivery}", attempt,
                                     run_id=run_id, status="delivery_failed")
            elif is_infra_action(automation) and outcome in ("success", "partial"):
                pass
            elif output == "notification" and outcome == "success":
                _pics = _run_pictures(run)
                fid = self.add_notification(automation.name, run.status, automation_id, owner=automation.owner,
                                            body=_asks(run) + (run.result or ""), open=_message_or_run_link(run, run_link), data=_pictures_data(_pics))
                self._push_alert("automation_results", automation.name, _asks(run) + (run.result or "(no output)"),
                                 owner=automation.owner, priority="default", feed_id=fid, attachments=_pics)
            elif outcome == "partial" and getattr(automation, "notifications_enabled", True):
                _undel = f"\nNot delivered: {delivery[len('failed: '):]}" if delivery.startswith("failed") else ""
                self.add_notification(
                    automation.name, "partial", automation_id, owner=automation.owner,
                    body=f"Partial: {_partial_reason_text(outcome_reason)}{_undel}\n\n{run.result or ''}".strip(),
                    open=run_link,
                )
            elif should_notify:
                sent_as_message = (outcome == "success" and not delivery.startswith("failed")
                                   and (output == "app" or output.startswith("chat:")))
                silent = outcome == "success" and _quiet_done(run, automation.owner)
                said = _sent_messages(run)
                self.add_notification(automation.name, run.status, automation_id, owner=automation.owner,
                                      body=_asks(run) + (run.result or "") if said else None,
                                      open=_message_or_run_link(run, run_link) if said else run_link,
                                      app_auto=not sent_as_message and not silent,
                                      data=_pictures_data(_run_pictures(run) if said else [],
                                                          {"silent": True} if silent else None))
            if outcome == "success" and not undelivered and _trouble:
                self._note_recovery(automation)

            if run.status == "success" and not undelivered and automation.then_automation_id and not late_cancel:
                chain_id = automation.then_automation_id
                chain_automation = db.query(Automation).filter(Automation.id == chain_id).first()
                if not chain_automation or chain_automation.owner != automation.owner:
                    logger.warning(
                        "Skipping chain from %r: target automation %s is missing or not owned by %r",
                        automation.name, chain_id, automation.owner,
                    )
                elif run_hop + 1 > _chain_max_hops():
                    logger.warning("Skipping chain from %r: %d automation-to-automation hops reached",
                                   automation.name, _chain_max_hops())
                elif not self._has_chain_cycle(db, chain_id, owner=automation.owner):
                    logger.info(f"Chaining: '{automation.name}' → automation {chain_id}")
                    self._spawn(self._run_chained(chain_id, hop=run_hop + 1))
                else:
                    logger.warning(f"Skipping chain from '{automation.name}': cycle detected")

        except Exception as exec_exc:
            logger.exception(f"Automation {automation_id} execution error")
            if finalized:
                return
            err_text = f"{type(exec_exc).__name__}: {exec_exc}"
            if self.is_dry_run(automation_id):
                self._fail_dry_run(db, run_id, err_text, started_mono)
                return
            try:
                try:
                    db.rollback()
                except Exception:
                    pass
                retrying = False
                automation_name = automation_owner = None
                notify_automation = None
                run_obj = db.query(AutomationRun).filter(AutomationRun.id == run_id).first()
                committed_status = (run_obj.status if (run_obj is not None and outcome_committed) else None)
                if run_obj and run_obj.status in ("running", "queued") or (
                        run_obj and not outcome_committed and run_obj.status == "success"):
                    run_obj.status = "error"
                    run_obj.error = err_text[:2000]
                    run_obj.finished_at = _sched._utcnow()
                    _set_cols(run_obj, duration_ms=int((time.monotonic() - started_mono) * 1000))
                elif run_obj and run_obj.finished_at is None:
                    run_obj.finished_at = _sched._utcnow()
                if run_obj is not None and not outcome_committed:
                    _store_run_changes(run_obj, run_info)
                automation_obj = db.query(Automation).filter(Automation.id == automation_id).first()
                if automation_obj:
                    automation_name, automation_owner = automation_obj.name, automation_obj.owner
                    automation_obj.last_run = _sched._utcnow()
                    continuation = self._attr("_continuations", dict).pop(automation_id, None)
                    if continuation and continuation.get("hop_limit") and run_obj is not None:
                        # hop-limit notes not lost on failure
                        run_obj.result = f"{run_obj.result or ''}{continuation.get('note') or ''}".strip()
                        err_text = f"{err_text}{continuation.get('note') or ''}"
                        notify_automation = automation_obj
                    max_retries, delays = _automation_retry_policy(automation_obj)
                    housekeeping = ((getattr(automation_obj, "automation_type", None) or "llm") == "action"
                                    and (getattr(automation_obj, "action", None) or "") in HOUSEKEEPING_DEFAULTS)
                    can_retry = (not outcome_committed and source != "manual" and not housekeeping
                                 and attempt <= max_retries)
                    skip = self._retry_blocker(continuation, run_info) if can_retry else ""
                    if continuation is not None:
                        _set_cols(automation_obj, retry_attempt=0)
                    elif can_retry and not skip:
                        delay = delays[min(attempt - 1, len(delays) - 1)]
                        automation_obj.next_run = _sched._utcnow() + timedelta(minutes=delay)
                        _set_cols(automation_obj, retry_attempt=attempt)
                        retrying = True
                        if run_obj is not None:
                            run_obj.error = (err_text[:1900] + f"\nRetrying in {delay} min (attempt {attempt + 1} "
                                             f"of {max_retries + 1}).")
                    else:
                        self._settle_trigger_payload(automation_obj, consume=committed_status != "needs_approval")
                        if skip and run_obj is not None:
                            run_obj.error = (err_text[:1900] + f"\n{skip}")
                        try:
                            _advance_schedule(db, automation_obj, failed=not outcome_committed)
                        except Exception:
                            pass
                        _set_cols(automation_obj, retry_attempt=0, hop_count=0, state_json=None)
                        if not outcome_committed:
                            notify_automation = automation_obj
                        elif committed_status in ("error", "partial", "needs_approval"):
                            notify_automation = automation_obj
                    if not outcome_committed:
                        _note_run_health(automation_obj, "error", final=not retrying)
                try:
                    db.commit()
                    self._prune_automation_runs(db, automation_id)
                except Exception as commit_err:
                    logger.warning("Automation %s error-path commit failed: %s — falling back", automation_id, commit_err)
                    try:
                        db.rollback()
                    except Exception:
                        pass
                    from datetime import timedelta as _td
                    with SessionLocal() as _recover_db:
                        try:
                            _r = _recover_db.query(AutomationRun).filter(AutomationRun.id == run_id).first()
                            if _r and _r.status in ("running", "queued"):
                                _r.status = "aborted"
                                from src.trust.authority_messages import run_error_text
                                _r.error = _marked_cut(run_error_text("commit_failed", commit_err), 4000)
                                _r.finished_at = _sched._utcnow()
                            _t = _recover_db.query(Automation).filter(Automation.id == automation_id).first()
                            if _t:
                                _t.next_run = (_sched._utcnow() + _td(minutes=5)
                                               if (_t.trigger_type or "schedule") == "schedule" else None)
                                _t.last_run = _sched._utcnow()
                            _recover_db.commit()
                        except Exception as recover_err:
                            logger.error("Automation %s recovery commit ALSO failed: %s", automation_id, recover_err)
                if notify_automation is not None and not retrying:
                    if committed_status == "partial" and is_infra_action(notify_automation):
                        pass
                    elif committed_status in ("partial", "needs_approval"):
                        self.add_notification(automation_name, committed_status, automation_id, owner=automation_owner,
                                              body=(run_obj.result if run_obj is not None else None),
                                              open=run_open_link(automation_id, run_id))
                    else:
                        self._notify_failure(notify_automation, (run_obj.error if committed_status == "error"
                                                           and run_obj is not None and run_obj.error
                                                           else err_text), attempt,
                                             name=automation_name, owner=automation_owner, run_id=run_id)
            except Exception:
                logger.exception("Automation %s error-path failed unexpectedly", automation_id)
        finally:
            running_now.discard(automation_id)
            running_model.discard(automation_id)
            # per-run state never outlives run
            self._attr("_continuations", dict).pop(automation_id, None)
            self._attr("_held_runs", set).discard(automation_id)
            self._attr("_delivery_recs", dict).pop(automation_id, None)
            self._attr("_payload_taken", dict).pop(automation_id, None)
            self._attr("_payload_items", dict).pop(automation_id, None)
            self._attr("_payload_unshown", dict).pop(automation_id, None)
            self._attr("_waiting_model", dict).pop(automation_id, None)
            self._attr("_run_params", dict).pop(automation_id, None)
            self._attr("_run_opts", dict).pop(automation_id, None)
            self._attr("_stop_reasons", dict).pop(automation_id, None)
            if _ACTIVE_RUN_IDS.get(automation_id) == run_id:
                _ACTIVE_RUN_IDS.pop(automation_id, None)
            db.close()
            handle = self._automation_handles.get(automation_id)
            if handle is asyncio.current_task():
                self._automation_handles.pop(automation_id, None)
            self.finish_self_delete(automation_id)
            if release_executing:
                async with self._executing_guard():
                    self._executing.discard(automation_id)

    def finish_self_delete(self, automation_id: str) -> None:
        """Run deleted own automation; trash it now."""
        if automation_id not in self._attr("_self_deletes", set):
            return
        self._attr("_self_deletes", set).discard(automation_id)
        from core.database import SessionLocal, Automation
        from src.automations import automation_trash
        with SessionLocal() as db:
            try:
                automation = db.query(Automation).filter(Automation.id == automation_id).first()
                if automation is not None:
                    automation_trash.trash_automation(db, automation)
            except Exception:
                logger.exception("Automation %s: deferred self-delete failed", automation_id)

    def _finish_dry_run(self, db, run, started_mono: float, *, status: str | None = None,
                        result: str | None = None) -> None:
        """Dry run ends: the row only (never delivered; automation, queue, health untouched)."""
        if status:
            run.status = status
        if result is not None:
            run.result = result
        run.finished_at = _sched._utcnow()
        _set_cols(run, duration_ms=int((time.monotonic() - started_mono) * 1000), waiting_reason=None,
                  delivery_status="not delivered: dry run")
        db.commit()
        self._prune_automation_runs(db, run.automation_id)

    def _fail_dry_run(self, db, run_id: str, err_text: str, started_mono: float) -> None:
        """Dry run raised: error row only."""
        from core.database import AutomationRun
        try:
            db.rollback()
            run = db.query(AutomationRun).filter(AutomationRun.id == run_id).first()
            if run is not None:
                run.error = err_text[:2000]
                self._finish_dry_run(db, run, started_mono, status="error")
        except Exception:
            logger.exception("Dry run %s: error not recorded", run_id)

    def _finish_skipped(self, db, automation, run, skipped, *, attempt: int, source: str, started_mono: float):
        """``skipped`` row with the reason; streak and last good run untouched. A dependency not reached is tried again
        on the retry policy and alerts only when it stays unreached past
        AUTOMATION_UNREACHABLE_GRACE_MINUTES, or when no attempt is left inside that window."""
        if self.is_dry_run(automation.id):
            self._finish_dry_run(db, run, started_mono, status="skipped", result=str(skipped))
            return
        from src.automations.builtin_actions import AutomationUnreachable
        from src.constants import AUTOMATION_UNREACHABLE_GRACE_MINUTES
        now = _sched._utcnow()
        unreached = isinstance(skipped, AutomationUnreachable)
        run.status = "skipped"
        run.result = str(skipped)
        run.error = None
        run.finished_at = now
        _set_cols(run, duration_ms=int((time.monotonic() - started_mono) * 1000))
        automation.last_run = now
        retry_at = since = None
        if unreached:
            since = getattr(automation, "unreachable_since", None) or now
            _set_cols(automation, unreachable_since=since)
            max_retries, delays = _automation_retry_policy(automation)
            housekeeping = (getattr(automation, "action", "") or "") in HOUSEKEEPING_DEFAULTS
            if source != "manual" and not housekeeping and attempt <= max_retries and _retries_enabled():
                delay = delays[min(attempt - 1, len(delays) - 1)]
                retry_at = now + timedelta(minutes=delay)
                run.result += f"\nTrying again in {delay} min."
        if retry_at is not None:
            automation.next_run = retry_at
            _set_cols(automation, retry_attempt=attempt)
        else:
            _set_cols(automation, retry_attempt=0)
            self._settle_trigger_payload(automation, consume=True)
            _advance_schedule(db, automation)
        db.commit()
        self._prune_automation_runs(db, automation.id)
        if not unreached or source == "manual":
            return
        grace = timedelta(minutes=AUTOMATION_UNREACHABLE_GRACE_MINUTES)
        upcoming = retry_at or automation.next_run
        if now - since >= grace or upcoming is None or upcoming - since >= grace:
            from datetime import timezone as _tz
            from core.timefmt import label_dt
            when = label_dt(since.replace(tzinfo=_tz.utc), weekday=False)
            self._notify_failure(automation, f"{skipped.dependency} not reached since {when}"
                                 + (f": {skipped.detail}" if skipped.detail else ""), attempt,
                                 run_id=run.id, unreachable=True)

    @staticmethod
    def _retry_blocker(continuation, run_info) -> str:
        """Why retryable run isn't retried ("" = retry)."""
        if continuation is not None:
            return "Not retried: the run scheduled its own next step."
        if not _retries_enabled():
            return "Not retried: retries are turned off (Settings > Automations > Retry failed runs)."
        if (run_info or {}).get("uncertain_write"):
            return (f"Not retried: a call to {run_info['uncertain_write']} failed in a way that may still have "
                    "changed something (timeout or dropped connection); check before running it again.")
        if (run_info or {}).get("changed"):
            return "Not retried: the run already changed something (a tool call that writes succeeded)."
        return ""

    def _prune_automation_runs(self, db, automation_id: str) -> None:
        """Keep newest automation_run_history_limit runs per automation."""
        try:
            from core.database import AutomationRun
            limit = _run_history_limit()
            old = [row[0] for row in db.query(AutomationRun.id).filter(
                AutomationRun.automation_id == automation_id,
                AutomationRun.status.notin_(("queued", "running")),
            ).order_by(AutomationRun.started_at.desc()).offset(limit).all()]
            days = _run_keep_days()
            if days:
                cutoff = _sched._utcnow() - timedelta(days=days)
                old += [row[0] for row in db.query(AutomationRun.id).filter(
                    AutomationRun.automation_id == automation_id,
                    AutomationRun.status.notin_(("queued", "running")),
                    AutomationRun.started_at < cutoff,
                ).all() if row[0] not in old]
            if old:
                db.query(AutomationRun).filter(AutomationRun.id.in_(old)).delete(synchronize_session=False)
                db.commit()
        except Exception:
            logger.debug("automation run pruning failed for %s", automation_id, exc_info=True)
            try:
                db.rollback()
            except Exception:
                pass
