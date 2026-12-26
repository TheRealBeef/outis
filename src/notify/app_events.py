"""per-device SSE stream for Outis app.

In-process pub/sub: assumes one uvicorn worker.
"""
from __future__ import annotations

import asyncio
import logging
import math
import threading
import time
from typing import Any, AsyncIterator, Dict, Optional

from src import constants as C

logger = logging.getLogger(__name__)

TYPED_KINDS = ("message", "approval", "ask_user")
EVENT_TYPES = ("notification", "message", "approval", "ask_user", "session", "project", "live")
HEARTBEAT = ": hb\n\n"

_LOCK = threading.Lock()
_CONNS: Dict[str, "Connection"] = {}


class Connection:
    """One device stream: bounded queue of (event, data, id)."""

    def __init__(self, owner: str, device_id: str, *, shared: bool = False,
                 maxsize: Optional[int] = None) -> None:
        self.owner = owner
        self.device_id = device_id
        self.shared = shared
        self.queue: asyncio.Queue = asyncio.Queue(maxsize or C.APP_EVENTS_QUEUE_MAX)
        self.loop = asyncio.get_running_loop()
        self.closed = False
        self.reason = ""
        self.connected_at = time.time()

    def _offer(self, item: tuple) -> None:
        if self.closed:
            return
        try:
            self.queue.put_nowait(item)
        except asyncio.QueueFull:
            logger.info("App events: device %s too slow (%d queued); dropped, it resumes with after=",
                        self.device_id, self.queue.qsize())
            self._close("overflow")

    def _close(self, reason: str) -> None:
        if self.closed:
            return
        self.closed = True
        self.reason = reason
        while True:
            try:
                self.queue.get_nowait()
            except asyncio.QueueEmpty:
                break
        try:
            self.queue.put_nowait(None)
        except asyncio.QueueFull:
            pass

    def offer(self, item: tuple) -> None:
        _on_loop(self.loop, self._offer, item)

    def close(self, reason: str) -> None:
        _on_loop(self.loop, self._close, reason)


def _on_loop(loop, fn, *args) -> None:
    try:
        running = asyncio.get_running_loop()
    except RuntimeError:
        running = None
    if running is loop:
        fn(*args)
        return
    try:
        loop.call_soon_threadsafe(fn, *args)
    except RuntimeError:
        pass


def _shared_ok(owner: str) -> bool:
    try:
        from src.automations.tool_families import owner_may_use_shared_channels
        return bool(owner_may_use_shared_channels(owner))
    except Exception:
        return False


def connect(owner: str, device_id: str, *, maxsize: Optional[int] = None) -> Connection:
    """Register device connection (on event loop); replaces older one."""
    conn = Connection(owner, device_id, shared=_shared_ok(owner), maxsize=maxsize)
    with _LOCK:
        old = _CONNS.get(device_id)
        _CONNS[device_id] = conn
    if old is not None:
        old.close("replaced")
    return conn


def disconnect(conn: Connection) -> None:
    with _LOCK:
        if _CONNS.get(conn.device_id) is conn:
            del _CONNS[conn.device_id]
            _FOREGROUND.pop(conn.device_id, None)
    conn.close(conn.reason or "closed")


_FOREGROUND: Dict[str, tuple] = {}


def set_foreground(owner: str, device_id: str, foreground: bool, *, now: Optional[float] = None) -> None:
    if not owner or not device_id:
        return
    with _LOCK:
        if foreground:
            _FOREGROUND[str(device_id)] = (owner, time.monotonic() if now is None else float(now))
        else:
            _FOREGROUND.pop(str(device_id), None)


def app_foreground(owner: Optional[str], *, now: Optional[float] = None) -> bool:
    """True while owner's app reported foreground within ``APP_PRESENCE_TTL_SECONDS``."""
    if not owner:
        return False
    t = time.monotonic() if now is None else float(now)
    with _LOCK:
        entries = list(_FOREGROUND.values())
    return any(o == owner and t - at < C.APP_PRESENCE_TTL_SECONDS for o, at in entries)


