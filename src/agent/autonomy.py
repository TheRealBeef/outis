"""per-chat background state (loops, plans, helpers, Stop)."""
from __future__ import annotations

import json
import logging
import time
from contextvars import ContextVar
from datetime import datetime, timedelta, timezone
from typing import Any, Dict, Iterable, List, Optional
from src.settings.read import setting_int

logger = logging.getLogger(__name__)

TURN_REQUEST: ContextVar[Optional[dict]] = ContextVar("outis_autonomy_turn_request", default=None)
CONTINUATION: ContextVar[Optional[dict]] = ContextVar("outis_autonomy_continuation", default=None)
QUEUED: ContextVar[Optional[dict]] = ContextVar("outis_autonomy_queued", default=None)

REQUEST_FIELDS = ("preset_id", "mode", "use_web", "allow_web_search", "allow_bash", "workspace",
                  "thinking_mode", "reasoning_effort", "selected_endpoint_id")


def _utcnow() -> datetime:
    return datetime.now(timezone.utc).replace(tzinfo=None)


def _today() -> str:
    """Budget day = the user's calendar day (core/timefmt.py)."""
    from core.timefmt import user_today
    return user_today().isoformat()


from core.owner_identity import row_owner as norm_owner
from core.jsonutil import loads_or
from src.constants import PLAN_TOOLS

_owner = norm_owner


def owner_clause(column, owner: Any):
    """SQL filter for ``owner`` rows (NULL and '' = ownerless)."""
    from core.owner_identity import owner_clause as _clause
    return _clause(column, norm_owner(owner), empty="ownerless")


def _db():
    from core.database import SessionLocal
    return SessionLocal()


# ── per-chat row ──────────────────────────────────────────────────────────

def _row(db, session_id: str, owner: Any = None, *, create: bool = True):
    from core.database import ChatAutonomy, Session as DbSession
    row = db.query(ChatAutonomy).filter(ChatAutonomy.session_id == session_id).first()
    if row is None and create:
        if db.query(DbSession.id).filter(DbSession.id == session_id).first() is None:
            return None
        row = ChatAutonomy(session_id=session_id, owner=_owner(owner) or None, day=_today())
        db.add(row)
        db.flush()
    if row is not None and row.day != _today():
        row.day = _today()
        row.wakeups_today = 0
        row.helpers_today = 0
    return row


def chat_owner(session_id: str) -> str:
    """Chat's owner (normalized), '' when unknown."""
    try:
        from core.database import Session as DbSession
        db = _db()
        try:
            value = db.query(DbSession.owner).filter(DbSession.id == session_id).scalar()
        finally:
            db.close()
        return _owner(value)
    except Exception:
        return ""


def chat_usable(session_id: str) -> str:
    """'' when background work may run, else reason. Archive / Trash reasons (``LIFECYCLE_HOLD_REASONS``):
    waiting work holds (``held``), never cancelled; restore resumes it."""
    from src.constants import CHAT_ARCHIVED_REASON, CHAT_TRASHED_REASON, PROJECT_ARCHIVED_REASON
    try:
        from core.database import Session as DbSession
        db = _db()
        try:
            row = db.query(DbSession).filter(DbSession.id == session_id).first()
        finally:
            db.close()
    except Exception:
        return "the chat could not be read"
    if row is None:
        return "the chat is gone"
    if getattr(row, "trashed_at", None) is not None:
        return CHAT_TRASHED_REASON
    try:
        from src.projects import store as _projects
        info = _projects.project_of_session(session_id, getattr(row, "owner", "") or "")
        if info is not None and info.get("status") != "active":
            return PROJECT_ARCHIVED_REASON
    except Exception:
        pass
    if getattr(row, "archived", False):
        return CHAT_ARCHIVED_REASON
    if str(getattr(row, "mode", "") or "") == "chat":
        return "the chat is in chat mode (no tools)"
    return ""


def held(why: Any) -> bool:
    """``chat_usable`` reason that holds waiting work (archive / Trash), not ends it."""
    from src.constants import LIFECYCLE_HOLD_REASONS
    return bool(why) and why in LIFECYCLE_HOLD_REASONS


def state(session_id: str, owner: Any = None) -> Dict[str, Any]:
    """Chat's plan-auto / pause / budget state (read-only)."""
    out = {"warning": "", "plan_auto": True, "paused": False, "wakeups_today": 0, "helpers_today": 0,
           "idle_in_row": 0}
    if not session_id:
        return out
    db = _db()
    try:
        row = _row(db, session_id, owner, create=False)
        if row is None:
            return out
        out.update(plan_auto=bool(row.plan_auto), paused=bool(row.paused),
                   wakeups_today=int(row.wakeups_today or 0) if row.day == _today() else 0,
                   helpers_today=int(row.helpers_today or 0) if row.day == _today() else 0,
                   idle_in_row=int(row.idle_in_row or 0), warning=row.warning or "")
        return out
    finally:
        db.close()


def set_plan_auto(session_id: str, owner: Any, on: bool, *, by: str = "user") -> Dict[str, Any]:
    db = _db()
    try:
        row = _row(db, session_id, owner)
        if row is None:
            return {"error": "chat not found"}
        row.plan_auto = bool(on)
        db.commit()
    finally:
        db.close()
    if not on:
        try:
            from src.agent import wakeups
            wakeups.cancel_where(session_id, origin="plan", reason=f"plan auto-continue turned off by {by}")
        except Exception:
            logger.debug("plan wakeups not cancelled", exc_info=True)
    log(session_id, owner, "plan_auto_on" if on else "plan_auto_off", by=by)
    return state(session_id, owner)


def resume(session_id: str, owner: Any) -> None:
    """User wrote; unpause, restart-paused wakeups wait again."""
    if not session_id:
        return
    try:
        from src.agent import goals
        goals.end_wait(session_id, "the user wrote")
    except Exception:
        logger.debug("goal wait not ended for %s", session_id, exc_info=True)
    try:
        db = _db()
        try:
            row = _row(db, session_id, owner, create=False)
            if row is not None and (row.paused or row.idle_in_row or row.failed_in_row or row.warning):
                row.paused = False
                row.idle_in_row = 0
                row.failed_in_row = 0
                row.warning = None
                db.commit()
        finally:
            db.close()
        from src.agent import wakeups
        wakeups.unpause(session_id, user_turn=True)
    except Exception:
        logger.debug("autonomy resume failed for %s", session_id, exc_info=True)


def paused(session_id: str) -> bool:
    return bool(state(session_id).get("paused"))


def background_active(session_id: str) -> bool:
    """Something runs or waits in chat (turn, live helper, waiting wakeup)."""
    from core.database import ChatHelper, ChatWakeup
    try:
        from src.agent import runs as agent_runs
        if agent_runs.is_active(session_id):
            return True
    except Exception:
        pass
    db = _db()
    try:
        if db.query(ChatHelper.id).filter(ChatHelper.session_id == session_id,
                                          ChatHelper.status.in_(("queued", "running", "waiting"))).first():
            return True
        return db.query(ChatWakeup.id).filter(ChatWakeup.session_id == session_id,
                                              ChatWakeup.status.in_(("pending", "due", "firing"))).first() is not None
    finally:
        db.close()


def clear_warning(session_id: str) -> None:
    """No-progress note handled (Lookout verdict) or chat idle: not shown/rechecked."""
    db = _db()
    try:
        row = _row(db, session_id, None, create=False)
        if row is not None and row.warning:
            row.warning = None
            row.idle_in_row = 0
            db.commit()
    finally:
        db.close()


