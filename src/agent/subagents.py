"""Background helpers."""
from __future__ import annotations

import asyncio
import json
import logging
import re
import threading
import time
import uuid
from contextvars import ContextVar
from dataclasses import dataclass, field
from datetime import datetime, timezone
from typing import Any, Callable, Dict, List, Optional
from core.jsonutil import loads_or
from src.settings.read import setting_int

logger = logging.getLogger(__name__)

TERMINAL = ("done", "stopped", "failed", "interrupted")
LIVE = ("queued", "running", "waiting")

HELPER_CTX: ContextVar[Optional[dict]] = ContextVar("outis_chat_helper", default=None)
HELPER_OBSERVER: ContextVar[Optional[Callable[[dict], None]]] = ContextVar("outis_helper_observer", default=None)

HELPER_BRIEF = (
    "You are a helper (a background sub-agent) working for the main assistant of a chat. Do only the "
    "task below with the tools you have (need another one from the TOOL CATALOG: request_tools); the user "
    "can watch but does not answer questions. Don't ask the "
    "user anything. A call auto-review holds becomes a card and pauses you until the user answers (unanswered "
    "in time, or in an automation's run: denied with its reason): then change the approach, and if it "
    "really needs the user's OK, say so in your report. Messages marked as from the user or Lookout "
    "may arrive between your steps: follow them.\n"
    "Work in steps: one tool call, read its result, decide the next. Stop when the task is answered or "
    "your steps run low. Your LAST message is your report, as plain text with no tool call, in this "
    "format:\n"
    "Findings: what you found or did, the answer first.\n"
    "Evidence: the ids, paths, names, URLs and numbers it rests on; every change you made.\n"
    "Not done: what is left, failed or needs the user (omit when nothing).\n"
    "Never end on a tool call or with only thinking: the main assistant gets only that report."
)
STEER_TAIL = "[Message for you (the helper) while you work; take it into account.]"


def _utcnow() -> datetime:
    return datetime.now(timezone.utc).replace(tzinfo=None)


def _owner(value: Any) -> str:
    from core.owner_identity import row_owner
    return row_owner(value)


def _db():
    from core.database import SessionLocal
    return SessionLocal()


def _short(text: Any, limit: int = 160) -> str:
    from core.text_clip import clip
    return clip(text, limit, flat=True)


_NAME_LEAD = re.compile(
    r"^(?:(?:please|pls|kindly|now|then|also|first|next|so|ok(?:ay)?)[,:]?\s+)*"
    r"(?:(?:can|could|would|will) you\s+|i (?:want|need) you to\s+|you (?:should|must|will|need to)\s+|"
    r"your (?:task|job|goal) is (?:to\s+)?|the (?:task|goal) is (?:to\s+)?|task:\s*|goal:\s*|"
    r"go and\s+|try to\s+|help me\s+)?", re.I)
_NAME_TAIL_WORDS = {"a", "an", "the", "and", "or", "of", "for", "to", "in", "on", "at", "by", "with", "from",
                    "into", "that", "which", "all", "every", "each", "its", "their", "your", "my", "then", "so",
                    "as", "is", "are", "be", "if", "it"}


def helper_name(text: Any, *, limit: Optional[int] = None) -> str:
    """Short deterministic name from helper goal (<= 6 words)."""
    from src.constants import HELPER_NAME_MAX_CHARS
    limit = limit or HELPER_NAME_MAX_CHARS
    first = ""
    for line in str(text or "").splitlines():
        line = re.sub(r"^\s*(?:[-*#>]+|\d+[.)])\s*", "", line).strip()
        line = re.sub(r"^plan step \d+:\s*", "", line, flags=re.I)
        if line:
            first = line
            break
    first = re.sub(r"`+|\*\*|__", "", first)
    first = _NAME_LEAD.sub("", first).strip()
    first = re.split(r"(?<=[A-Za-z0-9)\]'\"])[.!?;:](?:\s|$)|\s[-\u2013\u2014]\s|,\s|\s\(", first, maxsplit=1)[0]
    words = [w for w in first.split() if w]
    words = words[:6]
    while len(words) > 2 and words[-1].lower().strip(".,;:") in _NAME_TAIL_WORDS:
        words.pop()
    name = " ".join(words).strip(" .,;:-")
    while len(name) > limit and " " in name:
        name = name.rsplit(" ", 1)[0].rstrip(" .,;:-")
    from core.text_clip import clip
    name = clip(name, limit)
    return (name[:1].upper() + name[1:]) if name else ""


def label(h: Optional[dict]) -> str:
    """Helper display name: goal name, else "Helper #n"."""
    h = h or {}
    name = str(h.get("name") or "").strip()
    if name and not re.fullmatch(r"helper\s*#?\s*\d+", name, re.I):
        return name
    return f"Helper #{h.get('number', '?')}"


def _visible(text: Any) -> str:
    """Step text without tool-call blocks (fenced calls streamed as text)."""
    try:
        from src.tools.parsing import strip_tool_blocks
        text = strip_tool_blocks(str(text or ""))
    except Exception:
        text = str(text or "")
    return re.sub(r"```[\s\S]*$", "", text).strip()


def current_helper() -> Optional[dict]:
    """{"id", "session_id", "number", "owner"} while code runs inside a helper."""
    return HELPER_CTX.get()


@dataclass
class _Live:
    id: str
    session_id: str
    owner: str
    number: int
    host: str
    stop: asyncio.Event = field(default_factory=asyncio.Event)
    answered: asyncio.Event = field(default_factory=asyncio.Event)
    answer: Optional[tuple] = None
    steer: List[dict] = field(default_factory=list)
    task: Optional[asyncio.Task] = None
    journals: list = field(default_factory=list)
    started: Optional[float] = None
    last_event: float = field(default_factory=time.monotonic)
    stop_reason: str = ""
    steps: List[dict] = field(default_factory=list)
    rounds: int = 0
    partial: str = ""
    last_write: float = 0.0
    stall_flag: str = ""
    armed: bool = False  # first-hand untrusted read
    sync: bool = False
    handoff: bool = False
    automation: bool = False
    detached: asyncio.Event = field(default_factory=asyncio.Event)
    held_tool: str = ""
    timed_out: bool = False
    changes: List[dict] = field(default_factory=list)
    seq: int = 0
    name: str = ""


_LIVE_BY_ID: Dict[str, _Live] = {}
_QUEUES: Dict[str, List[str]] = {}
_RUNNING: Dict[str, set] = {}
_SLOT_CHANGED: Optional[asyncio.Condition] = None
_APPROVAL_OF: Dict[str, str] = {}
_SPAWN_LOCK = threading.Lock()


def _cond() -> asyncio.Condition:
    global _SLOT_CHANGED
    if _SLOT_CHANGED is None:
        _SLOT_CHANGED = asyncio.Condition()
    return _SLOT_CHANGED


# ── rows / views ──────────────────────────────────────────────────────────

