"""Frames of an animated SVG drawn by headless Chromium (make_video animation clips).

The app sends an animated SVG it wrote (the file the Gallery plays). Each worker page loads it in the Gallery's
own player document (``svgFrameDoc`` in static/js/gallery/mediaDrivers.js: same CSP, the SVG filling the page)
at exactly ``width`` x ``height`` (device scale 1), pauses every animation (CSS through the Web Animations API,
SMIL through pauseAnimations / setCurrentTime: the player's ``seekDoc``) and screenshots frame k at
``start + k / fps``. Same input, same frames.

No network: the page is served from memory and every other request is aborted (fonts and pictures in the SVG
are data: URLs). Browsers stay warm between captures (FRAMES_IDLE_SECONDS); one capture spreads its frames over
FRAMES_WORKERS pages, one browser each (pages of one browser share its compositor: no faster); at most
FRAMES_CONCURRENCY captures at once.

Stream (``records``): per frame ``b"F"`` + index + length + PNG; last record ``b"E"`` + 0 + length + JSON
``{"ok": true, "frames": n}`` or ``{"ok": false, "error": "..."}``.
"""

from __future__ import annotations

import asyncio
import base64
import contextlib
import importlib.util
import io
import json
import logging
import os
import shutil
import struct
import tempfile
import time
from dataclasses import dataclass
from typing import AsyncIterator

from . import config

logger = logging.getLogger(__name__)

FRAME_URL = "http://frames.invalid/frame.html"
FRAME_CSP = "default-src 'none'; style-src 'unsafe-inline'; img-src data: blob:; font-src data:"
_ARGS = [
    "--host-resolver-rules=MAP * ~NOTFOUND",
    "--disable-background-networking", "--disable-component-update", "--disable-sync",
    "--disable-domain-reliability", "--disable-breakpad", "--disable-crash-reporter",
    "--no-first-run", "--no-default-browser-check", "--metrics-recording-only",
    "--disable-dev-shm-usage", "--mute-audio", "--disable-extensions",
    "--disable-features=Translate,OptimizationHints,MediaRouter,DialMediaRouteProvider",
    "--force-color-profile=srgb", "--font-render-hinting=none",
    "--js-flags=--max-old-space-size=256",
]
_DEAD_PROXY = "http://127.0.0.1:9"

_SETUP_JS = r"""
async () => {
  await document.fonts.ready;
  await new Promise(r => requestAnimationFrame(() => requestAnimationFrame(r)));
  const anims = document.getAnimations();
  for (const a of anims) if (a.playState !== 'paused') a.pause();
  const svg = document.querySelector('svg');
  const smil = svg ? svg.querySelectorAll('animate, animateTransform, animateMotion, set').length : 0;
  if (svg && smil && svg.pauseAnimations) svg.pauseAnimations();
  window.__outisFrames = {anims, svg, smil};
  return {css: anims.length, smil, svg: !!svg};
}
"""
_SEEK_JS = r"""
(t) => {
  const s = window.__outisFrames;
  for (const a of s.anims) a.currentTime = t;
  if (s.svg && s.smil && s.svg.setCurrentTime) { s.svg.pauseAnimations(); s.svg.setCurrentTime(t / 1000); }
  return true;
}
"""


class FramesError(Exception):
    """Capture failure; the message is app-facing and carries no page content."""


@dataclass(frozen=True)
class Job:
    svg: str
    width: int
    height: int
    fps: float
    frames: int
    start: float = 0.0
    transparent: bool = True


def available() -> bool:
    return config.FRAMES_ENABLED and importlib.util.find_spec("playwright") is not None


def frame_doc(svg: str) -> str:
    """The Gallery player's frame document around ``svg`` (mediaDrivers.js ``svgFrameDoc``)."""
    import re
    s = re.sub(r"^\s*<\?xml[^>]*\?>", "", svg, flags=re.I)
    s = re.sub(r"<!DOCTYPE[^>]*>", "", s, count=1, flags=re.I)
    return (f'<!DOCTYPE html><html><head><meta http-equiv="Content-Security-Policy" content="{FRAME_CSP}">'
            '<style>html,body{margin:0;height:100%;overflow:hidden;background:transparent}'
            'body>svg{display:block;width:100%;height:100%}</style></head><body>' + s + '</body></html>')