def take_budget(session_id: str, owner: Any, kind: str) -> tuple[bool, int]:
    """Count wakeup/helper against daily budget -> (allowed, left)."""
    if kind == "helper":
        col, cap = "helpers_today", setting_int("helper_max_per_day")
    else:
        col, cap = "wakeups_today", setting_int("wakeup_max_per_day")
    db = _db()
    try:
        row = _row(db, session_id, owner)
        if row is None:
            return False, 0
        used = int(getattr(row, col) or 0)
        if used >= cap:
            db.commit()
            return False, 0
        setattr(row, col, used + 1)
        db.commit()
        return True, max(0, cap - used - 1)
    finally:
        db.close()


def refund_budget(session_id: str, owner: Any, kind: str) -> None:
    """Refund one ``take_budget`` count for unstarted work."""
    col = "helpers_today" if kind == "helper" else "wakeups_today"
    db = _db()
    try:
        row = _row(db, session_id, owner, create=False)
        if row is not None and int(getattr(row, col) or 0) > 0:
            setattr(row, col, int(getattr(row, col)) - 1)
            db.commit()
    finally:
        db.close()


def budget_left(session_id: str, kind: str = "wakeup") -> int:
    st = state(session_id)
    if kind == "helper":
        return max(0, setting_int("helper_max_per_day") - st["helpers_today"])
    return max(0, setting_int("wakeup_max_per_day") - st["wakeups_today"])


def next_helper_number(session_id: str, owner: Any) -> int:
    db = _db()
    try:
        row = _row(db, session_id, owner)
        if row is None:
            return 1
        number = int(row.next_helper_no or 1)
        row.next_helper_no = number + 1
        db.commit()
        return number
    finally:
        db.close()


# ── held calls in a continued turn or a helper ────────────────────────────

def denies_holds(session_id: Optional[str]) -> bool:
    """Auto-review hold = denial (not card) where no card can wait: automation's helper. Elsewhere a timed card
    (``approval_card_timeout_minutes``) waits.
    """
    try:
        from src.agent.subagents import current_helper, helper_parks
        helper = current_helper()
        if helper is not None:
            return not helper_parks(helper.get("id"))
    except Exception:
        pass
    return False


def hold_origin() -> str:
    """Origin a held card's turn resumes as after its timeout ('' = attended turn)."""
    cont = CONTINUATION.get()
    if cont:
        return str(cont.get("origin") or "agent")
    return "queue" if QUEUED.get() else ""


def run_origin() -> str:
    """Kind of run this context is ('' = none known); log detail for child-approval refusals."""
    try:
        from src.agent import subagents
        from src.tools.impl.delegate import in_delegated_run
        if subagents.HELPER_CTX.get() is not None:
            return "helper"
        if in_delegated_run():
            return "delegated run"
        cont = CONTINUATION.get()
        if cont:
            return f"continuation ({cont.get('origin') or '?'} / {cont.get('kind') or '?'})"
        if QUEUED.get():
            return "queued turn"
        if TURN_REQUEST.get() is not None:
            return "chat turn"
    except Exception:  # noqa: BLE001
        pass
    return ""


def denied_hold_result(tool: str, content: Any, review: Optional[dict], *, session_id: Optional[str] = None,
                       owner: Any = None) -> Dict[str, Any]:
    """Denied held call result: reviewer reason + alternative. Logged."""
    review = review if isinstance(review, dict) else {}
    if review.get("failed"):
        from src.trust.authority_messages import fault_sentence
        if session_id:
            log(str(session_id), owner, "auto_denied", by="review", detail=f"{tool}: reviewer outage")
        return {"error": "Not run: " + fault_sentence("reviewer_outage"), "exit_code": 1, "blocked": True,
                "policy": "continuation_review_denied", "fault": "reviewer_outage",
                "review": {k: review.get(k) for k in ("action", "reason", "risk", "failed") if k in review}}
    reason = " ".join(str(review.get("reason") or "it needs the user's OK").split())[:400]
    try:
        from src.agent.subagents import current_helper
        in_helper = current_helper() is not None
    except Exception:
        in_helper = False
    after = ("say so in your report; the main agent can ask the user." if in_helper else
             "if it really needs the user's OK, ask with ask_user blocking=false (the card waits for them; "
             "their answer wakes you) and carry on with what doesn't need it.")
    if session_id:
        log(str(session_id), owner, "auto_denied", by="review",
            detail=f"{tool}: {reason}"[:400])
    return {
        "error": (f"Not run: auto-review held this call ({reason}). Here no approval card can wait, so a held call "
                  "is denied.\nNext: change the approach or narrow the call; "
                  + after),
        "exit_code": 1, "blocked": True, "policy": "continuation_review_denied",
        "review": {k: review.get(k) for k in ("action", "reason", "risk", "failed") if k in review},
    }


# ── audit log and notices ─────────────────────────────────────────────────

def log(session_id: str, owner: Any, event: str, *, ref: Optional[str] = None, by: Optional[str] = None,
        detail: str = "") -> None:
    try:
        from core.database import ChatAutonomyLog
        db = _db()
        try:
            db.add(ChatAutonomyLog(session_id=session_id, owner=_owner(owner) or None, event=event,
                                   ref=ref, by=by, detail=str(detail or "")[:1000]))
            db.commit()
        finally:
            db.close()
    except Exception:
        logger.debug("autonomy log %s not written", event, exc_info=True)
    logger.info("[autonomy] %s %s %s %s", session_id, event, ref or "", (detail or "")[:120])


def events(session_id: str, *, since: Optional[datetime] = None, limit: int = 200) -> List[dict]:
    from core.database import ChatAutonomyLog
    db = _db()
    try:
        q = db.query(ChatAutonomyLog).filter(ChatAutonomyLog.session_id == session_id)
        if since is not None:
            q = q.filter(ChatAutonomyLog.at >= since)
        rows = q.order_by(ChatAutonomyLog.id.desc()).limit(limit).all()
        return [{"at": r.at.isoformat() + "Z", "event": r.event, "ref": r.ref, "by": r.by,
                 "detail": r.detail or ""} for r in reversed(rows)]
    finally:
        db.close()


def chat_title(session_id: str) -> str:
    try:
        from core.database import Session as DbSession
        db = _db()
        try:
            return str(db.query(DbSession.name).filter(DbSession.id == session_id).scalar() or "a chat")
        finally:
            db.close()
    except Exception:
        return "a chat"


def notify(session_id: str, owner: Any, title: str, body: str = "", *, always: bool = True,
           source: str = "background_work", kind: str = "", item_id: str = "",
           data: Optional[dict] = None, loud: bool = False, channels: Optional[list] = None) -> None:
    """Background-work notice.

    ``kind`` / ``item_id`` go into feed entry + push payload (Allow this time / Deny)
    ``loud``: phone too while at the desktop (agent waits on a deadline); ``channels``: only these.
    """
    try:
        from src.notify import notifications
        extra = {"channels": channels} if channels is not None else {}
        notifications.spawn(source, title, body, owner=_owner(owner) or None,
                            open=f"#open=chat:{session_id}", ref=item_id or "", kind=kind or "", data=data,
                            loud=loud, **extra)
    except Exception:
        logger.debug("background notice not sent", exc_info=True)


def chat_notice(session_id: str, text: str, *, kind: str = "notice", extra: Optional[dict] = None) -> bool:
    """Server line in chat. A busy chat (turn running / preparing) gets it after that turn, never inside it (keeps
    the turn's rows together, the cached prefix stable) and never dropped."""
    try:
        from src.agent import runs as agent_runs
        if agent_runs.is_busy(session_id):
            _defer_notice(session_id, text, kind, extra)
            return True
        return _post_notice(session_id, text, kind, extra)
    except Exception:
        logger.debug("chat notice not saved for %s", session_id, exc_info=True)
        return False