def _view(row, *, steps: bool = False) -> Dict[str, Any]:
    from src.constants import INHERITED_MODE_LABELS
    live = _LIVE_BY_ID.get(row.id)
    now = _utcnow()
    start = row.started_at or row.created_at
    end = row.finished_at or now
    queue_ahead = 0
    if row.status == "queued" and row.host in _QUEUES and row.id in _QUEUES[row.host]:
        queue_ahead = _QUEUES[row.host].index(row.id)
    st = loads_or(row.steps, [])
    if live is not None and live.steps:
        st = live.steps
    out = {
        "id": row.id, "number": int(row.number), "name": row.name or f"Helper #{row.number}",
        "status": row.status, "rounds": int(live.rounds if live is not None else row.rounds or 0),
        "max_rounds": int(row.max_rounds or 0), "model": row.model or "", "model_choice": row.model_choice,
        "tools": loads_or(row.tools, []), "plan_step": row.plan_step, "plan_id": row.plan_id,
        "elapsed_s": int(max(0.0, (end - start).total_seconds())) if row.status != "queued" else 0,
        "created_at": row.created_at.isoformat() + "Z" if row.created_at else None,
        "finished_at": row.finished_at.isoformat() + "Z" if row.finished_at else None,
        "current": next((x.get("text", "") for x in reversed(st) if x.get("kind") != "text"), ""),
        "writing": bool(st and st[-1].get("kind") == "text" and not st[-1].get("report")),
        "tail": [{"n": x.get("n"), "kind": x.get("kind"), "tool": x.get("tool", ""), "state": x.get("state", ""),
                  "text": _short(x.get("text"), 160) if x.get("kind") != "text" else _short(_visible(x.get("text")), 200)}
                 for x in st[-6:] if x.get("kind") != "text" or _visible(x.get("text"))][-4:],
        "queue_ahead": queue_ahead,
        "sync": bool(row.sync), "delivered": bool(row.delivered),
        "stopped": row.stopped or "", "error": row.error or "",
        "summary": (row.summary or "")[:600], "approval": loads_or(row.approval, {}) if row.status == "waiting" else None,
        "stop_requested": bool(row.stop_requested),
        "flag": (live.stall_flag if live is not None else ""),
        "outside_content": bool(row.outside_content),
        "mode": getattr(row, "mode", None) or "",
        "mode_label": INHERITED_MODE_LABELS.get(getattr(row, "mode", None) or "", ""),
    }
    out["label"] = label(out)
    if steps:
        out["steps"] = st
        out["task"] = row.task or ""
        out["summary"] = row.summary or ""
        out["result"] = row.result or ""
        out["calls"] = loads_or(row.calls, [])
        if live is not None and live.partial and row.status in LIVE:
            out["partial"] = live.partial[-2000:]
    return out


def list_for_chat(session_id: str, *, live_only: bool = False, limit: int = 20) -> List[Dict[str, Any]]:
    from core.database import ChatHelper
    db = _db()
    try:
        q = db.query(ChatHelper).filter(ChatHelper.session_id == session_id)
        if live_only:
            q = q.filter(ChatHelper.status.in_(LIVE))
        rows = q.order_by(ChatHelper.number.desc()).limit(limit).all()
        return [_view(r) for r in reversed(rows)]
    finally:
        db.close()


def get(helper_id: str, *, owner: Any = None, steps: bool = True) -> Optional[Dict[str, Any]]:
    from core.database import ChatHelper
    db = _db()
    try:
        row = db.query(ChatHelper).filter(ChatHelper.id == helper_id).first()
        if row is None or (owner is not None and _owner(row.owner) != _owner(owner)):
            return None
        out = _view(row, steps=steps)
        out["session_id"] = row.session_id
        return out
    finally:
        db.close()


def get_by_number(session_id: str, number: int) -> Optional[Dict[str, Any]]:
    from core.database import ChatHelper
    db = _db()
    try:
        row = db.query(ChatHelper).filter(ChatHelper.session_id == session_id,
                                          ChatHelper.number == int(number)).first()
        return _view(row) if row else None
    finally:
        db.close()


def roster_text(session_id: str) -> str:
    hs = list_for_chat(session_id, limit=10)
    if not hs:
        return "This chat has no helpers."
    return "This chat has " + ", ".join(f"#{h['number']} \"{h['name']}\" ({h['status']})" for h in hs) + "."


def _find(session_id: str, ref: Any) -> List[Dict[str, Any]]:
    """Helpers a model reference names; exact matches only."""
    hs = list_for_chat(session_id, limit=50)
    key = " ".join(str(ref if ref is not None else "").split()).lower()
    if key in ("", "all", "*", "helpers", "all helpers"):
        return hs
    m = re.fullmatch(r"(?:helper\s*)?#?\s*(\d+)", key)
    if m:
        return [h for h in hs if h["number"] == int(m.group(1))]
    key = key.strip("\"'“”")
    return [h for h in hs if h["name"].lower() == key or h["id"] == key]


def _update(helper_id: str, **values) -> None:
    from core.database import ChatHelper
    db = _db()
    try:
        row = db.query(ChatHelper).filter(ChatHelper.id == helper_id).first()
        if row is not None:
            for k, v in values.items():
                setattr(row, k, v)
            db.commit()
    finally:
        db.close()


def mark_delivered(helper_id: str) -> None:
    _update(helper_id, delivered=True)


def undelivered(session_id: str) -> bool:
    from core.database import ChatHelper
    db = _db()
    try:
        return db.query(ChatHelper.id).filter(ChatHelper.session_id == session_id,
                                              ChatHelper.status.in_(TERMINAL),
                                              ChatHelper.delivered.is_(False)).first() is not None
    finally:
        db.close()


def helper_for_approval(approval_id: Any) -> Optional[Dict[str, Any]]:
    """Waiting helper owning pending approval (None: not a helper's)."""
    key = str(approval_id or "")
    if not key:
        return None
    from core.database import ChatHelper
    db = _db()
    try:
        row = db.query(ChatHelper).filter(ChatHelper.approval_id == key).first()
        if row is None:
            return None
        out = _view(row)
        out["session_id"] = row.session_id
        out["owner"] = row.owner
        return out
    finally:
        db.close()


def approval_scope(approval_id: Any) -> str:
    """'' for chat's own approval; helper id for helper's."""
    key = str(approval_id or "")
    if key in _APPROVAL_OF:
        return _APPROVAL_OF[key]
    return ""


def creating_scope() -> str:
    h = current_helper()
    return str(h["id"]) if h else ""


def note_approval(approval_id: str, helper_id: str) -> None:
    _APPROVAL_OF[str(approval_id)] = str(helper_id)


def helper_parks(helper_id: Any) -> bool:
    """Helper can wait on a card (an automation's helper can't)."""
    live = _LIVE_BY_ID.get(str(helper_id or ""))
    return live is not None and not live.automation


