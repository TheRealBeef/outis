"""Chat queue.

Queued messages start one at a time as server-side user turns (one-time ticket, in-process post).
An item runs from its first turn until its chat is idle: no turn, no live helper, no waiting
or firing continuation. Waiting card = attention; failures move on. Restart: running item
interrupted, owner's queue paused.
"""
from __future__ import annotations

import asyncio
import contextvars
import json
import logging
import uuid
from dataclasses import dataclass, field, replace
from datetime import datetime, timedelta, timezone
from typing import Any, Dict, List, Optional, Tuple
from core.jsonutil import loads_or

logger = logging.getLogger(__name__)

KINDS = ("new", "followup")
START_KINDS = ("free", "after_chat", "time")
STATUSES = ("queued", "running", "done", "failed", "attention", "cancelled", "interrupted")
TERMINAL = ("done", "failed", "attention", "cancelled", "interrupted")
RETRYABLE = ("failed", "attention", "cancelled", "interrupted")
TICKET_PREFIX = "queue:"
STATUS_TEXT = {"queued": "Queued", "running": "Running", "done": "Done", "failed": "Failed",
               "attention": "Needs you", "cancelled": "Cancelled", "interrupted": "Interrupted"}

_APP = None
_KICK: Optional[asyncio.Event] = None
_LOOP: Optional[asyncio.AbstractEventLoop] = None
_RUNNER: Optional[asyncio.Task] = None
_IN_FLIGHT: set = set()
_TASKS: set = set()
_ENDS: Dict[str, dict] = {}
_RETRY_AT: Dict[str, datetime] = {}
_FORCE: set = set()
_PRIORITY: set = set()


def _utcnow() -> datetime:
    return datetime.now(timezone.utc).replace(tzinfo=None)


def _owner(value: Any) -> str:
    from core.owner_identity import row_owner
    return row_owner(value)


def _db():
    from core.database import SessionLocal
    return SessionLocal()


def _iso(value: Optional[datetime]) -> Optional[str]:
    from core.database import utc_iso
    return utc_iso(value, z=True)


def _owner_rows(db, model, owner: Any):
    from core.owner_identity import owner_clause, row_owner
    return db.query(model).filter(owner_clause(model.owner, row_owner(owner), empty="ownerless"))


# ── views ─────────────────────────────────────────────────────────────────

def _chat_names(db, ids) -> Dict[str, str]:
    from core.database import Session as DbSession
    ids = [i for i in set(ids) if i]
    if not ids:
        return {}
    return {r.id: str(r.name or "") for r in db.query(DbSession.id, DbSession.name).filter(DbSession.id.in_(ids))}


def _local_text(at: Optional[datetime]) -> str:
    if at is None:
        return ""
    from src.agent.wakeups import _local_clock
    return _local_clock(at)


def start_text(row, names: Dict[str, str]) -> str:
    if row.start_kind == "time":
        return f"at {_local_text(row.start_at)}" if row.start_at else "at a time"
    if row.start_kind == "after_chat":
        if row.start_session_id == row.session_id:
            return "when this chat is idle"
        return f"after {names.get(row.start_session_id) or 'a chat'} finishes"
    return "when free"


def _view(row, names: Dict[str, str]) -> Dict[str, Any]:
    try:
        req = loads_or(row.request_json, {})
    except ValueError:
        req = {}
    try:
        files = len(json.loads(req.get("attachments") or "[]"))
    except (ValueError, TypeError):
        files = 0
    return {"id": row.id, "kind": row.kind, "session_id": row.session_id,
            "chat": names.get(row.session_id) or "a chat", "message": row.message or "",
            "start_kind": row.start_kind, "start_session_id": row.start_session_id,
            "start_chat": names.get(row.start_session_id or "", ""), "start_at": _iso(row.start_at),
            "start_text": start_text(row, names), "position": int(row.position or 0),
            "status": row.status, "status_text": STATUS_TEXT.get(row.status, row.status),
            "reason": row.reason or "", "result": row.result or "", "plan_state": str(req.get("plan_state") or ""),
            "persona": str(req.get("preset_id") or ""), "files": files,
            "created_at": _iso(row.created_at), "started_at": _iso(row.started_at),
            "finished_at": _iso(row.finished_at)}


def _state_row(db, owner: Any, *, create: bool = False):
    from core.database import ChatQueueState
    key = _owner(owner)
    row = db.query(ChatQueueState).filter(ChatQueueState.owner == key).first()
    if row is None and create:
        row = ChatQueueState(owner=key)
        db.add(row)
        db.flush()
    return row


def _state_view(row) -> Dict[str, Any]:
    if row is None:
        return {"paused": False, "paused_reason": "", "hold_clock": "", "hold_until": None,
                "digest_clock": "", "last_digest": None}
    try:
        digest = json.loads(row.last_digest) if row.last_digest else None
    except ValueError:
        digest = None
    return {"paused": bool(row.paused), "paused_reason": row.paused_reason or "",
            "hold_clock": row.hold_clock or "" if row.hold_until else "",
            "hold_until": _iso(row.hold_until), "digest_clock": row.digest_clock or "",
            "last_digest": digest}


