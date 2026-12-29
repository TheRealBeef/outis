"""Background helpers."""
from __future__ import annotations

import asyncio
import contextlib
import json
import logging
import re
import sys
import threading
import time
import uuid
from contextvars import ContextVar
from dataclasses import dataclass, field
from datetime import datetime, timezone
from typing import Any, Callable, Dict, List, Optional
from core.jsonutil import clean_text, loads_or
from src.settings.read import setting_int

logger = logging.getLogger(__name__)

TERMINAL = ("done", "stopped", "failed", "interrupted")
LIVE = ("queued", "running", "waiting", "paused")
WORKING = ("queued", "running", "waiting")  # a paused helper waits for a decision; nothing waits for it

HELPER_CTX: ContextVar[Optional[dict]] = ContextVar("outis_chat_helper", default=None)
HELPER_OBSERVER: ContextVar[Optional[Callable[[dict], None]]] = ContextVar("outis_helper_observer", default=None)

_REPORT_FORMAT = (
    "Findings: what you found or did, the answer first.\n"
    "Evidence: the ids, paths, names, URLs and numbers it rests on; every change you made.\n"
    "Not done: what is left, failed or needs the user (omit when nothing).\n"
)
HELPER_BRIEF = (
    "You are a helper (a background sub-agent) working for the main assistant of a chat. Do only the "
    "task below with the tools you have (need another one from the TOOL CATALOG: request_tools). The user can "
    "watch but does not answer questions: ask the main assistant with ask_main, and only when a wrong guess "
    "would waste the work. A call that needs approval becomes a card and pauses you until the user answers "
    "(unanswered in time: denied with its reason): then change the approach, and if it really needs the user's "
    "OK, say so in your report. Messages marked as from the user, the main assistant or Lookout may arrive "
    "between your steps: follow them.\n"
    "Work in steps: batch independent lookups in one response, otherwise one tool call, read its result, decide the "
    "next. There is no step limit, but your progress "
    "is reviewed now and then against what really changed. Stop when the task is answered and its check, if "
    "there is one, holds. Your LAST message is your report, as plain text with no tool call, in this format:\n"
    + _REPORT_FORMAT +
    "Never end on a tool call or with only thinking: the main assistant gets only that report."
)
AUTOMATION_HELPER_BRIEF = (
    "You are a helper (a sub-agent) working for an automation's run. Do only the task below with the tools you "
    "have. Nobody answers questions or approval cards here: a call auto-review holds is denied with its reason; "
    "then change the approach and say in your report what needs the user.\n"
    "Work in steps: batch independent lookups in one response, otherwise one tool call, read its result, decide the "
    "next. Stop when the task is answered or your "
    "steps run low. Your LAST message is your report, as plain text with no tool call, in this format:\n"
    + _REPORT_FORMAT +
    "Never end on a tool call or with only thinking: the run gets only that report."
)
ASK_NO_ANSWER = "No answer from the main assistant. Decide yourself and say in your report what you assumed."
TURN_STOPPED = "the main turn was stopped"
CONTINUE_NOTE = ("You were stopped or cut off and now go on from here. Check what a cut-off call really did before "
                 "you repeat it.")
CONTINUE_DONE_NOTE = "You had finished and reported; you are asked to go on. Do what is still open, then report again."
USE_RESULT = "check what matters against its evidence, then use it; don't redo the whole job."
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
    keeper: Any = None
    loop: Any = None
    endpoint: tuple = ("", None)
    base_rounds: int = 0
    hold: Optional[dict] = None
    held: Optional[dict] = None  # goal Pause / host down: holds at every step until the chat goes on
    aside: bool = False  # waits for someone or for a slot: no time of its own
    quiet: bool = False  # its end starts no turn
    closed: bool = False  # ended: takes no message any more
    lock: Any = field(default_factory=threading.Lock)
    resumed: asyncio.Event = field(default_factory=asyncio.Event)
    paused_kind: str = ""
    pauses: int = 0
    plan_info: dict = field(default_factory=dict)  # {"plan", "steps"} it works on; may change while it runs
    reviewed_at: int = 0
    reviewed_n: int = 0
    reviewed_time: Optional[str] = None
    contract: Any = None
    need: int = 0  # cache tokens its next request takes
    queued_at: float = 0.0
    ahead: float = 0.0  # since when it goes before helpers not started yet (it asked, or was at work already)
    no_room: bool = False  # first in the queue, but the prompt cache is full
    dirty: set = field(default_factory=set)
    unsaved: Dict[int, dict] = field(default_factory=dict)  # steps a failed write left over
    taken: List[dict] = field(default_factory=list)  # messages read, their request not saved yet
    compactions: int = 0
    turn: tuple = (None, None)  # (request fields, authority) of the turn that started it
    st: Any = None
    caller: Optional[dict] = None  # rights of the main turn that steered it, not applied yet

    @property
    def private(self) -> bool:
        return self.id in _PRIVATE

    def mark_reviewed(self) -> None:
        self.reviewed_at, self.reviewed_n = self.rounds, self.seq
        self.reviewed_time = _utcnow().isoformat() + "Z"
        self.changes = []


_LIVE_BY_ID: Dict[str, _Live] = {}
_QUEUES: Dict[str, List[str]] = {}
_RUNNING: Dict[str, set] = {}
_SLOT_CHANGED: Optional[asyncio.Condition] = None
_APPROVAL_OF: Dict[str, str] = {}
_SPAWN_LOCK = threading.Lock()
# texts of incognito chats' helpers: memory only, None once the chat is gone
_PRIVATE: Dict[str, Optional[dict]] = {}
_PRIVATE_TEXTS = {"name": "", "task": "", "steps": "[]", **dict.fromkeys(
    ("summary", "result", "calls", "error", "pause", "approval", "persona", "check_text", "part", "steer",
     "asked"))}
# (helper id, what) -> the turn that read it; delivered once that turn's answer is saved
_TAKEN: Dict[tuple, Any] = {}


def _cond() -> asyncio.Condition:
    global _SLOT_CHANGED
    if _SLOT_CHANGED is None:
        _SLOT_CHANGED = asyncio.Condition()
    return _SLOT_CHANGED


# ── incognito: texts stay in memory ───────────────────────────────────────

def is_private(helper_id: Any) -> bool:
    return str(helper_id or "") in _PRIVATE


def _public(helper_id: str, values: dict) -> dict:
    """Row values to store; an incognito helper's texts go to memory and leave neutral ones."""
    if helper_id not in _PRIVATE:
        return values
    kept, out = _PRIVATE[helper_id], dict(values)
    for key in _PRIVATE_TEXTS.keys() & values.keys():
        if kept is not None:
            kept[key] = values[key]
        out[key] = _PRIVATE_TEXTS[key]
        if key in ("pause", "asked") and values[key]:
            out[key] = json.dumps({k: v for k, v in loads_or(values[key], {}).items()
                                   if k in ("kind", "at", "told", "ask_user")})
    return out


class shown:
    """Helper row with an incognito helper's texts from memory."""

    def __init__(self, row):
        self._row, self._kept = row, _PRIVATE.get(row.id) or {}

    def __getattr__(self, key):
        return self._kept[key] if key in self._kept else getattr(self._row, key)


def kept_text(helper_id: str, key: str, stored: Any) -> Any:
    return (_PRIVATE.get(helper_id) or {}).get(key, stored)


def forget_private(session_id: str) -> None:
    """The chat is gone: so are its helpers' texts."""
    for hid, kept in list(_PRIVATE.items()):
        if kept is not None and kept.get("session_id") == session_id:
            _PRIVATE[hid] = None


def older_steps(helper_id: str, before: int) -> List[dict]:
    from src.agent import helper_work
    from src.constants import HELPER_STEPS_PAGE
    if helper_id in _PRIVATE:
        whole = (_PRIVATE[helper_id] or {}).get("transcript") or []
        return [x for x in whole if x["n"] < int(before)][-HELPER_STEPS_PAGE:]
    return helper_work.load_steps(helper_id, before=before)


# ── rows / views ──────────────────────────────────────────────────────────

def _view(row, *, steps: bool = False) -> Dict[str, Any]:
    from src.constants import INHERITED_MODE_LABELS
    row, live = shown(row), _LIVE_BY_ID.get(row.id)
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
        "queue_ahead": queue_ahead, "no_room": bool(live is not None and live.no_room),
        "sync": bool(row.sync), "delivered": bool(row.delivered) or _is_taken(row.id, row.finished_at),
        "stopped": row.stopped or "", "error": row.error or "",
        "summary": (row.summary or "")[:600], "approval": loads_or(row.approval, {}) if row.status == "waiting" else None,
        "stop_requested": bool(row.stop_requested),
        "flag": (live.stall_flag if live is not None else ""),
        "outside_content": bool(row.outside_content),
        "mode": getattr(row, "mode", None) or "",
        "mode_label": INHERITED_MODE_LABELS.get(getattr(row, "mode", None) or "", ""),
        "part": loads_or(row.part, None) or [],
        "persona": row.persona or "", "check": row.check_text or "", "pause": _pause_of(row),
        "asked": bool(row.asked), "pauses": int(live.pauses if live is not None else row.pauses_in_row or 0),
        "plan_steps": loads_or(row.plan_steps, None) or ([row.plan_step] if row.plan_step else []),
        "compactions": int(live.compactions if live is not None else row.compactions or 0),
        "resumable": row.status in (*TERMINAL, "paused") and bool(row.run_state),
    }
    out["label"] = label(out)
    if steps:
        out["steps"] = _steps_page(row.id, live) or st
        out["steps_before"] = int(out["steps"][0].get("n") or 1) if out["steps"] else 1
        out["task"] = row.task or ""
        out["summary"] = row.summary or ""
        out["result"] = row.result or ""
        out["calls"] = loads_or(row.calls, [])
        if live is not None and live.partial and row.status in LIVE:
            out["partial"] = live.partial[-2000:]
    return out


def _steps_page(helper_id: str, live: Optional[_Live] = None) -> List[dict]:
    """The transcript's newest page: saved steps with the live ones over them."""
    from src.agent import helper_work
    from src.constants import HELPER_STEPS_PAGE
    saved = older_steps(helper_id, sys.maxsize) if helper_id in _PRIVATE else helper_work.load_steps(helper_id)
    page = {s["n"]: s for s in saved}
    if live is not None:
        page.update({s["n"]: s for s in list(live.steps)})
    else:
        for s in page.values():
            if s.get("state") in ("running", "needs approval"):
                s["state"] = "cut off"
    return [page[n] for n in sorted(page)][-HELPER_STEPS_PAGE:]


def list_for_chat(session_id: str, *, live_only: bool = False, limit: Optional[int] = 20) -> List[Dict[str, Any]]:
    """The newest ``limit`` helpers, and every older one that still works, waits or has an unread result."""
    from core.database import ChatHelper
    db = _db()
    try:
        q = db.query(ChatHelper).filter(ChatHelper.session_id == session_id).order_by(ChatHelper.number.desc())
        open_ = ChatHelper.status.in_(LIVE)
        if live_only:
            rows = q.filter(open_).all()
        elif limit is None:
            rows = q.all()
        else:
            rows = q.limit(limit).all()
            if len(rows) == limit:
                rows += q.filter(ChatHelper.number < rows[-1].number,
                                 open_ | ChatHelper.delivered.is_(False)).all()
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
        if steps:
            from src.tools.describe import tool_title
            out["tool_titles"] = [tool_title(t) for t in out["tools"]]
        return out
    finally:
        db.close()


def any_working(session_id: Optional[str]) -> bool:
    from core.database import ChatHelper
    if not session_id:
        return False
    db = _db()
    try:
        return db.query(ChatHelper.id).filter(ChatHelper.session_id == str(session_id),
                                              ChatHelper.status.in_(WORKING)).first() is not None
    finally:
        db.close()


def step_helpers(session_id: str, plan_id: Any, *, statuses: tuple = WORKING) -> Dict[int, Dict[str, Any]]:
    """{plan step: its newest helper} for helpers of the plan in ``statuses``."""
    out: Dict[int, Dict[str, Any]] = {}
    for h in list_for_chat(session_id, limit=100):
        if str(h.get("plan_id") or "") == str(plan_id or "-") and h["status"] in statuses:
            out.update({int(n): h for n in h.get("plan_steps") or []})
    return out


WAKE_NOTE = "A helper finished: check its report."
_WAKE_WORDS = {"done": "finished", "failed": "failed", "stopped": "was stopped", "interrupted": "was cut off"}