def time_out_approval(approval_id: Any) -> bool:
    """Card past its timeout (store claimed it) denies waiting helper. True = a helper took it."""
    helper_id = _APPROVAL_OF.pop(str(approval_id or ""), "")
    live = _LIVE_BY_ID.get(helper_id)
    if live is None or live.answered.is_set():
        return False
    live.answer, live.timed_out = ("deny", None), True
    live.answered.set()
    from src.agent import autonomy, wakeups
    autonomy.log(live.session_id, live.owner, "approval_answered", ref=helper_id, by="server", detail="timeout")
    wakeups.trigger(live.session_id, "approval")
    return True


# ── spawn ─────────────────────────────────────────────────────────────────

def _live_count(session_id: Optional[str] = None, owner: Any = None) -> int:
    from core.database import ChatHelper
    db = _db()
    try:
        q = db.query(ChatHelper).filter(ChatHelper.status.in_(LIVE))
        if session_id:
            q = q.filter(ChatHelper.session_id == session_id)
        if owner is not None:
            from core.owner_identity import owner_clause, row_owner
            q = q.filter(owner_clause(ChatHelper.owner, row_owner(owner), empty="ownerless"))
        return q.count()
    finally:
        db.close()


def _error(message: str) -> dict:
    return {"error": message, "exit_code": 1}


def _host_key(url: Any) -> str:
    text = str(url or "").rstrip("/")
    return text.split("/v1")[0] if "/v1" in text else text


async def _capacity(url: str, model: Optional[str] = None) -> tuple[Optional[int], int]:
    """(total slots or None for remote API, helpers allowed at once)."""
    from src.models.sharing import share_of
    cap = max(1, setting_int("helper_max_parallel"))
    try:
        from src.automations.run_gate import probe_slots
        slots = await probe_slots(url, model)
        total = slots.get("total")
    except Exception:
        total = None
    if total is None:
        return None, cap
    policy, leave = share_of("helpers")
    if policy == "queue":
        return int(total), cap
    if policy == "idle":
        return int(total), 1
    return int(total), max(1, min(cap, int(total) - int(leave)))


def _plan_step_task(owner: Any, session_id: str, step_no: Any) -> tuple[Optional[dict], str, str]:
    """(plan, step text, error) for 1-based ``plan_step`` of approved plan."""
    try:
        n = int(str(step_no).strip().lstrip("#"))
    except (TypeError, ValueError):
        return None, "", "plan_step must be a step number (1, 2, ...)."
    try:
        from src.plans import store as plans_store
        plan = plans_store.active_plan(owner, session_id)
    except Exception:
        plan = None
    if not plan or plan.get("status") != "approved":
        return None, "", "This chat has no approved plan; give the helper a task instead."
    steps = plan.get("steps") or []
    if not 1 <= n <= len(steps):
        return None, "", f"The plan has steps 1-{len(steps)}."
    return plan, str(steps[n - 1].get("text") or ""), ""


async def spawn(args: dict, *, run: dict, owner: Any, session_id: str, background: bool = True,
                progress_cb=None, automation: bool = False) -> dict:
    """``delegate_task action=spawn``; automation runs always wait."""
    from src.agent import autonomy
    from src.tools.impl import delegate
    task = delegate.task_text(args)
    plan, plan_step = None, None
    if args.get("plan_step") not in (None, "") and not automation:
        plan, step_text, err = _plan_step_task(owner, session_id, args.get("plan_step"))
        if err:
            return _error(err)
        plan_step = int(str(args.get("plan_step")).strip().lstrip("#"))
        goal = str(plan.get("goal") or plan.get("title") or "")
        task = (f"Plan step {plan_step}: {step_text}\nPlan goal: {goal}\n\n{task}").strip()
    if not task:
        return _error("delegate_task needs a task: what the helper should do and report.")
    why = autonomy.chat_usable(session_id)
    if why:
        return _error(f"No helpers here: {why}.")
    if autonomy.paused(session_id) and not automation:
        return _error("The user stopped background work in this chat; it starts again when they write. "
                      "Do the work yourself or ask.")
    for h in list_for_chat(session_id, live_only=True, limit=50):
        row = get(h["id"], steps=True) or {}
        if row.get("task") == task:
            return _ok(f"Helper #{h['number']} \"{h['name']}\" already works on this ({h['status']}). "
                       "Its result comes to this chat by itself.", "carry on with other steps.")
    cap = max(0, setting_int("helper_max_parallel"))
    if cap == 0:
        return _error("Helpers are off (Settings > Agent Tools > Long runs); do the work yourself.")
    refusal = _cap_refusal(session_id, owner, cap)
    if refusal:
        return refusal
    tools, refused, err = delegate.resolve_tools(args, run)
    if err:
        return _error(err)
    if plan is not None and not args.get("tools"):
        step_tools = (plan.get("steps") or [])[plan_step - 1].get("tools") or []
        narrowed = [t for t in tools if t in set(step_tools)]
        tools = narrowed or tools
    contract, kept, dropped = delegate.child_contract(
        tools, requestable=None if automation else delegate.parent_executable_tools(run))
    if contract is None:
        return _error("None of the requested tools can be given to a helper.")
    model_choice = "fast" if str(args.get("model") or "").strip().lower() == "fast" else "default"
    url, model, headers = delegate.resolve_child_model(run, owner, model_choice)
    if not url or not model:
        return _error("No model is available for a helper.")
    total, _capn = await _capacity(url, model)
    same_host = _host_key(url) == _host_key(run.get("endpoint_url"))
    handoff = bool(total == 1 and same_host)
    sync = (not background) or handoff or automation
    max_rounds = max(1, min(int(args.get("max_rounds") or 0) or setting_int("helper_max_rounds"),
                            setting_int("helper_max_rounds")))
    from src.constants import HELPER_NAME_MAX_CHARS, INHERITED_MODE_PLAN
    name = _short(args.get("name"), HELPER_NAME_MAX_CHARS) if str(args.get("name") or "").strip() else ""
    name = name or helper_name(delegate.task_text(args) or task) or helper_name(task) or "Helper"
    hid = uuid.uuid4().hex[:12]
    mode = delegate.parent_mode(run)
    from core.database import ChatHelper
    with _SPAWN_LOCK:
        refusal = _cap_refusal(session_id, owner, cap)
        if refusal:
            return refusal
        ok, _left = autonomy.take_budget(session_id, owner, "helper")
        if not ok:
            return _error("This chat started today's helpers (Settings > Agent Tools > Long runs). "
                          "Do the rest yourself.")
        try:
            number = autonomy.next_helper_number(session_id, owner)
            db = _db()
            try:
                db.add(ChatHelper(id=hid, session_id=session_id, owner=_owner(owner) or None, number=number,
                                  name=name, task=task, tools=json.dumps(kept), model_choice=model_choice,
                                  model=model, host=_host_key(url), plan_id=(plan or {}).get("id"),
                                  plan_step=plan_step, status="queued", sync=bool(sync), max_rounds=max_rounds,
                                  steps="[]", mode=mode or None))
                db.commit()
            finally:
                db.close()
        except Exception:
            autonomy.refund_budget(session_id, owner, "helper")
            raise
    if plan is not None:
        _note_plan_step(owner, plan, plan_step, hid, "queued")
    autonomy.log(session_id, owner, "helper_started", ref=hid, by="automation" if automation else "agent",
                 detail=f"#{number} {name} ({model_choice}, {len(kept)} tools)")
    live_rec = _Live(id=hid, session_id=session_id, owner=_owner(owner), number=number, host=_host_key(url),
                     sync=sync, handoff=handoff, automation=automation, name=name)
    _LIVE_BY_ID[hid] = live_rec
    plan_info = {"plan": plan, "step": plan_step}
    coro = _run(live_rec, task=task, run=run, owner=owner, contract=contract, endpoint=(url, model, headers),
                max_rounds=max_rounds, plan_info=plan_info)
    note = (f" Not available to it: {', '.join(list(refused) + list(dropped))}." if (refused or dropped) else "")
    helper_ref = {"id": hid, "number": number}
    if not sync:
        live_rec.task = asyncio.get_running_loop().create_task(coro)
        queued = len(_QUEUES.get(live_rec.host, []))
        where = f"queued: {queued} ahead" if queued else "starting"
        limits = "; Plan mode limits, as this turn" if mode == INHERITED_MODE_PLAN else ""
        return _ok(f"Started helper #{number} \"{name}\" (tools: {', '.join(kept[:8])}"
                   f"{'…' if len(kept) > 8 else ''}; up to {max_rounds} steps; {where}{limits}). Its result comes to "
                   f"this chat by itself.{note}", "carry on with other steps; don't repeat its work.",
                   helper={**helper_ref, "status": "queued"})
    live_rec.task = asyncio.get_running_loop().create_task(coro)
    detach = asyncio.ensure_future(live_rec.detached.wait())
    try:
        await asyncio.wait({live_rec.task, detach}, return_when=asyncio.FIRST_COMPLETED)
    except asyncio.CancelledError:
        live_rec.stop_reason = "the main turn was stopped"
        live_rec.stop.set()
        raise
    finally:
        if not detach.done():
            detach.cancel()
    if not live_rec.task.done():
        return _ok(f"Helper #{number} \"{name}\" waits for the user's approval ({live_rec.held_tool or 'a call'}); "
                   "it goes on in the background and its result comes to this chat by itself.",
                   "carry on with other steps or end this turn; don't repeat its work.",
                   helper={**helper_ref, "status": "waiting"})
    row = get(hid) or {}
    _update(hid, delivered=True)
    _adopt_journals([hid])
    out = {"output": (row.get("result") or "(no result)") + note,
           "exit_code": 1 if row.get("status") == "failed" else 0,
           "untrusted_content": bool(row.get("outside_content")),
           "helper": {**helper_ref, "status": row.get("status")},
           "next_hint": "use the result; don't repeat its work."}
    state, reason = result_outcome(row)
    if state != "ok":
        from src.tools import outcome as _outcome
        _outcome.set_outcome(out, state, reason)
    return out


