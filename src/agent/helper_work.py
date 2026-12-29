"""A helper's saved work: messages exactly as sent, the round under way, its rights and tools, transcript steps.

``Keeper`` is bound for a helper's run; the agent loop hands it each request and tool call. ``load`` rebuilds the
same request after a restart, so the model host's kept cache still fits."""
from __future__ import annotations

import asyncio
import contextvars
import copy
import json
import logging
import sqlite3
from concurrent.futures import Future, ThreadPoolExecutor
from contextvars import ContextVar
from datetime import datetime, timedelta, timezone
from types import MappingProxyType
from typing import Any, Awaitable, Callable, Dict, List, Optional, Tuple

from core.jsonutil import clean_text, loads_or

logger = logging.getLogger(__name__)

KEEPER: ContextVar[Optional["Keeper"]] = ContextVar("outis_helper_keeper", default=None)

MAY_HAVE_RUN = ("[Cut off while this call was running (a stop or a restart). It may have run, wholly or in part; "
                "its result is lost. Check what is really there before you repeat it.]")
NOT_RUN = "[Not run: you were stopped or cut off before this call started. Call it again if you still need it.]"
CARD_LOST = ("[Not run: it was waiting for the user's approval when you were cut off. Call it again if you still "
             "need it.]")
ASK_CUT = "[Asked. If there is an answer, it follows as a message.]"


def take() -> Optional["Keeper"]:
    """The keeper bound for this run, once: a run inside the helper's tools has none."""
    keeper = KEEPER.get()
    if keeper is not None:
        KEEPER.set(None)
    return keeper


def _db():
    from core.database import SessionLocal
    return SessionLocal()


def _dump(value: Any) -> str:
    return clean_text(json.dumps(value, ensure_ascii=False, default=str))


def _row_text(message: dict) -> str:
    from src.models import wire_media
    row = {k: v for k, v in message.items() if k != "_protected"}
    if isinstance(row.get("content"), list):
        packed = wire_media.pack(row["content"])
        if packed is not None:
            row["content"] = packed
    return _dump(row)


def _row_from(text: str) -> dict:
    from src.models import wire_media
    row = json.loads(text)
    if isinstance(row.get("content"), list):
        whole = wire_media.unpack(row["content"])
        row["content"] = whole if whole is not None else "[an image that is no longer stored]"
    return row


# helpers' rows and transcripts: one writer, in order, off the event loop
_WRITER = ThreadPoolExecutor(1, thread_name_prefix="helper-writes")


def submit(fn: Callable, *args) -> Future:
    ctx = contextvars.copy_context()
    return _WRITER.submit(lambda: ctx.run(fn, *args))


async def _written(fn: Callable, *args) -> None:
    # a cancelled waiter does not take its write back
    await asyncio.shield(asyncio.wrap_future(submit(fn, *args)))


class NotStored(Exception):
    """The database refuses a write for good; the helper ends as failed."""


def _passes(exc: Exception) -> bool:
    """Another try can work: database locked or busy, disk full, no free connection."""
    from sqlalchemy.exc import OperationalError, TimeoutError as PoolTimeout
    return isinstance(exc, PoolTimeout) or (isinstance(exc, (OperationalError, sqlite3.OperationalError)) and any(
        word in str(getattr(exc, "orig", None) or exc).lower() for word in ("locked", "busy", "is full")))


async def _or_stop(waiting: Awaitable, stop: Optional[asyncio.Event], grace: float = 0) -> bool:
    """Wait for ``waiting``; False: Stop came first (``grace`` seconds more for a write under way)."""
    task = asyncio.ensure_future(waiting)
    if stop is None:
        await asyncio.wait({task})
        return True
    stopper = asyncio.ensure_future(stop.wait())
    try:
        await asyncio.wait({task, stopper}, return_when=asyncio.FIRST_COMPLETED)
        if not task.done() and grace:
            await asyncio.wait({task}, timeout=grace)
        return task.done()
    finally:
        stopper.cancel()
        if not task.done():
            task.add_done_callback(lambda t: t.cancelled() or t.exception())


