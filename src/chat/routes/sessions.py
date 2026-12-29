from core.off_loop import off_loop
import asyncio
import re
import html
import json
import uuid
import time
from pathlib import Path
from fastapi import APIRouter, Form, HTTPException, Response, Request, Depends, Query
import logging

from core import private_chats
from core.database import contains
from core.session_manager import SessionManager
from core.models import ChatMessage
from src.chat import private_cleanup
from src.chat.request_models import SessionResponse
from core.database import Session as DbSession, SessionLocal, Document, GalleryImage, utcnow_naive, utc_iso
from core.deps import (
    effective_user, _auth_disabled, is_agent_request, owner_filter, is_delegated_credential, require_chat_api_token_scope,
)
from src.chat.session_actions import is_session_recently_active
from src.documents import item_tags
from core.upload_refs import reserve_message_upload_references
from src.trust.approvals.scopes import sanitize_client_message_metadata
from core.jsonutil import loads_or
from core.request_body import json_object
from src.trust.security import blocked_tools_for_owner


def _sanitize_export_filename(name: str) -> str:
    """Safe filename for Content-Disposition."""
    name = name if isinstance(name, str) else ""
    name = re.sub(r"[^A-Za-z0-9._-]", "_", name)
    return name[:128]


def _content_to_text(content) -> str:
    """Message content as plain text; "" when none."""
    if isinstance(content, str):
        return content
    if isinstance(content, list):
        return "\n".join(
            b.get("text", "") for b in content
            if isinstance(b, dict) and b.get("text")
        )
    return ""


def _context_info_skill_inventory(
    skills_manager, owner: str | None, limit: int = 80
) -> list[dict]:
    """Compact skill index for TUI; no skill page bodies."""
    if not skills_manager:
        return []
    try:
        indexed = skills_manager.index_for(owner=owner, active_toolsets=None)
    except Exception:
        return []
    try:
        loaded = skills_manager.load(owner=owner)
    except Exception:
        loaded = []
    paths_by_name = {
        str(skill.get("name") or ""): str(skill.get("path") or "").strip()
        for skill in loaded
        if isinstance(skill, dict)
    }
    out: list[dict] = []
    seen: set[str] = set()
    for row in indexed:
        if not isinstance(row, dict):
            continue
        name = str(row.get("name") or "").strip()
        if not name or name in seen:
            continue
        item = {"name": name}
        description = str(row.get("description") or "").strip()
        if description:
            item["description"] = description
        path = paths_by_name.get(name, "")
        if path:
            item["source"] = f"file: {path}"
        out.append(item)
        seen.add(name)
        if len(out) >= limit:
            break
    return out


def _context_info_tool_inventory(limit: int = 80) -> list[dict]:
    """Compact built-in tool metadata for TUI."""
    try:
        from src.tools.index import BUILTIN_TOOL_DESCRIPTIONS
    except Exception:
        return []
    out: list[dict] = []
    for name, description in BUILTIN_TOOL_DESCRIPTIONS.items():
        clean_name = str(name or "").strip()
        if not clean_name:
            continue
        item = {"name": clean_name, "source": "backend"}
        clean_description = re.sub(r"\s+", " ", str(description or "")).strip()
        if clean_description:
            item["description"] = clean_description[:280]
        out.append(item)
        if len(out) >= limit:
            break
    return out


def _context_info_agents_md_inventory(workspace: str | None, limit: int = 8) -> list[dict]:
    """AGENTS.md paths for active workspace."""
    try:
        from src.tools.execution import vet_workspace
        root = vet_workspace(workspace or "")
    except Exception:
        root = None
    if not root:
        return []

    start = Path(root).resolve()
    candidates = []
    current = start
    while True:
        candidate = current / "AGENTS.md"
        if candidate.is_file():
            candidates.append(candidate)
        if current.parent == current:
            break
        current = current.parent
        if len(candidates) >= limit:
            break

    out: list[dict] = []
    seen: set[str] = set()
    for candidate in reversed(candidates):
        path = str(candidate)
        if path in seen:
            continue
        out.append({"path": path, "source": "workspace"})
        seen.add(path)
        if len(out) >= limit:
            break
    return out


def _message_role(message) -> str:
    if isinstance(message, ChatMessage):
        return message.role or ""
    if isinstance(message, dict):
        return message.get("role", "") or ""
    return getattr(message, "role", "") or ""


def _message_text(message) -> str:
    if isinstance(message, ChatMessage):
        content = message.content
    elif isinstance(message, dict):
        content = message.get("content")
    else:
        content = getattr(message, "content", None)
    return _content_to_text(content)


def _message_metadata(message) -> dict:
    if isinstance(message, ChatMessage):
        metadata = message.metadata
    elif isinstance(message, dict):
        metadata = message.get("metadata")
    else:
        metadata = getattr(message, "metadata", None)
    return metadata if isinstance(metadata, dict) else {}


def _reject_compact_during_active_run(session_id: str) -> None:
    from src.agent import runs as agent_runs
    if agent_runs.is_active(session_id):
        raise HTTPException(409, "Session has an active run; try compacting after it finishes")


def verify_session_owner(request: Request, session_id: str, session_manager=None):
    """Verify caller owns session; auth off = existence only."""
    user = effective_user(request)
    if not user and not _auth_disabled():
        raise HTTPException(401, "Authentication required")
    with SessionLocal() as db:
        row = db.query(DbSession.owner).filter(DbSession.id == session_id).first()
    if row is not None:
        if user and row.owner != user:
            raise HTTPException(404, f"Session {session_id} not found")
        return
    if session_manager is not None:
        ghost = getattr(session_manager, "sessions", {}).get(session_id)
        if ghost is not None and (not user or getattr(ghost, "owner", None) == user):
            return
    raise HTTPException(404, f"Session {session_id} not found")


