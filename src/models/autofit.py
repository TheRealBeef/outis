"""Model auto-fit. A NInfer start that does not fit VRAM is retried with a smaller profile.

Signal (structured, from the control endpoint): the profile view's
``memory`` = the last start from the journal, ``{"source": "start", "fits": false, "at", "profile"}``, while the
runtime is ``failed`` (``phase.phase`` or ``runtime``); or a router load of a model that failed for memory (its row
``failed`` with ``memory`` ``{"source": "load", "fits": false}``). A failed start whose record fits, a test-fit
record or no record is not a fit failure: no retry.

Tries (``MODEL_AUTOFIT_MAX_ATTEMPTS``), each from the profile that just failed: concurrent requests down to
``MODEL_AUTOFIT_CONCURRENCY_FLOOR`` (only when above it), then the context window. A refusal with the engine's
numbers (``required_bytes`` / ``headroom_bytes`` / ``available_bytes``, src/models/room_refusal.py) sizes the
context exactly: the window less deficit / KV bytes per token, in whole pages (nothing left over beyond the
headroom), tried once; when even the smallest window cannot fit, nothing is tried and the notice names the
changes that would fit (``ROOM_REFUSAL_ALTERNATIVES``; never applied). Without the numbers the window shrinks
by ``MODEL_AUTOFIT_CONTEXT_SHRINK``, then again. A load failure's tries carry ``model``: the control API writes
a model's settings through the profile, and NInfer reads them only at a server start (its router load takes
no options), so the try restarts the server. While the server runs, the try first waits (state ``waiting``)
until no request is in flight on the host (``MODEL_AUTOFIT_DRAIN_SECONDS`` at most), new work held by an
app-wide pause (``core/app_pause.py``, key ``autofit:<host>``), one notice saying so; then posts the
try and loads that model (a start loads the last model that served). Each try writes the profile (``hosts.set_profile`` source
"autofit") and starts the runtime. Outcome read on the next profile read (Models window, maintenance loop):
runs = ``reduced`` (configured values kept here; "Try full size again" writes them back); a new start that does
not fit = next try; anything else = stop. After the last try the configured values go back, state ``gave_up``,
one notification (source ``model_hosts``) says what was tried. Any manual profile write ends the state.

State per host in ``MODEL_AUTOFIT_FILE`` (survives an Outis restart, so a reduced profile is never taken for the
configured one): ``{state, base, plan, tried, handled_at, step_at, started_at, updated_at, running, reason, host}``.
"""
from __future__ import annotations

import asyncio
import json
import logging
import os
import threading
import time
from typing import Any, Dict, List, Optional, Tuple

from src import constants as C
from src.models import room_refusal

logger = logging.getLogger(__name__)

_LOCK = threading.Lock()
_HOST_LOCKS: Dict[str, asyncio.Lock] = {}
_TASKS: set = set()
FIT_KEYS = ("max_context", "concurrency")
_ACTIVITY: Dict[str, Dict[str, Any]] = {}
_TESTING: Dict[str, Dict[str, Any]] = {}


# ── store ─────────────────────────────────────────────────────────────────

def _load() -> Dict[str, Dict[str, Any]]:
    try:
        with open(C.MODEL_AUTOFIT_FILE, encoding="utf-8") as fh:
            raw = json.load(fh)
    except (OSError, ValueError):
        return {}
    return {str(k): v for k, v in raw.items() if isinstance(v, dict)} if isinstance(raw, dict) else {}


def _save(data: Dict[str, Dict[str, Any]]) -> None:
    from core.atomic_io import atomic_write_json
    folder = os.path.dirname(C.MODEL_AUTOFIT_FILE)
    if folder:
        try:
            os.makedirs(folder, exist_ok=True)
        except OSError:
            pass
    atomic_write_json(C.MODEL_AUTOFIT_FILE, data)


def state(ep_id: str) -> Optional[Dict[str, Any]]:
    with _LOCK:
        st = _load().get(str(ep_id or ""))
    return dict(st) if st else None