def result_outcome(row: dict) -> tuple:
    """(outcome, reason) of a finished helper row; never from its text."""
    status = row.get("status")
    if status == "failed":
        return "failed", _short(row.get("error") or "no result", 80)
    stopped = status in ("stopped", "interrupted")
    if stopped and not (row.get("summary") or row.get("calls")):
        return "failed", "stopped before any result"
    if stopped or row.get("stopped"):
        return "partial", "stopped: " + _short(row.get("stopped") or status, 80)
    if row.get("error"):
        return "partial", "ended with an error"
    return "ok", ""


def _cap_refusal(session_id: str, owner: Any, cap: int) -> Optional[dict]:
    from src.constants import HELPER_MAX_PER_OWNER
    live = list_for_chat(session_id, live_only=True, limit=50)
    if len(live) >= cap:
        names = ", ".join(f"#{h['number']} {h['name']}" for h in live)
        return _error(f"{len(live)} helpers already run or wait in this chat ({names}). Wait for one "
                      "(delegate_task action=wait) or stop one (action=stop).")
    if _live_count(owner=owner) >= HELPER_MAX_PER_OWNER:
        return _error(f"{HELPER_MAX_PER_OWNER} helpers already run across your chats; wait for one to finish.")
    return None


def _adopt_journals(helper_ids: List[str]) -> None:
    """Child journals join running parent journal once (delivery)."""
    try:
        from src.tools.runtime.journal import adopt_child_actions, current_journal
        parent = current_journal()
        for hid in helper_ids:
            live = _LIVE_BY_ID.pop(hid, None)
            if live is not None and parent is not None and live.journals:
                adopt_child_actions(parent, live.journals)
    except Exception:
        logger.debug("helper journals not adopted", exc_info=True)


def _ok(text: str, next_step: str, **extra) -> dict:
    return {"output": f"{text}\nNext: {next_step}", "exit_code": 0, **extra}


def _note_plan_step(owner: Any, plan: dict, step: Optional[int], helper_id: str, state: str) -> None:
    try:
        from src.plans import store as plans_store
        plans_store.set_step_helper(owner, plan["id"], step, helper_id, state)
    except Exception:
        logger.debug("plan step helper not noted", exc_info=True)


# ── the runner ────────────────────────────────────────────────────────────

async def _wait_slot(live: _Live, url: str, model: Optional[str] = None) -> bool:
    """Queue for slot on helper's host. False: stopped while queued."""
    cond = _cond()
    q = _QUEUES.setdefault(live.host, [])
    q.append(live.id)
    try:
        while True:
            _total, cap = await _capacity(url, model)
            running = _RUNNING.setdefault(live.host, set())
            if live.stop.is_set():
                return False
            if q and q[0] == live.id and len(running) < cap:
                running.add(live.id)
                return True
            async with cond:
                try:
                    await asyncio.wait_for(cond.wait(), timeout=5)
                except asyncio.TimeoutError:
                    pass
    finally:
        if live.id in q:
            q.remove(live.id)


async def _release_slot(live: _Live) -> None:
    _RUNNING.get(live.host, set()).discard(live.id)
    cond = _cond()
    async with cond:
        cond.notify_all()


def _note_change(live: _Live, data: dict) -> None:
    """Keep tool_output event that changed something (HELPER_OBSERVER)."""
    if data.get("ask_user") or data.get("approval_required") or data.get("error") or data.get("blocked") \
            or data.get("exit_code") not in (0, None) or len(live.changes) >= 100:
        return
    try:
        from src.tools.impl.delegate import _is_change
        if not _is_change(str(data.get("tool") or ""), data.get("command")):
            return
    except Exception:
        return
    live.changes.append({k: v for k, v in data.items() if k != "output"} | {"output": _short(data.get("output"), 500)})


def _describe_call(tool: Any, command: Any) -> dict:
    """Chat's own words for call (src/tools/describe), {} when none."""
    try:
        from src.tools.describe import describe_call
        return describe_call(str(tool or ""), command) or {}
    except Exception:
        return {}


