"""CPU-heavy visual work in warm render processes, off the app's GIL.

visual-tool renders (the cutout compile is ~15-45 s of pure Python), inspect_media's SVG looks and SVG posters
run here; the app thread only waits (GIL released) and then saves. A render in an app thread stalled every
request and the event loop (GIL convoy: 300 small SQLite queries took 3-4 s instead of 3 ms).

``run(fn, *args, **kw)``: ``fn`` a module-level function, arguments and result picklable. The caller keeps its
render slot (``render_gate``) while it waits, so slots still bound concurrent renders. Context the renderers read
(``_FORWARD``: asset packs off, bound model, sound markers, narration) goes with the job. Processes start on first
use (forkserver), are reused, and stop after ``VISUAL_RENDER_JOB_IDLE_SECONDS`` unused. Runs in this process when
``VISUAL_RENDER_PROCESS`` is off (tests patch module globals a process cannot see), inside a render process, or
when no process can start here (no start method works: sandbox), logged.
"""
from __future__ import annotations

import logging
import os
import pickle
import sys
import threading
from typing import Any, Optional

logger = logging.getLogger(__name__)

_FORWARD = (("src.gallery.visuals.assets", "OFF"), ("src.gallery.visuals.route_stats", "_MODEL"),
            ("src.gallery.visuals.soundsync", "MARKERS"), ("src.gallery.visuals.lipsync", "NARRATION"),
            ("src.storyboard.rig_pose", "RIG_OWNER"))

_POOL = None
_FAILED: set = set()
_LOCK = threading.Lock()
_BUSY = 0
_TIMER: Optional[threading.Timer] = None
_IN_WORKER = [False]
_RAN = [0]


class Unavailable(Exception):
    """No render process can start here."""


def enabled() -> bool:
    from src import constants as c
    return bool(c.VISUAL_RENDER_PROCESS) and not _IN_WORKER[0]


def ran() -> int:
    return _RAN[0]


def _context() -> list:
    out = []
    for mod, name in _FORWARD:
        m = sys.modules.get(mod)
        var = getattr(m, name, None) if m is not None else None
        if var is not None and var.get() is not None:
            out.append((mod, name, var.get()))
    return out


# ── worker side ───────────────────────────────────────────────────────────

def _init(share: int) -> None:
    from src.constants import VISUAL_RENDER_JOB_NICE
    from src.gallery.visuals import render_pool
    _IN_WORKER[0] = True
    render_pool.share(share)
    try:
        os.nice(VISUAL_RENDER_JOB_NICE)
    except (AttributeError, OSError):
        pass


def _call(blob: bytes) -> Any:
    import contextvars
    import gc
    fn, ctx, args, kw = pickle.loads(blob)
    try:
        return contextvars.Context().run(_run_job, fn, ctx, args, kw)
    except Exception as exc:
        try:
            pickle.loads(pickle.dumps(exc))
        except Exception:  # noqa: BLE001  # an error that cannot travel: its type and text do
            raise RuntimeError(f"{type(exc).__name__}: {exc}") from None
        raise
    finally:
        gc.collect()
        from src.gallery.visuals.render_pool import _trim
        _trim()


def _run_job(fn, ctx, args, kw) -> Any:
    import importlib
    for mod, name, value in ctx:
        getattr(importlib.import_module(mod), name).set(value)
    return fn(*args, **kw)


# ── app side ──────────────────────────────────────────────────────────────

def _pool():
    global _POOL
    from concurrent.futures import ProcessPoolExecutor
    import multiprocessing as mp
    from src.constants import VISUAL_RENDER_JOB_WORKERS, VISUAL_RENDER_SLOTS
    from src.gallery.visuals.render_pool import PRELOAD
    if _POOL is not None:
        return _POOL
    for method in ("forkserver", "spawn"):
        if method in _FAILED:
            continue
        try:
            ctx = mp.get_context(method)
        except ValueError:
            _FAILED.add(method)
            continue
        if method == "forkserver":
            ctx.set_forkserver_preload(PRELOAD)
        size = max(1, int(VISUAL_RENDER_JOB_WORKERS))
        _POOL = ProcessPoolExecutor(max_workers=size, mp_context=ctx, initializer=_init,
                                    initargs=(max(1, int(VISUAL_RENDER_SLOTS)),))
        _POOL._outis_method = method
        _POOL._outis_ran = False
        return _POOL
    raise Unavailable("no process start method works here")


