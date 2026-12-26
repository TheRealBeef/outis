"""bulk_tidy run / undo / list routes. Caller's own data only."""
import asyncio
import logging
from typing import Any, Dict

from fastapi import APIRouter, Body, Depends, HTTPException, Request

from src.data import bulk_tidy
from src.vault import history as vault_history
from core.deps import owner_of

_OPS = {
    ("wiki", "bulk_tag"): bulk_tidy.wiki_bulk_tag,
    ("wiki", "bulk_move"): bulk_tidy.wiki_bulk_move,
    ("wiki", "tag_rename"): bulk_tidy.wiki_tag_rename,
    ("wiki", "bulk_harvest"): bulk_tidy.wiki_bulk_harvest,
    ("wiki", "bulk_review"): bulk_tidy.wiki_bulk_review,
    ("wiki", "rehome"): bulk_tidy.wiki_rehome,
    ("documents", "bulk_move"): bulk_tidy.documents_bulk_move,
}
_ARGS = {"paths", "ids", "document_ids", "folder", "to_folder", "from_folder", "tag", "label", "type", "query",
         "search", "add_tags", "remove_tags", "tags", "to_tag", "days", "dry_run"}


def setup_bulk_tidy_routes() -> APIRouter:
    router = APIRouter(prefix="/api/bulk-tidy", tags=["bulk-tidy"], dependencies=[Depends(vault_history.as_user)])

    @router.get("/runs")
    async def runs(request: Request):
        owner = owner_of(request, empty="")
        items = await asyncio.to_thread(bulk_tidy.list_runs, owner)
        return {"runs": [{k: r.get(k) for k in ("id", "area", "op", "created", "undone")}
                         | {"count": len(r.get("changed") or [])} for r in items]}

    @router.post("/undo")
    async def undo(request: Request, body: Dict[str, Any] = Body(default={})):
        owner = owner_of(request, empty="")
        run_id = str((body or {}).get("run_id") or "").strip()
        if not run_id:
            raise HTTPException(400, "run_id is required")
        try:
            out = await asyncio.to_thread(bulk_tidy.undo, owner, run_id)
        except bulk_tidy.BulkError as exc:
            raise HTTPException(404 if "No bulk run" in str(exc) else 409, str(exc))
        try:
            from src.data import housekeeping_runs
            await asyncio.to_thread(housekeeping_runs.mark_bulk_undone, owner, run_id, out)
        except Exception:
            logging.getLogger(__name__).debug("bulk undo: Activity run not marked", exc_info=True)
        return {"undo": out, "text": bulk_tidy.render_undo(out)}

    @router.get("/wiki/rehome/progress")
    async def rehome_progress(request: Request):
        """Running re-home {state, done, total, stalled}."""
        from src.vault import attachments as vault_attachments
        return vault_attachments.progress(owner_of(request, empty="") or None)

    @router.post("/{area}/{op}")
    async def run(area: str, op: str, request: Request, body: Dict[str, Any] = Body(default={})):
        fn = _OPS.get((area, op))
        if fn is None:
            raise HTTPException(404, f"No bulk action {area}/{op}")
        owner = owner_of(request, empty="")
        args = {k: v for k, v in (body or {}).items() if k in _ARGS}
        out = await asyncio.to_thread(bulk_tidy.run_action, fn, owner, args)
        if out.get("error"):
            raise HTTPException(400, out["error"])
        resp = {"report": out.get("bulk_report") or {}, "text": out.get("response") or ""}
        if out.get("activity_run"):
            resp["run"] = out["activity_run"]
        return resp

    return router