def _asked(tool: Any, command: Any) -> str:
    return _short(_describe_call(tool, command).get("asked"), 140)


def _step(live: _Live, kind: str, **fields) -> dict:
    """New transcript step with id ``n``."""
    live.seq += 1
    st = {"n": live.seq, "at": _utcnow().isoformat() + "Z", "kind": kind, **fields}
    live.steps.append(st)
    return st


def _on_event_factory(live: _Live):
    """sub-chat transcript drawn with chat renderer."""
    from src.constants import HELPER_PROGRESS_WRITE_SECONDS, HELPER_STEP_TEXT_CHARS, HELPER_STEPS_KEPT

    def _text_step(rnd) -> dict:
        last = live.steps[-1] if live.steps else None
        if last is not None and last.get("kind") == "text" and not last.get("report"):
            return last
        return _step(live, "text", text="", thinking="", round=rnd)

    def on_event(kind: str, data: dict) -> None:
        live.last_event = time.monotonic()
        if isinstance(data.get("round"), int):
            live.rounds = max(live.rounds, int(data["round"]))
        rnd = data.get("round") if isinstance(data.get("round"), int) else live.rounds
        if kind == "tool_start":
            asked = _asked(data.get("tool"), data.get("command"))
            _step(live, "tool", tool=str(data.get("tool") or ""), round=rnd,
                  command=str(data.get("command") or "")[:HELPER_STEP_TEXT_CHARS],
                  text=asked or f"{data.get('tool')}: {_short(data.get('command'), 140)}", state="running",
                  describe=_describe_call(data.get("tool"), data.get("command")))
        elif kind == "tool_output":
            # first-hand untrusted read makes report outside.
            if data.get("firsthand"):
                live.armed = True
            _note_change(live, data)
            state = ("needs approval" if (data.get("ask_user") or data.get("approval_required")) else
                     "failed" if (data.get("error") or data.get("exit_code") not in (0, None)) else "done")
            out = str(data.get("output") or data.get("error") or "")
            for st in reversed(live.steps):
                if st.get("kind") == "tool" and st.get("tool") == str(data.get("tool") or "") and st.get("state") == "running":
                    break
            else:
                st = _step(live, "tool", tool=str(data.get("tool") or ""), round=rnd,
                           command=str(data.get("command") or "")[:HELPER_STEP_TEXT_CHARS],
                           text=_asked(data.get('tool'), data.get('command')) or f"{data.get('tool')}", state=state)
            st["state"] = state
            if isinstance(data.get("describe"), dict) and data["describe"]:
                st["describe"] = data["describe"]
            st["output"] = out[:HELPER_STEP_TEXT_CHARS] + ("…" if len(out) > HELPER_STEP_TEXT_CHARS else "")
            st["exit_code"] = data.get("exit_code")
            if data.get("error"):
                st["error"] = _short(data.get("error"), 300)
        elif kind == "delta":
            delta = str(data.get("delta") or "")
            live.partial = (live.partial + delta)[-4000:]
            st = _text_step(rnd)
            st["text"] = (st["text"] + delta)[-HELPER_STEP_TEXT_CHARS:]
        elif kind == "thinking":
            st = _text_step(rnd)
            st["thinking"] = (st.get("thinking", "") + str(data.get("delta") or ""))[-HELPER_STEP_TEXT_CHARS:]
        elif kind == "report":
            _step(live, "text", text=str(data.get("text") or "")[:HELPER_STEP_TEXT_CHARS], thinking="",
                  report=str(data.get("source") or ""), round=rnd)
        elif kind == "steer_taken":
            pass
        else:
            return
        del live.steps[:-HELPER_STEPS_KEPT]
        now = time.monotonic()
        if now - live.last_write >= HELPER_PROGRESS_WRITE_SECONDS or kind in ("tool_output", "report"):
            live.last_write = now
            _update(live.id, rounds=live.rounds, steps=json.dumps(live.steps))
    return on_event


async def _stall_watch(live: _Live) -> None:
    """Stall guess, never stop: note + flag; Lookout or user decides."""
    from src.agent import autonomy
    from src.constants import HELPER_STALL_SECONDS
    flagged_at = 0.0
    while not live.stop.is_set():
        await asyncio.sleep(15)
        quiet = time.monotonic() - live.last_event
        if quiet > HELPER_STALL_SECONDS and live.last_event > flagged_at:
            flagged_at = time.monotonic()
            live.stall_flag = f"no progress for {int(quiet // 60)} min"
            live.steer.append({"by": "server", "text": (
                f"No new step for {int(quiet // 60)} minutes. If a call hangs or you are going in circles, "
                "change the approach or finish now with what you have."), "at": _utcnow().isoformat() + "Z"})
            autonomy.log(live.session_id, live.owner, "helper_stall_flag", ref=live.id, by="server",
                         detail=f"#{live.number}: {live.stall_flag}")


