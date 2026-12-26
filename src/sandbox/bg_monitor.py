"""Always-on monitor: continue agent when bg job ends.

``mark_followed_up()`` only after agent run succeeds, so failures retry.
"""

from __future__ import annotations

import asyncio
import logging
from enum import Enum, auto

from src.sandbox import bg_jobs
from src.trust.prompt_security import untrusted_context_message

logger = logging.getLogger(__name__)

_monitor_task = None
_WAKE: dict = {}
_FOLLOWING: set = set()


def is_following_up(session_id) -> bool:
    return str(session_id or "") in _FOLLOWING
POLL_INTERVAL_S = 5
_FOLLOWUP_MAX_ROUNDS = 12


class FollowupResult(Enum):
    RETRYABLE_LATER = auto()
    COMPLETED = auto()
    TERMINAL_UNFOLLOWABLE = auto()


def _background_result_message(rec):
    inject = (
        f"[Background job {rec['id']} finished]\n\n"
        f"{bg_jobs.result_text(rec)}\n\n"
        "Continue the task using this output. Don't repeat work that's already done. "
        "If the task is now complete, give the user the final result."
    )
    return untrusted_context_message("background job output", inject)


def _settle_launch_effect(resource, rec):
    """Settle job against durable launch claim. Best effort, never blocks."""
    try:
        from src.tools.runtime.effect_adapters import settle_background_job
        from src.tools.impl.bg_job_tools import job_lifecycle_facts
        settle_background_job(resource, job_lifecycle_facts(rec))
    except Exception as error:  # noqa: BLE001
        logger.warning("bg-followup: effect settlement for %s was not recorded: %s", rec.get("id"), error)


def _followup_tools(sess, authority, messages):
    """follow-up tool set, built like chat turn's.

    Returns (turn contract | None, tool policy, disabled tools); TOOL CATALOG into ``messages``.
    """
    from src.tools.runtime.authority import runnable_tools
    from src.trust.policy import build_effective_tool_policy
    from src.trust.security import run_denied_tools
    from src.tools.turn_contract import canonical_tool, model_selection_contract
    owner = getattr(sess, "owner", None)
    from src.constants import AUTOMATION_RUN_ONLY_TOOLS
    denied = set(run_denied_tools(owner)) | set(AUTOMATION_RUN_ONLY_TOOLS)
    try:
        from src.tools.schemas import FUNCTION_TOOL_SCHEMAS
        schemas = [s for s in FUNCTION_TOOL_SCHEMAS if s["function"]["name"] != "host_shell"]
        if authority is not None and not authority.disable_mcp:
            from src.tools.utils import get_mcp_manager
            mgr = get_mcp_manager()
            if mgr:
                from src.agent.loop import _load_mcp_disabled_map
                schemas.extend(mgr.get_all_openai_schemas(_load_mcp_disabled_map()))
        runnable = runnable_tools(authority) if authority is not None else frozenset()
        denied |= {s["function"]["name"] for s in schemas
                   if canonical_tool(s["function"]["name"]) not in runnable}
        policy = build_effective_tool_policy(disabled_tools=denied)
        contract = model_selection_contract(schemas=schemas, policy=policy)
        from src.trust import chat_grants
        if chat_grants.enabled() and getattr(sess, "id", None):
            history = list(getattr(sess, "history", None) or [])
            contract.seed_chat_grants(chat_grants.effective(sess.id, history),
                                      scope={"session_id": str(sess.id),
                                             "anchor": chat_grants.turn_anchor(history)})
        from src.tools.request import catalog_text
        catalog = catalog_text(contract)
        if catalog:
            at = 0
            while at < len(messages) and (messages[at] or {}).get("role") == "system":
                at += 1
            messages.insert(at, {"role": "system", "content": catalog})
        return contract, policy, denied
    except Exception:  # noqa: BLE001
        logger.warning("bg-followup: tool contract not built; running without request_tools", exc_info=True)
        return None, build_effective_tool_policy(disabled_tools=denied), denied


