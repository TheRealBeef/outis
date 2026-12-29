"""Agent time ledger. Where wall time goes per run, model call, tool and wait.

Spans are small timing rows (no message text) buffered in memory and written in batches by one
daemon thread to their own SQLite file (``AGENT_TIME_DB``). Report: ``src/agent/time_report.py``.
Switch: setting ``agent_time_ledger`` and env ``OUTIS_AGENT_TIME_LEDGER`` (both on by default).
"""
from __future__ import annotations

import collections
import contextvars
import itertools
import logging
import os
import sqlite3
import sys
import threading
import time
import uuid
from contextlib import contextmanager
from typing import Any, Dict, Iterator, List, Optional

from src import constants as C
from src.settings.read import setting_bool

logger = logging.getLogger(__name__)

COLUMNS = ("at", "dur", "kind", "purpose", "run_id", "chat_id", "parent_run", "round", "endpoint",
           "model", "outcome", "tok_in", "tok_cached", "tok_out", "prefill_ms", "decode_ms", "ttft_ms",
           "wait_ms", "retry_ms", "attempts", "held_by", "incognito")

SCHEMA = """
CREATE TABLE IF NOT EXISTS spans (
  id INTEGER PRIMARY KEY,
  at REAL NOT NULL, dur REAL NOT NULL, kind TEXT NOT NULL, purpose TEXT,
  run_id TEXT, chat_id TEXT, parent_run TEXT, round INTEGER,
  endpoint TEXT, model TEXT, outcome TEXT,
  tok_in INTEGER, tok_cached INTEGER, tok_out INTEGER,
  prefill_ms REAL, decode_ms REAL, ttft_ms REAL, wait_ms REAL, retry_ms REAL, attempts INTEGER,
  held_by TEXT, incognito INTEGER
);
CREATE INDEX IF NOT EXISTS spans_at ON spans(at);
CREATE INDEX IF NOT EXISTS spans_run ON spans(run_id);
CREATE INDEX IF NOT EXISTS spans_chat ON spans(chat_id);
"""

_INSERT = f"INSERT INTO spans ({', '.join(COLUMNS)}) VALUES ({', '.join('?' * len(COLUMNS))})"

_SKIP_MODULES = ("src.models.", "src.organise.perspectives")
_SKIP_FUNCS = frozenset({("src.research.pipeline", "_llm")})
_TURN_PHASES = "src.agent.loop_"

_RUN: contextvars.ContextVar[Optional["Run"]] = contextvars.ContextVar("outis_time_run", default=None)
_PURPOSE: contextvars.ContextVar[Optional[str]] = contextvars.ContextVar("outis_time_purpose", default=None)
_CALL: contextvars.ContextVar[Optional["ModelSpan"]] = contextvars.ContextVar("outis_time_call", default=None)

_BUFFER: "collections.deque[tuple]" = collections.deque(maxlen=C.AGENT_TIME_BUFFER_MAX)
_WAKE = threading.Event()
_WRITER_LOCK = threading.Lock()
_WRITER: Optional[threading.Thread] = None
_DB_LOCK = threading.Lock()
_STATE: Dict[str, Any] = {"on": None, "checked": 0.0, "override": None, "db": None, "pruned": 0.0}
_INFLIGHT: Dict[str, Dict[int, str]] = {}
_INFLIGHT_LOCK = threading.Lock()
_IDS = itertools.count(1)


def _env_on() -> bool:
    return os.getenv("OUTIS_AGENT_TIME_LEDGER", "1").strip().lower() not in {"0", "false", "no", "off"}


def enabled() -> bool:
    """Env and setting both on; setting re-read every few seconds."""
    override = _STATE["override"]
    if override is not None:
        return bool(override)
    now = time.monotonic()
    if _STATE["on"] is None or now - _STATE["checked"] > C.AGENT_TIME_SETTING_TTL_SECONDS:
        on = _env_on()
        if on:
            try:
                on = setting_bool("agent_time_ledger")
            except Exception:
                on = True
        _STATE["on"], _STATE["checked"] = on, now
    return bool(_STATE["on"])


def configure(*, db_path: Optional[str] = None, enabled: Optional[bool] = None) -> None:
    """Tests / CLI: DB file and forced switch (None = setting + env)."""
    flush()
    _STATE["db"] = db_path
    _STATE["override"] = enabled
    _STATE["on"] = None
    _STATE["pruned"] = 0.0


