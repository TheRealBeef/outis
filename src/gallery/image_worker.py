"""Image decoding in limited worker processes."""
from __future__ import annotations

import json
import logging
import os
import select
import subprocess
import sys
import threading
import time
from pathlib import Path
from typing import Any, Dict, List, Optional, Tuple, Union

logger = logging.getLogger(__name__)

FAILED_HEADER = "X-Image-Failed"
_CHILD = Path(__file__).with_name("image_worker_child.py")

Source = Union[bytes, bytearray, str, os.PathLike]

_MESSAGES = {
    "too_large": "The image is too large to open ({pixels} pixels at most).",
    "upscale_too_large": "The upscaled image would be too large ({upscale} pixels at most).",
    "memory": "The image needs more memory to open than allowed; it may be a decompression bomb.",
    "timeout": "Opening the image took too long and was stopped.",
    "crashed": "The image reader stopped on this file; it may be damaged or a decompression bomb.",
    "invalid": "The file is not an image that can be read, or it is damaged.",
}


class ImageFailed(ValueError):
    """Decode failed. ``str()`` user sentence; ``detail`` logs only."""

    def __init__(self, kind: str, detail: str = ""):
        from src import constants as c
        self.kind = kind
        self.detail = detail
        super().__init__(_MESSAGES.get(kind, _MESSAGES["invalid"]).format(
            pixels=f"{c.IMAGE_WORKER_MAX_PIXELS:,}", upscale=f"{c.IMAGE_UPSCALE_MAX_OUTPUT_PIXELS:,}"))


def _limits() -> Tuple[int, int, float, int]:
    from src import constants as c
    return (int(c.IMAGE_WORKER_MEMORY_MB), int(c.IMAGE_WORKER_MAX_PIXELS),
            float(c.IMAGE_WORKER_TIMEOUT_SECONDS), max(1, int(c.IMAGE_WORKER_PROCESSES)))


class _Worker:
    def __init__(self, mem_mb: int, max_pixels: int):
        self.key = (mem_mb, max_pixels)
        self.proc = subprocess.Popen(
            [sys.executable, "-I", str(_CHILD), str(mem_mb), str(max_pixels)],
            stdin=subprocess.PIPE, stdout=subprocess.PIPE, stderr=subprocess.DEVNULL,
            close_fds=True)
        self._buf = bytearray()

    def alive(self) -> bool:
        return self.proc.poll() is None

    def kill(self) -> None:
        try:
            self.proc.kill()
        except OSError:
            pass
        try:
            self.proc.wait(timeout=5)
        except Exception:
            pass
        for stream in (self.proc.stdin, self.proc.stdout):
            try:
                stream.close()
            except Exception:
                pass

    def _fill(self, deadline: float) -> None:
        left = deadline - time.monotonic()
        if left <= 0:
            raise ImageFailed("timeout")
        fd = self.proc.stdout.fileno()
        ready, _, _ = select.select([fd], [], [], left)
        if not ready:
            raise ImageFailed("timeout")
        chunk = os.read(fd, 1 << 20)
        if not chunk:
            raise ImageFailed("crashed")
        self._buf += chunk

    def _read(self, n: int, deadline: float) -> bytes:
        while len(self._buf) < n:
            self._fill(deadline)
        data, self._buf = bytes(self._buf[:n]), self._buf[n:]
        return data

    def _read_line(self, deadline: float) -> bytes:
        while b"\n" not in self._buf:
            if len(self._buf) > 1 << 20:
                raise ImageFailed("crashed", "reply header too long")
            self._fill(deadline)
        return self._read(self._buf.index(b"\n") + 1, deadline)

    def run(self, op: str, args: Dict[str, Any], blob: bytes, timeout: float) -> Tuple[Dict[str, Any], bytes]:
        deadline = time.monotonic() + timeout
        head = json.dumps({"op": op, "args": args, "blob_len": len(blob)}).encode() + b"\n"
        try:
            self.proc.stdin.write(head)
            if blob:
                self.proc.stdin.write(blob)
            self.proc.stdin.flush()
        except (BrokenPipeError, OSError, ValueError):
            raise ImageFailed("crashed", "worker gone")
        line = self._read_line(deadline)
        try:
            reply = json.loads(line)
        except ValueError:
            raise ImageFailed("crashed", "bad reply")
        data = self._read(int(reply.get("blob_len") or 0), deadline) if reply.get("blob_len") else b""
        if not reply.get("ok"):
            raise ImageFailed(str(reply.get("kind") or "invalid"), str(reply.get("message") or ""))
        return reply.get("result") or {}, data


