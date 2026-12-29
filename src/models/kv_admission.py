"""Wait instead of evicting a warm chat's model cache (local NInfer / llama.cpp).

A local server reserves prompt + output cap in one shared KV pool for every admitted request and
evicts retained chat caches to make room; an evicted chat re-reads its whole prompt next round.
Before a request goes to such a server Outis checks that it fits next to the caches of chats that
are mid-turn (hot) or just finished one (warm, ``KV_WARM_GRACE_SECONDS``) and rank ahead of it.
If not, it waits.

Rank (lower first): a foreground turn's calls (by turn start), then an automation turn's calls
and foreground calls outside a turn, then background side work (by arrival); FIFO among equals.
A waiter never overtakes a better-ranked waiter. The wait ends when it fits, after the host option
``cache_wait_max_seconds``, or on "Run anyway" (accepts the eviction). Host option ``cache_wait``
off = no waiting (both on the host's Server tab in the Models window). Pool size: NInfer = the model's
``kv_tokens`` from its newest start / load record (else its window); others = host option ``kv_pool_tokens``,
else llama.cpp's window per slot x slots. NInfer ``kv_lease_growth`` (per model): a request leases prompt +
``KV_LEASE_GROWTH_STEP_TOKENS`` and grows per round, so it books that, not prompt + output cap.
NInfer bookkeeping is per (host, model): a router swap frees the other model's pool.
In-process state, one event loop; never raises into the model call.
"""
from __future__ import annotations

import asyncio
import contextvars
import itertools
import logging
import time
from contextlib import asynccontextmanager, contextmanager
from dataclasses import dataclass, field
from typing import Any, Dict, List, Optional, Tuple

from src import constants as C
from core import hooks
from src.models import conversation

logger = logging.getLogger(__name__)

_SEQ = itertools.count(1)


@dataclass
class _Turn:
    foreground: bool
    started: float
    seq: int
    depth: int = 1
    ended: Optional[float] = None


@dataclass
class _Req:
    owner: Optional[str]
    workload: str
    need: int
    prompt: int
    purpose: str
    arrived: float
    seq: int
    run_anyway: bool = False
    tokens: Optional[int] = None
    lease: bool = False


@dataclass
class _Endpoint:
    inflight: Dict[int, _Req] = field(default_factory=dict)
    resident: Dict[str, int] = field(default_factory=dict)
    waiters: List[_Req] = field(default_factory=list)
    event: Optional[asyncio.Event] = None
    loop: Any = None


_TURNS: Dict[str, _Turn] = {}
_WAITED_ON: Dict[str, int] = {}
_ENDPOINTS: Dict[str, _Endpoint] = {}


def open_turn(owner: Optional[str], workload: str = "foreground") -> Optional[str]:
    """A chat's agent turn starts: its cache is hot until ``close_turn``."""
    if not owner:
        return None
    owner = str(owner)
    foreground = str(workload or "").lower() != "background"
    turn = _live_turn(owner, time.monotonic())
    if turn is not None and turn.foreground and not foreground:
        # background run on the chat (Lookout review): never re-heats or prolongs its foreground turn; its
        # calls wait behind newer foreground turns, so a held turn would block them (circular wait)
        return None
    if turn is not None and turn.ended is None:
        turn.depth += 1
        turn.foreground = turn.foreground or foreground
    elif turn is not None:
        turn.ended, turn.depth, turn.foreground = None, 1, foreground
    else:
        _TURNS[owner] = _Turn(foreground=foreground, started=time.monotonic(), seq=next(_SEQ))
    return owner


@contextmanager
def waits_for_agents(chat: Optional[str]):
    """The chat's turn stands still until agents inside it finish: they may go even where both caches can't fit
    (waiting for the chat's turn to end would be a circle)."""
    key = str(chat or "")
    _WAITED_ON[key] = _WAITED_ON.get(key, 0) + 1
    _wake_all()
    try:
        yield
    finally:
        _WAITED_ON[key] -= 1
        if _WAITED_ON[key] <= 0:
            _WAITED_ON.pop(key, None)


def _blocks_its_chat(owner: str, req: _Req) -> bool:
    return bool(req.owner) and req.owner != owner and owner in _WAITED_ON and conversation.chat_of(req.owner) == owner