_DEFERRED_NOTICES: Dict[str, list] = {}


def _defer_notice(session_id: str, text: str, kind: str, extra: Optional[dict]) -> None:
    import threading
    first = session_id not in _DEFERRED_NOTICES
    _DEFERRED_NOTICES.setdefault(session_id, []).append((text, kind, extra))
    if first:
        threading.Thread(target=_flush_after_turn, args=(session_id,), daemon=True,
                         name=f"chat-notice-{session_id[:8]}").start()


def _flush_after_turn(session_id: str) -> None:
    from src.agent import runs as agent_runs
    from src.constants import CHAT_NOTICE_POLL_SECONDS, CHAT_NOTICE_WAIT_SECONDS
    deadline = time.monotonic() + CHAT_NOTICE_WAIT_SECONDS
    while agent_runs.is_busy(session_id) and time.monotonic() < deadline:
        time.sleep(CHAT_NOTICE_POLL_SECONDS)
    for text, kind, extra in _DEFERRED_NOTICES.pop(session_id, []):
        if not _post_notice(session_id, text, kind, extra):
            logger.warning("chat notice for %s not saved: %s", session_id, text[:80])


def _post_notice(session_id: str, text: str, kind: str, extra: Optional[dict]) -> bool:
    try:
        from src.agent.ai_interaction import get_session_manager
        from core.models import ChatMessage
        sm = get_session_manager()
        if sm is None or sm.get_session(session_id) is None:
            return False
        sm.add_message(session_id, ChatMessage("assistant", text, metadata={
            **(extra or {}), "autonomy_notice": {"kind": kind, "at": _utcnow().isoformat() + "Z"}}))
        sm.save_sessions()
        return True
    except Exception:
        logger.debug("chat notice not saved for %s", session_id, exc_info=True)
        return False


# ── stop ──────────────────────────────────────────────────────────────────

def stop_chat(session_id: str, owner: Any, *, by: str = "user", reason: str = "") -> Dict[str, int]:
    """Stop chat background work until user writes. Caller stops own turn."""
    from src.agent import subagents, wakeups
    why = reason or f"stopped by {'you' if by == 'user' else by}"
    helpers = subagents.stop_all(session_id, owner, by=by, reason=why)
    from src.agent import lead
    if by == "user" and lead.keeps_goal(session_id):
        log(session_id, owner, "stopped", by=by, detail=why + " (this turn only: the project run goes on)")
        return {"helpers": helpers, "wakeups": 0, "turn_only": True}
    cancelled = wakeups.cancel_where(session_id, reason=why)
    db = _db()
    try:
        row = _row(db, session_id, owner)
        if row is not None:
            row.paused = True
            db.commit()
    finally:
        db.close()
    log(session_id, owner, "stopped", by=by, detail=why)
    try:
        from src.plans import verify as plan_verify
        plan_verify.stop(session_id, owner, by="user" if by == "user" else "server")
    except Exception:
        logger.debug("plan check not stopped for %s", session_id, exc_info=True)
    try:
        from src.agent import goals
        goals.stop(session_id, owner, by=by, reason=why)
    except Exception:
        logger.debug("goal not stopped for %s", session_id, exc_info=True)
    return {"helpers": helpers, "wakeups": cancelled}


# ── turn end: loops, loop guard, plan auto-continue ───────────────────────

class TurnObserver:
    """Watches one chat turn's SSE events (src/chat/routes/chat._safe_stream)."""

    def __init__(self, session_id: str, owner: Any, *, continuation: Optional[dict] = None,
                 turn_id: Optional[str] = None, request: Optional[dict] = None, authority: Any = None):
        self.session_id = session_id
        self.owner = owner
        self.continuation = continuation
        self.turn_id = turn_id
        self.request = request
        self.authority = authority
        self.awaiting_user = False
        self.exhausted = False
        self.errored = False
        self.changes = 0
        self.ticks = 0
        self.tool_calls = 0
        self.rounds = 0
        self.calls: set = set()
        self.plan_work = False
        self.preview = ""
        self.waiting = ""
        self.approval_id = ""
        self.waiting_notified = False
        self.ask: Optional[dict] = None
        self.followup = False
        self.loop_ended = False
        self.results: list = []
        self.check_failed = False

    def see(self, chunk: Any) -> None:
        text = str(chunk or "")
        if text.startswith("event: error"):
            self.errored = True
            return
        if not text.startswith("data: {"):
            return
        try:
            data = json.loads(text[6:])
        except ValueError:
            return
        if not isinstance(data, dict):
            return
        kind = data.get("type")
        if kind in (None, "delta") and isinstance(data.get("delta"), str) and len(self.preview) < 300:
            self.preview += data["delta"]
        if isinstance(data.get("round"), int) and data["round"] > self.rounds:
            self.rounds = data["round"]
        if kind == "rounds_exhausted":
            self.exhausted = True
        elif kind == "plan_update":
            verify = (((data.get("data") or {}).get("plan_card") or {}).get("verify") or {})
            if isinstance(verify, dict) and verify.get("state") == "failed" and not verify.get("stalled"):
                self.check_failed = True
        elif kind in ("draft_card", "plan_change", "plan_card"):
            if kind == "plan_card" and (data.get("data") or {}).get("status") == "approved":
                return
            if kind != "draft_card" or (data.get("data") or {}).get("draft_pending", True):
                self.awaiting_user = True
                self.waiting = self.waiting or ("card" if kind == "draft_card" else "plan")
        elif kind in ("agent_terminal", "chat_terminal"):
            self.errored = True
        elif kind == "tool_output":
            self.tool_calls += 1
            tool = str(data.get("tool") or "")
            if len(self.results) < 40:
                self.results.append((tool, str(data.get("command") or "")[:300],
                                     str(data.get("output") or data.get("error") or "")[-600:]))
            if isinstance(data.get("ask_user"), dict) and data["ask_user"].get("blocking") is False:
                return
            if isinstance(data.get("ask_user"), dict) or data.get("approval_required"):
                self.awaiting_user = True
                approval = data.get("approval_required") or (
                    isinstance(data.get("ask_user"), dict) and data["ask_user"].get("kind") == "tool_approval")
                self.waiting = self.waiting or ("approval" if approval else "question")
                if self.ask is None and isinstance(data.get("ask_user"), dict):
                    self.ask = data["ask_user"]
                if isinstance(data.get("ask_user"), dict) and data["ask_user"].get("kind") == "tool_approval":
                    approval_id = str(data["ask_user"].get("approval_id") or "")
                    self.approval_id = self.approval_id or approval_id
                    log(self.session_id, self.owner, "approval_waited", ref=approval_id, detail=tool)
                    if self.continuation:
                        self.waiting_notified = True
                        title = f"Waiting for you in {chat_title(self.session_id)}"
                        deny_at = _deny_at(self.ask)
                        notify(self.session_id, self.owner, title,
                               f"{tool} needs your approval" + (f"; denied at {_clock(deny_at)} if unanswered."
                                                                if deny_at else "."),
                               kind="approval", item_id=approval_id, loud=bool(deny_at),
                               data=app_event_data(self.session_id, "approval", self.ask, title, approval_id))
                return
            if tool == "propose_plan" and (data.get("plan_card") or {}).get("status") == "approved":
                self.plan_work = True
                return
            failed = bool(data.get("error")) or data.get("exit_code") not in (0, None) or data.get("blocked")
            if failed:
                return  # refused ask_user / propose_plan: nothing waits on the user
            if tool in ("ask_user", "propose_plan"):
                if tool == "ask_user" and self.ask is None and isinstance(data.get("ask_user"), dict):
                    self.ask = data["ask_user"]
                self.awaiting_user = True
                self.waiting = self.waiting or ("question" if tool == "ask_user" else "plan")
                return
            if tool in PLAN_TOOLS or tool == "update_goal":
                self.ticks += 1
            elif tool in ("delegate_task", "schedule_wakeup"):
                if tool == "delegate_task" and "plan_step" in str(data.get("command") or ""):
                    self.plan_work = True
            else:
                self.calls.add(f"{tool}:{' '.join(str(data.get('command') or '').split())[:300]}")
                try:
                    from src.tools.impl.delegate import _is_change
                    if _is_change(tool, data.get("command")):
                        self.changes += 1
                except Exception:
                    pass

    def progress(self) -> bool:
        return bool(self.changes or self.ticks)


