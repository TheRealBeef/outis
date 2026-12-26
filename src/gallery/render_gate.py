"""One app-wide limit on visual renders (``VISUAL_RENDER_SLOTS``).

Every ``visuals.render`` call (visual-tool, exports, previews, video render sources) and every SVG poster takes a
slot, so renders queue instead of piling up in threads next to the event loop (Gallery grid froze the app ~100 s).
Re-entrant per thread (a render nested in a render passes). Never blocks the event loop thread: called there it
runs ungated."""
from __future__ import annotations

import asyncio
import threading
from typing import Optional

_SEM: Optional[threading.BoundedSemaphore] = None
_SIZE = 0
_GUARD = threading.Lock()
_LOCAL = threading.local()


from src.gallery.visuals.schema import VisualError


class Busy(VisualError):
    """No render slot within ``VISUAL_RENDER_SLOT_WAIT_SECONDS``."""


def _sem() -> threading.BoundedSemaphore:
    global _SEM, _SIZE
    from src.constants import VISUAL_RENDER_SLOTS
    size = max(1, int(VISUAL_RENDER_SLOTS))
    with _GUARD:
        if _SEM is None or _SIZE != size:
            _SEM, _SIZE = threading.BoundedSemaphore(size), size
        return _SEM


def _on_loop() -> bool:
    try:
        asyncio.get_running_loop()
    except RuntimeError:
        return False
    return True


class slot:
    """``with slot():`` one render. ``wait`` seconds at most (default the constant); Busy past it."""

    def __init__(self, wait: Optional[float] = None):
        self.wait = wait
        self._sem: Optional[threading.BoundedSemaphore] = None

    def __enter__(self):
        depth = getattr(_LOCAL, "depth", 0)
        if depth or _on_loop():
            _LOCAL.depth = depth + 1
            return self
        from src.constants import VISUAL_RENDER_SLOT_WAIT_SECONDS
        sem = _sem()
        wait = VISUAL_RENDER_SLOT_WAIT_SECONDS if self.wait is None else self.wait
        if not sem.acquire(timeout=max(0.0, float(wait))):
            raise Busy("The server is busy rendering other visuals; try again in a few minutes.")
        self._sem = sem
        _LOCAL.depth = 1
        return self

    def __exit__(self, *exc):
        _LOCAL.depth = max(0, getattr(_LOCAL, "depth", 1) - 1)
        if self._sem is not None and not _LOCAL.depth:
            sem, self._sem = self._sem, None
            sem.release()
        return False


def held() -> bool:
    """This thread holds a slot (or is inside an ungated render)."""
    return bool(getattr(_LOCAL, "depth", 0))
