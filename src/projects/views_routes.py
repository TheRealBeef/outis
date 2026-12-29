"""The pages across all projects: Timeline, Ideas, Weekly review, and one project's Story. Owner-scoped.

- ``GET /api/projects/{pid}/page``: needs you, running, plans, next tasks, newest Log entries (``page.page``);
  ``GET .../entries``: the whole Log.
- ``GET /api/projects/{pid}/glance``: what the Overview shows beside the picture (``board.glance``).
- ``GET /api/projects/timeline?weeks=&back=&one_off=``; ``PATCH /api/projects/{pid}/log`` ``{line, text?, kind?, day?, to?, remove?}``
  -> ``{project_id, line, undo}``; ``POST /api/projects/log/undo`` with that ``undo``.
- ``GET /api/projects/ideas``; ``POST`` ``{text, topic?}``; ``POST .../ideas/place`` ``{from, key, topic}`` ("" = out);
  ``POST .../ideas/suggest`` (background, pings ``ideas``); ``POST .../ideas/{topic}/project`` ``{name, keys?}``.
- ``GET /api/projects/weekly``; ``POST .../weekly/done`` ``{at?}``; ``POST /api/projects/{pid}/keep`` ``{on?}``.
- ``GET /api/projects/{pid}/story``; ``POST .../story/gap`` ``{key, text}`` or ``{key, skip: true}``; ``POST .../story/draft``
  (background, pings ``story``).

Included before the ``/api/projects/{pid}`` routes.
"""
import asyncio
import logging

from fastapi import APIRouter, HTTPException, Request

from core.deps import owner_of
from core.request_body import json_object
from src.projects import board, ideas, log_book, nav, page, spot, story, store as projects
from src.projects.routes import _as_user

logger = logging.getLogger(__name__)
_TASKS: set = set()


async def _run(fn, *args, **kw):
    try:
        return await asyncio.to_thread(_as_user(fn), *args, **kw)
    except (nav.NavError, spot.SpotError, projects.ProjectError) as exc:
        raise HTTPException(exc.status, str(exc))


def _background(coro) -> None:
    async def quiet():
        try:
            await coro
        except projects.ProjectError as exc:
            logger.info("project page run stopped: %s", exc)
        except Exception:
            logger.warning("project page run failed", exc_info=True)
    task = asyncio.create_task(quiet())
    _TASKS.add(task)
    task.add_done_callback(_TASKS.discard)


def setup_project_views_routes() -> APIRouter:
    router = APIRouter(prefix="/api/projects", tags=["projects"])

    @router.get("/timeline")
    async def timeline(request: Request, weeks: int = 0, back: int = 0, one_off: bool = False):
        return await _run(log_book.timeline, owner_of(request, empty=""), weeks, back, one_off=one_off)

    @router.get("/{pid}/page")
    async def project_page(request: Request, pid: str):
        return await _run(page.page, owner_of(request, empty=""), pid)

    @router.get("/{pid}/entries")
    async def log_entries(request: Request, pid: str):
        return await _run(page.entries, owner_of(request, empty=""), pid)

    @router.get("/{pid}/glance")
    async def glance(request: Request, pid: str):
        return await _run(board.glance, owner_of(request, empty=""), pid)

    @router.patch("/{pid}/log")
    async def change_log(request: Request, pid: str):
        d = await json_object(request)
        return await _run(log_book.change, owner_of(request, empty=""), pid, d.get("line"), text=d.get("text"),
                          kind=d.get("kind"), day=d.get("day"), to=d.get("to"), remove=d.get("remove") is True)

    @router.post("/log/undo")
    async def undo_log(request: Request):
        d = await json_object(request)
        keys = ("project_id", "line", "mark", "now_id", "now_line", "now_mark", "place", "topic")
        await _run(log_book.undo_change, owner_of(request, empty=""), **{"project_id": "", "line": "", **{k: d[k] for k in keys if k in d}})
        return {"ok": True}

    @router.get("/ideas")
    async def get_ideas(request: Request):
        return await _run(ideas.view, owner_of(request, empty=""))

    @router.post("/ideas")
    async def add_idea(request: Request):
        d = await json_object(request)
        return await _run(ideas.add, owner_of(request, empty=""), d.get("text"), topic=d.get("topic"))

    @router.post("/ideas/place")
    async def place_idea(request: Request):
        d = await json_object(request)
        return await _run(ideas.place, owner_of(request, empty=""), str(d.get("from") or ""), d.get("key"), d.get("topic"))

    @router.post("/ideas/suggest")
    async def suggest_topics(request: Request):
        owner = owner_of(request, empty="")

        async def go():
            try:
                await ideas.suggest(owner)
            finally:
                projects._events.publish(owner, "ideas", "ideas")
        _background(go())
        return {"started": True}

    @router.post("/ideas/{topic}/project")
    async def project_from_ideas(request: Request, topic: str):
        d = await json_object(request)
        return await _run(ideas.make_project, owner_of(request, empty=""), topic, d.get("name"), d.get("keys"))

    @router.get("/weekly")
    async def weekly(request: Request):
        return await _run(log_book.weekly, owner_of(request, empty=""))

    @router.post("/weekly/done")
    async def weekly_done(request: Request):
        d = await json_object(request, required=False)
        return {"before": await _run(log_book.finish_weekly, owner_of(request, empty=""), d.get("at"))}

    @router.post("/{pid}/keep")
    async def keep(request: Request, pid: str):
        d = await json_object(request, required=False)
        return await _run(log_book.keep, owner_of(request, empty=""), pid, d.get("on") is not False)

    @router.get("/{pid}/story")
    async def get_story(request: Request, pid: str):
        return await _run(story.story, owner_of(request, empty=""), pid)

    @router.post("/{pid}/story/gap")
    async def story_gap(request: Request, pid: str):
        owner, d = owner_of(request, empty=""), await json_object(request)
        if d.get("skip"):
            await _run(story.skip, owner, pid, d.get("key"))
        else:
            await _run(story.fill, owner, pid, d.get("key"), d.get("text"))
        return await _run(story.story, owner, pid)

    @router.post("/{pid}/story/draft")
    async def story_draft(request: Request, pid: str):
        owner = owner_of(request, empty="")
        await _run(projects.active_row_for_write, owner, pid)
        _background(story.draft(owner, pid))
        return {"started": True}

    return router