async def _run(live: _Live, *, task: str, run: dict, owner: Any, contract, endpoint: tuple,
               max_rounds: int, plan_info: dict) -> None:
    from src.agent import autonomy
    from src.constants import HELPER_MAX_TOKENS, HELPER_MAX_TOOL_CALLS
    from src.models.sharing import model_consumer
    from src.tools.impl import delegate
    url = endpoint[0]
    token = HELPER_CTX.set({"id": live.id, "session_id": live.session_id, "number": live.number,
                            "owner": live.owner})
    all_calls: list = []
    summary, error, stopped, status = "", "", "", "done"
    rounds_used = 0
    budget_s = 60.0 * max(1, setting_int("helper_timeout_minutes"))
    watcher = None
    got_slot = False
    try:
        if not live.handoff:
            got_slot = await _wait_slot(live, url, endpoint[1] if len(endpoint) > 1 else None)
            if not got_slot:
                status, stopped = "stopped", live.stop_reason or "stopped before it started"
                return
        live.started = time.monotonic()
        live.last_event = time.monotonic()
        _update(live.id, status="running", started_at=_utcnow())
        if plan_info.get("plan"):
            _note_plan_step(owner, plan_info["plan"], plan_info["step"], live.id, "running")
        watcher = asyncio.get_running_loop().create_task(_stall_watch(live))
        exact, extra = None, []
        used_s = 0.0
        while True:
            seg_start = time.monotonic()
            with model_consumer("helpers"):
                result = await delegate.run_subagent(
                    task=task, tools=list(contract.offered), run=run, owner=owner, session_id=live.session_id,
                    max_rounds=max(1, max_rounds - rounds_used), stop_event=live.stop,
                    on_event=_on_event_factory(live), keep_held=not live.automation, exact_approval=exact,
                    extra_messages=extra, endpoint=endpoint, max_tool_calls=HELPER_MAX_TOOL_CALLS,
                    timeout_s=max(30.0, budget_s - used_s), contract=contract, brief=HELPER_BRIEF,
                    helper_run=True, max_tokens=HELPER_MAX_TOKENS)
            used_s += time.monotonic() - seg_start
            rounds_used += int(result.get("rounds") or 0)
            all_calls.extend(c for c in result.get("calls") or [] if not c.get("held"))
            live.journals.extend(result.get("journals") or [])
            summary = result.get("summary") or summary
            error = result.get("error") or ""
            stopped = result.get("stopped") or ""
            held = [h for h in result.get("held") or [] if h.get("approval_id")]
            if live.stop.is_set():
                stopped = live.stop_reason or "stopped"
                status = "stopped"
                for h in held:
                    _discard_approval(h["approval_id"], owner)
                break
            if not held or live.automation:
                # automation helper never waits on card
                status = "failed" if (error and not summary and not all_calls) else "done"
                break
            first = held[0]
            for h in held[1:]:
                _discard_approval(h["approval_id"], owner)
            if got_slot:
                got_slot = False
                await _release_slot(live)
            decision, exact = await _pause_for_approval(live, first, owner)
            if decision is None:
                stopped = live.stop_reason or "stopped while waiting for approval"
                status = "stopped"
                break
            live.handoff = False
            got_slot = await _wait_slot(live, url, endpoint[1] if len(endpoint) > 1 else None)
            if not got_slot:
                stopped = live.stop_reason or "stopped while waiting for a model slot"
                status = "stopped"
                if exact is not None:
                    _discard_approval(first["approval_id"], owner)
                break
            progress = "\n".join(s.get("text", "") + (f" -> {s.get('state')}" if s.get("state") else "")
                                 for s in live.steps[-15:])
            if decision == "deny" or exact is None:
                why = ("Nobody answered its approval card in time, so it was DENIED; it did not run."
                       if live.timed_out else "The user DENIED it; it did not run.")
                extra = [{"role": "system", "content": (
                    "You were paused while the user looked at your call "
                    f"{first['tool']}. {why} Steps so far:\n{progress}\n"
                    "Continue without it (do not retry it) and finish the task.")}]
                exact = None
            else:
                extra = [{"role": "system", "content": (
                    f"You were paused while the user looked at your call {first['tool']}. The user approved it; "
                    f"it runs now and its result follows. Steps so far:\n{progress}\nContinue the task.")}]
            if rounds_used >= max_rounds:
                stopped = "step budget reached"
                break
    except asyncio.CancelledError:
        status, stopped = "stopped", live.stop_reason or "stopped"
        raise
    except Exception as exc:
        logger.warning("helper %s failed", live.id, exc_info=True)
        status, error = "failed", _short(str(exc) or type(exc).__name__, 300)
    finally:
        HELPER_CTX.reset(token)
        if watcher is not None:
            watcher.cancel()
        await _release_slot(live)
        _finish(live, status=status, summary=summary, error=error, stopped=stopped, calls=all_calls,
                tools=list(contract.offered), rounds=max(rounds_used, live.rounds), plan_info=plan_info,
                owner=owner)


def _discard_approval(approval_id: str, owner: Any) -> None:
    try:
        from src.tools.approvals import tool_approval_store
        tool_approval_store.discard([approval_id], owner=owner)
    except Exception:
        logger.debug("helper approval not discarded", exc_info=True)
    _APPROVAL_OF.pop(str(approval_id), None)


async def _pause_for_approval(live: _Live, held: dict, owner: Any) -> tuple:
    """Wait for user's answer on helper card. (decision, exact) or (None, None) if stopped."""
    from src.agent import autonomy
    card = dict(held.get("card") or {})
    card["options"] = [o for o in card.get("options") or [] if o.get("value") in ("approve_task", "deny")]
    card["helper"] = {"id": live.id, "number": live.number, "name": live.name, "label": label(
        {"name": live.name, "number": live.number})}
    note_approval(held["approval_id"], live.id)
    live.answer = None
    live.timed_out = False
    live.answered.clear()
    live.held_tool = str(held.get("tool") or "")
    if live.sync:
        live.sync = False
        _update(live.id, sync=False)
        live.detached.set()
    _update(live.id, status="waiting", approval_id=held["approval_id"], approval=json.dumps(card))
    autonomy.log(live.session_id, owner, "approval_waited", ref=live.id, by="helper",
                 detail=f"#{live.number} {held.get('tool')}")
    autonomy.notify(live.session_id, owner, f"{label({'name': live.name, 'number': live.number})} needs you in "
                    f"{autonomy.chat_title(live.session_id)}",
                    f"{held.get('tool')}: {_short(card.get('summary') or held.get('command'), 200)}"
                    + (f" (denied at {autonomy._clock(card['deny_at'])} if unanswered)" if card.get("deny_at") else ""),
                    kind="approval", loud=bool(card.get("deny_at")))
    waiter = asyncio.ensure_future(live.answered.wait())
    stopper = asyncio.ensure_future(live.stop.wait())
    try:
        await asyncio.wait({waiter, stopper}, return_when=asyncio.FIRST_COMPLETED)
    finally:
        for f in (waiter, stopper):
            if not f.done():
                f.cancel()
    live.last_event = time.monotonic()
    _update(live.id, status="running", approval_id=None, approval=None)
    if live.stop.is_set() and live.answer is None:
        _discard_approval(held["approval_id"], owner)
        return None, None
    decision, exact = live.answer or ("deny", None)
    return decision, exact


def answer_approval(helper_id: str, decision: str, *, owner: Any) -> Dict[str, Any]:
    """User answered helper card (inline, Needs-you)."""
    from src.tools.approvals import tool_approval_store
    live = _LIVE_BY_ID.get(helper_id)
    row = get(helper_id, owner=owner, steps=False)
    if row is None:
        return {"error": "helper not found", "status": 404}
    if live is None or row["status"] != "waiting":
        return {"error": "This helper is not waiting for an approval any more.", "status": 409}
    approval_id = (row.get("approval") or {}).get("approval_id")
    decision = "deny" if str(decision or "").lower() == "deny" else "approve_task"
    exact = tool_approval_store.consume(approval_id, decision=decision, owner=owner, session_id=row["session_id"])
    _APPROVAL_OF.pop(str(approval_id), None)
    if decision != "deny" and exact is None:
        return {"error": tool_approval_store.refusal_for(approval_id, owner=owner, session_id=row["session_id"])
                or "This approval could not be used.", "status": 409}
    live.answer = (decision, exact)
    live.answered.set()
    from src.agent import autonomy, wakeups
    autonomy.log(row["session_id"], owner, "approval_answered", ref=helper_id, by="user", detail=decision)
    wakeups.trigger(row["session_id"], "approval")
    return {"ok": True, "decision": decision}