def on_turn_end(obs: TurnObserver, *, stopped: bool = False) -> None:
    """After saved turn: wakeups, loop guard, plan continue. Never raises."""
    try:
        _on_turn_end(obs, stopped=stopped)
    except Exception:
        logger.warning("autonomy turn-end hook failed for %s", obs.session_id, exc_info=True)
    try:
        notify_if_away(obs, stopped=stopped)
    except Exception:
        logger.debug("away notice failed for %s", obs.session_id, exc_info=True)
    try:
        from src.agent import chat_queue
        chat_queue.note_turn_end(obs, stopped=stopped)
    except Exception:
        logger.debug("queue turn end not noted for %s", obs.session_id, exc_info=True)


def client_attached(session_id: str) -> bool:
    """app/tab subscribed to chat's running turn."""
    try:
        from src.agent import runs as agent_runs
        run = agent_runs.get_active_run(session_id)
        return run is None or bool(run.subscribers)
    except Exception:
        return True


def _tab_holds_stream(session_id: str) -> bool:
    """A live run with an app/tab subscribed (not "no run")."""
    try:
        from src.agent import runs as agent_runs
        run = agent_runs.get_active_run(session_id)
        return run is not None and bool(run.subscribers)
    except Exception:
        return False


_WAITING_TEXT = {"approval": "A tool call needs your approval.", "question": "The agent asked you a question.",
                 "plan": "A plan waits for your answer.", "card": "A card waits for your answer."}
_WAITING_KIND = {"approval": "approval", "question": "ask_user", "plan": "plan", "card": "card"}


def app_event_data(session_id: str, kind: str, ask: Optional[dict], title: str,
                   approval_id: str = "") -> Optional[dict]:
    """App event for waiting approval / ask_user; else None."""
    try:
        from src.notify import app_events
        ask = ask if isinstance(ask, dict) else {}
        if kind == "approval" and approval_id:
            expires = None
            effects = ask.get("effect_words") or (ask.get("action") or {}).get("effects") or []
            summary = ask.get("summary") or ""
            try:
                from src.tools.approvals import tool_approval_store
                pending = tool_approval_store.peek(approval_id)
                if pending is not None:
                    expires = pending.deny_at or pending.expires_at
                    if not summary or not effects:
                        payload = pending.public_payload()
                        summary = summary or payload.get("summary") or ""
                        effects = effects or payload.get("effect_words") or []
            except Exception:
                pass
            return app_events.approval_data(chat_id=session_id, approval_id=approval_id, title=title,
                                            summary=summary or ask.get("question") or "A tool call needs your approval.",
                                            effects=effects, expires_at=expires)
        if kind == "ask_user" and ask.get("question"):
            options = ask.get("options")
            qs = ask.get("questions") if isinstance(ask.get("questions"), list) else []
            if not options and len(qs) == 1 and qs[0].get("kind") == "single":
                options = qs[0].get("options")
            return app_events.ask_user_data(chat_id=session_id, question=ask.get("question"),
                                            options=options, title=title, question_id=ask.get("question_id") or "")
    except Exception:
        logger.debug("app event data failed for %s", session_id, exc_info=True)
    return None


def _last_answer(session_id: str) -> tuple:
    """Chat's newest saved assistant row: (id, content), ("", "") if none."""
    try:
        from core.database import ChatMessage, SessionLocal
        with SessionLocal() as db:
            row = (db.query(ChatMessage.id, ChatMessage.content)
                   .filter(ChatMessage.session_id == session_id, ChatMessage.role == "assistant")
                   .order_by(ChatMessage.timestamp.desc()).first())
        return (str(row[0]), str(row[1] or "")) if row else ("", "")
    except Exception:
        return "", ""


def _message_source(continuation: Optional[dict]) -> str:
    """``event: message`` source of continuation turn: helper / wakeup / continuation."""
    origin = str((continuation or {}).get("origin") or "")
    kind = str((continuation or {}).get("kind") or "")
    if "helper" in origin or "helper" in kind:
        return "helper"
    if kind in ("timer", "at", "turn_end") or origin in ("agent", "plan", "goal"):
        return "wakeup"
    return "continuation"


def _deny_at(ask: Optional[dict]) -> float:
    """Approval card's self-deny epoch, 0 = none."""
    try:
        return float((ask or {}).get("deny_at") or 0) if isinstance(ask, dict) else 0.0
    except (TypeError, ValueError):
        return 0.0


def _clock(epoch: float) -> str:
    """HH:MM in the app's timezone."""
    from src.agent.wakeups import _local_clock
    return _local_clock(datetime.fromtimestamp(epoch, timezone.utc).replace(tzinfo=None))


def notify_if_away(obs: TurnObserver, *, stopped: bool = False) -> None:
    """Notify when turn ends with no app/tab open. A tab holding the stream gets the finished turn as a web
    Notifications row only (the tab showing the chat marks it read)."""
    sid = obs.session_id
    if stopped or not sid:
        return
    if client_attached(sid):
        if _tab_holds_stream(sid) and not (obs.awaiting_user or obs.followup or obs.loop_ended
                                           or obs.continuation):
            _turn_done(sid, obs, channels=["browser"])
        return
    if obs.awaiting_user:
        if not obs.waiting_notified:
            kind = _WAITING_KIND.get(obs.waiting, "card")
            title = f"Waiting for you in {chat_title(sid)}"
            deny_at = _deny_at(obs.ask) if kind == "approval" else 0.0
            body = _WAITING_TEXT.get(obs.waiting, _WAITING_TEXT["card"])
            if deny_at:
                body = body[:-1] + f"; denied at {_clock(deny_at)} if unanswered."
            notify(sid, obs.owner, title, body, source="waiting_for_you",
                   kind=kind, item_id=obs.approval_id if kind == "approval" else "", loud=bool(deny_at),
                   data=app_event_data(sid, kind, obs.ask, title, obs.approval_id))
        return
    if obs.followup:
        return
    if obs.loop_ended:
        cont = obs.continuation or {}
        notify(sid, obs.owner, f"Loop finished in {chat_title(sid)}",
               f"{cont.get('loop_k')} of {cont.get('loop_n')} turns done." + (" The last one failed." if obs.errored else ""))
        return
    if obs.continuation and not obs.errored:
        msg_id, text = _last_answer(sid)
        if msg_id:
            from src.notify import app_events
            title = f"New message in {chat_title(sid)}"
            app_events.send_message(_owner(obs.owner) or None, chat_id=sid, message_id=msg_id, title=title,
                                    text=text or obs.preview, source=_message_source(obs.continuation),
                                    notify_source="turn_done")
            return
    _turn_done(sid, obs)


def _turn_done(sid: str, obs: TurnObserver, *, channels: Optional[list] = None) -> None:
    """"Answer ready" / "A turn failed" notice; ``channels`` limits where it goes."""
    preview = " ".join(obs.preview.split())[:240]
    if obs.errored:
        title, body = f"A turn failed in {chat_title(sid)}", preview or "Open the chat to see why."
    else:
        title, body = f"Answer ready in {chat_title(sid)}", preview or "Open the chat to read it."
    notify(sid, obs.owner, title, body, source="turn_done", channels=channels)