def wake_text(session_id: str) -> str:
    """Why helpers wake the chat, from their untold rows, and what to do about it; what they say follows."""
    told, ended, step, decide = [], False, False, False
    for h in list_for_chat(session_id, limit=100):
        name = f"helper #{h['number']} \"{h['name'][:40]}\""
        if h["status"] in TERMINAL and not h["delivered"]:
            told.append(f"{name} {_WAKE_WORDS[h['status']]}")
            ended, step = True, step or bool(h.get("plan_steps"))
        elif h["status"] in LIVE and _untold(h.get("pause"), h["id"]):
            told.append(f"{name} " + ("is paused" if h["pause"].get("kind") == "review" else "asks you"))
            decide = True
    if not told:
        return ("Your last turn was cut off by an error or a restart. What the helpers told you is above, with what "
                "you did since; go on from there.")
    text = "; ".join(told)
    text = text[:1].upper() + text[1:] + ". What it says follows."
    if ended:
        text += (" Check what matters in a report against its evidence before you build on it" +
                 (", then tick its plan step with the result (update_steps), or say what is missing (delegate_task "
                  "action=continue)" if step else "") + "; don't redo the whole job.")
    if decide:
        text += " A question or a pause needs your decision now (delegate_task steer, continue or stop)."
    return text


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
    hs = list_for_chat(session_id, limit=50 if ref in (None, "") else None)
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
    values = _public(helper_id, clean_text(values))
    db = _db()
    try:
        row = db.query(ChatHelper).filter(ChatHelper.id == helper_id).first()
        if row is not None:
            for k, v in values.items():
                setattr(row, k, v)
            db.commit()
    finally:
        db.close()


async def _set(helper_id: str, **values) -> None:
    """A status the rest relies on. Stop breaks the wait for a busy database: the end that follows writes them all."""
    from src.agent import helper_work
    live = _LIVE_BY_ID.get(helper_id)
    keeper = live.keeper if live is not None else None
    try:
        await helper_work.stored(lambda: _update(helper_id, **values),
                                 what=f"helper {helper_id}: {values.get('status') or 'row'}",
                                 stop=live.stop if live is not None and values.get("status") not in TERMINAL else None)
    except helper_work.NotStored as exc:
        if keeper is not None:
            keeper.refused = str(exc)
        raise


def _write_soon(helper_id: str, **values) -> None:
    """Row values in their turn, without waiting: the helper's next write comes after them."""
    from src.agent import helper_work

    def write():
        try:
            _update(helper_id, **values)
        except Exception:
            logger.warning("helper %s: %s not saved yet", helper_id, ", ".join(values), exc_info=True)
    helper_work.submit(write)


def mark_delivered(helper_id: str) -> None:
    _update(helper_id, delivered=True)


def undelivered(session_id: str) -> bool:
    from core.database import ChatHelper
    with contextlib.closing(_db()) as db:
        rows = db.query(ChatHelper.id, ChatHelper.finished_at).filter(
            ChatHelper.session_id == session_id, ChatHelper.status.in_(TERMINAL),
            ChatHelper.delivered.is_(False)).all()
    return any(not _is_taken(hid, at) for hid, at in rows) or needs_main(session_id)


def reports_wait(session_id: str, owner: Any) -> bool:
    """Reports that change nothing yet wait for the helpers still at work, so one turn reads them together: only in a
    plan or goal chat with no step free, every untold end a clean one, nobody asking, HELPER_BUNDLE_SECONDS at most."""
    from src.agent import autonomy, goals
    from src.constants import HELPER_BUNDLE_SECONDS
    rows = list_for_chat(session_id, limit=100)
    ended = [h for h in rows if h["status"] in TERMINAL and not h["delivered"]]
    if not ended or not any(h["status"] in ("queued", "running") for h in rows) or needs_main(session_id):
        return False
    if any(h["status"] != "done" or h.get("stopped") or h.get("error") for h in ended):
        return False
    oldest = min((_ended(h) for h in ended), default="")
    try:
        if not oldest or (_utcnow() - datetime.fromisoformat(oldest)).total_seconds() >= HELPER_BUNDLE_SECONDS:
            return False
    except ValueError:
        return False
    plan = autonomy._active_plan(session_id, owner)
    told = {int(n) for h in ended if plan and str(h.get("plan_id") or "") == str(plan.get("id"))
            for n in h.get("plan_steps") or []}
    if autonomy._open_steps(plan):
        return all(n in told for n, _ in autonomy._free_steps(session_id, plan))
    return goals.active(session_id) is not None


def needs_main(session_id: str) -> bool:
    """A paused helper or a question waits for the main agent, untold."""
    from core.database import ChatHelper
    with contextlib.closing(_db()) as db:
        rows = db.query(ChatHelper.id, ChatHelper.pause).filter(
            ChatHelper.session_id == session_id, ChatHelper.status.in_(LIVE), ChatHelper.pause.isnot(None)).all()
    return any(_untold(pause, hid) for hid, pause in rows)


def _untold(pause: Any, helper_id: str) -> bool:
    """The main agent has not heard of this pause / question yet."""
    data = pause if isinstance(pause, dict) else loads_or(pause, None)
    return (bool(data) and data.get("kind") in ("review", "ask", "question") and not data.get("told")
            and not _is_taken(helper_id, data.get("at")))


# ── what a turn took: reserved while it runs, delivered with its saved answer ─

def _mark(what: Any) -> str:
    """One end or one pause of a helper, by its time."""
    return what.isoformat() if isinstance(what, datetime) else str(what or "")


def _ended(row: dict) -> str:
    return str(row.get("finished_at") or "").rstrip("Z")


def _is_taken(helper_id: str, what: Any) -> bool:
    return (helper_id, _mark(what)) in _TAKEN


def _take(helper_id: str, what: Any) -> None:
    """This turn read it. Without a chat turn around (an automation) there is no answer to wait for."""
    from src.agent import autonomy
    turn, key = autonomy.TURN.get(), (helper_id, _mark(what))
    if turn is None:
        settle_now([list(key)])
    else:
        _TAKEN[key] = turn


def taken_here() -> List[list]:
    from src.agent import autonomy
    turn = autonomy.TURN.get()
    return [list(k) for k, by in list(_TAKEN.items()) if by is turn] if turn is not None else []


def release_taken(turn: Any) -> int:
    """The turn is over; what no saved answer carries is unread again. Returns how many."""
    from core.database import ChatHelper
    mine = [k for k, by in list(_TAKEN.items()) if by is turn]
    for key in mine:
        _TAKEN.pop(key, None)
    if not mine:
        return 0
    with contextlib.closing(_db()) as db:
        rows = {r.id: r for r in db.query(ChatHelper).filter(ChatHelper.id.in_([k[0] for k in mine]))}
        n = 0
        for hid, what in mine:
            row = rows.get(hid)
            if row is None:
                continue
            ended = row.status in TERMINAL and not row.delivered and _mark(row.finished_at) == what
            n += int(ended or (_untold(row.pause, hid) and _mark(loads_or(row.pause, {}).get("at")) == what))
        return n


def settle_taken(db, session_id: str, message: Any) -> None:
    """``message.saving``: same commit as the answer."""
    taken = (getattr(message, "metadata", None) or {}).get("helpers_taken")
    if taken:
        _settle(db, taken, session_id)


def settle_now(taken: List[list]) -> None:
    with contextlib.closing(_db()) as db:
        _settle(db, taken)
        db.commit()


def _settle(db, taken: List[list], session_id: Optional[str] = None) -> None:
    from core.database import ChatHelper
    for hid, what in taken:
        q = db.query(ChatHelper).filter(ChatHelper.id == hid)
        row = (q.filter(ChatHelper.session_id == session_id) if session_id else q).first()
        if row is None:
            continue
        if row.status in TERMINAL and _mark(row.finished_at) == what:
            row.delivered = True
            _LIVE_BY_ID.pop(hid, None)
            continue
        pause = loads_or(shown(row).pause, None) or {}
        if pause and _mark(pause.get("at")) == what:
            # a question that does not hold the helper is done once told
            row.pause = _public(hid, {"pause": None if pause.get("kind") == "question"
                                      else json.dumps({**pause, "told": True})})["pause"]


def _taken_in(meta_data: Any) -> List[list]:
    try:
        return [list(x) for x in (loads_or(meta_data, None) or {}).get("helpers_taken") or [] if len(x) == 2]
    except (TypeError, ValueError):
        return []


def give_back(db, session_id: str, rows: List[Any]) -> None:
    """``messages.removing``: what the removed answers (``rows``: id, meta_data) had read is unread again, in the
    same commit, unless an answer that stays has read it too."""
    from core.database import ChatHelper, ChatMessage
    taken, gone = [x for r in rows for x in _taken_in(r.meta_data)], [r.id for r in rows]
    for hid, what in taken:
        row = db.query(ChatHelper).filter(ChatHelper.id == hid, ChatHelper.session_id == session_id).first()
        if row is None:
            continue
        with db.no_autoflush:
            others = db.query(ChatMessage.id, ChatMessage.meta_data).filter(
                ChatMessage.session_id == session_id, ChatMessage.meta_data.contains(f'"{hid}"', autoescape=True)).all()
        if any(r.id not in gone and [hid, what] in _taken_in(r.meta_data) for r in others):
            continue
        pause = loads_or(shown(row).pause, None) or {}
        if row.status in TERMINAL and _mark(row.finished_at) == what:
            row.delivered = False
        elif pause.get("told") and _mark(pause.get("at")) == what:
            row.pause = _public(hid, {"pause": json.dumps({**pause, "told": False})})["pause"]


def taken_again(db, session_id: str, rows: List[Any]) -> None:
    """``messages.restoring``: Undo of :func:`give_back`."""
    _settle(db, [x for r in rows for x in _taken_in(r.meta_data)], session_id)


def _pause_of(row) -> Optional[dict]:
    pause = loads_or(row.pause, None)
    if pause and _is_taken(row.id, pause.get("at")):
        pause["told"] = True
    return pause


def _told(row: dict) -> None:
    if row.get("pause") and not row["pause"].get("told"):
        _take(row["id"], row["pause"].get("at"))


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
    _call_in(live.loop, live.answered.set)
    from src.agent import autonomy, wakeups
    autonomy.log(live.session_id, live.owner, "approval_answered", ref=helper_id, by="server", detail="timeout")
    wakeups.trigger(live.session_id, "approval")
    return True


# ── spawn ─────────────────────────────────────────────────────────────────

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
        return int(total), min(cap, max(1, int(total)))
    if policy == "idle":
        return int(total), 1
    return int(total), max(1, min(cap, int(total) - int(leave)))


async def _cache_room(live: "_Live", url: str, model: Optional[str], running: set) -> bool:
    """One more helper's prompt cache fits next to the caches in use (unknown pool: yes). The first one goes too when
    it could never fit, when its chat stands still for it, and after the host's longest wait."""
    if not running and live.sync:
        return True
    from src.constants import HELPER_CACHE_ROOM_TOKENS
    from src.models import kv_admission
    from src.models.conversation import key_for
    others = [o for o in (_LIVE_BY_ID.get(i) for i in running) if o is not None]
    counted = {**{key_for(o.session_id, o.id): o.need for o in others}, live.session_id: HELPER_CACHE_ROOM_TOKENS}
    room = await kv_admission.free_tokens(url, model or "", counted if running else {})
    if room is None or room >= live.need:
        return True
    if running:
        return False
    return (live.need > (await kv_admission.usable_tokens(url, model or "") or 0)
            or time.monotonic() - live.queued_at >= await asyncio.to_thread(kv_admission.longest_wait, url))


async def _note_need(live: "_Live", messages: Optional[list], task: str = "") -> None:
    """What the model server must have free for its next request, as admission counts it."""
    from src.constants import HELPER_MAX_TOKENS, HELPER_PROMPT_TOKENS
    from src.models import kv_admission, time_ledger
    try:
        tools = [json.loads(x) for x in live.contract.schema_json]
        with time_ledger.purpose("helper"):
            live.need = await asyncio.to_thread(
                kv_admission.need_tokens, live.endpoint[0], live.endpoint[1] or "",
                messages or [{"role": "user", "content": task}], tools,
                max_tokens=HELPER_MAX_TOKENS, unseen=0 if messages else HELPER_PROMPT_TOKENS)
    except Exception:
        logger.warning("helper %s: cache need not known", live.id, exc_info=True)


def _plan_step_task(owner: Any, session_id: str, step_no: Any) -> tuple[Optional[dict], str, str]:
    """(plan, step text, error) for 1-based ``plan_step`` of approved plan."""
    try:
        n = int(str(step_no).strip().lstrip("#"))
    except (TypeError, ValueError):
        return None, "", "plan_step must be a step number (1, 2, ...)."
    try:
        from src.plans import store as plans_store
        plan = plans_store.active_plan(owner, session_id)
        waits = plan is None and any(p["kind"] == "plan" and p["status"] == "proposed"
                                     for p in plans_store.for_chat(owner, session_id))
    except Exception:
        plan, waits = None, False
    if waits:
        return None, "", ("The plan waits for the user's approval; its steps run after it. End the turn (a helper that "
                          "only reads needs a task, no plan_step).")
    if not plan or plan.get("status") != "approved":
        return None, "", "This chat has no approved plan; give the helper a task instead."
    steps = plan.get("steps") or []
    if not 1 <= n <= len(steps):
        return None, "", f"The plan has steps 1-{len(steps)}."
    return plan, str(steps[n - 1].get("text") or ""), ""


