"""Detached agent runs: stream survives SSE disconnect. In-memory only."""
import asyncio
import logging
import uuid
from typing import Any, AsyncGenerator, Callable, Dict, Optional

from core.sse import format_sse

logger = logging.getLogger(__name__)


class _Run:
    __slots__ = ("buffer", "subscribers", "status", "task", "evict_task", "run_id", "finish_requested", "finish_event",
                 "started_monotonic", "user_stopped", "drain_entered")

    def __init__(self) -> None:
        self.buffer: list = []
        self.subscribers: set = set()
        self.status: str = "running"
        self.task: Optional[asyncio.Task] = None
        self.evict_task: Optional[asyncio.Task] = None
        self.run_id: str = uuid.uuid4().hex
        self.finish_requested: bool = False
        self.finish_event = asyncio.Event()
        import time as _time
        self.started_monotonic: float = _time.monotonic()
        self.user_stopped: bool = False
        self.drain_entered: bool = False


_RUNS: Dict[str, _Run] = {}
_PREPARING: Dict[str, int] = {}

_EVICT_GRACE_S = 180
_LIVE_SEQ = -1


def _publish(run: _Run, ev: str) -> None:
    """Append SSE event, fan out to live subscribers."""
    run.buffer.append(ev)
    seq = len(run.buffer) - 1
    for q in list(run.subscribers):
        try:
            q.put_nowait((seq, ev))
        except Exception:
            pass


def scrub_buffer(session_id: str, fn: Callable[[str], str]) -> int:
    """Rewrite the active run's kept events (replays) with ``fn``; seqs stay. Events changed."""
    run = _RUNS.get(session_id)
    if run is None:
        return 0
    n = 0
    for i, ev in enumerate(run.buffer):
        if isinstance(ev, str):
            new = fn(ev)
            if new != ev:
                run.buffer[i] = new
                n += 1
    return n


def _wake_run_subscribers(run: _Run) -> None:
    """Close subscribers even if drain never started."""
    for q in list(run.subscribers):
        try:
            q.put_nowait((None, None))
        except Exception:
            pass


def _schedule_evict(session_id: str, expected_run: Optional[_Run] = None) -> None:
    """(Re)arm grace eviction for idle terminal run."""
    run = _RUNS.get(session_id)
    if run is None:
        return
    if expected_run is not None and run is not expected_run:
        return
    if run.evict_task and not run.evict_task.done():
        run.evict_task.cancel()

    async def _evict(run_ref: _Run) -> None:
        try:
            await asyncio.sleep(_EVICT_GRACE_S)
        except asyncio.CancelledError:
            return
        cur = _RUNS.get(session_id)
        if cur is run_ref and cur.status != "running" and not cur.subscribers:
            _RUNS.pop(session_id, None)

    run.evict_task = asyncio.create_task(_evict(run))


def is_active(session_id: str) -> bool:
    r = _RUNS.get(session_id)
    return bool(r and r.status == "running")


def begin_preparing(session_id: str) -> None:
    """A request for the chat is preparing its turn."""
    n = _PREPARING.get(session_id, 0)
    _PREPARING[session_id] = n + 1
    if n == 0:
        _preparing_changed(session_id, True)


def end_preparing(session_id: str) -> None:
    n = _PREPARING.get(session_id, 0)
    if n > 1:
        _PREPARING[session_id] = n - 1
    elif n == 1:
        _PREPARING.pop(session_id, None)
        _preparing_changed(session_id, False)


def _preparing_changed(session_id: str, on: bool) -> None:
    """Preparing 0 <-> 1: turn clock + ``status`` ping (core hooks; never raises)."""
    from core import hooks
    hooks.run("status.note_preparing", session_id, on)
    hooks.run("status.changed", None, session_id=session_id, what="chat_turn")


def busy_sessions() -> list:
    """Chats whose turn runs or prepares now."""
    return sorted({s for s, r in _RUNS.items() if r.status == "running"} | {s for s, n in _PREPARING.items() if n > 0})


def is_preparing(session_id: str, own: int = 0) -> bool:
    """More than ``own`` requests preparing (``own`` = caller's own marks)."""
    return _PREPARING.get(session_id, 0) > own


