"""Research background task routes: /api/research/*."""

from core.off_loop import off_loop
import asyncio
import json
import logging
import re
import time
import uuid
from datetime import datetime
from pathlib import Path
from typing import List, Literal, Optional

from fastapi import APIRouter, Depends, HTTPException, Query, Request
from core.error_shape import server_error
from core.sse import format_sse
from src.data.maintenance import refuse_writes_during
from fastapi.responses import HTMLResponse, StreamingResponse
from pydantic import BaseModel, Field
from core.middleware import INTERNAL_TOOL_USER
from src.models.endpoints import _endpoint_enabled_models, resolve_endpoint
from core.deps import _auth_disabled, get_current_user
from core.owner_identity import REQUEST_SENTINEL_OWNERS
from src.constants import DEEP_RESEARCH_DIR, FAVICON_LINK_HTML, RESEARCH_ENDED_LISTED_SECONDS
from src.research import handler as rh_mod
from src.research import contract as rc, pipeline as research_pipeline, store as research_store

_SESSION_ID_RE = re.compile(r"^[a-zA-Z0-9-]{1,128}$")


def _validate_session_id(session_id: str) -> str:
    if not _SESSION_ID_RE.fullmatch(session_id):
        raise HTTPException(400, "Invalid session ID format")
    return session_id


_REPORT_MISSING_HTML = """<!doctype html><html lang="en"><head><meta charset="utf-8">
<meta name="viewport" content="width=device-width, initial-scale=1">""" + FAVICON_LINK_HTML + """<title>Report not found</title>
<style>:root{--bg:#282c34;--fg:#9cdef2;--red:#e06c75;--border:#355a66}
@media (prefers-color-scheme: light){:root{--bg:#f5f5f5;--fg:#2b2b2b;--border:#bbb}}
body{margin:0;min-height:100vh;display:flex;align-items:center;justify-content:center;background:var(--bg);color:var(--fg);
font:14px/1.5 "Fira Code",ui-monospace,monospace}
main{max-width:28rem;padding:24px;border:1px solid var(--border);border-radius:8px;margin:16px}
h1{font-size:16px;color:var(--red);margin:0 0 8px}a{color:var(--red)}</style></head>
<body><main><h1>Report not found</h1><p>This research was moved to the Trash, deleted, or the link is wrong.</p>
<p><a href="/">Back to Outis</a> (Research &gt; Older runs lists what is left).</p></main></body></html>"""


def _research_storage_root() -> Path:
    return Path(DEEP_RESEARCH_DIR).resolve()


def _find_research_path(session_id: str) -> Path | None:
    """Find persisted research file; path never from input."""
    expected_name = f"{_validate_session_id(session_id)}.json"
    root = _research_storage_root()
    for stored_path in root.glob("*.json"):
        if stored_path.name != expected_name:
            continue
        resolved = stored_path.resolve()
        try:
            resolved.relative_to(root)
        except ValueError:
            return None
        if not resolved.is_file():
            return None
        return resolved
    return None


def _require_research_path(session_id: str) -> Path:
    path = _find_research_path(session_id)
    if path is None:
        raise HTTPException(404, "Research not found")
    return path


def _find_owned_research_path(session_id: str, user: str) -> Path | None:
    path = _find_research_path(session_id)
    if path is None:
        return None
    try:
        owner = json.loads(path.read_text(encoding="utf-8")).get("owner")
    except Exception:
        return None
    if owner != user:
        return None
    return path


logger = logging.getLogger(__name__)

# Non-chat model substrings research never picks.
_NON_CHAT_MODEL = (
    "text-embedding", "embedding", "tts-", "whisper", "dall-e",
    "moderation", "rerank", "reranker", "clip", "stable-diffusion",
)

_RESEARCH_IMAGE_BLOCKLIST = {
    "cdn.shopify.com/s/files/1/0179/4388/7926/files/icon.png",
}


def _is_research_icon_or_logo_url(url: str) -> bool:
    path = url.lower().split("?")[0]
    return any(token in path for token in (
        "/logo", "logo_", "-logo", "favicon", "apple-touch-icon",
        "sprite", "icon-", "_icon", "/icons/", "badge",
    ))


def _research_thumbnail(data: dict) -> str:
    """First visible image, same as visual report hero."""
    hidden = set(data.get("hidden_images") or [])
    seen = set()

    def usable(image: str) -> bool:
        image = str(image or "").strip()
        if not image or image in seen or image in hidden:
            return False
        if not image.startswith("https://"):
            return False
        if image.endswith((".svg", ".ico", ".gif")):
            return False
        if any(blocked in image for blocked in _RESEARCH_IMAGE_BLOCKLIST):
            return False
        if _is_research_icon_or_logo_url(image):
            return False
        return True

    for source in data.get("sources") or []:
        if not isinstance(source, dict):
            continue
        image = str(source.get("image") or source.get("og_image") or "").strip()
        if usable(image):
            seen.add(image)
            return image
    for finding in data.get("raw_findings") or data.get("findings") or []:
        if not isinstance(finding, dict):
            continue
        image = str(finding.get("image") or finding.get("og_image") or "").strip()
        if usable(image):
            seen.add(image)
            return image
    return ""


def _first_chat_model(models) -> str:
    """First non-embedding/tts model, else models[0]."""
    for m in (models or []):
        if not any(p in str(m).lower() for p in _NON_CHAT_MODEL):
            return m
    return (models[0] if models else "")


def _resolve_research_endpoint(sess, owner: Optional[str] = None) -> tuple:
    """(endpoint_url, model, headers) for research; admin overrides first."""
    owner = owner or getattr(sess, "owner", None) or None
    url, model, headers = resolve_endpoint(
        "research",
        fallback_url=sess.endpoint_url,
        fallback_model=sess.model,
        fallback_headers=sess.headers,
        owner=owner,
    )
    return url, model, headers