def listing(owner: Any) -> Dict[str, Any]:
    """Queue tab: live items in order, recent finished ones, switches."""
    from core.database import ChatQueueItem
    from src.constants import QUEUE_RECENT_SHOWN
    db = _db()
    try:
        live = (_owner_rows(db, ChatQueueItem, owner).filter(ChatQueueItem.status.in_(("queued", "running")))
                .order_by(ChatQueueItem.position, ChatQueueItem.created_at).all())
        done = (_owner_rows(db, ChatQueueItem, owner).filter(ChatQueueItem.status.in_(TERMINAL))
                .order_by(ChatQueueItem.finished_at.desc()).limit(QUEUE_RECENT_SHOWN).all())
        rows = live + done
        names = _chat_names(db, [r.session_id for r in rows] + [r.start_session_id for r in rows])
        live.sort(key=lambda r: (r.status != "running", r.position or 0))
        return {"items": [_view(r, names) for r in live], "recent": [_view(r, names) for r in done],
                "state": _state_view(_state_row(db, owner))}
    finally:
        db.close()


def for_chat(owner: Any, session_id: str) -> List[Dict[str, Any]]:
    """Queued / running items of one chat (composer indicator)."""
    from core.database import ChatQueueItem
    db = _db()
    try:
        rows = (_owner_rows(db, ChatQueueItem, owner)
                .filter(ChatQueueItem.session_id == session_id, ChatQueueItem.status.in_(("queued", "running")))
                .order_by(ChatQueueItem.position).all())
        names = _chat_names(db, [session_id] + [r.start_session_id for r in rows])
        return [_view(r, names) for r in rows]
    finally:
        db.close()


def live_summary(owner: Any) -> Dict[str, Any]:
    """Owner's running + waiting items in queue order, and pause / hold (composer Background tab)."""
    from core.database import ChatQueueItem
    db = _db()
    try:
        rows = (_owner_rows(db, ChatQueueItem, owner).filter(ChatQueueItem.status.in_(("queued", "running")))
                .order_by(ChatQueueItem.position, ChatQueueItem.created_at).all())
        rows.sort(key=lambda r: (r.status != "running", r.position or 0))
        names = _chat_names(db, [r.session_id for r in rows] + [r.start_session_id for r in rows])
        st = _state_view(_state_row(db, owner)) if rows else _state_view(None)
        items = [{k: v[k] for k in ("id", "kind", "session_id", "chat", "status", "start_text", "started_at")}
                 for v in (_view(r, names) for r in rows)]
        return {"items": items, "paused": st["paused"], "hold_clock": st["hold_clock"]}
    finally:
        db.close()


def get(item_id: str, owner: Any = None) -> Optional[Dict[str, Any]]:
    from core.database import ChatQueueItem
    db = _db()
    try:
        q = db.query(ChatQueueItem).filter(ChatQueueItem.id == item_id)
        row = q.first()
        if row is None or (owner is not None and _owner(row.owner) != _owner(owner)):
            return None
        return _view(row, _chat_names(db, [row.session_id, row.start_session_id]))
    finally:
        db.close()


# ── adding and editing ────────────────────────────────────────────────────

def _clean_request(request: Optional[dict]) -> Dict[str, str]:
    from src.constants import QUEUE_REQUEST_FIELDS
    out: Dict[str, str] = {}
    for key, value in (request or {}).items():
        if key not in QUEUE_REQUEST_FIELDS or value in (None, ""):
            continue
        out[key] = value if isinstance(value, str) else json.dumps(value)
    return out


def seal_tools(owner: Any) -> str:
    """Owner's tool ceiling now (inventory minus Agent Tools switches / privileges)."""
    from src.tools.runtime.authority import turn_tool_inventory
    from src.tools.turn_contract import canonical_tool
    from src.trust.security import run_denied_tools
    denied = {canonical_tool(str(n)) for n in run_denied_tools(owner or None) if n}
    tools = sorted(n for n in turn_tool_inventory() if n and n not in denied)
    return json.dumps({"tools": tools, "denied": sorted(denied)})


def _parse_start(start_kind: Any, start_session_id: Any, start_at: Any) -> Tuple[str, Optional[str], Optional[datetime], str]:
    kind = str(start_kind or "free").strip()
    if kind not in START_KINDS:
        return "", None, None, f"Start condition must be one of {', '.join(START_KINDS)}."
    if kind == "after_chat":
        sid = str(start_session_id or "").strip()
        if not sid:
            return "", None, None, "Pick the chat to wait for."
        return kind, sid, None, ""
    if kind == "time":
        try:
            at = datetime.fromisoformat(str(start_at or "").strip().replace("Z", "+00:00"))
        except ValueError:
            return "", None, None, "Pick a date and time."
        if at.tzinfo is not None:
            at = at.astimezone(timezone.utc).replace(tzinfo=None)
        return kind, None, at, ""
    return "free", None, None, ""


def _next_position(db, owner: Any) -> int:
    from core.database import ChatQueueItem
    from sqlalchemy import func
    top = (_owner_rows(db, ChatQueueItem, owner).filter(ChatQueueItem.status.in_(("queued", "running")))
           .with_entities(func.max(ChatQueueItem.position)).scalar())
    return int(top or 0) + 1


