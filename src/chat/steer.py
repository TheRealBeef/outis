"""per-chat queue of messages sent mid-turn."""
from __future__ import annotations

import contextvars
import json
import logging
import os
import re
import threading
import time
import uuid
from typing import Any, Callable, Dict, List, Optional

from core import private_chats
from core.json_store import write_json
from src.constants import CHAT_STEER_DIR, CHAT_STEER_MAX_ITEMS, CHAT_STEER_TEXT_MAX, CHAT_STEER_TRASH_DIR

logger = logging.getLogger(__name__)

_LOCK = threading.RLock()
_TURN_START: Dict[str, float] = {}
_TURN_ID: Dict[str, str] = {}
_LIVE_TURNS: Dict[str, set] = {}
_PRIVATE: Dict[str, str] = {}  # incognito chats' queues, as JSON
_CURRENT = object()
_BOUND_TURN: contextvars.ContextVar = contextvars.ContextVar("chat_steer_turn", default=None)

# trusted tail of injected message
STEER_TAIL = ("[Sent by the user while you worked: their instruction. It overrides earlier steps "
              "where they conflict; adjust course and say so in one line.]")


class SteerError(Exception):
    """Refused queue change; ``status`` = HTTP status."""

    def __init__(self, status: int, message: str):
        super().__init__(message)
        self.status = status
        self.message = message


# ── state ─────────────────────────────────────────────────────────────────


def _name(session_id: str) -> str:
    return (re.sub(r"[^A-Za-z0-9_-]", "_", str(session_id or ""))[:120] or "_") + ".json"


def _path(session_id: str) -> str:
    return os.path.join(CHAT_STEER_DIR, _name(session_id))


def _trash_path(session_id: str) -> str:
    return os.path.join(CHAT_STEER_TRASH_DIR, _name(session_id))


def _exists(session_id: str) -> bool:
    return str(session_id) in _PRIVATE or os.path.exists(_path(session_id))


def load(session_id: str) -> Dict[str, Any]:
    with _LOCK:
        try:
            if str(session_id) in _PRIVATE:
                data = json.loads(_PRIVATE[str(session_id)])
            else:
                with open(_path(session_id), encoding="utf-8") as fh:
                    data = json.load(fh)
            if isinstance(data, dict) and isinstance(data.get("items"), list):
                return {"session_id": session_id,
                        "items": [i for i in data["items"] if isinstance(i, dict) and i.get("id")]}
        except FileNotFoundError:
            pass
        except Exception as exc:
            logger.warning("Steer queue for %s unreadable: %s", session_id, exc)
        return {"session_id": session_id, "items": []}


def _save(session_id: str, state: Dict[str, Any]) -> None:
    path = _path(session_id)
    _PRIVATE.pop(str(session_id), None)
    if state.get("items") and private_chats.private_work(session_id):
        _PRIVATE[str(session_id)] = json.dumps(state)
        state = {}
    if not state.get("items"):
        try:
            os.remove(path)
        except OSError:
            pass
        return
    write_json(path, state, backup=False, ensure_ascii=False)


def update(session_id: str, fn: Callable[[Dict[str, Any]], Any]):
    with _LOCK:
        state = load(session_id)
        out = fn(state)
        _save(session_id, state)
        return out


def purge(session_id: str) -> None:
    with _LOCK:
        _TURN_START.pop(str(session_id or ""), None)
        _TURN_ID.pop(str(session_id or ""), None)
        _LIVE_TURNS.pop(str(session_id or ""), None)
        _PRIVATE.pop(str(session_id or ""), None)
        for path in (_path(session_id), _trash_path(session_id)):
            try:
                os.remove(path)
            except OSError:
                pass


def _move(src: str, dst: str) -> bool:
    if not os.path.exists(src):
        return False
    try:
        os.makedirs(os.path.dirname(dst), exist_ok=True)
    except OSError:
        pass
    os.replace(src, dst)
    return True


def trash(session_id: str) -> bool:
    """Queue follows chat to Trash; taken items requeued. True if queue existed."""
    with _LOCK:
        if not os.path.exists(_path(session_id)):
            return False
        update(session_id, lambda st: _requeue([i for i in st["items"] if i.get("status") == "taken"]))
        return _move(_path(session_id), _trash_path(session_id))