def _plan_steps_task(owner: Any, session_id: str, wanted: Any) -> tuple[Optional[dict], List[int], List[str], str]:
    """(plan, step numbers, their texts, error) for a ``plan_step`` argument: a number, a list or "1, 2"."""
    if not isinstance(wanted, list):
        wanted = [w for w in re.split(r"[,\s\[\]]+", str(wanted)) if w]
    plan, steps, texts = None, [], []
    for no in wanted:
        plan, text, err = _plan_step_task(owner, session_id, no)
        if err:
            return None, [], [], err
        n = int(str(no).strip().lstrip("#"))
        if n not in steps:
            steps.append(n)
            texts.append(f"Plan step {n}: {text}")
    return plan, steps, texts, "" if steps else "plan_step must be a step number (1, 2, ...)."


def _link_steps(h: dict, plan: Optional[dict], steps: List[int], owner: Any) -> None:
    """The helper works on these steps of the plan from now on; open steps it leaves are free again."""
    from src.plans import store as plans_store
    _update(h["id"], plan_id=(plan or {}).get("id"), plan_step=steps[0] if steps else None,
            plan_steps=json.dumps(steps) if len(steps) > 1 else None)
    live = _LIVE_BY_ID.get(h["id"])
    if live is not None:
        live.plan_info.clear()
        live.plan_info.update({"plan": plan, "steps": steps} if plan else {})
    if h["status"] not in LIVE:
        return
    for n in h.get("plan_steps") or []:
        if str(h.get("plan_id")) != str((plan or {}).get("id")) or n not in steps:
            plans_store.free_step(owner, h["plan_id"], n, h["id"])
    for n in steps:
        _note_plan_step(owner, plan, n, h["id"], h["status"])


def _open_steps_of(owner: Any, session_id: str, h: dict) -> Optional[tuple]:
    """(plan, its steps) a helper worked on that are still open in the chat's approved plan; None = none."""
    from src.plans import store as plans_store
    plan = plans_store.active_plan(owner, session_id) if h.get("plan_id") else None
    if plan is None or str(plan.get("id")) != str(h["plan_id"]):
        return None
    rows = plan.get("steps") or []
    steps = [int(n) for n in h.get("plan_steps") or [] if 1 <= int(n) <= len(rows) and not rows[int(n) - 1].get("done")]
    return (plan, steps) if steps else None


async def spawn(args: dict, *, run: dict, owner: Any, session_id: str, background: bool = True,
                progress_cb=None, automation: bool = False, steps: Optional[tuple] = None) -> dict:
    """``delegate_task action=spawn``; automation runs always wait. ``steps`` = (plan, step numbers) a retried task
    already names."""
    from src.agent import autonomy, helper_work
    from src.constants import (AUTOMATION_HELPER_MAX_ROUNDS, HELPER_CHECK_MAX_CHARS, HELPER_MODE_READ_ONLY,
                               HELPER_NAME_MAX_CHARS, HELPER_ONLY_TOOLS, INHERITED_MODE_ASK, INHERITED_MODE_PLAN)
    from src.plans import start_gate
    from src.tools.impl import delegate
    from src.tools.runtime.authority import active_request_authority
    gated = bool(await asyncio.to_thread(start_gate.closed, session_id))
    if gated:
        run = start_gate.read_only_run(run)
    part, brief_text, err = (None, "", "") if gated else await asyncio.to_thread(_plan_part, session_id, args.get("part"))
    if err:
        return _error(err)
    task = delegate.task_text(args)
    plan, plan_steps = steps or (None, [])
    if args.get("plan_step") not in (None, "", []) and not automation:
        plan, plan_steps, texts, err = _plan_steps_task(owner, session_id, args["plan_step"])
        if err:
            return _error(err)
        goal = str((plan or {}).get("goal") or (plan or {}).get("title") or "")
        task = ("\n".join(texts) + f"\nPlan goal: {goal}\n\n{task}").strip()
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
    persona, err = _helper_persona(args.get("persona"), owner)
    if err:
        return _error(err)
    check = str(args.get("check") or "").strip()[:HELPER_CHECK_MAX_CHARS]
    tools, refused, err = delegate.resolve_tools(args, run)
    if err:
        return _error(err)
    if plan is not None and not args.get("tools"):
        step_tools = [t for n in plan_steps for t in (plan.get("steps") or [])[n - 1].get("tools") or []]
        narrowed = [t for t in tools if t in set(step_tools)]
        tools = narrowed or tools
    if not args.get("tools") and "find_wiki" not in tools:
        from src.projects import guided
        if guided.live(session_id) is not None and "find_wiki" in delegate.parent_executable_tools(run):
            tools = [*tools, "find_wiki"]
    contract, kept, dropped = delegate.child_contract(
        tools, requestable=None if automation else delegate.parent_executable_tools(run),
        own=() if automation else tuple(HELPER_ONLY_TOOLS))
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
    max_rounds = AUTOMATION_HELPER_MAX_ROUNDS if automation else 0
    name = _short(args.get("name"), HELPER_NAME_MAX_CHARS) if str(args.get("name") or "").strip() else ""
    name = name or helper_name(delegate.task_text(args) or task) or helper_name(task) or "Helper"
    hid = uuid.uuid4().hex[:12]
    mode = HELPER_MODE_READ_ONLY if gated else delegate.parent_mode(run)
    run_state = None if automation else helper_work.run_state(
        run, contract=contract, endpoint=(url, model), session_id=session_id)
    private = helper_work.incognito(run)
    if private:
        _PRIVATE[hid] = {"session_id": session_id}
    texts = _public(hid, {"name": name, "task": task, "steps": "[]", "persona": persona.get("name"),
                          "check_text": check or None, "part": json.dumps(part) if part is not None else None})
    from core.database import ChatHelper
    with _SPAWN_LOCK:
        number = autonomy.next_helper_number(session_id, owner)
        db = _db()
        try:
            db.add(ChatHelper(id=hid, session_id=session_id, owner=_owner(owner) or None, number=number,
                              **texts, tools=json.dumps(kept), model_choice=model_choice,
                              model=model, host=_host_key(url), plan_id=(plan or {}).get("id"),
                              plan_step=plan_steps[0] if plan_steps else None,
                              plan_steps=json.dumps(plan_steps) if len(plan_steps) > 1 else None,
                              status="queued", sync=bool(sync), max_rounds=max_rounds,
                              run_state=json.dumps(run_state, default=str) if run_state and not private else None,
                              mode=mode or None))
            db.commit()
        finally:
            db.close()
    for n in plan_steps:
        _note_plan_step(owner, plan, n, hid, "queued")
    autonomy.log(session_id, owner, "helper_started", ref=hid, by="automation" if automation else "agent",
                 detail=f"#{number} {name} ({model_choice}, {len(kept)} tools)")
    live_rec = _Live(id=hid, session_id=session_id, owner=_owner(owner), number=number, host=_host_key(url),
                     sync=sync, handoff=handoff, automation=automation, name="" if private else name,
                     loop=asyncio.get_running_loop(),
                     turn=(autonomy.TURN_REQUEST.get(), active_request_authority()))
    if not automation:
        live_rec.keeper = _keeper(live_rec, run_state)
        if not private:
            autonomy.keep_turn(session_id, owner, *live_rec.turn)
    _LIVE_BY_ID[hid] = live_rec
    plan_info = live_rec.plan_info = {"plan": plan, "steps": plan_steps} if plan is not None else {}
    full = task + ("\n\n" + READER_TEXT if gated else "\n\n" + brief_text if brief_text else "")
    coro = _run(live_rec, task=_task_text(full, check), run=run, owner=owner, contract=contract,
                endpoint=(url, model, headers), style=_style_text(persona), max_rounds=max_rounds or None, plan_info=plan_info)
    note = (f" Not available to it: {', '.join(list(refused) + list(dropped))}." if (refused or dropped) else "")
    helper_ref = {"id": hid, "number": number}
    if not sync:
        live_rec.task = asyncio.get_running_loop().create_task(coro)
        queued = len(_QUEUES.get(live_rec.host, []))
        where = f"queued: {queued} ahead" if queued else "starting"
        limits = ("; Plan mode limits, as this turn" if mode == INHERITED_MODE_PLAN else
                  "; it only reads, as this chat is set to Ask" if mode == INHERITED_MODE_ASK else
                  "; read-only, also after the user's Start: start a new helper for changes" if gated else "")
        limits += (". part is not used before Start: it may read everything" if gated and args.get("part") else
                   await asyncio.to_thread(_rows_text, session_id, part))
        return _ok(f"Started helper #{number} \"{name}\" (tools: {', '.join(kept[:8])}"
                   f"{'…' if len(kept) > 8 else ''}; {where}{limits}). Its result comes to "
                   f"this chat by itself.{note}", "carry on with other steps; don't repeat its work.",
                   helper={**helper_ref, "status": "queued"})
    live_rec.task = asyncio.get_running_loop().create_task(coro)
    from src.models.kv_admission import waits_for_agents
    detach = asyncio.ensure_future(live_rec.detached.wait())
    try:
        with waits_for_agents(session_id):
            await asyncio.wait({live_rec.task, detach}, return_when=asyncio.FIRST_COMPLETED)
    except asyncio.CancelledError:
        live_rec.stop_reason = TURN_STOPPED
        live_rec.stop.set()
        raise
    finally:
        if not detach.done():
            detach.cancel()
    if not live_rec.task.done():
        row = get(hid, steps=False) or {}
        if row.get("status") == "paused":
            text = _pause_text(row)
            _told(row)
            return _ok(text, "decide; other work goes on meanwhile.", helper={**helper_ref, "status": "paused"},
                       untrusted_content=_armed(hid, row))
        return _ok(f"Helper #{number} \"{name}\" waits for the user's approval ({live_rec.held_tool or 'a call'}); "
                   "it goes on in the background and its result comes to this chat by itself.",
                   "carry on with other steps or end this turn; don't repeat its work.",
                   helper={**helper_ref, "status": "waiting"})
    row = get(hid) or {}
    _take(hid, _ended(row))
    _adopt_journals([hid])
    out = {"output": (row.get("result") or "(no result)") + note,
           "exit_code": 1 if row.get("status") == "failed" else 0,
           "untrusted_content": bool(row.get("outside_content")),
           "helper": {**helper_ref, "status": row.get("status")},
           "next_hint": USE_RESULT}
    state, reason = result_outcome(row)
    if state != "ok":
        from src.tools import outcome as _outcome
        _outcome.set_outcome(out, state, reason)
    return out


READER_TEXT = "You are a read-only helper: read and search only; every change is refused. Say in your report what should change."


PART_LISTED = 40


def _part_error(prop: dict, why: str) -> tuple:
    from src.plans import brief
    names = brief.folders(prop)
    more = f" (+{len(names) - PART_LISTED} more: manage_review table)" if len(names) > PART_LISTED else ""
    return None, "", (f"{why} part = the folders or pages whose rows this helper works on, and the only ones it may "
                      f"change. The table's rows are under: {', '.join(names[:PART_LISTED])}{more}.")


def _plan_part(session_id: str, wanted: Any) -> tuple:
    """(part, brief text, error) for a helper of a started plan with a brief; part None = no table to keep to."""
    from src.plans import brief
    cur = brief.current(session_id)
    if cur is None or cur["status"] == "done":
        return None, "", ("This chat's plan has no table; leave part out." if wanted else "")
    b = cur["brief"]
    scope = brief.scope_list(wanted)
    if brief.table(b) is None:
        from src.projects import guided
        bound = isinstance(b.get("slice"), dict) and (scope or guided.of_wiki_slice(session_id))
        return (scope if bound else None), brief.helper_text(cur, b, []), ""
    prop = brief.table(b)
    if not scope:
        return _part_error(prop, "This plan has a table: say which part of it the helper takes.")
    if isinstance(b.get("proposal"), dict) and not brief.row_count(prop, scope):
        return _part_error(prop, f"No row of the plan's table is under {', '.join(scope)}.")
    return scope, brief.helper_text(cur, b, scope), ""


def _rows_text(session_id: str, part: Optional[list]) -> str:
    """'; its rows: 12 of 40' for the start answer; '' without a table."""
    from src.plans import brief
    prop = brief.table((brief.current(session_id) or {}).get("brief")) if part else None
    return f"; its part: {brief.row_count(prop, part)} of the table's {brief.row_count(prop, [])} rows" if prop else ""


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


def _helper_persona(wanted: Any, owner: Any) -> tuple:
    """({"name", "prompt"} or {}, error) of the persona named for a helper."""
    if not str(wanted or "").strip():
        return {}, ""
    from src.agent.personas import registry as personas
    from src.data.owner_data import _preset_manager
    manager = _preset_manager()
    hidden = set(personas.hidden_ids(manager, owner))
    choices = [p for p in personas.list_personas(manager) if personas.PREFIX + str(p.get("id")) not in hidden]
    key = str(wanted).strip().lower()
    for p in choices:
        if key in (p["id"].lower(), p["name"].lower(), (personas.PREFIX + p["id"]).lower()):
            # style only: no mode line (a helper has tools), no greeting, no hand-over
            return {"name": p["name"], "prompt": personas.persona_prompt({**p, "mode": "agent", "greeting": ""})}, ""
    return {}, f"No persona {wanted!r}. Personas: " + ", ".join(p["id"] for p in choices)


