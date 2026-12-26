"""Extraction child processes (PDFs, big HTML / text / feed bodies), reused.

Child = own GIL (service loop never stalls) and own heap (gone when it exits).
Idle pool of at most WORKER_KEEP, pre-imported; a worker retires after
WORKER_MAX_JOBS jobs, above WORKER_MAX_RSS_MB, or WORKER_IDLE_SECONDS unused.
Busy pool: one-off worker. Timeout or crash kills only that worker.
"""

from __future__ import annotations

import importlib
import multiprocessing as mp
import threading
import time

from . import config

JOBS = {
    "pdf": "webexplorer.pdfsift:pdf_job",
    "pdf_page": "webexplorer.fetcher:pdf_page_job",
    "html": "webexplorer.fetcher:html_job",
    "text": "webexplorer.fetcher:text_job",
}
_PRELOAD = ("pypdfium2", "PIL.Image", "pdfplumber", "lxml.html", "html5lib", "trafilatura",
            "webexplorer.fetcher", "webexplorer.pdfsift", "webexplorer.sanitize", "webexplorer.staticcss",
            "webexplorer.figures")


class WorkerTimeout(Exception):
    pass


class WorkerCrashed(Exception):
    pass


def _main(conn) -> None:
    for name in _PRELOAD:
        try:
            importlib.import_module(name)
        except Exception:  # noqa: BLE001
            pass
    from .fetcher import release_memory
    while True:
        try:
            target, args = conn.recv()
        except (EOFError, OSError):
            return
        mod, _, fn = target.partition(":")
        result = getattr(importlib.import_module(mod), fn)(*args)
        try:
            conn.send(result)
        except Exception as e:  # noqa: BLE001
            conn.send(("exc", RuntimeError(f"{type(e).__name__} sending result")))
        del result
        release_memory()


class _Worker:
    def __init__(self):
        ctx = mp.get_context("spawn")
        self.conn, child = ctx.Pipe(duplex=True)
        self.proc = ctx.Process(target=_main, args=(child,), daemon=True, name="webexplorer-worker")
        self.proc.start()
        child.close()
        self.jobs = 0
        self.last_used = time.monotonic()

    def rss_mb(self) -> int:
        try:
            with open(f"/proc/{self.proc.pid}/status") as f:
                for line in f:
                    if line.startswith("VmRSS:"):
                        return int(line.split()[1]) // 1024
        except (OSError, ValueError, IndexError):
            pass
        return 0

    def kill(self) -> None:
        try:
            if self.proc.is_alive():
                self.proc.kill()
            self.proc.join(2)
        except Exception:  # noqa: BLE001
            pass
        try:
            self.conn.close()
        except OSError:
            pass


_LOCK = threading.Lock()
_IDLE: list[_Worker] = []
_reaper: threading.Thread | None = None
_STOP = threading.Event()


def _take() -> _Worker:
    with _LOCK:
        while _IDLE:
            w = _IDLE.pop()
            if w.proc.is_alive():
                return w
            w.kill()
    return _Worker()


def _give(w: _Worker) -> None:
    global _reaper
    w.jobs += 1
    w.last_used = time.monotonic()
    if (w.jobs >= config.WORKER_MAX_JOBS or not w.proc.is_alive()
            or w.rss_mb() > config.WORKER_MAX_RSS_MB):
        w.kill()
        return
    with _LOCK:
        if len(_IDLE) >= config.WORKER_KEEP:
            w.kill()
            return
        _IDLE.append(w)
        if _reaper is None:
            _reaper = threading.Thread(target=_reap, daemon=True, name="webexplorer-worker-reaper")
            _reaper.start()


def _reap() -> None:
    """Retire unused workers; thread ends with the pool empty (no idle wakeups)."""
    global _reaper
    me = threading.current_thread()
    while not _STOP.wait(max(1.0, config.WORKER_IDLE_SECONDS / 4)):
        now = time.monotonic()
        with _LOCK:
            old = [w for w in _IDLE if now - w.last_used >= config.WORKER_IDLE_SECONDS]
            for w in old:
                _IDLE.remove(w)
            empty = not _IDLE
            if empty and _reaper is me:
                _reaper = None
        for w in old:
            w.kill()
        if empty:
            return


def shutdown() -> None:
    """Kill idle workers and the reaper (tests, service exit)."""
    global _reaper
    with _LOCK:
        old = list(_IDLE)
        _IDLE.clear()
        reaper, _reaper = _reaper, None
    if reaper is not None and reaper.is_alive():
        _STOP.set()
        reaper.join(5)
        _STOP.clear()
    for w in old:
        w.kill()


def run(job: str, args: tuple, timeout_s: float):
    """``job(*args)`` in a worker -> its return value. WorkerTimeout / WorkerCrashed."""
    if job not in JOBS:
        raise ValueError(f"unknown worker job {job!r}")
    w = _take()
    try:
        w.conn.send((JOBS[job], args))
        if not w.conn.poll(timeout_s):
            raise WorkerTimeout(f"exceeded {timeout_s:g}s")
        result = w.conn.recv()
    except WorkerTimeout:
        w.kill()
        raise
    except (EOFError, OSError, BrokenPipeError) as e:
        w.kill()
        raise WorkerCrashed("worker died") from e
    except BaseException:
        w.kill()
        raise
    _give(w)
    return result
