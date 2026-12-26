"""One step timeline for background runs (built-ins, agent automations, holder jobs).

A ``Recorder`` bound to the current run (contextvar) collects dense steps: stages with counts and
duration, model calls (from the time ledger span: purpose, model, tokens, duration, outcome), tool calls
(agent runs), writes (record items / Organise ops with their Undo index), warnings and errors. No prompts
or replies. Stored on ``AutomationRun.steps`` as ``{"rounds"?, "items", "dropped", "v"}``; written to the
row at most every ``RUN_STEPS_FLUSH_SECONDS`` while running, so the live feed's run "progress" ping
(``src/app/live_events.py``) carries it to open pages. Every call is a no-op without a bound recorder and
never raises.
"""
from __future__ import annotations

import contextlib
import contextvars
import json
import logging
import threading
import time
from typing import Any, Dict, Iterator, List, Optional

from src import constants as C

logger = logging.getLogger(__name__)

KINDS = frozenset(C.RUN_STEP_KINDS)
BAD = frozenset({"warn", "error"})

_CUR: contextvars.ContextVar[Optional["Recorder"]] = contextvars.ContextVar("outis_run_steps", default=None)
_STAGE: contextvars.ContextVar[Optional[dict]] = contextvars.ContextVar("outis_run_stage", default=None)


def _clip(value: Any, n: int) -> str:
    from core.text_clip import clip
    return clip(value, n, flat=True)


def _counts(counts: Any) -> Optional[Dict[str, int]]:
    if not isinstance(counts, dict):
        return None
    out: Dict[str, int] = {}
    for k, v in counts.items():
        if isinstance(v, bool) or not isinstance(v, (int, float)) or not v:
            continue
        out[_clip(k, 40)] = int(v)
        if len(out) >= C.RUN_STEPS_COUNTS_MAX:
            break
    return out or None


def _ref(ref: Any) -> Optional[Dict[str, str]]:
    """Link target: {"type": chat|doc|note|wiki|research|email|automation|memory|card|..., "id": ..., "label"?}."""
    if not isinstance(ref, dict) or not ref.get("id"):
        return None
    out = {"type": _clip(ref.get("type") or "item", 20), "id": _clip(ref["id"], 300)}
    if ref.get("label"):
        out["label"] = _clip(ref["label"], 120)
    return out


