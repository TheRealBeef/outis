"""Helpers, wakeups and loops routes. Owner-scoped; no API tokens or tool loopback."""
from __future__ import annotations

import asyncio
from typing import Optional

from fastapi import APIRouter, HTTPException, Request


def _owner(request: Request) -> str:
    from core.deps import require_human
    require_human(request, message="These controls are the user's own.")
    from core.deps import owner_of
    return owner_of(request, empty="")


def _chat(request: Request, sid: str) -> str:
    owner = _owner(request)
    from src.chat.routes.sessions import verify_session_owner
    verify_session_owner(request, sid)
    return owner


def _helper(request: Request, hid: str) -> tuple[str, dict]:
    owner = _owner(request)
    from src.agent import subagents
    row = subagents.get(hid, owner=owner if owner else None)
    if row is None:
        raise HTTPException(404, "Helper not found")
    return owner, row


def _raise(res: dict) -> dict:
    if isinstance(res, dict) and res.get("error"):
        raise HTTPException(int(res.get("status") or 400), res["error"])
    return res


def setup_autonomy_routes() -> APIRouter:
    from src.agent import autonomy, subagents, wakeups
    router = APIRouter(prefix="/api/autonomy", tags=["autonomy"])

    @router.get("/chat/{sid}")
    async def chat_state(request: Request, sid: str):
        owner = _chat(request, sid)
        return await asyncio.to_thread(autonomy.snapshot, sid, owner)

    @router.post("/chat/{sid}/stop")
    async def chat_stop(request: Request, sid: str):
        owner = _chat(request, sid)
        out = await asyncio.to_thread(autonomy.stop_chat, sid, owner, by="user")
        from src.agent import runs as agent_runs
        run_id = agent_runs.get_run_id(sid)
        out["run"] = int(bool(run_id and agent_runs.stop(sid, run_id)))
        return out

    @router.post("/chat/{sid}/plan_auto")
    async def chat_plan_auto(request: Request, sid: str, body: Optional[dict] = None):
        owner = _chat(request, sid)
        return _raise(await asyncio.to_thread(autonomy.set_plan_auto, sid, owner, bool((body or {}).get("on", True)),
                                              by="user"))

    @router.post("/chat/{sid}/wakeups/{wid}/cancel")
    async def wakeup_cancel(request: Request, sid: str, wid: str):
        owner = _chat(request, sid)
        ids = await asyncio.to_thread(wakeups.cancel, sid, owner, wid, by="user", reason="cancelled by you")
        if not ids:
            raise HTTPException(404, "No such pending wakeup")
        return {"cancelled": ids}

    @router.post("/chat/{sid}/wakeups/{wid}/restore")
    async def wakeup_restore(request: Request, sid: str, wid: str):
        owner = _chat(request, sid)
        view = await asyncio.to_thread(wakeups.restore, sid, owner, wid)
        if view is None:
            raise HTTPException(409, "This wakeup can't be restored any more.")
        return {"wakeup": view}

    @router.post("/chat/{sid}/jobs/{jid}/stop")
    async def job_stop(request: Request, sid: str, jid: str):
        owner = _chat(request, sid)
        return _raise(await asyncio.to_thread(autonomy.stop_job, sid, owner, jid))

    @router.post("/chat/{sid}/resume")
    async def chat_resume_background(request: Request, sid: str):
        owner = _chat(request, sid)
        return _raise(await asyncio.to_thread(autonomy.resume_after_restart, sid, owner))

    @router.post("/chat/{sid}/goal/stop")
    async def chat_goal_stop(request: Request, sid: str):
        owner = _chat(request, sid)
        from src.agent import goals, runs as agent_runs
        goal = await asyncio.to_thread(goals.stop, sid, owner, by="user", reason="you stopped it")
        if goal is None:
            raise HTTPException(409, "This chat has no active goal.")
        run_id = agent_runs.get_run_id(sid)
        return {"goal": goal, "run": int(bool(run_id and agent_runs.stop(sid, run_id)))}

    @router.post("/chat/{sid}/goal/pause")
    async def chat_goal_pause(request: Request, sid: str):
        owner = _chat(request, sid)
        return _raise(await asyncio.to_thread(autonomy.pause_goal, sid, owner))

    @router.post("/chat/{sid}/plan_continue")
    async def chat_plan_continue(request: Request, sid: str):
        owner = _chat(request, sid)
        return _raise(await asyncio.to_thread(autonomy.continue_plan, sid, owner))

    @router.get("/helpers/{hid}")
    async def helper_view(request: Request, hid: str):
        _owner_, row = _helper(request, hid)
        _verify(request, row)
        return row

    @router.get("/helpers/{hid}/steps")
    async def helper_steps(request: Request, hid: str, before: int):
        """Older transcript steps, a page at a time (oldest first; none left = empty)."""
        _owner_, row = _helper(request, hid)
        _verify(request, row)
        return {"steps": await asyncio.to_thread(subagents.older_steps, hid, before)}

    @router.post("/helpers/{hid}/continue")
    async def helper_continue(request: Request, hid: str, body: Optional[dict] = None):
        owner, row = _helper(request, hid)
        _verify(request, row)
        return _raise(await asyncio.to_thread(subagents.go_on, hid, owner=owner if owner else None, by="user",
                                              message=str((body or {}).get("text") or "")))

    @router.post("/helpers/{hid}/stop")
    async def helper_stop(request: Request, hid: str):
        owner, row = _helper(request, hid)
        _verify(request, row)
        return _raise(subagents.stop(hid, owner=owner if owner else None, by="user"))

    @router.post("/helpers/{hid}/retry")
    async def helper_retry(request: Request, hid: str):
        owner, row = _helper(request, hid)
        _verify(request, row)
        return _raise(await asyncio.to_thread(autonomy.retry_helper, row["session_id"], owner, hid))

    @router.post("/helpers/{hid}/steer")
    async def helper_steer(request: Request, hid: str, body: Optional[dict] = None):
        owner, row = _helper(request, hid)
        _verify(request, row)
        return _raise(await asyncio.to_thread(subagents.steer, hid, str((body or {}).get("text") or ""),
                                              owner=owner if owner else None, by="user"))

    @router.post("/helpers/{hid}/approval")
    async def helper_approval(request: Request, hid: str, body: Optional[dict] = None):
        from src.tools.runtime.authority import require_user_approval_request
        require_user_approval_request(request)
        owner, row = _helper(request, hid)
        _verify(request, row)
        return _raise(subagents.answer_approval(hid, str((body or {}).get("decision") or ""),
                                                   owner=owner if owner else row.get("owner")))

    @router.get("/running")
    async def running(request: Request):
        owner = _owner(request)
        return await asyncio.to_thread(autonomy.running, owner)

    @router.post("/stop_all")
    async def stop_all(request: Request):
        owner = _owner(request)
        return await asyncio.to_thread(autonomy.stop_all, owner, by="user")

    return router


def _verify(request: Request, row: dict) -> None:
    from src.chat.routes.sessions import verify_session_owner
    verify_session_owner(request, row["session_id"])