def is_busy(session_id: str, own_preparing: int = 0) -> bool:
    """Run active or another request preparing a turn for the chat."""
    return is_active(session_id) or is_preparing(session_id, own_preparing)


def get_status(session_id: str) -> Optional[str]:
    r = _RUNS.get(session_id)
    return r.status if r else None


def get_run_id(session_id: str) -> Optional[str]:
    r = _RUNS.get(session_id)
    return r.run_id if r else None


def elapsed(session_id_or_run) -> Optional[float]:
    """Seconds since run start, or None."""
    run = session_id_or_run if isinstance(session_id_or_run, _Run) else _RUNS.get(session_id_or_run)
    if run is None:
        return None
    import time as _time
    return max(0.0, _time.monotonic() - run.started_monotonic)


def activity(session_id: str) -> Optional[Dict[str, Any]]:
    """What a running turn is doing now: {seconds, tool?, args?, done?} from its newest tool event (None when no
    turn runs). ``done`` = that tool returned; ``args`` = the call's arguments text."""
    from src.agent.stream_events import iter_events
    run = get_active_run(session_id)
    if run is None:
        return None
    out: Dict[str, Any] = {"seconds": round(elapsed(run) or 0.0),
                           "calls": sum(1 for ev in run.buffer if isinstance(ev, str) and '"tool_start"' in ev)}
    for ev in reversed(run.buffer[-400:]):
        text = ev[1] if isinstance(ev, tuple) else ev
        if not isinstance(text, str) or '"tool_' not in text:
            continue
        for data in reversed([e.payload for e in iter_events(text) if e.payload is not None]):
            kind = data.get("type")
            if kind in ("tool_start", "tool_output") and not data.get("context_only"):
                out.update(tool=str(data.get("tool") or ""),
                           args=str(data.get("full_command") or data.get("command") or ""),
                           done=kind == "tool_output")
                return out
    return out


def publish_live(session_id: str, ev: str) -> None:
    """Event to live subscribers only, not replay buffer."""
    run = _RUNS.get(session_id)
    if run is None or run.status != "running":
        return
    for q in list(run.subscribers):
        try:
            q.put_nowait((_LIVE_SEQ, ev))
        except Exception:
            pass


def get_active_run(session_id: str) -> Optional[_Run]:
    r = _RUNS.get(session_id)
    return r if r and r.status == "running" else None


async def _drain(session_id: str, run: _Run, agen: AsyncGenerator[str, None],
                 prev_task: Optional[asyncio.Task] = None,
                 on_abandon: Optional[Callable[[], Any]] = None) -> None:
    """Drain generator into buffer, fanning out. Runs regardless of subscribers.

    ``on_abandon`` runs when cancelled before ``agen`` started (aclose on an unstarted generator skips its
    finally).
    """
    subscribers_woken = False
    agen_started = False
    run.drain_entered = True
    from src.agent import turn_status as _turn_status
    _turn_status.bind(session_id)

    def _wake_subscribers() -> None:
        nonlocal subscribers_woken
        if subscribers_woken:
            return
        subscribers_woken = True
        _wake_run_subscribers(run)

    try:
        if prev_task is not None and not prev_task.done():
            await asyncio.wait({prev_task})
        terminal_event: Optional[str] = None
        agen_started = True
        async for ev in agen:
            if str(ev).strip() == "data: [DONE]":
                terminal_event = ev
                continue
            _publish(run, ev)
        if run.status == "running":
            run.status = "done"
        if terminal_event is not None:
            _publish(run, terminal_event)
    except asyncio.CancelledError:
        run.status = "stopped"
        try:
            await agen.aclose()
        except Exception:
            pass
        if not agen_started:
            await _run_abandon(session_id, on_abandon)
        _wake_subscribers()
        if prev_task is not None and not prev_task.done():
            try:
                await asyncio.shield(prev_task)
            except (asyncio.CancelledError, Exception):
                pass
    except Exception as e:
        logger.error("[agent-run] %s failed: %s", session_id, e, exc_info=True)
        run.status = "error"
        _publish(
            run,
            format_sse({'error': 'Agent run failed before completion.', 'status': 500}, event="error"),
        )
        _publish(run, "data: [DONE]\n\n")
    finally:
        _turn_status.forget(session_id)
        _app_session_event(session_id, False)
        _wake_subscribers()
        _schedule_evict(session_id, run)