def _finish(live: _Live, *, status: str, summary: str, error: str, stopped: str, calls: list, tools: list,
            rounds: int, plan_info: dict, owner: Any) -> None:
    from src.agent import autonomy, wakeups
    from src.constants import HELPER_RESULT_STORE_MAX_CHARS
    from src.tools.impl import delegate
    sync = live.sync
    if status == "done" and stopped == "stopped":
        status = "stopped"
    partial = summary or live.partial.strip()
    rendered = delegate._render({"summary": partial, "calls": calls, "tools": tools, "dropped": [],
                                 "stopped": stopped, "error": error})
    who = f"Helper #{live.number}" + (f" \"{live.name}\"" if live.name else "")
    head = {"done": f"{who} finished.", "stopped": f"{who} was stopped ({stopped}); "
            "partial result.", "failed": f"{who} failed: {error or 'no result'}."}.get(status, "")
    if status == "done" and (stopped or error):
        head = f"{who} stopped early ({stopped or 'error'}); partial result."
    result_text = _stored(head + "\n" + rendered, HELPER_RESULT_STORE_MAX_CHARS)
    _update(live.id, status=status, summary=_stored(partial, HELPER_RESULT_STORE_MAX_CHARS),
            result=result_text,
            error=error or None, stopped=stopped or None, calls=json.dumps(calls[-100:]), rounds=rounds,
            steps=json.dumps(live.steps), finished_at=_utcnow(), approval_id=None, approval=None,
            delivered=bool(sync), outside_content=bool(live.armed),
            tools=json.dumps(sorted(set(tools)), ensure_ascii=False))
    autonomy.log(live.session_id, owner, f"helper_{status}", ref=live.id, by="helper",
                 detail=f"#{live.number}: {stopped or error or 'ok'}")
    observer = HELPER_OBSERVER.get()
    if observer is not None:
        try:
            observer({"helper_id": live.id, "number": live.number, "session_id": live.session_id,
                      "status": status, "name": (get(live.id, steps=False) or {}).get("name", ""),
                      "summary": _short(partial, 2000), "changes": list(live.changes)})
        except Exception:
            logger.debug("helper observer failed", exc_info=True)
    if live.automation:
        if not live.journals:
            _LIVE_BY_ID.pop(live.id, None)
        return
    from core import activity_log
    activity_log.record(owner, "helper", status, ref=live.id, session_id=live.session_id,
                        title=f"{label({'name': live.name, 'number': live.number})} in "
                              f"{autonomy.chat_title(live.session_id)}",
                        detail=stopped or error or _short(partial, 300))
    if plan_info.get("plan"):
        _note_plan_step(owner, plan_info["plan"], plan_info["step"], live.id, status)
        try:
            from src.plans import store as plans_store
            plans_store.add_helper_note(owner, plan_info["plan"]["id"], plan_info["step"],
                                       f"{label({'name': live.name, 'number': live.number})} ({status}): {_short(partial, 600)}")
        except Exception:
            logger.debug("plan note not added", exc_info=True)
    if status == "failed":
        autonomy.notify(live.session_id, owner, f"{label({'name': live.name, 'number': live.number})} failed in "
                        f"{autonomy.chat_title(live.session_id)}",
                        error or "no result")
    if not sync:
        wakeups.trigger(live.session_id, "helper", str(live.number))
        pending = wakeups.list_for_chat(live.session_id, pending_only=True)
        if not any(w["kind"] in ("helpers", "helper") for w in pending):
            wakeups.add_server(live.session_id, owner, kind="helper_result", origin="helper",
                               note="A helper finished; use its result.")
        wakeups.kick()
    if not live.journals:
        _LIVE_BY_ID.pop(live.id, None)


# ── delivery into the parent ──────────────────────────────────────────────

def _stored(text: str, limit: int) -> str:
    """Storage guard; a cut says so."""
    text = text or ""
    if len(text) <= limit:
        return text
    return text[:limit] + f"\n[cut at {limit} characters for storage]"


def _bounded_for_model(text: str, number: Any, *, owner: Any = None, session_id: Optional[str] = None) -> str:
    """Injected helper result under the central per-result bound; overflow spills to a file (preview + path), else
    cut with a marker naming action=result."""
    from src.tools.budget import current
    limit = current().result_limit("delegate_task")
    if len(text) <= limit:
        return text
    try:
        from src.tools.output_spill import spill_text
        spilled = spill_text(text, owner=str(owner) if owner else None, session_id=session_id,
                             reason="helper result")
    except Exception:
        logger.debug("helper result spill failed", exc_info=True)
        spilled = None
    if spilled:
        return spilled
    return (text[:limit] + f"\n[result cut at {limit} characters; delegate_task action=result "
                           f"helper=#{number} shows it again]")


def take_results_for_turn(session_id: str) -> List[dict]:
    """Finished undelivered helpers' results as untrusted messages (once)."""
    from core.database import ChatHelper
    db = _db()
    try:
        rows = db.query(ChatHelper).filter(ChatHelper.session_id == session_id, ChatHelper.status.in_(TERMINAL),
                                           ChatHelper.delivered.is_(False)).order_by(ChatHelper.number).all()
        out = []
        ids = []
        for row in rows:
            row.delivered = True
            ids.append(row.id)
            text = _bounded_for_model(row.result or row.summary or "(no result)", row.number,
                                      owner=row.owner, session_id=row.session_id)
            from src.trust.prompt_security import untrusted_context_message
            out.append(untrusted_context_message(f"helper #{row.number} \"{row.name or ''}\" result", text,
                                                 arm_tool_gate=bool(row.outside_content)))
        db.commit()
    finally:
        db.close()
    if ids:
        _adopt_journals(ids)
    return out


# ── steering ──────────────────────────────────────────────────────────────

def steer(helper_id: str, text: str, *, owner: Any, by: str = "user") -> Dict[str, Any]:
    from src.agent import autonomy
    from src.constants import HELPER_STEER_MAX_CHARS
    text = str(text or "").strip()[:HELPER_STEER_MAX_CHARS]
    if not text:
        return {"error": "empty message", "status": 400}
    row = get(helper_id, owner=owner, steps=False)
    if row is None:
        return {"error": "helper not found", "status": 404}
    live = _LIVE_BY_ID.get(helper_id)
    if live is None or row["status"] not in LIVE:
        return {"error": "This helper has finished; ask the main agent instead.", "status": 409}
    live.steer.append({"by": by, "text": text, "at": _utcnow().isoformat() + "Z"})
    _step(live, "steer", by=by, text=f"{'You' if by == 'user' else 'Lookout'}: {_short(text, 2000)}", state="queued")
    _update(helper_id, steps=json.dumps(live.steps))
    autonomy.log(row["session_id"], owner, "helper_steered", ref=helper_id, by=by, detail=_short(text, 200))
    return {"ok": True, "queued": len(live.steer)}


def take_steer_messages(helper_id: str) -> List[dict]:
    live = _LIVE_BY_ID.get(helper_id)
    if live is None or not live.steer:
        return []
    items, live.steer = live.steer, []
    for st in live.steps:
        if st.get("kind") == "steer" and st.get("state") == "queued":
            st["state"] = "delivered"
    out = []
    user = [i["text"] for i in items if i["by"] == "user"]
    if user:
        out.append({"role": "user", "content": "\n\n".join(user) + "\n" + STEER_TAIL, "metadata": {"helper_steer": True}})
    for i in items:
        if i["by"] == "lookout":
            out.append({"role": "system", "content": f"Lookout (the side reviewer) suggests: {i['text']}"})
        elif i["by"] == "server":
            out.append({"role": "system", "content": f"Note: {i['text']}"})
    return out


