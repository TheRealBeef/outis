"""uvicorn's server loop wakes every SERVER_TICK_SECONDS, not 10x a second.

Stock ``Server.main_loop`` sleeps 0.1 s between ``on_tick`` calls (Date header once a second,
exit flag); idle that was ~600 wakeups a minute. Here each tick passes a counter that is a
multiple of 10 (Date header refreshed every tick); a shutdown signal wakes the loop at once.
"""
from __future__ import annotations

import asyncio
import inspect
import logging
import signal
import threading

logger = logging.getLogger(__name__)

_PATCHED = {"done": False}


def _wake_on_signals(server, loop, wake) -> None:
    if threading.current_thread() is not threading.main_thread():
        return
    try:
        from uvicorn.server import HANDLED_SIGNALS
    except Exception:
        return
    for sig in HANDLED_SIGNALS:
        try:
            cur = signal.getsignal(sig)
        except (ValueError, OSError):
            continue
        if getattr(cur, "__self__", None) is not server:
            continue

        def chained(signum, frame, _cur=cur):
            _cur(signum, frame)
            try:
                loop.call_soon_threadsafe(wake.set)
            except RuntimeError:
                pass
        try:
            signal.signal(sig, chained)
        except (ValueError, OSError):
            continue


async def _main_loop(self) -> None:
    from src.constants import SERVER_TICK_SECONDS
    wake = asyncio.Event()
    _wake_on_signals(self, asyncio.get_running_loop(), wake)
    counter = 0
    should_exit = await self.on_tick(counter)
    while not should_exit:
        counter = (counter + 10) % 864000
        try:
            await asyncio.wait_for(wake.wait(), timeout=SERVER_TICK_SECONDS)
        except asyncio.TimeoutError:
            pass
        wake.clear()
        should_exit = await self.on_tick(counter)


def install() -> bool:
    """Patch uvicorn.Server once; False (stock loop kept) when its shape is unknown."""
    if _PATCHED["done"]:
        return True
    try:
        from uvicorn.server import Server
    except Exception:
        return False
    try:
        ok = list(inspect.signature(Server.on_tick).parameters) == ["self", "counter"] \
            and inspect.iscoroutinefunction(Server.main_loop)
    except (TypeError, ValueError):
        ok = False
    if not ok:
        logger.info("uvicorn server loop not patched (unknown version)")
        return False
    Server.main_loop = _main_loop
    _PATCHED["done"] = True
    return True