def close_turn(owner: Optional[str]) -> None:
    turn = _TURNS.get(str(owner or ""))
    if turn is None or turn.ended is not None:
        return
    turn.depth -= 1
    if turn.depth <= 0:
        turn.ended = time.monotonic()
        _wake_all()


def pause_turn(owner: Optional[str]) -> bool:
    """``close_turn`` for an agent that waits; says whether it was a foreground turn."""
    turn = _TURNS.get(str(owner or ""))
    close_turn(owner)
    return bool(turn and turn.foreground)


def drop_turn(owner: Optional[str]) -> None:
    """The agent is done: its cache is not kept warm for a next turn."""
    if _TURNS.pop(str(owner or ""), None) is None:
        return
    for ep in _ENDPOINTS.values():
        ep.resident.pop(str(owner), None)
    _wake_all()


def _need(url: str, model: str, cap_url: str, messages, tools, max_tokens, *,
          unseen: int = 0) -> Tuple[int, int, bool, str]:
    """(tokens the server must have free, prompt tokens, output grows by lease, purpose) of an agent request.
    ``unseen``: prompt tokens not in ``messages`` yet."""
    from src.models import output_cap
    from src.models.generation_budget import estimate_request_tokens
    lease = _is_ninfer(cap_url, model) and bool(_engine_facts(url, model).get("kv_lease_growth"))
    purpose = output_cap.current_purpose(stream=True)
    cap = output_cap.resolve(cap_url, model, messages, tools, max_tokens, purpose=purpose)
    prompt = int(estimate_request_tokens(messages, tools)) + unseen
    out = cap or C.KV_ADMISSION_UNKNOWN_OUTPUT
    return int(prompt + (min(out, C.KV_LEASE_GROWTH_STEP_TOKENS) if lease else out)), prompt, lease, purpose


def need_tokens(url: str, model: str, messages: List[Dict[str, Any]], tools: Optional[List[Dict]] = None, *,
                max_tokens: int = 0, unseen: int = 0) -> int:
    """What ``admit`` will ask for a conversation that has not started yet."""
    return _need(url, model, url, messages, tools, max_tokens, unseen=unseen)[0]


async def usable_tokens(url: str, model: str) -> Optional[int]:
    """The pool less its safety part, None = unknown."""
    pool = await pool_tokens(url, model)
    return pool - int(pool * C.KV_ADMISSION_SAFETY_FRACTION) if pool > 0 else None


def longest_wait(url: str) -> float:
    """Seconds a request of this host waits for room at most; 0 = it does not wait."""
    on, seconds = _wait_options(url)
    return seconds if on else 0.0


async def free_tokens(url: str, model: str, owners: Dict[str, int]) -> Optional[int]:
    """Pool left beside the caches of running turns; one of ``owners`` not booked yet counts with its value.
    None = pool unknown."""
    limit = await usable_tokens(url, model)
    if limit is None:
        return None
    now = time.monotonic()
    ep = _ENDPOINTS.get(_endpoint_key(url, model, _is_ninfer(url, model)))
    booked = {o: t for o, t in list(ep.resident.items() if ep else ()) if _live_turn(o, now) is not None}
    used = sum(booked.values()) + sum(n for o, n in owners.items() if o and str(o) not in booked)
    return limit - used


def _live_turn(owner: Optional[str], now: float) -> Optional[_Turn]:
    turn = _TURNS.get(str(owner or "")) if owner else None
    if turn is None:
        return None
    if turn.ended is not None and now - turn.ended > C.KV_WARM_GRACE_SECONDS:
        _TURNS.pop(str(owner), None)
        for ep in _ENDPOINTS.values():
            ep.resident.pop(str(owner), None)
        return None
    return turn


def _turn_rank(turn: _Turn) -> Tuple[int, float, int]:
    return (0 if turn.foreground else 1, turn.started, turn.seq)


def _rank(req: _Req, now: float) -> Tuple[int, float, int]:
    turn = _live_turn(req.owner, now)
    background = req.workload == "background"
    if turn is not None and not (background and turn.foreground):
        return _turn_rank(turn)
    return (2 if background else 1, req.arrived, req.seq)