async def stored(fn: Callable, *args, what: str, stop: Optional[asyncio.Event] = None) -> bool:
    """A write the rest relies on: tried again while the database is busy, NotStored when it refuses. False: Stop
    ended the wait."""
    delay = 1.0
    while True:
        write = asyncio.ensure_future(_written(fn, *args))
        if not await _or_stop(write, stop, grace=1.0):
            return False
        exc = write.exception()
        if exc is None:
            return True
        if not _passes(exc):
            logger.error("%s cannot be saved", what, exc_info=exc)
            raise NotStored(f"its work could not be saved ({type(getattr(exc, 'orig', None) or exc).__name__})") from exc
        logger.warning("%s not saved, trying again", what, exc_info=exc if delay == 1.0 else None)
        if stop is not None and stop.is_set():
            return False
        await _or_stop(asyncio.sleep(delay), stop)
        delay = min(delay * 2, 30.0)


def _kept(message: dict) -> dict:
    """A copy later in-place changes do not reach (texts stay shared)."""
    return {k: copy.deepcopy(v) if isinstance(v, (dict, list)) else v for k, v in message.items()}


def _same(a: dict, b: dict) -> bool:
    return a == b or ("_protected" in a or "_protected" in b) and (
        {k: v for k, v in a.items() if k != "_protected"} == {k: v for k, v in b.items() if k != "_protected"})


def _slim(result: Any) -> Any:
    """Tool result as stored with the open round; a huge one keeps its plain fields (trust flags, exit code)."""
    from src.constants import HELPER_OPEN_RESULT_MAX_CHARS
    if not isinstance(result, dict) or len(_dump(result)) <= HELPER_OPEN_RESULT_MAX_CHARS:
        return result
    return {k: v for k, v in result.items() if isinstance(v, (bool, int, float)) or v is None
            or (isinstance(v, str) and len(v) <= 500)}