def add(owner: Any, session_id: str, *, kind: str, message: str, request: Optional[dict] = None,
        start_kind: Any = "free", start_session_id: Any = None, start_at: Any = None,
        authority_json: Optional[str] = None) -> Dict[str, Any]:
    """Queue ``message`` for chat ``session_id``. Returns {item} or {error, status}."""
    from core.database import ChatQueueItem
    if kind not in KINDS:
        return {"error": "kind must be new or followup.", "status": 400}
    req = _clean_request(request)
    text = str(message or "")
    try:
        has_files = bool(json.loads(req.get("attachments") or "[]"))
    except (ValueError, TypeError):
        has_files = False
    if not text.strip() and not has_files:
        return {"error": "Write the message to queue.", "status": 400}
    sk, ssid, sat, err = _parse_start(start_kind, start_session_id, start_at)
    if err:
        return {"error": err, "status": 400}
    why = _chat_unusable(session_id)
    if why:
        return {"error": f"Can't queue here: {why}.", "status": 409}
    if authority_json is None:
        authority_json = seal_tools(owner)
    db = _db()
    try:
        row = ChatQueueItem(id=uuid.uuid4().hex[:12], owner=_owner(owner) or None, session_id=session_id,
                            kind=kind, message=text, request_json=json.dumps(req), authority_json=authority_json,
                            start_kind=sk, start_session_id=ssid, start_at=sat,
                            position=_next_position(db, owner), status="queued")
        db.add(row)
        db.commit()
        view = _view(row, _chat_names(db, [row.session_id, row.start_session_id]))
    finally:
        db.close()
    _log(session_id, owner, "queue_added", view["id"], f"{sk}: {text[:200]}")
    kick()
    return {"item": view}


def update(owner: Any, item_id: str, *, message: Any = None, start_kind: Any = None,
           start_session_id: Any = None, start_at: Any = None) -> Dict[str, Any]:
    """Edit a queued item's message / start condition."""
    from core.database import ChatQueueItem
    db = _db()
    try:
        row = _owner_rows(db, ChatQueueItem, owner).filter(ChatQueueItem.id == item_id).first()
        if row is None:
            return {"error": "No such queued item.", "status": 404}
        if row.status != "queued":
            return {"error": "Only waiting items can be edited.", "status": 409}
        if message is not None:
            if not str(message).strip():
                return {"error": "The message can't be empty.", "status": 400}
            row.message = str(message)
        if start_kind is not None:
            sk, ssid, sat, err = _parse_start(start_kind, start_session_id, start_at)
            if err:
                return {"error": err, "status": 400}
            row.start_kind, row.start_session_id, row.start_at = sk, ssid, sat
        db.commit()
        view = _view(row, _chat_names(db, [row.session_id, row.start_session_id]))
    finally:
        db.close()
    kick()
    return {"item": view}


def reorder(owner: Any, ids: List[str]) -> Dict[str, Any]:
    """Waiting items take the order of ``ids`` (others keep theirs, after)."""
    from core.database import ChatQueueItem
    db = _db()
    try:
        rows = (_owner_rows(db, ChatQueueItem, owner).filter(ChatQueueItem.status.in_(("queued", "running")))
                .order_by(ChatQueueItem.position, ChatQueueItem.created_at).all())
        by_id = {r.id: r for r in rows}
        wanted = [by_id[i] for i in dict.fromkeys(str(x) for x in ids or []) if i in by_id]
        rest = [r for r in rows if r not in wanted]
        for pos, row in enumerate(wanted + rest, start=1):
            row.position = pos
        db.commit()
    finally:
        db.close()
    kick()
    return listing(owner)


def remove(owner: Any, item_id: str) -> Dict[str, Any]:
    """Drop a waiting or finished item. A running one: ``stop``."""
    from core.database import ChatQueueItem
    db = _db()
    try:
        row = _owner_rows(db, ChatQueueItem, owner).filter(ChatQueueItem.id == item_id).first()
        if row is None:
            return {"error": "No such queued item.", "status": 404}
        if row.status == "running":
            return {"error": "It is running; stop it instead.", "status": 409}
        sid = row.session_id
        db.delete(row)
        db.commit()
    finally:
        db.close()
    _FORCE.discard(item_id)
    _log(sid, owner, "queue_removed", item_id, "")
    kick()
    return {"removed": item_id}


def stop(owner: Any, item_id: str) -> Dict[str, Any]:
    """Running item: stop its chat's work, mark cancelled; the queue moves on."""
    from core.database import ChatQueueItem
    db = _db()
    try:
        row = _owner_rows(db, ChatQueueItem, owner).filter(ChatQueueItem.id == item_id).first()
        if row is None:
            return {"error": "No such queued item.", "status": 404}
        if row.status != "running":
            return {"error": "It isn't running.", "status": 409}
        sid = row.session_id
    finally:
        db.close()
    try:
        from src.agent import autonomy, runs as agent_runs
        autonomy.stop_chat(sid, owner, by="user", reason="stopped from the queue")
        run_id = agent_runs.get_run_id(sid)
        if run_id:
            agent_runs.stop(sid, run_id)
    except Exception:
        logger.debug("queue stop: chat %s not stopped", sid, exc_info=True)
    _finish(item_id, "cancelled", "stopped by you")
    return {"item": get(item_id)}


def run_now(owner: Any, item_id: str) -> Dict[str, Any]:
    """Start now (skips its condition, pause and hold); next if another runs. Retries finished ones."""
    from core.database import ChatQueueItem
    db = _db()
    try:
        row = _owner_rows(db, ChatQueueItem, owner).filter(ChatQueueItem.id == item_id).first()
        if row is None:
            return {"error": "No such queued item.", "status": 404}
        if row.status == "running":
            return {"error": "It is running already.", "status": 409}
        if row.status == "done":
            return {"error": "It ran already; queue the message again to repeat it.", "status": 409}
        if row.status in RETRYABLE:
            row.status, row.reason, row.result = "queued", None, None
            row.started_at = row.finished_at = None
            row.digested = False
        others = (_owner_rows(db, ChatQueueItem, owner)
                  .filter(ChatQueueItem.status.in_(("queued", "running")), ChatQueueItem.id != row.id).all())
        row.position = min([r.position or 0 for r in others] + [1]) - 1
        db.commit()
        busy = _running_id() is not None
    finally:
        db.close()
    _FORCE.add(item_id)
    _RETRY_AT.pop(item_id, None)
    kick()
    return {"item": get(item_id), "next": busy}