async def _run_abandon(session_id: str, on_abandon: Optional[Callable[[], Any]]) -> None:
    if on_abandon is None:
        return
    try:
        res = on_abandon()
        if asyncio.iscoroutine(res):
            await res
    except Exception:
        logger.debug("[agent-run] %s abandon cleanup failed", session_id, exc_info=True)


def start(session_id: str, agen: AsyncGenerator[str, None],
          on_abandon: Optional[Callable[[], Any]] = None) -> _Run:
    """Start detached run for session; cancels any in-flight run first.

    ``on_abandon``: cleanup when replaced before ``agen`` ever ran.
    """
    prev = _RUNS.get(session_id)
    prev_task: Optional[asyncio.Task] = None
    if prev:
        if prev.task and not prev.task.done():
            if prev.status == "running":
                prev.status = "stopped"
                _wake_run_subscribers(prev)
            prev.task.cancel()
            prev_task = prev.task
        if prev.evict_task and not prev.evict_task.done():
            prev.evict_task.cancel()
    run = _Run()
    _RUNS[session_id] = run
    run.task = asyncio.create_task(_drain(session_id, run, agen, prev_task, on_abandon))
    if on_abandon is not None:
        def _cancelled_unentered(task: asyncio.Task, _run: _Run = run) -> None:
            # cancelled before first step: _drain body never ran
            if task.cancelled() and not _run.drain_entered:
                try:
                    from core.off_loop import spawn
                    spawn(_run_abandon(session_id, on_abandon))
                except RuntimeError:
                    logger.debug("[agent-run] %s abandon cleanup skipped: no loop", session_id)
        run.task.add_done_callback(_cancelled_unentered)
    _app_session_event(session_id, True)
    return run


def _app_session_event(session_id: str, running: bool) -> None:
    """Live chat-list ``event: session`` to Android app."""
    try:
        from src.notify import app_events
        app_events.session_changed(session_id, running)
    except Exception:
        logger.debug("app session event failed for %s", session_id, exc_info=True)
    try:
        from core import hooks
        hooks.run("live.chat_run", session_id, running)
    except Exception:
        logger.debug("chat run ping failed for %s", session_id, exc_info=True)
    try:
        from src.projects import events as project_events
        project_events.chat_changed(session_id, "turn")
    except Exception:
        logger.debug("project ping failed for %s", session_id, exc_info=True)


def get_run(session_id: str) -> Optional[_Run]:
    """Run record while kept (running or within eviction grace)."""
    return _RUNS.get(session_id)


def last_seq(run: Optional[_Run]) -> int:
    """Seq of last buffered event (0 = none). Event N = ``buffer[N - 1]``."""
    return len(run.buffer) if run is not None else 0


async def subscribe(
    session_id: str,
    expected_run: Optional[_Run] = None,
    after: Optional[int] = None,
    ids: bool = False,
) -> AsyncGenerator[str, None]:
    """Replay buffer, then stream live. Reentrant, multi-client.

    ``expected_run`` binds to run named in headers. ``ids`` emits seq as SSE ``id:``; ``after`` replays
    higher seqs only.
    """
    run = expected_run or _RUNS.get(session_id)
    if run is None:
        return
    from src.agent.stream_events import with_id as _with_id

    def with_id(seq: int, ev: str) -> str:
        return _with_id(seq, ev) if ids else ev
    q: asyncio.Queue = asyncio.Queue()
    run.subscribers.add(q)
    if run.evict_task and not run.evict_task.done():
        run.evict_task.cancel()
    try:
        next_seq = 0
        if after is not None:
            next_seq = max(0, min(int(after), len(run.buffer)))
        while next_seq < len(run.buffer):
            yield with_id(next_seq + 1, run.buffer[next_seq])
            next_seq += 1
        if run.status != "running":
            return
        from src.agent import turn_status as _turn_status
        if _turn_status.snapshot(session_id).get("state"):
            yield _turn_status.event(session_id, elapsed=elapsed(run))
        heartbeat_idx = 0
        from src.constants import TURN_STATUS_HEARTBEAT_SECONDS
        while True:
            try:
                seq, ev = await asyncio.wait_for(q.get(), timeout=TURN_STATUS_HEARTBEAT_SECONDS)
            except asyncio.TimeoutError:
                if run.status == "running":
                    heartbeat_idx += 1
                    yield f": heartbeat {heartbeat_idx}\n\n"
                    yield _turn_status.event(session_id, elapsed=elapsed(run), heartbeat=heartbeat_idx)
                    continue
                seq, ev = (None, None)
            if seq == _LIVE_SEQ:
                yield ev
                continue
            if seq is None:
                while next_seq < len(run.buffer):
                    yield with_id(next_seq + 1, run.buffer[next_seq])
                    next_seq += 1
                break
            if seq >= next_seq:
                yield with_id(seq + 1, ev)
                next_seq = seq + 1
    finally:
        run.subscribers.discard(q)
        if not run.subscribers and run.status != "running":
            _schedule_evict(session_id, run)