def get_owned_session_or_404(request: Request, session_id: str, session_manager):
    """Caller's live session object (``verify_session_owner`` rules); 404 when it cannot be loaded."""
    verify_session_owner(request, session_id, session_manager)
    try:
        session = session_manager.get_session(session_id)
    except KeyError:
        session = None
    if session is None:
        raise HTTPException(404, f"Session {session_id} not found")
    return session

logger = logging.getLogger(__name__)

def _current_user_is_admin(request: Request, user: str | None) -> bool:
    if is_delegated_credential(request):
        return False
    if not user:
        return False
    auth_mgr = getattr(request.app.state, "auth_manager", None)
    is_admin = getattr(auth_mgr, "is_admin", None)
    if not callable(is_admin):
        return False
    try:
        return bool(is_admin(user))
    except Exception:
        return False


def _refuse_bad_raw_endpoint(endpoint_id: str | None, endpoint_url: str | None) -> None:
    """400 for a raw address no model host can have; a registered endpoint was checked when it was saved."""
    if not endpoint_url or (endpoint_id or "").strip():
        return
    from src.trust.net_class import configured_endpoint_ok
    ok, reason = configured_endpoint_ok(endpoint_url, allow_unresolved=True)
    if not ok:
        raise HTTPException(400, f"Rejected address: {reason}")


def _reject_raw_endpoint_url_for_non_admin(
    request: Request,
    user: str | None,
    endpoint_id: str | None,
    endpoint_url: str | None,
) -> None:
    """Non-admins need registered endpoints for session changes."""
    if endpoint_id and endpoint_id.strip():
        return
    if not endpoint_url:
        return
    # SECURITY: raw URL = dial any host; non-admins need saved endpoint.
    if user and not _current_user_is_admin(request, user):
        raise HTTPException(403, "Choose a registered model endpoint")


def _reject_delegated_session_options(
    request: Request,
    *,
    skip_validation: bool = False,
    api_key: str | None = None,
) -> None:
    """Bearer credentials can't use admin options."""
    if is_delegated_credential(request) and (
        skip_validation or bool((api_key or "").strip())
    ):
        raise HTTPException(
            403,
            "API tokens cannot supply endpoint credentials or skip endpoint validation",
        )


def _persist_session_headers(session_id: str, headers: dict | None) -> bool:
    """Persist session headers; the column keeps no credential ."""
    delays = (0.05, 0.15, 0.35)
    last_exc: Exception | None = None
    for attempt in range(len(delays) + 1):
        with SessionLocal() as db:
            try:
                db_session = db.query(DbSession).filter(DbSession.id == session_id).first()
                if db_session:
                    db_session.headers = headers or {}
                    db_session.updated_at = utcnow_naive()
                    db.commit()
                return True
            except Exception as exc:
                db.rollback()
                last_exc = exc
                if attempt >= len(delays):
                    break
                if "database is locked" not in str(exc).lower():
                    break
                time.sleep(delays[attempt])

    logger.warning(
        "Failed to persist headers for session %s; continuing with in-memory headers: %s",
        session_id,
        last_exc,
    )
    return False


_HIDDEN_SYSTEM_SESSION_NAMES = {
    f"[Automation] {name}"
    for name in ("Chat Sessions Tidy", "Documents Tidy", "Memory Tidy", "Research Tidy",
                 "Email Mark Boundaries", "Email Tags", "Skills Audit", "Skills Tidy", "Memory: Dedupe",
                 "Housekeeping", "Email: Inbox assistant")
}


def _is_hidden_session_name(name: str | None) -> bool:
    """Omit session from the chat list?"""
    clean = (name or "").strip()
    return (
        clean in _HIDDEN_SYSTEM_SESSION_NAMES
        or clean.startswith("SFT trace batch ")
    )


# Project marks for the chat lists. User rows typed in the chat itself: project-page messages and
# blank continuation rows don't count.
_PROJECT_PAGE_META = ('%"guided_run"%', '%"lead_steer"%', '%"lead_handoff"%')


def _project_marks(db, session_ids) -> tuple:
    """(session id -> active project id, set of those chats the user wrote in). Two queries per 500 ids."""
    from sqlalchemy import func, or_, and_
    from core.database import ChatMessage as DbMsg, ChatMessageArchive, Project, ProjectChat, in_chunks
    ids = list(dict.fromkeys(session_ids))
    proj: dict = {}
    for part in in_chunks(ids):
        proj.update(db.query(ProjectChat.session_id, ProjectChat.project_id)
                    .join(Project, Project.id == ProjectChat.project_id)
                    .filter(ProjectChat.session_id.in_(part), Project.status == "active").all())
    wrote: set = set()
    members = list(proj)
    for table in (DbMsg, ChatMessageArchive):
        own = and_(*[table.meta_data.notlike(m) for m in _PROJECT_PAGE_META])
        for id_part in in_chunks(members):
            part = [m for m in id_part if m not in wrote]
            if not part:
                continue
            wrote.update(r[0] for r in db.query(table.session_id).filter(
                table.session_id.in_(part), table.role == "user", func.trim(table.content) != "",
                or_(table.meta_data == None, own)).distinct().all())  # noqa: E711
    return proj, wrote


