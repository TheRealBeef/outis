"""Run timeouts, progress / stall watchdog, research-run settings, run pruning and result records."""

import asyncio
import json
import logging
import threading
import time
from datetime import timedelta
from src.settings.read import setting, setting_bool, setting_int
from src.automations import scheduler as _sched
from .context import AutomationRunTimeout, _RUN_INFO, _json_obj_or_empty, _set_cols
from .outcomes import _tool_changed_something

logger = logging.getLogger(__name__)


def _run_timeout_seconds() -> int:
    """Hard cap per run. Up to 6 h, default 1 h."""
    from src.constants import AUTOMATION_RUN_HARD_CAP_MAX_SECONDS
    return setting_int("automation_run_timeout_seconds", 60, AUTOMATION_RUN_HARD_CAP_MAX_SECONDS)


def _idle_timeout_seconds() -> int:
    """no-progress seconds before stop (0 = hard cap only)."""
    value = setting_int("automation_idle_timeout_seconds")
    return 0 if value <= 0 else max(30, min(7200, value))


def _pause_all() -> bool:
    """"Pause all", or Reset data / import running."""
    from src.data import maintenance as data_maintenance
    return data_maintenance.active() or setting("automation_pause_all") is True


_clock = time.monotonic
_PROGRESS_LOCK = threading.Lock()


def note_run_progress(event: dict | None = None) -> None:
    """Run made progress; in-flight tool / model calls not stalls."""
    info = _RUN_INFO.get()
    if not isinstance(info, dict):
        return
    kind = event.get("type") if isinstance(event, dict) else None
    with _PROGRESS_LOCK:
        info["progress_at"] = _sched._clock()
        if kind == "tool_start":
            info["tools_inflight"] = int(info.get("tools_inflight") or 0) + 1
            info["inflight_tool"] = {"tool": str(event.get("tool") or event.get("name") or ""),
                                     "command": event.get("command") or ""}
        elif kind == "tool_output":
            info["tools_inflight"] = max(0, int(info.get("tools_inflight") or 0) - 1)
        elif kind == "model_start":
            info["calls_inflight"] = int(info.get("calls_inflight") or 0) + 1
        elif kind == "model_end":
            info["calls_inflight"] = max(0, int(info.get("calls_inflight") or 0) - 1)


def note_model_wait(info: dict, waiting: bool) -> None:
    """run's model call waits behind a chat / model swap (``waiting``) or stopped waiting."""
    with _PROGRESS_LOCK:
        info["model_wait"] = bool(waiting)
        info["progress_at"] = _sched._clock()


def _organise_stall_seconds() -> int:
    """no-progress seconds before a long housekeeping run stops (0 = never)."""
    from src.constants import ORGANISE_STALL_TIMEOUT_MIN
    value = setting_int("organise_stall_timeout_seconds")
    return 0 if value <= 0 else max(ORGANISE_STALL_TIMEOUT_MIN, min(86400, value))


def _stall_message(idle: float, limit: int) -> str:
    return (f"Run stopped: no progress for {int(idle)}s (Library & Wiki > Tidy > Advanced > Stop a Tidy run with no progress after: "
            f"{limit}s, organise_stall_timeout_seconds). What it applied keeps its Undo; run it again to continue "
            "where it left off.")


async def _with_stall_watchdog(awaitable, run_info: dict, *, poll_seconds=None):
    """Long housekeeping: no wall clock, stop after the stall timeout without progress.

    Progress = finished model call, card, cluster, batch, applied op. Safety cap only for a run that pings forever.
    """
    from src.constants import HOUSEKEEPING_RUN_SAFETY_CAP_SECONDS
    run_info["watchdog"] = True
    try:
        return await _with_run_watchdog(awaitable, HOUSEKEEPING_RUN_SAFETY_CAP_SECONDS, _sched._organise_stall_seconds(),
                                        run_info, setting_name="HOUSEKEEPING_RUN_SAFETY_CAP_SECONDS",
                                        poll_seconds=poll_seconds, stall_message=_stall_message)
    finally:
        run_info.pop("watchdog", None)


async def run_stall_guarded(awaitable, *, poll_seconds=None):
    """Organise work outside a watched run gets the stall rule; inside one, plain await."""
    info = _RUN_INFO.get()
    if isinstance(info, dict) and info.get("watchdog"):
        return await awaitable
    own = info if isinstance(info, dict) else {}
    token = None if own is info else _RUN_INFO.set(own)
    try:
        return await _with_stall_watchdog(awaitable, own, poll_seconds=poll_seconds)
    finally:
        if token is not None:
            _RUN_INFO.reset(token)


def _automation_research_spec(automation) -> dict:
    """Research spec for automation, ``questions=skip`` (unattended)."""
    from src.research.spec import ResearchSpec
    raw = getattr(automation, "research_spec", None)
    if isinstance(raw, str):
        try:
            raw = json.loads(raw) if raw.strip() else {}
        except (TypeError, ValueError):
            raw = {}
    raw = dict(raw) if isinstance(raw, dict) else {}
    raw["questions"] = "skip"
    presets = {}
    if raw.get("preset"):
        try:
            from src.research.spec import list_user_presets
            presets = list_user_presets(getattr(automation, "owner", None))
        except Exception:
            presets = {}
    return ResearchSpec.from_args(raw, user_presets=presets).to_dict()


def _research_project_runner():
    """Research runner or None (legacy path)."""
    try:
        from src.research import pipeline as research_pipeline
    except ImportError:
        return None
    return getattr(research_pipeline, "run_automation_research", None)


def _research_timeout_seconds() -> int:
    """Research capped by run timeout only; stall limit in runner."""
    return _sched._run_timeout_seconds()