class Recorder:
    """Steps of one run. Thread safe (model calls end on worker threads)."""

    def __init__(self, run_id: Optional[str], *, persist: bool = True, started: Optional[float] = None):
        self.run_id = str(run_id) if run_id else None
        self.persist = bool(persist and self.run_id)
        self.mono = time.monotonic() if started is None else started
        self.items: List[dict] = []
        self.dropped: Dict[str, int] = {}
        self.v = 0
        self.closed = False
        self._lock = threading.RLock()
        self._write_lock = threading.Lock()
        self._last_flush = 0.0
        self._timer: Optional[threading.Timer] = None
        self._seen_writes: set = set()
        self._tools: Dict[str, tuple] = {}
        self._phase: Optional[dict] = None


    def _ms(self) -> int:
        return int((time.monotonic() - self.mono) * 1000)

    def add(self, kind: str, label: Any, *, detail: Any = None, counts: Any = None, ms: Optional[float] = None,
            ok: Optional[bool] = None, ref: Any = None, undo: Optional[int] = None, undo_op: Optional[int] = None,
            excerpt: Any = None, outside: bool = False, running: bool = False, parent: Optional[dict] = None,
            extra: Optional[Dict[str, Any]] = None) -> Optional[dict]:
        kind = kind if kind in KINDS else "note"
        with self._lock:
            cap = C.RUN_STEPS_MAX + (C.RUN_STEPS_BAD_EXTRA if kind in BAD else 0)
            if len(self.items) >= cap or (len(self.items) >= C.RUN_STEPS_MAX and kind not in BAD | {"stage"}):
                self.dropped[kind] = self.dropped.get(kind, 0) + 1
                self.v += 1
                return None
            step: Dict[str, Any] = {"i": len(self.items), "at": self._ms(), "kind": kind,
                                    "label": _clip(label, C.RUN_STEPS_LABEL_CHARS) or kind}
            if detail not in (None, ""):
                step["detail"] = _clip(detail, C.RUN_STEPS_DETAIL_CHARS)
            got = _counts(counts)
            if got:
                step["counts"] = got
            if ms is not None:
                step["ms"] = max(0, int(ms))
            if ok is not None:
                step["ok"] = bool(ok)
            r = _ref(ref)
            if r:
                step["ref"] = r
            if isinstance(undo, int) and not isinstance(undo, bool):
                step["undo"] = undo
            if isinstance(undo_op, int) and not isinstance(undo_op, bool):
                step["undo_op"] = undo_op
            if excerpt not in (None, ""):
                step["excerpt"] = _clip(excerpt, C.RUN_STEPS_EXCERPT_CHARS)
                if outside:
                    step["outside"] = True
            if running:
                step["running"] = True
            parent = parent if parent is not None else _STAGE.get()
            if parent is not None and parent.get("_rec") is self:
                step["parent"] = parent["i"]
                step["depth"] = int(parent.get("depth") or 0) + 1
            for k, v in (extra or {}).items():
                if v not in (None, ""):
                    step[k] = v
            self.items.append(step)
            self.v += 1
        self._changed()
        return step

    def finish(self, step: Optional[dict], *, counts: Any = None, ok: Optional[bool] = None,
               detail: Any = None) -> None:
        """Close a running step: duration, counts, outcome."""
        if not step:
            return
        with self._lock:
            step.pop("running", None)
            step["ms"] = max(0, self._ms() - int(step.get("at") or 0))
            got = _counts(counts)
            if got:
                step["counts"] = got
            if ok is not None:
                step["ok"] = bool(ok)
            if detail not in (None, ""):
                step["detail"] = _clip(detail, C.RUN_STEPS_DETAIL_CHARS)
            self.v += 1
        self._changed()

    def write_items(self, record: Any) -> int:
        """Write steps for record items / Organise ops not seen yet (``housekeeping_runs.save``)."""
        if not isinstance(record, dict):
            return 0
        n = 0
        for op in record.get("ops") or []:
            if not isinstance(op, dict):
                continue
            key = ("op", op.get("n"), op.get("op"), op.get("titles"))
            if key in self._seen_writes:
                continue
            self._seen_writes.add(key)
            undo_op = op.get("n") if isinstance(op.get("n"), int) else None
            if self.add("write", f"{op.get('op') or 'change'} {op.get('titles') or ''}".strip(),
                        detail=op.get("reason"), undo_op=undo_op, parent=_STAGE.get()):
                n += 1
        for it in record.get("items") or []:
            if not isinstance(it, dict) or isinstance(it.get("op"), int):
                continue
            key = ("item", it.get("change"), it.get("label"), it.get("step"), it.get("ref"))
            if key in self._seen_writes:
                continue
            self._seen_writes.add(key)
            was = (f"{it['before']} → {it['after']}" if it.get("before") and it.get("after")
                   else it.get("before") or it.get("after"))
            ref = _ref_of(it.get("ref"))
            if self.add("write", f"{it.get('change') or 'changed'} {it.get('label') or ''}".strip(), detail=was,
                        undo=it.get("step") if isinstance(it.get("step"), int) else None, ref=ref):
                n += 1
        return n


    def tool_event(self, data: Any) -> None:
        """Agent loop ``tool_start`` / ``tool_output`` event -> one tool step (args summary, ok, duration)."""
        if not isinstance(data, dict):
            return
        kind = data.get("type")
        tool = str(data.get("tool") or data.get("name") or "tool")
        key = str(data.get("tool_call_id") or data.get("call_id") or tool)
        if kind == "tool_start":
            if data.get("context_only"):
                return
            step = self.add("tool", tool, running=True, extra={"args": _clip(data.get("command"), 160)})
            with self._lock:
                self._tools[key] = (step, time.monotonic())
        elif kind == "tool_output":
            with self._lock:
                step, _start = self._tools.pop(key, (None, None))
                if step is None:
                    for k, (s, t0) in list(self._tools.items()):
                        if s and s.get("label") == _clip(tool, C.RUN_STEPS_LABEL_CHARS):
                            step, _start = self._tools.pop(k)
                            break
            code = data.get("exit_code")
            failed = (code not in (None, 0)) or data.get("blocked") is True or data.get("error") is True \
                or isinstance(data.get("error"), str)
            held = isinstance(data.get("ask_user"), dict)
            why = ""
            if failed:
                why = data.get("error") if isinstance(data.get("error"), str) else (
                    data.get("stderr") or data.get("output") or "")
                why = ("blocked: " if data.get("blocked") is True else "") + str(why or f"exit {code}")
            elif held:
                why = "held for approval"
            if step is None:
                step = self.add("tool", tool, extra={"args": _clip(data.get("command"), 160)})
            self.finish(step, ok=not failed, detail=why or None)

    def end_phase(self) -> None:
        """Finish the open ``phase`` step (its counts) and step back to the stage around it."""
        with self._lock:
            st, self._phase = self._phase, None
        if st is None:
            return
        up = st.pop("_up", None)
        merged = dict(st.pop("_counts", None) or {})
        st.pop("_rec", None)
        self.finish(st, counts=merged)
        if _STAGE.get() is st:
            _STAGE.set(up)

    def close_open(self) -> None:
        """Run ended: steps still running are finished as stopped."""
        with self._lock:
            open_steps = [s for s in self.items if s.get("running")]
            self._tools.clear()
        for s in open_steps:
            self.finish(s, ok=False, detail="stopped before it finished")


    def payload(self, rounds: Optional[int] = None) -> Dict[str, Any]:
        with self._lock:
            out: Dict[str, Any] = {"items": [{k: v for k, v in s.items() if not k.startswith("_")}
                                             for s in self.items], "v": self.v}
            if self.dropped:
                out["dropped"] = dict(self.dropped)
        if rounds is not None:
            out["rounds"] = rounds
        return out

    def _changed(self) -> None:
        if not self.persist or self.closed:
            return
        try:
            wait = max(0.0, C.RUN_STEPS_FLUSH_SECONDS - (time.monotonic() - self._last_flush))
            with self._lock:
                if self._timer is not None:
                    return
                t = threading.Timer(wait, self._timed_flush)
                t.daemon = True
                self._timer = t
            t.start()
        except Exception:
            logger.debug("run steps flush not scheduled", exc_info=True)

    def _timed_flush(self) -> None:
        with self._lock:
            self._timer = None
        if not self.closed:
            self.flush()

    def flush(self) -> bool:
        """Write steps to the run row (keeps ``rounds`` already there). Never raises."""
        if not self.persist:
            return False
        self._last_flush = time.monotonic()
        try:
            from core.database import SessionLocal, AutomationRun
            with self._write_lock, SessionLocal() as db:
                row = db.query(AutomationRun).filter(AutomationRun.id == self.run_id).first()
                if row is None:
                    return False
                old = load(getattr(row, "steps", None))
                body = self.payload(old.get("rounds"))
                row.steps = json.dumps(body, ensure_ascii=False)
                db.commit()
            return True
        except Exception:
            logger.debug("run steps not saved", exc_info=True)
            return False

    def pause(self) -> None:
        """Cancel a pending timed write and wait for one in flight, so the caller's own write of the
        run row (e.g. ``rounds`` beside the steps) is not overwritten by an older read."""
        with self._lock:
            t, self._timer = self._timer, None
        if t is not None:
            t.cancel()
        with self._write_lock:
            pass

    def close(self, *, flush: bool = True) -> None:
        """Stop live writes; last write unless ``flush`` is False."""
        with self._lock:
            t, self._timer = self._timer, None
        if t is not None:
            t.cancel()
        self.end_phase()
        self.close_open()
        if flush and self.persist and not self.closed:
            self.flush()
        self.closed = True