def _put(ep_id: str, st: Optional[Dict[str, Any]]) -> None:
    with _LOCK:
        data = _load()
        if st is None:
            if data.pop(str(ep_id), None) is None:
                return
        else:
            data[str(ep_id)] = {**st, "updated_at": time.time()}
        _save(data)
    if not (st or {}).get("waiting"):
        _unpause(ep_id)
    _ping(ep_id)


def forget(ep_id: str) -> bool:
    """Manual change: end a run / reduced / gave-up state. True when there was one."""
    had = state(ep_id) is not None
    if had:
        _put(ep_id, None)
        logger.info("Host %s: auto-fit state cleared (manual change)", ep_id)
    return had


def _ping(ep_id: str) -> None:
    try:
        from src.app import status
        status.changed("", ids=[f"model_host:{ep_id}"], what="model_host")
    except Exception:
        logger.debug("auto-fit status ping not sent", exc_info=True)


# ── plan ──────────────────────────────────────────────────────────────────

def _int(v: Any) -> Optional[int]:
    return v if isinstance(v, int) and not isinstance(v, bool) else None


def _ctx_label(n: int) -> str:
    return f"{round(n / 1000)}k"


def plan_steps(profile: Dict[str, Any]) -> List[Dict[str, Any]]:
    """Tries from the profile that failed: [{"changes", "detail"}], at most MODEL_AUTOFIT_MAX_ATTEMPTS."""
    conc = _int(profile.get("concurrency"))
    ctx = _int(profile.get("max_context"))
    steps: List[Dict[str, Any]] = []
    floor = C.MODEL_AUTOFIT_CONCURRENCY_FLOOR
    if conc is not None and conc > floor:
        conc = floor
        steps.append({"changes": {"concurrency": floor},
                      "detail": f"Retrying with {floor} concurrent requests"})
    while ctx is not None and len(steps) < C.MODEL_AUTOFIT_MAX_ATTEMPTS:
        step = C.MODEL_AUTOFIT_CONTEXT_STEP
        smaller = int(ctx * (1 - C.MODEL_AUTOFIT_CONTEXT_SHRINK)) // step * step
        if smaller < C.MODEL_AUTOFIT_MIN_CONTEXT or smaller >= ctx:
            break
        ctx = smaller
        changes = {"max_context": ctx}
        if conc is not None and steps and "concurrency" in steps[0]["changes"]:
            changes["concurrency"] = conc
        steps.append({"changes": changes, "detail": f"Retrying with a {_ctx_label(ctx)} context window"})
    return steps[:C.MODEL_AUTOFIT_MAX_ATTEMPTS]


# ── signals ───────────────────────────────────────────────────────────────

def _failed(view: Dict[str, Any]) -> bool:
    return (view.get("phase") or {}).get("phase") == "failed" or view.get("runtime") == "failed"


def _start_record(view: Dict[str, Any]) -> Optional[Dict[str, Any]]:
    mem = view.get("memory")
    return mem if isinstance(mem, dict) and mem.get("source") == "start" else None


def _load_failure(view: Dict[str, Any]) -> Optional[Dict[str, Any]]:
    """Newest router load that failed for memory: its model row's record (``model`` set), or None."""
    found = []
    for row in view.get("models") or []:
        mem = row.get("memory") if isinstance(row, dict) else None
        if row.get("failed") and isinstance(mem, dict) and mem.get("source") == "load" and mem.get("fits") is False:
            found.append({**mem, "model": mem.get("model") or row.get("key") or row.get("id")})
    return max(found, key=lambda m: str(m.get("at") or "")) if found else None


def failure_record(view: Dict[str, Any]) -> Optional[Dict[str, Any]]:
    """The start (runtime failed) or router load that did not fit, or None."""
    mem = _start_record(view)
    if _failed(view) and mem and mem.get("fits") is False:
        return mem
    return None if _failed(view) else _load_failure(view)


def fit_failure(view: Dict[str, Any]) -> bool:
    """A start or a router load whose record says the settings did not fit."""
    return failure_record(view) is not None


def _matches(prof: Optional[Dict[str, Any]], changes: Dict[str, Any]) -> bool:
    return bool(prof) and all(prof.get(k) == v for k, v in changes.items())