def drop_devices(device_ids) -> None:
    """Revoked device loses connection at once."""
    wanted = {str(d) for d in device_ids or () if d}
    with _LOCK:
        gone = [_CONNS.pop(d) for d in list(_CONNS) if d in wanted]
        for d in wanted:
            _FOREGROUND.pop(d, None)
    for conn in gone:
        conn.close("revoked")


def has_connections(owner: Optional[str] = None) -> bool:
    with _LOCK:
        conns = list(_CONNS.values())
    return any(c.owner == owner for c in conns) if owner else bool(conns)


def connected_devices(owner: Optional[str]) -> int:
    with _LOCK:
        return sum(1 for c in _CONNS.values() if c.owner == owner)


def _targets(owner: Optional[str]) -> list:
    with _LOCK:
        conns = list(_CONNS.values())
    if owner:
        return [c for c in conns if c.owner == owner]
    return [c for c in conns if c.shared]


def publish(owner: Optional[str], event: str, data: dict, *, event_id: Optional[int] = None) -> int:
    """Queue event for owner's devices (None = admins). Thread-safe, never raises; returns count."""
    targets = _targets(owner)
    for conn in targets:
        conn.offer((event, data, event_id))
    return len(targets)


def event_for_item(item: dict) -> tuple[str, dict]:
    """Feed row -> (event name, data). Typed rows are own event, else ``notification``."""
    kind = item.get("kind")
    data = item.get("data")
    if kind in TYPED_KINDS and isinstance(data, dict):
        out = {**data, "id": item["id"]}
        if item.get("quiet"):
            out["quiet"] = True
        if item.get("attention"):
            out["attention"] = item["attention"]
        return kind, out
    out = {k: v for k, v in item.items() if k != "data"}
    return "notification", out


def publish_item(item: Optional[dict]) -> int:
    """Send one feed row live."""
    if not item or not item.get("id"):
        return 0
    event, data = event_for_item(item)
    return publish(item.get("owner"), event, data, event_id=int(item["id"]))


def format_sse(event: str, data: Any, event_id: Optional[int] = None) -> str:
    from core.sse import format_sse as _frame
    return _frame(data, event=event, event_id=event_id, compact=True, ensure_ascii=False, default=str)


async def stream(conn: Connection, after: Optional[int] = None, *,
                 heartbeat_seconds: Optional[float] = None) -> AsyncIterator[str]:
    """SSE body: replay after ``after``, then live events + heartbeat."""
    from src.notify import feed as notification_feed
    beat = float(heartbeat_seconds or C.EVENTS_HEARTBEAT_SECONDS)
    sent_max = 0
    try:
        yield "retry: 5000\n\n"
        if after is not None:
            cursor = int(after)
            while not conn.closed:
                rows = await asyncio.to_thread(notification_feed.app_after, conn.owner, cursor,
                                               C.APP_EVENTS_REPLAY_MAX)
                for item in rows:
                    event, data = event_for_item(item)
                    yield format_sse(event, data, item["id"])
                    cursor = sent_max = max(sent_max, int(item["id"]))
                if len(rows) < C.APP_EVENTS_REPLAY_MAX:
                    break
        while not conn.closed:
            try:
                item = await asyncio.wait_for(conn.queue.get(), timeout=beat)
            except asyncio.TimeoutError:
                yield HEARTBEAT
                continue
            if item is None or conn.closed:
                break
            event, data, event_id = item
            if event_id is not None:
                if int(event_id) <= sent_max:
                    continue
                sent_max = int(event_id)
            yield format_sse(event, data, event_id)
    finally:
        disconnect(conn)


