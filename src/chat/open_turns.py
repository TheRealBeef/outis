"""The turns that run now, on disk with the text so far: after a crash or restart each chat says its answer was cut.
Private chats are never written."""
import asyncio
import logging
import os
import re
import threading
import time
import uuid
from typing import Any, Callable, Dict, Optional

from core import private_chats
from core.atomic_io import atomic_write_json
from core.json_store import read_json
from src.constants import OPEN_TURNS_DIR, OPEN_TURN_SAVE_SECONDS

logger = logging.getLogger(__name__)
_LOCK = threading.Lock()
_OPEN: Dict[str, Dict[str, Any]] = {}


def _path(session_id: str) -> str:
    return os.path.join(OPEN_TURNS_DIR, re.sub(r"[^A-Za-z0-9_-]", "_", session_id)[:120] + ".json")


def _last_id(session: Any) -> str:
    for m in reversed(list(getattr(session, "history", None) or [])):
        found = (getattr(m, "metadata", None) or {}).get("_db_id")
        if found:
            return str(found)
    return ""


def _write(token: str, session_id: str, doc: Dict[str, Any]) -> None:
    with _LOCK:
        if (_OPEN.get(session_id) or {}).get("token") != token or private_chats.has(session_id):
            return
        try:
            atomic_write_json(_path(session_id), doc, mode=0o600, default=str)
        except (OSError, ValueError, TypeError, RuntimeError):
            logger.debug("open turn of %s not written", session_id, exc_info=True)


def begin(session_id: str, session: Any, *, continuation: bool = False) -> str:
    """A turn starts. Returns its token for ``end`` ('' = not kept)."""
    session_id = str(session_id or "")
    if not session_id or private_chats.has(session_id):
        return ""
    token = uuid.uuid4().hex
    base = {"session_id": session_id, "after": _last_id(session), "continuation": continuation}
    with _LOCK:
        _OPEN[session_id] = {"token": token, "base": base, "next": time.monotonic() + OPEN_TURN_SAVE_SECONDS, "busy": False}
    asyncio.get_running_loop().run_in_executor(None, _write, token, session_id, base)
    return token


def keep(session_id: str, build: Callable[[], Dict[str, Any]]) -> None:
    """The answer grew. ``build`` -> {content, metadata, spans}; called only when a save is due."""
    cur = _OPEN.get(str(session_id or ""))
    if cur is None or cur["busy"] or cur.get("timer"):
        return
    began, loop = time.monotonic(), asyncio.get_running_loop()
    if began < cur["next"]:
        def later() -> None:
            cur["timer"] = None
            if _OPEN.get(str(session_id)) is cur:
                cur["next"] = 0.0
                keep(session_id, build)

        cur["timer"] = loop.call_later(cur["next"] - began, later)
        return
    cur["busy"] = True
    try:
        doc = {**cur["base"], **build()}
    except Exception:
        logger.debug("open turn of %s not read", session_id, exc_info=True)
        cur["busy"], cur["next"] = False, began + OPEN_TURN_SAVE_SECONDS
        return

    def save() -> None:
        try:
            _write(cur["token"], str(session_id), doc)
        finally:
            took = time.monotonic() - began
            cur["next"] = time.monotonic() + max(OPEN_TURN_SAVE_SECONDS, took * 20)  # big turns save less often
            cur["busy"] = False

    loop.run_in_executor(None, save)


def end(session_id: str, token: str, *, going_down: bool = False) -> None:
    """The turn ended. ``going_down``: the next start looks whether its answer was saved."""
    with _LOCK:
        if not token or (_OPEN.get(str(session_id)) or {}).get("token") != token:
            return
        _OPEN.pop(str(session_id), None)
        if not going_down:
            _remove(_path(str(session_id)))


def _remove(path: str) -> None:
    try:
        os.unlink(path)
    except OSError:
        pass


def _answered(session: Any, after: str) -> Optional[bool]:
    """An answer was stored after message ``after``; None = that message is gone."""
    rows = list(getattr(session, "history", None) or [])
    metas = [getattr(m, "metadata", None) or {} for m in rows]
    at = next((i for i, m in enumerate(metas) if str(m.get("_db_id") or "") == after), None) if after else -1
    if at is None:
        return None
    return any(rows[i].role == "assistant" and not metas[i].get("autonomy_notice") and metas[i].get("source") != "slash"
               for i in range(at + 1, len(rows)))


def recover() -> int:
    """App start: each turn that was cut gets its answer so far, marked."""
    from src.agent.ai_interaction import get_session_manager
    from src.agent import goals
    from src.chat.request import save_stopped_response
    try:
        names = [n for n in os.listdir(OPEN_TURNS_DIR) if n.endswith(".json")]
    except OSError:
        return 0
    manager, done = get_session_manager(), 0
    for name in names:
        path = os.path.join(OPEN_TURNS_DIR, name)
        try:
            doc = read_json(path, dict)
            sid = str(doc.get("session_id") or "")
            session = manager.get_session(sid) if sid and manager is not None and not private_chats.has(sid) else None
            if session is not None and _answered(session, str(doc.get("after") or "")) is False:
                md = doc.get("metadata") if isinstance(doc.get("metadata"), dict) else {}
                text = str(doc.get("content") or "")
                empty = not text.strip() and not md.get("tool_events") and not md.get("thinking")
                # own work on hold says so itself
                if not (empty and (doc.get("continuation") or goals.active(sid))):
                    save_stopped_response(session, manager, sid, text, {**md, "stopped": True, "stopped_by": "restart"},
                                          executed_spans=doc.get("spans"))
                    done += 1
        except KeyError:
            pass
        except Exception:
            logger.warning("cut turn %s not shown", name, exc_info=True)
        _remove(path)
    return done