def _runs_with(view: Dict[str, Any], changes: Dict[str, Any], handled_at: Any) -> bool:
    """The try came up: running with its values, or a newer start record that fits with them. A model's
    load try: that model loaded with them."""
    key = changes.get("model")
    if key:
        from src.models import room_estimate as room
        row = room.find_model(view.get("models"), key) or {}
        if row and "state" in row:
            vals = {k: v for k, v in changes.items() if k != "model"}
            return row.get("state") == "loaded" and _matches(row.get("running_settings") or row.get("settings"), vals)
    if view.get("running") and not _failed(view) and _matches(view.get("running_profile"), changes):
        return True
    mem = _start_record(view)
    return bool(mem and mem.get("fits") is True and mem.get("at") != handled_at
                and _matches(mem.get("profile"), changes))


# ── run ───────────────────────────────────────────────────────────────────

def _host_lock(ep_id: str) -> asyncio.Lock:
    lock = _HOST_LOCKS.get(ep_id)
    if lock is None:
        lock = _HOST_LOCKS[ep_id] = asyncio.Lock()
    return lock


def _note_activity(ep_id: str, name: Optional[str], host: str = "", detail: str = "") -> None:
    """Starting / restoring phase of a host for Running (None = neither). Pings on a change."""
    now = time.time()
    with _LOCK:
        cur = _ACTIVITY.get(ep_id)
        if name is None:
            if _ACTIVITY.pop(ep_id, None) is None:
                return
        else:
            same = bool(cur) and cur["state"] == name
            _ACTIVITY[ep_id] = {"state": name, "host": host or (cur or {}).get("host") or ep_id, "detail": detail,
                                "since": cur["since"] if same else now, "at": now}
            if same and cur.get("detail") == detail:
                return
    _ping(ep_id)


def _view_activity(ep: Any, ep_id: str, view: Dict[str, Any]) -> None:
    phase = view.get("phase") if isinstance(view.get("phase"), dict) else {}
    name = phase.get("phase")
    if view.get("asleep") or name not in ("starting", "restoring"):
        _note_activity(ep_id, None)
        return
    total = phase.get("restore_total")
    detail = f"{phase.get('restored', 0)} of {total}" if name == "restoring" and total else ""
    _note_activity(ep_id, name, getattr(ep, "name", "") or "", detail)


async def test_fit(ep: Any, candidate: Dict[str, Any]) -> Dict[str, Any]:
    """Test fit (hosts.fit_profile) shown in Running while it runs (model_host record, testing)."""
    from src.models import hosts as mh
    ep_id = str(getattr(ep, "id", "") or "")
    with _LOCK:
        _TESTING[ep_id] = {"host": getattr(ep, "name", "") or ep_id, "since": time.time()}
    _ping(ep_id)
    try:
        return await mh.fit_profile(ep, candidate)
    finally:
        with _LOCK:
            _TESTING.pop(ep_id, None)
        _ping(ep_id)


def note_view(ep: Any, view: Dict[str, Any]) -> None:
    """A profile was read (Models window): act on it in the background. Never raises."""
    ep_id = str(getattr(ep, "id", "") or "")
    if ep_id and isinstance(view, dict):
        try:
            _view_activity(ep, ep_id, view)
        except Exception:
            logger.debug("host phase not noted", exc_info=True)
    st = state(ep_id)
    if not ep_id or not isinstance(view, dict) or view.get("asleep"):
        return
    if not (fit_failure(view) or (st and st.get("state") == "retrying")):
        return
    try:
        task = asyncio.get_running_loop().create_task(observe(ep, view))
    except RuntimeError:
        return
    _TASKS.add(task)
    task.add_done_callback(_TASKS.discard)


async def observe(ep: Any, view: Dict[str, Any], *, now: Optional[float] = None) -> Optional[Dict[str, Any]]:
    """Advance the host's auto-fit from one profile view. Returns the state after (None = none). Never raises."""
    ep_id = str(getattr(ep, "id", "") or "")
    if not ep_id or not isinstance(view, dict) or view.get("asleep"):
        return state(ep_id)
    try:
        async with _host_lock(ep_id):
            return await _observe(ep, ep_id, view, time.time() if now is None else now)
    except Exception:
        logger.warning("Host %s: auto-fit step failed", ep_id, exc_info=True)
        return state(ep_id)