def _style_text(persona: dict) -> str:
    if not persona.get("prompt"):
        return ""
    return (f"\n\nWork in the style of this persona, {persona['name']} (style only; your tools and the rules above "
            f"stay as they are):\n{persona['prompt']}")


def _task_text(task: str, check: str) -> str:
    return task + (f"\n\nDone when (your report is judged by this):\n{check}" if check else "")


def _pause_text(row: dict) -> str:
    """What the main agent reads about a paused helper or its question."""
    pause = row.get("pause") or {}
    who, ref = f"Helper #{row['number']} \"{row['name']}\"", f"helper=#{row['number']}"
    if pause.get("kind") in ("ask", "question"):
        how = "waits for your answer" if pause["kind"] == "ask" else "goes on meanwhile"
        return (f"{who} asks you ({how}):\n{pause.get('reason')}\n"
                f"Answer with delegate_task action=steer {ref} message=\"...\".")
    if pause.get("kind") == "review":
        from src.constants import HELPER_PAUSES_ASK_USER, HELPER_PAUSES_USER_ONLY
        n = row["pauses"]
        text = (f"{who} is paused after {row['rounds']} steps: the progress review saw no real progress"
                + (f", {n} times in a row now" if n >= HELPER_PAUSES_ASK_USER else "")
                + f". Reason: {pause.get('reason')}\nIt keeps its context. ")
        leave = f"stop it and use what is there (action=stop {ref}), or do it differently."
        if n >= HELPER_PAUSES_USER_ONLY:
            return text + f"Only the user can continue it now; they were asked. Don't wait for it: {leave}"
        again = f"(delegate_task action=continue {ref} message=\"...\")"
        if n >= HELPER_PAUSES_ASK_USER:
            return text + ("The user was told too. Decide: go on only with a changed instruction, what to do "
                           f"differently {again}, {leave}")
        return text + f"Decide: go on with a better instruction {again}, {leave}"
    return f"{who} is paused: {pause.get('reason') or 'it goes on by itself.'}"


def _adopt_journals(helper_ids: List[str]) -> None:
    """Child journals join running parent journal once (delivery)."""
    try:
        from src.tools.runtime.journal import adopt_child_actions, current_journal
        parent = current_journal()
        for hid in helper_ids:
            live = _LIVE_BY_ID.get(hid)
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
    first = sum(1 for i in q if getattr(_LIVE_BY_ID.get(i), "ahead", 0)) if live.ahead else len(q)
    q.insert(first, live.id)
    live.queued_at = time.monotonic()
    try:
        while True:
            total, cap = await _capacity(url, model)
            running = _RUNNING.setdefault(live.host, set())
            if live.stop.is_set():
                return False
            if q and q[0] == live.id and len(running) < cap and not _answer_first(live, total, running):
                live.no_room = not await _cache_room(live, url, model, running)
                if not live.no_room and len(running) < cap:
                    running.add(live.id)
                    live.ahead = 0.0
                    return True
            async with cond:
                try:
                    await asyncio.wait_for(cond.wait(), timeout=1 if live.no_room else 5)
                except asyncio.TimeoutError:
                    pass
    finally:
        live.no_room = False
        if live.id in q:
            q.remove(live.id)


def _answer_first(live: _Live, total: Optional[int], running: set) -> bool:
    """The host's last free slot is for the main agent's answer to a helper's question, not for one not started yet."""
    from src.constants import HELPER_ASK_FIRST_SECONDS
    if live.ahead or live.sync or total is None or len(running) + 1 < total:
        return False
    return any(o.paused_kind == "ask" and o.host == live.host and time.monotonic() - o.ahead < HELPER_ASK_FIRST_SECONDS
               for o in list(_LIVE_BY_ID.values()))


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
    """New transcript step with id ``n``. Memory keeps the last page, and what is not saved."""
    from src.constants import HELPER_STEPS_PAGE
    live.seq += 1
    st = {"n": live.seq, "at": _utcnow().isoformat() + "Z", "kind": kind, **fields}
    with live.lock:
        live.steps.append(st)
        live.dirty.add(live.seq)
        old = live.steps[:-HELPER_STEPS_PAGE]
        if old and not live.private and not any(x["n"] in live.dirty for x in old):
            del live.steps[:len(old)]
    return st


def _changed(live: _Live, n: int) -> None:
    """Step ``n`` is to be saved; called after the change, ``_progress`` takes the set in the writer's thread."""
    with live.lock:
        live.dirty.add(n)


def _progress(live: _Live, db) -> tuple:
    """New and changed steps into ``db``; (the card's row values, undo when the commit fails)."""
    from src.agent import helper_work
    from src.constants import HELPER_STEPS_PAGE, HELPER_STEPS_TAIL
    live.last_write = time.monotonic()
    values = {"rounds": live.rounds, "compactions": live.compactions}
    with live.lock:
        todo, live.dirty, now = live.dirty, set(), list(live.steps)
    if live.private:
        if _PRIVATE[live.id] is not None:
            _PRIVATE[live.id]["transcript"] = live.steps
        return _public(live.id, {**values, "steps": json.dumps(now[-HELPER_STEPS_PAGE:])}), lambda: None
    steps = {**live.unsaved, **{x["n"]: dict(x) for x in now if x["n"] in todo}}
    live.unsaved = {}
    with live.lock:
        live.dirty |= todo - steps.keys()  # added this moment

    def undo():
        live.unsaved = {**steps, **live.unsaved}
    try:
        helper_work.save_steps(db, live.id, [steps[n] for n in sorted(steps)])
    except Exception:
        undo()
        raise
    values["steps"] = json.dumps([{**x, "output": _short(x.get("output"), 300)} if x.get("output") else x
                                  for x in now[-HELPER_STEPS_TAIL:]])
    return values, undo


def _save_progress(live: _Live) -> None:
    """The transcript and the card, one commit, in the background."""
    from core.database import ChatHelper
    from src.agent import helper_work

    def write():
        undo = None
        with contextlib.closing(_db()) as db:
            try:
                values, undo = _progress(live, db)
                db.query(ChatHelper).filter(ChatHelper.id == live.id).update(values, synchronize_session=False)
                db.commit()
            except Exception:
                if undo is not None:
                    undo()
                logger.warning("helper %s: steps not saved", live.id, exc_info=True)
    helper_work.submit(write)


def _arm(live: _Live) -> None:
    """Outside content reached the helper: written before anything it does next, so a restart keeps it."""
    if not live.armed:
        live.armed = True
        _write_soon(live.id, outside_content=True)


def _on_event_factory(live: _Live):
    """sub-chat transcript drawn with chat renderer."""
    from src.constants import HELPER_PROGRESS_WRITE_SECONDS, HELPER_STEP_TEXT_CHARS

    def _text_step(rnd) -> dict:
        last = live.steps[-1] if live.steps else None
        if last is not None and last.get("kind") == "text" and not last.get("report"):
            return last
        return _step(live, "text", text="", thinking="", round=rnd)

    def on_event(kind: str, data: dict) -> None:
        live.last_event = time.monotonic()
        if isinstance(data.get("round"), int):
            live.rounds = max(live.rounds, live.base_rounds + int(data["round"]))
        rnd = live.rounds
        if kind == "tool_start":
            last = live.steps[-1] if live.steps else {}
            if last.get("kind") == "tool" and last.get("state") == "needs approval":
                last["state"] = "running"
                _changed(live, last["n"])
                return
            asked = _asked(data.get("tool"), data.get("command"))
            _step(live, "tool", tool=str(data.get("tool") or ""), round=rnd,
                  command=str(data.get("command") or "")[:HELPER_STEP_TEXT_CHARS],
                  text=asked or f"{data.get('tool')}: {_short(data.get('command'), 140)}", state="running",
                  describe=_describe_call(data.get("tool"), data.get("command")))
        elif kind == "tool_output":
            # first-hand untrusted read makes report outside.
            if data.get("firsthand"):
                _arm(live)
            _note_change(live, data)
            state = ("needs approval" if (data.get("ask_user") or data.get("approval_required")) else
                     "failed" if (data.get("error") or data.get("exit_code") not in (0, None)) else "done")
            out = str(data.get("output") or data.get("error") or "")
            for st in reversed(live.steps):
                if st.get("kind") == "tool" and st.get("tool") == str(data.get("tool") or "") \
                        and st.get("state") in ("running", "needs approval"):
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
            _changed(live, st["n"])
        elif kind == "delta":
            delta = str(data.get("delta") or "")
            live.partial = (live.partial + delta)[-4000:]
            st = _text_step(rnd)
            st["text"] = (st["text"] + delta)[-HELPER_STEP_TEXT_CHARS:]
            _changed(live, st["n"])
        elif kind == "thinking":
            st = _text_step(rnd)
            st["thinking"] = (st.get("thinking", "") + str(data.get("delta") or ""))[-HELPER_STEP_TEXT_CHARS:]
            _changed(live, st["n"])
        elif kind == "report":
            _step(live, "text", text=str(data.get("text") or "")[:HELPER_STEP_TEXT_CHARS], thinking="",
                  report=str(data.get("source") or ""), round=rnd)
        elif kind == "steer_taken":
            pass
        elif kind == "compacted":
            live.compactions += 1
            _step(live, "compacted", text="Earlier steps summarised to save space", round=rnd)
        else:
            return
        now = time.monotonic()
        # a call's own save takes its step along
        alone = live.keeper is None or not live.keeper.persist
        if now - live.last_write >= HELPER_PROGRESS_WRITE_SECONDS or (
                alone and kind in ("tool_start", "tool_output", "report")):
            live.last_write = now
            _save_progress(live)
    return on_event


async def _stall_watch(live: _Live) -> None:
    """Stall guess, never stop: note + flag; Lookout or user decides."""
    from src.agent import autonomy
    from src.constants import HELPER_STALL_SECONDS
    flagged_at = 0.0
    while not live.stop.is_set():
        await asyncio.sleep(15)
        if live.aside:
            live.last_event = time.monotonic()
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
               max_rounds: Optional[int], plan_info: dict, authority=None, style: str = "",
               resume_messages: Optional[list] = None) -> None:
    """One helper from its queue place to its result. A chat's helper keeps its place in ``live.keeper`` and
    pauses in place; an automation's helper has today's hard limits and never waits."""
    from src.constants import (AUTOMATION_HELPER_MAX_TOOL_CALLS, AUTOMATION_HELPER_TIMEOUT_MINUTES,
                               HELPER_MAX_TOKENS, HELPER_RETRY_SECONDS)
    from src.agent import turn_status
    from src.models.sharing import model_consumer
    from src.models import kv_admission
    from src.models.conversation import key_for
    from src.tools.impl import delegate
    url, model = endpoint[0], endpoint[1]
    live.endpoint, live.contract = (url, model), contract
    token = HELPER_CTX.set({"id": live.id, "session_id": live.session_id, "number": live.number,
                            "owner": live.owner})
    turn_status.bind(None)
    all_calls: list = []
    summary, error, stopped, status = "", "", "", "done"
    watcher = None
    going_down = False
    tries = 0  # model calls that failed since the last round that ended with its results
    try:
        await _note_need(live, resume_messages, task)
        if not live.handoff:
            if not await _wait_slot(live, url, model):
                status, stopped = "stopped", live.stop_reason or "stopped before it started"
                return
        live.last_event = time.monotonic()
        await _set(live.id, status="running", **({} if resume_messages else {"started_at": _utcnow()}))
        for step in plan_info.get("steps") or []:
            _note_plan_step(owner, plan_info["plan"], step, live.id, "running")
        watcher = asyncio.get_running_loop().create_task(_stall_watch(live))
        while True:
            live.base_rounds, ended = live.rounds, live.keeper.done if live.keeper is not None else 0
            with model_consumer("helpers"):
                result = await delegate.run_subagent(
                    task=task, tools=list(contract.offered), run=run, owner=owner, session_id=live.session_id,
                    max_rounds=max_rounds, stop_event=live.stop, on_event=_on_event_factory(live),
                    endpoint=endpoint, contract=contract, helper_run=True,
                    brief=(AUTOMATION_HELPER_BRIEF if live.automation else HELPER_BRIEF) + style,
                    max_tokens=HELPER_MAX_TOKENS, agent_id=live.id, keeper=live.keeper, authority=authority,
                    resume_messages=resume_messages,
                    max_tool_calls=AUTOMATION_HELPER_MAX_TOOL_CALLS if live.automation else 0,
                    timeout_s=60.0 * AUTOMATION_HELPER_TIMEOUT_MINUTES if live.automation else None)
            all_calls.extend(c for c in result.get("calls") or [] if not c.get("held"))
            live.journals.extend(result.get("journals") or [])
            summary = result.get("summary") or summary
            error = result.get("error") or ""
            stopped = result.get("stopped") or ""
            if live.stop.is_set():
                stopped, status = live.stop_reason or "stopped", "stopped"
                break
            if live.keeper is not None and live.keeper.refused:
                status, error = "failed", live.keeper.refused
                break
            failed = bool(result.get("model_failed") or (error and not (result.get("summary") or result.get("no_answer"))))
            if not failed or live.keeper is None or not live.keeper.persist:
                status = "failed" if (error and not summary and not all_calls) else "done"
                if status == "done" and live.keeper is not None:
                    await live.keeper.finish()
                    if live.keeper.final and not _close(live):
                        # a message came while it wrote its report: it reads that too
                        resume_messages = live.keeper.final
                        live.keeper.adopt()
                        continue
                break
            # only a round that ended is a step
            made = live.keeper.done - ended
            live.rounds, tries = live.base_rounds + made, 1 if made else tries + 1
            _drop_cut_text(live)
            if not await _host_up(live):
                await _hold(live, {"kind": "host", "reason": "The model host does not answer; it goes on by itself "
                                                             "when the host is back."})
                if live.stop.is_set():
                    stopped, status = live.stop_reason or "stopped", "stopped"
                    break
            elif tries > len(HELPER_RETRY_SECONDS):
                status = "failed"
                break
            elif not await _wait_retry(live, HELPER_RETRY_SECONDS[tries - 1]):
                stopped, status = live.stop_reason or "stopped", "stopped"
                break
            from src.agent import helper_work
            state, rows = await asyncio.to_thread(helper_work.load, live.id)
            if not state:
                status = "failed"
                break
            if rows:
                live.keeper.adopt()
            if state.get("caller"):
                run, authority = await asyncio.to_thread(helper_work.resumed_run, state, owner)
            resume_messages, error, stopped = rows or None, "", ""
    except asyncio.CancelledError:
        status, stopped = "stopped", live.stop_reason or "stopped"
        # nobody stopped it: Outis goes down. The row stays as it is, so the next start finds a cut-off helper
        going_down = not live.stop.is_set() or live.stop_reason == TURN_STOPPED
        raise
    except Exception as exc:
        logger.warning("helper %s failed", live.id, exc_info=True)
        status, error = "failed", _short(str(exc) or type(exc).__name__, 300)
    finally:
        HELPER_CTX.reset(token)
        if watcher is not None:
            watcher.cancel()
        kv_admission.drop_turn(key_for(live.session_id, live.id))
        _close(live, always=True)
        if going_down:
            _save_progress(live)
        else:
            await _release_slot(live)
            await _finish(live, status=status, summary=summary, error=error, stopped=stopped, calls=all_calls,
                          tools=list(contract.offered), rounds=live.rounds, plan_info=plan_info, owner=owner)