def _owned_enabled_endpoint(db, owner, endpoint_id=None):
    """Enabled endpoint visible to `owner` (own + null-owner), optionally by id.

    SECURITY: owner scope stops spending another user's key. Empty owner = no filter.
    """
    from core.database import ModelEndpoint
    from core.deps import owner_filter
    q = db.query(ModelEndpoint).filter(ModelEndpoint.is_enabled == True)  # noqa: E712
    if endpoint_id:
        q = q.filter(ModelEndpoint.id == endpoint_id)
    return owner_filter(q, ModelEndpoint, owner).first()


def _resolve_endpoint_runtime(ep, owner=None, model: Optional[str] = None):
    """Endpoint row -> (chat_url, model, headers)."""
    from src.models.endpoints import (
        build_chat_url, build_headers, resolve_endpoint_runtime as resolve_model_endpoint_runtime,
    )

    try:
        base, api_key = resolve_model_endpoint_runtime(ep, owner=owner)
    except Exception as e:
        logger.warning("Could not resolve endpoint credentials for research: %s", e)
        return None

    ep_model = (model or "").strip()
    if not ep_model:
        ep_model = _first_chat_model(_endpoint_enabled_models(ep))
    if not ep_model:
        return None
    return build_chat_url(base), ep_model, build_headers(api_key, base)