def _ref_of(ref: Any) -> Optional[Dict[str, str]]:
    """Harvest ``chat:<id>`` style source ref -> link."""
    text = str(ref or "")
    if ":" not in text:
        return None
    kind, _, ident = text.partition(":")
    return {"type": kind, "id": ident} if kind and ident else None


def current() -> Optional[Recorder]:
    return _CUR.get()


@contextlib.contextmanager
def bind(run_id: Optional[str], *, persist: bool = True, recorder: Optional[Recorder] = None) -> Iterator[Recorder]:
    """Bind a recorder for the block (nested binds restore the outer one); closed on exit."""
    rec = recorder or Recorder(run_id, persist=persist)
    token = _CUR.set(rec)
    stage_token = _STAGE.set(None)
    try:
        yield rec
    finally:
        for var, tok in ((_STAGE, stage_token), (_CUR, token)):
            try:
                var.reset(tok)
            except ValueError:
                var.set(None)
        try:
            rec.close()
        except Exception:
            logger.debug("run steps not closed", exc_info=True)


def enter(run_id: Optional[str], *, persist: bool = True) -> tuple:
    """Non-``with`` form of ``bind`` (long try blocks): ``(recorder, tokens)``; pair with ``leave``."""
    rec = Recorder(run_id, persist=persist)
    return rec, (_CUR.set(rec), _STAGE.set(None))