# ── queue switches ────────────────────────────────────────────────────────

def state(owner: Any) -> Dict[str, Any]:
    db = _db()
    try:
        return _state_view(_state_row(db, owner))
    finally:
        db.close()


def set_paused(owner: Any, paused: bool) -> Dict[str, Any]:
    db = _db()
    try:
        row = _state_row(db, owner, create=True)
        row.paused = bool(paused)
        row.paused_reason = "paused by you" if paused else None
        db.commit()
        view = _state_view(row)
    finally:
        db.close()
    kick()
    return view


def _zone(name: Optional[str]):
    try:
        from zoneinfo import ZoneInfo
        if name:
            return ZoneInfo(str(name))
    except Exception:
        pass
    try:
        from src.automations.scheduler import default_automation_timezone
        from zoneinfo import ZoneInfo
        auto = default_automation_timezone()
        if auto:
            return ZoneInfo(auto)
    except Exception:
        pass
    from src.settings.user_time import user_timezone
    return user_timezone()


def _clock(value: Any) -> Optional[str]:
    text = str(value or "").strip()
    try:
        hh, mm = text.split(":")
        h, m = int(hh), int(mm)
    except ValueError:
        return None
    return f"{h:02d}:{m:02d}" if 0 <= h < 24 and 0 <= m < 60 else None


def next_clock(clock: str, tz: Optional[str], now: Optional[datetime] = None) -> datetime:
    """Next UTC instant of local HH:MM in ``tz``."""
    now = now or _utcnow()
    zone = _zone(tz)
    local = now.replace(tzinfo=timezone.utc).astimezone(zone)
    h, m = (int(x) for x in clock.split(":"))
    at = local.replace(hour=h, minute=m, second=0, microsecond=0)
    if at <= local:
        at = at + timedelta(days=1)
    return at.astimezone(timezone.utc).replace(tzinfo=None)


def set_hold(owner: Any, clock: Any, tz: Optional[str] = None) -> Dict[str, Any]:
    """"Start queue at HH:MM": nothing starts before its next occurrence (one-shot). Empty = off."""
    value = _clock(clock) if clock not in (None, "", False) else None
    if clock not in (None, "", False) and value is None:
        return {"error": "Use HH:MM.", "status": 400}
    db = _db()
    try:
        row = _state_row(db, owner, create=True)
        row.hold_clock = value
        row.hold_until = next_clock(value, tz) if value else None
        if tz:
            row.tz = str(tz)[:80]
        db.commit()
        view = _state_view(row)
    finally:
        db.close()
    kick()
    return view


def set_digest(owner: Any, clock: Any, tz: Optional[str] = None) -> Dict[str, Any]:
    """Digest at a daily HH:MM, or (empty) when the queue drains."""
    value = _clock(clock) if clock not in (None, "", False) else None
    if clock not in (None, "", False) and value is None:
        return {"error": "Use HH:MM.", "status": 400}
    db = _db()
    try:
        row = _state_row(db, owner, create=True)
        row.digest_clock = value
        if tz:
            row.tz = str(tz)[:80]
        db.commit()
        view = _state_view(row)
    finally:
        db.close()
    return view


# ── chat state ────────────────────────────────────────────────────────────

def _chat_unusable(session_id: str) -> str:
    """'' when a queued turn may start there (chat-mode chats included). Archive / Trash reasons hold the item."""
    from core.database import Session as DbSession
    from src.constants import CHAT_ARCHIVED_REASON, CHAT_TRASHED_REASON
    db = _db()
    try:
        row = db.query(DbSession).filter(DbSession.id == session_id).first()
    finally:
        db.close()
    if row is None:
        return "the chat is gone"
    if getattr(row, "trashed_at", None) is not None:
        return CHAT_TRASHED_REASON
    try:
        from src.projects import store as _projects
        why = _projects.hold_reason(_projects.project_of_session(session_id, getattr(row, "owner", "") or ""))
        if why:
            return why
    except Exception:
        pass
    if getattr(row, "archived", False):
        return CHAT_ARCHIVED_REASON
    return ""


def _held(why: str) -> bool:
    from src.constants import LIFECYCLE_HOLD_REASONS
    return bool(why) and why in LIFECYCLE_HOLD_REASONS


def chat_live(session_id: str, *, paused: bool = False) -> str:
    """'' when the chat is idle, else what keeps it going (turn, helper, waiting continuation). ``paused``: a paused
    helper counts too (it is not finished, but it holds up no other chat)."""
    from core.database import ChatHelper, ChatWakeup
    try:
        from src.agent import runs as agent_runs
        if agent_runs.is_active(session_id):
            return "a turn runs"
        if agent_runs.is_preparing(session_id):
            return "a turn starts"
    except Exception:
        pass
    try:
        from src.agent import wakeups
        if session_id in wakeups._FIRING:
            return "a continuation starts"
    except Exception:
        pass
    try:
        from src.agent import goals
        goal = goals.active(session_id)
        if goal is not None and goal.get("checking"):
            return "the goal check runs"
    except Exception:
        pass
    db = _db()
    try:
        if db.query(ChatHelper.id).filter(ChatHelper.session_id == session_id,
                                          ChatHelper.status.in_(("queued", "running"))).first():
            return "helpers run"
        if paused and any(not loads_or(p, {}).get("ask_user") for (p,) in db.query(ChatHelper.pause).filter(
                ChatHelper.session_id == session_id, ChatHelper.status == "paused")):
            return "a helper is paused"
        from datetime import datetime, timedelta, timezone
        from src.constants import QUEUE_TIME_WAKEUP_GRACE_MINUTES
        horizon = datetime.now(timezone.utc).replace(tzinfo=None) + timedelta(minutes=QUEUE_TIME_WAKEUP_GRACE_MINUTES)
        row = db.query(ChatWakeup).filter(
            ChatWakeup.session_id == session_id,
            ChatWakeup.status.in_(("pending", "due", "firing")),
            ~((ChatWakeup.status == "pending") & (ChatWakeup.kind == "time") & (ChatWakeup.due_at > horizon)),
        ).first()
        if row is not None:
            from src.agent.wakeups import describe
            return f"a continuation waits ({describe(row.kind, row.arg, row.due_at)})"
    finally:
        db.close()
    return ""