class Keeper:
    """Saves one helper's run. ``checkpoint`` / ``card`` are the runner's pauses, awaited in place."""

    def __init__(self, helper_id: str, *, state: dict, persist: bool = True,
                 checkpoint: Optional[Callable[[], Awaitable[None]]] = None,
                 card: Optional[Callable[[dict], Awaitable[tuple]]] = None):
        self.id, self.state, self.persist = helper_id, state, persist
        self.checkpoint, self.card = checkpoint, card
        self.stop: Optional[asyncio.Event] = None
        self.refused = ""  # why the database does not take its work
        self.st = None
        self.known: Optional[List[dict]] = []  # messages as stored; None = not known, all are written again
        self.done = 0  # rounds that ended with their results
        self._sent: List[dict] = []
        self._sent_len = 0
        self._sig: Any = None
        self._open: Optional[dict] = None
        self.compacted: Optional[Callable[[dict], None]] = None
        # joins every commit: (row values, undo when the commit fails); second argument: it saves messages
        self.beside: Callable[[Any, bool], tuple] = lambda db, messages: ({}, lambda: None)
        self.final: List[dict] = []

    # messages

    def adopt(self) -> None:
        """A resumed run: its first request replaces what is stored, cut-off round included."""
        self.known, self._open = None, None

    def _commit(self, values: dict, change: Optional[Callable] = None) -> None:
        """One commit: messages or the open round, with the steps and the card beside them."""
        from core.database import ChatHelper
        db, undo = _db(), None
        try:
            if change is not None:
                change(db)
            beside, undo = self.beside(db, change is not None)
            db.query(ChatHelper).filter(ChatHelper.id == self.id).update({**values, **beside},
                                                                         synchronize_session=False)
            db.commit()
        except Exception:
            if undo is not None:
                undo()
            raise
        finally:
            db.close()

    def _write(self, rows: List[dict], values: dict) -> None:
        """Appends what is new in ``rows`` and closes the round they answer, together."""
        from core.database import ChatHelperMessage
        rows = [x for x in rows if isinstance(x, dict)]
        known, same = self.known or [], 0
        while same < min(len(rows), len(known)) and _same(rows[same], known[same]):
            same += 1
        if self.known is not None and same == len(rows) == len(known) and not self._open and not values:
            return
        cut, new = self.known is None or same < len(known), rows[same:]

        def change(db):
            if cut:
                db.query(ChatHelperMessage).filter(ChatHelperMessage.helper_id == self.id,
                                                   ChatHelperMessage.seq >= same).delete(synchronize_session=False)
            db.bulk_insert_mappings(ChatHelperMessage, [{"helper_id": self.id, "seq": same + i, "data": _row_text(x)}
                                                        for i, x in enumerate(new)])
        self.known = None
        self._commit({"open_round": None, **values}, change)
        self.known, self._open = known[:same] + [_kept(x) for x in new], None

    async def _save(self, rows: List[dict], values: Optional[dict] = None) -> bool:
        if not self.persist:
            return True
        try:
            await _written(self._write, list(rows), values or {})
            return True
        except Exception as exc:
            logger.warning("helper %s: messages not saved", self.id, exc_info=True)
            if not _passes(exc):
                self.refused = f"its work could not be saved ({type(getattr(exc, 'orig', None) or exc).__name__})"
            return False

    async def request(self, st, rows: List[dict]) -> None:
        """The request about to be sent."""
        self.st = st
        self._sent, self._sent_len = list(rows), len(st.messages)
        sig, values = self._state_values(st)
        if await self._save(rows, values):
            self._sig = sig
        elif self.refused:
            raise NotStored(self.refused)

    def rows(self, st) -> List[dict]:
        return self._sent + list(st.messages[self._sent_len:])

    async def settle(self, st) -> None:
        """Round done: its answer and results join the saved messages."""
        if self.st is None:
            return
        self.done += 1
        await self._save(self.rows(st))

    async def finish(self) -> None:
        """Run over: the last answer joins too, so the helper can be continued."""
        st = self.st
        if st is None:
            return
        rows = self.rows(st)
        text = str(getattr(st, "round_response", "") or "")
        if text.strip() and not (rows and rows[-1].get("role") == "assistant"):
            from src.models.reasoning_effort import replay_thinking
            row = {"role": "assistant", "content": text}
            if getattr(st, "round_reasoning", "") and replay_thinking(st.endpoint_url, st.model):
                row["reasoning_content"] = st.round_reasoning
            rows.append(row)
        self.final = rows
        await self._save(rows)

    # rights and tools

    def _state_values(self, st) -> tuple:
        """(what the saved rights are for, row values; none when nothing changed)"""
        contract = st.turn_contract
        outside = bool(st.run_security.external_untrusted_context_seen)
        sig = (contract.schema_json, contract.array, outside)
        if sig == self._sig:
            return sig, {}
        self.state["contract"], self.state["outside"] = contract_state(contract), outside
        return sig, {"run_state": _dump(self.state)}

    # the round under way

    async def _put_round(self, *, first: bool = True) -> None:
        """``first``: a call that runs next relies on it."""
        if not self.persist:
            return
        try:
            saved = await stored(self._commit, {"open_round": _dump(self._open) if self._open else None},
                                 what=f"helper {self.id}: open round", stop=self.stop)
        except NotStored as exc:
            self.refused = str(exc)
            raise
        if first and not saved:
            raise NotStored("stopped")

    async def calls(self, st) -> None:
        """The model asked for tools; nothing ran yet."""
        unmasked = getattr(st, "_round_unmasked", None)
        self._open = {
            "text": unmasked[1] if unmasked and unmasked[0] == st.round_num else st.round_response,
            "reasoning": st.round_reasoning, "native": bool(st.used_native), "round": st.round_num,
            "calls": list(st.converted_calls or []),
            "blocks": [{"tool": b.tool_type, "content": b.content, "state": "new"} for b in st.tool_blocks]}
        await self._put_round()

    async def call_state(self, index: int, state: str) -> None:
        if self._open is None or index >= len(self._open["blocks"]):
            return
        self._open["blocks"][index]["state"] = state
        await self._put_round()

    async def call_done(self, st, index: int) -> None:
        if self._open is None or index >= len(self._open["blocks"]) or len(st.tool_result_texts) <= index:
            return
        block = self._open["blocks"][index]
        record = st.tool_result_records[index] if index < len(st.tool_result_records) else {}
        block.update(state="done", out=st.tool_result_texts[index],
                     shown=st.tool_results[index] if index < len(st.tool_results) else "",
                     result=_slim(record.get("result")))
        await self._put_round(first=False)


# ── rights and tools of a run ─────────────────────────────────────────────

def contract_state(contract) -> dict:
    return {"offered": list(contract.schema_json), "array": list(contract.array) if contract.array else None,
            "inventory": sorted(contract.inventory_json or {}), "mode": contract.selection_mode,
            "capabilities": sorted(contract.capabilities)}