class _Pool:
    def __init__(self):
        self._lock = threading.Lock()
        self._idle: List[_Worker] = []
        self._slots: Optional[threading.BoundedSemaphore] = None
        self._size = 0

    def _semaphore(self, size: int) -> threading.BoundedSemaphore:
        with self._lock:
            if self._slots is None or self._size != size:
                self._slots, self._size = threading.BoundedSemaphore(size), size
            return self._slots

    def run(self, op: str, args: Dict[str, Any], blob: bytes = b"") -> Tuple[Dict[str, Any], bytes]:
        mem_mb, max_pixels, timeout, size = _limits()
        slots = self._semaphore(size)
        slots.acquire()
        worker = None
        try:
            with self._lock:
                while self._idle and worker is None:
                    w = self._idle.pop()
                    if w.alive() and w.key == (mem_mb, max_pixels):
                        worker = w
                    else:
                        w.kill()
            if worker is None:
                worker = _Worker(mem_mb, max_pixels)
            try:
                result = worker.run(op, args, blob, timeout)
            except ImageFailed as exc:
                if exc.kind in ("memory", "timeout", "crashed") or not worker.alive():
                    logger.warning("Image worker stopped (%s): %s", exc.kind, exc.detail or op)
                    worker.kill()
                    worker = None
                raise
            return result
        finally:
            if worker is not None:
                with self._lock:
                    self._idle.append(worker)
            slots.release()

    def shutdown(self) -> None:
        with self._lock:
            idle, self._idle = self._idle, []
        for w in idle:
            w.kill()


_POOL = _Pool()


def _source_args(source: Source) -> Tuple[Dict[str, Any], bytes]:
    if isinstance(source, (bytes, bytearray)):
        return {}, bytes(source)
    return {"path": os.fspath(source)}, b""


def _call(op: str, source: Source, **args) -> Tuple[Dict[str, Any], bytes]:
    src_args, blob = _source_args(source)
    if getattr(sys, "frozen", False):
        return _run_here(op, {**src_args, **args}, blob)
    return _POOL.run(op, {**src_args, **args}, blob)


def _run_here(op: str, args: Dict[str, Any], blob: bytes) -> Tuple[Dict[str, Any], bytes]:
    """Frozen build: jobs run in-app, pixel limit only."""
    import warnings
    from PIL import Image
    from src.gallery import image_worker_child as child
    _mem, max_pixels, _timeout, _size = _limits()
    old = Image.MAX_IMAGE_PIXELS
    Image.MAX_IMAGE_PIXELS = max_pixels
    try:
        with warnings.catch_warnings():
            warnings.simplefilter("error", Image.DecompressionBombWarning)
            return child._JOBS[op](args, blob)
    except MemoryError:
        raise ImageFailed("memory")
    except (Image.DecompressionBombError, Image.DecompressionBombWarning) as exc:
        raise ImageFailed("too_large", str(exc))
    except Exception as exc:
        raise ImageFailed("invalid", f"{type(exc).__name__}: {exc}")
    finally:
        Image.MAX_IMAGE_PIXELS = old


def info(source: Source, *, decode: bool = False, exif: bool = False) -> Dict[str, Any]:
    """Size, format, mode, orientation; ``exif`` adds camera/date/GPS."""
    return _call("info", source, decode=decode, exif=exif)[0]


def check(source: Source) -> Dict[str, Any]:
    """Full decode in worker; ``ImageFailed`` if not image or over limits."""
    return info(source, decode=True)


