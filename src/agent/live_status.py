"""Live model phrase for the chat status line (``turn_status``); called via turn_status.

Sources, cheapest first: the local gate's holders (time ledger), NInfer's own stream
(start chunk before admission, ``prompt_progress``, ``timings`` per token), busy retries,
and only while a request waits for a lane one shared ``/slots`` poller per host.
Never raises into the model call.
"""
from __future__ import annotations

import asyncio
import logging
import time
from typing import Any, Dict, List, Optional

from src import constants as C
from src.agent import turn_status
from src.models import time_ledger

logger = logging.getLogger(__name__)

_CALL_STATES = ("server_queue", "prefill", "writing")


def tokens(n: Any) -> str:
    """950 -> "950", 1234 -> "1.2k", 43210 -> "43k"."""
    try:
        n = max(0, int(n))
    except (TypeError, ValueError):
        return "0"
    if n < 1000:
        return str(n)
    if n < 10000:
        return f"{n / 1000:.1f}".rstrip("0").rstrip(".") + "k"
    return f"{round(n / 1000)}k"


def holder_words(purposes: List[str]) -> str:
    """Time-ledger purposes -> "Lookout, another chat"."""
    words: List[str] = []
    for purpose in purposes or []:
        key = str(purpose or "")
        word = (C.MODEL_PURPOSE_HOLDER_WORDS.get(key)
                or C.MODEL_PURPOSE_HOLDER_WORDS.get(key.split(":", 1)[0]) or "background work")
        if word not in words:
            words.append(word)
    return ", ".join(words[:C.AGENT_TIME_HELD_BY_MAX])


def _purpose() -> str:
    span = time_ledger.current_call()
    return str(getattr(span, "purpose", "") or "") if span is not None else ""


def _shown(purpose: str) -> bool:
    """Turn's own calls and named side jobs; background work bound by inheritance is not."""
    return (not purpose or purpose in C.MODEL_PURPOSES_FOREGROUND
            or purpose in C.MODEL_PURPOSE_STATUS_WORDS)


def shows_output() -> bool:
    """A stream of the current call writes live tok/s on a turn's line (NInfer ``timings_per_token``)."""
    return _shown(_purpose()) and bool(turn_status.current_session())


def _with_purpose(purpose: str, phrase: str) -> str:
    words = C.MODEL_PURPOSE_STATUS_WORDS.get(purpose, "")
    return f"{words} · {phrase[:1].lower()}{phrase[1:]}" if words else phrase


def _holders(url: str) -> str:
    try:
        return holder_words(time_ledger.running_purposes(url, exclude=time_ledger.current_call()))
    except Exception:
        return ""


def gate_wait(url: str, fallback: str = "") -> None:
    """Queued on Outis' local model gate."""
    purpose = _purpose()
    if not turn_status.current_session() or not _shown(purpose):
        return
    who = _holders(url) or fallback
    label = f"Waiting for the model (in use by {who})" if who else "Waiting for the model"
    detail = "Outis sends one call at a time to this model server; this one goes next."
    turn_status.note("queued", _with_purpose(purpose, label), detail)


def cache_wait(owner: Optional[str], holder: Optional[str]) -> bool:
    """KV admission wait (keeps another chat's cache); True when shown on the line."""
    purpose = _purpose()
    sid = turn_status.current_session()
    if not sid or (owner and str(owner) != sid) or not _shown(purpose):
        return False
    detail = ("The model server's memory is full with another chat's cache (a chat in the middle of its turn). "
              "Sending now would push that cache out, so that chat would read its whole prompt again. "
              "Run anyway sends it now.")
    turn_status.note("cache_wait", _with_purpose(purpose, "Waiting for the model (keeping a chat's cache)"),
                     detail, action="run_anyway")
    return True


def retry(wait: float, status: Any, attempt: int) -> None:
    """Busy-host backoff before a resend."""
    purpose = _purpose()
    if not turn_status.current_session() or not _shown(purpose):
        return
    why = {429: "server busy", 503: "server busy"}.get(int(status or 0), f"HTTP {status}")
    label = _with_purpose(purpose, f"Retrying ({why})")
    detail = (f"The model server answered HTTP {status} before any output; "
              f"resend {attempt + 1} after {wait:.0f} s.")
    turn_status.note("retry", label, detail, retry_in=round(max(0.0, float(wait)), 1))