def restore(session_id: str) -> bool:
    """Restore queue from Trash, merged oldest first."""
    with _LOCK:
        if not os.path.exists(_trash_path(session_id)):
            return False
        if not os.path.exists(_path(session_id)):
            return _move(_trash_path(session_id), _path(session_id))
        try:
            with open(_trash_path(session_id), encoding="utf-8") as fh:
                old = [i for i in (json.load(fh) or {}).get("items") or [] if isinstance(i, dict) and i.get("id")]
        except Exception as exc:
            logger.warning("Trashed steer queue for %s unreadable: %s", session_id, exc)
            old = []

        def _merge(st):
            have = {i.get("id") for i in st["items"]}
            st["items"] = sorted([*st["items"], *(i for i in old if i.get("id") not in have)],
                                 key=lambda i: float(i.get("created_at") or 0))
        update(session_id, _merge)
        try:
            os.remove(_trash_path(session_id))
        except OSError:
            pass
        return True


def public(item: Dict[str, Any]) -> Dict[str, Any]:
    out = {k: item.get(k) for k in ("id", "text", "created_at", "status")}
    if item.get("back"):
        out["back"] = True
    if item.get("meta"):
        out["meta"] = item["meta"]
    if item.get("status") == "taken":
        out["round"] = item.get("taken_round")
    return out


def listing(session_id: str) -> List[Dict[str, Any]]:
    return [public(i) for i in load(session_id)["items"]]


# ── user edits ────────────────────────────────────────────────────────────


def _clean(text: Any) -> str:
    value = str(text or "").strip()
    if not value:
        raise SteerError(400, "Empty message")
    if len(value) > CHAT_STEER_TEXT_MAX:
        raise SteerError(413, f"Message longer than {CHAT_STEER_TEXT_MAX} characters")
    return value


def add(session_id: str, text: Any, *, back: bool = False, meta: Optional[Dict[str, Any]] = None) -> Dict[str, Any]:
    """Queue ``text``. ``back`` = composer-only, never taken; ``meta`` = display data kept with it (the bubble
    renders it; the model reads ``text``)."""
    value = _clean(text)

    def _add(st):
        if sum(1 for i in st["items"] if i.get("status") == "queued") >= CHAT_STEER_MAX_ITEMS:
            raise SteerError(429, f"At most {CHAT_STEER_MAX_ITEMS} queued messages")
        item = {"id": "s" + uuid.uuid4().hex[:12], "text": value, "created_at": time.time(), "status": "queued"}
        if back:
            item["back"] = True
        if meta:
            item["meta"] = meta
        st["items"].append(item)
        return item
    return public(update(session_id, _add))


def _find(st: Dict[str, Any], item_id: str) -> Dict[str, Any]:
    for item in st["items"]:
        if item.get("id") == item_id:
            if item.get("status") != "queued":
                raise SteerError(409, "Already sent to the agent")
            return item
    raise SteerError(404, "Queued message not found")


def edit(session_id: str, item_id: str, text: Any) -> Dict[str, Any]:
    value = _clean(text)

    def _edit(st):
        item = _find(st, item_id)
        item["text"] = value
        item["edited_at"] = time.time()
        return dict(item)
    return public(update(session_id, _edit))


def remove(session_id: str, item_id: str) -> Dict[str, Any]:
    def _remove(st):
        item = _find(st, item_id)
        st["items"] = [i for i in st["items"] if i is not item]
        return item
    return public(update(session_id, _remove))


def claim(session_id: str) -> List[Dict[str, Any]]:
    """Atomically remove and return waiting items, oldest first."""
    if not _exists(session_id):
        return []

    def _claim(st):
        out = [i for i in st["items"] if i.get("status") == "queued"]
        st["items"] = [i for i in st["items"] if i.get("status") != "queued"]
        return out
    return [public(i) for i in update(session_id, _claim)]


# ── the running turn ──────────────────────────────────────────────────────


def _requeue(items: List[Dict[str, Any]]) -> None:
    for item in items:
        item["status"] = "queued"
        for key in ("taken_round", "taken_at", "turn"):
            item.pop(key, None)


def begin_turn(session_id: str) -> Optional[str]:
    """Start turn; returns id. Requeues items stale dead turns took."""
    if not session_id:
        return None
    sid = str(session_id)
    turn = uuid.uuid4().hex
    with _LOCK:
        live = _LIVE_TURNS.setdefault(sid, set())
        if _exists(sid):
            def _stale(st):
                _requeue([i for i in st["items"]
                          if i.get("status") == "taken" and i.get("turn") not in live])
            update(sid, _stale)
        live.add(turn)
        _TURN_ID[sid] = turn
        _TURN_START[sid] = time.time()
    return turn


def bind_turn(session_id: str, turn: Optional[str]) -> None:
    """Bind ``turn`` to this context (stream task)."""
    if session_id and turn:
        _BOUND_TURN.set((str(session_id), turn))


