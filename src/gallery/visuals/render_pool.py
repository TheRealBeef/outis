"""Scene frames rendered in parallel by a bounded process pool.

Each task renders a run of frames from a pickled job payload (``scene._job``: the scene spec, palette, pictures,
fonts, quality); the worker validates the spec again (expressions are closures) and keeps the job's static base
and cached layers between tasks. Frames come back in order as raw pixels. Same pixels as a serial render.
The pool starts on first use (forkserver) and stops after VISUAL_SCENE_POOL_IDLE_SECONDS unused.
"""
from __future__ import annotations

import hashlib
import logging
import os
import pickle
import tempfile
import threading
import time
from collections import deque
from typing import Any, Dict, Iterator, Optional

logger = logging.getLogger(__name__)


class Unavailable(Exception):
    """No process pool here (start failed, broken, payload not picklable): render in this process."""


class Late(Exception):
    """A worker passed the render deadline."""

    def __init__(self, frame: int):
        super().__init__(frame)
        self.frame = frame


_POOL = None
_POOL_SIZE = 0
_FAILED: set = set()
_SERVED = [0]
_LOCK = threading.Lock()
_BUSY = 0
_TIMER: Optional[threading.Timer] = None


def cpus() -> int:
    try:
        return len(os.sched_getaffinity(0))
    except (AttributeError, OSError):
        return os.cpu_count() or 1


_SHARE = [1]
PRELOAD = ["src.gallery.visuals.scene", "src.gallery.visuals.render_pool", "src.gallery.render_jobs"]


def share(n: int) -> None:
    """This process is one of ``n`` render-job processes: its frame pool takes 1/n."""
    _SHARE[0] = max(1, int(n))