class StreamPhase:
    """One NInfer stream request: queued -> prompt -> writing on the turn's line."""

    def __init__(self, url: str):
        self.url = url
        self.purpose = _purpose()
        self.sid = turn_status.current_session() if _shown(self.purpose) else None
        self.started = False
        self.admitted = False
        self.wait_since = 0.0
        self.total = self.cache = 0
        self.prompt_read = False
        self.span = time_ledger.current_call()

    def line(self) -> None:
        if self.started or not self.sid:
            return
        self.started = True
        self.wait_since = time.monotonic()
        _watch(self)

    def progress(self, pp: Dict[str, Any]) -> None:
        if not self.sid:
            return
        try:
            total = int(pp.get("total") or 0)
            cache = int(pp.get("cache") or 0)
            processed = int(pp.get("processed") or 0)
            ms = float(pp.get("time_ms") or 0)
        except (TypeError, ValueError):
            return
        if total <= 0:
            return
        self._admit()
        self.total, self.cache = total, cache
        todo = max(0, total - cache)
        done = max(0, min(todo, processed - cache))
        if todo == 0:
            label = f"Reading the prompt: all {tokens(total)} tokens cached"
            pct = 100
        else:
            pct = max(0, min(100, int(done * 100 / todo)))
            label = f"Reading the prompt {pct}% ({tokens(done)} of {tokens(todo)} tokens, {tokens(cache)} cached)"
        detail = f"{tokens(total)} tokens in the prompt, {tokens(cache)} reused from the cache"
        if done > 0 and ms > 0:
            rate = done / (ms / 1000)
            left = (todo - done) / rate if rate > 0 else 0
            detail += f"; {rate:,.0f} tok/s" + (f", about {left:.0f} s left" if left >= 1 else "")
        turn_status.note_for(self.sid, "prefill", _with_purpose(self.purpose, label), detail, percent=pct)

    def output(self, timings: Any, thinking: bool) -> None:
        """Delta with NInfer per-token ``timings``."""
        if not self.sid or not isinstance(timings, dict):
            return
        self._admit()
        n = timings.get("predicted_n")
        rate = timings.get("predicted_per_second")
        if not isinstance(n, (int, float)) or isinstance(n, bool):
            return
        parts = ["Thinking" if thinking else "Writing"]
        if isinstance(rate, (int, float)) and rate > 0:
            parts.append(f"{rate:.0f} tok/s")
        parts.append(f"{tokens(n)} token{'' if n == 1 else 's'}")
        detail = ""
        cache_n, prompt_n, prompt_ms = timings.get("cache_n"), timings.get("prompt_n"), timings.get("prompt_ms")
        if isinstance(prompt_n, (int, float)) and isinstance(cache_n, (int, float)):
            detail = f"Prompt {tokens(prompt_n + cache_n)} tokens ({tokens(cache_n)} cached)"
            if isinstance(prompt_ms, (int, float)) and prompt_ms > 0:
                detail += f" read in {prompt_ms / 1000:.1f} s"
        draft, accepted = timings.get("draft_n"), timings.get("draft_n_accepted")
        if isinstance(draft, (int, float)) and draft > 0 and isinstance(accepted, (int, float)):
            detail += f"{'; ' if detail else ''}draft tokens accepted {accepted * 100 / draft:.0f}%"
        turn_status.note_for(self.sid, "writing", _with_purpose(self.purpose, " · ".join(parts)), detail)

    def read(self) -> None:
        """Output began: prompt phase over."""
        if not self.sid or self.prompt_read:
            return
        self.prompt_read = True
        self._admit()
        if turn_status.snapshot(self.sid).get("state") == "prefill":
            turn_status.clear_for(self.sid, "prefill")

    def done(self) -> None:
        _unwatch(self)
        if not self.sid:
            return
        cur = turn_status.snapshot(self.sid).get("state")
        if cur in _CALL_STATES:
            turn_status.clear_for(self.sid, cur)

    def _admit(self) -> None:
        if not self.admitted:
            self.admitted = True
            _unwatch(self)
            if turn_status.snapshot(self.sid).get("state") == "server_queue":
                turn_status.clear_for(self.sid, "server_queue")

    def queued(self, slots: Optional[Dict[str, Any]]) -> None:
        if self.admitted or not self.sid:
            return
        try:
            who = holder_words(time_ledger.running_purposes(self.url, exclude=self.span))
        except Exception:
            who = ""
        if not who and slots and slots.get("busy"):
            who = "another client"
        label = f"Waiting for the model (in use by {who})" if who else "Waiting for the model server"
        detail = "The model server holds this request until a lane is free (it gives no queue position)"
        if slots:
            detail += f"; {slots['busy']} of {slots['lanes']} lanes busy"
            if slots.get("prompts"):
                detail += ", running prompts " + ", ".join(tokens(n) for n in slots["prompts"]) + " tokens"
        turn_status.note_for(self.sid, "server_queue", _with_purpose(self.purpose, label), detail + ".")