async def _wait_retry(live: _Live, seconds: float) -> bool:
    """False: stopped meanwhile."""
    live.aside = True
    try:
        await asyncio.wait_for(live.stop.wait(), seconds)
        return False
    except asyncio.TimeoutError:
        return True
    finally:
        live.last_event, live.aside = time.monotonic(), False


def _drop_cut_text(live: _Live) -> None:
    """A failed call's half answer is said again by the next one."""
    live.partial = ""
    last = live.steps[-1] if live.steps else {}
    if last.get("kind") == "text" and not last.get("report") and int(last.get("round") or 0) > live.rounds:
        last.update(text="", thinking="")
        _changed(live, last["n"])


def _close(live: _Live, *, always: bool = False) -> bool:
    """No message after this. False: one from the user or the main agent still waits."""
    with live.lock:
        if not always and any(m["by"] in ("user", "agent") for m in live.steer):
            return False
        live.closed = True
        return True


def _discard_approval(approval_id: str, owner: Any) -> None:
    try:
        from src.tools.approvals import tool_approval_store
        tool_approval_store.discard([approval_id], owner=owner)
    except Exception:
        logger.debug("helper approval not discarded", exc_info=True)
    _APPROVAL_OF.pop(str(approval_id), None)


# ── pauses, in place ──────────────────────────────────────────────────────

async def _host_up(live: _Live) -> bool:
    from src.models import hosts
    url = live.endpoint[0]
    try:
        key = hosts.host_key(url)
        eps = [e for e in await asyncio.to_thread(hosts._endpoint_rows)
               if hosts.host_key(getattr(e, "base_url", "") or "") == key]
        st = await (hosts.endpoint_status(eps[0], force=True) if eps else hosts.probe_host(url))
        return st.get("state") in ("up", "waking", "unknown", None)
    except Exception:
        logger.debug("model host of helper %s not probed", live.id, exc_info=True)
        return True


async def _step_aside(live: _Live, waiter) -> None:
    """Wait for ``waiter`` (or Stop) without holding a model slot, warm cache rank or the chat's turn."""
    from src.models import kv_admission
    from src.models.conversation import key_for
    live.aside = True
    if live.sync:
        live.sync = False
        await _set(live.id, sync=False)
        live.detached.set()
    key = key_for(live.session_id, live.id)
    await _release_slot(live)
    foreground = kv_admission.pause_turn(key)
    stopper = asyncio.ensure_future(live.stop.wait())
    waiter = asyncio.ensure_future(waiter)
    try:
        await asyncio.wait({waiter, stopper}, return_when=asyncio.FIRST_COMPLETED)
    finally:
        for f in (waiter, stopper):
            if not f.done():
                f.cancel()
        kv_admission.open_turn(key, "foreground" if foreground else "background")
        live.last_event = time.monotonic()


async def _back_to_work(live: _Live) -> bool:
    """A model slot again after a pause. False: stopped."""
    live.handoff = False
    if live.stop.is_set():
        return False
    live.ahead = live.ahead or time.monotonic()
    await _set(live.id, status="queued")
    if live.keeper is not None and live.keeper.known:
        await _note_need(live, live.keeper.known)
    if not await _wait_slot(live, *live.endpoint):
        return False
    await _set(live.id, status="running")
    live.last_event, live.aside = time.monotonic(), False
    return True


async def _card_wait(live: _Live, st, card: dict) -> tuple:
    """The user's answer to a held call: (exact approval, '') or (None, why it did not run)."""
    from src.agent import autonomy
    owner, approval_id = st.owner, str(card.get("approval_id"))
    if live.automation or live.stop.is_set():
        _discard_approval(approval_id, owner)
        return None, "Not run: nobody can approve it here."
    tool = str(st.block.tool_type)
    card = dict(card)
    card["options"] = [o for o in card.get("options") or [] if o.get("value") in ("approve_task", "deny")]
    from src.tools.describe import tool_title
    who = label({"name": live.name, "number": live.number})
    card["helper"] = {"id": live.id, "number": live.number, "name": live.name, "label": who}
    note_approval(approval_id, live.id)
    live.answer, live.timed_out, live.held_tool = None, False, tool
    live.answered.clear()
    await _set(live.id, status="waiting", approval_id=approval_id, approval=json.dumps(card))
    autonomy.log(live.session_id, owner, "approval_waited", ref=live.id, by="helper", detail=f"#{live.number} {tool}")
    asks = tool_title(tool) if live.private else _short(card.get("summary") or tool_title(tool), 200)
    autonomy.notify(live.session_id, owner, f"{who} waits for you in {autonomy.chat_title(live.session_id)}",
                    asks + (f" (denied at {autonomy._clock(card['deny_at'])} if unanswered)" if card.get("deny_at") else ""),
                    kind="approval", loud=bool(card.get("deny_at")))
    await _step_aside(live, live.answered.wait())
    await _set(live.id, approval_id=None, approval=None)
    decision, exact = live.answer or ("deny", None)
    if live.stop.is_set() and live.answer is None:
        _discard_approval(approval_id, owner)
    if not await _back_to_work(live):
        if exact is not None:
            _discard_approval(approval_id, owner)
        return None, "Not run: the helper was stopped."
    _refresh_rights(live, st)
    if decision != "deny" and exact is not None:
        return exact, ""
    return None, ("Nobody answered the approval card in time, so the call was DENIED; it did not run. "
                  if live.timed_out else "The user DENIED this call; it did not run. ") + (
        "Do not try it again; go on without it.")


def _refresh_rights(live: _Live, st) -> None:
    """After a wait: tools the owner switched off meanwhile no longer run (tools[] stays as sent)."""
    try:
        from src.trust.security import blocked_tools_for_owner, run_denied_tools
        denied = run_denied_tools(st.owner) | set(blocked_tools_for_owner(st.owner))
        st.disabled_tools |= denied
        st._caller_disabled_tools |= denied
        if st._model_runtime_denials is not None:
            st._model_runtime_denials |= denied
        if st.turn_contract is not None:
            st.turn_contract.pin()
    except Exception:
        logger.warning("helper %s: rights not re-read", live.id, exc_info=True)


def _narrow(live: _Live) -> None:
    """Rights of the main turn that acted on it, message or not; in the helper's own task, before its next step."""
    if live.caller and live.st is not None:
        from src.agent import helper_work
        caller, live.caller = live.caller, None
        helper_work.narrow(live.st, caller)


async def _checkpoint(live: _Live, st) -> None:
    """Between two steps: a pause asked for, or the progress review when it is due."""
    live.st = st
    while not live.stop.is_set():
        if live.hold is not None or live.held is not None:
            why, live.hold = live.hold or live.held, None
            await _hold(live, why)
            _refresh_rights(live, st)
        elif live.rounds - live.reviewed_at >= max(1, setting_int("helper_step_check")):
            await _review(live)
        else:
            break
    _narrow(live)


async def _review(live: _Live) -> None:
    """Progress review: go on, go on with a hint, or pause for the main agent. No answer: wait and ask again."""
    from src.agent import autonomy
    from src.lookout import watch
    steps = live.rounds - live.reviewed_at
    item = {"kind": "helper", "id": live.id, "session_id": live.session_id, "owner": live.owner,
            "since_step": live.reviewed_n, "since": live.reviewed_time, "count": steps, "changes": list(live.changes)}
    verdict = await watch.review(item) or await _wait_review(live, item)
    if verdict is None or live.stop.is_set() or live.hold is not None:
        return
    live.mark_reviewed()
    who = label({"name": live.name, "number": live.number})
    if verdict["verdict"] == "pause":
        live.pauses += 1
        live.hold = {"kind": "review", "reason": verdict["reason"] or "no real progress"}
        await _set(live.id, reviewed_at_step=live.rounds, pauses_in_row=live.pauses)
        words = f"paused: {verdict['reason'] or 'no real progress'}"
    else:
        if verdict["verdict"] == "continue":
            live.pauses = 0
            await _set(live.id, reviewed_at_step=live.rounds, pauses_in_row=0, asked=None)
        else:
            await _set(live.id, reviewed_at_step=live.rounds)
        hint = verdict.get("hint") if verdict["verdict"] == "steer" else ""
        if hint:
            live.steer.append({"by": "lookout", "text": hint, "at": _utcnow().isoformat() + "Z"})
        words = (f"going on with a hint: {hint}" if hint else f"real progress, going on. {verdict['reason']}").strip()
    _step(live, "review", text=f"Paused by the progress review: {verdict['reason'] or 'no real progress'}"
          if words.startswith("paused: ") else f"Review after {steps} steps: {words}", verdict=verdict["verdict"])
    _save_progress(live)

    def tell():
        autonomy.log(live.session_id, live.owner, "helper_reviewed", ref=live.id, by="lookout",
                     detail=f"#{live.number}: {words}")
        if not live.private and verdict["verdict"] == "pause":
            autonomy.chat_notice(live.session_id, f"{who} is paused after {steps} step{'s' if steps != 1 else ''}. "
                                 f"{verdict['reason'] or 'No real progress.'}", kind="progress_review")
    await asyncio.to_thread(tell)


async def _wait_review(live: _Live, item: dict) -> Optional[dict]:
    """No verdict: the helper waits and the review is asked again, slower once the user was told. None: stopped, or
    the user lets it go on without."""
    from src.agent import autonomy
    from src.constants import (PROGRESS_REVIEW_ASK_USER_SECONDS, PROGRESS_REVIEW_RETRY_SECONDS,
                               PROGRESS_REVIEW_SLOW_RETRY_SECONDS)
    from src.lookout import watch
    began, said, asked, verdict = time.monotonic(), "", False, None
    pause = {"kind": "review_wait", "at": _utcnow().isoformat() + "Z"}
    live.resumed.clear()
    live.paused_kind = "review_wait"

    async def ask_again():
        nonlocal said, asked, verdict
        while verdict is None and not live.stop.is_set():
            why = autonomy.REVIEW_WAIT_WHY.get(item.get("failed") or "", autonomy.REVIEW_WAIT_WHY["unreachable"])
            if why != said:
                pause["reason"] = f"The progress review is due, but {why}. It is asked again."
                await _set(live.id, status="paused", pause=json.dumps({**pause, "ask_user": asked}))
                await asyncio.to_thread(autonomy.log, live.session_id, live.owner, "review_waits", ref=live.id,
                                        by="server", detail=f"#{live.number}: {why}")
                said = why
            if not asked and time.monotonic() - began >= PROGRESS_REVIEW_ASK_USER_SECONDS:
                asked = True
                await asyncio.to_thread(ask_user_about, live.id)
            try:
                await asyncio.wait_for(live.resumed.wait(), PROGRESS_REVIEW_SLOW_RETRY_SECONDS if asked
                                       else PROGRESS_REVIEW_RETRY_SECONDS)
                return
            except asyncio.TimeoutError:
                verdict = await watch.review(item)
    await _step_aside(live, ask_again())
    live.paused_kind = ""
    await _set(live.id, pause=None)
    await _back_to_work(live)
    if verdict is None and live.resumed.is_set():
        live.mark_reviewed()
        await _set(live.id, reviewed_at_step=live.rounds)
    return verdict