_LAST_TURN: Dict[str, tuple] = {}

PLAN_NOTE = "Continue with the next step of the approved plan."


def _on_turn_end(obs: TurnObserver, *, stopped: bool) -> None:
    """Arm at most one continuation: own wakeup > loop hop > plan loop."""
    from src.agent import wakeups
    sid, owner = obs.session_id, obs.owner
    if not sid:
        return
    cont = obs.continuation or {}
    if cont.get("id"):
        wakeups.mark_fired(str(cont["id"]), errored=obs.errored and not stopped, stopped=stopped)
    if obs.request is not None or obs.authority is not None:
        _LAST_TURN[sid] = (obs.request, obs.authority)
        if len(_LAST_TURN) > 500:
            _LAST_TURN.clear()
    from src.agent import goals
    if stopped:
        wakeups.cancel_where(sid, kind="turn_end", reason="the turn was stopped")
        try:
            from src.agent import runs as agent_runs
            if agent_runs.user_stopped(sid):
                goals.stop(sid, owner, by="user", reason="you pressed Stop")
        except Exception:
            logger.debug("goal not stopped for %s", sid, exc_info=True)
        return
    if obs.continuation:
        log(sid, owner, "turn_end", ref=str(obs.continuation.get("id") or ""), by="server",
            detail=f"{obs.tool_calls} calls, {obs.changes} changes")
    if obs.changes:
        log(sid, owner, "change", by="agent", detail=str(obs.changes))
    st = state(sid, owner)
    goal = goals.note_turn(sid, owner)
    from src.agent import lead
    lead.on_turn_end(obs)
    if obs.awaiting_user:
        pause_plan_for_question(sid)
        return
    if st["paused"]:
        return
    if lead.waiting(sid) is not None:
        return
    if goals.waiting(sid) is not None:
        return
    if obs.continuation and cont.get("origin") != goals.ORIGIN:
        _progress_check(obs)
    _arm_next(obs, st, cont)
    if goal is not None and goals.on_turn_end(obs, armed=obs.followup):
        obs.followup = True


def _arm_next(obs: TurnObserver, st: Dict[str, Any], cont: dict) -> None:
    """Own wakeup > retry > plan check > loop hop > plan loop; sets ``obs.followup``."""
    from src.agent import wakeups
    sid, owner = obs.session_id, obs.owner
    fired = wakeups.fire_turn_end(sid, turn_id=obs.turn_id)
    if fired:
        obs.followup = True
        return
    if obs.continuation and obs.errored:
        obs.followup = True
        return
    from src.plans import verify as plan_verify
    if cont.get("origin") == plan_verify.ORIGIN:
        if obs.check_failed and _verifying(sid, owner):
            obs.followup = bool(plan_verify.arm(sid, owner, request=obs.request, authority=obs.authority))
            return
        if plan_verify.stalled(sid, owner):
            obs.loop_ended = True
            return
        if plan_verify.end_without_verdict(sid, owner) is not None:
            obs.loop_ended = True
            return
    elif _verifying(sid, owner):
        obs.followup = bool(plan_verify.arm(sid, owner, request=obs.request, authority=obs.authority))
        return
    k, n = int(cont.get("loop_k") or 0), int(cont.get("loop_n") or 0)
    if k and n:
        plan_done = cont.get("origin") == "plan" and not _plan_open(sid, owner)
        if k < n and not plan_done and (wakeups.get(str(cont.get("id"))) or {}).get("status") != "cancelled":
            wakeups.add_server(sid, owner, kind="turn_end", origin=str(cont.get("origin") or "agent"),
                               note=str(cont.get("note") or PLAN_NOTE), request=obs.request,
                               authority=obs.authority, dedupe=False, loop_k=k + 1, loop_n=n)
            wakeups.fire_turn_end(sid, turn_id=None)
            obs.followup = True
        else:
            obs.loop_ended = True
        return
    from src.agent import lead
    if lead.is_lead_chat(sid):
        return
    if st["plan_auto"] and _plan_open(sid, owner) and _plan_turn(obs, _active_plan(sid, owner)):
        obs.followup = bool(arm_plan_loop(sid, owner, request=obs.request, authority=obs.authority))


QUESTION_PAUSE_REASON = "waiting for the user's answer"


def pause_plan_for_question(session_id: Optional[str]) -> int:
    """A blocking question pauses the plan loop (its pending hops are cancelled); the answer's turn arms it again
    when steps stay open. The agent never cancels a wakeup to ask."""
    if not session_id:
        return 0
    from src.agent import wakeups
    try:
        return wakeups.cancel_where(session_id, kind="turn_end", origin="plan", reason=QUESTION_PAUSE_REASON)
    except Exception:
        logger.debug("plan loop not paused for %s", session_id, exc_info=True)
        return 0


def arm_plan_loop(session_id: str, owner: Any, *, request: Any = None, authority: Any = None) -> Optional[str]:
    """Loop of approved plan's open steps (one turn each, max ``wakeup_loop_max``), fired now."""
    from src.agent import wakeups
    left = len(_open_steps(_active_plan(session_id, owner)))
    if not left:
        return None
    n = wakeups.loop_cap(left)
    wid = wakeups.add_server(session_id, owner, kind="turn_end", origin="plan", note=PLAN_NOTE,
                             request=request, authority=authority, loop_k=1, loop_n=n)
    wakeups.fire_turn_end(session_id, turn_id=None)
    return wid


def _plan_turn(obs: TurnObserver, plan: Optional[dict]) -> bool:
    """Turn worked on approved plan."""
    if (obs.continuation or {}).get("origin") == "plan" or obs.ticks or obs.plan_work:
        return True
    return bool(plan) and not any(s.get("done") for s in plan.get("steps") or [])


def _progress_check(obs: TurnObserver) -> None:
    """Flag no-progress / repeated note / failing turns; never stops."""
    from src.constants import WAKEUP_FAILED_MAX
    sid, owner = obs.session_id, obs.owner
    cont = obs.continuation or {}
    note = str(cont.get("note") or "") if str(cont.get("origin") or "agent") == "agent" else ""
    if int(cont.get("loop_k") or 0) > 1:
        note = ""
    db = _db()
    try:
        row = _row(db, sid, owner)
        if row is None:
            return
        try:
            data = loads_or(row.last_progress, {})
        except ValueError:
            data = {}
        if isinstance(data, list):
            data = {"notes": data}
        if not isinstance(data, dict):
            data = {}
        seen = [str(n) for n in (data.get("notes") or []) if n][-2:]
        prev_calls = {str(c) for c in (data.get("calls") or [])}
        same_note = bool(note) and seen.count(note) >= 2
        row.failed_in_row = int(row.failed_in_row or 0) + 1 if obs.errored else 0
        new_calls = obs.calls - prev_calls
        if obs.progress() or new_calls:
            row.idle_in_row = 0
        else:
            row.idle_in_row = int(row.idle_in_row or 0) + 1
        row.last_progress = json.dumps({"notes": (seen + [note])[-3:], "calls": sorted(obs.calls)[:60]})
        idle, failed = int(row.idle_in_row), int(row.failed_in_row)
        limit = max(1, setting_int("wakeup_max_idle"))
        warning = ""
        if failed >= WAKEUP_FAILED_MAX:
            warning = (f"The last {failed} continued turns ended in errors. Check what fails; change the "
                       "approach, or stop with a summary of what is blocked (ask_user only if what blocks it "
                       "is a choice or information only the user has).")
        elif idle >= limit:
            warning = (f"Looks like no progress in the last {idle} wakeups"
                       + (" (the same note again)" if same_note else "")
                       + ": change the approach, or stop with a summary of what is blocked (ask_user only if "
                         "what blocks it is a choice or information only the user has).")
        row.warning = warning or None
        db.commit()
    finally:
        db.close()
    if warning:
        log(sid, owner, "no_progress_flag", by="server", detail=warning)