class WakeWatch:
    """One model request with no byte yet: after ``MODEL_WAKE_GRACE_SECONDS`` probe the host
    (``src.models.status.model_phase``) and show ``waking`` / ``loading`` until it is ready or
    the first byte comes (``stop``). Probing ends on ready / unknown (remote or unreadable)."""

    def __init__(self, url: str, model: str):
        self.url, self.model = str(url or ""), str(model or "")
        self.purpose = _purpose()
        self.sid = turn_status.current_session() if _shown(self.purpose) else None
        self.task: Optional[asyncio.Task] = None
        if self.sid and self.url and self.model:
            try:
                self.task = asyncio.get_running_loop().create_task(self._run())
            except RuntimeError:
                self.task = None

    async def _run(self) -> None:
        try:
            await asyncio.sleep(C.MODEL_WAKE_GRACE_SECONDS)
            from src.models.status import model_phase
            while True:
                state, cause = await model_phase(self.url, self.model)
                if state not in C.TURN_STATUS_WAKE_STATES:
                    self._clear()
                    return
                label = C.MODEL_WAKE_CAUSE_LABELS.get(cause, C.MODEL_WAKE_LABELS[state]).format(model=self.model)
                detail = C.MODEL_WAKE_CAUSE_DETAILS.get(cause, C.MODEL_WAKE_DETAILS[state])
                if cause == "loading":
                    from src.models.hosts import load_warning_for_url
                    warning = await asyncio.to_thread(load_warning_for_url, self.url, self.model)
                    if warning:
                        label = C.MODEL_LOAD_WARNING_LABEL.format(model=self.model)
                        detail = f"{warning}. {C.MODEL_LOAD_WARNING_DETAIL}"
                turn_status.note_for(self.sid, state, _with_purpose(self.purpose, label), detail)
                await asyncio.sleep(C.MODEL_WAKE_PROBE_SECONDS)
        except asyncio.CancelledError:
            raise
        except Exception:
            logger.debug("model wake probe failed", exc_info=True)
            self._clear()

    def stop(self) -> None:
        """First byte (or the call ended): stop probing, clear the wake phase."""
        if self.task is not None and not self.task.done():
            self.task.cancel()
        self.task = None
        self._clear()

    def _clear(self) -> None:
        cur = turn_status.snapshot(self.sid).get("state") if self.sid else ""
        if cur in C.TURN_STATUS_WAKE_STATES:
            turn_status.clear_for(self.sid, cur)


_WATCH: Dict[str, Dict[str, Any]] = {}


def _base(url: str) -> str:
    url = str(url or "").rstrip("/")
    return url.split("/v1")[0] if "/v1" in url else url.rsplit("/", 1)[0]


def _watch(phase: StreamPhase) -> None:
    try:
        base = _base(phase.url)
        w = _WATCH.setdefault(base, {"waiters": {}, "task": None, "url": phase.url})
        w["waiters"][id(phase)] = phase
        if w["task"] is None or w["task"].done():
            w["task"] = asyncio.get_running_loop().create_task(_poll(base, w))
    except Exception:
        logger.debug("slots watch not started", exc_info=True)


def _unwatch(phase: StreamPhase) -> None:
    try:
        w = _WATCH.get(_base(phase.url))
        if w is not None:
            w["waiters"].pop(id(phase), None)
    except Exception:
        pass


def watching() -> Dict[str, int]:
    """Hosts polled now -> waiting requests (tests, diagnostics)."""
    return {base: len(w["waiters"]) for base, w in _WATCH.items() if w["waiters"]}


async def _poll(base: str, w: Dict[str, Any]) -> None:
    try:
        await asyncio.sleep(C.NINFER_ADMIT_GRACE_SECONDS)
        while w["waiters"]:
            now = time.monotonic()
            due = [p for p in list(w["waiters"].values())
                   if not p.admitted and now - p.wait_since >= C.NINFER_ADMIT_GRACE_SECONDS]
            if due:
                slots = await read_slots(w["url"])
                for phase in due:
                    phase.queued(slots)
            await asyncio.sleep(C.NINFER_SLOTS_POLL_SECONDS)
    except asyncio.CancelledError:
        raise
    except Exception:
        logger.debug("slots poll failed", exc_info=True)
    finally:
        if _WATCH.get(base) is w and not w["waiters"]:
            _WATCH.pop(base, None)


async def read_slots(url: str) -> Optional[Dict[str, Any]]:
    """NInfer ``/slots`` -> {"lanes", "busy", "prompts"}; None when unreadable."""
    import httpx
    try:
        from src.models.hosts import cached_slots_for_url, ninfer_busy_from, probe_headers
        headers = await asyncio.to_thread(probe_headers, url)
        kw = {"headers": headers} if headers else {}
        async with httpx.AsyncClient(timeout=C.NINFER_SLOTS_POLL_TIMEOUT_SECONDS) as client:
            resp = await client.get(f"{_base(url)}/slots", **kw)
            slots = resp.json() if resp.is_success else None
            resp = await client.get(f"{_base(url)}/v1/load", **kw)
            load = resp.json() if resp.is_success else None
    except Exception:
        return None
    slots = slots if isinstance(slots, list) else []
    if not slots and not isinstance(load, dict):
        return None
    busy = [s for s in slots if isinstance(s, dict) and s.get("is_processing")]
    from src.models.hosts import model_slots_for_url
    host_lanes = (await asyncio.to_thread(cached_slots_for_url, url) or {}).get("total")
    lanes = await asyncio.to_thread(model_slots_for_url, url) or host_lanes or max(1, len(busy))
    running = ninfer_busy_from(load)
    prompts = [int(s.get("n_prompt_tokens") or 0) for s in busy if int(s.get("n_prompt_tokens") or 0) > 0]
    return {"lanes": lanes, "busy": min(lanes, running if running is not None else len(busy)),
            "prompts": prompts[:lanes]}
