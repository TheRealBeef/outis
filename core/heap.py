"""Freed heap memory back to the OS.

glibc keeps freed blocks mapped, so RSS stays at its last peak (agent turns, big wiki views, a model
unload). ``trim()``: gc, then ``malloc_trim(0)``; ``trim_loop`` every HEAP_TRIM_SECONDS.
"""
from __future__ import annotations

import gc
import logging
import sys

logger = logging.getLogger(__name__)

_LIBC = {}


def _malloc_trim():
    if "fn" not in _LIBC:
        fn = None
        if sys.platform.startswith("linux"):
            try:
                import ctypes
                fn = ctypes.CDLL("libc.so.6").malloc_trim
            except (OSError, AttributeError):
                fn = None
        _LIBC["fn"] = fn
    return _LIBC["fn"]


def trim() -> bool:
    """gc + malloc_trim; False where there is no glibc."""
    gc.collect()
    fn = _malloc_trim()
    if fn is None:
        return False
    try:
        fn(0)
    except Exception:
        logger.debug("malloc_trim failed", exc_info=True)
        return False
    return True


async def trim_loop() -> None:
    import asyncio
    from src.constants import HEAP_TRIM_SECONDS
    if _malloc_trim() is None:
        return
    while True:
        await asyncio.sleep(HEAP_TRIM_SECONDS)
        try:
            await asyncio.to_thread(trim)
        except Exception:
            logger.debug("heap trim failed", exc_info=True)