async def _hold(live: _Live, why: dict) -> None:
    """Pause until someone continues the helper; its messages stay as they are."""
    from src.agent import autonomy
    from src.constants import HELPER_HOST_RETRY_SECONDS, HELPER_PAUSES_ASK_USER
    pause = {"at": _utcnow().isoformat() + "Z", "told": False, **why}
    kind = pause["kind"]
    pause["ask_user"] = kind == "review" and live.pauses >= HELPER_PAUSES_ASK_USER
    live.resumed.clear()
    live.paused_kind = kind
    if kind == "ask":
        live.ahead = time.monotonic()
    await _set(live.id, status="paused", pause=json.dumps(pause), rounds=live.rounds)

    def tell():
        autonomy.log(live.session_id, live.owner, "helper_paused", ref=live.id, by="server",
                     detail=f"#{live.number} {kind}: {_short(pause.get('reason'), 200)}")
        if kind in _WAKES_MAIN:
            _wake_main(live, f"Helper #{live.number} needs your decision.")
        if pause["ask_user"]:
            ask_user_about(live.id)
    await asyncio.to_thread(tell)

    async def _until():
        while not live.resumed.is_set() and not (kind == "goal" and live.held is None):
            try:
                await asyncio.wait_for(live.resumed.wait(), HELPER_HOST_RETRY_SECONDS if kind == "host" else None)
            except asyncio.TimeoutError:
                if await _host_up(live):
                    return
    await _step_aside(live, _until())
    live.paused_kind = ""
    await _set(live.id, pause=None)
    if not live.stop.is_set():
        await asyncio.to_thread(autonomy.log, live.session_id, live.owner, "helper_continued", ref=live.id,
                                by="server", detail=f"#{live.number}")
        if kind == "review":
            live.mark_reviewed()
            await _set(live.id, reviewed_at_step=live.rounds)
    await _back_to_work(live)


_WAKES_MAIN = ("review", "ask")


def _wake_main(live: _Live, note: str, *, ended: bool = False) -> None:
    """A turn for the main agent, with the rights of its own last turn (this may run inside the helper's narrower
    ones), unless a wakeup still to come was set for this end."""
    from src.agent import autonomy, wakeups
    if not (ended and wakeups.waits_for_helper(live.session_id, live.number)):
        request, authority = autonomy.last_sealed(live.session_id)
        if request is None and authority is None:
            request, authority = live.turn
        wakeups.add_server(live.session_id, live.owner, kind="helper_result", origin="helper", note=note,
                           request=request, authority=authority)
    wakeups.kick()


def ask_user_about(helper_id: str) -> None:
    """A paused helper goes to the user too (Needs you + notification). One without progress stays there until the
    user acts or a review finds some (``asked``)."""
    from src.agent import autonomy
    row = get(helper_id, steps=False)
    if row is None or not row.get("pause"):
        return
    why = {} if row["pause"].get("kind") != "review" else {
        "asked": json.dumps({k: row["pause"].get(k) for k in ("kind", "reason", "at")})}
    _update(helper_id, pause=json.dumps({**row["pause"], "ask_user": True}), **why)
    private = is_private(helper_id)
    who = label({"number": row["number"], "name": "" if private else row["name"]})
    autonomy.notify(row["session_id"], _owner_of(helper_id),
                    f"{who} is paused in {autonomy.chat_title(row['session_id'])}",
                    "" if private else _short(row["pause"].get("reason"), 300), source="waiting_for_you", kind="helper")


def pause(helper_id: str, reason: str) -> bool:
    """Lookout saw no progress between two reviews: pause at the next step, as the review does."""
    live = _LIVE_BY_ID.get(helper_id)
    if live is None or live.keeper is None or live.paused_kind or live.hold is not None:
        return False
    live.pauses += 1
    _update(live.id, pauses_in_row=live.pauses)
    live.hold = {"kind": "review", "reason": reason}
    return True


def pause_all(session_id: str, *, reason: str = "The goal is paused.") -> int:
    """Hold every helper of the chat at its next step (goal Pause), one that waits for an answer too."""
    n = 0
    for live in list(_LIVE_BY_ID.values()):
        if live.session_id == session_id and not live.automation and live.task and not live.task.done():
            live.held = {"kind": "goal", "reason": reason}
            n += 1
    return n


def resume_paused(session_id: str, owner: Any, *, by: str = "user", kinds: tuple = ("goal",)) -> int:
    """Go on with helpers held by one of ``kinds``. Only the user's word (``by``) lifts a main turn's limits."""
    n = 0
    for live in list(_LIVE_BY_ID.values()):
        if live.session_id == session_id and live.held and live.held.get("kind") in kinds:
            live.held = None
            n += int(live.paused_kind not in kinds)
    for h in list_for_chat(session_id, live_only=True, limit=100):
        if h["status"] == "paused" and (h.get("pause") or {}).get("kind") in kinds:
            n += int("error" not in go_on(h["id"], owner=owner, by=by))
    return n


def main_turn_ended(session_id: str, owner: Any) -> None:
    """The main agent was told about a paused helper and ended its turn without an answer: a question answers
    itself, a pause goes to the user."""
    for h in list_for_chat(session_id, live_only=True, limit=100):
        pause = h.get("pause") or {}
        if h["status"] != "paused" or not pause.get("told"):
            continue
        if pause.get("kind") == "ask":
            go_on(h["id"], owner=None, by="server", message=ASK_NO_ANSWER)
        elif pause.get("kind") == "review" and not pause.get("ask_user"):
            ask_user_about(h["id"])


def _limit(live: _Live, caller: Optional[dict]) -> None:
    """The main agent acts on a running helper: no more rights than its own turn has. Applied by ``_narrow``."""
    if not caller:
        return
    from src.agent import helper_work
    live.caller = helper_work.joined(live.caller, caller)
    if live.keeper is not None:
        state = live.keeper.state
        state["caller"] = helper_work.joined(state.get("caller"), caller)
        if live.keeper.persist:
            helper_work.submit(lambda: _update(live.id, run_state=helper_work._dump(state))).result()
    if caller["outside"]:
        _arm(live)


def go_on(helper_id: str, *, owner: Any, by: str = "user", message: str = "",
          caller: Optional[dict] = None) -> Dict[str, Any]:
    """Continue a paused or ended helper where it was, with an optional message. ``caller`` = rights of the main
    turn that asks (``helper_work.caller_rights``); the user's own Continue keeps the saved ones."""
    from src.agent import autonomy
    from src.constants import HELPER_STEER_MAX_CHARS
    row = get(helper_id, owner=owner, steps=False)
    if row is None:
        return {"error": "helper not found", "status": 404}
    message = str(message or "").strip()[:HELPER_STEER_MAX_CHARS]
    live = _LIVE_BY_ID.get(helper_id)
    running = (live is not None and live.task is not None and not live.task.done()
               and not (live.closed and row["status"] in TERMINAL))  # its end is saved, only the telling goes on
    if running and row["status"] != "paused":
        return {"error": f"Helper #{row['number']} is {row['status']}; nothing to continue.", "status": 409}
    if running and live.stop.is_set():
        return {"error": f"Helper #{row['number']} is stopping.", "status": 409}
    if by == "user":
        _user_acts(helper_id, live)
        if live is not None:
            live.held = None
    elif by == "agent":
        no = _may_not(row, message)
        if no:
            return {"error": no, "status": 409}
        if running and (row.get("pause") or {}).get("kind") == "review_wait":
            if message and _add_steer(live, by, message):
                return {"ok": True, "status": "paused"}
            return {"error": f"Helper #{row['number']} waits for its progress review and goes on by itself.",
                    "status": 409}
    if running:
        _limit(live, caller)
        if message and not _add_steer(live, by, message):
            return {"error": f"Helper #{row['number']} is stopping.", "status": 409}
        _call_in(live.loop, live.resumed.set)
    else:
        why = autonomy.chat_usable(row["session_id"])
        if why:
            return {"error": f"Nothing can run here: {why}.", "status": 409}
        res = _start_saved(helper_id, by=by, message=message, caller=caller)
        if res.get("error"):
            return res
    autonomy.log(row["session_id"], owner or _owner_of(helper_id), "helper_continue", ref=helper_id, by=by,
                 detail=f"#{row['number']} {_short(message, 200)}")
    return {"ok": True, "status": "queued"}


def _user_acts(helper_id: str, live: Optional[_Live]) -> None:
    """The user's word starts the count of pauses again."""
    if live is not None:
        live.pauses = 0
    _update(helper_id, pauses_in_row=0, asked=None)


def _may_not(row: dict, message: str) -> str:
    """Why the main agent does not continue this helper now, '' = it may."""
    from src.constants import HELPER_PAUSES_ASK_USER, HELPER_PAUSES_USER_ONLY
    if (row.get("pause") or {}).get("kind") not in (None, "review") or row["pauses"] < HELPER_PAUSES_ASK_USER:
        return ""
    often = f"Helper #{row['number']} was paused {row['pauses']} times in a row without progress"
    if row["pauses"] >= HELPER_PAUSES_USER_ONLY:
        return (f"{often}: only the user can continue it now. Use what it has (action=stop, then action=result) or "
                "do the work another way.")
    said = f"{_STEER_WHO['agent']}: {_short(message, 2000)}"
    if not message or any(x.get("by") == "agent" and x.get("text") == said for x in older_steps(row["id"], 1 << 60)):
        return f"{often}: continue it only with a new message that says what to do differently, or stop it."
    return ""


def _headers_for(url: str, owner: Any, session_id: str) -> Optional[dict]:
    """The endpoint's key as registered now. ValueError: the owner may no longer use this endpoint."""
    from core.database import SessionLocal
    from src.models.endpoints import build_headers, resolve_endpoint_runtime, resolve_owner_registered_endpoint
    try:
        with SessionLocal() as db:
            base, key = resolve_endpoint_runtime(resolve_owner_registered_endpoint(db, url, owner), owner)
        return build_headers(key, base)
    except ValueError:
        from src.agent.ai_interaction import get_session_manager
        sess = get_session_manager().get_session(session_id)
        if sess is not None and str(getattr(sess, "endpoint_url", "") or "") == url:
            return getattr(sess, "headers", None)
        raise


def _start_saved(helper_id: str, *, by: str, message: str, caller: Optional[dict] = None) -> Dict[str, Any]:
    """New run of a helper from its saved messages, with its sealed rights cut to today's."""
    from core.database import ChatHelper
    from src.agent import helper_work
    db = _db()
    try:
        row = db.query(ChatHelper).filter(ChatHelper.id == helper_id).first()
        data = {k: getattr(row, k) for k in ("session_id", "owner", "number", "name", "task", "host", "rounds",
                                             "plan_id", "plan_step", "plan_steps", "reviewed_at_step",
                                             "pauses_in_row", "status", "outside_content", "compactions", "persona",
                                             "check_text", "steer")}
    finally:
        db.close()
    try:
        state, rows = helper_work.load(helper_id)
        if not state:
            return {"error": "Its saved work is gone; start it again.", "status": 409}
        owner = data["owner"]
        if by == "user":
            state.pop("caller", None)
        elif caller:
            state["caller"] = caller
        run, authority = helper_work.resumed_run(state, owner)
        headers = _headers_for(state["url"], owner, data["session_id"])
    except ValueError:
        return {"error": "Its model is not available to you any more; start it again.", "status": 409}
    live = _Live(id=helper_id, session_id=data["session_id"], owner=_owner(owner), number=int(data["number"]),
                 host=data["host"] or _host_key(state["url"]), name=data["name"] or "",
                 rounds=int(data["rounds"] or 0), armed=bool(data["outside_content"] or run["external_untrusted"]),
                 compactions=int(data["compactions"] or 0),
                 reviewed_at=min(int(data["reviewed_at_step"] or 0), int(data["rounds"] or 0)),
                 pauses=0 if by == "user" else int(data["pauses_in_row"] or 0))
    due = live.rounds - live.reviewed_at >= max(1, setting_int("helper_step_check"))
    if due and by == "user":
        live.reviewed_at = live.rounds
    old = _LIVE_BY_ID.get(helper_id)
    if old is not None:
        live.journals = old.journals
    live.steps = helper_work.load_steps(helper_id)
    live.seq = helper_work.last_step(helper_id)
    live.reviewed_n = live.seq
    if due and by != "user":
        # the review it missed comes first and looks at the steps since the last one
        later = [x["n"] for x in live.steps if int(x.get("round") or 0) > live.reviewed_at]
        live.reviewed_n = later[0] - 1 if later else live.seq
    live.steer = loads_or(data["steer"], None) or []
    if message:
        _add_steer(live, by, message)
    elif rows:
        live.steer.append({"by": "server", "text": CONTINUE_DONE_NOTE if data["status"] == "done" else CONTINUE_NOTE, "at": _utcnow().isoformat() + "Z"})
    live.turn = (None, json.dumps(state["authority"]) if state.get("authority") else None)
    contract = helper_work.rebuild_contract(state["contract"], data["session_id"])
    db = _db()
    try:
        # one winner when two ask at once
        claimed = db.query(ChatHelper).filter(ChatHelper.id == helper_id, ChatHelper.status == data["status"],
                                              ChatHelper.status.in_((*TERMINAL, "paused"))).update({
            "status": "queued", "pause": None, "error": None, "stopped": None, "finished_at": None,
            "stop_requested": False, "sync": False, "approval_id": None, "approval": None, "delivered": False,
            "outside_content": live.armed, "steer": _steer_text(live),
            "run_state": helper_work._dump(state)},
            synchronize_session=False)
        db.commit()
    finally:
        db.close()
    if not claimed:
        return {"error": "It is already going on.", "status": 409}
    plan_info = live.plan_info = _saved_plan(owner, data)
    live.keeper = _keeper(live, state)
    if rows:
        live.keeper.adopt()
    _LIVE_BY_ID[helper_id] = live
    persona = {} if rows else _helper_persona(data["persona"], owner)[0]

    def _go():
        live.loop = asyncio.get_running_loop()
        live.task = live.loop.create_task(
            _run(live, task=_task_text(data["task"] or "", data["check_text"] or ""), style=_style_text(persona),
                 run=run, owner=owner, contract=contract, endpoint=(state["url"], state["model"], headers),
                 max_rounds=None, plan_info=plan_info, authority=authority, resume_messages=rows or None), context=helper_work.clean_context())
    from src.agent.wakeups import app_loop
    loop = app_loop()
    try:
        here = asyncio.get_running_loop()
    except RuntimeError:
        here = None
    if here is not None:
        _go()
    elif loop is not None:
        loop.call_soon_threadsafe(_go)
    else:
        _LIVE_BY_ID.pop(helper_id, None)
        _update(helper_id, status="interrupted", stopped="interrupted by a restart", finished_at=_utcnow())
        return {"error": "Outis is not ready yet.", "status": 503}
    return {"ok": True}