def setup_session_routes(
    session_manager: SessionManager,
    config: dict,
    webhook_manager=None,
    upload_handler=None,
    skills_manager=None,
):
    """Session routes."""
    router = APIRouter(
        prefix="/api",
        tags=["sessions"],
        dependencies=[Depends(require_chat_api_token_scope)],
    )

    from src.chat import unread as _unread

    REQUEST_TIMEOUT = config.get("REQUEST_TIMEOUT", 20)
    SESSION_MODEL_VALIDATION_TIMEOUT = min(float(REQUEST_TIMEOUT or 20), 3.0)
    OPENAI_API_KEY = config.get("OPENAI_API_KEY")
    SESSIONS_FILE = config.get("SESSIONS_FILE")
    
    @router.get("/sessions")
    def list_sessions(request: Request):
        user = effective_user(request)
        active_incognito_id = str(request.query_params.get("active_incognito_id") or "").strip()
        _ids = request.query_params.get("ids")
        only = [i.strip() for i in _ids.split(",") if i.strip()][:200] if isinstance(_ids, str) else []
        # Lazy purge of incognito ghosts; rows under 10 min kept (live chat). Ids read, session closed, then
        # each purged on its own (session.deleted hooks, workspace folder), never inside an open write.
        if not only:
            try:
                private_cleanup.purge_old(user, active_incognito_id)
            except Exception:
                logger.debug("incognito ghost purge skipped", exc_info=True)
        user_sessions = session_manager.get_sessions_for_user(user)
        with SessionLocal() as db:
            q = (
                db.query(DbSession)
                .filter(DbSession.archived == False)
                .order_by(DbSession.is_important.desc(), DbSession.updated_at.desc())
            )
            q = owner_filter(q, DbSession, user)
            if only:
                q = q.filter(DbSession.id.in_(only))
            rows = q.all()
            _temp = private_cleanup.disposable(db, [row.id for row in rows])
            rows = [row for row in rows if not _is_hidden_session_name(row.name) and row.id not in _temp]
            from sqlalchemy import func
            doc_session_ids = set(
                r[0] for r in owner_filter(
                    db.query(Document.session_id)
                    .filter(Document.is_active == True,
                            Document.current_content != None,
                            func.trim(Document.current_content) != ""),
                    Document, user)
                .distinct().all()
            )
            img_session_ids = set(
                r[0] for r in owner_filter(
                    db.query(GalleryImage.session_id)
                    .filter(GalleryImage.session_id != None),
                    GalleryImage, user)
                .distinct().all()
            )

            from core.database import Automation
            automation_session_ids = set(
                r[0] for r in owner_filter(
                    db.query(Automation.session_id).filter(Automation.session_id != None),
                    Automation, user)
                .distinct().all()
            )

            from core.database import ModelEndpoint
            from src.models.endpoints import build_chat_url, normalize_base
            endpoint_routes = {}
            endpoint_query = owner_filter(db.query(ModelEndpoint).filter(ModelEndpoint.is_enabled == True), ModelEndpoint, user)
            for endpoint in endpoint_query.all():
                route_url = build_chat_url(normalize_base(endpoint.base_url or '')).rstrip('/')
                endpoint_routes.setdefault(route_url, []).append(endpoint)
            from core import hooks as _hooks
            try:
                _waiting = (_hooks.run("status.waiting_map", user or "", user_sessions) or [{}])[0]
            except Exception:
                _waiting = {}
            try:
                _proj, _wrote = _project_marks(db, [r.id for r in rows])
            except Exception:
                logger.debug("project marks not read", exc_info=True)
                _proj, _wrote = {}, set()
            try:
                from src.vault import page_review as _page_review
                _review = _page_review.marks(db, [r.id for r in rows])
            except Exception:
                logger.debug("page review marks not read", exc_info=True)
                _review = {}
            try:
                _unseen = _unread.unread_ids(user, [r.id for r in rows], db=db)
            except Exception:
                logger.debug("unread chats not read", exc_info=True)
                _unseen = set()
            sessions = []
            for s in rows:
                if (
                    (s.message_count or 0) <= 0
                    and s.id not in doc_session_ids
                    and s.id not in img_session_ids
                    and s.id not in user_sessions
                    and not private_chats.has(s.id)
                ):
                    continue
                last_message_at = utc_iso(s.last_message_at or s.updated_at or s.created_at)
                matches = endpoint_routes.get((s.endpoint_url or '').rstrip('/'), [])
                bound_id = getattr(s, "endpoint_id", None)
                selected_endpoint = (
                    next((ep for ep in matches if ep.id == bound_id), None)
                    if bound_id else (matches[0] if len(matches) == 1 else None)
                )
                _turn = (_hooks.run("status.turn_brief", s.id, _waiting.get(s.id, ""))
                         or [{"state": "idle", "reason": "", "label": ""}])[0]
                sessions.append({
                    "id": s.id,
                    "name": s.name,
                    "model": s.model,
                    "endpoint_url": s.endpoint_url,
                    "endpoint_id": bound_id or (selected_endpoint.id if selected_endpoint else None),
                    "endpoint_name": selected_endpoint.name if selected_endpoint else None,
                    "archived": s.archived,
                    "folder": s.folder,
                    "tags": item_tags.load(getattr(s, "tags", None)),
                    "cwd": s.cwd,
                    "total_tokens": (s.total_input_tokens or 0) + (s.total_output_tokens or 0),
                    "total_cost_usd": s.total_cost_usd or 0.0,
                    "is_important": s.is_important or False,
                    "created_at": utc_iso(s.created_at),
                    "updated_at": utc_iso(s.updated_at),
                    "last_message_at": last_message_at,
                    "has_documents": s.id in doc_session_ids,
                    "has_images": s.id in img_session_ids,
                    "automation_chat": s.id in automation_session_ids,
                    "mode": s.mode,
                    "message_count": s.message_count or 0,
                    "thinking_mode": getattr(s, "thinking_mode", "") or "",
                    "incognito": private_chats.has(s.id),
                    "running": _turn["state"] in ("preparing", "running", "waiting"),
                    "waiting": _turn["reason"] if _turn["state"] == "waiting_you" else "",
                    "status": _turn,
                    "unread": s.id in _unseen and _turn["state"] not in ("preparing", "running", "waiting"),
                })
                if s.id in _proj:
                    sessions[-1]["project_id"] = _proj[s.id]
                    sessions[-1]["user_wrote"] = s.id in _wrote
                if s.id in _review:
                    sessions[-1]["page_review"] = _review[s.id]

        return sessions
    
    @router.post("/session", response_model=SessionResponse)
    def create_session(
        request: Request,
        name: str = Form(""),
        endpoint_url: str = Form(""),
        model: str = Form(""),
        skip_validation: str = Form(None),
        api_key: str = Form(""),
        endpoint_id: str = Form(""),
        cwd: str = Form(None),
        mcp: str = Form(None),
        incognito: str = Form(None),
    ):
        """``mcp``: the user's choices for the new chat, {"server id": on}. ``incognito``: nothing of it is stored."""
        private = str(incognito).lower() == "true"
        skip_val = str(skip_validation).lower() == "true"
        user = effective_user(request)
        _reject_delegated_session_options(
            request,
            skip_validation=skip_val,
            api_key=api_key,
        )
        endpoint_api_key = ""
        endpoint_base_url = ""
        _reject_raw_endpoint_url_for_non_admin(request, user, endpoint_id, endpoint_url)
        _refuse_bad_raw_endpoint(endpoint_id, endpoint_url)
        if endpoint_id and endpoint_id.strip():
            from core.database import ModelEndpoint
            from core.deps import owner_filter
            from src.models.endpoints import build_chat_url, normalize_base
            with SessionLocal() as _db:
                q = _db.query(ModelEndpoint).filter(
                    ModelEndpoint.id == endpoint_id.strip(),
                    ModelEndpoint.is_enabled == True,
                )
                if user:
                    q = owner_filter(q, ModelEndpoint, user)
                endpoint_row = q.first()
                if not endpoint_row:
                    raise HTTPException(400, "Model endpoint no longer exists")
                endpoint_base_url = endpoint_row.base_url or ""
                endpoint_api_key = endpoint_row.api_key or ""
                endpoint_url = build_chat_url(normalize_base(endpoint_base_url))

        if not endpoint_url and not skip_val:
            raise HTTPException(400, "endpoint_url is required (choose from /api/models)")

        model_to_use = model
        request_api_key = api_key.strip() if api_key else ""
        effective_api_key = request_api_key or endpoint_api_key
        validation_headers = None
        if effective_api_key:
            from src.models.endpoints import build_headers
            validation_headers = build_headers(effective_api_key, endpoint_base_url or endpoint_url)

        if skip_val:
            pass
        elif not model_to_use:
            from src.models.llm_core import list_model_ids
            ids = list_model_ids(
                endpoint_url,
                timeout=SESSION_MODEL_VALIDATION_TIMEOUT,
                headers=validation_headers,
                owner=user,
                endpoint_id=endpoint_id.strip() if endpoint_id else None,
            )
            if not ids:
                raise HTTPException(400, "Cannot reach /v1/models")
            _NON_CHAT = ("text-embedding", "embedding", "tts-", "whisper",
                         "text-moderation", "moderation-", "dall-e", "rerank")
            chat_ids = [m for m in ids if not any(p in m.lower() for p in _NON_CHAT)]
            model_to_use = (chat_ids or ids)[0]
        else:
            from src.models.llm_core import list_model_ids
            import os as _os
            req_base = _os.path.basename(model_to_use.rstrip("/"))
            avail = list_model_ids(
                endpoint_url,
                timeout=SESSION_MODEL_VALIDATION_TIMEOUT,
                headers=validation_headers,
                owner=user,
                endpoint_id=endpoint_id.strip() if endpoint_id else None,
            )
            if not avail:
                raise HTTPException(400, "Cannot reach /v1/models")
            if model_to_use not in avail and not any(
                    _os.path.basename(a.rstrip("/")) == req_base for a in avail):
                avail = list_model_ids(
                    endpoint_url,
                    timeout=SESSION_MODEL_VALIDATION_TIMEOUT,
                    headers=validation_headers,
                    owner=user,
                    endpoint_id=endpoint_id.strip() if endpoint_id else None,
                    fresh=True,
                ) or avail
            if model_to_use not in avail:
                found = None
                for a in avail:
                    if _os.path.basename(a.rstrip("/")) == req_base:
                        found = a
                        break
                if not found:
                    raise HTTPException(400,
                                        f"Model not found at server. Available: {', '.join(avail)}")
                model_to_use = found
        
        sid = str(uuid.uuid4())
        user = effective_user(request)
        session = session_manager.create_session(
            session_id=sid,
            name=name or "",
            endpoint_url=endpoint_url or "",
            model=model_to_use,
            owner=user,
            cwd=cwd or None,
            endpoint_id=endpoint_id.strip() if endpoint_id else None,
            incognito=private,
        )
        if mcp and not is_agent_request(request) and not blocked_tools_for_owner(user):
            from src.mcp_host import chat_servers
            chat_servers.set_links(sid, loads_or(mcp, None), chat_servers.servers())
        resolved_key = request_api_key
        resolved_base = endpoint_url
        if not resolved_key and endpoint_api_key:
            resolved_key = endpoint_api_key
            resolved_base = endpoint_base_url
        if resolved_key:
            from src.models.endpoints import build_headers
            session.headers = build_headers(resolved_key, resolved_base)
            _persist_session_headers(sid, session.headers)
        if webhook_manager and not private:
            webhook_manager.fire_and_forget("session.created", {
                "session_id": sid, "name": session.name, "model": model_to_use,
            })
        if not private:
            from src.automations.event_bus import fire_event
            fire_event("session_created", user, data={"session_id": sid, "name": session.name})
        return SessionResponse(
            id=sid,
            name=session.name,
            model=model_to_use,
            archived=False,
            cwd=session.cwd,
        )    
    @router.patch("/session/{sid}")
    def rename_session(
        request: Request, sid: str,
        name: str = Form(None), folder: str = Form(None),
        model: str = Form(None), endpoint_url: str = Form(None),
        endpoint_id: str = Form(None),
        cwd: str = Form(None),
        clear_folder: bool = Form(False),
        tags: str = Form(None),
    ):
        verify_session_owner(request, sid)
        if clear_folder:
            folder = ""
        try:
            session = session_manager.get_session(sid)
        except KeyError:
            raise HTTPException(404, f"Session {sid} not found")
        result = {"id": sid}
        # Automation chats never leave their folder, others never enter; checks before change.
        if folder is not None:
            from src.constants import AUTOMATIONS_CHAT_FOLDER
            with SessionLocal() as db:
                row = db.query(DbSession.folder, DbSession.owner).filter(DbSession.id == sid).first()
            if row is not None and (folder or "") != (row.folder or ""):
                if row.folder == AUTOMATIONS_CHAT_FOLDER:
                    raise HTTPException(409, "Automation chats stay in the Automations folder")
                if folder == AUTOMATIONS_CHAT_FOLDER:
                    from src.automations.adjust import automation_for_chat
                    if not automation_for_chat(row.owner or None, sid):
                        raise HTTPException(409, "The Automations folder holds automation chats only")
        endpoint_api_key = ""
        endpoint_base_url = ""
        if model is not None and endpoint_url is not None:
            user = effective_user(request)
            _reject_raw_endpoint_url_for_non_admin(request, user, endpoint_id, endpoint_url)
            _refuse_bad_raw_endpoint(endpoint_id, endpoint_url)
            if endpoint_id:
                from core.database import ModelEndpoint
                from core.deps import owner_filter
                from src.models.endpoints import build_chat_url, normalize_base
                with SessionLocal() as _db:
                    q = _db.query(ModelEndpoint).filter(
                        ModelEndpoint.id == endpoint_id,
                        ModelEndpoint.is_enabled == True,
                    )
                    if user:
                        q = owner_filter(q, ModelEndpoint, user)
                    ep = q.first()
                    if not ep:
                        raise HTTPException(400, "Model endpoint no longer exists")
                    endpoint_base_url = ep.base_url or ""
                    endpoint_api_key = ep.api_key or ""
                    endpoint_url = build_chat_url(normalize_base(endpoint_base_url))
        if name is not None:
            if str(name).strip() and private_chats.renamed(sid):
                result["note"] = private_chats.KEPT_NOTE
            session_manager.update_session_name(sid, name)
            result["name"] = name
        if folder is not None:
            with SessionLocal() as db:
                db_session = db.query(DbSession).filter(DbSession.id == sid).first()
                if db_session:
                    db_session.folder = folder if folder else None
                    db_session.updated_at = utcnow_naive()
                    db.commit()
                    result["folder"] = folder if folder else None
        if isinstance(tags, str):
            try:
                wanted = json.loads(tags)
            except ValueError:
                wanted = tags
            with SessionLocal() as db:
                db_session = db.query(DbSession).filter(DbSession.id == sid).first()
                if db_session:
                    db_session.tags = item_tags.dump(wanted)
                    db.commit()
                    result["tags"] = item_tags.load(db_session.tags)
        if cwd is not None:
            clean_cwd = cwd.strip() or None
            with SessionLocal() as db:
                db_session = db.query(DbSession).filter(DbSession.id == sid).first()
                if db_session:
                    db_session.cwd = clean_cwd
                    db_session.updated_at = utcnow_naive()
                    db.commit()
                    session.cwd = clean_cwd
                    result["cwd"] = clean_cwd
        if model is not None and endpoint_url is not None:
            previous_url = session.endpoint_url
            session.model = model
            session.endpoint_url = endpoint_url
            session.endpoint_id = (endpoint_id or "").strip() or (
                getattr(session, "endpoint_id", None) if endpoint_url == previous_url else None
            )
            if endpoint_api_key:
                from src.models.endpoints import build_headers
                session.headers = build_headers(endpoint_api_key, endpoint_base_url)
            else:
                session.headers = {}
            with SessionLocal() as db:
                db_session = db.query(DbSession).filter(DbSession.id == sid).first()
                if db_session:
                    db_session.model = model
                    db_session.endpoint_url = endpoint_url
                    db_session.endpoint_id = session.endpoint_id
                    db_session.headers = session.headers or {}
                    db_session.thinking_mode = getattr(session, "thinking_mode", "") or ""
                    db_session.updated_at = utcnow_naive()
                    db.commit()
            result["model"] = model
            result["endpoint_url"] = endpoint_url
        return result
    
    @router.post("/session/{sid}/inject_messages")
    async def inject_messages(request: Request, sid: str):
        """Bulk-inject messages into history (group chat sync)."""
        verify_session_owner(request, sid)
        from src.projects import store as _projects
        try:
            await asyncio.to_thread(_projects.require_open_chat, sid, effective_user(request) or "")
        except _projects.ProjectError as exc:
            raise HTTPException(exc.status, str(exc))
        try:
            sess = session_manager.get_session(sid)
        except KeyError:
            raise HTTPException(404, f"Session {sid} not found")
        body = await json_object(request)
        messages = body.get("messages", [])
        from core.models import ChatMessage
        owner = effective_user(request)
        try:
            for message in messages:
                missing_id = reserve_message_upload_references(
                    upload_handler,
                    owner,
                    message.get("content"),
                    message.get("metadata"),
                )
                if missing_id:
                    raise HTTPException(
                        409,
                        f"Referenced upload is no longer available: {missing_id}",
                    )
        except (AttributeError, TypeError, ValueError) as exc:
            raise HTTPException(400, "Invalid message attachment metadata") from exc
        for m in messages:
            sess.add_message(ChatMessage(
                m["role"],
                m["content"],
                metadata=sanitize_client_message_metadata(m.get("metadata")),
            ))
        session_manager.save_sessions()
        return {"ok": True, "count": len(messages)}

    @router.delete("/session/{sid}")
    def delete_session(request: Request, sid: str):
        """Purge chat for good (Delete forever; UI deletes go to Trash). Apps call this by themselves for a Nobody
        chat they leave: one worth keeping stays, the user deletes it from the list."""
        verify_session_owner(request, sid, session_manager)
        if private_chats.has(sid):
            with SessionLocal() as db:
                if sid not in private_cleanup.disposable(db, [sid]):
                    return {"status": "kept"}
        try:
            # Favorites can't be deleted
            with SessionLocal() as db:
                db_sess = db.query(DbSession).filter(DbSession.id == sid).first()
                if db_sess and db_sess.is_important:
                    raise HTTPException(
                        status_code=403,
                        detail={"error": "SESSION_FAVORITE", "message": "Unfavorite the chat before deleting it"}
                    )
                _chat_owner = db_sess.owner if db_sess is not None else effective_user(request)

            if session_manager.delete_session(sid):
                from src.chat.request import remove_session_sft_trace_rows
                remove_session_sft_trace_rows(effective_user(request), sid)
                from src.lookout import core as lookout
                lookout.purge(sid)
                from src.chat import steer as chat_steer
                chat_steer.purge(sid)
                try:
                    from src.sandbox import python_packages
                    python_packages.forget_scope("chat", sid)
                except Exception as exc:
                    logger.warning("python packages: forgetting chat %s failed: %s", sid, exc)
                from src.workspace import files as workspace_files
                workspace_files.purge_chat_folder(_chat_owner, sid)
                return {"status": "deleted"}
            else:
                raise HTTPException(404, "Session not found")
        except HTTPException:
            raise
        except Exception as e:
            logger.error(f"Error deleting session {sid}: {e}")
            raise HTTPException(
                status_code=500,
                detail={
                    "error": "SESSION_DELETE_ERROR",
                    "message": "Failed to delete session"
                }
            )
    
    @router.delete("/sessions/all")
    def delete_all_sessions(request: Request):
        """Admin only: delete ALL sessions and messages."""
        from core.middleware import require_admin
        require_admin(request)

        from src.data import trash
        with SessionLocal() as db:
            chats = db.query(DbSession.id, DbSession.owner).all()
        kept = []
        for sid, owner in chats:
            try:
                trash.purge_chat(owner or None, sid)
            except Exception as e:
                logger.warning(f"Session {sid} not deleted: {e}")
                kept.append(sid)
        count = len(chats) - len(kept)
        logger.info(f"Admin deleted {count} of {len(chats)} sessions")
        if kept:
            raise HTTPException(503, f"{len(kept)} of {len(chats)} chats could not be deleted (database busy). Try again.")
        from src.agent.prompt.manifest import purge_all as _purge_prompt_texts
        _purge_prompt_texts()
        return {"status": "deleted", "count": count}

    @router.post("/session/{sid}/archive")
    def archive_session(request: Request, sid: str):
        """Archive session: keep data, drop from active, park its work (src/data/lifecycle.py)."""
        verify_session_owner(request, sid)
        from src.data import lifecycle
        try:
            out = lifecycle.archive_chat(effective_user(request) or None, sid, by="user")
        except Exception as e:
            logger.error(f"Error archiving session {sid}: {e}")
            raise HTTPException(500, "Failed to archive session")
        if out["status"] == "not_found":
            raise HTTPException(404, f"Session {sid} not found")
        if out["status"] == "trashed":
            raise HTTPException(409, "This chat is in the Trash. Restore it from the Trash first.")
        return {"status": "archived"}

    @router.post("/session/{sid}/unarchive")
    def unarchive_session(request: Request, sid: str):
        """Restore archived session to active list; its held work resumes."""
        verify_session_owner(request, sid)
        from src.data import lifecycle
        try:
            out = lifecycle.unarchive_chat(effective_user(request) or None, sid, by="user")
        except Exception as e:
            logger.error(f"Error unarchiving session {sid}: {e}")
            raise HTTPException(500, "Failed to unarchive session")
        if out["status"] == "not_found":
            raise HTTPException(404, f"Session {sid} not found")
        return {"status": "unarchived"}

    @router.get("/sessions/archived")
    def list_archived_sessions(request: Request, search: str = "", offset: int = 0, limit: int = 20, sort: str = "recent", model: str = ""):
        """Archived sessions for archive browser."""
        user = effective_user(request)
        with SessionLocal() as db:
            q = db.query(DbSession).filter(DbSession.archived == True, DbSession.trashed_at.is_(None))
            if not user:
                raise HTTPException(403, "Authentication required")
            q = q.filter(DbSession.owner == user)
            from src.data.lifecycle_reads import parked_project_chats
            parked = parked_project_chats(db)
            if parked:
                q = q.filter(DbSession.id.notin_(parked))
            if search:
                tag_like = item_tags.like_pattern(search)
                cond = contains(DbSession.name, search)
                if tag_like:
                    cond = cond | DbSession.tags.ilike(tag_like, escape='\\')
                q = q.filter(cond)
            if model:
                q = q.filter(contains(DbSession.model, model))
            total = q.count()
            sort_map = {
                "recent": DbSession.updated_at.desc(),
                "oldest": DbSession.updated_at.asc(),
                "most-messages": DbSession.message_count.desc().nulls_last(),
                "alpha": DbSession.name.asc(),
            }
            order = sort_map.get(sort, DbSession.updated_at.desc())
            rows = q.order_by(order).offset(offset).limit(limit).all()
            sessions = []
            for s in rows:
                sessions.append({
                    "id": s.id,
                    "name": s.name,
                    "model": s.model,
                    "message_count": s.message_count or 0,
                    "created_at": utc_iso(s.created_at),
                    "updated_at": utc_iso(s.updated_at),
                    "is_important": s.is_important,
                    "tags": item_tags.load(getattr(s, "tags", None)),
                })
            return {"sessions": sessions, "total": total}

    @router.get("/session/{sid}/export")
    def export_session(request: Request, sid: str, fmt: str = "md", filename: str = ""):
        """Export history as download: md, txt, json, html."""
        from core.timefmt import file_stamp, label_dt, now_iso, user_now
        session = get_owned_session_or_404(request, sid, session_manager)

        safe_name = re.sub(r'[^\w\-_]', '_', session.name)
        timestamp = file_stamp()
        filename = _sanitize_export_filename(filename)

        if fmt == "json":
            import json as _json
            data = {
                "name": session.name,
                "model": session.model,
                "exported": now_iso(),
                "messages": [{"role": m.role, "content": m.content} for m in session.history],
            }
            out_name = filename or f"conversation_{safe_name}_{timestamp}.json"
            return Response(
                content=_json.dumps(data, indent=2, ensure_ascii=False),
                media_type="application/json",
                headers={"Content-Disposition": f"attachment; filename={out_name}"},
            )

        if fmt == "txt":
            lines = []
            for m in session.history:
                lines.append(f"[{m.role.upper()}]")
                lines.append(_content_to_text(m.content))
                lines.append("")
            out_name = filename or f"conversation_{safe_name}_{timestamp}.txt"
            return Response(
                content="\n".join(lines),
                media_type="text/plain",
                headers={"Content-Disposition": f"attachment; filename={out_name}"},
            )

        if fmt == "html":
            safe_title = html.escape(session.name or "")
            html_parts = [
                "<!DOCTYPE html><html><head>",
                f"<meta charset='utf-8'><title>{safe_title}</title>",
                "<style>body{font-family:monospace;max-width:800px;margin:2rem auto;padding:0 1rem;background:#111;color:#ddd}",
                ".msg{margin:1rem 0;padding:0.8rem;border-radius:6px;border:1px solid #333}",
                ".user{background:#1a1a2e}.ai{background:#1a2e1a}",
                ".role{font-weight:bold;margin-bottom:0.4rem;opacity:0.7;text-transform:uppercase;font-size:0.85em}",
                "pre{background:#000;padding:0.5rem;border-radius:4px;overflow-x:auto}</style></head><body>",
                f"<h1>{safe_title}</h1>",
            ]
            for m in session.history:
                cls = "user" if m.role == "user" else "ai"
                content = _content_to_text(m.content).replace("&", "&amp;").replace("<", "&lt;").replace(">", "&gt;")
                content = content.replace("\n", "<br>")
                html_parts.append(f'<div class="msg {cls}"><div class="role">{m.role}</div>{content}</div>')
            html_parts.append("</body></html>")
            out_name = filename or f"conversation_{safe_name}_{timestamp}.html"
            return Response(
                content="\n".join(html_parts),
                media_type="text/html",
                headers={"Content-Disposition": f"attachment; filename={out_name}"},
            )

        markdown_lines = []
        markdown_lines.append(f"# Conversation: {session.name}")
        from src.settings.user_time import owner_zone_scope
        with owner_zone_scope(getattr(session, "owner", None)):
            exported_on = label_dt(user_now())
        markdown_lines.append(f"*Exported on: {exported_on}*")
        markdown_lines.append(f"*Model: {session.model}*")
        markdown_lines.append("\n---\n")
        for message in session.history:
            role = message.role.upper()
            content = _content_to_text(message.content)
            markdown_lines.append(f"### {role}")
            markdown_lines.append(f"{content}\n")
            markdown_lines.append("---\n")
        if len(markdown_lines) > 3:
            markdown_lines.pop()
        out_name = filename or f"conversation_{safe_name}_{timestamp}.md"
        return Response(
            content="\n".join(markdown_lines),
            media_type="text/markdown",
            headers={"Content-Disposition": f"attachment; filename={out_name}"},
        )
    
    @router.post("/sessions/save")
    def sessions_save_now(request: Request):
        user = effective_user(request)
        if not user:
            raise HTTPException(401, "Not authenticated")
        session_manager.save_sessions()
        return {"ok": True, "path": SESSIONS_FILE}
    
    @router.post("/session/openai")
    def create_session_openai(
        request: Request,
        name: str = Form("New Chat (OpenAI)"),
        model: str = Form("gpt-4o"),
    ):
        if is_delegated_credential(request):
            raise HTTPException(403, "This session type requires an interactive session")
        if not OPENAI_API_KEY:
            raise HTTPException(400, "Server missing OPENAI_API_KEY")
        sid = str(uuid.uuid4())
        user = effective_user(request)
        session = session_manager.create_session(
            session_id=sid,
            name="",
            endpoint_url="https://api.openai.com/v1/chat/completions",
            model=model,
            owner=user,
        )
        session.headers = {"Authorization": f"Bearer {OPENAI_API_KEY}"}
        session_manager.save_sessions()
        from src.automations.event_bus import fire_event
        fire_event("session_created", user)
        return {"id": sid, "name": "", "model": model}
    
    @router.post("/session/{session_id}/important")
    @off_loop
    async def mark_session_important(request: Request, session_id: str, important: bool = Form(True)):
        """Mark important: no auto cleanup."""
        verify_session_owner(request, session_id)
        try:
            session_manager.get_session(session_id)

            with SessionLocal() as db:
                try:
                    db_session = db.query(DbSession).filter(DbSession.id == session_id).first()
                    if db_session:
                        db_session.is_important = important
                        db_session.updated_at = utcnow_naive()
                        db.commit()

                        if session_id in session_manager.sessions:
                            session_manager.sessions[session_id].is_important = important

                        return {"status": "success", "is_important": important}
                    else:
                        raise HTTPException(404, f"Session {session_id} not found")

                except HTTPException:
                    raise
                except Exception as e:
                    db.rollback()
                    logger.error(f"Error updating session {session_id} importance: {e}")
                    raise HTTPException(500, "Failed to update session importance")

        except KeyError:
            raise HTTPException(404, f"Session {session_id} not found")

    @router.post("/session/{session_id}/compact")
    async def compact_session(request: Request, session_id: str):
        """Summarize older messages into one compacted entry."""
        session = get_owned_session_or_404(request, session_id, session_manager)
        _reject_compact_during_active_run(session_id)

        if len(session.history or []) < 6:
            raise HTTPException(400, "Not enough messages to compact")
        from src.chat import summaries as chat_summaries
        owner = getattr(session, "owner", None) or effective_user(request)
        try:
            done = await chat_summaries.compact_now(session, owner)
        except HTTPException:
            raise
        except ValueError as e:
            raise HTTPException(400, str(e))
        except Exception as e:
            from src.agent.context.compactor import SummaryFailed
            if isinstance(e, SummaryFailed):
                raise HTTPException(502, f"Compaction failed: {e}")
            logger.error("Manual compaction failed: %s", e)
            raise HTTPException(500, f"Compaction failed ({type(e).__name__})")
        new_history = list(session.history)
        from src.models.context import estimate_tokens
        context_tokens_estimate = sum(estimate_tokens(_message_text(m) or "") + 8 for m in new_history)
        return {
            "ok": True,
            "status": "ok",
            "summarized": done["summarized"],
            "kept": done["kept"],
            "summary_id": done["summary_id"],
            "message_count": len(new_history),
            "context_tokens_estimate": context_tokens_estimate,
        }


    @router.get("/session/{session_id}/context_info")
    @off_loop
    async def get_context_info(
        request: Request,
        session_id: str,
        cwd: str | None = Query(default=None),
    ):
        """Context length for session's model."""
        verify_session_owner(request, session_id)
        owner = effective_user(request)
        session = session_manager.get_session(session_id)
        if not session:
            raise HTTPException(404, "Session not found")
        skills = _context_info_skill_inventory(skills_manager, owner=owner)
        tools = _context_info_tool_inventory()
        from src.trust.security import owner_is_admin_or_single_user

        _host_paths_visible = owner_is_admin_or_single_user(owner)
        agents_md = _context_info_agents_md_inventory(cwd) if _host_paths_visible else []
        from src.workspace.paths import backend_workspace_path, workspace_mount_pairs

        _raw_cwd = str(cwd or getattr(session, "cwd", "") or "").strip()
        _backend_cwd = backend_workspace_path(_raw_cwd)[:400] if _raw_cwd else ""
        # non-admins lose computer tools
        try:
            from src.trust.security import blocked_tools_for_owner, delegated_credential_blocked_tools

            _blocked = blocked_tools_for_owner(owner)
            if is_delegated_credential(request):
                _blocked.update(delegated_credential_blocked_tools())
        except Exception:
            _blocked = set()
        _computer = {"bash", "python", "read_file", "write_file", "host_shell"}
        _policy = {
            "computer_tools": "restricted" if _computer & _blocked else "full",
            "reason": "API-token caller" if is_delegated_credential(request) else
                      "non-admin owner" if _blocked else "single-user or admin",
        }
        _workspace = {
            "backend_path": _backend_cwd,
            "exists_in_backend": _host_paths_visible and bool(_backend_cwd) and Path(_backend_cwd).is_dir(),
            "mount_configured": bool(workspace_mount_pairs()),
            "via_mount": bool(_raw_cwd) and backend_workspace_path(_raw_cwd) != _raw_cwd,
        }
        if not session.endpoint_url or not session.model:
            return {
                "context_length": None,
                "skills": skills,
                "tools": tools,
                "agents_md": agents_md,
                "workspace": _workspace,
                "tool_policy": _policy,
            }
        try:
            from src.models.context import get_context_length
            ctx = get_context_length(session.endpoint_url, session.model)
            return {
                "context_length": ctx,
                "model": session.model,
                "skills": skills,
                "tools": tools,
                "agents_md": agents_md,
                "workspace": _workspace,
                "tool_policy": _policy,
            }
        except Exception:
            return {
                "context_length": None,
                "skills": skills,
                "tools": tools,
                "agents_md": agents_md,
                "workspace": _workspace,
                "tool_policy": _policy,
            }

    return router
