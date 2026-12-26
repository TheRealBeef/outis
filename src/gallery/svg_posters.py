"""Grid posters of SVG visual-tool files, never drawn inside a request.

A poster is the saved file's own frame at its poster time (``poster_ms`` in the spec beside it): the picture an
SVG carries inside (raster-in-SVG), else the SVG frozen at that time (svgfreeze) drawn by rsvg. No re-render of
the spec (a cutout compile took ~55 s; a Gallery grid of them froze the app). Made when visual-tool saves
(``store_image`` / ``write_spec`` -> core hook ``visual.svg_poster_made``); a file without one is queued for one
low-priority worker thread and served as itself meanwhile (``thumb_for`` -> hook ``visual.svg_poster``). Each
poster takes a render slot (``src/gallery/render_gate.py``).
Cache: ``VAULT_THUMB_DIR`` (``vault.gallery._thumb_home``).
"""
from __future__ import annotations

import logging
import os
import queue as _queue
import threading
import time
from pathlib import Path
from typing import Optional, Tuple

logger = logging.getLogger(__name__)

_Q: "_queue.Queue[str]" = _queue.Queue()
_PENDING: set = set()
_LOCK = threading.Lock()
_IDLE = threading.Condition(_LOCK)
_WORKER: Optional[threading.Thread] = None


def _stem(path: Path) -> Optional[Tuple[Path, str]]:
    """(thumb folder, file-version stem) of ``path``, or None (outside the vault, unreadable)."""
    from src import constants as c
    from src.vault import gallery as vg
    try:
        st = path.stat()
    except OSError:
        return None
    folder = vg._thumb_home(path)
    if folder is None:
        return None
    poster = vg._poster_ms(path)
    return folder, f"{st.st_mtime_ns}-{st.st_size}-{c.VAULT_THUMB_SIDE}-svg" + (f"-p{poster}" if poster else "")


def _hit(folder: Path, stem: str) -> Optional[Tuple[Path, str]]:
    for ext, media in ((".jpg", "image/jpeg"), (".webp", "image/webp")):
        p = folder / (stem + ext)
        if p.is_file():
            return p, media
    return None


def _has_spec(path: Path) -> bool:
    from src.constants import VISUAL_SPEC_SUFFIX
    spec = path.with_name(path.name + VISUAL_SPEC_SUFFIX)
    return spec.is_file() and not spec.is_symlink()


def cached(path: Path) -> Tuple[Optional[Tuple[Path, str]], bool]:
    """Request side, no drawing: ((poster, media type) or None, settled). ``settled`` False = not made yet."""
    path = Path(path)
    at = _stem(path)
    if at is None:
        return None, True
    folder, stem = at
    hit = _hit(folder, stem)
    if hit is not None:
        return hit, True
    if (folder / (stem + ".orig")).exists() or not _has_spec(path):
        return None, True
    return None, False


def lookup(path: Path) -> Optional[Tuple[Path, str]]:
    """(poster, media type) of SVG visual ``path`` when made; else queued and None (the SVG served as itself)."""
    hit, settled = cached(path)
    if hit is None and not settled:
        enqueue(path)
    return hit


def _still(data: bytes, poster_ms: int) -> Optional[Tuple[bytes, int]]:
    """(picture bytes, poster_ms to pick in it) of the SVG at its poster time, or None (no rasteriser)."""
    from src.constants import VAULT_SVG_POSTER_RASTER_PX
    from src.gallery.visuals import svgfreeze, svgraw
    inner = svgfreeze.raster_inside(data)
    if inner is not None:
        return inner[0], poster_ms
    if not svgraw.available():
        return None
    frozen = svgfreeze.freeze(data, poster_ms / 1000.0)
    return svgraw.rasterise(frozen, width=VAULT_SVG_POSTER_RASTER_PX), 0