def _saved_plan(owner: Any, data: dict) -> dict:
    steps = loads_or(data.get("plan_steps"), None) or ([data["plan_step"]] if data.get("plan_step") else [])
    if not steps:
        return {}
    try:
        from src.plans import store as plans_store
        plan = plans_store.active_plan(owner, data["session_id"])
        if plan and str(plan.get("id")) == str(data.get("plan_id")):
            return {"plan": plan, "steps": steps}
    except Exception:
        logger.debug("helper plan not read", exc_info=True)
    return {}


def _keeper(live: _Live, state: dict):
    from src.agent.helper_work import Keeper
    keeper = Keeper(live.id, state=state, persist=not state.get("incognito"))
    keeper.stop = live.stop

    def beside(db, messages: bool) -> tuple:
        values, undo = _progress(live, db)
        if not messages:
            return values, undo
        read, live.taken = live.taken, []

        def undo_both():
            undo()
            live.taken = read + live.taken
        return {**values, **_public(live.id, {"steer": _steer_text(live)})}, undo_both
    keeper.beside = beside
    keeper.checkpoint = lambda st: _checkpoint(live, st)
    keeper.card = lambda st, card: _card_wait(live, st, card)
    return keeper


# ── a helper's question ───────────────────────────────────────────────────

async def ask_main(question: str, *, wait: bool = True) -> dict:
    """``ask_main`` tool: a question for the main agent; ``wait`` holds the helper until it is answered."""
    ctx = current_helper()
    live = _LIVE_BY_ID.get((ctx or {}).get("id", ""))
    question = str(question or "").strip()
    if live is None or live.automation:
        return _error("ask_main works only inside a chat's helper; decide yourself and say so in your report.")
    if not question:
        return _error("ask_main needs a question.")
    from src.constants import HELPER_STEER_MAX_CHARS
    question = question[:HELPER_STEER_MAX_CHARS]
    _step(live, "ask", text=f"Asks the main agent: {question}")
    _save_progress(live)
    if not wait:
        earlier = (get(live.id, steps=False) or {}).get("pause") or {}
        if earlier.get("reason"):
            question = f"{earlier['reason']}\n{question}"
        await _set(live.id, pause=json.dumps({"kind": "question", "reason": question, "told": False,
                                              "at": _utcnow().isoformat() + "Z"}))
        _wake_main(live, f"Helper #{live.number} needs your decision.")
        return _ok("Asked. The answer comes between your steps.", "go on with what does not depend on it.")
    before = len(live.steer)
    await _hold(live, {"kind": "ask", "reason": question})
    with live.lock:
        # Outis' own "no answer" note is one; a note of the stall watch is not
        answers = [m for m in live.steer[before:] if m["by"] != "server" or m["text"] == ASK_NO_ANSWER]
        live.steer = [m for m in live.steer if not any(m is x for x in answers)]
    if live.stop.is_set():
        return _error("Stopped while waiting for the answer.")
    if live.caller and live.st is not None:
        # this call runs in its own task: the authority follows at the next step
        from src.agent import helper_work
        helper_work.narrow(live.st, live.caller, authority=False)
    _mark_delivered(live)
    text = "\n\n".join(a["text"] for a in answers)
    return _ok(f"Answer:\n{text}" if text else ASK_NO_ANSWER, "go on with the task.")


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
    _call_in(live.loop, live.answered.set)
    from src.agent import autonomy, wakeups
    autonomy.log(row["session_id"], owner, "approval_answered", ref=helper_id, by="user", detail=decision)
    wakeups.trigger(row["session_id"], "approval")
    return {"ok": True, "decision": decision}


def _did(calls: list) -> str:
    """'; no changes made; 2 calls failed' for a step's note, from the calls themselves."""
    from src.tools.impl.delegate import _is_change
    changed = any(not c.get("failed") and _is_change(c.get("tool"), c.get("command")) for c in calls)
    failed = sum(1 for c in calls if c.get("failed"))
    return ("" if changed else "; no changes made") + (f"; {failed} call(s) failed" if failed else "")


