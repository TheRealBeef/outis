"""Raster encoders for visuals (still / animated WebP, PNG / APNG).

Animations stream through ``FrameWriter``: each frame is encoded on arrival (Pillow still encoder for the changed
rectangle) and muxed by hand into the WebP RIFF / APNG chunk layout, so only the previous frame is held. The app
image has no ffmpeg / img2webp, and Pillow's own ``save_all`` wants every frame first; this needs neither.
Unchanged frames lengthen the previous one; opaque lossless WebP frames mark unchanged pixels transparent and blend.
"""
from __future__ import annotations

import io
import os
import struct
import threading
import zlib
from collections import deque
from typing import BinaryIO, List, Optional, Sequence

MEDIA = {"webp": "image/webp", "png": "image/png"}
_PNG_SIG = b"\x89PNG\r\n\x1a\n"


class TooBig(Exception):
    """Output passed ``max_bytes`` (caller retries lossy or reports)."""

    def __init__(self, written: int):
        super().__init__(written)
        self.written = written


def norm_format(fmt) -> str:
    """``webp`` | ``png``; anything else -> VisualError naming both."""
    from src.constants import VISUAL_DEFAULT_FORMAT, VISUAL_FORMATS
    from src.gallery.visuals.schema import VisualError
    if not fmt:
        from src.gallery.visuals.defaults import current
        fmt = current().fmt or VISUAL_DEFAULT_FORMAT
    name = str(fmt).strip().lower().lstrip(".")
    if name == "apng":
        name = "png"
    if name in ("auto", "svg", "vector"):
        name = VISUAL_DEFAULT_FORMAT
    if name not in VISUAL_FORMATS:
        raise VisualError(f"format must be one of: {', '.join(VISUAL_FORMATS)} (got {fmt!r}).")
    return name


def norm_choice(fmt) -> str:
    """visual-tool ``format`` -> auto | webp | png | svg (missing = the Visuals setting); anything else ->
    VisualError naming the choices."""
    from src.constants import VISUAL_FORMAT_CHOICES, VISUAL_FORMAT_SETTING_DEFAULT
    from src.gallery.visuals.schema import VisualError
    if not fmt:
        from src.gallery.visuals.defaults import current
        fmt = current().fmt or VISUAL_FORMAT_SETTING_DEFAULT
    name = str(fmt).strip().lower().lstrip(".")
    name = {"apng": "png", "vector": "svg", "animated_svg": "svg"}.get(name, name)
    if name == "lottie":
        raise VisualError("format lottie: Lottie is an export of an SVG visual (Gallery item menu, or "
                          "/api/visuals/<id>/export?fmt=lottie); use format svg or auto here.")
    if name not in VISUAL_FORMAT_CHOICES:
        raise VisualError(f"format must be one of: {', '.join(VISUAL_FORMAT_CHOICES)} (got {fmt!r}); auto = SVG "
                          "when every part is vector, else WebP.")
    return name


def encode_still(img, fmt: str, *, lossless: bool = True, quality: int = 85) -> bytes:
    """One frame. WebP lossless (flat art: ~1/3 of PNG)."""
    from src.constants import VISUAL_WEBP_METHOD
    buf = io.BytesIO()
    if fmt == "webp":
        if lossless:
            img.save(buf, format="WEBP", lossless=True, method=VISUAL_WEBP_METHOD)
        else:
            img.save(buf, format="WEBP", lossless=False, quality=int(quality), method=4)
    else:
        img.save(buf, format="PNG", optimize=True)
    return buf.getvalue()


def loop_count(loop) -> int:
    """Container loop count: 0 = forever, n = play n times."""
    if loop is True or loop is None:
        return 0
    if loop is False:
        return 1
    return max(0, int(loop))


def _riff_chunks(data: bytes):
    pos = 12
    while pos + 8 <= len(data):
        tag, size = data[pos:pos + 4], int.from_bytes(data[pos + 4:pos + 8], "little")
        yield tag, data[pos + 8:pos + 8 + size]
        pos += 8 + size + (size & 1)


def _chunk(tag: bytes, body: bytes) -> bytes:
    return tag + struct.pack("<I", len(body)) + body + (b"\0" if len(body) & 1 else b"")


def _png_chunk(tag: bytes, body: bytes) -> bytes:
    return struct.pack(">I", len(body)) + tag + body + struct.pack(">I", zlib.crc32(tag + body) & 0xFFFFFFFF)