def turn_running(session_id: str) -> bool:
    """A turn runs or is being started in the chat now."""
    try:
        from src.agent import runs as agent_runs, wakeups
        return bool(agent_runs.is_busy(session_id) or session_id in wakeups._FIRING)
    except Exception:
        return False


def chat_busy(session_id: str) -> bool:
    """A queued message must wait: turn running or about to (due / firing / turn_end continuation)."""
    from core.database import ChatWakeup
    if turn_running(session_id):
        return True
    db = _db()
    try:
        return db.query(ChatWakeup.id).filter(
            ChatWakeup.session_id == session_id,
            (ChatWakeup.status.in_(("due", "firing")))
            | ((ChatWakeup.status == "pending") & ChatWakeup.kind.in_(("turn_end", "helper_result")))).first() is not None
    finally:
        db.close()


def _waiting_helper(session_id: str) -> bool:
    """A helper waits for the user: an approval card, or paused twice without progress."""
    from core.database import ChatHelper
    db = _db()
    try:
        return db.query(ChatHelper.id).filter(ChatHelper.session_id == session_id,
                                              ChatHelper.status.in_(("waiting", "paused"))).first() is not None
    finally:
        db.close()


def note_turn_end(obs: Any, *, stopped: bool = False) -> None:
    """Turn ended in ``obs.session_id`` (autonomy.on_turn_end): outcome kept, runner kicked."""
    try:
        sid = str(getattr(obs, "session_id", "") or "")
        if not sid:
            return
        _ENDS[sid] = {"awaiting_user": bool(getattr(obs, "awaiting_user", False)),
                      "waiting": str(getattr(obs, "waiting", "") or ""),
                      "errored": bool(getattr(obs, "errored", False)) and not stopped,
                      "stopped": bool(stopped), "at": _utcnow()}
        if len(_ENDS) > 500:
            _ENDS.clear()
        kick()
    except Exception:
        logger.debug("queue turn end not noted", exc_info=True)


# ── the queued turn the chat route runs ───────────────────────────────────

@dataclass
class QueuedTurn:
    id: str
    session_id: str
    tools: frozenset = field(default_factory=frozenset)
    denied: frozenset = field(default_factory=frozenset)
    sealed: bool = False

    def meta(self) -> Dict[str, Any]:
        return {"id": self.id, "kind": "queue", "origin": "queue"}

    def tool_ceiling(self, owner: Any) -> Optional[Tuple[frozenset, bool]]:
        """(tool names, MCP off) allowed when it was queued; None if unsealed."""
        if not self.sealed:
            return None
        from src.constants import TURN_LOCAL_TOOLS
        return frozenset(self.tools | TURN_LOCAL_TOOLS), False

    def seal(self, fresh):
        """Turn authority: the chat's current ∩ the owner's tools at queue time."""
        if not self.sealed:
            return fresh
        from src.constants import TURN_LOCAL_TOOLS
        allowed = self.tools | TURN_LOCAL_TOOLS
        return replace(fresh, grants=tuple(g for g in fresh.grants if g.tool in allowed),
                       denied=frozenset(fresh.denied) | (self.denied - TURN_LOCAL_TOOLS))


def claim_for_request(request: Any, *, session_id: str, owner: Any, item_id: str) -> Optional[QueuedTurn]:
    """Route check for ``resume_kind=queue``: valid ticket, item running in this chat."""
    from core.database import ChatQueueItem
    from src.agent import wakeups
    token = request.headers.get(wakeups.TICKET_HEADER) if request is not None else None
    if not wakeups.claim_ticket(token, session_id=session_id, wakeup_id=TICKET_PREFIX + str(item_id), owner=owner):
        return None
    db = _db()
    try:
        row = db.query(ChatQueueItem).filter(ChatQueueItem.id == item_id,
                                             ChatQueueItem.session_id == session_id).first()
        if row is None or row.status != "running":
            return None
        try:
            sealed = json.loads(row.authority_json) if row.authority_json else None
        except ValueError:
            sealed = {"tools": [], "denied": []}
        if not isinstance(sealed, dict):
            return QueuedTurn(id=row.id, session_id=session_id)
        return QueuedTurn(id=row.id, session_id=session_id, sealed=True,
                          tools=frozenset(str(t) for t in sealed.get("tools") or []),
                          denied=frozenset(str(t) for t in sealed.get("denied") or []))
    finally:
        db.close()


# ── runner ────────────────────────────────────────────────────────────────

def bind_app(app) -> None:
    global _APP
    _APP = app


WAKE_CHANNEL = "chat_queue"


def kick() -> None:
    """Runner pass now; other processes through core.wake_signal ."""
    _wake_local()
    from core import wake_signal
    wake_signal.notify(WAKE_CHANNEL)


