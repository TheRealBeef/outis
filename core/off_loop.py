"""``async def`` routes whose body never awaits run in a worker thread.

Their sync DB / file work (SQLite reads and commits, JSON stores) otherwise ran on the event loop and stalled
every request, stream and ping behind it, up to SQLite's busy timeout when a writer held the lock. The
route keeps its signature and stays a coroutine function for FastAPI and direct callers.

``spawn`` / ``fire``: the one way to start background work (strong refs, failures logged).
"""
from __future__ import annotations

import asyncio
import contextvars
import functools
import logging
import threading
from typing import Any, Callable, Optional


_HOME: dict = {}


def home_loop() -> asyncio.AbstractEventLoop | None:
    """App loop an off_loop route came from (spawn work from its thread); None before the first one."""
    loop = _HOME.get("loop")
    return loop if loop is not None and not loop.is_closed() else None


def off_loop(fn: Callable[..., Any]) -> Callable[..., Any]:
    @functools.wraps(fn)
    async def wrapper(*args: Any, **kwargs: Any) -> Any:
        _HOME["loop"] = asyncio.get_running_loop()
        return await asyncio.to_thread(_drive, fn, args, kwargs)
    return wrapper


def _drive(fn: Callable[..., Any], args: tuple, kwargs: dict) -> Any:
    coro = fn(*args, **kwargs)
    try:
        coro.send(None)
    except StopIteration as stop:
        return stop.value
    coro.close()
    raise RuntimeError(f"{getattr(fn, '__name__', fn)} awaited inside an off_loop route")


_LOG = logging.getLogger(__name__)
_TASKS: set = set()


def _settle(keep: set):
    def done(fut) -> None:
        keep.discard(fut)
        _TASKS.discard(fut)
        if fut.cancelled():
            return
        exc = fut.exception()
        if exc is not None:
            _LOG.warning("background task %s failed", _label(fut), exc_info=exc)
    return done


def _label(fut) -> str:
    get_name = getattr(fut, "get_name", None)
    return get_name() if callable(get_name) else repr(fut)


def spawn(coro, *, keep: Optional[set] = None, name: Optional[str] = None, context=None,
          loop: Optional[asyncio.AbstractEventLoop] = None, thread_fallback: bool = False):
    """Schedule ``coro`` as a task held until done (failures logged) -> Task.
    ``keep``: caller's set also holds it (drain / cancel); ``loop``: that loop, else the running one.
    No loop: ``thread_fallback`` runs it in a daemon thread (-> None), else RuntimeError."""
    if loop is None:
        try:
            loop = asyncio.get_running_loop()
        except RuntimeError:
            if not thread_fallback:
                coro.close()
                raise
            threading.Thread(target=_run_logged, args=(coro, name), daemon=True,
                             name=name or "outis-bg").start()
            return None
    kw = {"name": name} if name else {}
    if context is not None:
        kw["context"] = context
    task = loop.create_task(coro, **kw)
    _TASKS.add(task)
    if keep is not None:
        keep.add(task)
    task.add_done_callback(_settle(keep if keep is not None else _TASKS))
    return task


def _run_logged(coro, name) -> None:
    try:
        asyncio.run(coro)
    except Exception:
        _LOG.warning("background thread %s failed", name or "outis-bg", exc_info=True)


def fire(fn: Callable[..., Any], *args: Any, keep: Optional[set] = None):
    """Run sync ``fn`` in a worker thread (contextvars copied, held until done, failures logged) when on
    the event loop -> Future; inline otherwise -> None."""
    try:
        loop = asyncio.get_running_loop()
    except RuntimeError:
        fn(*args)
        return None
    fut = loop.run_in_executor(None, contextvars.copy_context().run, fn, *args)
    _TASKS.add(fut)
    if keep is not None:
        keep.add(fut)
    fut.add_done_callback(_settle(keep if keep is not None else _TASKS))
    return fut
