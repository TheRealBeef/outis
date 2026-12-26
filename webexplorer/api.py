"""WebExplorer HTTP API.

Bearer WEBEXPLORER_TOKEN; page text untrusted, caller frames it.
"""

from __future__ import annotations

import asyncio
import hmac
import logging
import os
import sqlite3
import threading
from typing import Literal

from fastapi import Depends, FastAPI, HTTPException, Query, Request
from fastapi.concurrency import run_in_threadpool
from fastapi.responses import StreamingResponse
from pydantic import BaseModel, Field

from . import config, frames, render
from .cache import PIPELINE_VERSION, PageCache
from .fetcher import (FetchError, FetchSettings, Page, canonical_url, extract_pdf, is_denied,
                      load_denylist, merge_render, page_denied, page_from_cache, page_json, page_to_cache,
                      process, release_memory, render_retry_worthy, safe_error)

logger = logging.getLogger(__name__)


class _Slots:
    """MAX_CONCURRENCY fetch slots; last one out hands freed heap back to OS
    (big pages leave hundreds of MB in malloc arenas otherwise)."""

    def __init__(self, n: int, trim=release_memory):
        self._sem = threading.BoundedSemaphore(n)
        self._lock = threading.Lock()
        self._busy = 0
        self._trim = trim

    def __enter__(self):
        self._sem.acquire()
        with self._lock:
            self._busy += 1
        return self

    def __exit__(self, *exc):
        with self._lock:
            self._busy -= 1
            idle = self._busy == 0
        self._sem.release()
        if idle:
            self._trim()
        return False


class RenderStep(BaseModel):
    follow: str | None = Field(default=None, max_length=2048)
    action: Literal["open", "more", "next", "dismiss", "scroll"] | None = None
    ref: str | None = Field(default=None, max_length=5)


class FetchRequest(BaseModel):
    url: str = Field(min_length=1, max_length=2048)
    max_chars: int = Field(default=config.MAX_CHARS_DEFAULT, ge=200, le=config.MAX_CHARS_LIMIT)
    refresh: bool = False
    archive: bool | None = None
    # JS render auto | always | never; steps imply render
    render: Literal["auto", "always", "never"] = "auto"
    steps: list[RenderStep] = Field(default_factory=list, max_length=config.RENDER_MAX_STEPS)
    offsite: bool = False


class FramesRequest(BaseModel):
    """Frames of an animated SVG (frames.py)."""
    svg: str = Field(min_length=1)
    width: int = Field(ge=1, le=7680)
    height: int = Field(ge=1, le=7680)
    fps: float = Field(gt=0, le=240)
    frames: int = Field(ge=1)
    start: float = Field(default=0.0, ge=0, le=86_400)
    transparent: bool = True


def _render_denied(cached: dict, deny: set[str]) -> bool:
    """Cached render whose hops reached a since-denylisted domain."""
    r = cached.get("render") or {}
    return any(page_denied(str(st.get("url") or ""), deny) for st in (r.get("steps") or ()))


def _open_cache() -> PageCache | None:
    if not config.CACHE_ENABLED:
        return None
    try:
        return PageCache(config.CACHE_DIR, config.PAGE_TTL_SECONDS, config.CACHE_MAX_MB)
    except (OSError, sqlite3.Error) as e:
        logger.warning("webexplorer: page cache disabled (%s)", type(e).__name__)
        return None