def _wake_local() -> None:
    if _KICK is None:
        return
    try:
        loop = _LOOP
        try:
            running = asyncio.get_running_loop()
        except RuntimeError:
            running = None
        if loop is not None and running is not loop and not loop.is_closed():
            loop.call_soon_threadsafe(_KICK.set)
        else:
            _KICK.set()
    except Exception:
        pass


def start() -> Optional[asyncio.Task]:
    """Start the runner (app startup); interrupted items recovered first."""
    global _RUNNER, _KICK, _LOOP
    if _RUNNER is not None and not _RUNNER.done():
        return _RUNNER
    _KICK = asyncio.Event()
    _LOOP = asyncio.get_running_loop()
    from core import wake_signal
    wake_signal.subscribe(WAKE_CHANNEL, _wake_local)
    try:
        recover()
    except Exception:
        logger.warning("queue recovery failed", exc_info=True)
    _RUNNER = _LOOP.create_task(_loop(), context=contextvars.Context())
    return _RUNNER


async def stop_runner() -> None:
    global _RUNNER
    if _RUNNER is not None:
        _RUNNER.cancel()
        try:
            await _RUNNER
        except (asyncio.CancelledError, Exception):
            pass
    _RUNNER = None
    for task in list(_TASKS):
        task.cancel()


def recover() -> List[str]:
    """After restart: running items interrupted, their owners' queues paused."""
    from core.database import ChatQueueItem
    db = _db()
    try:
        rows = db.query(ChatQueueItem).filter(ChatQueueItem.status == "running").all()
        names = _chat_names(db, [r.session_id for r in rows])
        out = []
        for row in rows:
            row.status, row.reason, row.finished_at = "interrupted", "Outis restarted while it ran", _utcnow()
            st = _state_row(db, row.owner, create=True)
            st.paused = True
            st.paused_reason = f"paused after a restart ({names.get(row.session_id) or 'a chat'} was interrupted)"
            out.append(row.id)
        db.commit()
        return out
    finally:
        db.close()


async def _loop() -> None:
    from src.constants import QUEUE_IDLE_POLL_SECONDS, QUEUE_POLL_SECONDS
    while True:
        busy = True
        try:
            await tick()
            busy = await asyncio.to_thread(_has_work)
        except asyncio.CancelledError:
            raise
        except Exception:
            logger.warning("queue tick failed", exc_info=True)
        try:
            await asyncio.wait_for(_KICK.wait(), timeout=QUEUE_POLL_SECONDS if busy else QUEUE_IDLE_POLL_SECONDS)
        except asyncio.TimeoutError:
            pass
        _KICK.clear()


def _has_work() -> bool:
    """Any item queued, running or awaiting its digest."""
    from sqlalchemy import and_, or_
    from core.database import ChatQueueItem
    db = _db()
    try:
        return db.query(ChatQueueItem.id).filter(or_(
            ChatQueueItem.status.in_(("queued", "running")),
            and_(ChatQueueItem.status.in_(TERMINAL), ChatQueueItem.digested.is_(False)))).first() is not None
    finally:
        db.close()


def _running_id() -> Optional[str]:
    from core.database import ChatQueueItem
    db = _db()
    try:
        row = db.query(ChatQueueItem.id).filter(ChatQueueItem.status == "running").first()
        return row[0] if row else None
    finally:
        db.close()


def _finish(item_id: str, status: str, reason: str = "") -> None:
    from core.database import ChatQueueItem
    from src.constants import QUEUE_RESULT_CHARS
    db = _db()
    try:
        row = db.query(ChatQueueItem).filter(ChatQueueItem.id == item_id).first()
        if row is None or row.status in TERMINAL:
            return
        sid, owner = row.session_id, row.owner
        row.status, row.reason, row.finished_at = status, reason or None, _utcnow()
        try:
            from src.agent.autonomy import _last_answer
            row.result = " ".join(_last_answer(sid)[1].split())[:QUEUE_RESULT_CHARS] or None
        except Exception:
            pass
        db.commit()
    finally:
        db.close()
    _FORCE.discard(item_id)
    _RETRY_AT.pop(item_id, None)
    _log(sid, owner, f"queue_{status}", item_id, reason)
    kick()


def _settle_running(now: datetime) -> Optional[str]:
    """Running item: finished when its chat went idle. Returns the id still running."""
    from core.database import ChatQueueItem
    db = _db()
    try:
        row = db.query(ChatQueueItem).filter(ChatQueueItem.status == "running").first()
        if row is None:
            return None
        item_id, sid = row.id, row.session_id
    finally:
        db.close()
    if item_id in _IN_FLIGHT:
        return item_id
    why = _chat_unusable(sid)
    if why and not _held(why):
        _finish(item_id, "failed", why)
        return None
    end = _ENDS.get(sid) or {}
    if end.get("awaiting_user") and not turn_running(sid):
        from src.agent.autonomy import _WAITING_TEXT
        _finish(item_id, "attention", _WAITING_TEXT.get(end.get("waiting") or "", "A card waits for you."))
        return None
    if chat_live(sid):
        return item_id
    if _waiting_helper(sid):
        from src.agent.autonomy import _WAITING_TEXT
        _finish(item_id, "attention", _WAITING_TEXT.get(end.get("waiting") or "", "A card waits for you."))
    elif end.get("errored"):
        _finish(item_id, "failed", "the turn ended in an error")
    elif end.get("stopped"):
        _finish(item_id, "done", "stopped")
    else:
        _finish(item_id, "done")
    return None


def _ready(row, now: datetime, live_ids: set) -> bool:
    if row.id in _FORCE:
        return True
    if row.start_kind == "time":
        return row.start_at is None or row.start_at <= now
    if row.start_kind == "after_chat" and row.start_session_id:
        target = row.start_session_id
        if target != row.session_id and chat_live(target, paused=True):
            return False
        return not any(sid == target for iid, sid in live_ids if iid != row.id)
    return True