def incognito(run: dict) -> bool:
    ctx = run.get("client_runtime_context")
    ui = ctx.get("web_ui_state") if isinstance(ctx, dict) else None
    return bool(isinstance(ui, dict) and ui.get("incognito"))


def run_state(run: dict, *, contract, endpoint: tuple, session_id: str) -> dict:
    """What a later process needs to go on: no keys, no headers; rights sealed as the starting turn had them."""
    from src.tools.runtime.authority import active_request_authority
    policy, authority = run.get("tool_policy"), active_request_authority()
    return {
        "url": endpoint[0], "model": endpoint[1], "session_id": session_id, "workspace": run.get("workspace") or "",
        "plan_mode": bool(run.get("plan_mode")), "delegated_credential": bool(run.get("delegated_credential")),
        "thinking_mode": run.get("thinking_mode"), "reasoning_effort": run.get("reasoning_effort"),
        "disabled": sorted(run.get("disabled") or ()),
        "policy": {"disabled": sorted(policy.all_disabled_names()), "block_all": bool(policy.block_all_tool_calls),
                   "disable_mcp": bool(policy.disable_mcp), "mode": policy.mode} if policy is not None else None,
        "incognito": incognito(run),
        "outside": bool(run.get("external_untrusted")),
        "authority": authority.to_dict() if authority is not None else None,
        "contract": contract_state(contract)}


def _live_schemas() -> Dict[str, dict]:
    from src.agent.loop import _load_mcp_disabled_map
    from src.tools.schemas import FUNCTION_TOOL_SCHEMAS
    from src.tools.utils import get_mcp_manager
    out = {s["function"]["name"]: s for s in FUNCTION_TOOL_SCHEMAS}
    manager = get_mcp_manager()
    if manager:
        out.update({s["function"]["name"]: s for s in manager.get_all_openai_schemas(_load_mcp_disabled_map())
                    if isinstance(s.get("function"), dict) and s["function"].get("name")})
    return out


def rebuild_contract(saved: dict, session_id: str = ""):
    """The run's tool contract: offered definitions byte for byte. A tool gone meanwhile stays listed
    (``gone_tools`` are refused when called)."""
    from src.tools.turn_contract import TurnContract
    live = _live_schemas()
    offered = list(saved.get("offered") or [])
    names = [json.loads(s)["function"]["name"] for s in offered]
    model = saved.get("mode") == "model"
    inventory = {n: json.dumps(live[n], sort_keys=True) for n in saved.get("inventory") or [] if n in live}
    inventory.update(dict(zip(names, offered)))
    array = saved.get("array")
    contract = TurnContract(
        capabilities=frozenset(saved.get("capabilities") or ()), required=frozenset(), offered=frozenset(names),
        executable=frozenset(inventory) if model else frozenset(names), unavailable=frozenset(),
        schema_json=tuple(offered), selection_mode=saved.get("mode") or "sealed",
        inventory_json=MappingProxyType(inventory) if model else None,
        array=tuple(n for n in array if n in names) if array else None, pinned=True)
    if model:
        from src.mcp_host.chat_servers import resumed_view
        contract.set_mcp(resumed_view(session_id, names))
    return contract


def gone_tools(state: dict) -> set:
    """Built-in tools of a saved run this version has no more; an MCP tool fails by itself while its server is away."""
    from src.agent.loop import _load_mcp_disabled_map
    from src.tools.utils import get_mcp_manager
    live, manager = _live_schemas(), get_mcp_manager()
    out = {f"mcp__{sid}__{tool}" for sid, tools in _load_mcp_disabled_map().items() for tool in tools}
    listed = {s["function"]["name"] for s in (manager.get_all_openai_schemas({}) if manager else [])
              if isinstance(s.get("function"), dict) and s["function"].get("name")}
    for text in (state.get("contract") or {}).get("offered") or []:
        name = json.loads(text)["function"]["name"]
        if name not in live and (not name.startswith("mcp__") or name in listed):
            out.add(name)
    return out


# ── rights of the main turn that steers or continues it ───────────────────