def leave(rec: Optional[Recorder], tokens: tuple, *, flush: bool = True) -> None:
    for var, tok in zip((_CUR, _STAGE), tokens or ()):
        try:
            var.reset(tok)
        except ValueError:
            var.set(None)
    if rec is not None:
        try:
            rec.close(flush=flush)
        except Exception:
            logger.debug("run steps not closed", exc_info=True)


def step(kind: str, label: Any, **kw: Any) -> Optional[dict]:
    """One step on the bound run; None when unbound. Never raises."""
    rec = _CUR.get()
    if rec is None:
        return None
    try:
        return rec.add(kind, label, **kw)
    except Exception:
        logger.debug("run step not recorded", exc_info=True)
        return None


def warn(label: Any, detail: Any = None) -> Optional[dict]:
    return step("warn", label, detail=detail)


def error(label: Any, detail: Any = None) -> Optional[dict]:
    return step("error", label, detail=detail, ok=False)


def count(name: str, n: int = 1) -> None:
    """Add ``n`` to count ``name`` of the open stage."""
    st = _STAGE.get()
    rec = _CUR.get()
    if st is None or rec is None or st.get("_rec") is not rec:
        return
    try:
        with rec._lock:
            c = st.setdefault("_counts", {})
            c[name] = int(c.get(name) or 0) + int(n or 0)
            st["counts"] = _counts(c) or {}
            if not st["counts"]:
                st.pop("counts", None)
            rec.v += 1
        rec._changed()
    except Exception:
        logger.debug("run step count not recorded", exc_info=True)


def phase(label: Any, *, detail: Any = None) -> None:
    """Phase of a long job (no ``with`` block): finishes the previous phase, opens this one; ``count`` adds to
    it and model calls nest under it until the next ``phase`` / ``end_phase`` / the stage around it ends."""
    rec = _CUR.get()
    if rec is None:
        return
    try:
        rec.end_phase()
        up = _STAGE.get()
        st = rec.add("stage", label, detail=detail, running=True)
        if st is None:
            return
        st["_rec"], st["_up"] = rec, up
        with rec._lock:
            rec._phase = st
        _STAGE.set(st)
    except Exception:
        logger.debug("run phase not recorded", exc_info=True)


def end_phase() -> None:
    rec = _CUR.get()
    if rec is not None:
        try:
            rec.end_phase()
        except Exception:
            logger.debug("run phase not closed", exc_info=True)


class _Stage(dict):
    """Counts the caller fills inside ``stage``."""


