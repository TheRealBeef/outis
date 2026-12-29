"""Always-on monitor: a finished background job continues its chat.

The result becomes a due wakeup of the chat (``wakeups.add_job_result``): pause, run count, progress review,
rights and prompt are those of every other continuation. ``mark_followed_up()`` once the row is stored.
"""

from __future__ import annotations

import asyncio
import logging
from enum import Enum, auto

from src.sandbox import bg_jobs

logger = logging.getLogger(__name__)

_monitor_task = None
_WAKE: dict = {}
POLL_INTERVAL_S = 5
RESULT_NOTE = ("Background job {id} finished; its output follows. Continue the task using it. Don't repeat work that's "
               "already done. If the task is now complete, give the user the final result.")


class FollowupResult(Enum):
    RETRYABLE_LATER = auto()
    COMPLETED = auto()
    TERMINAL_UNFOLLOWABLE = auto()


def _settle_launch_effect(resource, rec):
    """Settle job against durable launch claim. Best effort, never blocks."""
    try:
        from src.tools.runtime.effect_adapters import settle_background_job
        from src.tools.impl.bg_job_tools import job_lifecycle_facts
        settle_background_job(resource, job_lifecycle_facts(rec))
    except Exception as error:  # noqa: BLE001
        logger.warning("bg-followup: effect settlement for %s was not recorded: %s", rec.get("id"), error)


async def _run_followup(rec: dict) -> FollowupResult:
    """Hand over only an exactly linked result; distinguish retry from terminal."""
    from src.agent.ai_interaction import get_session_manager

    sm = get_session_manager()
    if not sm:
        return FollowupResult.RETRYABLE_LATER
    sess = sm.get_session(rec["session_id"])
    if not sess:
        logger.info("bg-followup: session %s gone for job %s — skipping", rec.get("session_id"), rec.get("id"))
        from src.tools.runtime.process_resources import job_from_record, validate_job
        try:
            resource = job_from_record(rec)
            validate_job(resource)
        except (ValueError, TypeError, OSError, RuntimeError):
            pass
        else:
            _settle_launch_effect(resource, rec)
        return FollowupResult.TERMINAL_UNFOLLOWABLE

    from src.tools.runtime.authority import restore_background_authority
    authority = restore_background_authority(
        rec["id"], owner=getattr(sess, "owner", None), session_id=sess.id)
    # Linkage only, never chat name.
    from src.tools.runtime.process_resources import job_from_record, validate_job
    try:
        resource = job_from_record(rec)
        validate_job(resource)
        _settle_launch_effect(resource, rec)
        if not authority.grants or (resource.owner, resource.thread_id, resource.request_id) != (
                str(getattr(sess, "owner", None) or "").strip().casefold(), sess.id, authority.request_id):
            return FollowupResult.TERMINAL_UNFOLLOWABLE
    except (ValueError, TypeError, OSError, RuntimeError):
        return FollowupResult.TERMINAL_UNFOLLOWABLE
    from src.agent import wakeups
    await asyncio.to_thread(lambda: wakeups.add_job_result(
        sess.id, getattr(sess, "owner", None), rec["id"], note=RESULT_NOTE.format(id=rec["id"]),
        result=bg_jobs.result_text(rec), authority=authority))
    logger.info("bg-followup: job %s continues session %s", rec["id"], sess.id)
    return FollowupResult.COMPLETED


async def _process_followup(rec):
    outcome = await _run_followup(rec)
    if outcome is FollowupResult.COMPLETED:
        from src.tools.runtime.process_resources import job_from_record
        bg_jobs.mark_followed_up(rec["id"], expected=job_from_record(rec))
    elif outcome is FollowupResult.TERMINAL_UNFOLLOWABLE:
        if not bg_jobs.mark_unfollowable(rec["id"], expected_record=rec):
            return FollowupResult.RETRYABLE_LATER
        logger.warning("bg-followup: job %s has no valid continuation linkage; retired from pending", rec.get("id"))
    if outcome is FollowupResult.TERMINAL_UNFOLLOWABLE:
        _wake_job_triggers(rec)
    return outcome


def _wake_job_triggers(rec) -> None:
    """No result to hand over: chat's `job:<id>` wakeups due now. Best effort."""
    try:
        from src.agent import wakeups
        if not wakeups.trigger(str(rec.get("session_id") or ""), "job", str(rec.get("id") or "")):
            wakeups.kick()
    except Exception as error:  # noqa: BLE001
        logger.debug("bg-followup: wakeup trigger for %s failed: %s", rec.get("id"), error)


WAKE_CHANNEL = "bg_jobs"


def _wake_local() -> None:
    held = _WAKE.get("held")
    if held is None:
        return
    try:
        held[0].call_soon_threadsafe(held[1].set)
    except RuntimeError:
        pass


def kick() -> None:
    """A job started; poll again now (any thread; other processes through core.wake_signal)."""
    _wake_local()
    from core import wake_signal
    wake_signal.notify(WAKE_CHANNEL)


async def _loop():
    from src.constants import BG_MONITOR_IDLE_POLL_SECONDS
    wake = asyncio.Event()
    _WAKE["held"] = (asyncio.get_running_loop(), wake)
    from core import wake_signal
    wake_signal.subscribe(WAKE_CHANNEL, _wake_local)
    while True:
        busy = True
        try:
            pending, running = bg_jobs.followup_scan()
            busy = bool(pending) or running
            for rec in pending:
                try:
                    await _process_followup(rec)
                except Exception as e:
                    logger.warning("bg-followup failed for %s (will retry): %s", rec.get("id"), e)
        except Exception as e:
            logger.warning("bg-monitor tick error: %s", e)
        try:
            await asyncio.wait_for(wake.wait(), timeout=POLL_INTERVAL_S if busy else BG_MONITOR_IDLE_POLL_SECONDS)
        except asyncio.TimeoutError:
            pass
        wake.clear()


def start_bg_monitor():
    """Idempotent; start always-on bg-job monitor."""
    global _monitor_task
    if _monitor_task and not _monitor_task.done():
        return _monitor_task
    _monitor_task = asyncio.create_task(_loop())
    logger.info("Background-job monitor started (poll %ds)", POLL_INTERVAL_S)
    return _monitor_task