def _active_plan(session_id: str, owner: Any) -> Optional[dict]:
    """Chat's approved plan (not checklist), or None."""
    try:
        from src.plans import store as plans_store
        plan = plans_store.active_plan(owner, session_id)
    except Exception:
        return None
    if not plan or plan.get("kind", "plan") != "plan" or plan.get("status") != "approved":
        return None
    return plan


def _open_steps(plan: Optional[dict]) -> List[tuple]:
    """(1-based number, text) of plan's open steps."""
    if not plan:
        return []
    return [(i + 1, str(s.get("text") or "")) for i, s in enumerate(plan.get("steps") or []) if not s.get("done")]


def _verifying(session_id: str, owner: Any) -> bool:
    try:
        from src.plans import store as plans_store
        return plans_store.verifying_plan(owner, session_id) is not None
    except Exception:
        return False


def _plan_open(session_id: str, owner: Any) -> bool:
    return bool(_open_steps(_active_plan(session_id, owner)))


def _plan_started(session_id: str, owner: Any) -> bool:
    """Some approved-plan step done (its first turn ran)."""
    plan = _active_plan(session_id, owner)
    return bool(plan) and any(s.get("done") for s in plan.get("steps") or [])


# ── the live status block (each model round of the main chat) ─────────────

def _ago(seconds: float) -> str:
    seconds = int(max(0, seconds))
    if seconds < 90:
        return f"{seconds}s"
    if seconds < 5400:
        return f"{seconds // 60}m"
    return f"{seconds // 3600}h{(seconds % 3600) // 60:02d}m"


def status_block(session_id: str, owner: Any = None) -> str:
    """'' when nothing runs/waits; else compact [Background] note."""
    from src.agent import goals, subagents, wakeups
    from src.constants import AUTONOMY_STATUS_MAX_CHARS
    lines = []
    goal_line = goals.status_line(session_id)
    if goal_line:
        lines.append(goal_line)
    hs = subagents.list_for_chat(session_id, live_only=False, limit=6)
    if hs:
        parts = []
        for h in hs:
            if h["status"] in ("done", "stopped", "failed", "interrupted") and h.get("delivered"):
                continue
            label = f'#{h["number"]} "{h["name"][:40]}"'
            if h["status"] == "running":
                parts.append(f"{label} running step {h['rounds']}/{h['max_rounds']} {_ago(h['elapsed_s'])}")
            elif h["status"] == "queued":
                parts.append(f"{label} queued" + (f" ({h['queue_ahead']} ahead)" if h.get("queue_ahead") else ""))
            elif h["status"] == "waiting":
                parts.append(f"{label} waiting for the user's approval")
            else:
                parts.append(f"{label} {h['status']}, result follows")
        if parts:
            lines.append("Helpers: " + " · ".join(parts) + ".")
    ws = [w for w in wakeups.list_for_chat(session_id, pending_only=True) if w.get("origin") != goals.ORIGIN]
    if ws:
        lines.append("Wakeups: " + " · ".join(
            f'{w["when_text"]}{" (loop " + w["loop_text"] + ")" if w.get("loop_text") else ""} "{w["note"][:50]}"'
            for w in ws[:3]) + f". Left today: {budget_left(session_id)}.")
    st = state(session_id, owner)
    try:
        from src.lookout import watch as lookout_watch
        hint = lookout_watch.hint_for(session_id)
    except Exception:
        hint = ""
    if hint:
        lines.append(f"Lookout suggests: {hint}")
    if st.get("warning"):
        lines.append(f"Note: {st['warning']}")
    from src.agent import lead
    if st["plan_auto"] and _plan_open(session_id, owner) and not lead.is_lead_chat(session_id):
        plan = _active_plan(session_id, owner)
        started = bool(plan) and any(s.get("done") for s in plan.get("steps") or [])
        if (CONTINUATION.get() or {}).get("origin") == "plan" or not started:
            lines.append("Plan: do the current step (or part of it), tick it with update_steps (+ its result), then end the turn; "
                         "the plan's loop continues with the next step (don't arm another). Need the user? "
                         "ask_user pauses the loop by itself; the answer resumes it (no wakeup to cancel).")
        else:
            no, step = (_open_steps(plan) or [(0, "")])[0]
            lines.append(f'Plan: the approved plan has open steps (next: step {no} "{step[:60]}"). Work on it: '
                         "tick the step with update_steps and it continues by itself; else, after answering, you "
                         f"may continue it with schedule_wakeup when=turn_end repeat={len(_open_steps(plan))}.")
    if not lines:
        return ""
    text = "[Background] " + " ".join(lines)
    return text[:AUTONOMY_STATUS_MAX_CHARS]


_LAST_STATUS: Dict[str, str] = {}


def step_messages(*, session_id: Optional[str], round_num: int, run_id: Optional[str],
                  parent_run_id: Optional[str], review_source: Any, is_teacher: bool) -> List[dict]:
    """Messages joining model round at step boundary (steers, background, helper results)."""
    from src.agent import subagents
    helper = subagents.current_helper()
    if helper is not None:
        return subagents.take_steer_messages(helper["id"])
    if not session_id or review_source is not None or parent_run_id is not None or is_teacher:
        return []
    out = []
    try:
        text = status_block(session_id)
    except Exception:
        logger.debug("status block not built", exc_info=True)
        text = ""
    key = f"{run_id or ''}:{session_id}"
    if text and _LAST_STATUS.get(key) != text:
        _LAST_STATUS[key] = text
        try:
            from src.lookout import watch as lookout_watch
            lookout_watch.take_hint(session_id)
        except Exception:
            pass
        if len(_LAST_STATUS) > 500:
            _LAST_STATUS.clear()
        out.append({"role": "system", "content": text, "metadata": {"autonomy_status": True}})
    taken = list(subagents.take_results_for_turn(session_id))
    try:
        from src.agent import lead
        taken.extend(lead.step_messages(session_id, run_id))
    except Exception:
        logger.debug("lead messages not added", exc_info=True)
    _note_step_context(session_id, run_id, round_num, taken)
    return out + taken


_STEP_CONTEXT: Dict[str, dict] = {}


def _note_step_context(session_id: str, run_id: Optional[str], round_num: int, msgs: List[dict]) -> None:
    held = _STEP_CONTEXT.get(session_id)
    if held is None or held["run"] != (run_id or ""):
        held = _STEP_CONTEXT[session_id] = {"run": run_id or "", "items": []}
    for m in msgs:
        if not isinstance(m, dict) or not isinstance(m.get("content"), str) or not m.get("content"):
            continue
        if (m.get("metadata") or {}).get("autonomy_status") or (m.get("metadata") or {}).get("lead_status"):
            continue
        held["items"].append(
            {"round": int(round_num or 1), "role": m.get("role") or "user", "content": m["content"],
             **({"metadata": dict(m["metadata"])} if isinstance(m.get("metadata"), dict) else {})})


def take_step_context(session_id: Optional[str]) -> List[dict]:
    """Pop what the chat's turn took (save of its answer row)."""
    held = _STEP_CONTEXT.pop(str(session_id), None) if session_id else None
    return list(held["items"]) if held else []


# ── views for the API ─────────────────────────────────────────────────────

