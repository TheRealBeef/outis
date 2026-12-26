"""Tasks T16 routes under /api/todos: duplicate, attachments, templates, stats.

Copies (duplicate, a task template) run as task-engine calls through ``batches.apply``: one Undo
(``POST /runs/{run_id}/undo``) trashes them all. A list template's Undo is the list's own Trash.
"""
from __future__ import annotations

import asyncio
from typing import Optional

from fastapi import APIRouter, HTTPException, Request
from pydantic import BaseModel

from core.deps import require_user


class AttachBody(BaseModel):
    kind: str = ""
    ref: str = ""
    title: Optional[str] = None


class TemplateBody(BaseModel):
    kind: str = "task"
    item_id: Optional[str] = None
    list_id: Optional[str] = None
    name: Optional[str] = None


class RenameBody(BaseModel):
    name: str = ""


class RestoreBody(BaseModel):
    template: dict = {}


class UseBody(BaseModel):
    list_id: Optional[str] = None
    title: Optional[str] = None
    due: Optional[str] = None
    name: Optional[str] = None


def _owner(request: Request) -> str:
    from src.tasks.store import task_owner
    return task_owner(require_user(request))


def _db_call(owner: str, fn, *, lock: bool = True):
    from core.database import SessionLocal
    from src.tasks import attachments, templates, write

    def _run():
        try:
            if lock:
                with write.owner_lock(owner), SessionLocal() as db:
                    out = fn(db)
                    db.commit()
                    return out
            with SessionLocal() as db:
                return fn(db)
        except (attachments.AttachmentError, templates.TemplateError, write.TodoError) as exc:
            text = str(exc)
            raise HTTPException(404 if "not found" in text else 400, text)
    return asyncio.to_thread(_run)


async def copy_run(owner: str, calls: list, *, job: str, label: str) -> dict:
    """Run creating task-engine calls with one Undo -> {ids, run, errors}."""
    from src.tasks import batches
    out = await batches.apply(owner, calls, job=job, label=label)
    ids, errors = [], []
    for res in out["results"]:
        if batches.ok(res):
            ids += [str(i) for i in (res.get("created_ids") or [])]
        else:
            errors.append(str(res.get("error") or "not done"))
    return {"ids": ids, "run": out["run"], "errors": errors}