async def _observe(ep: Any, ep_id: str, view: Dict[str, Any], now: float) -> Optional[Dict[str, Any]]:
    st = state(ep_id)
    mem = _start_record(view) or {}
    at = mem.get("at")
    current = st.get("state") if st else ""
    if current == "retrying" and st.get("waiting"):
        return await _drain_step(ep, ep_id, st, now)
    if current == "retrying":
        last = (st.get("tried") or [{}])[-1]
        changes = last.get("changes") or {}
        if _runs_with(view, changes, st.get("handled_at")):
            return await _succeeded(ep, ep_id, st, view, now)
        if at and at != st.get("handled_at"):
            if fit_failure(view):
                last["result"] = _short_text(mem)
                st["handled_at"] = at
                st["profile"] = {**(st.get("profile") or {}), **(mem.get("profile") or {})}
                return await _next(ep, ep_id, st, now, view, mem)
            if _failed(view):
                return await _give_up(ep, ep_id, st, "it failed to start for another reason (not memory)", now)
        if now - float(st.get("step_at") or now) > C.MODEL_AUTOFIT_STEP_TIMEOUT_SECONDS:
            return await _give_up(ep, ep_id, st, "a try neither started nor failed in time", now)
        return st
    fail = failure_record(view)
    if current == "gave_up" or fail is None or (st and fail.get("at") == st.get("handled_at")):
        return st
    mem, at = fail, fail.get("at")
    load = mem.get("source") == "load"
    if load:
        from src.models import room_estimate as room
        row = room.find_model(view.get("models"), mem.get("model") or "")
        failed_profile = {**(row.get("settings") or {}), **(mem.get("profile") or {}), "model": mem.get("model")}
    else:
        failed_profile = {**(view.get("profile") or {}), **(mem.get("profile") or {})}
    base = (st or {}).get("base") or {k: failed_profile[k] for k in FIT_KEYS if _int(failed_profile.get(k)) is not None}
    if load:
        base = {**base, "model": failed_profile["model"]}
    exact = room_refusal.deficit_mib(mem) is not None
    st = {"state": "retrying", "host": getattr(ep, "name", "") or ep_id, "base": base, "exact": exact,
          "model": failed_profile.get("model") if load else "", "profile": failed_profile,
          "plan": [] if exact else plan_steps(failed_profile),
          "tried": [{"n": 0, "changes": {k: failed_profile.get(k) for k in FIT_KEYS}, "detail": "Configured size",
                     "result": _short_text(mem)}],
          "handled_at": at, "started_at": now, "step_at": now}
    logger.info("Host %s: %s did not fit (%s); auto-fit starts", st["host"],
                f"load of {st['model']}" if load else "start", _short_text(mem))
    return await _next(ep, ep_id, st, now, view, mem)


def _short_text(mem: Dict[str, Any]) -> str:
    short = _int(mem.get("short_mib"))
    return f"did not fit, {short} MiB short" if short is not None else "did not fit"