def check(job: Job) -> None:
    """FramesError when the job is outside the limits."""
    if not job.svg or "<svg" not in job.svg[:4096].lower():
        raise FramesError("not an SVG document")
    if len(job.svg.encode("utf-8")) > config.FRAMES_SVG_MAX_BYTES:
        raise FramesError(f"SVG larger than {config.FRAMES_SVG_MAX_BYTES // 1_000_000} MB")
    if job.width * job.height > config.FRAMES_MAX_PIXELS:
        raise FramesError(f"{job.width}x{job.height} is over {config.FRAMES_MAX_PIXELS} pixels a frame")
    if job.frames > config.FRAMES_MAX_FRAMES:
        raise FramesError(f"{job.frames} frames is over {config.FRAMES_MAX_FRAMES}")


def record(kind: bytes, index: int, payload: bytes) -> bytes:
    return kind + struct.pack(">II", index, len(payload)) + payload


def end_record(ok: bool, **info) -> bytes:
    return record(b"E", 0, json.dumps({"ok": ok, **info}).encode("utf-8"))


def _rgba(png: bytes) -> bytes:
    """PNG with an alpha channel (Chromium writes RGB when every pixel is opaque)."""
    if len(png) > 25 and png[25] == 6:
        return png
    from PIL import Image
    with Image.open(io.BytesIO(png)) as im:
        out = io.BytesIO()
        im.convert("RGBA").save(out, format="PNG", compress_level=1)
    return out.getvalue()


class Pool:
    """Warm browsers for frame capture (one Playwright driver), closed when idle."""

    def __init__(self, workers: int | None = None, idle: float | None = None):
        self.workers = max(1, int(workers or config.FRAMES_WORKERS))
        self.idle = float(config.FRAMES_IDLE_SECONDS if idle is None else idle)
        self._pw = None
        self._browsers: list = []
        self._lock = asyncio.Lock()
        self._busy = 0
        self._closer: asyncio.TimerHandle | None = None
        self._slots: asyncio.Semaphore | None = None
        self._home: str | None = None

    def slots(self) -> asyncio.Semaphore:
        if self._slots is None:
            self._slots = asyncio.Semaphore(config.FRAMES_CONCURRENCY)
        return self._slots

    async def browsers(self) -> list:
        async with self._lock:
            if self._closer is not None:
                self._closer.cancel()
                self._closer = None
            if self._pw is None:
                from playwright.async_api import async_playwright
                self._pw = await async_playwright().start()
            live = [b for b in self._browsers if b.is_connected()]
            if self._home is None:
                self._home = tempfile.mkdtemp(prefix="wx-frames-")
            env = {"PATH": os.environ.get("PATH", "/usr/local/bin:/usr/bin:/bin"), "HOME": self._home,
                   "TMPDIR": self._home, "XDG_CONFIG_HOME": self._home, "XDG_CACHE_HOME": self._home,
                   "XDG_DATA_HOME": self._home, "LANG": "C.UTF-8"}
            while len(live) < self.workers:
                try:
                    live.append(await self._pw.chromium.launch(
                        headless=True, chromium_sandbox=config.RENDER_SANDBOX, proxy={"server": _DEAD_PROXY},
                        args=_ARGS, env=env))
                except Exception as e:  # noqa: BLE001  # browser missing / cannot start
                    if live:
                        break
                    raise FramesError(f"the browser could not start ({type(e).__name__})") from e
            self._browsers = live
            return list(live)

    def hold(self) -> None:
        self._busy += 1

    def release(self) -> None:
        self._busy -= 1
        if self._busy <= 0 and self.idle >= 0:
            loop = asyncio.get_running_loop()
            self._closer = loop.call_later(self.idle, lambda: loop.create_task(self._close_idle()))

    async def _close_idle(self) -> None:
        async with self._lock:
            if self._busy > 0:
                return
            await self._close()

    async def _close(self) -> None:
        for b in self._browsers:
            with contextlib.suppress(Exception):
                await b.close()
        self._browsers = []
        if self._pw is not None:
            with contextlib.suppress(Exception):
                await self._pw.stop()
            self._pw = None
        if self._home is not None:
            shutil.rmtree(self._home, ignore_errors=True)
            self._home = None

    async def close(self) -> None:
        async with self._lock:
            await self._close()