async def _drain_agent(sess, messages, request_authority=None, *, turn_contract=None, tool_policy=None,
                       disabled_tools=None):
    """Run agent loop headless -> (final_prose, tool_events, flags).

    Flags ``failed`` / ``cut_off``.
    """
    from src.agent.loop import stream_agent_loop
    from core.sse import drain
    from src.tools.runtime.authority import RequestAuthority
    tool_events = []
    round_num = 1

    def on_event(ev) -> None:
        nonlocal round_num
        d = ev.payload
        if d is None or ev.is_error:
            return
        if d.get("type") == "agent_step":
            round_num = d.get("round", round_num)
        elif d.get("type") == "tool_output":
            tool_event = {
                "round": round_num,
                "tool": d.get("tool"),
                "command": d.get("command"),
                "output": d.get("output"),
                "exit_code": d.get("exit_code"),
            }
            if isinstance(d.get("ask_user"), dict):
                tool_event["ask_user"] = d["ask_user"]
            tool_events.append(tool_event)

    result = await drain(stream_agent_loop(
        sess.endpoint_url, sess.model, messages,
        headers=getattr(sess, "headers", None),
        context_length=getattr(sess, "context_length", 0) or 0,
        session_id=sess.id,
        max_rounds=_FOLLOWUP_MAX_ROUNDS,
        owner=getattr(sess, "owner", None),
        workspace=request_authority.workspace or None if request_authority is not None else None,
        request_authority=(request_authority or RequestAuthority.empty(
            owner=getattr(sess, "owner", None), session_id=sess.id)),
        turn_contract=turn_contract, tool_policy=tool_policy,
        disabled_tools=set(disabled_tools) if disabled_tools else None,
        review_source="bg followup",
    ), on_event=on_event)
    return result.text, tool_events, {"failed": result.failed, "cut_off": result.cut_off}


async def _run_followup(rec: dict) -> FollowupResult:
    """Continue only exactly linked result; distinguish retry from terminal."""
    from src.agent.ai_interaction import get_session_manager
    from core.models import ChatMessage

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

    try:
        from src.agent import runs as agent_runs
        if agent_runs.is_active(sess.id):
            logger.info("bg-followup: session %s busy (live turn) — deferring job %s", sess.id, rec.get("id"))
            return FollowupResult.RETRYABLE_LATER
    except Exception:
        pass

    from src.tools.runtime.authority import restore_background_authority
    from src.settings.store import get_setting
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
    if sess.id in _FOLLOWING:
        return FollowupResult.RETRYABLE_LATER
    _FOLLOWING.add(sess.id)
    try:
        return await _continue(sm, sess, rec, resource, authority, get_setting)
    finally:
        _FOLLOWING.discard(sess.id)


async def _continue(sm, sess, rec, resource, authority, get_setting) -> FollowupResult:
    from core.models import ChatMessage
    from src.tools.runtime.process_resources import validate_job
    context = await asyncio.to_thread(sess.get_context_messages)
    context.append(_background_result_message(rec))
    authority = authority.restrict(disabled_tools=get_setting("disabled_tools", []) or ())
    contract, policy, denied = _followup_tools(sess, authority, context)
    authority = authority.restrict(policy)
    full, tool_events, flags = await _drain_agent(sess, context, request_authority=authority,
                                                  turn_contract=contract, tool_policy=policy,
                                                  disabled_tools=denied)
    try:
        validate_job(resource)
    except (ValueError, TypeError, OSError, RuntimeError):
        return FollowupResult.TERMINAL_UNFOLLOWABLE

    metadata = {
        "tool_events": tool_events,
        "model": sess.model,
        "bg_job_id": rec["id"],
        "bg_result": bg_jobs.result_text(rec)[:4000],
    }
    if flags.get("failed"):
        message = " ".join(full.split()) or "The model provider returned no usable output."
        full = f"[Agent stopped: {message}]"
        metadata["failed"] = True
        metadata["failure"] = {"status": None, "message": message}
    elif flags.get("cut_off") and full.strip():
        full = f"{full.rstrip()}\n\n[Agent stopped: the model provider failed mid-answer]"
        metadata["cut_off"] = True
    sm.add_message(sess.id, ChatMessage("assistant", full, metadata=metadata))
    sm.save_sessions()
    logger.info("bg-followup: auto-continued session %s for job %s (%d chars, %d tools)",
                sess.id, rec["id"], len(full), len(tool_events))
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
    if outcome is not FollowupResult.RETRYABLE_LATER:
        _wake_job_triggers(rec)
    return outcome


def _wake_job_triggers(rec) -> None:
    """follow-up landed; chat's `job:<id>` wakeups due now. Best effort."""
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