def snapshot(session_id: str, owner: Any) -> Dict[str, Any]:
    """Everything chat's banner, cards, chips and plan rail show."""
    from src.agent import runs as agent_runs, subagents, wakeups
    st = state(session_id, owner)
    helpers = subagents.list_for_chat(session_id, live_only=False, limit=50)
    pending = wakeups.list_for_chat(session_id, pending_only=True)
    paused_rows = wakeups.list_paused(session_id)
    run_active = agent_runs.is_active(session_id)
    plan_open = _plan_open(session_id, owner)
    restart_paused = bool(st["paused"]) and (bool(paused_rows) or _last_pause(session_id) == "restart_paused")
    plan = _plan_key(session_id, owner)
    bg = _shell_jobs(session_id, owner)
    queued = _queued_here(session_id, owner)
    queue = _queue_summary(owner)
    goal = _goal_here(session_id)
    project_run = _project_run_here(session_id)
    queue = {**queue, "records": _queue_records(queue)}
    turn, statuses = _status_records(session_id, owner, helpers=helpers, wakeups=pending, paused=paused_rows,
                                     bg_jobs=bg, queued=queued, queue_paused=bool(queue.get("paused")
                                                                                  or queue.get("hold_clock")),
                                     goal=goal, project_run=project_run)
    return {
        "plan_id": plan[0], "plan_version": plan[1], "plan_status": plan[2],
        "bg_jobs": bg,
        "session_id": session_id, "warning": st["warning"],
        "plan_auto": st["plan_auto"], "plan_open": plan_open, "paused": st["paused"],
        "plan_waiting": bool(plan_open and st["plan_auto"] and not run_active and not pending
                             and not st["paused"] and _plan_started(session_id, owner)),
        "restart_paused": restart_paused, "paused_wakeups": paused_rows,
        "run_active": run_active,
        "helpers": helpers, "wakeups": pending, "wakeups_left": budget_left(session_id),
        "helpers_left": budget_left(session_id, "helper"),
        "queued": queued,
        "queue": queue,
        "goal": goal,
        "project_run": project_run,
        "turn": turn, "statuses": statuses,
    }


def _status_records(session_id: str, owner: Any, **parts: Any) -> tuple:
    try:
        from core import hooks
        turn = (hooks.run("status.chat_turn", session_id, owner) or [None])[0]
        records = (hooks.run("status.for_chat", session_id, owner, parts={"turn": turn, **parts}) or [[]])[0]
        return turn, records
    except Exception:
        logger.debug("status records not built for %s", session_id, exc_info=True)
        return None, []


def _queue_records(queue: dict) -> list:
    """Status records of the owner's whole queue (every chat), for the Background tab rows."""
    try:
        from core import hooks
        items = queue.get("items") or []
        if not items:
            return []
        paused = bool(queue.get("paused") or queue.get("hold_clock"))
        return (hooks.run("status.queue_records", items, paused=paused) or [[]])[0]
    except Exception:
        logger.debug("queue records not built", exc_info=True)
        return []


def _project_run_here(session_id: str) -> Optional[dict]:
    try:
        from src.agent import lead
        return lead.chat_run_control(session_id)
    except Exception:
        return None


def _goal_here(session_id: str) -> Optional[dict]:
    try:
        from src.agent import goals
        return goals.active(session_id)
    except Exception:
        return None


def _queued_here(session_id: str, owner: Any) -> List[dict]:
    try:
        from src.agent import chat_queue
        return chat_queue.for_chat(owner, session_id)
    except Exception:
        return []


def _queue_summary(owner: Any) -> dict:
    try:
        from src.agent import chat_queue
        return chat_queue.live_summary(owner)
    except Exception:
        return {"items": [], "paused": False, "hold_clock": ""}


def _plan_key(session_id: str, owner: Any) -> tuple:
    """(id, version, status) of chat's rail plan; ("", 0, "") if none."""
    try:
        from src.plans import store as plans_store
        plan = plans_store.current(owner, session_id)
    except Exception:
        return "", 0, ""
    return (plan["id"], int(plan.get("version") or 0), plan["status"]) if plan else ("", 0, "")


def _shell_jobs(session_id: str, owner: Any) -> List[dict]:
    """chat's shell background jobs (running + recently ended)."""
    try:
        from src.sandbox import bg_jobs
        return bg_jobs.list_for_chat(session_id, owner)
    except Exception:
        logger.debug("bg jobs not listed for %s", session_id, exc_info=True)
        return []


def stop_job(session_id: str, owner: Any, job_id: str) -> Dict[str, Any]:
    """User stops one shell background job of this chat (Background tab).

    Same exact-identity kill as manage_bg_jobs; job must belong to chat and owner."""
    from src.sandbox import bg_jobs
    from src.tools.runtime.process_resources import job_from_record
    from src.tools.runtime.resources import ResourceIdentityError
    missing = {"error": "No such background job in this chat", "status": 404}
    rec = bg_jobs.peek(str(job_id or ""))
    if not isinstance(rec, dict) or rec.get("session_id") != session_id:
        return missing
    try:
        resource = job_from_record(rec)
    except ResourceIdentityError:
        return {"error": "This job's process can't be verified, so it isn't signalled.", "status": 409}
    if resource.thread_id != session_id or norm_owner(resource.owner) not in ("", norm_owner(owner)):
        return missing
    if rec.get("status") != "running":
        return {"stopped": False, "job_status": rec.get("status")}
    try:
        killed = bg_jobs.kill(job_id, expected=resource)
    except (ResourceIdentityError, OSError, ValueError) as error:
        return {"error": f"Not stopped: {error}", "status": 409}
    if not killed or not killed.get("killed"):
        return {"error": "Could not verify that the job stopped.", "status": 500}
    log(session_id, owner, "job_stopped", ref=job_id, by="user",
        detail=" ".join(str(killed.get("command") or "").split())[:200])
    return {"stopped": True, "job_status": killed.get("status")}


def _last_pause(session_id: str) -> str:
    """Latest of 'stopped' / 'restart_paused' / 'resumed' in log."""
    from core.database import ChatAutonomyLog
    db = _db()
    try:
        row = (db.query(ChatAutonomyLog.event)
               .filter(ChatAutonomyLog.session_id == session_id,
                       ChatAutonomyLog.event.in_(("stopped", "restart_paused", "resumed")))
               .order_by(ChatAutonomyLog.id.desc()).first())
        return str(row[0]) if row else ""
    finally:
        db.close()


def running(owner: Any) -> Dict[str, Any]:
    """Global Running panel: needs you / running / waiting across chats."""
    from core.database import ChatHelper, ChatWakeup
    from src.agent import subagents, wakeups
    db = _db()
    try:
        sids = {r[0] for r in db.query(ChatHelper.session_id).filter(
            owner_clause(ChatHelper.owner, owner), ChatHelper.status.in_(("queued", "running", "waiting"))).all()}
        sids |= {r[0] for r in db.query(ChatWakeup.session_id).filter(
            owner_clause(ChatWakeup.owner, owner), ChatWakeup.status.in_(("pending", "due", "paused"))).all()}
    finally:
        db.close()
    needs, live, waiting = [], [], []
    for sid in sorted(sids):
        title = chat_title(sid)
        for h in subagents.list_for_chat(sid, live_only=True, limit=20):
            item = {"session_id": sid, "chat": title, **h}
            (needs if h["status"] == "waiting" else live).append(item)
        for w in wakeups.list_for_chat(sid, pending_only=True) + wakeups.list_paused(sid):
            waiting.append({"session_id": sid, "chat": title, **w})
    return {"needs_you": needs, "running": live, "waiting": waiting,
            "total": len(needs) + len(live) + len(waiting)}


# ── restart: background work waits for the user ───────────────────────────