def defer_wakeup(session_id: str) -> bool:
    """Time wakeup due while a queued item runs in another chat: wait, then go next."""
    from core.database import ChatQueueItem
    db = _db()
    try:
        running = db.query(ChatQueueItem.session_id).filter(ChatQueueItem.status == "running").first()
    finally:
        db.close()
    if running is None or running[0] == session_id:
        return False
    _PRIORITY.add(session_id)
    return True


def _priority_waiting() -> bool:
    """A deferred wakeup's chat still due or live: the queue waits for it."""
    from core.database import ChatWakeup
    for sid in list(_PRIORITY):
        db = _db()
        try:
            due = db.query(ChatWakeup.id).filter(ChatWakeup.session_id == sid,
                                                 ChatWakeup.status.in_(("due", "firing"))).first() is not None
        finally:
            db.close()
        if due or turn_running(sid):
            return True
        _PRIORITY.discard(sid)
    return False


def _pick(now: datetime) -> Tuple[Optional[str], bool]:
    """(next item to start, anything startable or retrying left)."""
    from core.database import ChatQueueItem, ChatQueueState
    if _priority_waiting():
        return None, True
    db = _db()
    try:
        rows = (db.query(ChatQueueItem).filter(ChatQueueItem.status == "queued")
                .order_by(ChatQueueItem.position, ChatQueueItem.created_at).all())
        if not rows:
            return None, False
        states = {s.owner: s for s in db.query(ChatQueueState).all()}
        live_ids = {(r.id, r.session_id) for r in rows}
        pending = False
        for st in states.values():
            if st.hold_until is not None and st.hold_until <= now:
                st.hold_until, st.hold_clock = None, None
        db.commit()
        for row in rows:
            st = states.get(_owner(row.owner))
            forced = row.id in _FORCE
            if not forced and st is not None and (st.paused or st.hold_until is not None):
                continue
            retry = _RETRY_AT.get(row.id)
            if retry is not None and retry > now:
                pending = True
                continue
            if not _ready(row, now, live_ids):
                continue
            why = _chat_unusable(row.session_id)
            if _held(why):
                continue
            if why:
                row.status, row.reason, row.finished_at = "failed", why, now
                db.commit()
                continue
            if chat_busy(row.session_id):
                pending = True
                continue
            return row.id, True
        return None, pending
    finally:
        db.close()


async def tick() -> Optional[str]:
    """One pass: settle the running item, else start the next ready one; digest when drained."""
    now = _utcnow()
    running = await asyncio.to_thread(_settle_running, now)
    from core import app_pause
    from src.data import maintenance as data_maintenance
    if running is None and (app_pause.paused() or data_maintenance.active()):
        return None
    if running is None:
        item_id, _pending = await asyncio.to_thread(_pick, now)
        if item_id is not None:
            started = await asyncio.to_thread(_mark_started, item_id)
            if started:
                _spawn_run(item_id, started)
                return item_id
        else:
            await asyncio.to_thread(_digests, now, not _pending)
    else:
        await asyncio.to_thread(_digests, now, False)
    return running


def _mark_started(item_id: str) -> Optional[Tuple[str, str]]:
    from core.database import ChatQueueItem
    db = _db()
    try:
        row = db.query(ChatQueueItem).filter(ChatQueueItem.id == item_id, ChatQueueItem.status == "queued").first()
        if row is None:
            return None
        row.status, row.started_at, row.reason = "running", _utcnow(), None
        db.commit()
        _ENDS.pop(row.session_id, None)
        _note_queue_wait(row)
        return row.session_id, row.owner or ""
    finally:
        db.close()


def _note_queue_wait(row) -> None:
    """Time ledger wait from ready (queued / start time) to start."""
    try:
        from src.models import time_ledger
        ready = max(d for d in (row.created_at, row.start_at) if d is not None)
        waited = (row.started_at - ready).total_seconds()
        time_ledger.record_wait("chat_queue", time_ledger.wall_ago(waited), waited, chat_id=row.session_id)
    except Exception:
        logger.debug("queue wait not recorded", exc_info=True)


def _spawn_run(item_id: str, started: Tuple[str, str]) -> None:
    _IN_FLIGHT.add(item_id)
    from core.off_loop import spawn
    spawn(_run(item_id, *started), keep=_TASKS, context=contextvars.Context())


async def _run(item_id: str, session_id: str, owner: str) -> str:
    """Post the item's first turn; it stays running until its chat is idle."""
    from core.database import ChatQueueItem
    from src.constants import QUEUE_BUSY_RETRY_SECONDS
    _log(session_id, owner, "queue_started", item_id, "")
    try:
        status, errored = await _post(item_id, session_id, owner)
    except Exception as exc:
        logger.warning("queue item %s post failed: %s", item_id, exc)
        status, errored = 0, False
    finally:
        _IN_FLIGHT.discard(item_id)
    if status == 409:
        def _back():
            db = _db()
            try:
                row = db.query(ChatQueueItem).filter(ChatQueueItem.id == item_id).first()
                if row is not None and row.status == "running":
                    row.status, row.started_at, row.reason = "queued", None, "the chat was busy; it starts after"
                    db.commit()
            finally:
                db.close()
        await asyncio.to_thread(_back)
        _RETRY_AT[item_id] = _utcnow() + timedelta(seconds=QUEUE_BUSY_RETRY_SECONDS)
        kick()
        return "queued"
    if status == 423:
        await asyncio.to_thread(_finish, item_id, "failed",
                                "a turn started in the chat as it was sent; the message is in the chat")
        return "failed"
    if not 200 <= status < 300:
        await asyncio.to_thread(_finish, item_id, "failed", f"the turn could not start (HTTP {status})")
        return "failed"
    if errored and session_id not in _ENDS:
        _ENDS[session_id] = {"errored": True, "at": _utcnow()}
    kick()
    return "running"