def workers_for(frames: int, pixels: int, asked: Optional[int] = None) -> int:
    """Render processes for ``frames`` of ``pixels`` each: 1 (this process) for small work; ``asked`` wins."""
    from src.constants import VISUAL_SCENE_PARALLEL_MIN_WORK, VISUAL_SCENE_RENDER_WORKERS
    if frames < 4:
        return 1
    if asked is not None:
        return max(1, min(int(asked), frames))
    if frames * pixels < VISUAL_SCENE_PARALLEL_MIN_WORK:
        return 1
    return max(1, min(VISUAL_SCENE_RENDER_WORKERS, cpus() - 1, frames) // _SHARE[0])


def _pool(n: int):
    """The shared pool (sized once: the configured worker count, at least ``n``)."""
    global _POOL, _POOL_SIZE
    from concurrent.futures import ProcessPoolExecutor
    import multiprocessing as mp
    from src.constants import VISUAL_SCENE_RENDER_WORKERS
    if _POOL is not None:
        return _POOL
    ctx = None
    for method in ("forkserver", "spawn"):
        if method in _FAILED:
            continue
        try:
            ctx = mp.get_context(method)
            if method == "forkserver":
                ctx.set_forkserver_preload(PRELOAD)
            break
        except ValueError:
            _FAILED.add(method)
    if ctx is None:
        raise Unavailable("no process start method works here")
    size = max(n, min(VISUAL_SCENE_RENDER_WORKERS, cpus() - 1) // _SHARE[0])
    _POOL, _POOL_SIZE = ProcessPoolExecutor(max_workers=size, mp_context=ctx), size
    _POOL._outis_method = ctx.get_start_method()
    _POOL._outis_ran = False
    return _POOL


def _drop_pool(failed: bool = False, kill: bool = False):
    """Stop the pool (the next render starts a new one). ``failed``: its start method could not run a worker
    here, so the next pool tries the next method; ``kill``: end its workers now (hung past the deadline)."""
    global _POOL, _POOL_SIZE
    with _LOCK:
        pool, _POOL, _POOL_SIZE = _POOL, None, 0
        if failed and pool is not None and not getattr(pool, "_outis_ran", False):
            _FAILED.add(getattr(pool, "_outis_method", ""))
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


def _idle_stop():
    with _LOCK:
        if _BUSY:
            return
        _FAILED.clear()
    _drop_pool()


def _enter(n: int):
    global _BUSY, _TIMER
    with _LOCK:
        _BUSY += 1
        if _TIMER is not None:
            _TIMER.cancel()
            _TIMER = None
        return _pool(n)


def _leave():
    global _BUSY, _TIMER
    from src.constants import VISUAL_SCENE_POOL_IDLE_SECONDS
    with _LOCK:
        _BUSY = max(0, _BUSY - 1)
        if not _BUSY:
            _TIMER = threading.Timer(VISUAL_SCENE_POOL_IDLE_SECONDS, _idle_stop)
            _TIMER.daemon = True
            _TIMER.start()


def served() -> int:
    """Frames the pool has rendered in this process so far."""
    return _SERVED[0]


def shutdown():
    """Stop the render processes now (tests, app shutdown)."""
    global _TIMER
    with _LOCK:
        if _TIMER is not None:
            _TIMER.cancel()
            _TIMER = None
    _drop_pool()


# ── worker side ───────────────────────────────────────────────────────────
_JOB: Dict[str, Any] = {"key": None, "job": None}


def _load(ref):
    kind, value = ref
    if kind == "inline":
        return pickle.loads(value)
    with open(value, "rb") as fh:
        return pickle.load(fh)


_WLOCK = threading.Lock()
_WTIMER: list = [None]


def _trim():
    """Give freed heap back to the OS (glibc; no-op elsewhere)."""
    try:
        import ctypes
        ctypes.CDLL("libc.so.6").malloc_trim(0)
    except Exception:
        pass


def _forget():
    with _WLOCK:
        if _JOB["job"] is None:
            return
        _JOB["key"], _JOB["job"] = None, None
    import gc
    gc.collect()
    _trim()


def _arm_forget():
    from src.constants import VISUAL_SCENE_WORKER_FORGET_SECONDS
    old = _WTIMER[0]
    if old is not None:
        old.cancel()
    t = threading.Timer(VISUAL_SCENE_WORKER_FORGET_SECONDS, _forget)
    t.daemon = True
    _WTIMER[0] = t
    t.start()


def _task(ref, key: str, start: int, stop: int, deadline: Optional[float]):
    """Frames start..stop-1 -> [(mode, size, bytes)]."""
    from src.gallery.visuals import scene
    with _WLOCK:
        if _WTIMER[0] is not None:
            _WTIMER[0].cancel()
        if _JOB["key"] != key:
            _JOB["key"], _JOB["job"] = None, None
            _JOB["job"], _JOB["key"] = scene.job_from_payload(_load(ref)), key
        job = _JOB["job"]
        try:
            out = []
            for i in range(start, stop):
                if deadline is not None and time.monotonic() > deadline:
                    raise Late(i)
                img = job.frame(i)
                out.append((img.mode, img.size, img.tobytes()))
            return out
        finally:
            _arm_forget()


# ── parent side ───────────────────────────────────────────────────────────
def frames(payload: Dict[str, Any], count: int, n: int, deadline: Optional[float]) -> Iterator[Any]:
    """PIL frames 0..count-1 in order, rendered by ``n`` processes. Raises Unavailable before the first frame
    when there is no pool (the caller renders itself), Late past the deadline, VisualError from the scene."""
    from concurrent.futures import BrokenExecutor, TimeoutError as FutureTimeout
    from PIL import Image
    from src.gallery.visuals.schema import VisualError
    from src.constants import VISUAL_SCENE_PAYLOAD_INLINE, VISUAL_SCENE_RENDER_CHUNK
    try:
        blob = pickle.dumps(payload, protocol=pickle.HIGHEST_PROTOCOL)
    except Exception as exc:  # something in the spec cannot travel: render here
        raise Unavailable(str(exc))
    key = hashlib.sha1(blob).hexdigest()
    tmp = None
    if len(blob) > VISUAL_SCENE_PAYLOAD_INLINE:
        fd, tmp = tempfile.mkstemp(prefix="outis-scene-", suffix=".pkl")
        with os.fdopen(fd, "wb") as fh:
            fh.write(blob)
        ref = ("file", tmp)
    else:
        ref = ("inline", blob)
    chunk = max(1, min(VISUAL_SCENE_RENDER_CHUNK, -(-count // (n * 3))))
    try:
        for attempt in range(2):  # a start method that cannot start here: the next one, before any frame
            starts = deque(range(0, count, chunk))
            pending: deque = deque()
            yielded = False
            try:
                pool = _enter(n)
            except Exception as exc:
                _leave()
                raise Unavailable(str(exc))
            try:
                while starts or pending:
                    try:
                        while starts and len(pending) < n * 2:
                            a = starts.popleft()
                            pending.append((a, pool.submit(_task, ref, key, a, min(count, a + chunk), deadline)))
                    except Exception as exc:
                        broken = exc
                    else:
                        broken = None
                    try:
                        if broken is not None:
                            raise broken
                        first, fut = pending.popleft()
                        got = fut.result(timeout=_wait(deadline))
                    except (VisualError, Late):
                        raise
                    except FutureTimeout:
                        _drop_pool(kill=True)
                        raise Late(first)
                    except Exception as exc:
                        if exc is not broken and not isinstance(exc, BrokenExecutor):
                            logger.warning("scene render task failed (%s: %s); rendering the rest in-process",
                                           type(exc).__name__, exc)
                            raise Unavailable(f"{type(exc).__name__}: {exc}")
                        # a worker died or never started (start failure, OOM kill): a new pool next time
                        _drop_pool(failed=True)
                        if not getattr(pool, "_outis_ran", False) and not yielded:
                            if attempt == 0:
                                logger.info("scene render processes: %s; trying the next start method", exc)
                                break
                            raise Unavailable(f"no start method could run render processes ({exc})")
                        logger.warning("scene render processes stopped (%s); rendering the rest in-process", exc)
                        raise Unavailable(str(exc))
                    pool._outis_ran = True
                    for mode, size, data in got:
                        yielded = True
                        _SERVED[0] += 1
                        yield Image.frombytes(mode, size, data)
                else:
                    return
            finally:
                for _a, f in pending:
                    f.cancel()
                _leave()
        raise Unavailable("no start method could run render processes")
    finally:
        if tmp:
            try:
                os.unlink(tmp)
            except OSError:
                pass


def _wait(deadline: Optional[float]) -> Optional[float]:
    """Seconds to wait for one task: to the deadline plus a grace (a worker checks it between frames)."""
    if deadline is None:
        return None
    from src.constants import VISUAL_SCENE_POOL_GRACE_SECONDS
    return max(0.0, deadline - time.monotonic()) + VISUAL_SCENE_POOL_GRACE_SECONDS