def _retries_enabled() -> bool:
    """Global Retry failed runs setting."""
    return setting_bool("automation_retries_enabled")


def _run_keep_days() -> int:
    """automation_run_keep_days (0 = count only)."""
    return setting_int("automation_run_keep_days", 0, 3650)


def prune_old_runs(owner=None, *, days: int | None = None, db=None) -> int:
    """Delete finished runs older than days. Returns count."""
    from core.database import Automation, SessionLocal, AutomationRun
    days = _run_keep_days() if days is None else int(days)
    if days <= 0:
        return 0
    own = db is None
    db = db or SessionLocal()
    try:
        cutoff = _sched._utcnow() - timedelta(days=days)
        q = db.query(AutomationRun.id).filter(AutomationRun.status.notin_(("queued", "running")),
                                        AutomationRun.started_at < cutoff)
        if owner:
            q = q.join(Automation, AutomationRun.automation_id == Automation.id).filter(Automation.owner == owner)
        ids = [row[0] for row in q.all()]
        if ids:
            db.query(AutomationRun).filter(AutomationRun.id.in_(ids)).delete(synchronize_session=False)
            db.commit()
        return len(ids)
    except Exception:
        logger.debug("pruning old runs failed", exc_info=True)
        db.rollback()
        return 0
    finally:
        if own:
            db.close()


def _run_history_limit() -> int:
    return setting_int("automation_run_history_limit", 10, 5000)


async def _with_run_timeout(awaitable, seconds, setting_name="automation_run_timeout_seconds"):
    """Await with wall-clock limit; inner TimeoutError stays as is."""
    cm = None
    try:
        async with asyncio.timeout(seconds) as cm:
            return await awaitable
    except TimeoutError as exc:
        if cm is not None and cm.expired():
            raise AutomationRunTimeout(f"Run exceeded the {seconds}s time limit ({setting_name})") from exc
        raise


async def _with_run_watchdog(awaitable, hard_seconds, idle_seconds, run_info, *,
                             setting_name="automation_run_timeout_seconds", poll_seconds=None, stall_message=None):
    """Await with idle watchdog plus hard cap.

    run_info["progress_at"] must move every idle_seconds; 0 = wall-clock only.
    """
    if not idle_seconds or not isinstance(run_info, dict):
        return await _with_run_timeout(awaitable, hard_seconds, setting_name)
    from src.constants import AUTOMATION_TOOL_INFLIGHT_MAX_SECONDS, AUTOMATION_WATCHDOG_POLL_SECONDS
    poll = poll_seconds if poll_seconds is not None else max(
        0.01, min(AUTOMATION_WATCHDOG_POLL_SECONDS, idle_seconds / 20, hard_seconds / 20))
    start = _sched._clock()
    run_info["progress_at"] = start
    run_info["tools_inflight"] = 0
    run_info["calls_inflight"] = 0
    inner = asyncio.ensure_future(awaitable)

    async def _stop_inner():
        pending = run_info.get("inflight_tool") if int(run_info.get("tools_inflight") or 0) > 0 else None
        if isinstance(pending, dict) and pending.get("tool") and _tool_changed_something(dict(pending)):
            run_info["changed"] = True
            run_info["uncertain_write"] = pending["tool"]
            from src.automations import run_changes as _run_changes
            _run_changes.note_uncertain(run_info, pending["tool"])
        inner.cancel()
        # don't catch outer cancel: Stop stays stop
        await asyncio.wait({inner})
        if not inner.cancelled():
            inner.exception()

    try:
        while True:
            done, _ = await asyncio.wait({inner}, timeout=poll)
            if done:
                return inner.result()
            now = _sched._clock()
            if now - start >= hard_seconds:
                await _stop_inner()
                raise AutomationRunTimeout(f"Run exceeded the {hard_seconds}s time limit ({setting_name})")
            limit = idle_seconds
            if int(run_info.get("tools_inflight") or 0) > 0 or int(run_info.get("calls_inflight") or 0) > 0:
                limit = max(idle_seconds, AUTOMATION_TOOL_INFLIGHT_MAX_SECONDS)
            if run_info.get("model_wait"):
                run_info["progress_at"] = now
            idle = now - float(run_info.get("progress_at") or start)
            if idle >= limit:
                await _stop_inner()
                raise AutomationRunTimeout(
                    stall_message(idle, idle_seconds) if stall_message is not None else
                    f"Run stopped: no progress for {int(idle)}s (automation_idle_timeout_seconds = {idle_seconds})")
    except asyncio.CancelledError:
        await _stop_inner()
        raise


def _store_run_changes(run, run_info) -> None:
    """Run changes onto row details, however it ended."""
    if not isinstance(run_info, dict):
        return
    try:
        from src.automations import run_changes as _run_changes
        details = _json_obj_or_empty(getattr(run, "details", None))
        if _run_changes.store(details, run_info):
            _set_cols(run, details=json.dumps(details, ensure_ascii=False))
    except Exception:
        logger.debug("run changes not stored", exc_info=True)


def _save_result_record(run_id: str, action: str, result) -> None:
    """``details.record`` for built-ins that keep none."""
    try:
        from src.automations import builtin_actions
        from src.data import housekeeping_runs
        rec = builtin_actions.result_record(action, result)
        if rec is None:
            return
        from core.database import SessionLocal, AutomationRun
        with SessionLocal() as db:
            row = db.query(AutomationRun).filter(AutomationRun.id == run_id).first()
            if row is None or housekeeping_runs.record_of(row) is not None:
                return
        housekeeping_runs.save(run_id, rec)
    except Exception:
        logger.debug("built-in result record not saved", exc_info=True)
