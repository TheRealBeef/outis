"""/api/entities, Entities store. Owner-scoped via ``require_user``."""
from __future__ import annotations

import asyncio
import logging
from typing import Any, Optional

from fastapi import APIRouter, HTTPException, Query, Request
from fastapi.responses import Response

from core.deps import require_user

logger = logging.getLogger(__name__)


async def _call(fn, *args, **kwargs):
    from src.entities.store import EntityError
    try:
        return await asyncio.to_thread(fn, *args, **kwargs)
    except EntityError as e:
        from src.entities.store import FactMismatch
        status = 409 if isinstance(e, FactMismatch) else (404 if "not found" in str(e) else 400)
        raise HTTPException(status, str(e))


def setup_carddav_routes() -> APIRouter:
    """read-only CardDAV address book. Session middleware exempt; handler checks API token."""
    from src.constants import CARDDAV_MAX_BODY_BYTES, CARDDAV_ROOT
    from src.entities import carddav as dav
    router = APIRouter(tags=["carddav"], include_in_schema=False)
    methods = list(dav.READ_METHODS + dav.WRITE_METHODS)

    async def _body(request: Request) -> bytes:
        try:
            declared = int(request.headers.get("content-length") or 0)
        except ValueError:
            declared = 0
        if declared > CARDDAV_MAX_BODY_BYTES:
            return b"x" * (CARDDAV_MAX_BODY_BYTES + 1)
        data = b""
        async for chunk in request.stream():
            data += chunk
            if len(data) > CARDDAV_MAX_BODY_BYTES:
                break
        return data

    async def _serve(request: Request, rest: str) -> Response:
        body = b"" if request.method.upper() in ("GET", "HEAD", "OPTIONS") else await _body(request)
        base = (request.scope.get("root_path") or "").rstrip("/") + CARDDAV_ROOT
        reply = await asyncio.to_thread(dav.handle, request.method, rest, request.headers, body, base)
        return Response(reply.body, status_code=reply.status, headers=reply.headers, media_type=reply.media_type)

    @router.api_route("/.well-known/carddav", methods=methods)
    async def well_known(request: Request):
        from fastapi.responses import RedirectResponse
        root = (request.scope.get("root_path") or "").rstrip("/")
        return RedirectResponse(root + CARDDAV_ROOT + "/", status_code=301)

    @router.api_route(CARDDAV_ROOT, methods=methods)
    async def carddav_root(request: Request):
        return await _serve(request, "")

    @router.api_route(CARDDAV_ROOT + "/{rest:path}", methods=methods)
    async def carddav_path(request: Request, rest: str):
        return await _serve(request, rest)

    return router