def db_path() -> str:
    return _STATE["db"] or C.AGENT_TIME_DB


class Run:
    __slots__ = ("id", "chat_id", "kind", "parent_id", "start", "mono", "round", "incognito", "outcome")

    def __init__(self, chat_id: Optional[str], kind: str, parent_id: Optional[str], incognito: bool):
        self.id = uuid.uuid4().hex[:16]
        self.chat_id = None if incognito else (str(chat_id) if chat_id else None)
        self.kind = kind
        self.parent_id = parent_id
        self.start = time.time()
        self.mono = time.monotonic()
        self.round = 0
        self.incognito = bool(incognito)
        self.outcome = "ok"


def current_run() -> Optional[Run]:
    return _RUN.get()


def _reset(var: contextvars.ContextVar, token, old) -> None:
    try:
        var.reset(token)
    except ValueError:
        var.set(old)


def open_run(chat_id: Optional[str], kind: str, *, incognito: bool = False):
    """Start a run; returns ``(run, restore)`` or ``(None, None)`` when off."""
    if not enabled():
        return None, None
    parent = _RUN.get()
    run = Run(chat_id, kind, parent.id if parent else None, incognito)
    token = _RUN.set(run)
    return run, (token, parent)


def close_run(run: Optional[Run], restore, outcome: Optional[str] = None) -> None:
    if run is None:
        return
    if restore is not None:
        _reset(_RUN, restore[0], restore[1])
    _row(kind="run", purpose=run.kind, at=run.start, dur=time.monotonic() - run.mono, run=run,
         outcome=outcome or run.outcome, round=run.round)


def logged(text: Any, limit: int = 200) -> str:
    """``text`` as a log line shows it: nothing of an incognito chat."""
    run = _RUN.get()
    return "(incognito)" if run is not None and run.incognito else str(text or "")[:limit]


def set_round(n: int) -> None:
    run = _RUN.get()
    if run is not None:
        run.round = int(n)


@contextmanager
def purpose(name: Optional[str]) -> Iterator[None]:
    """Tag model calls inside the block with ``name``."""
    token = _PURPOSE.set(name)
    try:
        yield
    finally:
        _reset(_PURPOSE, token, None)


def current_call() -> Optional["ModelSpan"]:
    return _CALL.get()


def _prefix_lookup(module: str, table: Dict[str, str]) -> Optional[str]:
    best = None
    for prefix, value in table.items():
        if (module == prefix or module.startswith(prefix + ".")) and (best is None or len(prefix) > len(best[0])):
            best = (prefix, value)
    return best[1] if best else None


def caller_module(depth: int = 2, limit: int = 40) -> str:
    """First ``src.*`` module up the stack outside model plumbing ("" if none)."""
    try:
        frame = sys._getframe(depth)
    except ValueError:
        return ""
    for _ in range(limit):
        if frame is None:
            break
        name = frame.f_globals.get("__name__", "") or ""
        if name.startswith(_TURN_PHASES):
            return "src.agent.loop"
        if (name.startswith("src.") and not name.startswith(_SKIP_MODULES)
                and (name, frame.f_code.co_name) not in _SKIP_FUNCS):
            return name
        frame = frame.f_back
    return ""


def resolve_purpose(*, stream: bool, module: Optional[str] = None) -> str:
    explicit = _PURPOSE.get()
    if explicit:
        return explicit
    module = caller_module(3) if module is None else module
    if module == "src.agent.loop":
        if not stream:
            return C.MODEL_PURPOSE_AGENT_REPAIR
        run = _RUN.get()
        if run is not None and run.kind not in ("chat", "agent"):
            return run.kind
        return C.MODEL_PURPOSE_MAIN if run is None or run.round <= 1 else C.MODEL_PURPOSE_TOOL_ROUND
    mapped = _prefix_lookup(module, C.MODEL_PURPOSE_BY_MODULE) if module else None
    if mapped:
        return mapped[:-1] + module.rsplit(".", 1)[-1] if mapped.endswith(":*") else mapped
    try:
        from src.models.sharing import current_consumer
        consumer = current_consumer()
    except Exception:
        consumer = None
    if consumer:
        return consumer
    return f"other:{module}" if module else "other"


def run_kind(module: str) -> str:
    return _prefix_lookup(module, C.AGENT_RUN_KIND_BY_MODULE) or ("agent" if not module else module.rsplit(".", 1)[-1])