def pause_after_restart() -> List[str]:
    """After restart, pause interrupted chats until Resume. Returns paused chats."""
    from core.database import ChatHelper, ChatWakeup
    from src.agent import subagents, wakeups
    now = _utcnow()
    db = _db()
    try:
        paused_w: Dict[str, Any] = {}
        for r in db.query(ChatWakeup).filter(ChatWakeup.status == "paused").all():
            paused_w.setdefault(r.session_id, r.owner)
        interrupted: Dict[str, List[tuple]] = {}
        owners: Dict[str, Any] = {}
        for r in db.query(ChatHelper).filter(ChatHelper.status == "interrupted", ChatHelper.delivered.is_(False),
                                             ChatHelper.stopped == "interrupted by a restart").all():
            if r.finished_at and (now - r.finished_at).total_seconds() < 600:
                interrupted.setdefault(r.session_id, []).append(
                    (subagents.label({"name": r.name, "number": r.number}), int(r.rounds or 0)))
                owners.setdefault(r.session_id, r.owner)
        from src.agent import goals
        for sid, gowner in goals.active_chats():
            paused_w.setdefault(sid, gowner)
        for sid in set(paused_w) | set(interrupted):
            for r in db.query(ChatWakeup).filter(ChatWakeup.session_id == sid,
                                                 ChatWakeup.status.in_(("pending", "due"))).all():
                r.status, r.reason = "paused", "paused after a restart"
                paused_w.setdefault(sid, r.owner)
        db.commit()
    finally:
        db.close()
    sids = set(paused_w) | set(interrupted)
    for sid in sorted(sids):
        owner = paused_w.get(sid) or owners.get(sid)
        if chat_usable(sid):
            continue
        db = _db()
        try:
            row = _row(db, sid, owner)
            if row is not None:
                row.paused = True
                db.commit()
        finally:
            db.close()
        log(sid, owner, "restart_paused", by="server", detail="Outis restarted")
        bits = []
        n = len(wakeups.list_paused(sid))
        if goals.active(sid):
            bits.append("the goal")
            n -= sum(1 for w in wakeups.list_paused(sid) if w.get("origin") == goals.ORIGIN)
        if n:
            bits.append(f"{n} waiting continuation{'s' if n != 1 else ''}")
        for name, rounds in interrupted.get(sid, []):
            bits.append(f"helper \"{name}\" (interrupted after {rounds} steps; Retry on its card)")
        chat_notice(sid, "Outis restarted. Background work of this chat is paused: " + ", ".join(bits or ["none"])
                    + ". Press Resume in the Background tab above the message box to continue, or write.",
                    kind="restart_paused")
    return sorted(sids)


def _last_sealed(session_id: str) -> tuple:
    """(request, authority) for button continuation: last turn, else newest wakeup row."""
    request, authority = _LAST_TURN.get(session_id, (None, None))
    if request is not None or authority is not None:
        return request, authority
    from src.agent import wakeups
    return wakeups.last_sealed(session_id)


def resume_after_restart(session_id: str, owner: Any) -> Dict[str, Any]:
    """User Resume: paused wakeups fire, else helper results / plan continue."""
    from src.agent import lead as _lead, subagents, wakeups
    why = chat_usable(session_id)
    if why:
        return {"error": f"Nothing can run here: {why}.", "status": 409}
    db = _db()
    try:
        row = _row(db, session_id, owner)
        if row is not None:
            row.paused = False
            row.idle_in_row = 0
            row.failed_in_row = 0
            db.commit()
    finally:
        db.close()
    log(session_id, owner, "resumed", by="user")
    from src.agent import goals as _goals
    _goals.end_wait(session_id, "Resume")
    n = wakeups.unpause(session_id, user_turn=False)
    added = None
    if not n:
        request, authority = _last_sealed(session_id)
        if subagents.undelivered(session_id):
            added = wakeups.add_server(session_id, owner, kind="helper_result", origin="helper",
                                       note="A helper finished; use its result.", request=request,
                                       authority=authority)
            if added:
                wakeups.fire_turn_end(session_id)
        elif (state(session_id, owner)["plan_auto"] and _plan_open(session_id, owner)
              and not _lead.is_lead_chat(session_id)):
            added = arm_plan_loop(session_id, owner, request=request, authority=authority)
        elif not _lead.sleeps(session_id):
            from src.agent import goals
            added = goals.arm(session_id, owner, request=request, authority=authority)
    wakeups.kick()
    return {"ok": True, "resumed": n + int(bool(added))}


def continue_plan(session_id: str, owner: Any) -> Dict[str, Any]:
    """Plan rail Continue: loop of open steps."""
    from src.agent import wakeups
    why = chat_usable(session_id)
    if why:
        return {"error": f"Nothing can run here: {why}.", "status": 409}
    if not _plan_open(session_id, owner):
        return {"error": "This chat has no approved plan with open steps.", "status": 409}
    resume(session_id, owner)
    request, authority = _last_sealed(session_id)
    wid = arm_plan_loop(session_id, owner, request=request, authority=authority)
    return {"ok": True, "wakeup": wid}


def retry_helper(session_id: str, owner: Any, helper_id: str) -> Dict[str, Any]:
    """Helper card Retry: continuation restarting helper with same brief."""
    from src.agent import subagents, wakeups
    h = subagents.get(helper_id, steps=False)
    if h is None or str(h.get("session_id")) != str(session_id):
        return {"error": "helper not found", "status": 404}
    if h["status"] not in ("failed", "interrupted", "stopped"):
        return {"error": "Only a failed, stopped or interrupted helper can be retried.", "status": 409}
    why = chat_usable(session_id)
    if why:
        return {"error": f"Nothing can run here: {why}.", "status": 409}
    resume(session_id, owner)
    request, authority = _last_sealed(session_id)
    wid = wakeups.add_server(session_id, owner, kind="turn_end", origin="retry",
                             note=(f'The user pressed Retry on helper #{h["number"]} ("{h["name"][:80]}"). '
                                   f'Start it again: delegate_task action=retry helper=#{h["number"]}.'),
                             request=request, authority=authority, dedupe=False)
    wakeups.fire_turn_end(session_id)
    log(session_id, owner, "helper_retry", ref=helper_id, by="user", detail=f"#{h['number']}")
    return {"ok": True, "wakeup": wid}


def stop_all(owner: Any, *, by: str = "user") -> Dict[str, int]:
    out = {"chats": 0, "helpers": 0, "wakeups": 0}
    data = running(owner)
    sids = {i["session_id"] for k in ("needs_you", "running", "waiting") for i in data[k]}
    for sid in sids:
        res = stop_chat(sid, owner, by=by)
        out["chats"] += 1
        for k in ("helpers", "wakeups"):
            out[k] += int(res.get(k, 0))
    return out


def forget_session(session_id: str) -> None:
    """Deleted chat (purge): stop helpers, cancel wakeups. Archive / Trash park instead (src/data/lifecycle.py)."""
    try:
        from src.agent import subagents, wakeups
        subagents.stop_all(session_id, None, by="server", reason="the chat was removed")
        wakeups.cancel_where(session_id, reason="the chat was removed")
    except Exception:
        logger.debug("background work of %s not cleared", session_id, exc_info=True)


def prune_log(days: Optional[int] = None) -> int:
    from core.database import ChatAutonomyLog
    from src.constants import AUTONOMY_LOG_KEEP_DAYS
    cut = _utcnow() - timedelta(days=days or AUTONOMY_LOG_KEEP_DAYS)
    db = _db()
    try:
        n = db.query(ChatAutonomyLog).filter(ChatAutonomyLog.at < cut).delete()
        db.commit()
        return int(n or 0)
    finally:
        db.close()


def plain_ids(values: Iterable[Any]) -> List[str]:
    return [str(v) for v in values if str(v or "").strip()]