def _session_state(session_id: str, running: bool) -> Optional[tuple]:
    from core.database import Session as DbSession, SessionLocal
    with SessionLocal() as db:
        owner = db.query(DbSession.owner).filter(DbSession.id == session_id).scalar()
    if owner is None:
        return None
    waiting = ""
    if not running:
        try:
            from core import hooks
            from src.agent.ai_interaction import get_session_manager
            sm = get_session_manager()
            sess = sm.sessions.get(session_id) if sm is not None and hasattr(sm, "sessions") else None
            waits = hooks.run("status.waiting_map", owner, {session_id: sess} if sess else {})
            waiting = (waits[0] if waits else {}).get(session_id, "")
        except Exception:
            waiting = ""
    out = {"chat_id": session_id, "running": bool(running), "waiting": waiting or ""}
    try:
        from core import hooks
        for brief in hooks.run("status.turn_brief", session_id, waiting or ""):
            if running and brief.get("state") not in C.STATUS_LIVE_STATES:
                brief = {"state": "running", "reason": "", "label": C.STATUS_LABELS["running"]}
            out.update(brief)
    except Exception:
        logger.debug("turn status not read for %s", session_id, exc_info=True)
    return owner, out


def session_changed(session_id: str, running: bool) -> None:
    """Chat run start / end to owner devices, live only. Never raises."""
    if not session_id or not has_connections():
        return

    def _work():
        try:
            state = _session_state(str(session_id), running)
        except Exception:
            logger.debug("app session event lookup failed for %s", session_id, exc_info=True)
            return
        if state is not None:
            publish(state[0], "session", state[1])

    try:
        loop = asyncio.get_running_loop()
    except RuntimeError:
        _work()
        return
    from core.off_loop import spawn
    spawn(asyncio.to_thread(_work), keep=_PENDING, loop=loop)


_PENDING: set = set()


def _clip(text: Any, limit: int) -> str:
    from core.text_clip import clip
    return clip(text, limit, flat=True)


def preview(text: Any) -> str:
    """Message summary in ``APP_EVENT_PREVIEW_CHARS``, thinking stripped."""
    from src.notify.notifications import summary_text
    return summary_text(text, C.APP_EVENT_PREVIEW_CHARS)


def message_data(*, chat_id: str, message_id: str, title: str, text: Any, source: str) -> dict:
    return {"chat_id": str(chat_id), "message_id": str(message_id or ""), "title": _clip(title, 200),
            "preview": preview(text), "source": source}


def approval_data(*, chat_id: Optional[str], approval_id: str, title: str, summary: Any,
                  effects=(), expires_at: Optional[float] = None) -> dict:
    out = {"chat_id": chat_id, "approval_id": str(approval_id), "title": _clip(title, 200),
           "summary": _clip(summary, C.APP_EVENT_SUMMARY_CHARS),
           "effects": [str(e) for e in (effects or ())][:20]}
    if expires_at and math.isfinite(float(expires_at)) and float(expires_at) < 1e11:
        from datetime import datetime, timezone
        out["expires_at"] = datetime.fromtimestamp(float(expires_at), tz=timezone.utc).isoformat().replace(
            "+00:00", "Z")
    return out


def ask_user_data(*, chat_id: str, question: Any, options=None, title: str = "", question_id: str = "") -> dict:
    out: Dict[str, Any] = {"chat_id": str(chat_id), "question": _clip(question, C.APP_EVENT_SUMMARY_CHARS)}
    if question_id:
        out["question_id"] = str(question_id)
    labels = []
    for opt in options or ():
        label = opt.get("label") if isinstance(opt, dict) else opt
        if str(label or "").strip():
            labels.append(_clip(label, 200))
    if labels:
        out["options"] = labels[:10]
    if title:
        out["title"] = _clip(title, 200)
    return out


def send_message(owner: Optional[str], *, chat_id: str, message_id: str, title: str, text: Any,
                 source: str, notify_source: str, priority: str = "default"):
    """Agent-initiated message to Outis app only. Returns task (None outside loop)."""
    from src.notify import notifications
    data = message_data(chat_id=chat_id, message_id=message_id, title=title, text=text, source=source)
    return notifications.spawn(notify_source, title, data["preview"] or title, owner=owner or None,
                               channels=["app"], force=True, kind="message", ref=str(message_id or ""),
                               open=f"#open=chat:{chat_id}", data=data, priority=priority)