async def _post(item_id: str, session_id: str, owner: str) -> Tuple[int, bool]:
    """In-process chat_stream post of the queued message; waits for the turn end."""
    import httpx
    from core.database import ChatQueueItem
    from src.agent import wakeups
    if _APP is None:
        raise RuntimeError("the app is not bound (queue.bind_app)")
    db = _db()
    try:
        row = db.query(ChatQueueItem).filter(ChatQueueItem.id == item_id).first()
        message, request_json = (row.message, row.request_json) if row else ("", "{}")
    finally:
        db.close()
    try:
        req = loads_or(request_json, {})
    except ValueError:
        req = {}
    data = {k: str(v) for k, v in (req if isinstance(req, dict) else {}).items()}
    data.update({"message": message or "", "session": session_id, "resume_kind": "queue", "resume_id": item_id})
    token = wakeups.issue_ticket(owner, session_id, TICKET_PREFIX + item_id)
    async with httpx.AsyncClient(transport=httpx.ASGITransport(app=_APP), base_url="http://outis.internal",
                                 headers={wakeups.TICKET_HEADER: token}, timeout=None) as client:
        async with client.stream("POST", "/api/chat_stream", data=data) as resp:
            errored, tail = False, ""
            async for chunk in resp.aiter_bytes():
                text = tail + chunk.decode("utf-8", "replace")
                errored = errored or wakeups.stream_failed(text)
                tail = text[-80:]
            return resp.status_code, errored


# ── digest ────────────────────────────────────────────────────────────────

_DIGEST_ORDER = ("attention", "failed", "interrupted", "done", "cancelled")
_DIGEST_WORD = {"done": "Done", "failed": "Failed", "attention": "Needs you", "interrupted": "Interrupted",
                "cancelled": "Cancelled"}


def digest_text(rows, names: Dict[str, str]) -> Tuple[str, List[str]]:
    """(title, lines) for finished items."""
    counts: Dict[str, int] = {}
    lines: List[str] = []
    for status in _DIGEST_ORDER:
        for r in rows:
            if r.status != status:
                continue
            counts[status] = counts.get(status, 0) + 1
            extra = r.reason if status in ("failed", "attention", "interrupted") and r.reason else (r.result or "")
            extra = " ".join(str(extra or "").split())[:160]
            lines.append(f"{_DIGEST_WORD[status]}: {names.get(r.session_id) or 'a chat'}"
                         + (f" - {extra}" if extra else ""))
    parts = [f"{counts[s]} {_DIGEST_WORD[s].lower()}" for s in _DIGEST_ORDER if counts.get(s)]
    return f"Queue: {len(rows)} ran ({', '.join(parts)})", lines


def _digests(now: datetime, drained: bool) -> int:
    """Send due digests (timed ones, else when drained). Returns sent."""
    from core.database import ChatQueueItem
    db = _db()
    try:
        rows = db.query(ChatQueueItem).filter(ChatQueueItem.status.in_(TERMINAL),
                                              ChatQueueItem.digested.is_(False)).all()
        if not rows:
            return 0
        by_owner: Dict[str, list] = {}
        for r in rows:
            by_owner.setdefault(_owner(r.owner), []).append(r)
        sent = 0
        for owner, items in by_owner.items():
            st = _state_row(db, owner, create=True)
            if st.digest_clock:
                local = now.replace(tzinfo=timezone.utc).astimezone(_zone(st.tz))
                day = local.strftime("%Y-%m-%d")
                if st.digest_day == day or local.strftime("%H:%M") < st.digest_clock:
                    continue
                st.digest_day = day
            elif not drained or _owner_has_live(db, owner):
                continue
            names = _chat_names(db, [r.session_id for r in items])
            items.sort(key=lambda r: r.finished_at or now)
            title, lines = digest_text(items, names)
            for r in items:
                r.digested = True
            st.last_digest = json.dumps({"at": _iso(now), "title": title, "lines": lines})
            db.commit()
            _notify_digest(owner, title, lines)
            sent += 1
        return sent
    finally:
        db.close()


def _owner_has_live(db, owner: str) -> bool:
    from core.database import ChatQueueItem
    return _owner_rows(db, ChatQueueItem, owner).filter(ChatQueueItem.status == "running").first() is not None


QUEUE_OPEN_LINK = "#open=automations&tab=queue"


def _notify_digest(owner: str, title: str, lines: List[str]) -> None:
    try:
        from src.notify import notifications
        body = "\n".join(lines)
        if _LOOP is not None and not _LOOP.is_closed():
            asyncio.run_coroutine_threadsafe(
                notifications.notify("queue", title, body, owner=owner or None, open=QUEUE_OPEN_LINK), _LOOP)
        else:
            notifications.spawn("queue", title, body, owner=owner or None, open=QUEUE_OPEN_LINK)
    except Exception:
        logger.debug("queue digest not sent", exc_info=True)


def _log(session_id: Optional[str], owner: Any, event: str, ref: str, detail: str) -> None:
    if not session_id:
        return
    try:
        from src.agent import autonomy
        autonomy.log(session_id, owner, event, ref=ref, by="queue", detail=detail)
    except Exception:
        pass