def setup_research_routes(research_handler, session_manager=None) -> APIRouter:
    router = APIRouter(tags=["research"])
    research_pipeline.set_handler(research_handler)

    def _require_user(request: Request) -> str:
        """Require authenticated user; on-disk research not owner-scoped."""
        user = get_current_user(request)
        if not user:
            if _auth_disabled():
                return ""
            raise HTTPException(401, "Not authenticated")
        return user

    def _owns_in_memory(session_id: str, user: str) -> bool:
        """Ownership check: in-flight task, else on-disk JSON."""
        entry = research_handler._active_tasks.get(session_id)
        if entry is not None:
            return entry.get("owner", "") == user
        try:
            return _find_owned_research_path(session_id, user) is not None
        except HTTPException:
            return False

    def _require_owned_or_active_research_path(session_id: str, user: str) -> Path | None:
        """Check ownership once; return completed on-disk path."""
        entry = research_handler._active_tasks.get(session_id)
        if entry is not None:
            if entry.get("owner", "") != user:
                raise HTTPException(404, "No research found for this session")
            if entry.get("status") != "running":
                path = _find_owned_research_path(session_id, user)
                if path is not None:
                    return path
            return None

        path = _find_owned_research_path(session_id, user)
        if path is None:
            raise HTTPException(404, "No research found for this session")
        return path

    @router.get("/api/research/active")
    async def research_active(request: Request):
        """Running research tasks."""
        user = _require_user(request)
        active, ended = [], []
        now = time.time()
        for sid, entry in list(research_handler._active_tasks.items()):
            # SECURITY: only this user's tasks.
            if entry.get("owner", "") != user:
                continue
            brief = rh_mod.entry_brief(entry)
            if entry.get("status") != "running":
                if brief["ended_at"] and now - float(brief["ended_at"]) <= RESEARCH_ENDED_LISTED_SECONDS:
                    item = {"session_id": sid, "status": entry.get("status"), "query": entry.get("query", ""),
                            "mode": entry.get("mode") or "research", **brief}
                    if entry.get("stopped_reason"):
                        item["stopped_reason"] = entry["stopped_reason"]
                    if entry.get("status") == "error" and entry.get("result"):
                        item["error"] = str(entry["result"])[:500]
                    ended.append(item)
                continue
            if entry.get("status") == "running":
                active.append({
                    "session_id": sid,
                    "query": entry.get("query", ""),
                    "status": "running",
                    "progress": entry.get("progress", {}),
                    "source_state": research_handler.get_source_state(sid),
                    "source_coverage": research_handler.get_source_coverage(sid),
                    "navigation_trace": research_handler.get_navigation_trace(sid),
                    "action_trace": research_handler.get_action_trace(sid),
                    "started_at": entry.get("started_at", 0),
                    "category": research_handler.get_category(sid),
                    "mode": research_handler.get_mode(sid),
                    "project_id": entry.get("project_id"),
                    **brief,
                })
        from src.research import queue as research_queue
        return {"active": active, "ended": ended, "queued": research_queue.waiting(user), "at": now}

    @router.get("/api/research/status/{session_id}")
    async def research_status(session_id: str, request: Request):
        user = _require_user(request)
        _validate_session_id(session_id)
        status = research_handler.get_status(session_id) if _owns_in_memory(session_id, user) else None
        if status is None:
            from src.chat.routes.sessions import verify_session_owner
            verify_session_owner(request, session_id)
            return {"status": "idle", "active": False}
        try:
            source_state = research_handler.get_source_state(session_id)
            if isinstance(source_state, str) and source_state:
                status["source_state"] = source_state
            source_coverage = research_handler.get_source_coverage(session_id)
            if isinstance(source_coverage, dict) and source_coverage:
                status["source_coverage"] = source_coverage
        except Exception:
            pass
        try:
            navigation_trace = research_handler.get_navigation_trace(session_id)
            if isinstance(navigation_trace, list) and navigation_trace:
                status["navigation_trace"] = navigation_trace
            action_trace = research_handler.get_action_trace(session_id)
            if isinstance(action_trace, list) and action_trace:
                status["action_trace"] = action_trace
        except Exception:
            pass
        return status

    @router.post("/api/research/cancel/{session_id}")
    async def research_cancel(session_id: str, request: Request):
        user = _require_user(request)
        _validate_session_id(session_id)
        if not _owns_in_memory(session_id, user):
            raise HTTPException(404, "No research found for this session")
        cancelled = research_handler.cancel_research(session_id)
        return {"cancelled": cancelled}

    @router.post("/api/research/result/{session_id}")
    async def research_result(session_id: str, request: Request):
        user = _require_user(request)
        _validate_session_id(session_id)
        if not _owns_in_memory(session_id, user):
            raise HTTPException(404, "No research result available")
        result = research_handler.get_result(session_id)
        if result is None:
            raise HTTPException(404, "No research result available")
        sources = research_handler.get_sources(session_id) or []
        raw_findings = research_handler.get_raw_findings(session_id) or []
        analyzed_urls = research_handler.get_analyzed_urls(session_id) or []
        source_state = research_handler.get_source_state(session_id)
        source_coverage = research_handler.get_source_coverage(session_id)
        navigation_trace = research_handler.get_navigation_trace(session_id)
        action_trace = research_handler.get_action_trace(session_id)
        category = research_handler.get_category(session_id)
        mode = research_handler.get_mode(session_id)
        research_handler.clear_result(session_id)
        return {
            "result": result,
            "sources": sources,
            "raw_findings": raw_findings,
            "analyzed_urls": analyzed_urls,
            "source_state": source_state,
            "source_coverage": source_coverage,
            "navigation_trace": navigation_trace,
            "action_trace": action_trace,
            "category": category,
            "mode": mode,
        }

    def _assert_owns_research(session_id: str, user: str) -> None:
        """404-not-403 ownership gate. Call before read or mutate."""
        path = _require_research_path(session_id)
        try:
            owner = json.loads(path.read_text(encoding="utf-8")).get("owner")
        except Exception:
            raise HTTPException(404, "Research not found")
        if owner != user:
            raise HTTPException(404, "Research not found")

    @router.get("/api/research/report/{session_id}")
    async def research_report(session_id: str, request: Request):
        """Visual HTML report for completed research."""
        user = _require_user(request)
        try:
            _validate_session_id(session_id)
            _assert_owns_research(session_id, user)
        except HTTPException as exc:
            if exc.status_code in (400, 404):
                return HTMLResponse(_REPORT_MISSING_HTML, status_code=404)
            raise
        logger.info(f"Visual report requested for session {session_id}")
        try:
            html_content = research_handler.get_report_html(session_id)
        except Exception as e:
            logger.error(f"Visual report generation error: {e}", exc_info=True)
            raise server_error("Report generation failed", e) from e
        if html_content is None:
            logger.warning(f"No report data found for session {session_id}")
            raise HTTPException(404, "No visual report available for this session")
        return HTMLResponse(content=html_content)

    class HideImageRequest(BaseModel):
        url: str

    @router.post("/api/research/{session_id}/hide-image")
    async def research_hide_image(session_id: str, body: HideImageRequest, request: Request):
        """Hide image URL in visual report; persisted."""
        user = _require_user(request)
        _validate_session_id(session_id)
        _assert_owns_research(session_id, user)
        ok = research_handler.hide_image(session_id, body.url)
        if not ok:
            raise HTTPException(404, "Research not found")
        return {"ok": True}

    @router.post("/api/research/{session_id}/unhide-images")
    async def research_unhide_images(session_id: str, request: Request):
        """Clear hidden-images list."""
        user = _require_user(request)
        _validate_session_id(session_id)
        _assert_owns_research(session_id, user)
        ok = research_handler.unhide_all_images(session_id)
        if not ok:
            raise HTTPException(404, "Research not found")
        return {"ok": True}

    @router.get("/api/research/library")
    @off_loop
    async def research_library(
        request: Request,
        search: Optional[str] = Query(None),
        sort: str = Query("recent"),
        limit: int = Query(50),
        archived: bool = Query(False),
    ):
        user = _require_user(request)
        """List all completed research for the Library panel."""
        data_dir = Path(DEEP_RESEARCH_DIR)
        items = []
        for p in data_dir.glob("*.json"):
            try:
                d = json.loads(p.read_text(encoding="utf-8"))
                # SECURITY: own research only; ownerless JSON hidden.
                if d.get("owner") != user:
                    continue
                if bool(d.get("archived")) != archived:
                    continue
                query = d.get("query", "")
                if search and search.lower() not in query.lower():
                    continue
                sources = d.get("sources", [])
                items.append({
                    "id": p.stem,
                    "query": query,
                    "category": d.get("category") or "",
                    "mode": d.get("mode") or "research",
                    "mode": d.get("mode") or "research",
                    "source_count": len(sources),
                    "status": d.get("status", "done"),
                    "stopped_reason": d.get("stopped_reason") or None,
                    "duration": d.get("stats", {}).get("Duration", ""),
                    "rounds": d.get("stats", {}).get("Rounds", ""),
                    "started_at": d.get("started_at", 0),
                    "completed_at": d.get("completed_at", 0),
                    "archived": bool(d.get("archived")),
                    "thumbnail": _research_thumbnail(d),
                })
            except Exception:
                continue

        if sort == "recent":
            items.sort(key=lambda x: x["completed_at"] or 0, reverse=True)
        elif sort == "oldest":
            items.sort(key=lambda x: x["completed_at"] or 0)
        elif sort == "most-messages":
            items.sort(key=lambda x: x["source_count"], reverse=True)
        elif sort == "alpha":
            items.sort(key=lambda x: x["query"].lower())

        return {"research": items[:limit], "total": len(items)}

    @router.get("/api/research/detail/{session_id}")
    @off_loop
    async def research_detail(session_id: str, request: Request):
        """Full result JSON for Library preview."""
        user = _require_user(request)
        _validate_session_id(session_id)
        path = _require_research_path(session_id)
        try:
            data = json.loads(path.read_text(encoding="utf-8"))
        except Exception as e:
            raise server_error("Failed to read research", e) from e
        # SECURITY: 404 not 403
        if data.get("owner") != user:
            raise HTTPException(404, "Research not found")
        return data

    @router.post("/api/research/{session_id}/archive")
    async def research_archive(session_id: str, request: Request, archived: bool = Query(True)):
        """Soft-archive / restore."""
        user = _require_user(request)
        _validate_session_id(session_id)
        path = _require_research_path(session_id)
        from src.research.handler import update_research_json

        def _archive(data):
            if data.get("owner") != user:
                raise HTTPException(404, "Research not found")
            data["archived"] = bool(archived)
        try:
            if update_research_json(session_id, _archive, create=False) is None:
                raise HTTPException(404, "Research not found")
        except HTTPException:
            raise
        except Exception as e:
            raise server_error("Failed to update research", e) from e
        return {"ok": True, "id": session_id, "archived": bool(archived)}

    @router.delete("/api/research/{session_id}")
    async def research_delete(session_id: str, request: Request):
        """Move result to Trash."""
        user = _require_user(request)
        _validate_session_id(session_id)
        from src.research import trash as research_trash
        try:
            await asyncio.to_thread(research_trash.trash_report, user, session_id, DEEP_RESEARCH_DIR)
        except research_trash.ResearchTrashError:
            # SECURITY: foreign report = missing
            return {"deleted": False}
        return {"deleted": True, "trashed": True, "undo": {"source": "research", "id": session_id}}

    # ── Panel endpoints: research without chat ────────────────────────────────

    class ResearchStartRequest(BaseModel):
        query: str
        origin_chat_id: Optional[str] = None
        max_rounds: int = Field(default=0, ge=0)
        search_provider: Optional[str] = None
        endpoint_id: Optional[str] = None
        model: Optional[str] = None
        max_time: int = Field(default=0, ge=0, le=86400)
        extraction_timeout: Optional[int] = Field(default=None, ge=15, le=3600)
        extraction_concurrency: Optional[int] = Field(default=None, ge=1, le=12)
        category: Optional[Literal["product", "comparison", "howto", "factcheck"]] = None
        project: bool = False
        spec: Optional[dict] = None

    def _research_owner(request: Request) -> str:
        from core.deps import require_privilege
        user = require_privilege(request, "can_use_research")
        if user == INTERNAL_TOOL_USER:
            tool_owner = (request.headers.get("X-Outis-Owner") or "").strip()
            if tool_owner and tool_owner not in REQUEST_SENTINEL_OWNERS:
                auth_mgr = getattr(request.app.state, "auth_manager", None)
                if auth_mgr is not None and getattr(auth_mgr, "is_configured", False):
                    try:
                        privs = auth_mgr.get_privileges(tool_owner) or {}
                        if not privs.get("can_use_research", True):
                            raise HTTPException(403, f"Your account is not allowed to can use research.")
                    except HTTPException:
                        raise
                    except Exception:
                        pass
                user = tool_owner
        return user

    def _resolve_target(user: str, endpoint_id: Optional[str], model: Optional[str]) -> tuple:
        """(chat url, model, headers) for ``user``'s research run, checked against the account's model limits."""
        from src.models.allowed import ModelNotAllowedError, require_owner_model
        target = _find_target(user, endpoint_id, model)
        try:
            require_owner_model(user, target[1])
        except ModelNotAllowedError as e:
            raise HTTPException(403, str(e)) from e
        return target

    def _find_target(user: str, endpoint_id: Optional[str], model: Optional[str]) -> tuple:
        if endpoint_id:
            from core.database import SessionLocal
            with SessionLocal() as db:
                ep = _owned_enabled_endpoint(db, user, endpoint_id)
                if not ep:
                    raise HTTPException(404, "Endpoint not found or disabled")
                resolved = _resolve_endpoint_runtime(ep, owner=user, model=model)
                if not resolved:
                    raise HTTPException(400, "Endpoint is not configured with a usable model.")
                return resolved
        ep_url, ep_model, ep_headers = resolve_endpoint("research", owner=user)
        if not ep_url:
            ep_url, ep_model, ep_headers = resolve_endpoint("utility", owner=user)
        if not ep_url:
            ep_url, ep_model, ep_headers = resolve_endpoint("default", owner=user)
        if not ep_url:
            ep_url, ep_model, ep_headers = resolve_endpoint("chat", owner=user)
        if not ep_url:
            from core.database import SessionLocal
            with SessionLocal() as db:
                ep = _owned_enabled_endpoint(db, user)
                if ep:
                    resolved = _resolve_endpoint_runtime(ep, owner=user)
                    if resolved:
                        ep_url, ep_model, ep_headers = resolved
        if not ep_url:
            raise HTTPException(400, "No endpoints configured. Add one in Settings first.")
        if model:
            ep_model = model
        return ep_url, ep_model, ep_headers

    @router.post("/api/research/start", dependencies=[Depends(refuse_writes_during)])
    async def research_start(body: ResearchStartRequest, request: Request):
        """Launch research job from panel."""
        user = _research_owner(request)
        delivery = getattr(request.app.state, 'background_tool_jobs', None)
        return await _launch(user, body, delivery)

    async def _launch(user: str, body: ResearchStartRequest, delivery=None) -> dict:
        """Start one run for ``user`` (panel start, queue runner)."""
        if body.project:
            ep_url, ep_model, ep_headers = _resolve_target(user, body.endpoint_id, body.model)
            spec = dict(body.spec or {})
            spec.setdefault("questions", "skip")
            if body.max_rounds:
                spec.setdefault("max_rounds", body.max_rounds)
            if body.search_provider:
                spec.setdefault("search_provider", body.search_provider)
            out = await _pipeline_call(research_pipeline.create(
                user, body.query, spec, session_id=body.origin_chat_id,
                target=(ep_url, ep_model, ep_headers)))
            run_id = out.get("run_id")
            return {"session_id": run_id or out["id"], "project_id": out["id"],
                    "started_at": (getattr(research_handler, "_active_tasks", None) or {}).get(run_id or "", {}).get("started_at"),
                    "status": out["status"], "questions": out.get("questions") or [],
                    "query": body.query, "category": "", "mode": "project"}
        session_id = f"rp-{uuid.uuid4().hex[:12]}"
        if body.origin_chat_id:
            from core.database import SessionLocal, Session as DbSession
            with SessionLocal() as db:
                origin = db.get(DbSession, body.origin_chat_id)
                if origin is None or origin.owner != user:
                    raise HTTPException(404, 'Origin chat not found')
            if delivery is None:
                raise HTTPException(503, 'Background chat delivery is unavailable')

        ep_url, ep_model, ep_headers = _resolve_target(user, body.endpoint_id, body.model)

        effective_max_rounds = body.max_rounds
        if body.origin_chat_id and 'max_rounds' not in body.model_fields_set:
            effective_max_rounds = 2
        if body.origin_chat_id:
            delivery.register(session_id, body.origin_chat_id, user, 'research', body.query, effective_max_rounds)
        research_handler.start_research(
            session_id=session_id,
            query=body.query,
            llm_endpoint=ep_url,
            llm_model=ep_model,
            max_time=body.max_time,
            llm_headers=ep_headers,
            max_rounds=effective_max_rounds,
            search_provider=body.search_provider or None,
            category=body.category or None,
            extraction_timeout=body.extraction_timeout,
            extraction_concurrency=body.extraction_concurrency,
            owner=user,
            on_complete=(lambda sid, result, sources, findings: delivery.complete(sid, result, sources))
                if body.origin_chat_id else None,
            chat_id=body.origin_chat_id or "",
        )
        return {
            "session_id": session_id,
            "status": "running",
            "started_at": (getattr(research_handler, "_active_tasks", None) or {}).get(session_id, {}).get("started_at"),
            "query": body.query,
            "category": body.category or "",
            "mode": "research",
        }

    class ResearchQueueItem(BaseModel):
        query: str
        settings: dict = {}

    class ResearchQueueRequest(BaseModel):
        items: List[ResearchQueueItem]

    @router.post("/api/research/queue", dependencies=[Depends(refuse_writes_during)])
    async def research_queue_start(body: ResearchQueueRequest, request: Request):
        from src.constants import RESEARCH_QUEUE_MAX_ITEMS
        from src.research import queue as research_queue
        user = _research_owner(request)
        items = [it for it in body.items if it.query.strip()][:RESEARCH_QUEUE_MAX_ITEMS]
        if not items:
            raise HTTPException(400, "Nothing queued")
        prepared = []
        for it in items:
            raw = {k: v for k, v in (it.settings or {}).items() if k != "origin_chat_id"}
            try:
                req = ResearchStartRequest(**{**raw, "query": it.query})
            except Exception as exc:
                raise HTTPException(422, f"Settings not valid for \u201c{it.query[:50]}\u201d: {exc}") from exc
            prepared.append({"query": it.query, "settings": it.settings, "body": req.model_dump()})

        async def launch(body: dict) -> str:
            out = await _launch(user, ResearchStartRequest(**body))
            return str(out.get("session_id") or "")

        def is_live(run_id: str) -> bool:
            entry = (getattr(research_handler, "_active_tasks", None) or {}).get(run_id) or {}
            return entry.get("status") == "running"

        return research_queue.start(user, prepared, launch, is_live)

    @router.post("/api/research/queue/{queue_id}/drop")
    async def research_queue_drop(queue_id: str, request: Request):
        from src.research import queue as research_queue
        user = _require_user(request)
        body = await request.json() if (request.headers.get("content-type") or "").startswith("application/json") else {}
        try:
            index = int((body or {}).get("index"))
        except (TypeError, ValueError):
            raise HTTPException(400, "index is required")
        return {"dropped": research_queue.drop(user, queue_id, index)}

    @router.get('/api/research/chat-jobs/{chat_id}')
    async def chat_research_jobs(chat_id: str, request: Request):
        user = _require_user(request)
        delivery = getattr(request.app.state, 'background_tool_jobs', None)
        return {'jobs': delivery.list_for_chat(chat_id, user) if delivery else []}

    @router.get("/api/research/stream/{session_id}")
    async def research_stream(session_id: str, request: Request):
        """SSE stream of research progress."""
        user = _require_user(request)
        _validate_session_id(session_id)
        if not _owns_in_memory(session_id, user):
            raise HTTPException(404, "No research found for this session")
        async def _generate():
            last_payload = None
            while True:
                status = research_handler.get_status(session_id)
                if status is None:
                    yield format_sse({'status': 'not_found'})
                    return
                st = status.get("status", "")
                progress = status.get("progress", {})
                payload = {
                    **progress,
                    'status': st,
                    'category': research_handler.get_category(session_id),
                    'mode': research_handler.get_mode(session_id),
                }
                project_id = research_handler._active_tasks.get(session_id, {}).get("project_id")
                if project_id:
                    payload['project_id'] = project_id
                try:
                    source_state = research_handler.get_source_state(session_id)
                    if source_state:
                        payload["source_state"] = source_state
                    source_coverage = research_handler.get_source_coverage(session_id)
                    if source_coverage:
                        payload["source_coverage"] = source_coverage
                    navigation_trace = research_handler.get_navigation_trace(session_id)
                    if navigation_trace:
                        payload["navigation_trace"] = navigation_trace
                    action_trace = research_handler.get_action_trace(session_id)
                    if action_trace:
                        payload["action_trace"] = action_trace
                except Exception:
                    pass
                if payload != last_payload:
                    last_payload = payload
                    yield format_sse(payload)
                if st != "running":
                    final = {'status': st, 'final': True}
                    task = research_handler._active_tasks.get(session_id, {})
                    if st == "error" and task.get("result"):
                        final['error'] = str(task["result"])[:500]
                    if status.get("stopped_reason"):
                        final['stopped_reason'] = status["stopped_reason"]
                    yield format_sse(final)
                    return
                await asyncio.sleep(1.5)

        return StreamingResponse(
            _generate(),
            media_type="text/event-stream",
            headers={"Cache-Control": "no-cache", "X-Accel-Buffering": "no"},
        )

    @router.post("/api/research/result-peek/{session_id}")
    @off_loop
    async def research_result_peek(session_id: str, request: Request):
        """Research result without clearing (panel)."""
        user = _require_user(request)
        _validate_session_id(session_id)
        owned_disk_path = _require_owned_or_active_research_path(session_id, user)
        result = research_handler.get_result(session_id)
        if result is None:
            p = owned_disk_path
            if p is not None:
                d = json.loads(p.read_text(encoding="utf-8"))
                return {
                    "result": d.get("result", ""),
                    "sources": d.get("sources", []),
                    "raw_findings": d.get("raw_findings", []),
                    "analyzed_urls": d.get("analyzed_urls", []),
                    "source_state": d.get("source_state", ""),
                    "source_coverage": d.get("source_coverage", {}),
                    "navigation_trace": d.get("navigation_trace", []),
                    "action_trace": d.get("action_trace", []),
                    "category": d.get("category") or "",
                }
            raise HTTPException(404, "No research result available")
        sources = research_handler.get_sources(session_id) or []
        raw_findings = research_handler.get_raw_findings(session_id) or []
        analyzed_urls = research_handler.get_analyzed_urls(session_id) or []
        source_state = research_handler.get_source_state(session_id)
        source_coverage = research_handler.get_source_coverage(session_id)
        navigation_trace = research_handler.get_navigation_trace(session_id)
        action_trace = research_handler.get_action_trace(session_id)
        return {
            "result": result,
            "sources": sources,
            "raw_findings": raw_findings,
            "analyzed_urls": analyzed_urls,
            "source_state": source_state,
            "source_coverage": source_coverage,
            "navigation_trace": navigation_trace,
            "action_trace": action_trace,
            "category": research_handler.get_category(session_id),
            "mode": research_handler.get_mode(session_id),
        }

    @router.post("/api/research/spinoff/{session_id}", dependencies=[Depends(refuse_writes_during)])
    @off_loop
    async def research_spinoff(session_id: str, request: Request):
        """New chat seeded with research report as context."""
        user = _require_user(request)
        _validate_session_id(session_id)
        # SECURITY: ownership gate before read.
        owned_disk_path = _require_owned_or_active_research_path(session_id, user)
        if session_manager is None:
            raise HTTPException(500, "session_manager not configured")

        result = research_handler.get_result(session_id)
        sources = research_handler.get_sources(session_id) or []
        query = ""

        path = owned_disk_path
        if path is not None:
            try:
                disk = json.loads(path.read_text(encoding="utf-8"))
                if not result:
                    result = disk.get("result")
                if not sources:
                    sources = disk.get("sources", []) or []
                query = disk.get("query", "") or ""
            except Exception as e:
                logger.warning(f"Could not read research JSON for spinoff: {e}")

        if not result:
            raise HTTPException(404, "No research result available for this session")

        ep_url, ep_model, ep_headers = "", "", {}
        try:
            src_sess = session_manager.get_session(session_id)
            ep_url = src_sess.endpoint_url or ""
            ep_model = src_sess.model or ""
            ep_headers = dict(src_sess.headers or {})
        except KeyError:
            pass

        def _merge(r_url, r_model, r_headers):
            nonlocal ep_url, ep_model, ep_headers
            if not ep_url and r_url:
                ep_url = r_url
            if not ep_model and r_model:
                ep_model = r_model
            if not ep_headers and r_headers:
                ep_headers = dict(r_headers)

        if not ep_url or not ep_model:
            _merge(*resolve_endpoint("chat", owner=user))
        if not ep_url or not ep_model:
            _merge(*resolve_endpoint("research", owner=user))
        if not ep_url or not ep_model:
            _merge(*resolve_endpoint("utility", owner=user))
        if not ep_url or not ep_model:
            from core.database import SessionLocal
            from src.models.endpoints import normalize_base, build_chat_url, build_headers
            with SessionLocal() as db:
                ep = _owned_enabled_endpoint(db, user)
                if ep:
                    base = normalize_base(ep.base_url)
                    fallback_url = build_chat_url(base)
                    fallback_headers = build_headers(ep.api_key, base)
                    _merge(fallback_url, _first_chat_model(_endpoint_enabled_models(ep)), fallback_headers)

        if not ep_url or not ep_model:
            raise HTTPException(400, "No endpoint configured — add one in Settings first")

        new_sid = str(uuid.uuid4())

        title_query = (query or "research").strip()
        if len(title_query) > 60:
            title_query = title_query[:57] + "…"
        new_name = f"Follow-up: {title_query}"

        new_sess = session_manager.create_session(
            session_id=new_sid,
            name=new_name,
            endpoint_url=ep_url,
            model=ep_model,
            owner=user,
        )
        if ep_headers:
            new_sess.headers = ep_headers
            session_manager.save_sessions()
        try:
            from src.automations.event_bus import fire_event
            fire_event("session_created", user)
        except Exception:
            logger.debug("session_created event dispatch failed", exc_info=True)

        date_str = datetime.utcnow().strftime("%Y-%m-%d")
        primer = (
            f"[Research context — {date_str}]\n\n"
            f"The user previously ran a research investigation. Use the "
            f"report below as your primary knowledge base when answering "
            f"follow-up questions. If the user asks something not covered, "
            f"say so plainly rather than guessing.\n\n"
            f"=== ORIGINAL QUERY ===\n{query or '(not recorded)'}\n\n"
            f"=== REPORT ===\n{result}"
        )

        from core.models import ChatMessage
        new_sess.add_message(ChatMessage(
            role="system",
            content=primer,
            metadata={"research_spinoff_from": session_id},
        ))
        session_manager.save_sessions()

        return {
            "session_id": new_sid,
            "name": new_name,
            "source_count": len(sources),
        }

    # ── research project routes (owner-scoped, other owner = 404) ─────────────
    class ProjectCreateBody(BaseModel):
        question: str = Field(min_length=1, max_length=8000)
        title: str = Field(default="", max_length=200)
        spec: Optional[dict] = None
        folder_id: Optional[str] = None
        session_id: Optional[str] = None
        endpoint_id: Optional[str] = None
        model: Optional[str] = None

    class AnswersBody(BaseModel):
        round: int = Field(ge=1, le=2)
        answers: Optional[dict] = None
        skip: bool = False

    class SourcePatchBody(BaseModel):
        override: Optional[Literal["include", "exclude"]] = None
        source_class: Optional[str] = None

    class DraftBody(BaseModel):
        spec: Optional[dict] = None
        feedback: str = Field(default="", max_length=8000)
        from_draft_id: Optional[str] = None
        use_comments: bool = True

    class DigBody(BaseModel):
        focus: str = Field(min_length=1, max_length=1000)
        max_rounds: int = Field(default=2, ge=1)
        new_draft: bool = True

    class ReviseBody(BaseModel):
        feedback: str = Field(min_length=1, max_length=4000)
        rounds: Optional[int] = Field(default=None, ge=0)
        cleanup: bool = True
        new_draft: bool = True

    class FlagBody(BaseModel):
        pinned: Optional[bool] = None
        archived: Optional[bool] = None

    class PresetBody(BaseModel):
        spec: dict

    def _project_id(project_id: str) -> str:
        if not _SESSION_ID_RE.match(project_id or ""):
            raise HTTPException(400, "Invalid research id")
        return project_id

    async def _pipeline_call(awaitable):
        try:
            return await awaitable
        except research_pipeline.PipelineError as exc:
            raise HTTPException(exc.status, str(exc))
        except NotImplementedError:
            raise HTTPException(501, "Research storage is not available yet")

    def _sync_call(fn, *args, **kwargs):
        try:
            return fn(*args, **kwargs)
        except research_pipeline.PipelineError as exc:
            raise HTTPException(exc.status, str(exc))
        except NotImplementedError:
            raise HTTPException(501, "Research storage is not available yet")

    async def _thread_call(fn, *args, **kwargs):
        return await asyncio.to_thread(_sync_call, fn, *args, **kwargs)

    def _owned_project(user: str, project_id: str) -> dict:
        project = _sync_call(research_store.get_project, user, _project_id(project_id))
        if not project:
            raise HTTPException(404, "Research not found")
        return project

    async def _owned_project_off_loop(user: str, project_id: str) -> dict:
        project = await _thread_call(research_store.get_project, user, _project_id(project_id))
        if not project:
            raise HTTPException(404, "Research not found")
        return project

    @router.post(rc.PROJECTS, dependencies=[Depends(refuse_writes_during)])
    async def project_create(body: ProjectCreateBody, request: Request):
        user = _research_owner(request)
        target = _resolve_target(user, body.endpoint_id, body.model)
        if body.session_id:
            from core.database import SessionLocal, Session as DbSession
            with SessionLocal() as db:
                origin = db.get(DbSession, body.session_id)
                if origin is None or origin.owner != user:
                    raise HTTPException(404, "Origin chat not found")
        return await _pipeline_call(research_pipeline.create(
            user, body.question, body.spec or {}, title=body.title, folder_id=body.folder_id,
            session_id=body.session_id, target=target))

    @router.post(rc.TIDY, dependencies=[Depends(refuse_writes_during)])
    async def tidy_now(request: Request):
        user = _require_user(request)
        from src.research.tidy import tidy_owner
        return await asyncio.to_thread(tidy_owner, user)

    @router.get(rc.PROJECTS)
    async def project_list(request: Request, search: str = "", archived: bool = False,
                           pinned: Optional[bool] = None, status: Optional[str] = None,
                           limit: int = Query(50, ge=1, le=200), offset: int = Query(0, ge=0)):
        user = _require_user(request)
        try:
            await research_pipeline.resume_stale(user)
        except Exception:
            logger.debug("research resume_stale failed", exc_info=True)
        return await _thread_call(research_store.list_projects, user, search=search, archived=archived,
                                  pinned=pinned, status=status, limit=limit, offset=offset)

    @router.get(rc.PROJECT)
    async def project_get(project_id: str, request: Request):
        user = _require_user(request)
        return await _owned_project_off_loop(user, project_id)

    @router.delete(rc.PROJECT)
    async def project_delete(project_id: str, request: Request):
        user = _require_user(request)
        _owned_project(user, project_id)
        research_pipeline.cancel(user, project_id)
        deleted = _sync_call(research_store.delete_project, user, project_id)
        if deleted is None:
            raise HTTPException(404, "Research not found")
        return {"ok": True, "deleted_docs": int(deleted or 0)}

    @router.post("/api/research/projects/{project_id}/cancel")
    async def project_cancel(project_id: str, request: Request):
        user = _require_user(request)
        _owned_project(user, project_id)
        return {"id": project_id, "cancelled": research_pipeline.cancel(user, project_id)}

    # ── topic's stored draft images ───────────────────────────────────────────
    @router.get("/api/research/projects/{project_id}/images/{name}")
    async def project_image(project_id: str, name: str, request: Request):
        from fastapi.responses import FileResponse
        from src.research import images as research_images
        user = _require_user(request)
        path = await asyncio.to_thread(research_images.image_file, user, _project_id(project_id), name)
        if path is None:
            raise HTTPException(404, "Image not found")
        return FileResponse(str(path), media_type=research_images.mime_for(name), headers={
            "X-Content-Type-Options": "nosniff", "Content-Security-Policy": "sandbox; default-src 'none'",
            "Cache-Control": "private, max-age=86400"})

    @router.get("/api/research/projects/{project_id}/images/{name}/choices")
    async def project_image_choices(project_id: str, name: str, request: Request):
        """Swap-image candidates: alternates + topic's stored images."""
        from src.research import images as research_images
        user = _require_user(request)
        out = await asyncio.to_thread(research_images.image_choices, user, _project_id(project_id), name)
        if out is None:
            raise HTTPException(404, "Image not found")
        return out

    @router.post(rc.PROJECT_ANSWERS)
    async def project_answers(project_id: str, body: AnswersBody, request: Request):
        user = _research_owner(request)
        _owned_project(user, project_id)
        answers = {str(k): str(v) for k, v in (body.answers or {}).items() if v is not None}
        return await _pipeline_call(research_pipeline.submit_answers(
            user, project_id, body.round, answers, skip=body.skip))

    @router.get(rc.PROJECT_SOURCES)
    async def project_sources(project_id: str, request: Request):
        user = _require_user(request)
        await _owned_project_off_loop(user, project_id)
        return {"sources": await _thread_call(research_store.list_sources, user, project_id)}

    @router.patch(rc.PROJECT_SOURCE)
    async def project_source_patch(project_id: str, source_id: str, body: SourcePatchBody, request: Request):
        from src.constants import RESEARCH_SOURCE_CLASSES
        user = _require_user(request)
        _owned_project(user, project_id)
        if body.source_class is not None and body.source_class not in RESEARCH_SOURCE_CLASSES:
            raise HTTPException(400, "Unknown source class")
        source = _sync_call(research_store.set_source_override, user, project_id, _project_id(source_id),
                            override=body.override, source_class=body.source_class)
        if not source:
            raise HTTPException(404, "Source not found")
        return source

    @router.get(rc.PROJECT_FINDINGS)
    async def project_findings(project_id: str, request: Request, topic: str = "", search: str = "",
                               include_dropped: bool = False):
        user = _require_user(request)
        await _owned_project_off_loop(user, project_id)
        findings = await _thread_call(research_store.list_findings, user, project_id, include_dropped=include_dropped)
        if topic.strip():
            needle = topic.strip().lower()
            findings = [f for f in findings if needle in str(f.get("topic") or "").lower()]
        if search.strip():
            needle = search.strip().lower()
            findings = [f for f in findings
                        if needle in f"{f.get('claim') or ''} {f.get('quote') or ''}".lower()]
        return {"findings": findings}

    @router.post(rc.PROJECT_DRAFTS)
    async def project_new_draft(project_id: str, body: DraftBody, request: Request):
        user = _research_owner(request)
        _owned_project(user, project_id)
        return _sync_call(research_pipeline.start_draft, user, project_id, spec_overrides=body.spec or {},
                          feedback=body.feedback, from_draft_id=body.from_draft_id,
                          use_comments=body.use_comments, target=_resolve_target(user, None, None))

    @router.post(rc.PROJECT_DIG)
    async def project_dig(project_id: str, body: DigBody, request: Request):
        user = _research_owner(request)
        _owned_project(user, project_id)
        return _sync_call(research_pipeline.start_dig, user, project_id, focus=body.focus,
                          max_rounds=body.max_rounds, new_draft=body.new_draft,
                          target=_resolve_target(user, None, None))

    @router.post(rc.PROJECT_REVISE)
    async def project_revise(project_id: str, body: ReviseBody, request: Request):
        user = _research_owner(request)
        _owned_project(user, project_id)
        return _sync_call(research_pipeline.start_revise, user, project_id, feedback=body.feedback,
                          rounds=body.rounds, cleanup=body.cleanup, new_draft=body.new_draft,
                          target=_resolve_target(user, None, None))

    def _not_busy(project: dict) -> None:
        if project.get("status") in ("running", "writing"):
            raise HTTPException(409, "The research is busy; wait for the current run to finish.")

    async def _rerender(user: str, project_id: str) -> None:
        await asyncio.to_thread(research_pipeline._render_views, user, project_id)

    @router.get(rc.PROJECT_CHANGES)
    async def project_changes(project_id: str, request: Request):
        user = _require_user(request)
        await _owned_project_off_loop(user, project_id)
        return {"changes": await _thread_call(research_store.list_changes, user, project_id)}

    @router.post(rc.PROJECT_CHANGE_REVERT)
    async def project_change_revert(project_id: str, event_id: int, request: Request):
        user = _require_user(request)
        _not_busy(_owned_project(user, project_id))
        change = _sync_call(research_store.revert_change, user, project_id, event_id)
        if not change:
            raise HTTPException(404, "Change not found")
        await _rerender(user, project_id)
        return change

    @router.post(rc.PROJECT_SOURCE_RESTORE)
    async def project_source_restore(project_id: str, source_id: str, request: Request):
        user = _require_user(request)
        _not_busy(_owned_project(user, project_id))
        source = _sync_call(research_store.restore_source, user, project_id, _project_id(source_id))
        if not source:
            raise HTTPException(404, "Source not found")
        await _rerender(user, project_id)
        return source

    @router.post(rc.PROJECT_FINDING_RESTORE)
    async def project_finding_restore(project_id: str, finding_id: str, request: Request):
        user = _require_user(request)
        _not_busy(_owned_project(user, project_id))
        finding = _sync_call(research_store.restore_finding, user, project_id, _project_id(finding_id))
        if not finding:
            raise HTTPException(404, "Finding not found")
        await _rerender(user, project_id)
        return finding

    @router.post(rc.PROJECT_PIN)
    async def project_pin(project_id: str, body: FlagBody, request: Request):
        user = _require_user(request)
        _owned_project(user, project_id)
        pinned = bool(body.pinned if body.pinned is not None else True)
        _sync_call(research_store.update_project, user, project_id, pinned=pinned)
        return {"id": project_id, "pinned": pinned}

    @router.post(rc.PROJECT_ARCHIVE)
    async def project_archive(project_id: str, body: FlagBody, request: Request):
        user = _require_user(request)
        _owned_project(user, project_id)
        archived = bool(body.archived if body.archived is not None else True)
        _sync_call(research_store.update_project, user, project_id, archived=archived)
        return {"id": project_id, "archived": archived}

    @router.get(rc.PROJECT_PROPOSALS)
    async def project_proposals(project_id: str, request: Request):
        user = _require_user(request)
        _owned_project(user, project_id)
        return {"proposals": research_pipeline.list_proposals(user, project_id)}

    @router.get(rc.PRESETS)
    async def research_presets(request: Request):
        from src.research.spec import BUILTIN_PRESET_LABELS, BUILTIN_PRESETS, list_user_presets
        user = _require_user(request)
        return {"builtin": BUILTIN_PRESETS, "labels": BUILTIN_PRESET_LABELS, "user": list_user_presets(user)}

    @router.put(rc.PRESET)
    async def research_preset_save(name: str, body: PresetBody, request: Request):
        from src.research.spec import save_user_preset
        user = _require_user(request)
        try:
            spec = save_user_preset(user, name, body.spec)
        except ValueError as exc:
            raise HTTPException(400, str(exc))
        return {"name": name, "spec": spec}

    @router.delete(rc.PRESET)
    async def research_preset_delete(name: str, request: Request):
        from src.research.spec import delete_user_preset
        user = _require_user(request)
        if not delete_user_preset(user, name):
            raise HTTPException(404, "Preset not found")
        return {"ok": True}

    return router