def _png_idat(img) -> bytes:
    from src.constants import VISUAL_APNG_COMPRESS
    buf = io.BytesIO()
    img.save(buf, format="PNG", compress_level=VISUAL_APNG_COMPRESS)
    data, pos, out = buf.getvalue(), 8, []
    while pos + 8 <= len(data):
        size = int.from_bytes(data[pos:pos + 4], "big")
        if data[pos + 4:pos + 8] == b"IDAT":
            out.append(data[pos + 8:pos + 8 + size])
        pos += 12 + size
    return b"".join(out)


def _u24(v: int) -> bytes:
    return int(v).to_bytes(3, "little")


_POOL = None
_POOL_LOCK = threading.Lock()


def threads() -> int:
    from src.constants import VISUAL_ENCODE_THREADS
    return max(1, min(int(VISUAL_ENCODE_THREADS), os.cpu_count() or 1))


def pool():
    """Shared frame-encode threads (Pillow's WebP / PNG encoders drop the GIL); None on one CPU."""
    global _POOL
    if threads() < 2:
        return None
    with _POOL_LOCK:
        if _POOL is None:
            from concurrent.futures import ThreadPoolExecutor
            _POOL = ThreadPoolExecutor(threads(), thread_name_prefix="visual-encode")
        return _POOL


def _webp_body(part, lossless: bool, quality: int, method: int, lossy_method: int = 4) -> bytes:
    buf = io.BytesIO()
    if lossless:
        part.save(buf, format="WEBP", lossless=True, method=method, exact=False)
    else:
        part.save(buf, format="WEBP", lossless=False, quality=quality, method=lossy_method)
    return b"".join(_chunk(tag, data) for tag, data in _riff_chunks(buf.getvalue())
                    if tag in (b"ALPH", b"VP8 ", b"VP8L"))


def prefetch(load, count: int, ahead: Optional[int] = None):
    """Yield load(0) .. load(count - 1) in order, decoding up to ``ahead`` frames in the encode pool."""
    from src.constants import VISUAL_ENCODE_AHEAD
    ex = pool()
    if ex is None or count < 3:
        for i in range(count):
            yield load(i)
        return
    ahead = max(1, int(ahead or VISUAL_ENCODE_AHEAD))
    q: deque = deque()
    nxt = 0
    try:
        while nxt < count or q:
            while nxt < count and len(q) < ahead:
                q.append(ex.submit(load, nxt))
                nxt += 1
            yield q.popleft().result()
    finally:
        for f in q:
            f.cancel()