def thumbnail(source: Source, out_path: Union[str, os.PathLike], *, size: int = 320,
              quality: int = 80, short: bool = False, still: bool = False,
              keep_alpha: bool = False, first_frame: bool = False, only_animated: bool = False,
              poster_ms: int = 0) -> Dict[str, Any]:
    """EXIF-rotated JPEG thumbnail (longest side ``size``) to ``out_path``. ``short`` = ``size`` bounds the short
    side; ``still`` fails on animations; ``first_frame``: an animation's first frame instead;
    ``only_animated`` fails on stills; ``keep_alpha`` = WebP for transparent images; ``poster_ms`` (with
    ``first_frame``) = the frame shown at that time instead (a visual's poster: intros start from black).
    Result: width, height, format, animated."""
    return _call("thumbnail", source, out=os.fspath(out_path), size=int(size), quality=int(quality),
                 short=bool(short), still=bool(still), keep_alpha=bool(keep_alpha),
                 first_frame=bool(first_frame), only_animated=bool(only_animated),
                 poster_ms=max(0, int(poster_ms or 0)))[0]


def to_webp(source: Source, *, quality: int = 90) -> Tuple[bytes, int, int]:
    """Still image -> lossy WebP (bytes, width, height); ``ImageFailed`` on animations."""
    result, data = _call("webp", source, quality=int(quality))
    return data, int(result["width"]), int(result["height"])


def frames(out_dir: Union[str, os.PathLike], *, path: Optional[Union[str, os.PathLike]] = None,
           paths: Optional[List[str]] = None, max_side: int = 1280, max_frames: int = 300, start: int = 0,
           size: Optional[Tuple[int, int]] = None, threads: int = 1, raw: bool = False) -> Dict[str, Any]:
    """Decode frames (every frame of ``path``, or the first of each of ``paths`` on ``threads`` threads) into
    ``out_dir/f_<n>.png`` (RGB, RGBA when the source has alpha), scaled to ``max_side``. Result: count,
    width, height, durations, loop, total, alpha."""
    args: Dict[str, Any] = {"out_dir": os.fspath(out_dir), "max_side": int(max_side), "max_frames": int(max_frames),
                            "start": int(start), "threads": int(threads), "raw": bool(raw)}
    if size:
        args["size"] = [int(size[0]), int(size[1])]
    if paths:
        args["paths"] = [os.fspath(p) for p in paths]
        return _call("frames", b"", **args)[0]
    return _call("frames", path, **args)[0]


def model_output(data: bytes, ext: str = "png") -> Tuple[bytes, str]:
    """Image model result as stored: lossy WebP (IMAGE_MODEL_WEBP_QUALITY), else the bytes as given (animation /
    undecodable: the store's own checks decide)."""
    from src import constants as c
    try:
        out, _w, _h = to_webp(data, quality=c.IMAGE_MODEL_WEBP_QUALITY)
    except ImageFailed:
        return data, ext
    return (out, "webp") if out else (data, ext)


def rotate(source: Source, angle: int, *, fmt: str = "PNG",
           quality: Optional[int] = None) -> Tuple[bytes, int, int]:
    """Rotate clockwise ``angle`` degrees -> (bytes, width, height)."""
    result, data = _call("rotate", source, angle=int(angle), format=fmt, quality=quality)
    return data, int(result["width"]), int(result["height"])


def check_upscale(width: int, height: int, scale: float) -> None:
    """Refuse upscale over IMAGE_UPSCALE_MAX_OUTPUT_PIXELS."""
    from src import constants as c
    if int(width) * int(height) * float(scale) ** 2 > c.IMAGE_UPSCALE_MAX_OUTPUT_PIXELS:
        raise ImageFailed("upscale_too_large")


def read_capped(path: Union[str, os.PathLike], max_bytes: Optional[int] = None) -> bytes:
    """Read once; check and decode same buffer (no swap between)."""
    from src import constants as c
    limit = int(max_bytes or 4 * c.IMAGE_REMOTE_RESULT_MAX_BYTES)
    with open(path, "rb") as fh:
        data = fh.read(limit + 1)
    if len(data) > limit:
        raise ImageFailed("too_large", f"file over {limit} bytes")
    return data


async def acheck(source: Source) -> Dict[str, Any]:
    import asyncio
    return await asyncio.to_thread(check, source)


def http_error(exc: ImageFailed):
    """Failed-image response: 422 + ``X-Image-Failed: 1``."""
    from fastapi import HTTPException
    return HTTPException(422, str(exc), headers={FAILED_HEADER: "1"})


def shutdown() -> None:
    _POOL.shutdown()
