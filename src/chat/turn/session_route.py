"""Session route state per request: workspace, orphaned endpoint, image sessions, model recovery, route reconcile, user time, thinking mode."""
import json
import os
from core.database import Session as DBSession, ModelEndpoint, SessionLocal
from core.deps import effective_user, get_current_user
from core.log_safety import redact_url
from datetime import datetime
from fastapi import Request
from src.models.endpoints import build_chat_url, session_uses_endpoint
from src.models.image_model_ids import looks_like_image_generation_model
from src.models.routes.models import _visible_models
from typing import Any, Dict, List, Optional
from src.chat.turn.helpers import logger


def _resolve_request_workspace(request, raw_value) -> tuple:
    """Posted workspace for request: (workspace, rejected).

    Privilege checked before any fs touch; non-admin value dropped silently
    so non-admins can't probe host paths.
    """
    requested = (raw_value or "").strip()
    if not requested:
        return "", ""
    from src.trust.security import owner_is_admin_or_single_user
    try:
        request_owner = effective_user(request)
    except AttributeError:
        request_owner = get_current_user(request)
    if not owner_is_admin_or_single_user(request_owner):
        return "", ""
    from src.workspace.paths import backend_workspace_path
    from src.tools.execution import vet_workspace
    backend_requested = backend_workspace_path(requested) or requested
    workspace = vet_workspace(backend_requested) or ""
    return workspace, (requested if not workspace else "")


def _resolve_persisted_session_workspace(request, sess, *, current_workspace: str = "", current_rejected: str = "") -> tuple[str, str]:
    """Session's saved cwd only when request set none."""
    if current_workspace or current_rejected:
        return current_workspace, current_rejected
    persisted = str(getattr(sess, "cwd", "") or "").strip()
    if not persisted:
        return "", ""
    return _resolve_request_workspace(request, persisted)


def _clear_orphaned_session_endpoint(sess, owner: str | None = None) -> bool:
    """Clear session model if its endpoint was deleted."""
    if not getattr(sess, "endpoint_url", ""):
        return False
    with SessionLocal() as db:
        try:
            q = db.query(ModelEndpoint).filter(ModelEndpoint.is_enabled == True)
            if owner:
                from core.deps import owner_filter
                q = owner_filter(q, ModelEndpoint, owner)
            endpoints = q.all()
            bound_id = getattr(sess, "endpoint_id", None)
            for ep in endpoints:
                if bound_id and ep.id != bound_id:
                    continue
                if session_uses_endpoint(sess.endpoint_url or "", ep.base_url or ""):
                    return False
            if bound_id:
                sess.headers = {}
                stored = db.query(DBSession).filter(DBSession.id == sess.id, DBSession.owner == owner).first()
                if stored is not None:
                    stored.headers = {}
                    db.commit()
                return True
            db_session = db.query(DBSession).filter(DBSession.id == sess.id).first()
            if db_session:
                db_session.endpoint_url = ""
                db_session.model = ""
                db_session.updated_at = datetime.utcnow()
                db.commit()
            sess.endpoint_url = ""
            sess.model = ""
            sess.headers = {}
            return True
        except Exception as e:
            logger.warning("Failed to clear orphaned session endpoint", exc_info=e)
            db.rollback()
            return False


def _endpoint_cache_contains_model(endpoint, model: str) -> bool:
    """Endpoint model cache includes ``model``. Empty cache = unknown, not negative."""
    raw = getattr(endpoint, "cached_models", None)
    if not raw:
        return True
    try:
        models = json.loads(raw) if isinstance(raw, str) else raw
    except Exception as e:
        logger.warning("Failed to parse cached models list, treating as containing model", exc_info=e)
        return True
    if not isinstance(models, list) or not models:
        return True
    wanted = (model or "").strip()
    return wanted in {str(item).strip() for item in models}


def _is_image_generation_session(sess, owner: str | None = None) -> bool:
    """Session should bypass text chat and generate images?"""
    model = (getattr(sess, "model", "") or "").strip()
    if looks_like_image_generation_model(model):
        return True

    endpoint_url = (getattr(sess, "endpoint_url", "") or "").strip()
    if not endpoint_url:
        return False

    with SessionLocal() as db:
        try:
            q = db.query(ModelEndpoint).filter(ModelEndpoint.is_enabled == True)
            if owner:
                from core.deps import owner_filter
                q = owner_filter(q, ModelEndpoint, owner)
            endpoints = q.all()
            for endpoint in endpoints:
                if (getattr(endpoint, "model_type", None) or "llm") != "image":
                    continue
                if not session_uses_endpoint(endpoint_url, getattr(endpoint, "base_url", "") or ""):
                    continue
                if _endpoint_cache_contains_model(endpoint, model):
                    return True
        except Exception:
            return False
    return False