def add_extras_routes(router: APIRouter) -> None:
    @router.post("/items/{item_id}/duplicate")
    async def duplicate_item(request: Request, item_id: str):
        """-> {ok, id (the copy), ids (copy + subtasks), run_id (Undo: POST /runs/{run_id}/undo)}."""
        from src.tasks import attachments
        owner = _owner(request)
        await _db_call(owner, lambda db: attachments._task(db, owner, item_id), lock=False)
        res = await copy_run(owner, [{"action": "duplicate", "id": item_id}], job="duplicate", label="Duplicate")
        if not res["ids"]:
            raise HTTPException(400, (res["errors"] or ["Not duplicated"])[0])
        return {"ok": True, "id": res["ids"][0], "ids": res["ids"], "run_id": (res["run"] or {}).get("id")}

    @router.get("/items/{item_id}/attachments")
    async def list_attachments(request: Request, item_id: str):
        from src.tasks import attachments
        owner = _owner(request)

        def _read(db):
            attachments._task(db, owner, item_id)
            return {"attachments": attachments.for_items(db, owner, [item_id]).get(item_id, [])}
        return await _db_call(owner, _read, lock=False)

    @router.post("/items/{item_id}/attachments")
    async def add_attachment(request: Request, item_id: str, body: AttachBody):
        """-> {ok, attachment {id, kind, ref, title}}; the same (kind, ref) twice returns the first."""
        from src.tasks import attachments
        owner = _owner(request)
        link = await _db_call(owner, lambda db: attachments.add(db, owner, item_id, body.kind, body.ref, body.title))
        return {"ok": True, "attachment": link}

    @router.delete("/items/{item_id}/attachments/{attachment_id}")
    async def remove_attachment(request: Request, item_id: str, attachment_id: str):
        """-> {ok, attachment}: Undo = POST it back."""
        from src.tasks import attachments
        owner = _owner(request)
        gone = await _db_call(owner, lambda db: attachments.remove(db, owner, item_id, attachment_id))
        return {"ok": True, "attachment": gone}

    @router.get("/templates")
    async def list_templates(request: Request):
        from src.tasks import templates
        owner = _owner(request)
        return {"templates": await _db_call(owner, lambda db: templates.load(db, owner), lock=False)}

    @router.post("/templates")
    async def save_template(request: Request, body: TemplateBody):
        """{kind: task, item_id} or {kind: list, list_id}, optional name -> the template."""
        from src.tasks import templates
        owner = _owner(request)
        kind = str(body.kind or "task").lower()
        if kind == "list":
            if not body.list_id:
                raise HTTPException(400, "list_id is required")
            fn = lambda db: templates.public(templates.save_list(db, owner, body.list_id, body.name))  # noqa: E731
        elif kind == "task":
            if not body.item_id:
                raise HTTPException(400, "item_id is required")
            fn = lambda db: templates.public(templates.save_task(db, owner, body.item_id, body.name))  # noqa: E731
        else:
            raise HTTPException(400, "kind must be task or list")
        return await _db_call(owner, fn)

    @router.patch("/templates/{template_id}")
    async def rename_template(request: Request, template_id: str, body: RenameBody):
        from src.tasks import templates
        owner = _owner(request)
        return await _db_call(owner, lambda db: templates.public(templates.rename(db, owner, template_id, body.name)))

    @router.delete("/templates/{template_id}")
    async def delete_template(request: Request, template_id: str):
        """-> {ok, template}: Undo = POST /templates/restore {template}."""
        from src.tasks import templates
        owner = _owner(request)
        gone = await _db_call(owner, lambda db: templates.delete(db, owner, template_id))
        return {"ok": True, "template": gone}

    @router.post("/templates/restore")
    async def restore_template(request: Request, body: RestoreBody):
        from src.tasks import templates
        owner = _owner(request)
        return await _db_call(owner, lambda db: templates.public(templates.restore(db, owner, body.template)))

    @router.post("/templates/{template_id}/use")
    async def use_template(request: Request, template_id: str, body: UseBody):
        """Task template -> {ok, kind: task, id, ids, run_id}; list template -> {ok, kind: list, list_id, ids}."""
        from src.tasks import templates
        owner = _owner(request)
        tpl = await _db_call(owner, lambda db: templates.public(templates.find(db, owner, template_id))
                             if templates.find(db, owner, template_id) else None, lock=False)
        if tpl is None:
            raise HTTPException(404, "Template not found")
        call = {"action": "use_template", "name": tpl["id"]}
        if tpl["kind"] == "list":
            from src.tools.impl.todos import run_task_action
            import json as _json
            if body.name:
                call["new_name"] = body.name
            res = await run_task_action(_json.dumps(call), owner=owner)
            if res.get("exit_code"):
                raise HTTPException(400, res.get("error") or "Not created")
            import re as _re
            m = _re.search(r"\(list id: ([^)]+)\)", res.get("output") or "")
            return {"ok": True, "kind": "list", "list_id": m.group(1) if m else None,
                    "ids": list(res.get("created_ids") or [])}
        if body.list_id:
            call["list"] = body.list_id
        if body.title:
            call["new_title"] = body.title
        if body.due:
            call["due"] = body.due
        res = await copy_run(owner, [call], job="template", label=f"From template {tpl['name']}"[:120])
        if not res["ids"]:
            raise HTTPException(400, (res["errors"] or ["Not added"])[0])
        return {"ok": True, "kind": "task", "id": res["ids"][0], "ids": res["ids"],
                "run_id": (res["run"] or {}).get("id")}

    @router.get("/stats")
    async def task_stats(request: Request, days: Optional[int] = None):
        from src.constants import TASK_STATS_DAYS
        from src.settings.user_time import user_timezone
        from src.tasks import stats
        owner = _owner(request)
        tz = user_timezone()
        return await _db_call(owner, lambda db: stats.compute(db, owner, days=days or TASK_STATS_DAYS, viewer_tz=tz),
                              lock=False)