def build(path: Path) -> Optional[Tuple[Path, str]]:
    """Make (or find) the poster of SVG visual ``path``. None = serve the SVG (no spec, too big, not drawable;
    remembered per file version). Never raises."""
    from src import constants as c
    from src.gallery import image_worker, render_gate
    from src.vault import gallery as vg
    path = Path(path)
    keep = out = None
    try:
        if path.suffix.lower() != ".svg" or path.is_symlink() or not path.is_file():
            return None
        at = _stem(path)
        if at is None:
            return None
        folder, stem = at
        hit = _hit(folder, stem)
        if hit is not None:
            return hit
        keep = folder / (stem + ".orig")
        if keep.exists():
            return None
        folder.mkdir(parents=True, exist_ok=True)
        got = None
        if _has_spec(path) and path.stat().st_size <= c.VAULT_SVG_POSTER_MAX_BYTES:
            from src.gallery import render_jobs
            with render_gate.slot():
                try:
                    got = render_jobs.run(_still, path.read_bytes(), vg._poster_ms(path))
                except Exception as exc:  # noqa: BLE001
                    logger.info("SVG poster of %s not drawn: %s", path.name, exc)
        if got is None:
            keep.touch()
            return None
        for old in folder.iterdir():
            if old.is_file() and not old.name.startswith(stem):
                old.unlink(missing_ok=True)
        out = folder / f"{stem}.{threading.get_ident()}.new"
        res = image_worker.thumbnail(got[0], out, size=c.VAULT_THUMB_SIDE, quality=c.VAULT_THUMB_QUALITY,
                                     short=True, keep_alpha=True, first_frame=True, poster_ms=got[1])
        final = folder / (stem + (".webp" if res.get("format") == "WEBP" else ".jpg"))
        os.replace(out, final)
        return final, ("image/webp" if final.suffix == ".webp" else "image/jpeg")
    except Exception as exc:  # noqa: BLE001  # a poster never fails a save or a request
        logger.debug("SVG poster of %s failed", path, exc_info=True)
        for p, touch in ((out, False), (keep, isinstance(exc, image_worker.ImageFailed))):
            try:
                if p is not None:
                    p.touch() if touch else p.unlink(missing_ok=True)
            except OSError:
                pass
        return None


def made(path: Path) -> None:
    """A visual was just saved at ``path``: its poster now (the saving thread is off the event loop)."""
    if str(path).lower().endswith(".svg"):
        build(Path(path))


# ── the queue ─────────────────────────────────────────────────────────────

def _lower_priority() -> None:
    from src.constants import VAULT_SVG_POSTER_NICE
    try:
        os.setpriority(os.PRIO_PROCESS, threading.get_native_id(), VAULT_SVG_POSTER_NICE)
    except (AttributeError, OSError):
        pass


def _work() -> None:
    _lower_priority()
    while True:
        key = _Q.get()
        try:
            build(Path(key))
        finally:
            with _IDLE:
                _PENDING.discard(key)
                _IDLE.notify_all()


def enqueue(path: Path) -> bool:
    """Queue ``path`` for a poster (once while waiting; dropped past VAULT_SVG_POSTER_QUEUE_MAX). True = queued."""
    global _WORKER
    from src.constants import VAULT_SVG_POSTER_QUEUE_MAX
    key = os.path.abspath(os.fspath(path))
    with _LOCK:
        if key in _PENDING or len(_PENDING) >= VAULT_SVG_POSTER_QUEUE_MAX:
            return False
        _PENDING.add(key)
        if _WORKER is None or not _WORKER.is_alive():
            _WORKER = threading.Thread(target=_work, name="svg-posters", daemon=True)
            _WORKER.start()
    _Q.put(key)
    return True


def wait_idle(timeout: float) -> bool:
    """Wait until the queue is empty (tests, shutdown). True = idle."""
    end = time.monotonic() + timeout
    with _IDLE:
        while _PENDING:
            left = end - time.monotonic()
            if left <= 0:
                return False
            _IDLE.wait(left)
    return True