def stop(session_id: str, expected_run_id: Optional[str] = None, *, by_user: bool = True) -> bool:
    """Cancel matching in-flight run. Known identity fails closed vs stale tab. ``by_user`` False: the chat is put
    away, its goal does not end."""
    run = _RUNS.get(session_id)
    if not expected_run_id or run is None or run.run_id != expected_run_id:
        return False
    if run and run.task and not run.task.done():
        run.user_stopped = by_user
        run.task.cancel()
        try:
            from src.lookout import core as lookout
            lookout.cancel_mid_turn(session_id)
        except Exception:
            logger.debug("[agent-run] Lookout mid-turn cancel failed for %s", session_id, exc_info=True)
        return True
    return False


_GOING_DOWN = False


def going_down() -> bool:
    return _GOING_DOWN


async def go_down(timeout: float) -> int:
    """Outis stops: each running answer saves what it has."""
    global _GOING_DOWN
    _GOING_DOWN = True
    tasks = [r.task for r in list(_RUNS.values()) if r.task is not None and not r.task.done()]
    for task in tasks:
        task.cancel()
    if tasks:
        await asyncio.wait(tasks, timeout=timeout)
    return len(tasks)


def user_stopped(session_id: str) -> bool:
    """chat's current run was cancelled by the user's Stop."""
    run = _RUNS.get(session_id)
    return bool(run is not None and run.user_stopped)


def outcome(session_id: str) -> Optional[str]:
    """Run end state (running|done|stopped|error); None = no record."""
    run = _RUNS.get(session_id)
    if run is None:
        return None
    if run.status == "done" and any(_is_failure_event(ev) for ev in run.buffer):
        return "error"
    return run.status


def _is_failure_event(ev) -> bool:
    text = str(ev)
    return text.startswith("event: error") or (
        text.startswith("data: {") and ('"type": "agent_terminal"' in text or '"type": "chat_terminal"' in text))


async def wait_settled(session_id: str, expected_run_id: Optional[str], timeout: float) -> bool:
    """Wait for exact run's task to finish. Never cancels others."""
    run = _RUNS.get(session_id)
    if not expected_run_id or run is None or run.run_id != expected_run_id or run.task is None:
        return False
    if run.task.done():
        return True
    done, _pending = await asyncio.wait({run.task}, timeout=max(0.0, float(timeout)))
    return bool(done)


def request_finish(session_id: str, expected_run_id: Optional[str] = None) -> bool:
    """Ask exact active run to finish after completed editor work."""
    run = _RUNS.get(session_id)
    if not expected_run_id or run is None or run.run_id != expected_run_id:
        return False
    if run.status != "running" or not run.task or run.task.done():
        return False
    run.finish_requested = True
    run.finish_event.set()
    return True


def should_finish(session_id: str) -> bool:
    run = _RUNS.get(session_id)
    return bool(run and run.status == "running" and run.finish_requested)


def get_finish_event(session_id: str) -> Optional[asyncio.Event]:
    run = _RUNS.get(session_id)
    return run.finish_event if run and run.status == "running" else None