def _endpoint(url: str) -> str:
    try:
        from urllib.parse import urlparse
        p = urlparse(str(url or ""))
        host = (p.hostname or "").lower()
        return f"{host}:{p.port}" if p.port else host
    except Exception:
        return ""


def _int(v) -> Optional[int]:
    if isinstance(v, bool) or not isinstance(v, (int, float)) or v < 0:
        return None
    return int(v)


def _ms(v) -> Optional[float]:
    if isinstance(v, bool) or not isinstance(v, (int, float)) or v < 0:
        return None
    return round(float(v), 1)


class ModelSpan:
    """One model request (all attempts) from entry to last byte."""

    __slots__ = ("id", "run", "purpose", "endpoint", "model", "start", "mono", "wait_s", "retry_s",
                 "attempts", "ttft_s", "tok_in", "tok_cached", "tok_out", "prefill_ms", "decode_ms",
                 "outcome", "held_by", "chat_id", "_ended", "_running", "steps")

    def __init__(self, url: str, model: str, purpose_name: str, chat_id: Optional[str]):
        self.id = next(_IDS)
        self.run = _RUN.get()
        self.purpose = purpose_name
        self.endpoint = _endpoint(url)
        self.model = str(model or "")[:120]
        self.start = time.time()
        self.mono = time.monotonic()
        self.wait_s = 0.0
        self.retry_s = 0.0
        self.attempts = 1
        self.ttft_s: Optional[float] = None
        self.tok_in = self.tok_cached = self.tok_out = None
        self.prefill_ms = self.decode_ms = None
        self.outcome = "ok"
        self.chat_id = chat_id
        self._ended = False
        self._running = False
        steps_mod = sys.modules.get("core.run_steps")
        self.steps = steps_mod.current() if steps_mod is not None else None
        with _INFLIGHT_LOCK:
            others = list(dict.fromkeys(_INFLIGHT.get(self.endpoint, {}).values()))
        self.held_by = ",".join(others[:C.AGENT_TIME_HELD_BY_MAX]) or None

    def gate_done(self, waited: float) -> None:
        """Endpoint slot / local gate acquired after ``waited`` seconds."""
        self.wait_s += max(0.0, waited)
        if not self._running:
            self._running = True
            with _INFLIGHT_LOCK:
                _INFLIGHT.setdefault(self.endpoint, {})[self.id] = self.purpose

    def first_output(self) -> None:
        if self.ttft_s is None:
            self.ttft_s = time.monotonic() - self.mono - self.wait_s - self.retry_s

    def retried(self, waited: float) -> None:
        self.attempts += 1
        self.retry_s += max(0.0, waited)

    def usage(self, data: Dict[str, Any]) -> None:
        """Usage event / response usage (input_tokens / prompt_tokens, cached_tokens)."""
        if not isinstance(data, dict):
            return
        tin = _int(data.get("input_tokens", data.get("prompt_tokens")))
        tout = _int(data.get("output_tokens", data.get("completion_tokens")))
        cached = _int(data.get("cached_tokens"))
        if cached is None:
            details = data.get("prompt_tokens_details")
            cached = _int(details.get("cached_tokens")) if isinstance(details, dict) else None
        self.tok_in = tin if tin is not None else self.tok_in
        self.tok_out = tout if tout is not None else self.tok_out
        self.tok_cached = cached if cached is not None else self.tok_cached

    def timings(self, tm: Any) -> None:
        """llama.cpp ``timings``: prompt_ms / predicted_ms, cache_n / prompt_n / predicted_n."""
        if not isinstance(tm, dict):
            return
        self.prefill_ms = _ms(tm.get("prompt_ms")) if tm.get("prompt_ms") is not None else self.prefill_ms
        self.decode_ms = _ms(tm.get("predicted_ms")) if tm.get("predicted_ms") is not None else self.decode_ms
        cache_n, prompt_n, pred_n = _int(tm.get("cache_n")), _int(tm.get("prompt_n")), _int(tm.get("predicted_n"))
        if cache_n is not None and prompt_n is not None:
            self.tok_cached = cache_n
            self.tok_in = cache_n + prompt_n
        if pred_n is not None and self.tok_out is None:
            self.tok_out = pred_n

    def end(self, outcome: Optional[str] = None) -> None:
        if self._ended:
            return
        self._ended = True
        with _INFLIGHT_LOCK:
            running = _INFLIGHT.get(self.endpoint)
            if running is not None:
                running.pop(self.id, None)
                if not running:
                    _INFLIGHT.pop(self.endpoint, None)
        _row(kind="model", purpose=self.purpose, at=self.start, dur=time.monotonic() - self.mono,
             run=self.run, chat_id=self.chat_id, endpoint=self.endpoint, model=self.model,
             outcome=outcome or self.outcome, tok_in=self.tok_in, tok_cached=self.tok_cached,
             tok_out=self.tok_out, prefill_ms=self.prefill_ms, decode_ms=self.decode_ms,
             ttft_ms=None if self.ttft_s is None else round(self.ttft_s * 1000, 1),
             wait_ms=round(self.wait_s * 1000, 1), retry_ms=round(self.retry_s * 1000, 1),
             attempts=self.attempts, held_by=self.held_by)
        if self.steps is not None:
            from core import run_steps
            run_steps.model_span_ended(self.steps, purpose=self.purpose, model=self.model,
                                       ms=(time.monotonic() - self.mono) * 1000, tok_in=self.tok_in,
                                       tok_out=self.tok_out, outcome=outcome or self.outcome,
                                       attempts=self.attempts, wait_ms=self.wait_s * 1000)


