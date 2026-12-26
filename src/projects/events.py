""""project changed" pings for the web (SSE ``/api/projects/events``) and the phone stream.

Data is ``{project_id, what}`` only, never content: the client refetches. In-process pub/sub (one uvicorn
worker), like ``src/notify/app_events.py``. ``publish`` is thread / loop safe and never raises.
"""
from __future__ import annotations

import asyncio
import functools
from core.sse import format_sse as _frame
import logging
import threading
from typing import Any, AsyncIterator, Dict, Optional, Set, Tuple

from src import constants as C

logger = logging.getLogger(__name__)

EVENT = "project"
HEARTBEAT = ": hb\n\n"

_LOCK = threading.Lock()
_SUBS: Set["Subscriber"] = set()


class Subscriber:
    """One web connection: bounded queue, oldest ping dropped when full."""

    def __init__(self, owner: str, *, maxsize: Optional[int] = None) -> None:
        self.owner = owner
        self.queue: asyncio.Queue = asyncio.Queue(maxsize or C.PROJECT_EVENTS_QUEUE_MAX)
        self.loop = asyncio.get_running_loop()
        self.closed = False

    def _offer(self, item: Optional[dict]) -> None:
        if self.closed and item is not None:
            return
        while True:
            try:
                self.queue.put_nowait(item)
                return
            except asyncio.QueueFull:
                try:
                    self.queue.get_nowait()
                except asyncio.QueueEmpty:
                    return

    def offer(self, item: Optional[dict]) -> None:
        from src.notify.app_events import _on_loop
        _on_loop(self.loop, self._offer, item)


def subscribe(owner: str, *, maxsize: Optional[int] = None) -> Subscriber:
    """On the event loop."""
    sub = Subscriber(owner or "", maxsize=maxsize)
    with _LOCK:
        _SUBS.add(sub)
    return sub


def unsubscribe(sub: Subscriber) -> None:
    with _LOCK:
        _SUBS.discard(sub)
    sub.closed = True
    sub.offer(None)


def subscribers(owner: Optional[str] = None) -> int:
    with _LOCK:
        return sum(1 for s in _SUBS if owner is None or s.owner == (owner or ""))


def publish(owner: Optional[str], project_id: Optional[str], what: str) -> int:
    """Ping the owner's web connections and phones. Never raises; returns web connections reached."""
    if not project_id:
        return 0
    data = {"project_id": str(project_id), "what": str(what or "changed")[:40]}
    n = 0
    try:
        with _LOCK:
            targets = [s for s in _SUBS if s.owner == (owner or "")]
        for s in targets:
            s.offer(data)
        n = len(targets)
    except Exception:
        logger.debug("project ping not sent", exc_info=True)
    try:
        from src.notify import app_events
        app_events.publish(owner or None, EVENT, data)
    except Exception:
        logger.debug("project ping not sent to the app", exc_info=True)
    try:
        from src.app import live_events
        live_events.publish(owner, "projects", [project_id], data["what"], phone=False)
        if data["what"] == "files":
            live_events.publish(owner, "workspace", None, "files", phone=False)
    except Exception:
        logger.debug("project ping not sent to the feed", exc_info=True)
    return n


_CHATS: Dict[str, Any] = {"map": None, "db": None, "gen": 0}
_CHATS_LOCK = threading.Lock()


def forget_chats() -> None:
    """Membership changed: the next lookup reloads."""
    with _CHATS_LOCK:
        _CHATS["map"] = None
        _CHATS["gen"] += 1


def _chat_map() -> Dict[str, Tuple[str, str]]:
    from core import database
    factory = database.SessionLocal
    with _CHATS_LOCK:
        if _CHATS["map"] is not None and _CHATS["db"] is factory:
            return _CHATS["map"]
        gen = _CHATS["gen"]
    from core.database import Project, ProjectChat
    db = factory()
    try:
        rows = (db.query(ProjectChat.session_id, Project.id, Project.owner)
                .join(Project, Project.id == ProjectChat.project_id).all())
    finally:
        db.close()
    out = {str(sid): (str(owner or ""), str(pid)) for sid, pid, owner in rows}
    with _CHATS_LOCK:
        if _CHATS["gen"] == gen:
            _CHATS.update(map=out, db=factory)
    return out