def setup_entity_routes(memory_manager=None, memory_vector=None) -> APIRouter:
    from src.entities import resolve as entity_resolve, store as es
    from src.entities import seen_list as entity_seen

    from fastapi import Depends
    from src.vault import history as vault_history
    router = APIRouter(prefix="/api/entities", tags=["entities"], dependencies=[Depends(vault_history.as_user)])

    async def _phone(request: Request, fn, *args):
        owner = require_user(request)
        if _writer(request) == "agent":
            raise HTTPException(403, "Phone passwords are made by you, in the Entities window")
        from src.entities import carddav as dav
        try:
            return await asyncio.to_thread(getattr(dav, fn), owner, *args)
        except PermissionError as e:
            raise HTTPException(403, str(e))
        except LookupError as e:
            raise HTTPException(404, str(e))

    def _tokens_changed(request: Request) -> None:
        invalidate = getattr(request.app.state, "invalidate_token_cache", None)
        if invalidate:
            try:
                invalidate()
            except Exception:
                logger.debug("token cache not invalidated", exc_info=True)

    @router.get("/phone-passwords")
    async def phone_passwords(request: Request):
        return {"tokens": await _phone(request, "list_phone_tokens")}

    @router.post("/phone-passwords")
    async def new_phone_password(request: Request, body: Optional[dict] = None):
        res = await _phone(request, "mint_phone_token", str((body or {}).get("name") or ""))
        _tokens_changed(request)
        return res

    @router.post("/phone-passwords/{token_id}/{state}")
    async def phone_password_state(request: Request, token_id: str, state: str):
        if state not in ("revoke", "restore", "delete"):
            raise HTTPException(404, "Not found")
        if state == "delete":
            res = await _phone(request, "delete_phone_token", token_id)
        else:
            res = await _phone(request, "set_phone_token_active", token_id, state == "restore")
        _tokens_changed(request)
        return res

    @router.get("")
    async def list_entities(request: Request, kind: Optional[str] = None, status: Optional[str] = None,
                            q: Optional[str] = None, include_archived: bool = False,
                            limit: Optional[int] = Query(default=None, ge=1), new: bool = False):
        owner = require_user(request)
        rows = await _call(es.list_entities, owner, kind=kind or None, status=status or None,
                           q=q or None, include_archived=include_archived)
        if new:
            rows = await asyncio.to_thread(entity_seen.new_rows, owner, rows)
        total = len(rows)
        if limit is not None:
            rows = rows[:limit]
        new_ids = [r["id"] for r in rows] if new else []
        if new_ids:
            dups = await _call(es.possible_duplicates, owner, new_ids)
            for r in rows:
                if r["id"] in dups:
                    r["possible_duplicates"] = dups[r["id"]]
        return {"entities": rows, "count": total}

    async def _own(request: Request, owner: str, *entity_ids: str) -> None:
        """Your own edit is not news in Entities > New (agent edits are)."""
        if _writer(request) == "user":
            await asyncio.to_thread(entity_seen.mark_own, owner, entity_ids)

    def _writer(request: Request) -> str:
        """Agent loopback is not the user."""
        try:
            from src.tools.runtime.authority import is_internal_tool_request
            return "agent" if is_internal_tool_request(request) else "user"
        except Exception:
            return "agent"

    async def _with_name_warning(owner, out):
        """Warn when new/renamed entity page name collides."""
        if isinstance(out, dict):
            from src.vault import ambiguity as vault_ambiguity
            warning = await asyncio.to_thread(vault_ambiguity.entity_name_warning, owner, out)
            if warning:
                out = {**out, "warning": warning}
        return out

    @router.post("")
    async def create_entity(request: Request, body: dict):
        owner = require_user(request)
        out = await _call(es.create_entity, owner, dict(body or {}), origin=_writer(request))
        await _own(request, owner, out.get("id"))
        return await _with_name_warning(owner, out)

    @router.get("/resolve")
    async def resolve(request: Request, name: str = Query(...), context: str = "", kind: Optional[str] = None):
        owner = require_user(request)
        return await _call(entity_resolve.resolve, owner, name, context, kind=kind or None)

    @router.get("/relation-types")
    async def relation_types(request: Request):
        require_user(request)
        from src.constants import ENTITY_RELATION_LABELS, ENTITY_RELATIONS
        return {"types": list(ENTITY_RELATIONS),
                "labels": {t: {"out": a, "in": b} for t, (a, b) in ENTITY_RELATION_LABELS.items()}}

    @router.get("/kinds")
    async def entity_kinds(request: Request):
        """Kinds, labels, icons, per-kind fields (src/constants.py ENTITY_KIND_SPEC)."""
        require_user(request)
        from src.entities.shared import kinds_body
        return kinds_body()

    @router.get("/counts")
    async def entity_counts(request: Request):
        owner = require_user(request)
        from src.entities import questions as entity_questions
        out = dict(await _call(es.counts, owner))
        out["unaccepted"] = out.get("new", 0)
        out["new"] = len(await asyncio.to_thread(entity_seen.new_ids, owner))
        out["questions"] = await asyncio.to_thread(entity_questions.pending_count, owner)
        from src.entities import shared
        out["merge_suggestions"] = len(await asyncio.to_thread(shared.suggestions, owner))
        return out

    async def _question(request: Request, fn, *args, **kwargs):
        owner = require_user(request)
        if _writer(request) == "agent":
            raise HTTPException(403, "Entity questions are answered by you, in Needs you or the Entities window")
        from src.entities import questions as entity_questions
        try:
            out = fn(owner, *args, **kwargs)
            return await out if asyncio.iscoroutine(out) else out
        except entity_questions.QuestionError as e:
            raise HTTPException(e.status, str(e))
        except es.EntityError as e:
            raise HTTPException(409, str(e))

    @router.get("/questions")
    async def list_questions(request: Request):
        owner = require_user(request)
        from src.entities import questions as entity_questions
        rows = await asyncio.to_thread(entity_questions.pending, owner)
        return {"questions": rows, "count": len(rows)}

    @router.post("/questions/{question_id}/answer")
    async def answer_question(request: Request, question_id: str, body: Optional[dict] = None):
        """Answer queue (src/items/answer_queue.py): stored at once (202), taken in by intake; a plain option the
        question maps itself applies now (200)."""
        from fastapi.responses import JSONResponse
        from src.items import answer_queue
        body = body or {}

        async def run(owner, qid):
            try:
                return await asyncio.to_thread(
                    answer_queue.submit, owner, "entity", qid,
                    option=body.get("option") if isinstance(body.get("option"), str) else None,
                    text=body.get("text") if isinstance(body.get("text"), str) else None)
            except answer_queue.AnswerError as e:
                raise HTTPException(e.status, str(e))
        out = await _question(request, run, question_id)
        return JSONResponse(out, status_code=200 if out.get("status") == "applied" else 202)

    @router.post("/questions/{question_id}/skip")
    async def skip_question(request: Request, question_id: str):
        from src.entities import questions as entity_questions

        async def run(owner, qid):
            return {"question": await asyncio.to_thread(entity_questions.skip, owner, qid)}
        return await _question(request, run, question_id)

    @router.get("/graph")
    async def entity_graph(request: Request, pages: bool = True):
        owner = require_user(request)
        from src.entities import graph as entity_graph_data
        return await _call(entity_graph_data.graph, owner, pages=pages)

    def _no_agent(request: Request) -> None:
        """Forget/import: people only, never agent loopback. Fails closed if check errors."""
        from core.deps import require_human
        require_human(request, message="Not available to the assistant")

    @router.get("/export.json")
    async def export_json(request: Request):
        import json as _json
        from src.entities import export as entity_export
        owner = require_user(request)
        data = await _call(entity_export.export_data, owner)
        return Response(_json.dumps(data, ensure_ascii=False, indent=2), media_type="application/json",
                        headers={"Content-Disposition": 'attachment; filename="entities.json"'})

    @router.get("/export.vcf")
    async def export_vcf(request: Request, id: Optional[str] = None):
        from src.entities import export as entity_export
        owner = require_user(request)
        text = await _call(entity_export.export_vcards, owner, id or None)
        disposition = 'attachment; filename="people.vcf"'
        if id:
            from urllib.parse import quote
            from src.entities.carddav import card_filename
            name = (await _call(es.get_entity, owner, id)).get("name") or ""
            disposition = f"attachment; filename=\"contact.vcf\"; filename*=UTF-8''{quote(card_filename(name))}"
        return Response(text, media_type="text/vcard; charset=utf-8",
                        headers={"Content-Disposition": disposition})

    @router.post("/import")
    async def import_entities(request: Request):
        import json as _json
        from src.entities import export as entity_export
        from src.constants import ENTITY_IMPORT_MAX_BYTES
        owner = require_user(request)
        _no_agent(request)
        try:
            declared = int(request.headers.get("content-length") or 0)
        except ValueError:
            declared = 0
        if declared > ENTITY_IMPORT_MAX_BYTES:
            raise HTTPException(413, "That file is too big to import")
        chunks, size = [], 0
        async for chunk in request.stream():
            size += len(chunk)
            if size > ENTITY_IMPORT_MAX_BYTES:
                raise HTTPException(413, "That file is too big to import")
            chunks.append(chunk)
        raw = b"".join(chunks)
        text = raw.decode("utf-8-sig", errors="replace")
        data: Any = text
        if "vcard" not in (request.headers.get("content-type") or "").lower() and text.lstrip().startswith(("{", "[")):
            try:
                data = _json.loads(text)
            except ValueError:
                raise HTTPException(400, "That is not valid JSON")
        try:
            return await _call(entity_export.import_data, owner, data)
        except entity_export.ImportError_ as e:
            raise HTTPException(400, str(e))

    @router.get("/{entity_id}/forget")
    async def forget_preview(request: Request, entity_id: str):
        from src.entities import export as entity_export
        owner = require_user(request)
        return await _call(entity_export.forget_preview, owner, entity_id, memory_manager)

    @router.post("/{entity_id}/forget")
    async def forget(request: Request, entity_id: str, body: Optional[dict] = None):
        from src.entities import export as entity_export
        owner = require_user(request)
        _no_agent(request)
        also = bool((body or {}).get("also_memories"))
        return await _call(entity_export.forget, owner, entity_id, memory_manager,
                           also_memories=also, memory_vector=memory_vector)

    @router.get("/links")
    async def links_for_target(request: Request, target_type: str = Query(...), target_id: Optional[str] = None):
        """Entities linked to one app item (the chips on a task / note); no target_id = every item of the type."""
        owner = require_user(request)
        if target_id is None:
            return {"by_target": await _call(es.entities_by_target, owner, target_type)}
        return {"entities": await _call(es.entities_for_target, owner, target_type, target_id)}

    @router.post("/{entity_id}/to-wiki")
    async def to_wiki(request: Request, entity_id: str, body: Optional[dict] = None):
        """Entity page -> plain wiki page (old kinds, misfiled things)."""
        owner = require_user(request)
        folder = (body or {}).get("folder")
        return await _call(es.move_to_wiki, owner, entity_id, folder=folder if isinstance(folder, str) and folder else None,
                           source=_writer(request))

    @router.get("/merge-suggestions")
    async def merge_suggestions(request: Request):
        owner = require_user(request)
        from src.entities import shared
        rows = await _call(shared.suggestions, owner)
        return {"suggestions": rows, "count": len(rows)}

    @router.get("/unconfirmed")
    async def unconfirmed_values(request: Request):
        """Entities with values nobody confirmed yet (Review view, Entities > Questions)."""
        owner = require_user(request)
        from src.entities import provenance
        rows = await _call(provenance.unconfirmed, owner)
        return {"entities": rows, "count": sum(e["count"] for e in rows)}

    @router.post("/not-same")
    async def not_same(request: Request, body: dict):
        owner = require_user(request)
        if _writer(request) == "agent":
            raise HTTPException(403, "Only you can say two entities are not the same")
        from src.entities import shared
        return await _call(shared.mark_not_same, owner, str(body.get("a") or ""), str(body.get("b") or ""))

    @router.post("/merge")
    async def merge(request: Request, body: dict):
        owner = require_user(request)
        out = await _call(es.merge, owner, str(body.get("keep_id") or ""), str(body.get("drop_id") or ""))
        await _own(request, owner, str(body.get("keep_id") or ""))
        return out

    @router.get("/{entity_id}")
    async def get_entity(request: Request, entity_id: str):
        owner = require_user(request)
        out = await _call(es.get_entity, owner, entity_id, with_graph=True)
        out["page_openable"] = bool(out.get("page_path")) and \
            (es.norm_owner(out.get("owner")) or None) == (es.norm_owner(owner) or None)
        return out

    # Fact sources (src/entities/provenance.py); confirming is the user's word, never the assistant's
    @router.get("/{entity_id}/history")
    async def entity_history(request: Request, entity_id: str):
        owner = require_user(request)
        from src.entities import provenance
        return await _call(provenance.history, owner, entity_id)

    @router.post("/{entity_id}/confirm")
    async def confirm_value(request: Request, entity_id: str, body: dict):
        owner = require_user(request)
        if _writer(request) == "agent":
            raise HTTPException(403, "Only you can confirm a value")
        from src.entities import provenance
        value = body.get("value")
        return await _call(provenance.confirm, owner, entity_id, str(body.get("key") or ""),
                           value if isinstance(value, str) else None)

    @router.post("/{entity_id}/reject")
    async def reject_value(request: Request, entity_id: str, body: dict):
        owner = require_user(request)
        if _writer(request) == "agent":
            raise HTTPException(403, "Only you can reject a value")
        from src.entities import provenance
        value = body.get("value")
        return await _call(provenance.reject, owner, entity_id, str(body.get("key") or ""),
                           value if isinstance(value, str) else None)

    @router.patch("/{entity_id}")
    async def update_entity(request: Request, entity_id: str, body: dict):
        owner = require_user(request)
        out = await _call(es.update_entity, owner, entity_id, dict(body or {}), source=_writer(request))
        await _own(request, owner, entity_id)
        return await _with_name_warning(owner, out) if "name" in (body or {}) else out

    @router.post("/{entity_id}/archive")
    async def archive(request: Request, entity_id: str):
        owner = require_user(request)
        return await _call(es.archive_entity, owner, entity_id)

    @router.post("/{entity_id}/restore")
    async def restore(request: Request, entity_id: str):
        owner = require_user(request)
        out = await _call(es.update_entity, owner, entity_id, {"status": "confirmed"})
        await _own(request, owner, entity_id)
        return out

    @router.delete("/{entity_id}")
    async def delete(request: Request, entity_id: str):
        owner = require_user(request)
        await _call(es.delete_entity, owner, entity_id)
        return {"success": True, "undo": {"source": "pages", "id": entity_id}}

    @router.post("/{entity_id}/facts")
    async def add_fact(request: Request, entity_id: str, body: dict):
        owner = require_user(request)
        out = await _call(es.add_fact, owner, entity_id, str(body.get("text") or ""), source=_writer(request))
        await _own(request, owner, entity_id)
        return out

    def _fact_run(owner: str, op: str, fn, *args, **kwargs) -> dict:
        """One fact change as a vault job -> {entity, undo_run} (POST /api/bulk-tidy/undo)."""
        from src.data import bulk_tidy
        from src.tools import list_forms
        run_id = bulk_tidy._new_run_id()
        with bulk_tidy._vault_run(run_id, f"entity {op}"):
            entity, fact = fn(*args, **kwargs)
        undo = list_forms.single_undo("entity_facts", op, str(fact.get("text") or "")[:120], [], owner=owner,
                                      run_id=run_id, vault_job=True)
        return {**entity, "undo_run": undo.get("undo")}

    @router.delete("/{entity_id}/facts/{index}")
    async def remove_fact(request: Request, entity_id: str, index: int, text: Optional[str] = None):
        """``text`` = the fact the caller saw (409 when the list moved); History row; Undo run."""
        from src.entities import facts as ef
        owner = require_user(request)
        out = await _call(_fact_run, owner, "remove_fact", ef.remove_fact, owner, entity_id, text, index=index,
                          source=_writer(request))
        await _own(request, owner, entity_id)
        return out

    @router.patch("/{entity_id}/facts/{index}")
    async def edit_fact(request: Request, entity_id: str, index: int, body: dict):
        """Correct one fact's text {text: as seen, new}; History before / after; Undo run."""
        from src.entities import facts as ef
        owner = require_user(request)
        seen = body.get("text")
        out = await _call(_fact_run, owner, "edit_fact", ef.edit_fact, owner, entity_id,
                          None if seen is None else str(seen), str(body.get("new") or ""), index=index,
                          source=_writer(request))
        await _own(request, owner, entity_id)
        return out

    @router.put("/{entity_id}/facts/{index}/date")
    async def date_fact(request: Request, entity_id: str, index: int, body: dict):
        """Set / clear one fact's structured date {text: as seen, date, date_kind, repeat} (entity_date trigger); empty
        date clears; History row; Undo run."""
        from src.entities import date_facts, facts as ef
        owner = require_user(request)
        try:
            meta = date_facts.clean_meta(body.get("date"), body.get("date_kind"), body.get("repeat"))
        except ValueError as exc:
            raise HTTPException(400, str(exc))
        seen = body.get("text")
        out = await _call(_fact_run, owner, "edit_fact", ef.set_date, owner, entity_id,
                          None if seen is None else str(seen), meta, index=index, source=_writer(request))
        await _own(request, owner, entity_id)
        return out

    @router.get("/{entity_id}/relations")
    async def relations(request: Request, entity_id: str):
        owner = require_user(request)
        await _call(es.get_entity, owner, entity_id)
        return {"relations": await _call(es.relations_of, owner, entity_id)}

    @router.post("/{entity_id}/relations")
    async def relate(request: Request, entity_id: str, body: dict):
        owner = require_user(request)
        dates = {k: body.get(k) or "" for k in ("since", "until") if k in body}
        out = await _call(es.relate, owner, entity_id, str(body.get("to_id") or ""),
                          body.get("type") or "related_to", body.get("note") or "",
                          source=_writer(request), **dates)
        await _own(request, owner, entity_id, str(body.get("to_id") or ""))
        return out

    @router.patch("/relations/{relation_id}")
    async def relation_dates(request: Request, relation_id: str, body: dict):
        """Since / until of one relation ("" clears)."""
        owner = require_user(request)
        dates = {k: body.get(k) or "" for k in ("since", "until") if k in body}
        return await _call(es.set_relation_dates, owner, relation_id, source=_writer(request), **dates)

    def _row_undo(owner: str, model_name: str, row_id: str) -> Optional[dict]:
        """What a removed relation / link was, for the client's Undo (re-add)."""
        from core import database as m
        model = getattr(m, model_name)
        with es._session() as db:
            r = es._visible(db.query(model), model, es.norm_owner(owner)).filter(model.id == row_id).first()
            if r is None:
                return None
            if model_name == "EntityLink":
                return {"entity_id": r.entity_id, "target_type": r.target_type, "target_id": r.target_id,
                        "note": r.note or ""}
            if not r.to_id:
                return None
            return {"from_id": r.from_id, "to_id": r.to_id, "type": r.type, "note": r.note or "",
                    "since": r.since or "", "until": r.until or ""}

    @router.delete("/relations/{relation_id}")
    async def unrelate(request: Request, relation_id: str):
        """``undo`` = the relation to POST back (``/{from_id}/relations``)."""
        owner = require_user(request)
        undo = await asyncio.to_thread(_row_undo, owner, "EntityRelIndex", relation_id)
        await _call(es.unrelate, owner, relation_id)
        return {"success": True, "undo": undo}

    @router.get("/{entity_id}/links")
    async def links(request: Request, entity_id: str):
        owner = require_user(request)
        await _call(es.get_entity, owner, entity_id)
        return {"links": await _call(es.links_of, owner, entity_id, titles=True)}

    @router.post("/{entity_id}/links")
    async def add_link(request: Request, entity_id: str, body: dict):
        owner = require_user(request)
        return await _call(es.link, owner, entity_id, body.get("target_type"), body.get("target_id"),
                           body.get("note") or "")

    @router.delete("/links/{link_id}")
    async def remove_link(request: Request, link_id: str):
        """``undo`` = the link to POST back (``/{entity_id}/links``)."""
        owner = require_user(request)
        undo = await asyncio.to_thread(_row_undo, owner, "EntityLink", link_id)
        await _call(es.unlink, owner, link_id)
        return {"success": True, "undo": undo}

    return router