def _endpoint_key(url: str, model: str = "", ninfer: bool = False) -> str:
    from src.models.llm.gate import _local_model_gate_key
    key = _local_model_gate_key(url)
    return f"{key}#{str(model or '').split('/')[-1]}" if ninfer and model else key


def _is_ninfer(url: str, model: str) -> bool:
    try:
        from src.models.llm.request_shape import _is_ninfer as check
        return bool(check(url, model))
    except Exception:
        return False


def _engine_facts(url: str, model: str) -> Dict[str, Any]:
    """NInfer {kv_tokens, kv_lease_growth} of ``model`` from the host's last profile view."""
    try:
        from src.models.hosts import engine_kv_facts_for_url
        return engine_kv_facts_for_url(url, model) or {}
    except Exception:
        logger.debug("engine kv facts unknown", exc_info=True)
        return {}


async def pool_tokens(url: str, model: str = "", probe_url: Optional[str] = None) -> int:
    """KV pool size of the server behind ``url``; 0 = unknown (no waiting). No extra request.
    NInfer: the model's measured ``kv_tokens`` (kv_capacity 0 sizes the pool from free VRAM), else
    its cached window (a host's kv_pool_tokens is ignored, its Server tab hides it). Others: the host
    option, else llama.cpp's window per slot x slots from the gate's /slots probe."""
    try:
        ninfer = _is_ninfer(url, model)
        if ninfer:
            measured = _engine_facts(probe_url or url, model).get("kv_tokens")
            if measured:
                return int(measured)
        else:
            from src.models.hosts import host_option_for_url
            set_pool = await asyncio.to_thread(host_option_for_url, url, "kv_pool_tokens")
            if set_pool:
                return int(set_pool)
        from src.models.context import cached_context_length
        window = int(cached_context_length(url, model) or 0)
        if window <= 0:
            return 0
        if ninfer:
            # a restarted server's own report wins over a remembered window
            from src.models.hosts import cached_model_context_for_url
            live = cached_model_context_for_url(probe_url or url, model) or cached_model_context_for_url(url, model)
            return min(window, live) if live else window
        probes = hooks.run("kv.probe_slots", probe_url or url, model)
        info = (await probes[0]) if probes else {}
        if not str(info.get("source") or "").startswith("llama.cpp"):
            return 0
        return window * max(1, int(info.get("total") or 1))
    except Exception:
        logger.debug("kv pool unknown", exc_info=True)
        return 0


def _wait_options(url: str) -> Tuple[bool, float]:
    """(waiting on, longest wait s) of the host serving ``url``; defaults when unknown."""
    try:
        from src.models.hosts import host_option_for_url
        on = host_option_for_url(url, "cache_wait")
        seconds = host_option_for_url(url, "cache_wait_max_seconds")
        return on is None or bool(on), float(seconds or C.KV_ADMISSION_MAX_WAIT_DEFAULT)
    except Exception:
        return True, float(C.KV_ADMISSION_MAX_WAIT_DEFAULT)


def _agent_round(req: _Req) -> bool:
    """A chat's own agent round (replaces its cache); side work of the chat (Lookout, reviewer) is not."""
    return (req.workload != "background"
            and req.purpose.split(":", 1)[0] in C.LOCAL_OUTPUT_CAP_AGENT_PURPOSES)


def _replaces_cache(req: _Req) -> bool:
    """The chat's compaction: its prompt restarts after it anyway."""
    return req.purpose.split(":", 1)[0] == C.MODEL_PURPOSE_COMPACTION


def _check(ep: _Endpoint, req: _Req, pool: int, now: float) -> Tuple[bool, Optional[str]]:
    """(may go now, chat whose cache it waits for)."""
    rank = _rank(req, now)
    for other in ep.waiters:
        if other is not req and not other.run_anyway and _rank(other, now) < rank:
            return False, other.owner
    limit = pool - int(pool * C.KV_ADMISSION_SAFETY_FRACTION)
    # a chat's round in flight holds its need; its booking would count it twice
    running = {r.owner for r in ep.inflight.values() if r.owner and _agent_round(r)}
    used, holder, holder_rank = 0, None, None
    for r in ep.inflight.values():
        used += r.need
        if holder is None:
            holder = r.owner
    for owner, tokens in list(ep.resident.items()):
        if owner in running:
            continue
        turn = _live_turn(owner, now)
        if turn is None:
            continue
        if owner == req.owner:
            # own side work keeps the chat's cache too; an in-turn call the turn waits on goes when it could
            # never fit beside it (no deadlock)
            if (_agent_round(req) or _replaces_cache(req)
                    or (req.workload != "background" and tokens + req.need > limit)):
                continue
            used += tokens
            if holder_rank is None:
                holder, holder_rank = owner, _turn_rank(turn)
            continue
        if tokens + req.need > limit and _blocks_its_chat(owner, req):
            continue
        orank = _turn_rank(turn)
        if orank < rank:
            used += tokens
            if holder_rank is None or orank < holder_rank:
                holder, holder_rank = owner, orank
    if used == 0 or req.need + used <= limit:
        return True, None
    return False, holder