def _current_turn(session_id: str) -> Optional[str]:
    bound = _BOUND_TURN.get()
    if bound and bound[0] == str(session_id):
        return bound[1]
    with _LOCK:
        return _TURN_ID.get(str(session_id))


def end_turn(session_id: str, turn: Optional[str]) -> List[Dict[str, Any]]:
    """Turn ended: requeue its unsaved taken items; returns them."""
    if not session_id or not turn:
        return []
    sid = str(session_id)
    with _LOCK:
        live = _LIVE_TURNS.get(sid)
        if live is not None:
            live.discard(turn)
            if not live:
                _LIVE_TURNS.pop(sid, None)
        if _TURN_ID.get(sid) == turn:
            _TURN_ID.pop(sid, None)
        if not _exists(sid):
            return []

        def _release(st):
            back = [i for i in st["items"] if i.get("status") == "taken" and i.get("turn") == turn]
            _requeue(back)
            return [public(i) for i in back]
        released = update(sid, _release)
    if released:
        logger.info("[steer] %d queued message(s) of an unsaved turn back in the queue (%s)", len(released), sid)
    return released


def take(session_id: str, round_num: int, *, continuation: bool = False,
         turn: Optional[str] = None) -> List[Dict[str, Any]]:
    """Mark waiting items taken at step boundary; returns ``{id, text, round, at}``."""
    if not session_id or not _exists(session_id):
        return []
    since = None
    if round_num <= 1 and not continuation:
        with _LOCK:
            since = _TURN_START.get(str(session_id))
        if since is None:
            return []
    if turn is None:
        turn = _current_turn(session_id)

    def _take(st):
        now = time.time()
        out = []
        for item in st["items"]:
            if item.get("status") != "queued" or item.get("back"):
                continue
            if since is not None and float(item.get("created_at") or 0) < since:
                continue
            item.update(status="taken", taken_round=int(round_num), taken_at=now, turn=turn)
            out.append({"id": item["id"], "text": item["text"], "round": int(round_num), "at": now,
                        **({"meta": item["meta"]} if item.get("meta") else {})})
        return out
    return update(session_id, _take)


def message(taken: List[Dict[str, Any]]) -> Dict[str, Any]:
    """Model-facing user message for one boundary."""
    texts = "\n\n".join(str(t.get("text") or "").strip() for t in taken if str(t.get("text") or "").strip())
    return {"role": "user", "content": f"{texts}\n{STEER_TAIL}", "metadata": {"steer": True}}


def take_delivered(session_id: str, turn: Any = _CURRENT) -> List[Dict[str, Any]]:
    """Pop items taken by ``turn`` for row ``steer_messages``; other turns' stay."""
    if not session_id or not _exists(session_id):
        return []
    if turn is _CURRENT:
        turn = _current_turn(session_id)

    def _take(st):
        out = [i for i in st["items"] if i.get("status") == "taken" and i.get("turn") == turn]
        st["items"] = [i for i in st["items"] if not any(i is o for o in out)]
        return out
    taken = update(session_id, _take)
    return [{"id": i["id"], "text": i.get("text") or "", "round": int(i.get("taken_round") or 1),
             "at": i.get("taken_at"), **({"meta": i["meta"]} if i.get("meta") else {})}
            for i in sorted(taken, key=lambda i: (i.get("taken_at") or 0))]


# ── model-facing context of saved rows ────────────────────────────────────


def expand_steer(message_dict: Dict[str, Any]) -> List[Dict[str, Any]]:
    """Context expansion: row's steer messages before it, framed as sent."""
    md = message_dict.get("metadata") or {}
    is_answer = message_dict.get("role") == "assistant"
    steer = md.get("steer_messages") if is_answer else None
    taken = md.get("step_context") if is_answer else None
    steer = steer if isinstance(steer, list) else []
    taken = taken if isinstance(taken, list) else []
    if (not steer and not taken) or md.get("_ninfer_wire_active"):
        return [message_dict]
    by_round: Dict[int, List[Dict[str, Any]]] = {}
    for item in steer:
        if isinstance(item, dict) and str(item.get("text") or "").strip():
            by_round.setdefault(int(item.get("round") or 1), []).append(item)
    ctx_round: Dict[int, List[Dict[str, Any]]] = {}
    for item in taken:
        if isinstance(item, dict) and item.get("role") and item.get("content"):
            ctx_round.setdefault(int(item.get("round") or 1), []).append(
                {k: item[k] for k in ("role", "content", "metadata") if k in item})
    parts: List[Dict[str, Any]] = []
    for r in sorted(set(by_round) | set(ctx_round)):
        if r in by_round:
            parts.append(message(by_round[r]))
        parts.extend(ctx_round.get(r, []))
    return [*parts, message_dict]