def exact_step(prof: Dict[str, Any], deficit_mib: float, bpt: Optional[float]) -> Optional[Dict[str, Any]]:
    """The largest window that fits after a refusal ``deficit_mib`` over: the window less deficit / bytes per
    token, in whole pages; {"changes", "detail"} or {"short_tokens"} when the minimum window cannot fit; None
    without a per-token cost."""
    from src.models.room_refusal import window_tokens
    ctx = _int(prof.get("max_context"))
    if not ctx or not bpt or bpt <= 0:
        return None
    page = C.ROOM_KV_PAGE_TOKENS
    cut = -(-int(deficit_mib * 1024 * 1024) // int(bpt))
    fit = (min(ctx, window_tokens(prof)) - cut) // page * page
    if fit < C.MODEL_AUTOFIT_MIN_CONTEXT:
        return {"short_tokens": cut, "fits_tokens": max(0, fit)}
    if fit >= ctx:
        return None
    return {"changes": {"max_context": fit}, "detail": f"Retrying with a {_ctx_label(fit)} context window (sized "
            f"from the engine's numbers: {round(deficit_mib):,} MiB over)"}


def alternatives(view: Dict[str, Any], prof: Dict[str, Any]) -> List[str]:
    """Changes that would fit where context alone cannot (the engine's numbers, else the estimate)."""
    from src.models import hosts as mh
    out = []
    for change, label in C.ROOM_REFUSAL_ALTERNATIVES:
        if all(prof.get(k) == v for k, v in change.items()):
            continue
        try:
            lc = mh.load_check(view, prof.get("model") or "", {**prof, **change})
        except Exception:
            continue
        verdict = lc["check"]["fits"] if lc["check"] is not None else lc["estimate"].get("fits")
        if verdict is True:
            out.append(label)
    return out


def _exact_next(view: Optional[Dict[str, Any]], mem: Optional[Dict[str, Any]], st: Dict[str, Any]
                ) -> Tuple[Optional[Dict[str, Any]], str]:
    """Next try from the refusal's numbers: (step, "") or (None, why it stops)."""
    prof = dict(st.get("profile") or {})
    conc = _int(prof.get("concurrency"))
    tried = attempts(st)
    model = {"model": st["model"]} if st.get("model") else {}
    floor = C.MODEL_AUTOFIT_CONCURRENCY_FLOOR
    if conc is not None and conc > floor and not tried:
        return {"changes": {**model, "concurrency": floor}, "detail": f"Retrying with {floor} concurrent requests"}, ""
    if any("max_context" in t.get("changes", {}) for t in tried):
        return None, "the context sized from the engine's numbers did not fit either"
    deficit = room_refusal.deficit_mib(mem or {})
    if deficit is None:
        return None, "the last refusal carried no numbers"
    bpt = None
    if view is not None:
        from src.models import hosts as mh
        try:
            bpt = mh.load_check(view, prof.get("model") or "", prof)["estimate"].get("kv_bytes_per_token")
        except Exception:
            bpt = None
    step = exact_step(prof, deficit, bpt)
    if step is None:
        return None, "no KV cost per token is known for these settings"
    if "short_tokens" in step:
        alt = alternatives(view, prof) if view is not None else []
        why = (f"even the smallest context window does not fit ({round(deficit):,} MiB over; the KV window would "
               f"have to shrink by {step['short_tokens']:,} tokens)")
        return None, why + (f"; would fit: {', '.join(alt)}" if alt else
                            "; change spec, concurrency or KV type, or free GPU memory")
    if conc is not None and tried and "concurrency" in tried[-1].get("changes", {}):
        step["changes"]["concurrency"] = tried[-1]["changes"]["concurrency"]
    step["changes"] = {**model, **step["changes"]}
    return step, ""


def attempts(st: Dict[str, Any]) -> List[Dict[str, Any]]:
    """Retries made (the configured start that failed first is not one)."""
    return [t for t in st.get("tried") or [] if t.get("n")]


async def _next(ep: Any, ep_id: str, st: Dict[str, Any], now: float, view: Optional[Dict[str, Any]] = None,
                mem: Optional[Dict[str, Any]] = None) -> Dict[str, Any]:
    from src.models import hosts as mh
    n = len(attempts(st)) + 1
    if st.get("exact") and room_refusal.deficit_mib(mem or {}) is not None:
        step, why = _exact_next(view, mem, st)
        if step is None or n > C.MODEL_AUTOFIT_MAX_ATTEMPTS:
            return await _give_up(ep, ep_id, st, why or f"it did not fit after {len(attempts(st))} tries", now)
    else:
        plan = st.get("plan") or plan_steps(st.get("profile") or {})
        if st.get("model"):
            plan = [{**p, "changes": {"model": st["model"], **p["changes"]}} for p in plan]
        if n > C.MODEL_AUTOFIT_MAX_ATTEMPTS or n > len(plan):
            why = (f"it did not fit after {len(attempts(st))} tries" if attempts(st)
                   else "nothing left to shrink")
            return await _give_up(ep, ep_id, st, why, now)
        step = plan[n - 1]
    st["tried"] = list(st.get("tried") or []) + [{"n": n, "changes": step["changes"], "detail": step["detail"],
                                                  "at": now}]
    st["step_at"] = now
    if st.get("model") and (view or {}).get("running"):
        st["waiting"] = {"since": now}
        _put(ep_id, st)
        _pause(ep_id, st)
        if not st.get("drain_noted"):
            st["drain_noted"] = True
            _put(ep_id, st)
            _notify(ep_id, f"{st.get('host')}: {st['model']} did not load",
                    f"Auto-fit retries {st['model']} with smaller settings ({step['detail'].replace('Retrying with ', '')}). "
                    "NInfer changes a model's settings only with a server restart, so it waits until replies in "
                    "progress on the other models finish; new work is paused until then.")
        return await _drain_step(ep, ep_id, st, now)
    _put(ep_id, st)
    return await _post_try(ep, ep_id, st, now)


def _pause_key(ep_id: str) -> str:
    return f"autofit:{ep_id}"


def _pause(ep_id: str, st: Dict[str, Any]) -> None:
    from core import app_pause
    app_pause.hold(_pause_key(ep_id), by="Auto-fit",
                   reason=f"{st.get('host')} restarts to retry {st.get('model') or 'its model'} once replies in progress finish")


def _unpause(ep_id: str) -> None:
    from core import app_pause
    app_pause.release(_pause_key(ep_id))


async def _busy(ep: Any, ep_id: str) -> Optional[int]:
    """Requests in flight on the host (a fresh status, else the cached one; None = unknown)."""
    from src.models import hosts as mh
    try:
        got = (await mh.statuses([ep], force=True)).get(ep_id)
    except Exception:
        got = None
    return _int(((got or mh.cached_status(ep_id) or {}).get("slots") or {}).get("busy"))


async def _drain_step(ep: Any, ep_id: str, st: Dict[str, Any], now: float) -> Dict[str, Any]:
    """Waiting for the host to go quiet: post the try when no request is in flight (or the wait ran out)."""
    since = float((st.get("waiting") or {}).get("since") or now)
    busy = await _busy(ep, ep_id)
    if busy and now - since < C.MODEL_AUTOFIT_DRAIN_SECONDS:
        return st
    if busy:
        logger.warning("Host %s: auto-fit waited %d s for %d request(s) in flight; restarting anyway",
                       st.get("host"), int(now - since), busy)
    st.pop("waiting", None)
    st["step_at"] = now
    _put(ep_id, st)
    return await _post_try(ep, ep_id, st, now)


async def _post_try(ep: Any, ep_id: str, st: Dict[str, Any], now: float) -> Dict[str, Any]:
    """Write the newest try's profile (a restart / start) and, for a model's load try, load that model."""
    from src.models import hosts as mh
    last = attempts(st)[-1]
    logger.info("Host %s: auto-fit try %d of %d: %s", st.get("host"), last["n"], C.MODEL_AUTOFIT_MAX_ATTEMPTS,
                last["detail"])
    try:
        out = await mh.set_profile(ep, dict(last["changes"]), source="autofit")
        if not out.get("running") and not out.get("restarting") and not out.get("restart_pending"):
            await mh.start_runtime(ep)
        if st.get("model"):
            await mh.model_action(ep, st["model"], "load")
    except mh.ActionError as exc:
        _unpause(ep_id)
        return await _give_up(ep, ep_id, st, f"the host refused a try ({exc})", now)
    _unpause(ep_id)
    return st


async def _succeeded(ep: Any, ep_id: str, st: Dict[str, Any], view: Dict[str, Any], now: float) -> Dict[str, Any]:
    last = attempts(st)[-1]
    last["result"] = "runs"
    running = {**{k: (view.get("running_profile") or {}).get(k) for k in FIT_KEYS}, **last["changes"]}
    out = {**st, "state": "reduced", "running": running, "ended_at": now}
    _put(ep_id, out)
    text = reduced_text(out)
    logger.info("Host %s: auto-fit try %d runs: %s", st.get("host"), last["n"], text)
    _notify(ep_id, f"{st.get('host')} runs reduced", f"{text}. {_tried_text(out)}. "
            "The Models window's Server tab has Try full size again.")
    return out


async def _give_up(ep: Any, ep_id: str, st: Dict[str, Any], why: str, now: float) -> Dict[str, Any]:
    from src.models import hosts as mh
    _unpause(ep_id)
    st.pop("waiting", None)
    base = st.get("base") or {}
    restored = False
    if base:
        try:
            await mh.set_profile(ep, dict(base), source="autofit")
            restored = True
        except mh.ActionError:
            logger.debug("auto-fit: configured values not written back", exc_info=True)
    out = {**st, "state": "gave_up", "reason": why, "ended_at": now, "restored": restored}
    _put(ep_id, out)
    logger.warning("Host %s: auto-fit stopped: %s", st.get("host"), why)
    _notify(ep_id, f"{st.get('host')} did not start: needs you",
            f"The model server did not come up: {why}. {_tried_text(out)}. "
            f"{'Its configured settings are back; ' if restored else ''}change them in the Models window "
            "(Server tab), or free GPU memory and use Start again.")
    return out


def _tried_text(st: Dict[str, Any]) -> str:
    rows = attempts(st)
    if not rows:
        return "No retry made"
    return "Tried: " + "; ".join(f"{t['n']}) {t['detail'].replace('Retrying with ', '')}"
                                 f"{': ' + t['result'] if t.get('result') else ''}" for t in rows)


def _notify(ep_id: str, title: str, body: str) -> None:
    try:
        from src.notify.notifications import spawn
        spawn("model_hosts", title, body, ref=f"model_host:{ep_id}",
              open=f"#open=model_settings&host={ep_id}")
    except Exception:
        logger.debug("auto-fit notice not sent", exc_info=True)


def reduced_text(st: Dict[str, Any]) -> str:
    """"running reduced: 162k context of 180k, 2 concurrent of 4"."""
    base = st.get("base") or {}
    run = st.get("running") or {}
    parts = []
    if run.get("max_context") and base.get("max_context") and run["max_context"] != base["max_context"]:
        parts.append(f"{_ctx_label(run['max_context'])} context of {_ctx_label(base['max_context'])}")
    if run.get("concurrency") and base.get("concurrency") and run["concurrency"] != base["concurrency"]:
        parts.append(f"{run['concurrency']} concurrent of {base['concurrency']}")
    return "running reduced: " + (", ".join(parts) or "smaller settings")


# ── views ─────────────────────────────────────────────────────────────────

def _iso(epoch: Any) -> Optional[str]:
    from src.app.status import _iso as iso
    return iso(epoch)


def public(ep_id: str) -> Optional[Dict[str, Any]]:
    """What the Models window shows, or None."""
    st = state(ep_id)
    if not st or st.get("state") not in C.MODEL_AUTOFIT_STATES:
        return None
    rows = attempts(st)
    return {"state": st["state"], "configured": st.get("base") or {}, "running": st.get("running") or None,
            "attempt": len(rows), "attempts_max": C.MODEL_AUTOFIT_MAX_ATTEMPTS,
            "detail": rows[-1]["detail"] if rows and st["state"] == "retrying" else "",
            "text": reduced_text(st) if st["state"] == "reduced" else (
                f"Did not start: {st.get('reason', '')}" if st["state"] == "gave_up" else
                f"Did not fit; try {len(rows)} of {C.MODEL_AUTOFIT_MAX_ATTEMPTS}: {rows[-1]['detail'] if rows else ''}"),
            "tried": [{"n": t["n"], "detail": t["detail"], "changes": t.get("changes") or {},
                       "result": t.get("result") or ""} for t in rows],
            "reason": st.get("reason") or "", "since": _iso(st.get("started_at")), "ended_at": _iso(st.get("ended_at"))}


def status_records(owner: Any) -> List[Dict[str, Any]]:
    """Running-list records (kind ``model_host``) for admins: a run in progress, or one that stopped."""
    try:
        from src.trust.security import owner_is_admin_or_single_user
        if not owner_is_admin_or_single_user(owner):
            return []
    except Exception:
        return []
    from src.app import status
    out = []
    with _LOCK:
        data = _load()
    for ep_id, st in data.items():
        rows = attempts(st)
        href = f"#open=model_settings&host={ep_id}"
        if st.get("state") == "retrying":
            out.append(status.record("model_host", ep_id, state="waiting", reason="fit",
                                     label=f"{status.label_for('waiting', 'fit')}: try {len(rows)} of "
                                           f"{C.MODEL_AUTOFIT_MAX_ATTEMPTS}",
                                     detail=rows[-1]["detail"] if rows else "", title=st.get("host") or ep_id,
                                     started_at=st.get("started_at"), since=st.get("step_at"), href=href))
        elif st.get("state") == "gave_up":
            out.append(status.record("model_host", ep_id, state="failed", detail=f"Did not start: {st.get('reason')}. "
                                     f"{_tried_text(st)}", title=st.get("host") or ep_id,
                                     started_at=st.get("started_at"), ended_at=st.get("ended_at"), href=href))
    out.extend(_activity_records(status, {r["id"] for r in out}))
    return out


def _activity_records(status: Any, taken: set) -> List[Dict[str, Any]]:
    """Running records of hosts testing a fit, starting or restoring sessions (not already in a fit run)."""
    labels = C.MODEL_HOST_ACTIVITY_LABELS
    cutoff = time.time() - C.MODEL_HOST_ACTIVITY_SECONDS
    with _LOCK:
        testing = {k: dict(v) for k, v in _TESTING.items()}
        activity = {k: dict(v) for k, v in _ACTIVITY.items() if v["at"] >= cutoff}
    try:
        from src.models import hosts as mh
        for ep_id in list(mh._STATUS):
            cached = mh.cached_status(ep_id) or {}
            if ep_id not in activity and not cached.get("stale") and cached.get("runtime_state") == "activating":
                at = cached.get("checked_at") or time.time()
                activity[ep_id] = {"state": "starting", "host": cached.get("name") or ep_id, "detail": "",
                                   "since": at, "at": at}
    except Exception:
        logger.debug("cached host states not read", exc_info=True)
    out = []
    for ep_id in sorted(set(testing) | set(activity)):
        if str(ep_id) in taken:
            continue
        cur = {"state": "testing", **testing[ep_id]} if ep_id in testing else activity[ep_id]
        label = labels[cur["state"]] + (f" · {cur['detail']}" if cur.get("detail") else "")
        out.append(status.record("model_host", ep_id, state="running", label=label, title=cur.get("host") or ep_id,
                                 started_at=cur.get("since"), href=f"#open=model_settings&host={ep_id}"))
    return out


# ── loop ──────────────────────────────────────────────────────────────────

async def tick_all() -> List[Dict[str, Any]]:
    """Maintenance pass: hosts with a run in progress, or whose cached status says the runtime failed."""
    from src.models import hosts as mh
    ids = [k for k, o in mh.load_all_options().items() if int(o.get("control_port") or 0) > 0]
    done = []
    for ep in mh._endpoint_rows(ids):
        ep_id = str(ep.id)
        st = state(ep_id) or {}
        cached = mh.cached_status(ep_id) or {}
        seen_load = _load_failure(mh._PROFILE_SEEN.get(ep_id) or {})
        if st.get("state") != "retrying" and (st.get("state") == "gave_up" or (
                cached.get("runtime_state") != "failed" and not (seen_load and seen_load.get("at") != st.get("handled_at")))):
            continue
        try:
            view = await mh.profile_state(ep)
        except mh.ActionError:
            continue
        after = await observe(ep, view)
        done.append({"endpoint_id": ep_id, "state": (after or {}).get("state")})
    return done


async def restore_full(ep: Any) -> Dict[str, Any]:
    """Try full size again: the configured values back (a manual change), started when not running."""
    from src.models import hosts as mh
    ep_id = str(getattr(ep, "id", "") or "")
    st = state(ep_id)
    if not st or not st.get("base"):
        raise mh.ActionError("No reduced size to undo.", status=400)
    out = await mh.set_profile(ep, dict(st["base"]), source="user")
    if not out.get("running") and not out.get("restarting") and not out.get("restart_pending"):
        await mh.start_runtime(ep)
        out["starting"] = True
    return out