def caller_rights(run: dict) -> dict:
    """What the asking turn may do, as ``resumed_run`` and ``narrow`` read it."""
    from src.constants import HELPER_ONLY_TOOLS
    from src.tools.runtime.authority import active_request_authority
    policy, authority = run.get("tool_policy"), active_request_authority()
    denied = set(run.get("disabled") or ()) | (policy.all_disabled_names() if policy is not None else set())
    return {"disabled": sorted(denied - set(HELPER_ONLY_TOOLS)), "plan_mode": bool(run.get("plan_mode")),
            "delegated_credential": bool(run.get("delegated_credential")),
            "outside": bool(run.get("external_untrusted")),
            "block_all": bool(policy is not None and policy.block_all_tool_calls),
            "disable_mcp": bool(policy is not None and policy.disable_mcp),
            "authority": authority.to_dict() if authority is not None else None}


def joined(first: Optional[dict], second: dict) -> dict:
    """Both turns' limits together."""
    if not first:
        return second
    from src.tools.runtime.authority import RequestAuthority
    both = [RequestAuthority.from_dict(a) for a in (first.get("authority"), second.get("authority")) if a]
    return {"disabled": sorted({*first["disabled"], *second["disabled"]}),
            **{k: bool(first[k] or second[k]) for k in ("plan_mode", "delegated_credential", "outside", "block_all",
                                                        "disable_mcp")},
            "authority": (both[0].intersect(both[1]) if len(both) == 2 else both[0]).to_dict() if both else None}


def _sealed(authority: Optional[dict], fresh):
    """``fresh`` cut to a saved authority."""
    from src.agent.wakeups import Continuation
    return Continuation(id="helper", kind="", trigger="", note="", origin="helper",
                        authority_json=_dump(authority or {})).seal(fresh)


def narrow(st, caller: dict, *, authority: bool = True) -> None:
    """Cut a run under way to ``caller``'s rights. tools[] stays as sent; what is off is refused when called.
    ``authority``: only in the run's own task."""
    from dataclasses import replace
    from src.constants import HELPER_ONLY_TOOLS
    from src.tools.runtime.authority import active_request_authority, replace_active_authority, with_run_tool
    from src.trust.policy import ToolPolicy
    from src.trust.security import chat_mode_disabled_tools, delegated_credential_blocked_tools, is_ask, plan_mode_markers
    denied = set(caller["disabled"])
    if caller["plan_mode"]:
        denied |= chat_mode_disabled_tools()
    if caller["delegated_credential"]:
        denied |= delegated_credential_blocked_tools()
    denied -= set(HELPER_ONLY_TOOLS)
    for attr in ("disabled_tools", "_caller_disabled_tools", "_hard_blocked_tools", "_model_runtime_denials"):
        have = getattr(st, attr, None)
        if have is not None:
            setattr(st, attr, set(have) | denied)
    policy = st.tool_policy or ToolPolicy()
    st.tool_policy = policy = replace(
        policy, disabled_tools=frozenset(set(policy.disabled_tools) | denied),
        block_all_tool_calls=policy.block_all_tool_calls or caller["block_all"],
        disable_mcp=policy.disable_mcp or caller["disable_mcp"])
    st.plan_mode = bool(st.plan_mode or caller["plan_mode"])
    st.delegated_credential = bool(st.delegated_credential or caller["delegated_credential"])
    security = st.run_security
    security.plan_mode = bool(st.plan_mode or plan_mode_markers(st.disabled_tools))
    security.ask_only = bool(security.ask_only or is_ask(st.disabled_tools))
    security.delegated_credential = st.delegated_credential
    if security.plan_mode or security.delegated_credential:
        security.approval_gate_bypassed = False
    if caller["outside"] and not security.taint_seen:
        security.note_chat_outside("main agent message", firsthand=False)
    if st.turn_contract is not None:
        st.turn_contract.pin()
    current = active_request_authority() if authority else None
    if current is None:
        return
    cut = (_sealed(caller["authority"], current) if caller.get("authority") else current).restrict(policy, denied)
    # jobs and processes it started itself stay its own
    cut = replace(cut, process_resources=current.process_resources, job_resources=current.job_resources)
    for own in HELPER_ONLY_TOOLS:
        cut = with_run_tool(cut, own)
    replace_active_authority(cut)