class FrameWriter:
    """Stream frames (PIL RGB / RGBA, all one size) into ``fp`` as animated WebP or APNG.

    ``add(frame, ms)`` per frame, ``close()`` -> bytes written. ``fp`` must be seekable (headers patched at the
    end). Raises ``TooBig`` once output passes ``max_bytes``. One distinct frame -> a plain still.
    Changed parts encode in the shared pool (``pool()``), written in order; ``written`` / ``flushed`` lag the
    added frames by at most VISUAL_ENCODE_AHEAD.
    """

    def __init__(self, fp: BinaryIO, fmt: str, size, *, alpha: bool = False, loop=True, lossless: bool = True,
                 quality: int = 85, method: int = 4, max_bytes: Optional[int] = None, lossy_method: int = 4):
        self.fp, self.fmt, self.size, self.alpha = fp, fmt, tuple(size), alpha
        self.lossy_method = int(lossy_method)
        self.lossless, self.quality, self.method, self.max_bytes = lossless, int(quality), method, max_bytes
        self.loops = loop_count(loop)
        self.mode = "RGBA" if alpha else "RGB"
        self.start = fp.tell()
        self.prev = None
        self.pending: Optional[list] = None
        self.queued: deque = deque()
        self.count = 0
        self.flushed = 0
        self.covered = 0
        self.first_end: Optional[int] = None
        self.first_cov = 0
        self.frames_in = 0
        self.written = 0
        self.has_alpha = alpha
        self._header()

    # ── containers ────────────────────────────────────────────────────────────
    def _header(self):
        if self.fmt == "webp":
            self._write(b"RIFF\0\0\0\0WEBP" + _chunk(b"VP8X", b"\0" * 10)
                        + _chunk(b"ANIM", struct.pack("<IH", 0, self.loops)))
        else:
            w, h = self.size
            ihdr = struct.pack(">IIBBBBB", w, h, 8, 6 if self.alpha else 2, 0, 0, 0)
            self._write(_PNG_SIG + _png_chunk(b"IHDR", ihdr))
            self._actl_at = self.fp.tell()
            self._write(_png_chunk(b"acTL", struct.pack(">II", 0, self.loops)))
            self.seq = 0

    def _write(self, b: bytes):
        self.fp.write(b)
        self.written += len(b)
        if self.max_bytes is not None and self.written > self.max_bytes:
            self._cancel()
            raise TooBig(self.written)

    # ── frames ────────────────────────────────────────────────────────────────
    def add(self, img, ms: int):
        from PIL import Image, ImageChops
        if img.mode != self.mode:
            img = img.convert(self.mode)
        if img.size != self.size:
            img = img.resize(self.size, Image.Resampling.LANCZOS)
        if self.alpha:
            a = img.getchannel("A")
            if a.getextrema()[0] == 0:
                img = Image.composite(img, Image.new("RGBA", img.size, (0, 0, 0, 0)), a.point(lambda v: 255 if v else 0))
        self.frames_in += 1
        ms = max(1, int(ms))
        if self.prev is None:
            self._queue(img, 0, 0, blend=False)
            self.prev = img
            self.pending[5] = ms
            return
        box = ImageChops.difference(self.prev, img).getbbox(alpha_only=False)
        if box is None:
            self.pending[5] += ms
            self.pending[8] += 1
            return
        x0, y0, x1, y1 = box
        if self.fmt == "webp":
            x0, y0 = x0 - (x0 & 1), y0 - (y0 & 1)
        part = img.crop((x0, y0, x1, y1))
        blend = False
        if self.fmt == "webp" and self.lossless and not self.alpha:
            diff = ImageChops.difference(self.prev.crop((x0, y0, x1, y1)), part)
            r, g, b = diff.split()
            mask = ImageChops.lighter(ImageChops.lighter(r, g), b).point(lambda v: 255 if v else 0)
            clear = Image.new("RGBA", part.size, (0, 0, 0, 0))
            part = Image.composite(part.convert("RGBA"), clear, mask)
            blend = True
            self.has_alpha = True
        self._queue(part, x0, y0, blend=blend)
        self.pending[5] = ms
        self.prev = img

    def _queue(self, part, x: int, y: int, blend: bool):
        from src.constants import VISUAL_ENCODE_AHEAD
        ex = pool()
        if self.fmt == "webp":
            job = (_webp_body, part, self.lossless, self.quality, self.method, self.lossy_method)
            entry = ["webp", x, y, part.width, part.height, 0, 0 if blend else 2, None, 1]
        else:
            job = (_png_idat, part)
            entry = ["png", x, y, part.width, part.height, 0, 0, None, 1]
        entry[7] = ex.submit(*job) if ex is not None else job[0](*job[1:])
        self.pending = entry
        self.queued.append(entry)
        self.count += 1
        while len(self.queued) > 1 and (len(self.queued) > VISUAL_ENCODE_AHEAD or not hasattr(
                self.queued[0][7], "done") or self.queued[0][7].done()):
            self._flush(self.queued.popleft())

    def _flush(self, p):
        if p is None:
            return
        if p is self.pending:
            self.pending = None
        _kind, x, y, w, h, ms, flags, body, frames = p
        if hasattr(body, "result"):
            try:
                body = body.result()
            except BaseException:
                self._cancel()
                raise
        self.flushed += 1
        self.covered += frames
        try:
            self._frame_out(x, y, w, h, ms, flags, body)
        finally:
            if self.flushed == 1:
                self.first_end, self.first_cov = self.written, self.covered

    def projected(self, total: int) -> Optional[int]:
        """Size projected for ``total`` added frames from the frames written so far (None before two)."""
        if self.flushed < 2 or self.first_end is None or self.covered <= self.first_cov:
            return None
        per = (self.written - self.first_end) / (self.covered - self.first_cov)
        return int(self.first_end + per * max(0, total - self.first_cov))

    def _frame_out(self, x, y, w, h, ms, flags, body):
        if self.fmt == "webp":
            while ms > 0xFFFFFF:
                head = _u24(x // 2) + _u24(y // 2) + _u24(w - 1) + _u24(h - 1) + _u24(0xFFFFFF) + bytes([flags])
                self._write(_chunk(b"ANMF", head + body))
                ms -= 0xFFFFFF
                self.count += 1
            head = _u24(x // 2) + _u24(y // 2) + _u24(w - 1) + _u24(h - 1) + _u24(ms) + bytes([flags])
            self._write(_chunk(b"ANMF", head + body))
        else:
            while ms > 0xFFFF:
                self._fctl(x, y, w, h, 0xFFFF)
                self._fdat(body)
                ms -= 0xFFFF
                self.count += 1
            self._fctl(x, y, w, h, ms)
            self._fdat(body)

    def _cancel(self):
        for e in self.queued:
            if hasattr(e[7], "cancel"):
                e[7].cancel()
        self.queued.clear()
        self.pending = None

    def _drain(self):
        while self.queued:
            self._flush(self.queued.popleft())

    def _fctl(self, x, y, w, h, ms):
        body = struct.pack(">IIIIIHHBB", self.seq, w, h, x, y, ms, 1000, 0, 0)
        self.seq += 1
        self._write(_png_chunk(b"fcTL", body))

    def _fdat(self, data: bytes):
        if self.seq == 1:
            self._write(_png_chunk(b"IDAT", data))
            return
        self._write(_png_chunk(b"fdAT", struct.pack(">I", self.seq) + data))
        self.seq += 1

    def close(self) -> int:
        """Finish the container; returns bytes written."""
        if self.prev is None:
            raise ValueError("no frames")
        if self.count == 1:
            self._cancel()
            data = encode_still(self.prev, self.fmt, lossless=self.lossless, quality=self.quality)
            self.fp.seek(self.start)
            self.fp.truncate()
            self.written = 0
            self._write(data)
            return self.written
        self._drain()
        end = self.fp.tell()
        if self.fmt == "webp":
            self.fp.seek(self.start + 4)
            self.fp.write(struct.pack("<I", end - self.start - 8))
            w, h = self.size
            flags = 0x02 | (0x10 if self.has_alpha else 0)
            self.fp.seek(self.start + 20)
            self.fp.write(bytes([flags]) + b"\0\0\0" + _u24(w - 1) + _u24(h - 1))
        else:
            self.fp.write(_png_chunk(b"IEND", b""))
            self.written += 12
            end = self.fp.tell()
            self.fp.seek(self._actl_at)
            self.fp.write(_png_chunk(b"acTL", struct.pack(">II", self.count, self.loops)))
        self.fp.seek(end)
        return self.written


def encode_frames(frames: Sequence, fmt: str, durations: List[int], loop=True, *, lossless: bool = True,
                  quality: int = 85, max_bytes: Optional[int] = None) -> bytes:
    """Frames -> animated WebP / APNG (one frame -> still)."""
    from src.constants import VISUAL_WEBP_ANIM_FAST_WORK
    if len(frames) == 1:
        return encode_still(frames[0], fmt, lossless=lossless, quality=quality)
    first = frames[0]
    buf = io.BytesIO()
    method = 4 if len(frames) * first.width * first.height <= VISUAL_WEBP_ANIM_FAST_WORK else 0
    w = FrameWriter(buf, fmt, first.size, alpha="A" in first.getbands(), loop=loop, lossless=lossless,
                    quality=quality, method=method, max_bytes=max_bytes)
    for f, ms in zip(frames, durations):
        w.add(f, ms)
    w.close()
    return buf.getvalue()


def first_frame(data: bytes, fmt: str = "png") -> bytes:
    """Still of an animation's first frame (thumbnail / poster)."""
    from PIL import Image
    with Image.open(io.BytesIO(data)) as im:
        im.seek(0)
        still = im.convert("RGBA" if "A" in im.getbands() else "RGB")
    return encode_still(still, fmt)


def encode_capped(frames: Sequence, fmt: str, durations: List[int], loop=True,
                  max_bytes: Optional[int] = None) -> tuple:
    """In-memory frames -> (bytes, notes): lossless, lossy WebP past VISUAL_SCENE_LOSSY_ABOVE, VisualError over
    the cap (setting image_visual_max_mb)."""
    from src.constants import VISUAL_SCENE_LOSSY_ABOVE, VISUAL_SCENE_LOSSY_QUALITIES
    from src.gallery.visuals.scene import output_cap, size_text
    from src.gallery.visuals.schema import VisualError
    cap = int(max_bytes or output_cap())
    above = min(cap, VISUAL_SCENE_LOSSY_ABOVE)
    passes = [(True, 85, cap if fmt == "png" else above)]
    if fmt == "webp":
        passes += [(False, q, cap) for q in VISUAL_SCENE_LOSSY_QUALITIES]
    reached = 0
    for lossless, q, limit in passes:
        try:
            data = encode_frames(frames, fmt, durations, loop, lossless=lossless, quality=q, max_bytes=limit)
        except TooBig as exc:
            reached = exc.written
            continue
        if len(data) > limit:
            reached = len(data)
            continue
        return data, ([] if lossless else [f"encoded as lossy WebP (quality {q}): lossless was over "
                                           f"{size_text(above)}"])
    raise VisualError(f"The {'animation' if len(frames) > 1 else 'image'} is over {size_text(cap)} (reached "
                      f"{size_text(reached)}): fewer frames, lower fps or a smaller size. Cap: Settings > Roles > Image > Options > Advanced > "
                      f"Max visual size ({size_text(cap)}).")