def running_purposes(url: str, exclude: Optional["ModelSpan"] = None) -> List[str]:
    """Purposes of calls running on ``url``'s endpoint now (status line)."""
    endpoint = _endpoint(url)
    skip = exclude.id if exclude is not None else None
    with _INFLIGHT_LOCK:
        running = dict(_INFLIGHT.get(endpoint, {}))
    return list(dict.fromkeys(p for sid, p in running.items() if sid != skip and p))


def start_model_call(url: str, model: str, *, stream: bool, session_id: Optional[str] = None,
                     purpose_name: Optional[str] = None) -> Optional[ModelSpan]:
    """New model span bound as current call; None when off. Pair with ``end_model_call``."""
    if not enabled():
        return None
    try:
        span = ModelSpan(url, model, purpose_name or resolve_purpose(stream=stream),
                         str(session_id) if session_id else None)
        span_token = _CALL.set(span)
        return span, span_token
    except Exception:
        logger.debug("time span not started", exc_info=True)
        return None


def end_model_call(handle, outcome: Optional[str] = None) -> None:
    if not handle:
        return
    span, token = handle
    try:
        _reset(_CALL, token, None)
    except Exception:
        pass
    try:
        span.end(outcome)
    except Exception:
        logger.debug("time span not recorded", exc_info=True)


def outcome_of(exc: BaseException) -> str:
    import asyncio
    if isinstance(exc, (asyncio.CancelledError, GeneratorExit, KeyboardInterrupt)):
        return "cancelled"
    status = getattr(exc, "status_code", None)
    if status in (504, 408) or "timeout" in type(exc).__name__.lower():
        return "timeout"
    return "error"


@contextmanager
def span(kind: str, purpose_name: str, *, chat_id: Optional[str] = None) -> Iterator[Dict[str, Any]]:
    """Generic timed block (tool, approval, wait); ``info["outcome"]`` may be set inside."""
    if not enabled():
        yield {}
        return
    info: Dict[str, Any] = {"outcome": "ok"}
    run = _RUN.get()
    at, mono = time.time(), time.monotonic()
    try:
        yield info
    except BaseException as exc:
        info["outcome"] = outcome_of(exc)
        raise
    finally:
        try:
            _row(kind=kind, purpose=purpose_name, at=at, dur=time.monotonic() - mono, run=run,
                 chat_id=chat_id, outcome=info.get("outcome") or "ok")
        except Exception:
            logger.debug("time span not recorded", exc_info=True)


def wall_ago(seconds: float) -> float:
    return time.time() - max(0.0, float(seconds or 0))


def record_wait(purpose_name: str, start: float, dur: float, *, chat_id: Optional[str] = None,
                outcome: str = "ok") -> None:
    """Wait measured elsewhere (queue, wakeup delay, backoff): wall start + seconds."""
    if dur < C.AGENT_TIME_MIN_WAIT_SECONDS or not enabled():
        return
    try:
        _row(kind="wait", purpose=purpose_name, at=start, dur=dur, run=_RUN.get(), chat_id=chat_id,
             outcome=outcome)
    except Exception:
        logger.debug("wait not recorded", exc_info=True)