def _wake(ep: _Endpoint) -> None:
    if ep.event is not None:
        ep.event.set()


def _wake_all() -> None:
    for ep in _ENDPOINTS.values():
        _wake(ep)


def run_anyway(owner: Optional[str]) -> int:
    """Release ``owner``'s waiting requests now (may evict another chat's cache). Count released."""
    count = 0
    for ep in _ENDPOINTS.values():
        for req in ep.waiters:
            if req.owner and conversation.chat_of(req.owner) == str(owner or "") and not req.run_anyway:
                req.run_anyway = True
                count += 1
        if count:
            _wake(ep)
    return count


def waiting(owner: Optional[str]) -> bool:
    return any(conversation.chat_of(r.owner) == str(owner or "") and not r.run_anyway
               for ep in _ENDPOINTS.values() for r in ep.waiters)


def _status_wait(req: _Req, holder: Optional[str]) -> bool:
    return any(hooks.run("kv.cache_wait", conversation.chat_of(req.owner) or None, conversation.chat_of(holder) or None))


def _status_clear() -> None:
    hooks.run("kv.cache_wait_clear")


class WouldWait(Exception):
    """The request would queue for the pool and its caller asked not to."""


_NO_WAIT: contextvars.ContextVar[bool] = contextvars.ContextVar("outis_kv_no_wait", default=False)


@contextmanager
def no_wait():
    """Model calls in this block go now or raise ``WouldWait``."""
    token = _NO_WAIT.set(True)
    try:
        yield
    finally:
        _NO_WAIT.reset(token)


@asynccontextmanager
async def admit(url: str, model: str, messages: List[Dict[str, Any]], tools: Optional[List[Dict]] = None,
                max_tokens=None, *, session_id: Optional[str] = None, workload: str = "foreground",
                cap_url: Optional[str] = None):
    """Hold a request until it fits the server's KV pool next to warm chats' caches.

    ``url`` = the request URL (pool, endpoint); ``cap_url`` = the caller's URL for the output cap.
    """
    req = None
    ep = None
    try:
        req, ep = await _wait(url, model, messages, tools, max_tokens, session_id, workload, cap_url or url)
    except (asyncio.CancelledError, WouldWait):
        raise
    except Exception:
        logger.warning("kv admission skipped", exc_info=True)
    if req is None or ep is None:
        yield None
        return
    rid = req.seq
    ep.inflight[rid] = req
    try:
        yield req
    finally:
        ep.inflight.pop(rid, None)
        _note_resident(ep, req)
        _wake(ep)


_BOUND_OWNER: contextvars.ContextVar[Optional[str]] = contextvars.ContextVar("outis_kv_owner", default=None)


def bind_owner(owner: Optional[str]) -> contextvars.Token:
    """Calls of this task (and its children) belong to chat ``owner`` (work outside its turn)."""
    return _BOUND_OWNER.set(str(owner) if owner else None)


def unbind_owner(token: contextvars.Token) -> None:
    _BOUND_OWNER.reset(token)


def _owner(session_id: Optional[str]) -> Optional[str]:
    if conversation.current() or session_id:
        return conversation.resolve(session_id)
    if _BOUND_OWNER.get():
        return _BOUND_OWNER.get()
    found = [s for s in hooks.run("kv.current_session") if s]
    return found[0] if found else None


