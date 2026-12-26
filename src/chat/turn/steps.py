"""Chat turn step timeline (C4).

One in-memory ``core.run_steps.Recorder`` per running chat turn (``persist=False``), bound for the
turn so model spans arrive through the time ledger; tool steps come from the turn's SSE chunks
(``see``). ``live(sid)`` is the working signal for the status record (``src.app.status``); the
saved assistant row carries ``take(sid)`` as ``metadata.turn_steps`` (``Recorder.payload`` shape).
Every call is a no-op for an unknown chat and never raises.
"""
from __future__ import annotations

import json
import logging
import threading
import time
from typing import Any, Dict, Optional

from core import run_steps
from src import constants as C

logger = logging.getLogger(__name__)

_LOCK = threading.Lock()
_LIVE: Dict[str, "_TurnRecorder"] = {}
_SAVED: Dict[str, Dict[str, Any]] = {}


class _TurnRecorder(run_steps.Recorder):
    """Steps of one chat turn; changes ping the chat's status record (throttled)."""

    def __init__(self, session_id: str, owner: Any):
        super().__init__(None, persist=False)
        self.session_id = session_id
        self.owner = owner
        self.current = ""
        self.kind = "model"
        self._last_ping = 0.0
        self._ping_timer: Optional[threading.Timer] = None

    def add(self, kind: str, label: Any, **kw: Any) -> Optional[dict]:
        if kind == "model" and _in_helper():
            return None
        return super().add(kind, label, **kw)

    def _changed(self) -> None:
        super()._changed()
        if not self.closed:
            self.ping()

    def ping(self) -> None:
        """``status.changed`` at most every ``STATUS_STEPS_PING_SECONDS``; trailing ping for the last change."""
        try:
            wait = C.STATUS_STEPS_PING_SECONDS - (time.monotonic() - self._last_ping)
            if wait <= 0:
                self._send()
                return
            with self._lock:
                if self._ping_timer is not None:
                    return
                t = threading.Timer(wait, self._timed_ping)
                t.daemon = True
                self._ping_timer = t
            t.start()
        except Exception:
            logger.debug("turn steps ping not scheduled", exc_info=True)

    def _timed_ping(self) -> None:
        with self._lock:
            self._ping_timer = None
        if not self.closed:
            self._send()

    def _send(self) -> None:
        self._last_ping = time.monotonic()
        try:
            from core import hooks
            hooks.run("status.changed", self.owner, session_id=self.session_id, what="chat_turn")
        except Exception:
            logger.debug("turn steps status ping skipped", exc_info=True)

    def stop_pings(self) -> None:
        with self._lock:
            t, self._ping_timer = self._ping_timer, None
        if t is not None:
            t.cancel()


def _in_helper() -> bool:
    try:
        from src.agent.subagents import current_helper
        return current_helper() is not None
    except Exception:
        return False


def begin(session_id: Any, owner: Any = None) -> tuple:
    """New recorder for the chat's turn, bound to the current context: ``(recorder, binding)``.
    Pair with ``end``. Replaces a leftover recorder of the same chat."""
    sid = str(session_id or "")
    rec = _TurnRecorder(sid, owner)
    binding = run_steps.bind(None, persist=False, recorder=rec)
    binding.__enter__()
    if sid:
        with _LOCK:
            old = _LIVE.get(sid)
            _LIVE[sid] = rec
            _SAVED.pop(sid, None)
        if old is not None:
            _close(old)
        rec.ping()
    return rec, binding


def end(session_id: Any, rec: Optional[run_steps.Recorder], binding: Any) -> None:
    """Turn over: unbind and drop the recorder (if ``take`` has not already)."""
    try:
        binding.__exit__(None, None, None)
    except Exception:
        logger.debug("turn steps not unbound", exc_info=True)
    sid = str(session_id or "")
    with _LOCK:
        if sid and _LIVE.get(sid) is rec:
            _LIVE.pop(sid, None)
        _SAVED.pop(sid, None)
    if rec is not None:
        _close(rec)


def _close(rec: run_steps.Recorder) -> None:
    try:
        rec.close(flush=False)
        if isinstance(rec, _TurnRecorder):
            rec.stop_pings()
    except Exception:
        logger.debug("turn steps not closed", exc_info=True)


def see(session_id: Any, chunk: Any) -> None:
    """One SSE chunk of the turn: ``tool_start`` / ``tool_output`` become tool steps."""
    text = chunk if isinstance(chunk, str) else ""
    if '"tool_' not in text:
        return
    rec = _LIVE.get(str(session_id or ""))
    if rec is None or rec.closed:
        return
    try:
        from core.sse import iter_events
        for ev in iter_events(text):
            data = ev.payload
            if not isinstance(data, dict) or data.get("type") not in ("tool_start", "tool_output"):
                continue
            if data["type"] == "tool_start":
                if data.get("context_only"):
                    continue
                rec.current, rec.kind = str(data.get("tool") or data.get("name") or "tool"), "tool"
            else:
                rec.current, rec.kind = "", "model"
            rec.tool_event(data)
    except Exception:
        logger.debug("turn step not recorded", exc_info=True)


def live(session_id: Any) -> Optional[Dict[str, Any]]:
    """Running turn's ``{"n", "current", "kind"}`` (``current`` = running tool, "" while the model
    works); None when no turn records."""
    rec = _LIVE.get(str(session_id or ""))
    if rec is None or rec.closed:
        return None
    try:
        with rec._lock:
            n = len(rec.items) + sum(int(v or 0) for v in rec.dropped.values())
        return {"n": n, "current": rec.current, "kind": rec.kind}
    except Exception:
        return None


def take(session_id: Any) -> Optional[Dict[str, Any]]:
    """Close the chat's recorder and return its payload (``{items, v, dropped?}``); None when
    nothing was recorded. Removes it, so ``live`` is None after."""
    sid = str(session_id or "")
    with _LOCK:
        rec = _LIVE.pop(sid, None) if sid else None
    if rec is None:
        return None
    _close(rec)
    try:
        body = rec.payload()
    except Exception:
        return None
    return body if body.get("items") or body.get("dropped") else None


def with_steps(session_id: Any, metadata: Optional[dict]) -> Optional[dict]:
    """``metadata`` plus ``turn_steps`` from ``take`` (unchanged when nothing was recorded)."""
    body = take(session_id)
    if not body:
        return metadata
    md = dict(metadata or {})
    try:
        json.dumps(body)
    except (TypeError, ValueError):
        return metadata
    md["turn_steps"] = body
    if session_id:
        with _LOCK:
            _SAVED[str(session_id)] = body
    return md


def saved_event(session_id: Any) -> Dict[str, Any]:
    """``{"turn_steps": payload}`` of the row ``with_steps`` just filled (once; ``{}`` when none): the live
    ``message_saved`` event carries it so the answer's footer gets its steps without a reload."""
    with _LOCK:
        body = _SAVED.pop(str(session_id or ""), None)
    return {"turn_steps": body} if body else {}