def _first_image_attachment(chat_handler, att_ids: List[str], owner: str | None = None) -> Optional[Dict[str, Any]]:
    """First attached image owner can read."""
    upload_handler = getattr(chat_handler, "upload_handler", None)
    if not upload_handler:
        return None
    for att_id in att_ids or []:
        try:
            info = upload_handler.resolve_upload(att_id, owner=owner)
        except Exception as e:
            logger.warning("Failed to resolve image edit upload %s", att_id, exc_info=e)
            continue
        if not info:
            continue
        name = info.get("name") or info.get("original_name") or info.get("id") or ""
        mime = info.get("mime", "")
        try:
            if upload_handler.is_image_file(name, mime):
                return info
        except Exception:
            continue
    return None


def _ts_or_zero(value) -> float:
    try:
        return float(value.timestamp()) if value else 0.0
    except Exception:
        return 0.0


def _recover_empty_session_model(sess, session_id: str, owner: str | None = None) -> bool:
    """Re-populate sess.model from matching endpoint's cached models."""
    current_model = (getattr(sess, "model", "") or "").strip()
    if current_model:
        return False
    db = SessionLocal()
    try:
        ep = None
        if getattr(sess, "endpoint_url", ""):
            q = db.query(ModelEndpoint).filter(ModelEndpoint.is_enabled == True)
            if owner:
                from core.deps import owner_filter
                q = owner_filter(q, ModelEndpoint, owner)
            endpoints = q.all()
            bound_id = getattr(sess, "endpoint_id", None) or None
            if bound_id:
                for cand in endpoints:
                    if cand.id == bound_id and session_uses_endpoint(sess.endpoint_url or "", cand.base_url or ""):
                        ep = cand
                        break
            if ep is None and not bound_id:
                for cand in sorted(endpoints, key=lambda row: (_ts_or_zero(getattr(row, "created_at", None)), str(row.id))):
                    if session_uses_endpoint(sess.endpoint_url or "", cand.base_url or ""):
                        ep = cand
                        break
        if not ep:
            return False
        try:
            cached = json.loads(ep.cached_models) if isinstance(ep.cached_models, str) else (ep.cached_models or [])
        except Exception as e:
            logger.warning("Failed to parse cached_models for endpoint %r", getattr(ep, "id", "?"), exc_info=e)
            cached = []
        if not cached:
            visible = []
        else:
            try:
                visible = _visible_models(cached, getattr(ep, "hidden_models", None))
            except Exception:
                visible = cached
        if not visible:
            return False
        model = visible[0]
        if not isinstance(model, str) or not model.strip():
            return False
        model = model.strip()
        db_session_q = db.query(DBSession).filter(DBSession.id == session_id)
        if owner:
            db_session_q = db_session_q.filter(DBSession.owner == owner)
        db_session = db_session_q.first()
        if db_session:
            db_session.model = model
            db_session.updated_at = datetime.utcnow()
            db.commit()
        sess.model = model
        logger.info(
            "Recovered session model for %s — picked %r from endpoint %s",
            session_id, model, ep.id,
        )
        return True
    except Exception as e:
        db.rollback()
        logger.warning("Failed to recover empty session model for %s: %s", session_id, e)
    return False