async def _finish(live: _Live, *, status: str, summary: str, error: str, stopped: str, calls: list, tools: list,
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
    row = get(live.id, steps=False) or {}
    if row.get("check"):
        head += f"\nJudge it by its check: {row['check']}"
    if status in ("stopped", "failed") and live.keeper is not None and live.keeper.known:
        head += (f"\nIt can go on where it was: delegate_task action=continue helper=#{live.number} "
                 "message=\"what to do now\".")
    _save_progress(live)
    result_text = _stored(head + "\n" + rendered, HELPER_RESULT_STORE_MAX_CHARS)
    if row.get("approval"):
        _discard_approval(row["approval"].get("approval_id"), owner)
    end = {"rounds": rounds, "finished_at": _utcnow(), "approval_id": None, "approval": None, "pause": None,
           "delivered": False, "outside_content": bool(live.armed), "asked": None}
    from src.agent.helper_work import NotStored
    try:
        await _set(live.id, status=status, summary=_stored(partial, HELPER_RESULT_STORE_MAX_CHARS),
                   result=result_text, error=error or None, stopped=stopped or None, calls=json.dumps(calls[-100:]),
                   compactions=live.compactions, steer=_steer_text(live),
                   tools=json.dumps(sorted(set(tools)), ensure_ascii=False), **end)
    except NotStored as exc:
        status, error = "failed", str(exc)
        await _set(live.id, status=status, error=error, stopped=None, result=f"{who} failed: {error}.", **end)
    await asyncio.to_thread(autonomy.log, live.session_id, owner, f"helper_{status}", ref=live.id, by="helper",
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
            _forget(live)
        return
    from core import activity_log
    from core.text_clip import flat_report, lead_text

    def tell():
        activity_log.record(owner, "helper", status, ref=live.id, session_id=live.session_id,
                            title=f"{label({'name': live.name, 'number': live.number})} in "
                                  f"{autonomy.chat_title(live.session_id)}",
                            detail="" if live.private else stopped or error or lead_text(partial, 300))
        for step in plan_info.get("steps") or []:
            _note_plan_step(owner, plan_info["plan"], step, live.id, status)
            if live.private:
                continue
            try:
                from src.plans import store as plans_store
                plans_store.add_helper_note(owner, plan_info["plan"]["id"], step,
                                           f"{label({'name': live.name, 'number': live.number})} ({status}{_did(calls)}): {flat_report(partial, 600)}")
            except Exception:
                logger.debug("plan note not added", exc_info=True)
        if status == "failed":
            autonomy.notify(live.session_id, owner, f"{label({'name': live.name, 'number': live.number})} failed in "
                            f"{autonomy.chat_title(live.session_id)}",
                            "" if live.private else error or "no result")
        if not sync and not live.quiet:
            wakeups.trigger(live.session_id, "helper", str(live.number))
            _wake_main(live, WAKE_NOTE, ended=True)
    await asyncio.to_thread(tell)
    if not live.journals:
        _forget(live)


def _forget(live: _Live) -> None:
    if _LIVE_BY_ID.get(live.id) is live:  # not the run that goes on meanwhile
        _LIVE_BY_ID.pop(live.id, None)


# ── delivery into the parent ──────────────────────────────────────────────

def _stored(text: str, limit: int) -> str:
    """Storage guard; a cut says so."""
    text = text or ""
    if len(text) <= limit:
        return text
    return text[:limit] + f"\n[cut at {limit} characters for storage]"


def _bounded_for_model(text: str, number: Any, *, owner: Any = None, session_id: Optional[str] = None,
                       private: bool = False) -> str:
    """Injected helper result under the central per-result bound; overflow spills to a file (preview + path), else
    cut with a marker naming action=result."""
    from src.tools.budget import current
    limit = current().result_limit("delegate_task")
    if len(text) <= limit:
        return text
    try:
        from src.tools.output_spill import spill_text
        spilled = None if private else spill_text(text, owner=str(owner) if owner else None, session_id=session_id,
                             reason="helper result")
    except Exception:
        logger.debug("helper result spill failed", exc_info=True)
        spilled = None
    if spilled:
        return spilled
    return (text[:limit] + f"\n[result cut at {limit} characters; delegate_task action=result "
                           f"helper=#{number} shows it again]")


def take_results_for_turn(session_id: str) -> List[dict]:
    """Finished undelivered helpers' results, and paused helpers' reasons and questions, once each."""
    from core.database import ChatHelper
    db = _db()
    try:
        rows = db.query(ChatHelper).filter(ChatHelper.session_id == session_id, ChatHelper.status.in_(TERMINAL),
                                           ChatHelper.delivered.is_(False)).order_by(ChatHelper.number).all()
        out = []
        ids = []
        for stored in rows:
            if _is_taken(stored.id, stored.finished_at):
                continue
            row = shown(stored)
            ids.append(row.id)
            text = _bounded_for_model(row.result or row.summary or "(no result)", row.number,
                                      owner=row.owner, session_id=row.session_id, private=is_private(row.id))
            from src.trust.prompt_security import untrusted_context_message
            out.append(untrusted_context_message(f"helper #{row.number} \"{row.name or ''}\" result", text,
                                                 arm_tool_gate=bool(row.outside_content)))
        told = [r[0] for r in db.query(ChatHelper.id, ChatHelper.pause).filter(
            ChatHelper.session_id == session_id, ChatHelper.status.in_(LIVE),
            ChatHelper.pause.isnot(None)).order_by(ChatHelper.number) if _untold(r[1], r[0])]
        ends = [(r.id, r.finished_at) for r in rows if r.id in ids]
    finally:
        db.close()
    for hid, at in ends:
        _take(hid, at)
    for hid in told:
        from src.trust.prompt_security import untrusted_context_message
        row = get(hid, steps=False) or {}
        if not row.get("pause"):
            continue
        out.append(untrusted_context_message(f"helper #{row['number']} \"{row['name']}\" needs you",
                                             _pause_text(row), arm_tool_gate=_armed(hid, row)))
        _told(row)
    if ids:
        _adopt_journals(ids)
    return out


def _armed(helper_id: str, row: dict) -> bool:
    live = _LIVE_BY_ID.get(helper_id)
    return bool(live.armed if live is not None else row.get("outside_content"))


# ── steering ──────────────────────────────────────────────────────────────

def steer(helper_id: str, text: str, *, owner: Any, by: str = "user",
          caller: Optional[dict] = None) -> Dict[str, Any]:
    from src.agent import autonomy
    from src.constants import HELPER_STEER_MAX_CHARS
    text = str(text or "").strip()[:HELPER_STEER_MAX_CHARS]
    if not text:
        return {"error": "empty message", "status": 400}
    row = get(helper_id, owner=owner, steps=False)
    if row is None:
        return {"error": "helper not found", "status": 404}
    live = _LIVE_BY_ID.get(helper_id)
    if row["status"] == "paused" and by in ("user", "agent") and (
            live is None or (row.get("pause") or {}).get("kind") in ("review", "ask")):
        return {**go_on(helper_id, owner=owner, by=by, message=text, caller=caller), "queued": 1}
    ended = {"error": f"Helper #{row['number']} has ended; continue it with this message instead.", "status": 409}
    if live is None or live.closed or row["status"] not in LIVE:
        return ended
    _limit(live, caller)
    if by == "user":
        _user_acts(helper_id, live)
    if not _add_steer(live, by, text):
        return ended
    _save_progress(live)
    autonomy.log(row["session_id"], owner, "helper_steered", ref=helper_id, by=by, detail=_short(text, 200))
    return {"ok": True, "queued": len(live.steer)}


_STEER_WHO = {"user": "You", "agent": "Main agent", "lookout": "Lookout", "server": "Outis"}


def _add_steer(live: _Live, by: str, text: str) -> bool:
    """Saved before it counts as taken; the request that carries it clears it (``Keeper.beside``)."""
    item = {"by": by, "text": text, "at": _utcnow().isoformat() + "Z"}
    with live.lock:
        if live.closed:
            return False
        live.steer.append(item)
    if live.keeper is not None:
        from src.agent import helper_work
        try:
            # by the writer: a request saved at this moment must not put an older list after this one
            helper_work.submit(lambda: _update(live.id, steer=_steer_text(live))).result()
        except Exception:
            with live.lock:
                live.steer = [m for m in live.steer if m is not item]
            raise
    _step(live, "steer", by=by, text=f"{_STEER_WHO.get(by, by)}: {_short(text, 2000)}", state="queued")
    return True


def _steer_text(live: _Live) -> Optional[str]:
    waiting = live.taken + live.steer
    return clean_text(json.dumps(waiting, ensure_ascii=False)) if waiting else None


def _mark_delivered(live: _Live) -> None:
    for st in live.steps:
        if st.get("kind") == "steer" and st.get("state") == "queued":
            st["state"] = "delivered"
            _changed(live, st["n"])


def take_steer_messages(helper_id: str) -> List[dict]:
    live = _LIVE_BY_ID.get(helper_id)
    if live is None:
        return []
    _narrow(live)  # the message may have come after the checkpoint
    if not live.steer:
        return []
    with live.lock:
        items, live.steer = live.steer, []
        live.taken = live.taken + items
    _mark_delivered(live)
    out = []
    user = [i["text"] for i in items if i["by"] == "user"]
    if user:
        out.append({"role": "user", "content": "Message from the user: " + "\n\n".join(user) + "\n" + STEER_TAIL, "metadata": {"helper_steer": True}})
    for i in items:
        if i["by"] == "agent":
            out.append({"role": "user", "content": f"Message from the main assistant: {i['text']}\n{STEER_TAIL}",
                        "metadata": {"helper_steer": True}})
        elif i["by"] == "lookout":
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
    live = _LIVE_BY_ID.get(helper_id)
    if live is None:
        _update(helper_id, stop_requested=True)
        _update(helper_id, status="stopped", stopped=why, finished_at=_utcnow(), pause=None,
                result=f"Helper #{row['number']} was stopped ({why}) after {row['rounds']} steps. It can go on "
                       f"where it was: delegate_task action=continue helper=#{row['number']}.")
        from core import activity_log
        from src.agent import autonomy
        activity_log.record(_owner_of(helper_id), "helper", "stopped", ref=helper_id,
                            session_id=row["session_id"],
                            title=f"{label(row)} in {autonomy.chat_title(row['session_id'])}", detail=why)
        if by == "user" and not reason and not row["delivered"]:
            from src.agent import wakeups
            request, authority = autonomy.last_sealed(row["session_id"])
            wakeups.add_server(row["session_id"], _owner_of(helper_id), kind="helper_result", origin="helper",
                               note=WAKE_NOTE, request=request, authority=authority)
            wakeups.kick()
        return {"ok": True, "status": "stopped"}
    live.stop_reason = why
    _call_in(live.loop, live.stop.set)
    _write_soon(helper_id, stop_requested=True)  # a busy database does not hold Stop up
    return {"ok": True, "status": "stopping"}


def running() -> List[_Live]:
    """Every chat helper with a task, paused ones too; an automation's belong to its run."""
    return [x for x in list(_LIVE_BY_ID.values()) if x.task is not None and not x.task.done() and not x.automation]


def stop_running(reason: str) -> int:
    """For a reset: no turn follows their end."""
    helpers = running()
    for live in helpers:
        live.quiet, live.stop_reason = True, reason
        _call_in(live.loop, live.stop.set)
    return len(helpers)


async def go_down(timeout: float) -> int:
    """Outis stops: each helper keeps its place (``going_down``), and what it had to write is written."""
    from src.agent import helper_work
    tasks = [x.task for x in list(_LIVE_BY_ID.values()) if x.task is not None and not x.task.done()]
    for task in tasks:
        task.cancel()
    end = time.monotonic() + timeout
    if tasks:
        await asyncio.wait(tasks, timeout=timeout)
    await asyncio.wait({asyncio.ensure_future(helper_work._written(lambda: None))},
                       timeout=max(0.5, end - time.monotonic()))
    return len(tasks)


def _call_in(loop, fn) -> None:
    """Run ``fn`` in the helper's loop, from its thread or another."""
    try:
        here = asyncio.get_running_loop()
    except RuntimeError:
        here = None
    if loop is None or loop is here or loop.is_closed():
        fn()
    else:
        loop.call_soon_threadsafe(fn)


def stop_all(session_id: str, owner: Any, *, by: str = "user", reason: str = "") -> int:
    n = 0
    for h in list_for_chat(session_id, live_only=True, limit=100):
        res = stop(h["id"], owner=None, by=by, reason=reason)
        n += int(bool(res.get("ok")))
    return n


def stop_for_goal(session_id: str, since: Any) -> List[int]:
    """The goal was stopped: so are the helpers started for it (``since``: its start). No turn follows their end;
    what they did is kept and Continue goes on with it. Returns their numbers."""
    out = []
    for h in list_for_chat(session_id, live_only=True):
        if not since or not h["created_at"] or h["created_at"].rstrip("Z") < str(since).rstrip("Z"):
            continue
        out.append(h["number"])
        live = _LIVE_BY_ID.get(h["id"])
        if live is not None:
            if live.stop.is_set():
                continue
            live.quiet = True
        stop(h["id"], owner=None, by="user", reason="the goal was stopped")
    return out


async def wait_for(session_id: str, refs: List[Dict[str, Any]], timeout: float) -> None:
    ids = [h["id"] for h in refs if h["status"] in WORKING]
    end = time.monotonic() + timeout
    from src.models.kv_admission import waits_for_agents
    with waits_for_agents(session_id):
        while ids and time.monotonic() < end:
            await asyncio.sleep(1.0)
            ids = [i for i in ids if (get(i, steps=False) or {}).get("status") in WORKING]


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
        again = {"tools": h.get("tools") or [], "model": h.get("model_choice") or "default", "name": h.get("name"),
                 "persona": h.get("persona"), "check": h.get("check"), "part": h.get("part")}
        steps = _open_steps_of(owner, session_id, h)
        out = await spawn({**again, "task": h.get("task") or ""}, run=run, owner=owner, session_id=session_id,
                          background=True, steps=steps)
        if not out.get("error"):
            mark_delivered(h["id"])
        return out
    if action in ("steer", "continue"):
        text = str(args.get("message") or args.get("task") or "").strip()
        if len(hs) != 1:
            return _error(f"Name one helper: delegate_task action={action} helper=#2.")
        h, linked = hs[0], None
        if args.get("plan_step") not in (None, "", []):
            plan, steps, texts, err = await asyncio.to_thread(_plan_steps_task, owner, session_id, args["plan_step"])
            if err:
                return _error(err)
            linked = (plan, steps)
            text = "\n".join(["You work on this now:", *texts, *([text] if text else [])])
        if action == "steer" and not text:
            return _error("action=steer needs a message or a plan_step.")
        from src.agent import helper_work
        caller = helper_work.caller_rights(run or {})
        limits = " It works under this turn's reading limits now." if caller["plan_mode"] else ""
        before = await asyncio.to_thread(_saved_plan, owner, {**h, "session_id": session_id}) if linked else {}
        if linked and h["status"] not in LIVE:  # a saved helper reads its steps when it starts
            await asyncio.to_thread(_link_steps, h, *linked, owner)
        if h["status"] in LIVE and text:
            res = await asyncio.to_thread(steer, h["id"], text, owner=owner, by="agent", caller=caller)
        else:
            res = await asyncio.to_thread(go_on, h["id"], owner=owner, by="agent", message=text, caller=caller)
        if res.get("error"):
            if linked and h["status"] not in LIVE:
                await asyncio.to_thread(_link_steps, h, before.get("plan"), before.get("steps") or [], owner)
            return _error(res["error"])
        if linked and h["status"] in LIVE:
            await asyncio.to_thread(_link_steps, h, *linked, owner)
        held = (h.get("pause") or {}).get("kind") if h["status"] == "paused" and text else ""
        if held in ("goal", "host"):
            return _ok(f"Helper #{h['number']} has your message; it stays paused until "
                       + ("the goal goes on." if held == "goal" else "its model host answers again."),
                       "carry on; it goes on by itself then.")
        return _ok(f"Helper #{h['number']} " + ("gets your message between its steps." if h["status"] in WORKING
                                                else "goes on where it was" + (" with your message." if text else "."))
                   + limits,
                   "carry on; its result comes to this chat by itself.")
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
        outside = False
        for h in done:
            row = get(h["id"]) or {}
            outside |= _armed(h["id"], row)
            _take(h["id"], _ended(row))
            lines.append(row.get("result") or row.get("summary") or f"#{h['number']}: (no result)")
            states.append(result_outcome(row))
        for h in pending:
            if h.get("pause"):
                lines.append(_pause_text(h))
                outside |= _armed(h["id"], h)
                _told(h)
            else:
                lines.append(f"#{h['number']} \"{h['name']}\" still {h['status']} (step {h['rounds']}).")
        if done:
            _adopt_journals([h["id"] for h in done])
        nxt = USE_RESULT if not pending else \
            "carry on; the rest comes to this chat by itself."
        out = _ok("\n\n".join(lines), nxt)
        out["untrusted_content"] = outside
        bad = [(st, why) for st, why in states if st != "ok"]
        if bad:
            from src.tools import outcome as _outcome
            whole = len(bad) == len(states) and all(st == "failed" for st, _ in bad)
            _outcome.set_outcome(out, "failed" if whole and not pending else "partial",
                                 f"{len(bad)} of {len(states)} helper(s) not done whole")
        return out
    lines, outside = [], False
    for h in hs:
        line = f"#{h['number']} \"{h['name']}\" {h['status']}"
        outside |= bool(h.get("pause") or (h["status"] == "running" and h["current"])) and _armed(h["id"], h)
        if h["status"] == "running":
            line += f", step {h['rounds']}, {h['elapsed_s']}s" + (f", now: {h['current']}" if h["current"] else "")
        elif h["status"] == "queued":
            line += " (waiting for room in the model's cache)" if h["no_room"] else f" ({h['queue_ahead']} ahead)"
        elif h["status"] == "waiting":
            line += ", waiting for the user's approval"
        elif h["status"] == "paused":
            line = _pause_text(h)
            _told(h)
        elif not h["delivered"]:
            line += ", result ready (action=result)"
        lines.append(line)
    return _ok("\n".join(lines), "carry on; results come to this chat by themselves.", untrusted_content=outside)


# ── restart ───────────────────────────────────────────────────────────────

def recover() -> int:
    """App start: cut-off helpers -> interrupted, ready to continue from their saved messages. One paused for a
    decision stays paused."""
    from core.database import ChatHelper
    from src.agent import helper_work
    db = _db()
    try:
        rows = db.query(ChatHelper).filter(ChatHelper.status.in_(LIVE)).all()
        pending = [(r.approval_id, r.owner) for r in rows if r.approval_id]
        n = 0
        for r in rows:
            r.outside_content = bool(r.outside_content or (loads_or(r.run_state, None) or {}).get("outside"))
            if r.status == "paused" and (loads_or(r.pause, None) or {}).get("kind") in ("review", "ask", "goal"):
                continue
            n += 1
            cut = helper_work.cut_calls(r.id) if r.open_round else []
            r.status, r.stopped, r.finished_at = "interrupted", "interrupted by a restart", _utcnow()
            r.approval_id, r.approval, r.pause, r.delivered = None, None, None, False
            r.result = (f"Helper #{r.number} was interrupted by a restart after {r.rounds or 0} steps. "
                        + (f"Cut off while running: {', '.join(cut)} (may have run). " if cut else "")
                        + (f"It can go on where it was: delegate_task action=continue helper=#{r.number}."
                           if r.run_state else f"Partial: {(r.summary or '')[:1000] or 'no summary'}"))
        db.commit()
    finally:
        db.close()
    for approval_id, owner in pending:
        _discard_approval(approval_id, owner)
    return n


def resume_interrupted(session_id: str, owner: Any) -> int:
    """The user goes on after a restart: the helpers it cut off go on too."""
    n = 0
    for h in list_for_chat(session_id, limit=None):
        if h["status"] == "interrupted" and h["resumable"] and not h["delivered"]:
            n += int("error" not in go_on(h["id"], owner=owner, by="server"))
    return n