def project_of_chat(session_id: Optional[str]) -> Optional[Tuple[str, str]]:
    """``(owner, project_id)`` from the cached map; None for a chat in no project (no query once loaded)."""
    if not session_id:
        return None
    try:
        return _chat_map().get(str(session_id))
    except Exception:
        logger.debug("project chat map not read", exc_info=True)
        return None


def chat_changed(session_id: Optional[str], what: str) -> int:
    """A project chat changed (turn, plan): ping its project. Never raises."""
    hit = project_of_chat(session_id)
    return publish(hit[0], hit[1], what) if hit else 0


def on_wiki_change(owner: str, area: str, ids, _whats) -> None:
    """Live listener: pages changed inside a project's wiki folder ping that project ("page")."""
    if area != "wiki" or not ids:
        return
    from core import database
    from core.database import Project, VaultPage
    with database.SessionLocal() as db:
        paths = [str(p or "") for (p,) in db.query(VaultPage.path).filter(VaultPage.id.in_(list(ids)[:C.LIVE_EVENTS_IDS_MAX]))]
        if not paths:
            return
        spots = (db.query(Project.id, Project.owner, Project.wiki_folder)
                 .filter(Project.wiki_folder.isnot(None), Project.wiki_folder != "").all())
    for pid, who, spot in spots:
        if str(who or "") == owner and any(p.startswith(f"{spot}/") for p in paths):
            publish(owner, pid, "page")


def plan_progress(session_id: Optional[str], lines) -> int:
    """The active lead chat's plan (step done, change approved) as entries in its project's Log; other chats'
    plans: none. Never raises."""
    hit = project_of_chat(session_id) if lines else None
    if not hit:
        return 0
    try:
        from core import database
        with database.SessionLocal() as db:
            run = (db.query(database.LeadRun).filter(database.LeadRun.session_id == str(session_id),
                                                     database.LeadRun.project_id == hit[1],
                                                     database.LeadRun.status == "active").first())
        if run is None:
            return 0
        from src.projects import store
        return store.note_progress(run.owner, hit[1], list(lines), session_id=str(session_id))
    except Exception:
        logger.debug("plan progress skipped", exc_info=True)
        return 0


def pings(what: str, *, chats: bool = False):
    """Store decorator: ``fn(owner, pid, ...)`` (or a result with ``id``) pings that project on success."""
    def deco(fn):
        @functools.wraps(fn)
        def wrapper(*args, **kwargs):
            out = fn(*args, **kwargs)
            try:
                if chats:
                    forget_chats()
                owner = args[0] if args else kwargs.get("owner")
                pid = args[1] if len(args) > 1 else kwargs.get("pid")
                if isinstance(out, dict) and str(out.get("id") or "").startswith("pj-"):
                    pid = out["id"]
                from src.projects.store import _owner as norm
                publish(norm(owner), pid, what)
            except Exception:
                logger.debug("project ping skipped", exc_info=True)
            return out
        return wrapper
    return deco


def format_sse(data: dict) -> str:
    return _frame(data, event=EVENT, compact=True)


async def stream(sub: Subscriber, *, heartbeat_seconds: Optional[float] = None) -> AsyncIterator[str]:
    beat = float(heartbeat_seconds or C.PROJECT_EVENTS_HEARTBEAT_SECONDS)
    try:
        yield "retry: 3000\n\n"
        yield ": open\n\n"
        while not sub.closed:
            try:
                item = await asyncio.wait_for(sub.queue.get(), timeout=beat)
            except asyncio.TimeoutError:
                yield HEARTBEAT
                continue
            if item is None:
                break
            yield format_sse(item)
    finally:
        unsubscribe(sub)