# ── stop ──────────────────────────────────────────────────────────────────

def _owner_of(helper_id: str) -> str:
    from core.database import ChatHelper
    db = _db()
    try:
        return str(db.query(ChatHelper.owner).filter(ChatHelper.id == helper_id).scalar() or "")
    finally:
        db.close()


def stop(helper_id: str, *, owner: Any, by: str = "user", reason: str = "") -> Dict[str, Any]:
    row = get(helper_id, owner=owner, steps=False)
    if row is None:
        return {"error": "helper not found", "status": 404}
    if row["status"] in TERMINAL:
        return {"ok": True, "status": row["status"], "already": True}
    why = reason or f"stopped by {'you' if by == 'user' else by}"
    _update(helper_id, stop_requested=True)
    live = _LIVE_BY_ID.get(helper_id)
    if live is None:
        _update(helper_id, status="stopped", stopped=why, finished_at=_utcnow())
        from core import activity_log
        from src.agent import autonomy
        activity_log.record(_owner_of(helper_id), "helper", "stopped", ref=helper_id,
                            session_id=row["session_id"],
                            title=f"{label(row)} in {autonomy.chat_title(row['session_id'])}", detail=why)
        return {"ok": True, "status": "stopped"}
    live.stop_reason = why
    live.stop.set()
    return {"ok": True, "status": "stopping"}


def stop_all(session_id: str, owner: Any, *, by: str = "user", reason: str = "") -> int:
    n = 0
    for h in list_for_chat(session_id, live_only=True, limit=100):
        res = stop(h["id"], owner=None, by=by, reason=reason)
        n += int(bool(res.get("ok")))
    return n


async def wait_for(session_id: str, refs: List[Dict[str, Any]], timeout: float) -> None:
    ids = [h["id"] for h in refs if h["status"] in LIVE]
    end = time.monotonic() + timeout
    while ids and time.monotonic() < end:
        await asyncio.sleep(1.0)
        ids = [i for i in ids if (get(i, steps=False) or {}).get("status") in LIVE]


# ── delegate_task status / wait / stop / result ───────────────────────────

async def control(action: str, args: dict, *, owner: Any, session_id: str, run: Optional[dict] = None) -> dict:
    ref = args.get("helper") if args.get("helper") not in (None, "") else args.get("id")
    hs = _find(session_id, ref)
    if not hs:
        return _error(f"No helper {ref!r} here. {roster_text(session_id)}" if ref not in (None, "")
                      else "This chat has no helpers. Start one with delegate_task action=spawn.")
    if action == "retry":
        if ref in (None, "", "all") or len(hs) != 1:
            return _error("Name the helper to retry: delegate_task action=retry helper=#2.")
        h = get(hs[0]["id"]) or {}
        if h.get("status") not in ("failed", "stopped", "interrupted"):
            return _error(f"Helper #{h.get('number')} is {h.get('status')}; only a failed, stopped or interrupted "
                          "helper is retried.")
        if run is None:
            return _error("delegate_task action=retry works only inside a chat turn.")
        mark_delivered(h["id"])
        return await spawn({"task": h.get("task") or "", "tools": h.get("tools") or [],
                            "model": h.get("model_choice") or "default", "name": h.get("name")},
                           run=run, owner=owner, session_id=session_id, background=True)
    if action == "stop":
        for h in hs:
            stop(h["id"], owner=owner, by="agent", reason="stopped by the main agent")
        await asyncio.sleep(0.5)
        hs = [get(h["id"], steps=False) or h for h in hs]
        return _ok("; ".join(f"#{h['number']} {h['status']}" for h in hs),
                   "its partial result comes to this chat by itself.")
    if action == "wait":
        try:
            wait_s = max(1.0, min(float(args.get("wait_s") or 120), 600.0))
        except (TypeError, ValueError):
            wait_s = 120.0
        await wait_for(session_id, hs, wait_s)
        hs = [get(h["id"], steps=False) or h for h in hs]
    if action in ("wait", "result"):
        done = [h for h in hs if h["status"] in TERMINAL]
        pending = [h for h in hs if h["status"] in LIVE]
        lines = []
        states = []
        for h in done:
            row = get(h["id"]) or {}
            _update(h["id"], delivered=True)
            lines.append(row.get("result") or row.get("summary") or f"#{h['number']}: (no result)")
            states.append(result_outcome(row))
        for h in pending:
            lines.append(f"#{h['number']} \"{h['name']}\" still {h['status']} (step {h['rounds']}/{h['max_rounds']}).")
        if done:
            _adopt_journals([h["id"] for h in done])
        nxt = "use the results; don't repeat their work." if not pending else \
            "carry on; the rest comes to this chat by itself."
        out = _ok("\n\n".join(lines), nxt)
        out["untrusted_content"] = any(bool((get(h["id"], steps=False) or {}).get("outside_content")) for h in done)
        bad = [(st, why) for st, why in states if st != "ok"]
        if bad:
            from src.tools import outcome as _outcome
            whole = len(bad) == len(states) and all(st == "failed" for st, _ in bad)
            _outcome.set_outcome(out, "failed" if whole and not pending else "partial",
                                 f"{len(bad)} of {len(states)} helper(s) not done whole")
        return out
    lines = []
    for h in hs:
        line = f"#{h['number']} \"{h['name']}\" {h['status']}"
        if h["status"] == "running":
            line += f", step {h['rounds']}/{h['max_rounds']}, {h['elapsed_s']}s" + (f", now: {h['current']}" if h["current"] else "")
        elif h["status"] == "queued":
            line += f" ({h['queue_ahead']} ahead)"
        elif h["status"] == "waiting":
            line += ", waiting for the user's approval"
        elif not h["delivered"]:
            line += ", result ready (action=result)"
        lines.append(line)
    return _ok("\n".join(lines), "carry on; results come to this chat by themselves.")


# ── restart ───────────────────────────────────────────────────────────────

def recover() -> int:
    """App start: cut-off helpers -> interrupted."""
    from core.database import ChatHelper
    db = _db()
    try:
        rows = db.query(ChatHelper).filter(ChatHelper.status.in_(LIVE)).all()
        pending = [(r.approval_id, r.owner) for r in rows if r.approval_id]
        for r in rows:
            r.status = "interrupted"
            r.stopped = "interrupted by a restart"
            r.finished_at = _utcnow()
            r.approval_id, r.approval = None, None
            r.result = (f"Helper #{r.number} was interrupted by a restart after {r.rounds or 0} steps. "
                        f"Partial: {(r.summary or '')[:1000] or 'no summary'}")
        db.commit()
        n = len(rows)
    finally:
        db.close()
    for approval_id, owner in pending:
        _discard_approval(approval_id, owner)
    return n
