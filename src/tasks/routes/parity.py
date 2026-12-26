"""Tasks parity routes under /api/todos: saved filters, multi-select batch edit, Plan my day."""
from __future__ import annotations

import asyncio
from typing import Any, List, Optional

from fastapi import APIRouter, HTTPException, Request
from pydantic import BaseModel

from core.deps import require_user

BATCH_OPS = ("complete", "wont_do", "trash", "list", "priority", "tag", "due", "duplicate")


class BatchBody(BaseModel):
    ids: List[str] = []
    op: str = ""
    value: Optional[str] = None


class PlanApplyBody(BaseModel):
    plan: List[dict] = []


def _batch_args(op: str, value: Optional[str], ids: list, *, roll_forward: bool) -> dict:
    args: dict[str, Any] = {"filter": "all", "ids": ids}
    if op == "complete":
        args.update(set_status="done", roll_forward=roll_forward)
    elif op == "wont_do":
        args["set_status"] = "wont_do"
    elif op == "trash":
        args["trash"] = True
    elif not str(value or "").strip():
        raise HTTPException(400, f"{op} needs a value")
    elif op == "list":
        args["to_list"] = value
    elif op == "priority":
        args["priority"] = value
    elif op == "tag":
        args["add_tags"] = [str(value).lstrip("#")]
    elif op == "due":
        args["due"] = value
    return args


def add_parity_routes(router: APIRouter) -> None:
    @router.get("/filters")
    async def list_filters(request: Request):
        from src.tasks import filters
        owner = require_user(request)
        return {"filters": await asyncio.to_thread(filters.load, owner)}

    async def _save(owner: str, body: dict, filter_id: str | None = None) -> dict:
        from src.tasks import filters
        try:
            return await asyncio.to_thread(filters.save, owner, body, filter_id=filter_id)
        except filters.FilterError as exc:
            raise HTTPException(404 if "not found" in str(exc) else 400, str(exc))

    @router.post("/filters")
    async def create_filter(request: Request):
        from core.request_body import json_object
        return await _save(require_user(request), await json_object(request))

    @router.put("/filters/{filter_id}")
    async def update_filter(request: Request, filter_id: str):
        from core.request_body import json_object
        return await _save(require_user(request), await json_object(request), filter_id)

    @router.delete("/filters/{filter_id}")
    async def delete_filter(request: Request, filter_id: str):
        """The deleted filter comes back so Undo can save it again."""
        from src.tasks import filters
        owner = require_user(request)
        try:
            gone = await asyncio.to_thread(filters.delete, owner, filter_id)
        except filters.FilterError as exc:
            raise HTTPException(404, str(exc))
        return {"ok": True, "filter": gone}

    @router.post("/items/batch")
    async def batch_items(request: Request, body: BatchBody):
        """Multi-select edit: one bulk_update run (src/data/bulk_tidy.py), one Undo (POST /batch/{run_id}/undo)."""
        from src.data import bulk_tidy
        from src.tasks import external
        owner = require_user(request)
        op = str(body.op or "").strip().lower()
        if op not in BATCH_OPS:
            raise HTTPException(400, f"op must be one of {', '.join(BATCH_OPS)}")
        ids = [str(i) for i in dict.fromkeys(body.ids or []) if str(i).strip()]
        if not ids:
            raise HTTPException(400, "ids are required")
        if op == "duplicate":
            from src.tasks.routes.extras import copy_run
            from src.tasks.store import task_owner
            res = await copy_run(task_owner(owner), [{"action": "duplicate", "id": i} for i in ids],
                                 job="duplicate", label=f"Duplicate {len(ids)} task(s)")
            run = res["run"] or {}
            return {"ok": True, "run_id": run.get("id"), "changed": len(ids) - len(res["errors"]),
                    "ids": res["ids"], "text": f"Duplicated {len(ids) - len(res['errors'])} task(s)"}
        roll = not await asyncio.to_thread(external.synced, owner)
        args = _batch_args(op, body.value, ids, roll_forward=roll)
        try:
            out, changed = await asyncio.to_thread(bulk_tidy.tasks_bulk_update, owner, args)
        except bulk_tidy.BulkError as exc:
            raise HTTPException(400, str(exc))
        if changed:
            external.changed(owner)
        report = out.get("bulk_report") or {}
        return {"ok": True, "run_id": report.get("run_id") if changed else None,
                "changed": len(report.get("changed") or []), "text": out.get("response") or ""}

    @router.post("/batch/{run_id}/undo")
    async def undo_batch(request: Request, run_id: str):
        from src.data import bulk_tidy
        from src.tasks import external
        owner = require_user(request)
        if not run_id.startswith("bulk-"):
            raise HTTPException(404, "No such change")
        run = await asyncio.to_thread(bulk_tidy.get_run, owner, run_id)
        if run is None or run.get("kind") != "tasks":
            raise HTTPException(404, "No such change")
        try:
            out = await asyncio.to_thread(bulk_tidy.undo, owner, run_id)
        except bulk_tidy.BulkError as exc:
            raise HTTPException(409, str(exc))
        external.changed(owner)
        return {"ok": True, "undone": out.get("undone", 0)}

    @router.post("/plan-day")
    async def plan_day(request: Request):
        """Draft only: {note, plan: [{id, title, time, why}]}; nothing changes until /plan-day/apply."""
        from src.tasks import plan_day as planner
        owner = require_user(request)
        try:
            return await planner.propose(owner)
        except planner.PlanError as exc:
            raise HTTPException(502, str(exc))
        except Exception as exc:  # noqa: BLE001
            raise HTTPException(502, f"The planner could not answer: {type(exc).__name__}")

    @router.post("/plan-day/apply")
    async def plan_day_apply(request: Request, body: PlanApplyBody):
        from src.tasks import plan_day as planner
        from src.tasks.store import task_owner
        owner = task_owner(require_user(request))
        out = await planner.apply(owner, body.plan)
        return {"ok": True, **out}