def _row(*, kind: str, purpose: str, at: float, dur: float, run: Optional[Run] = None,
         chat_id: Optional[str] = None, endpoint=None, model=None, outcome="ok", round=None,
         tok_in=None, tok_cached=None, tok_out=None, prefill_ms=None, decode_ms=None, ttft_ms=None,
         wait_ms=None, retry_ms=None, attempts=None, held_by=None) -> None:
    incognito = bool(run and run.incognito)
    if run is not None:
        chat = run.chat_id
        rnd = run.round if round is None else round
        run_id, parent = run.id, run.parent_id
    else:
        chat, rnd, run_id, parent = chat_id, round, None, None
    if incognito:
        chat = None
    _BUFFER.append((round_(at, 3), round_(max(0.0, dur), 4), kind, (purpose or "")[:80], run_id, chat,
                    parent, rnd, endpoint, model, outcome, tok_in, tok_cached, tok_out, prefill_ms,
                    decode_ms, ttft_ms, wait_ms, retry_ms, attempts, held_by, int(incognito)))
    _ensure_writer()
    if len(_BUFFER) >= C.AGENT_TIME_FLUSH_ROWS:
        _WAKE.set()


def round_(v: float, n: int) -> float:
    return round(float(v), n)


def connect(path: Optional[str] = None, *, readonly: bool = False) -> sqlite3.Connection:
    path = path or db_path()
    if readonly:
        conn = sqlite3.connect(f"file:{path}?mode=ro", uri=True, timeout=10)
    else:
        parent = os.path.dirname(path)
        if parent:
            os.makedirs(parent, exist_ok=True)
        conn = sqlite3.connect(path, timeout=10)
        conn.execute("PRAGMA journal_mode=WAL")
        conn.execute("PRAGMA synchronous=NORMAL")
        conn.executescript(SCHEMA)
    return conn


def _ensure_writer() -> None:
    global _WRITER
    if _WRITER is not None and _WRITER.is_alive():
        return
    with _WRITER_LOCK:
        if _WRITER is not None and _WRITER.is_alive():
            return
        _WRITER = threading.Thread(target=_writer_loop, name="outis-time-ledger", daemon=True)
        _WRITER.start()


def _writer_loop() -> None:
    while True:
        _WAKE.wait(C.AGENT_TIME_FLUSH_SECONDS)
        _WAKE.clear()
        try:
            flush()
        except Exception:
            logger.debug("time ledger flush failed", exc_info=True)


def flush() -> int:
    """Write buffered rows now (one transaction); prune when due. Returns rows written."""
    if not _BUFFER:
        return 0
    with _DB_LOCK:
        rows: List[tuple] = []
        while _BUFFER:
            try:
                rows.append(_BUFFER.popleft())
            except IndexError:
                break
        if not rows:
            return 0
        try:
            conn = connect()
        except Exception:
            logger.debug("time ledger DB not writable", exc_info=True)
            _BUFFER.extendleft(reversed(rows))
            return 0
        try:
            with conn:
                conn.executemany(_INSERT, rows)
            now = time.time()
            if now - _STATE["pruned"] > C.AGENT_TIME_PRUNE_SECONDS:
                _STATE["pruned"] = now
                prune(conn, now=now)
        finally:
            conn.close()
        return len(rows)


def prune(conn: sqlite3.Connection, *, now: Optional[float] = None, keep_days: Optional[float] = None,
          max_rows: Optional[int] = None) -> int:
    """Drop rows older than ``keep_days`` and beyond the newest ``max_rows``."""
    now = time.time() if now is None else now
    keep_days = C.AGENT_TIME_KEEP_DAYS if keep_days is None else keep_days
    max_rows = C.AGENT_TIME_MAX_ROWS if max_rows is None else max_rows
    with conn:
        gone = conn.execute("DELETE FROM spans WHERE at < ?", (now - keep_days * 86400,)).rowcount
        gone += conn.execute(
            "DELETE FROM spans WHERE id <= (SELECT id FROM spans ORDER BY id DESC LIMIT 1 OFFSET ?)",
            (max_rows,)).rowcount
    return gone


def pending() -> int:
    return len(_BUFFER)


def reset() -> None:
    """Tests: drop buffered rows and in-flight registry."""
    _BUFFER.clear()
    with _INFLIGHT_LOCK:
        _INFLIGHT.clear()