@contextlib.contextmanager
def stage(label: Any, *, detail: Any = None, errors: Optional[list] = None) -> Iterator[Dict[str, Any]]:
    """Stage start / finish: running step, then duration + counts. Yields a dict for counts.

    ``errors``: a list the stage appends error strings to; new entries become error steps.
    Exceptions inside mark the stage failed and propagate.
    """
    rec = _CUR.get()
    counts = _Stage()
    if rec is None:
        yield counts
        return
    before = len(errors) if isinstance(errors, list) else 0
    st = rec.add("stage", label, detail=detail, running=True)
    if st is not None:
        st["_rec"] = rec
    token = _STAGE.set(st) if st is not None else None
    ok = True
    why = None
    try:
        yield counts
    except BaseException as exc:
        ok = False
        why = f"{type(exc).__name__}: {exc}" if str(exc) else type(exc).__name__
        raise
    finally:
        try:
            ph = rec._phase
            if ph is not None and st is not None and ph.get("parent") == st.get("i"):
                rec.end_phase()
        except Exception:
            logger.debug("run phase not closed", exc_info=True)
        if token is not None:
            try:
                _STAGE.reset(token)
            except ValueError:
                _STAGE.set(None)
        try:
            if isinstance(errors, list):
                for e in errors[before:]:
                    rec.add("error", str(e), ok=False, parent=st)
                    ok = False
            merged = dict(st.get("_counts") or {}) if st else {}
            merged.update({k: v for k, v in counts.items()})
            if st is not None:
                st.pop("_rec", None)
                st.pop("_counts", None)
            rec.finish(st, counts=merged, ok=ok if not ok else None, detail=why)
        except Exception:
            logger.debug("run stage not closed", exc_info=True)


def model_span_ended(rec: Optional[Recorder], *, purpose: str, model: str, ms: float, tok_in, tok_out,
                     outcome: str, attempts: Optional[int] = None, wait_ms: Optional[float] = None) -> None:
    """``src.models.time_ledger.ModelSpan.end`` for spans started inside a bound run."""
    if rec is None or rec.closed:
        return
    try:
        ok = outcome in ("ok", "", None)
        extra: Dict[str, Any] = {"model": _clip(model, 80)}
        if tok_in is not None:
            extra["tok_in"] = int(tok_in)
        if tok_out is not None:
            extra["tok_out"] = int(tok_out)
        if attempts and attempts > 1:
            extra["attempts"] = int(attempts)
        if wait_ms and wait_ms >= 1000:
            extra["wait_ms"] = int(wait_ms)
        rec.add("model", purpose or "model call", ms=ms, ok=None if ok else False, detail=None if ok else outcome,
                extra=extra,
                parent=_open_stage_of(rec))
    except Exception:
        logger.debug("model step not recorded", exc_info=True)


def _open_stage_of(rec: Recorder) -> Optional[dict]:
    st = _STAGE.get()
    return st if st is not None and st.get("_rec") is rec else None


def load(raw: Any) -> Dict[str, Any]:
    """``AutomationRun.steps`` -> dict (old rows: {"rounds": n} only)."""
    if isinstance(raw, dict):
        return raw
    try:
        value = json.loads(raw) if raw else {}
    except (TypeError, ValueError):
        return {}
    return value if isinstance(value, dict) else {}


def summary(raw: Any) -> Dict[str, Any]:
    """List views: rounds + counts, no items (the run detail carries them)."""
    data = load(raw)
    items = data.get("items") if isinstance(data.get("items"), list) else []
    out: Dict[str, Any] = {}
    if data.get("rounds") is not None:
        out["rounds"] = data["rounds"]
    if items or data.get("dropped"):
        out["n"] = len(items) + sum(int(v or 0) for v in (data.get("dropped") or {}).values())
        out["errors"] = sum(1 for s in items if isinstance(s, dict) and (s.get("kind") in BAD or s.get("ok") is False))
        out["v"] = data.get("v") or len(items)
    return out
