"""Trust window API.

Signed-in owner only: API tokens and tool loopback refused.
"""
from __future__ import annotations

import asyncio
from typing import List

from fastapi import APIRouter, HTTPException, Request
from pydantic import BaseModel, Field

from src.trust import review as trust_review


class ItemRef(BaseModel):
    store: str
    id: str
    fp: str = ""


class MarkBody(BaseModel):
    items: List[ItemRef] = Field(default_factory=list, max_length=500)


class UndoBody(BaseModel):
    mark_ids: List[str] = Field(default_factory=list, max_length=500)


class CheckBody(BaseModel):
    store: str
    id: str


class CheckPageBody(BaseModel):
    id: str
    fp: str = ""


class RefsBody(BaseModel):
    items: List[ItemRef] = Field(default_factory=list, max_length=500)


class QueueBody(BaseModel):
    items: List[ItemRef] = Field(default_factory=list, max_length=500)
    action: str


class RuleBody(BaseModel):
    kind: str
    value: str = Field(default="", max_length=400)


class SourceBody(BaseModel):
    source: str = Field(max_length=200)
    state: str = Field(max_length=16)


def setup_trust_routes(memory_manager=None, skills_manager=None) -> APIRouter:
    router = APIRouter(prefix="/api/trust", tags=["trust"])
    stores = {"memory_manager": memory_manager, "skills_manager": skills_manager}
    trust_review.set_managers(**stores)

    def _owner(request: Request) -> str:
        from core.deps import require_human, require_user
        user = require_user(request)
        require_human(request, message="Tool requests cannot use the Trust window.")
        return user or ""

    def _fail(exc: trust_review.TrustError) -> HTTPException:
        return HTTPException(exc.status, str(exc))

    # Settings > Security > Sources. Admin to change; tool loopback refused.
    @router.get("/sources")
    async def sources(request: Request):
        _owner(request)
        from src.trust import source_trust
        return {"sources": await asyncio.to_thread(source_trust.rows)}

    @router.put("/sources")
    async def set_source(request: Request, body: SourceBody):
        _owner(request)
        from core.middleware import require_admin
        require_admin(request)
        from src.trust import source_trust
        from src.settings.store import update_settings
        source, state = body.source.strip(), body.state.strip()
        if state not in (source_trust.TRUSTED, source_trust.UNTRUSTED):
            raise HTTPException(400, "state must be trusted or untrusted")
        if source in source_trust.TRUST_LOCKED_SOURCES:
            raise HTTPException(400, f"{source} is always untrusted")
        if source == "uploads":
            await asyncio.to_thread(update_settings, {"chat_uploads_trusted": state == source_trust.TRUSTED})
        else:
            try:
                source_trust.validate({source: state})
            except ValueError as exc:
                raise HTTPException(400, str(exc)) from None

            def _put(settings):
                current = dict(settings.get(source_trust.SETTING) or {})
                current[source] = state
                settings[source_trust.SETTING] = source_trust.validate(current)
            await asyncio.to_thread(update_settings, mutate=_put)
        return {"sources": await asyncio.to_thread(source_trust.rows)}

    @router.get("/items")
    async def items(request: Request):
        owner = _owner(request)
        return await asyncio.to_thread(trust_review.review_list, owner, **stores)

    @router.get("/count")
    async def count(request: Request, full: bool = True):
        owner = _owner(request)
        new = await asyncio.to_thread(trust_review.new_count, owner)
        if not full:
            return {"new": new}
        return {"count": await asyncio.to_thread(trust_review.cached_open_count, owner, **stores), "new": new}

    # Untrusted items (``store:id``) per store. ``fps`` echoed on Mark trusted: later rewrite fails
    # compare-and-set.
    @router.get("/keys")
    async def keys(request: Request):
        owner = _owner(request)
        found = await asyncio.to_thread(trust_review.list_items, owner, **stores)
        keyed = [(f"{i['store']}:{i['id']}", str(i.get("fp") or "")) for i in found]
        return {"keys": [k for k, _ in keyed], "fps": {k: fp for k, fp in keyed}}

    # Own chat uploads (Trust > Own uploads), Mark untrusted.
    @router.get("/uploads")
    async def own_uploads(request: Request):
        owner = _owner(request)
        from src.trust import upload_trust
        return {"items": await asyncio.to_thread(upload_trust.own_uploads, owner),
                "setting": upload_trust.uploads_trusted_setting()}

    @router.post("/untrust")
    async def untrust(request: Request, body: ItemRef):
        owner = _owner(request)
        try:
            row = await asyncio.to_thread(trust_review.mark_untrusted, owner, body.store, body.id, body.fp)
        except trust_review.TrustError as exc:
            raise _fail(exc)
        trust_review.forget_count(owner)
        return {"marked": [row]}

    @router.post("/scan")
    async def scan(request: Request, body: RefsBody):
        owner = _owner(request)
        refs = [r.model_dump() for r in body.items]
        return {"risk": await asyncio.to_thread(trust_review.scan_items, owner, refs, **stores)}

    @router.post("/queue")
    async def queue(request: Request, body: QueueBody):
        owner = _owner(request)
        if not body.items:
            raise HTTPException(400, "Nothing to change")
        try:
            return {"marked": await asyncio.to_thread(trust_review.queue_action, owner,
                                                      [r.model_dump() for r in body.items], body.action)}
        except trust_review.TrustError as exc:
            raise _fail(exc)

    @router.get("/rules")
    async def rules(request: Request):
        owner = _owner(request)
        state = await asyncio.to_thread(trust_review._triage_state, owner)
        return {"rules": [trust_review._rule_view(r) for r in state["rules"].values()],
                "by_rule": [trust_review._by_rule_view(r, state["rules"]) for r in reversed(state["by_rule"])]}

    @router.post("/rules")
    async def add_rule(request: Request, body: RuleBody):
        owner = _owner(request)
        try:
            return await asyncio.to_thread(trust_review.add_rule, owner, body.kind, body.value, **stores)
        except trust_review.TrustError as exc:
            raise _fail(exc)

    @router.get("/batch")
    async def batch(request: Request, n: int = 0):
        """Running / last check; with ``n``, budget for n items."""
        from src.constants import TRUST_REVIEW_BATCH_MAX
        out = {"batch": trust_review.batch_status(_owner(request)), "max": TRUST_REVIEW_BATCH_MAX}
        if n > 0:
            out["budget"] = trust_review.batch_budget(min(n, TRUST_REVIEW_BATCH_MAX))
        return out

    @router.post("/batch")
    async def start_batch(request: Request, body: RefsBody):
        owner = _owner(request)
        try:
            return {"batch": await trust_review.start_batch(owner, [r.model_dump() for r in body.items], **stores)}
        except trust_review.TrustError as exc:
            raise _fail(exc)

    @router.post("/batch/cancel")
    async def cancel_batch(request: Request):
        owner = _owner(request)
        try:
            return {"batch": trust_review.cancel_batch(owner)}
        except trust_review.TrustError as exc:
            raise _fail(exc)

    @router.get("/new")
    async def new(request: Request):
        owner = _owner(request)
        items = await asyncio.to_thread(trust_review.new_memories, owner)
        since = await asyncio.to_thread(trust_review.new_since, owner)
        return {"items": items, "mode": trust_review.new_memory_mode(), "since": since}

    @router.post("/check-page")
    async def check_page(request: Request, body: CheckPageBody):
        owner = _owner(request)
        try:
            return await asyncio.to_thread(trust_review.check_page, owner, body.id, body.fp)
        except trust_review.TrustError as exc:
            raise _fail(exc)

    @router.get("/item")
    async def item(request: Request, store: str = "", id: str = ""):
        owner = _owner(request)
        try:
            return await asyncio.to_thread(trust_review.detail, owner, store, id, **stores)
        except trust_review.TrustError as exc:
            raise _fail(exc)

    @router.post("/check")
    async def check(request: Request, body: CheckBody):
        owner = _owner(request)
        try:
            return await trust_review.model_check(owner, body.store, body.id, **stores)
        except trust_review.TrustError as exc:
            raise _fail(exc)

    @router.get("/marks")
    async def marks(request: Request):
        owner = _owner(request)
        return {"marks": await asyncio.to_thread(trust_review.marks, owner)}

    @router.post("/mark")
    async def mark(request: Request, body: MarkBody):
        owner = _owner(request)
        if not body.items:
            raise HTTPException(400, "Nothing to mark")
        done: List[dict] = []
        failed: List[dict] = []
        for ref in body.items:
            try:
                done.append(await asyncio.to_thread(trust_review.mark, owner, ref.store, ref.id, ref.fp, **stores))
            except trust_review.TrustError as exc:
                failed.append({"store": ref.store, "id": ref.id, "error": str(exc), "status": exc.status})
        trust_review.forget_count(owner)
        if len(body.items) == 1 and failed:
            raise HTTPException(failed[0]["status"], failed[0]["error"])
        return {"marked": done, "failed": failed}

    @router.post("/undo")
    async def undo(request: Request, body: UndoBody):
        owner = _owner(request)
        if not body.mark_ids:
            raise HTTPException(400, "Nothing to undo")
        done: List[dict] = []
        failed: List[dict] = []
        for mark_id in body.mark_ids:
            try:
                done.append(await asyncio.to_thread(trust_review.undo, owner, mark_id, **stores))
            except trust_review.TrustError as exc:
                failed.append({"mark_id": mark_id, "error": str(exc), "status": exc.status})
        trust_review.forget_count(owner)
        if len(body.mark_ids) == 1 and failed:
            raise HTTPException(failed[0]["status"], failed[0]["error"])
        return {"undone": done, "failed": failed}

    @router.get("/triage")
    async def triage_state(request: Request):
        from src.trust import triage
        owner = _owner(request)
        data = await asyncio.to_thread(triage.summary, owner, cached=False)
        return {"mode": triage.mode(), "strip": triage.strip_on(), "flagged": data["flagged"], "open": data["open"],
                "new": data["new"], "auto": await asyncio.to_thread(triage.auto_results, owner)}

    @router.post("/triage/run")
    async def triage_run(request: Request):
        from src.trust import triage
        owner = _owner(request)
        if triage.mode() == "off":
            raise HTTPException(400, "Trust triage is off (Settings > Security > Trust).")
        return await triage.run_pass(owner)

    @router.post("/triage/undo")
    async def triage_undo(request: Request, body: UndoBody):
        from src.trust import triage
        owner = _owner(request)
        if not body.mark_ids:
            raise HTTPException(400, "Nothing to undo")
        done: List[dict] = []
        failed: List[dict] = []
        for mark_id in body.mark_ids:
            try:
                done.append(await asyncio.to_thread(triage.undo_auto, owner, mark_id))
            except trust_review.TrustError as exc:
                failed.append({"mark_id": mark_id, "error": str(exc), "status": exc.status})
        if len(body.mark_ids) == 1 and failed:
            raise HTTPException(failed[0]["status"], failed[0]["error"])
        return {"undone": done, "failed": failed}

    return router