async def _page(browser, job: Job, doc: bytes):
    ctx = await browser.new_context(viewport={"width": job.width, "height": job.height}, device_scale_factor=1,
                                    reduced_motion="no-preference", service_workers="block",
                                    accept_downloads=False, java_script_enabled=True)
    try:
        async def route(r):
            if r.request.url == FRAME_URL:
                await r.fulfill(status=200, body=doc, headers={"content-type": "text/html; charset=utf-8",
                                                               "content-security-policy": FRAME_CSP})
            else:
                await r.abort()
        await ctx.route("**/*", route)
        page = await ctx.new_page()
        await page.goto(FRAME_URL, wait_until="load", timeout=config.FRAMES_LOAD_TIMEOUT * 1000)
        info = await page.evaluate(_SETUP_JS)
        cdp = await ctx.new_cdp_session(page)
        if job.transparent:
            await cdp.send("Emulation.setDefaultBackgroundColorOverride", {"color": {"r": 0, "g": 0, "b": 0, "a": 0}})
        if not info.get("svg"):
            raise FramesError("the document has no <svg> element")
        return ctx, page, cdp
    except BaseException:
        with contextlib.suppress(Exception):
            await ctx.close()
        raise


async def capture(job: Job, pool: Pool) -> AsyncIterator[tuple[int, bytes]]:
    """(1-based index, PNG) for each frame, roughly in order (FRAMES_WORKERS pages draw side by side; at most
    2 x workers frames wait). FramesError on failure; closing the iterator stops the pages."""
    check(job)
    doc = frame_doc(job.svg).encode("utf-8")
    pool.hold()
    tasks: list[asyncio.Task] = []
    try:
        browsers = await pool.browsers()
        q: asyncio.Queue = asyncio.Queue(maxsize=2 * len(browsers))
        nxt = [0]

        async def work(browser):
            ctx = None
            try:
                ctx, page, cdp = await _page(browser, job, doc)
                while nxt[0] < job.frames:
                    i = nxt[0]
                    nxt[0] += 1
                    t_ms = (job.start + i / job.fps) * 1000.0
                    await page.evaluate(_SEEK_JS, t_ms)
                    shot = await asyncio.wait_for(cdp.send("Page.captureScreenshot", {"format": "png"}),
                                                  config.FRAMES_FRAME_TIMEOUT)
                    png = base64.b64decode(shot["data"])
                    if job.transparent:
                        png = await asyncio.to_thread(_rgba, png)
                    await q.put((i + 1, png))
            except asyncio.CancelledError:
                raise
            except FramesError as e:
                await q.put(e)
            except asyncio.TimeoutError:
                await q.put(FramesError("a frame took too long to draw"))
            except Exception as e:  # noqa: BLE001  # page crash, browser gone
                logger.warning("webexplorer frames: worker failed (%s)", type(e).__name__)
                await q.put(FramesError(f"the browser failed ({type(e).__name__})"))
            finally:
                if ctx is not None:
                    with contextlib.suppress(Exception):
                        await ctx.close()
                with contextlib.suppress(asyncio.CancelledError):
                    await q.put(None)

        tasks = [asyncio.create_task(work(b)) for b in browsers]
        left = len(tasks)
        deadline = time.monotonic() + config.FRAMES_MAX_SECONDS
        while left:
            item = await asyncio.wait_for(q.get(), max(1.0, deadline - time.monotonic()))
            if item is None:
                left -= 1
            elif isinstance(item, FramesError):
                raise item
            else:
                yield item
    except asyncio.TimeoutError:
        raise FramesError(f"the capture took over {config.FRAMES_MAX_SECONDS} s") from None
    finally:
        for t in tasks:
            t.cancel()
        for t in tasks:
            with contextlib.suppress(BaseException):
                await t
        pool.release()


async def stream(job: Job, pool: Pool) -> AsyncIterator[bytes]:
    """Records of a capture (see module doc); the end record says how it went."""
    t0 = time.monotonic()
    n = 0
    try:
        async for i, png in capture(job, pool):
            n += 1
            yield record(b"F", i, png)
    except FramesError as e:
        yield end_record(False, error=str(e), frames=n)
        return
    if n != job.frames:
        yield end_record(False, error=f"{n} of {job.frames} frames drawn", frames=n)
        return
    took = time.monotonic() - t0
    logger.info("webexplorer frames: %d frames %dx%d in %.1f s", n, job.width, job.height, took)
    yield end_record(True, frames=n, seconds=round(took, 2))