def create_app(settings: FetchSettings | None = None, cache: PageCache | None | bool = True,
               token: str | None = None, denylist_path=None, render_enabled: bool | None = None,
               renderer=None, frames_enabled: bool | None = None, frame_pool=None) -> FastAPI:
    """cache=True opens configured cache. render_enabled None = env + Playwright."""
    fs = settings or FetchSettings.from_config()
    page_cache = _open_cache() if cache is True else (cache or None)
    secret = (os.environ.get(config.TOKEN_ENV, "") if token is None else token).strip()
    deny_path = denylist_path or config.DENYLIST_FILE
    slots = _Slots(config.MAX_CONCURRENCY)
    render_slots = threading.BoundedSemaphore(config.RENDER_CONCURRENCY)
    render_on = render.available() if render_enabled is None else bool(render_enabled)
    frames_on = frames.available() if frames_enabled is None else bool(frames_enabled)
    pool = frame_pool or frames.Pool()

    def run_render(url: str, d: set[str], steps: list[dict], offsite: bool, max_chars: int) -> dict:
        """One render in child process, at most RENDER_CONCURRENCY at once."""
        if not render_slots.acquire(timeout=config.RENDER_QUEUE_SECONDS):
            return {"ok": False, "error": "the renderer is busy", "sections": []}
        try:
            job = {"url": url, "steps": steps, "offsite": offsite, "max_chars": max_chars,
                   "deny": sorted(d), "settings": {"pin": fs.pin, "impersonate": fs.impersonate,
                                                   "user_agent": fs.user_agent}}
            return (renderer or render.run_render)(job)
        finally:
            render_slots.release()
    app = FastAPI(title="WebExplorer", docs_url=None, redoc_url=None, openapi_url=None)

    def require_token(request: Request) -> None:
        if not secret:
            raise HTTPException(503, f"{config.TOKEN_ENV} is not set; WebExplorer refuses all calls")
        got = request.headers.get("authorization", "")
        scheme, _, value = got.partition(" ")
        if scheme.lower() != "bearer" or not hmac.compare_digest(value.strip().encode(), secret.encode()):
            raise HTTPException(401, "bad or missing token")

    def deny() -> set[str]:
        try:
            return load_denylist(deny_path)
        except OSError:
            return set()

    @app.get("/health")
    def health() -> dict:
        return {"status": "ok", "service": config.SERVICE_NAME, "api": config.API_VERSION,
                "pipeline": PIPELINE_VERSION, "tls": fs.impersonate or "httpx",
                "archive_fallback": fs.archive, "pdf": fs.pdf_enabled,
                "cache": page_cache is not None, "token_configured": bool(secret),
                "render": render_on, "frames": frames_on}

    @app.post("/v1/fetch", dependencies=[Depends(require_token)])
    def fetch_page(req: FetchRequest) -> dict:
        d = deny()
        try:
            url = canonical_url(req.url.strip())
        except FetchError as e:
            return page_json(Page("", error=safe_error(e)))
        archive = fs.archive if req.archive is None else bool(req.archive)
        if is_denied(url, d):
            return page_json(Page(url, error="denylisted domain"))
        try:
            steps = render.validate_steps([st.model_dump(exclude_none=True) for st in req.steps])
        except render.RenderError as e:
            return page_json(Page(url, error=str(e)))
        mode = req.render
        if steps and mode == "never":
            return page_json(Page(url, error="steps need rendering (render is never)"))
        if steps and not render_on:
            return page_json(Page(url, error="JavaScript rendering is turned off in WebExplorer"))
        variant = dict(fs.cache_variant(archive), render=mode if render_on else "never",
                       steps=steps, offsite=req.offsite)
        key = page_cache.page_key(url, req.max_chars, variant) if page_cache else None
        if page_cache and not req.refresh:
            hit = page_cache.get(key)
            if hit and not page_denied(hit[0].get("final_url", ""), d) and not _render_denied(hit[0], d):
                return page_json(page_from_cache(url, hit[0]), cached_age=hit[1])
        if steps:
            p = Page(url)
            merge_render(p, run_render(url, d, steps, req.offsite, req.max_chars), "requested", replace=True)
            if p.render and not p.render.get("used"):
                p.error = p.error or f"render failed: {p.render.get('error') or 'unknown'}"
        else:
            p, failed = None, None
            if mode == "always" and render_on:
                p = Page(url)
                merge_render(p, run_render(url, d, [], req.offsite, req.max_chars), "requested", replace=True)
                if not (p.render or {}).get("used"):
                    failed = p.render
                    p = None
            if p is None:
                with slots, fs.client() as client:
                    p = process(url, client, d, req.max_chars, fs, archive=archive)
                if mode == "always":
                    p.render = failed if render_on else {"used": False, "why": "requested",
                                                         "error": "JavaScript rendering is turned off in WebExplorer"}
                elif (mode == "auto" and render_on and p.incomplete and not p.error and not p.archived
                      and p.ctype in ("text/html", "application/xhtml+xml")):
                    merge_render(p, run_render(url, d, [], req.offsite, req.max_chars),
                                 "static read incomplete", replace=False)
        if page_cache and not p.error and not render_retry_worthy(p):
            page_cache.put(key, page_to_cache(p))
        return page_json(p)

    @app.post("/v1/pdf", dependencies=[Depends(require_token)])
    async def pdf(request: Request,
                  max_chars: int = Query(config.MAX_CHARS_DEFAULT, ge=200, le=config.MAX_CHARS_LIMIT)) -> dict:
        if not fs.pdf_enabled:
            raise HTTPException(403, "PDF extraction is disabled (WEBEXPLORER_PDF=0)")
        limit = fs.pdf_max_bytes
        buf = bytearray()
        async for chunk in request.stream():
            buf += chunk
            if len(buf) > limit:
                raise HTTPException(413, f"PDF larger than {limit // 1_000_000} MB limit")

        def run() -> Page:
            with slots:
                return extract_pdf(bytes(buf), max_chars, fs)
        return page_json(await run_in_threadpool(run))

    @app.post("/v1/frames", dependencies=[Depends(require_token)])
    async def svg_frames(req: FramesRequest):
        if not frames_on:
            raise HTTPException(503, "frame capture is turned off in WebExplorer")
        job = frames.Job(svg=req.svg, width=req.width, height=req.height, fps=req.fps, frames=req.frames,
                         start=req.start, transparent=req.transparent)
        try:
            frames.check(job)
        except frames.FramesError as e:
            raise HTTPException(422, str(e))
        slots = pool.slots()
        try:
            await asyncio.wait_for(slots.acquire(), config.FRAMES_QUEUE_SECONDS)
        except asyncio.TimeoutError:
            raise HTTPException(503, "the frame renderer is busy") from None

        async def body():
            try:
                async for chunk in frames.stream(job, pool):
                    yield chunk
            finally:
                slots.release()
        return StreamingResponse(body(), media_type="application/x-outis-frames")

    @app.get("/v1/cache", dependencies=[Depends(require_token)])
    def cache_stats() -> dict:
        if page_cache is None:
            return {"enabled": False}
        return {"enabled": True, **page_cache.stats()}

    @app.delete("/v1/cache", dependencies=[Depends(require_token)])
    def cache_clear() -> dict:
        if page_cache is None:
            return {"enabled": False, "cleared": 0}
        return {"enabled": True, "cleared": page_cache.clear()}

    return app


def _make_default_app() -> FastAPI:
    logging.basicConfig(level=os.environ.get("WEBEXPLORER_LOG_LEVEL", "INFO"),
                        format="%(asctime)s %(levelname)s %(name)s: %(message)s")
    return create_app()


def __getattr__(name: str):
    if name == "app":
        globals()["app"] = _make_default_app()
        return globals()["app"]
    raise AttributeError(name)