def _reconcile_selected_route_from_request(
    request: Request,
    sess,
    session_id: str,
    form_data,
    owner: str | None = None,
) -> bool:
    """Apply browser-selected model route before streaming.

    Trusts only registered endpoint ids or session's existing endpoint URL.
    """
    selected_model = str(form_data.get("selected_model") or "").strip()
    selected_endpoint_id = str(form_data.get("selected_endpoint_id") or "").strip()
    selected_endpoint_url = str(form_data.get("selected_endpoint_url") or "").strip()
    if not selected_model:
        return False

    endpoint_url = ""
    headers = None
    resolved_endpoint_id = None
    if selected_endpoint_id or selected_endpoint_url:
        try:
            from core.deps import owner_filter
            from src.models.endpoints import build_headers, normalize_base
            with SessionLocal() as db:
                q = db.query(ModelEndpoint).filter(ModelEndpoint.is_enabled == True)
                if selected_endpoint_id:
                    q = q.filter(ModelEndpoint.id == selected_endpoint_id)
                if owner:
                    q = owner_filter(q, ModelEndpoint, owner)
                if selected_endpoint_url and not selected_endpoint_id:
                    candidates = [row for row in q.all() if session_uses_endpoint(selected_endpoint_url, row.base_url or "")]
                    bound_id = getattr(sess, "endpoint_id", None)
                    if bound_id:
                        candidates = [row for row in candidates if row.id == bound_id]
                    if len(candidates) != 1:
                        return False
                else:
                    candidates = [q.first()]
                ep = None
                for cand in candidates:
                    if not cand:
                        continue
                    if selected_endpoint_id or session_uses_endpoint(selected_endpoint_url, cand.base_url or ""):
                        ep = cand
                        break
                if not ep:
                    return False
                endpoint_url = build_chat_url(normalize_base(ep.base_url or ""))
                headers = build_headers(ep.api_key or "", ep.base_url or "") if ep.api_key else {}
                resolved_endpoint_id = ep.id
        except Exception as e:
            logger.warning("Failed to resolve selected endpoint %s/%s for %s: %s", selected_endpoint_id, selected_endpoint_url, session_id, e)
            return False

    if not endpoint_url:
        return False

    route_changed = not (
        selected_model == (getattr(sess, "model", "") or "")
        and endpoint_url == (getattr(sess, "endpoint_url", "") or "")
    )
    headers_changed = dict(getattr(sess, "headers", None) or {}) != dict(headers or {})
    binding_changed = bool(
        resolved_endpoint_id
        and resolved_endpoint_id != (getattr(sess, "endpoint_id", None) or None)
    )
    if not route_changed and not headers_changed and not binding_changed:
        return False

    sess.model = selected_model
    sess.endpoint_url = endpoint_url
    sess.headers = headers or {}
    if resolved_endpoint_id:
        sess.endpoint_id = resolved_endpoint_id
    elif route_changed:
        sess.endpoint_id = None
    with SessionLocal() as db:
        db_session = db.query(DBSession).filter(DBSession.id == session_id).first()
        if db_session:
            db_session.model = selected_model
            db_session.endpoint_url = endpoint_url
            db_session.endpoint_id = getattr(sess, "endpoint_id", None) or None
            db_session.headers = sess.headers or {}
            db_session.updated_at = datetime.utcnow()
            db.commit()
    logger.info(
        "Reconciled selected route for %s: model=%r endpoint=%s route_changed=%s headers_changed=%s",
        session_id,
        selected_model,
        redact_url(endpoint_url),
        route_changed,
        headers_changed,
    )
    return True


def _set_user_time_from_request(request: Request) -> None:
    """Browser timezone headers -> per-request context; never persisted."""
    try:
        tz_offset = request.headers.get("x-tz-offset")
        tz_name = request.headers.get("x-tz-name")
        from src.settings.user_time import (
            clear_user_time_context, set_user_timezone, set_user_tz_name, set_user_tz_offset,
        )

        clear_user_time_context()
        force_sft_utc = os.getenv("OUTIS_SFT_FORCE_UTC_TIMEZONE", "0").strip().lower() in {"1", "true", "yes", "on"}
        if force_sft_utc and str(effective_user(request) or "").startswith("sft_"):
            set_user_timezone("UTC", 0)
            return
        if tz_offset is not None:
            set_user_tz_offset(tz_offset)
        if tz_name:
            set_user_tz_name(tz_name)
    except Exception:
        pass


def _resolve_prompt_thinking_mode(explicit_mode, preset_id, preset_manager):
    """Explicit request override, else active preset."""
    mode = str(explicit_mode or "").strip().lower()
    if mode in {"on", "off"}:
        return mode
    preset = getattr(preset_manager, "presets", {}).get(preset_id) if preset_id else None
    from src.agent.personas import registry as _personas
    if _personas.is_persona_id(preset_id):
        preset = _personas.resolve(preset_id, preset_manager)
    if isinstance(preset, dict) and preset.get("enabled") is not False:
        mode = str(preset.get("thinking_mode") or "").strip().lower()
        if mode in {"on", "off"}:
            return mode
    return None