def resumed_run(state: dict, owner: Any) -> Tuple[dict, Any]:
    """(run, authority) of a resumed helper: what it had, cut to what the owner's chat may do now and, continued by
    the main agent, to what that turn may do (``state["caller"]``)."""
    from src.tools.runtime.authority import create_request_authority
    from src.trust.policy import ToolPolicy
    from src.trust.security import blocked_tools_for_owner, run_denied_tools
    denied = set(state.get("disabled") or ()) | run_denied_tools(owner) | set(blocked_tools_for_owner(owner))
    denied |= gone_tools(state)
    caller = state.get("caller") or {}
    denied |= set(caller.get("disabled") or ())
    saved = state.get("policy") or {}
    policy = ToolPolicy(disabled_tools=frozenset(denied | set(saved.get("disabled") or ())),
                        mode=saved.get("mode") or "normal",
                        block_all_tool_calls=bool(saved.get("block_all") or caller.get("block_all")),
                        disable_mcp=bool(saved.get("disable_mcp") or caller.get("disable_mcp")))
    fresh = create_request_authority(owner=owner, session_id=state.get("session_id"),
                                     workspace=state.get("workspace"), policy=policy)
    either = {k: bool(state.get(k) or caller.get(k)) for k in ("plan_mode", "delegated_credential", "outside")}
    run = {"disabled": denied, "tool_policy": policy, "workspace": state.get("workspace") or None,
           "plan_mode": either["plan_mode"], "delegated_credential": either["delegated_credential"],
           "external_untrusted": either["outside"], "review_source": "chat",
           "thinking_mode": state.get("thinking_mode"), "reasoning_effort": state.get("reasoning_effort")}
    authority = _sealed(state.get("authority"), fresh)
    return run, _sealed(caller["authority"], authority) if caller.get("authority") else authority


# ── reading back ──────────────────────────────────────────────────────────

def saved(helper_id: str) -> bool:
    """The helper's rights (and messages, once it sent any) are saved, so it can go on where it was."""
    from core.database import ChatHelper
    db = _db()
    try:
        return bool(db.query(ChatHelper.run_state).filter(ChatHelper.id == helper_id).scalar())
    finally:
        db.close()


def load(helper_id: str) -> Tuple[Optional[dict], List[dict]]:
    """(run state, messages) with the cut-off round answered; no messages: it never got to its first step.
    (None, []) when nothing is saved."""
    from core.database import ChatHelper, ChatHelperMessage
    db = _db()
    try:
        row = db.query(ChatHelper.run_state, ChatHelper.open_round).filter(ChatHelper.id == helper_id).first()
        texts = [r[0] for r in db.query(ChatHelperMessage.data).filter(
            ChatHelperMessage.helper_id == helper_id).order_by(ChatHelperMessage.seq)]
    finally:
        db.close()
    state = loads_or(row[0], None) if row else None
    if not state:
        return None, []
    rows = [_row_from(t) for t in texts]
    cut = loads_or(row[1], None)
    if cut:
        _answer_cut_round(rows, cut, state)
    return state, rows


def _answer_cut_round(rows: List[dict], cut: dict, state: dict) -> None:
    from src.agent.loop_results import _append_tool_results
    from src.models.reasoning_effort import is_ninfer_route, replay_thinking
    lost = {"running": MAY_HAVE_RUN, "card": CARD_LOST}
    texts, shown, records = [], [], []
    for b in cut.get("blocks") or []:
        done = b.get("state") == "done"
        text = b.get("out") if done else lost.get(b.get("state"), NOT_RUN)
        if not done and b.get("tool") == "ask_main" and b.get("state") == "running":
            text = ASK_CUT
        texts.append(text)
        shown.append(b.get("shown") if done else f"{b.get('tool')}: {text}")
        records.append({"tool_name": b.get("tool"), "content": b.get("content"),
                        "result": b.get("result") if done else {"error": text, "exit_code": 1}})
    url, model = state.get("url"), state.get("model")
    _append_tool_results(rows, cut.get("text") or "", cut.get("calls") or [], shown, texts, bool(cut.get("native")),
                         int(cut.get("round") or 1), round_reasoning=cut.get("reasoning") or "",
                         tool_result_records=records, ninfer_route=is_ninfer_route(url, model),
                         keep_thinking=replay_thinking(url, model))