async def _wait(url, model, messages, tools, max_tokens, session_id, workload, cap_url):
    from src.models.llm.hosts import _is_managed_stream_endpoint
    if not url or not _is_managed_stream_endpoint(url):
        return None, None
    enabled, max_wait = await asyncio.to_thread(_wait_options, cap_url)
    if not enabled:
        return None, None
    pool = await pool_tokens(cap_url, model, url)
    if pool <= 0:
        return None, None
    ninfer = _is_ninfer(cap_url, model)
    need, prompt, lease, purpose = _need(url, model, cap_url, messages, tools, max_tokens)
    now = time.monotonic()
    req = _Req(owner=_owner(session_id), workload="background" if str(workload).lower() == "background"
               else "foreground", need=need, prompt=prompt, purpose=purpose, arrived=now, seq=next(_SEQ),
               lease=lease)
    ep = _ENDPOINTS.setdefault(_endpoint_key(url, model, ninfer), _Endpoint())
    loop = asyncio.get_running_loop()
    if ep.event is None or ep.loop is not loop:
        ep.event, ep.loop = asyncio.Event(), loop
    ok, holder = _check(ep, req, pool, now)
    if ok:
        return req, ep
    if _NO_WAIT.get():
        raise WouldWait(f"the model's cache pool is taken by {holder or 'another request'}")
    ep.waiters.append(req)
    logger.info("[kv-admission] %s (%s, %s) waits: need=%s pool=%s holder=%s", req.owner or "-", req.purpose,
                req.workload, req.need, pool, holder or "-")
    started_wall, started = time.time(), time.monotonic()
    deadline = started + max(1.0, max_wait)
    shown = _status_wait(req, holder)
    outcome = "fits"
    try:
        while True:
            ep.event.clear()
            now = time.monotonic()
            if req.run_anyway:
                outcome = "run_anyway"
                break
            ok, blocker = _check(ep, req, pool, now)
            if ok:
                break
            if now >= deadline:
                outcome = "max_wait"
                break
            if blocker != holder:
                holder = blocker
                shown = _status_wait(req, holder) or shown
            try:
                await asyncio.wait_for(ep.event.wait(), min(C.KV_ADMISSION_POLL_SECONDS, deadline - now))
            except asyncio.TimeoutError:
                pass
    finally:
        if req in ep.waiters:
            ep.waiters.remove(req)
        _wake(ep)
        if shown:
            _status_clear()
    waited = time.monotonic() - started
    logger.info("[kv-admission] waited %.1fs (%s) need=%s pool=%s holder=%s", waited, outcome,
                req.need, pool, holder or "-")
    _ledger_wait(req, holder, started_wall, waited, outcome)
    return req, ep


def _ledger_wait(req: _Req, holder: Optional[str], start: float, waited: float, outcome: str) -> None:
    try:
        from src.models import time_ledger
        time_ledger.record_wait(f"keeping {conversation.chat_of(holder) or 'a chat'} cache", start, waited,
                                chat_id=conversation.chat_of(req.owner) or None,
                                outcome="ok" if outcome == "fits" else outcome)
        span = time_ledger.current_call()
        if span is not None:
            span.wait_s += max(0.0, waited)
    except Exception:
        logger.debug("cache wait not recorded", exc_info=True)


def _note_resident(ep: _Endpoint, req: _Req) -> None:
    """Booking for the chat's next round: this round's prompt + output (cached) + growth + output cap
    (the server reserves prompt + cap on admission); with lease growth, cached + one growth step."""
    if not req.owner or not _agent_round(req):
        return
    if _live_turn(req.owner, time.monotonic()) is None:
        return
    tokens = req.tokens
    if tokens is None:
        try:
            from src.models import time_ledger
            span = time_ledger.current_call()
            if span is not None and span.tok_in is not None:
                tokens = int(span.tok_in) + int(span.tok_out or 0)
        except Exception:
            tokens = None
    cached = int(tokens if tokens is not None else req.prompt)
    if req.lease:
        ep.resident[req.owner] = cached + C.KV_LEASE_GROWTH_STEP_TOKENS
        return
    ep.resident[req.owner] = cached + max(0, req.need - req.prompt) + C.KV_ADMISSION_GROWTH_TOKENS


def reset() -> None:
    """Tests: forget turns, endpoints and pool sizes."""
    _TURNS.clear()
    _WAITED_ON.clear()
    _ENDPOINTS.clear()