def _drop(failed: bool = False, kill: bool = False) -> None:
    global _POOL
    with _LOCK:
        pool, _POOL = _POOL, None
        if failed and pool is not None and not pool._outis_ran:
            _FAILED.add(pool._outis_method)
    if pool is None:
        return
    if kill:
        stop = getattr(pool, "kill_workers", None) or getattr(pool, "terminate_workers", None)
        if stop is not None:
            try:
                stop()
            except Exception:  # noqa: BLE001
                pass
    pool.shutdown(wait=False, cancel_futures=True)


def _idle_stop() -> None:
    with _LOCK:
        if _BUSY:
            return
        _FAILED.clear()
    _drop()


def _enter():
    global _BUSY, _TIMER
    with _LOCK:
        _BUSY += 1
        if _TIMER is not None:
            _TIMER.cancel()
            _TIMER = None
        return _pool()


def _leave() -> None:
    global _BUSY, _TIMER
    from src.constants import VISUAL_RENDER_JOB_IDLE_SECONDS
    with _LOCK:
        _BUSY = max(0, _BUSY - 1)
        if not _BUSY:
            _TIMER = threading.Timer(VISUAL_RENDER_JOB_IDLE_SECONDS, _idle_stop)
            _TIMER.daemon = True
            _TIMER.start()


def shutdown() -> None:
    """Stop the render processes now (tests, app shutdown)."""
    global _TIMER
    with _LOCK:
        if _TIMER is not None:
            _TIMER.cancel()
            _TIMER = None
    _drop()


def run(fn, *args, **kw):
    """``fn(*args, **kw)`` in a render process; its result, or its error raised here."""
    if not enabled():
        return fn(*args, **kw)
    from concurrent.futures import BrokenExecutor, TimeoutError as FutureTimeout
    from src.constants import VISUAL_RENDER_JOB_SECONDS
    from src.gallery.visuals.schema import VisualError
    try:
        blob = pickle.dumps((fn, _context(), args, kw), protocol=pickle.HIGHEST_PROTOCOL)
    except Exception as exc:  # noqa: BLE001  # something in the call cannot travel (a bug to fix): here
        logger.warning("render job %s cannot go to a render process (%s); running it in the app",
                       getattr(fn, "__name__", fn), exc)
        return fn(*args, **kw)
    for _attempt in range(2):  # a start method that cannot start a process here: the next one
        try:
            pool = _enter()
        except Unavailable as exc:
            _leave()
            logger.warning("no render process can start here (%s); rendering in the app", exc)
            return fn(*args, **kw)
        try:
            try:
                fut = pool.submit(_call, blob)
            except Exception as exc:  # noqa: BLE001
                _drop(failed=True)
                logger.info("render processes (%s) could not start: %s", pool._outis_method, exc)
                continue
            try:
                got = fut.result(timeout=VISUAL_RENDER_JOB_SECONDS)
            except FutureTimeout:
                fut.cancel()
                _drop(kill=True)
                raise VisualError(f"The render took longer than {VISUAL_RENDER_JOB_SECONDS} s and was stopped.")
            except BrokenExecutor:  # the process died mid-job (OOM kill): never re-run in the app
                _drop()
                raise VisualError("The render process stopped (out of memory, or killed); try a smaller size, "
                                  "fewer fps or quality draft.") from None
            except BaseException:
                pool._outis_ran = True
                raise
            pool._outis_ran = True
            _RAN[0] += 1
            return got
        finally:
            _leave()
    logger.warning("no render process could start here; rendering in the app")
    return fn(*args, **kw)