def cut_calls(helper_id: str) -> List[str]:
    """Tools of calls that were running when the process ended."""
    from core.database import ChatHelper
    db = _db()
    try:
        cut = loads_or(db.query(ChatHelper.open_round).filter(ChatHelper.id == helper_id).scalar(), None)
    finally:
        db.close()
    return [str(b.get("tool")) for b in (cut or {}).get("blocks") or []
            if b.get("state") == "running" and b.get("tool") != "ask_main"]


# ── transcript steps ──────────────────────────────────────────────────────

def save_steps(db, helper_id: str, steps: List[dict]) -> None:
    """New and changed steps, in the caller's commit."""
    from core.database import ChatHelperStep
    if not steps:
        return
    have = {r[0] for r in db.query(ChatHelperStep.n).filter(
        ChatHelperStep.helper_id == helper_id, ChatHelperStep.n >= min(int(s["n"]) for s in steps))}
    for s in steps:
        values = {"helper_id": helper_id, "n": int(s["n"]), "data": _dump(s)}
        if values["n"] in have:
            db.query(ChatHelperStep).filter(ChatHelperStep.helper_id == helper_id,
                                            ChatHelperStep.n == values["n"]).update({"data": values["data"]})
        else:
            db.add(ChatHelperStep(**values))


def load_steps(helper_id: str, *, before: Optional[int] = None, limit: Optional[int] = None) -> List[dict]:
    """Newest ``limit`` steps (older than ``before``), oldest first."""
    from core.database import ChatHelperStep
    from src.constants import HELPER_STEPS_PAGE
    db = _db()
    try:
        q = db.query(ChatHelperStep.data).filter(ChatHelperStep.helper_id == helper_id)
        if before is not None:
            q = q.filter(ChatHelperStep.n < int(before))
        rows = q.order_by(ChatHelperStep.n.desc()).limit(int(limit or HELPER_STEPS_PAGE)).all()
    finally:
        db.close()
    return [json.loads(r[0]) for r in reversed(rows)]


def last_step(helper_id: str) -> int:
    from core.database import ChatHelperStep
    from sqlalchemy import func
    db = _db()
    try:
        return int(db.query(func.max(ChatHelperStep.n)).filter(ChatHelperStep.helper_id == helper_id).scalar() or 0)
    finally:
        db.close()


# ── keeping it small ──────────────────────────────────────────────────────

def prune_steps(days: Optional[int] = None) -> int:
    """Drop the transcript of helpers that ended long ago (row, last steps and result stay)."""
    from core.database import ChatHelper, ChatHelperStep
    from src.constants import HELPER_STEPS_KEEP_DAYS
    cut = datetime.now(timezone.utc).replace(tzinfo=None) - timedelta(days=days or HELPER_STEPS_KEEP_DAYS)
    db = _db()
    try:
        ended = db.query(ChatHelper.id).filter(ChatHelper.finished_at < cut)
        n = db.query(ChatHelperStep).filter(ChatHelperStep.helper_id.in_(ended)).delete(synchronize_session=False)
        db.commit()
        return int(n or 0)
    finally:
        db.close()


def prune(days: Optional[int] = None) -> int:
    """Drop saved messages of helpers that ended long ago (transcript and result stay)."""
    from core.database import ChatHelper, ChatHelperMessage
    from src.constants import HELPER_MESSAGES_KEEP_DAYS
    from src.models import wire_media
    cut = datetime.now(timezone.utc).replace(tzinfo=None) - timedelta(days=days or HELPER_MESSAGES_KEEP_DAYS)
    db = _db()
    try:
        ids = [r[0] for r in db.query(ChatHelper.id).filter(ChatHelper.finished_at < cut,
                                                            ChatHelper.run_state.isnot(None))]
        images = wire_media.helper_digests(db, ids)
        n = 0
        for hid in ids:
            n += db.query(ChatHelperMessage).filter(ChatHelperMessage.helper_id == hid).delete(
                synchronize_session=False)
            db.query(ChatHelper).filter(ChatHelper.id == hid).update({"run_state": None, "open_round": None},
                                                                     synchronize_session=False)
        db.commit()
    finally:
        db.close()
    wire_media.purge_unreferenced(images)
    return n


def clean_context() -> contextvars.Context:
    """Context of a resumed run: nothing inherited from the turn or request that resumed it."""
    return contextvars.Context()
