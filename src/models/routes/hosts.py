"""Settings > Hosts routes (src/models/hosts.py).

Admin only; ``/status`` any signed-in user. Tokens write-only.
"""

from __future__ import annotations

import logging
from typing import Any, Dict, List, Optional
from urllib.parse import urlparse, urlunparse

from fastapi import APIRouter, HTTPException, Request
from fastapi.responses import JSONResponse

from core.database import ModelEndpoint, SessionLocal
from core.middleware import require_admin
from src.models import autofit, hosts as mh, swap_defer
from src.models import presets as model_presets
from core.request_body import json_object

logger = logging.getLogger(__name__)

PAGE_WAIT_SECONDS = 4.0
STATUS_WAIT_SECONDS = 3.0


def _display_url(url: str) -> str:
    try:
        parsed = urlparse(url or "")
        if parsed.username or parsed.password:
            host = parsed.hostname or ""
            if parsed.port:
                host = f"{host}:{parsed.port}"
            return urlunparse(parsed._replace(netloc=host))
    except ValueError:
        return ""
    return url or ""


def _rows(*, enabled_only: bool = False, owner: Optional[str] = None) -> List[Any]:
    with SessionLocal() as db:
        q = db.query(ModelEndpoint)
        if enabled_only:
            q = q.filter(ModelEndpoint.is_enabled == True)  # noqa: E712
        if owner:
            from core.deps import owner_filter
            q = owner_filter(q, ModelEndpoint, owner)
        rows = [r for r in q.order_by(ModelEndpoint.created_at).all() if mh.is_host_endpoint(r)]
        for r in rows:
            db.expunge(r)
        return rows


def _row(ep_id: str) -> Any:
    with SessionLocal() as db:
        ep = db.query(ModelEndpoint).filter(ModelEndpoint.id == ep_id).first()
        if not ep:
            raise HTTPException(404, "Host not found")
        db.expunge(ep)
        return ep


def _endpoint_index(rows: List[Any]) -> Dict[str, Dict[str, Any]]:
    """{id: {name, enabled, key}} for every endpoint (roles may use cloud)."""
    with SessionLocal() as db:
        out = {}
        for r in db.query(ModelEndpoint).all():
            out[r.id] = {"name": r.name or r.id, "enabled": bool(r.is_enabled),
                         "key": mh.host_key(r.base_url or ""), "host": mh.is_host_endpoint(r),
                         "has_models": bool((getattr(r, "cached_models", None) or "").strip("[] \n"))}
        return out


def _roles(endpoints: Dict[str, Dict[str, Any]]) -> Dict[str, Any]:
    from src.settings.store import load_settings
    settings = load_settings()

    from src.models.role_resolve import loaded_target
    return {role: mh.role_chain(role, settings, endpoints, mh.cached_state, loaded_target) for role in mh.ROLES}


def _primary() -> Dict[str, Any]:
    """Primary host (unset roles follow its loaded model)."""
    from src.models.role_resolve import primary_view
    try:
        return primary_view()
    except Exception as exc:
        logger.debug("primary host view failed: %s", type(exc).__name__)
        return {"id": "", "name": "", "picked": False, "loaded": None, "choices": []}


def _view(ep: Any, status: Optional[Dict[str, Any]], roles: Dict[str, Any]) -> Dict[str, Any]:
    serves = [r for r, chain in roles.items()
              if (chain.get("configured") or {}).get("endpoint_id") == ep.id]
    token = mh.key_source(ep)
    return {
        "id": ep.id,
        "name": ep.name or ep.id,
        "base_url": _display_url(ep.base_url or ""),
        "enabled": bool(ep.is_enabled),
        "endpoint_kind": getattr(ep, "endpoint_kind", None) or "auto",
        "token": {**token, "has_key": token["source"] != "none"},
        "options": mh.host_options(ep.id),
        "status": mh.public_status(status),
        "idle_unload": mh.idle_unload_support(ep, status),
        "roles": serves,
        "autofit": autofit.public(ep.id),
        # Background work waiting for its model (never swaps; src/models/swap_defer.py)
        "deferred": swap_defer.waiting_for_host(ep.base_url or ""),
    }


def _usage_spec() -> Dict[str, Any]:
    """How Outis uses a host (the Models window): output cap Auto table and limits."""
    from src import constants as C
    from src.models.output_cap import auto_table
    return {
        "output_cap_auto": auto_table(),
        "output_cap_min": C.LOCAL_MAX_TOKENS_FLOOR, "output_cap_max": C.MODEL_OUTPUT_CAP_MAX,
        "cache_wait_max_seconds": {"min": C.KV_ADMISSION_MAX_WAIT_MIN, "max": C.KV_ADMISSION_MAX_WAIT_MAX,
                                   "default": C.KV_ADMISSION_MAX_WAIT_DEFAULT},
        "sampling": [{"field": f, "label": C.MODEL_SAMPLING_TEXT[f][0], "help": C.MODEL_SAMPLING_TEXT[f][1],
                      "min": low, "max": high, "whole": whole}
                     for f, (low, high, whole) in C.MODEL_SAMPLING_RANGES.items()],
        "kv_pool_max": C.MODEL_HOST_KV_POOL_MAX,
        "model_slots_max": C.MODEL_SLOTS_MAX,
        "model_states": dict(C.MODEL_HOST_STATE_LABELS), "file_missing_hint": C.MODEL_HOST_FILE_MISSING_HINT,
        "state_poll_ms": {"busy": C.MODEL_HOST_STATE_POLL_BUSY_MS, "idle": C.MODEL_HOST_STATE_POLL_IDLE_MS},
        "restart_hint_seconds": C.MODEL_HOST_RESTART_HINT_SECONDS,
        "load_wait_seconds": C.NINFER_MODEL_LOAD_WAIT_SECONDS,
    }


def _body_str(body: Dict[str, Any], key: str) -> str:
    value = body.get(key)
    return str(value).strip() if value is not None else ""


def setup_model_host_routes() -> APIRouter:
    router = APIRouter(prefix="/api/model-hosts", tags=["model-hosts"])

    @router.get("")
    async def list_hosts(request: Request, refresh: bool = False):
        require_admin(request)
        rows = _rows()
        enabled = [r for r in rows if r.is_enabled]
        states = await mh.statuses(enabled, force=refresh, wait=PAGE_WAIT_SECONDS)
        endpoints = _endpoint_index(rows)
        roles = _roles(endpoints)
        return {
            "hosts": [_view(r, states.get(r.id), roles) for r in rows],
            "roles": roles,
            "runtimes": {k: v for k, v in mh.RUNTIME_LABELS.items()},
            "role_labels": mh.ROLE_LABELS,
            "endpoints": [{"id": k, "name": v["name"], "enabled": v["enabled"], "host": v["host"]}
                          for k, v in endpoints.items()],
            "usage": _usage_spec(),
        }

    @router.get("/status")
    async def host_status_summary(request: Request, wait: bool = False):
        """Host problems where a model is picked or run depends on one. Returns {"hosts": {...}}."""
        from core.deps import get_current_user
        user = get_current_user(request)
        rows = _rows(enabled_only=True, owner=user)
        states = await mh.statuses(rows, wait=STATUS_WAIT_SECONDS if wait else 0.0)
        out = {}
        for r in rows:
            st = states.get(r.id)
            if not st:
                out[r.id] = {"name": r.name, "state": "unknown", "problem": None}
                continue
            out[r.id] = {
                "name": r.name, "state": st.get("state"), "full": bool(st.get("full")),
                "problem": st.get("problem"), "latency_ms": st.get("latency_ms"),
                "loaded": st.get("loaded") or [], "slots": st.get("slots") or {},
                "stale": bool(st.get("stale")), "key": st.get("key"),
            }
        return {"hosts": out}

    @router.get("/roles")
    async def list_roles(request: Request):
        """Roles only. Declared before ``/{ep_id}``."""
        require_admin(request)
        rows = _rows()
        from src.models.role_resolve import primary_host
        primary, _picked = primary_host(rows=rows)
        if primary is not None and mh.cached_status(primary.id) is None:
            await mh.statuses([primary], wait=STATUS_WAIT_SECONDS)
        endpoints = _endpoint_index(rows)
        return {"roles": _roles(endpoints), "order": list(mh.ROLES), "primary": _primary(),
                "endpoints": [{"id": k, "name": v["name"], "enabled": v["enabled"], "host": v["host"]}
                              for k, v in endpoints.items()]}

    @router.post("/test")
    async def test_host(request: Request):
        """Probe address without saving (wizard)."""
        require_admin(request)
        body = await json_object(request)
        base_url = _body_str(body, "base_url")
        if not base_url:
            raise HTTPException(400, "Address is required")
        from src.models.endpoints import resolve_url
        from src.trust.net_class import configured_endpoint_ok
        base_url = resolve_url(base_url)
        ok, reason = configured_endpoint_ok(base_url)
        if not ok:
            raise HTTPException(400, f"Rejected address: {reason}")
        env = _body_str(body, "api_key_env")
        if env and not mh.valid_env_name(env):
            raise HTTPException(400, f"The token variable must be {mh.ENV_NAME_RULE}.")
        import os
        api_key = _body_str(body, "api_key") or (os.environ.get(env, "").strip() if env else "") or None
        runtime = _body_str(body, "runtime") or "auto"
        status = await mh.probe_host(base_url, api_key, runtime=runtime if runtime in mh.RUNTIMES else "auto",
                                     wake_proxy=bool(body.get("wake_proxy")), name=_body_str(body, "name"),
                                     force_detect=True)
        return {"status": mh.public_status(status), "env_present": bool(env and api_key)}

    @router.get("/{ep_id}")
    async def get_host(ep_id: str, request: Request, refresh: bool = False):
        require_admin(request)
        ep = _row(ep_id)
        status = await mh.endpoint_status(ep, force=refresh) if ep.is_enabled else mh.cached_status(ep_id)
        return _view(ep, status, _roles(_endpoint_index([ep])))

    @router.patch("/{ep_id}/options")
    async def update_options(ep_id: str, request: Request):
        """per-host options incl. ninfer fields; api_key encrypted. Returns nothing token-like."""
        require_admin(request)
        body = await json_object(request)
        ep = _row(ep_id)
        updates = {k: body[k] for k in mh.DEFAULT_OPTIONS if k in body}
        if "api_key_env" in updates:
            updates["api_key_env"] = str(updates["api_key_env"] or "").strip()
        try:
            mh.save_host_options(ep_id, updates)
        except ValueError as exc:
            raise HTTPException(400, str(exc))
        new_key = body.get("api_key")
        if (isinstance(new_key, str) and new_key.strip()) or body.get("clear_api_key"):
            with SessionLocal() as db:
                row = db.query(ModelEndpoint).filter(ModelEndpoint.id == ep_id).first()
                row.api_key = None if body.get("clear_api_key") else new_key.strip()
                db.commit()
            mh.invalidate(ep_id)
            ep = _row(ep_id)
            logger.info("Host %s: token %s", ep.name or ep_id, "cleared" if body.get("clear_api_key") else "updated")
        return _view(ep, mh.cached_status(ep_id), _roles(_endpoint_index([ep])))

    async def _action(ep_id: str, request: Request, action: str):
        require_admin(request)
        body = await json_object(request)
        ep = _row(ep_id)
        if not ep.is_enabled:
            raise HTTPException(400, "This host is disabled.")
        try:
            result = await mh.host_action(ep, action, _body_str(body, "model"))
        except mh.ActionError as exc:
            if not exc.supported:
                return {"ok": False, "supported": False, "error": str(exc)}
            raise HTTPException(exc.status if 400 <= exc.status < 600 else 400, str(exc))
        status = await mh.endpoint_status(ep, force=True)
        return {**result, "status": mh.public_status(status)}

    def _control_error(exc: "mh.ActionError") -> Any:
        if not exc.supported:
            return {"ok": False, "supported": False, "error": str(exc)}
        field = mh.profile_error_key(exc) if exc.status == 400 else ""
        if field:
            return JSONResponse(status_code=400, content={"detail": str(exc), "field": field})
        raise HTTPException(exc.status if 400 <= exc.status < 600 else 400, str(exc))

    async def _profile_body(request: Request) -> Dict[str, Any]:
        body = await json_object(request, not_json="Send a JSON object.",
                                 not_object="Send a JSON object of profile keys to change.")
        try:
            return mh.profile_changes(body)
        except ValueError as exc:
            raise HTTPException(400, str(exc))

    def _enabled_row(ep_id: str) -> Any:
        ep = _row(ep_id)
        if not ep.is_enabled:
            raise HTTPException(400, "This host is disabled.")
        return ep

    @router.get("/{ep_id}/profile")
    async def get_profile(ep_id: str, request: Request, wake: bool = False):
        """Server profile; asleep host -> {"asleep": true} unless ``wake``."""
        require_admin(request)
        ep = _row(ep_id)
        try:
            view = await mh.profile_state(ep, wake=wake)
        except mh.ActionError as exc:
            return _control_error(exc)
        autofit.note_view(ep, view)
        fit = autofit.public(ep_id)
        return {"ok": True, "supported": True, **view, **({"autofit": fit} if fit else {})}

    @router.post("/{ep_id}/profile")
    async def post_profile(ep_id: str, request: Request):
        """Write partial profile; running server restarts, idle one uses it next start."""
        require_admin(request)
        body = await _profile_body(request)
        if not body:
            raise HTTPException(400, "Nothing to change.")
        ep = _enabled_row(ep_id)
        try:
            return {"ok": True, "supported": True, **await mh.set_profile(ep, body)}
        except mh.ActionError as exc:
            return _control_error(exc)

    @router.post("/{ep_id}/profile/fit")
    async def fit_profile(ep_id: str, request: Request):
        """Test start of partial profile; stops server ~15-60 s. Returns measurement."""
        require_admin(request)
        body = await _profile_body(request)
        ep = _enabled_row(ep_id)
        try:
            return {"ok": True, "supported": True, "fit": await autofit.test_fit(ep, body)}
        except mh.ActionError as exc:
            return _control_error(exc)

    @router.post("/{ep_id}/profile/start")
    async def start_runtime(ep_id: str, request: Request):
        """Start again after a failed start (control endpoint: reset-failed + start)."""
        require_admin(request)
        ep = _enabled_row(ep_id)
        try:
            return {"ok": True, "supported": True, **await mh.start_runtime(ep)}
        except mh.ActionError as exc:
            return _control_error(exc)

    @router.post("/{ep_id}/profile/sleep")
    async def sleep_runtime(ep_id: str, request: Request):
        """Sleep now (control endpoint suspends the model; the next request wakes it)."""
        require_admin(request)
        body = await json_object(request)
        ep = _enabled_row(ep_id)
        try:
            return {"ok": True, "supported": True, **await mh.sleep_runtime(ep, _body_str(body, "model"))}
        except mh.ActionError as exc:
            return _control_error(exc)

    @router.post("/{ep_id}/profile/model")
    async def model_action(ep_id: str, request: Request):
        """Router model preload / unload / sleep ({model, action}); answers queued + state."""
        require_admin(request)
        body = await json_object(request)
        ep = _enabled_row(ep_id)
        try:
            return {"ok": True, "supported": True,
                    **await mh.model_action(ep, _body_str(body, "model"), _body_str(body, "action") or "load")}
        except mh.ActionError as exc:
            return _control_error(exc)

    @router.post("/{ep_id}/history/forget")
    async def history_forget(ep_id: str, request: Request):
        """Move one model's fit records ({model}) or every model's ({}) aside on the host; answers {forgotten, batch}."""
        require_admin(request)
        body = await json_object(request)
        ep = _enabled_row(ep_id)
        try:
            return {"ok": True, "supported": True, **await mh.forget_history(ep, _body_str(body, "model"))}
        except mh.ActionError as exc:
            return _control_error(exc)

    @router.post("/{ep_id}/history/restore")
    async def history_restore(ep_id: str, request: Request):
        """Undo a forget: {batch} back into the host's fit history."""
        require_admin(request)
        body = await json_object(request)
        ep = _enabled_row(ep_id)
        try:
            return {"ok": True, "supported": True, **await mh.restore_history(ep, _body_str(body, "batch"))}
        except mh.ActionError as exc:
            return _control_error(exc)

    @router.post("/{ep_id}/autofit/restore")
    async def autofit_restore(ep_id: str, request: Request):
        """Configured profile back after an auto-fit reduced it (a manual change); starts a stopped server."""
        require_admin(request)
        ep = _enabled_row(ep_id)
        try:
            out = await autofit.restore_full(ep)
        except mh.ActionError as exc:
            return _control_error(exc)
        return {"ok": True, **out, "autofit": autofit.public(ep_id)}

    @router.delete("/{ep_id}/autofit")
    async def autofit_dismiss(ep_id: str, request: Request):
        """Forget an auto-fit state (the profile stays as it is)."""
        require_admin(request)
        _row(ep_id)
        return {"ok": True, "cleared": autofit.forget(ep_id)}

    def _preset_error(exc: Exception) -> HTTPException:
        status = getattr(exc, "status", 400)
        return HTTPException(status if 400 <= status < 600 else 400, str(exc))

    async def _configured_profile(ep: Any) -> Optional[Dict[str, Any]]:
        """Next-start profile with an auto-fit reduction undone; last read when asleep; None without control."""
        if not mh.control_url(ep):
            return None
        try:
            view = await mh.profile_state(ep)
        except mh.ActionError:
            view = {}
        if view.get("asleep") or not view.get("profile"):
            view = mh._PROFILE_SEEN.get(str(ep.id)) or {}
        prof = dict(view.get("profile") or {})
        st = autofit.state(str(ep.id)) or {}
        if prof and st.get("state") in ("retrying", "reduced"):
            prof.update(st.get("base") or {})
        return prof or None

    @router.get("/{ep_id}/presets")
    async def list_presets(ep_id: str, request: Request):
        require_admin(request)
        _row(ep_id)
        return {"presets": model_presets.list_presets(ep_id)}

    def _preset_profile(raw: Any) -> Optional[Dict[str, Any]]:
        if raw is None:
            return None
        try:
            return mh.profile_changes(raw)
        except ValueError as exc:
            raise HTTPException(400, str(exc))

    @router.post("/{ep_id}/presets")
    async def save_preset(ep_id: str, request: Request):
        """{name, profile?, model?}: ``model`` = that model's preset (its settings + its overrides), else the
        server's (router keys + host options). ``profile`` = the form's values (else the configured ones)."""
        require_admin(request)
        body = await json_object(request)
        ep = _row(ep_id)
        model = _body_str(body, "model")
        profile = _preset_profile(body.get("profile"))
        if profile is None:
            profile = await _configured_profile(ep)
            seen = mh._PROFILE_SEEN.get(str(ep.id)) or {}
            row = next((m for m in seen.get("models") or [] if (m.get("key") or m.get("id")) == model), None)
            if model and row is not None and model != (profile or {}).get("model"):
                profile = dict(row.get("settings") or {})
        try:
            return {"ok": True, "preset": model_presets.save(ep_id, body.get("name"), profile, model=model)}
        except model_presets.PresetError as exc:
            raise _preset_error(exc)

    @router.put("/{ep_id}/presets/builtin/{preset_id}")
    async def edit_builtin_preset(ep_id: str, preset_id: str, request: Request):
        """{model, profile}: a built-in preset's values for that model (an override; Reset to default drops it)."""
        require_admin(request)
        body = await json_object(request)
        _row(ep_id)
        profile = _preset_profile(body.get("profile")) or {}
        try:
            return {"ok": True, "preset": model_presets.save_builtin(ep_id, body.get("model"), preset_id, profile)}
        except model_presets.PresetError as exc:
            raise _preset_error(exc)

    @router.delete("/{ep_id}/presets/builtin/{preset_id}")
    async def reset_builtin_preset(ep_id: str, preset_id: str, request: Request, model: str = ""):
        """Reset to default: the built-in values of ``model`` come back."""
        require_admin(request)
        _row(ep_id)
        try:
            return {"ok": True, "reset": model_presets.reset_builtin(ep_id, model, preset_id)}
        except model_presets.PresetError as exc:
            raise _preset_error(exc)

    @router.patch("/{ep_id}/presets/{preset_id}")
    async def update_preset(ep_id: str, preset_id: str, request: Request):
        """{name?, profile?}: rename and / or new values (kept to the preset's scope)."""
        require_admin(request)
        body = await json_object(request)
        _row(ep_id)
        if "name" not in body and "profile" not in body:
            raise HTTPException(400, "Send a name or a profile.")
        try:
            return {"ok": True, "preset": model_presets.update(
                ep_id, preset_id, name=body.get("name") if "name" in body else None,
                profile=_preset_profile(body.get("profile")))}
        except model_presets.PresetError as exc:
            raise _preset_error(exc)

    @router.delete("/{ep_id}/presets/{preset_id}")
    async def delete_preset(ep_id: str, preset_id: str, request: Request):
        require_admin(request)
        _row(ep_id)
        try:
            model_presets.delete(ep_id, preset_id)
        except model_presets.PresetError as exc:
            raise _preset_error(exc)
        return {"ok": True}

    @router.post("/{ep_id}/presets/{preset_id}/apply")
    async def apply_preset(ep_id: str, preset_id: str, request: Request):
        """Write a preset through the normal paths; a profile change restarts a running server."""
        require_admin(request)
        ep = _enabled_row(ep_id)
        current = None
        view = None
        if mh.control_url(ep):
            try:
                view = await mh.profile_state(ep, wake=True)
            except mh.ActionError as exc:
                return _control_error(exc)
            current = view.get("profile") or {}
        try:
            out = await model_presets.apply(ep, preset_id, current, view=view)
        except model_presets.PresetError as exc:
            raise _preset_error(exc)
        except ValueError as exc:
            raise HTTPException(400, str(exc))
        except mh.ActionError as exc:
            return _control_error(exc)
        return {"ok": True, **out, "host": _view(ep, mh.cached_status(ep_id), _roles(_endpoint_index([ep])))}

    @router.post("/{ep_id}/estimate")
    async def room_estimate(ep_id: str, request: Request):
        """per-part GPU plan {model, profile} (src/models/room_estimate.py); never wakes the host."""
        require_admin(request)
        body = await json_object(request)
        model = body.get("model") if isinstance(body.get("model"), str) else ""
        profile = body.get("profile") if isinstance(body.get("profile"), dict) else {}
        ep = _row(ep_id)
        return {"ok": True, **(await mh.room_estimate(ep, model, profile))}

    @router.post("/{ep_id}/profile/estimate")
    async def estimate_profile(ep_id: str, request: Request):
        """VRAM estimate of partial profile from last read; no host contact."""
        require_admin(request)
        body = await _profile_body(request)
        ep = _row(ep_id)
        return {"ok": True, "estimate": mh.estimate_profile(ep, body)}

    @router.post("/{ep_id}/load")
    async def load_model(ep_id: str, request: Request):
        return await _action(ep_id, request, "load")

    @router.post("/{ep_id}/unload")
    async def unload_model(ep_id: str, request: Request):
        return await _action(ep_id, request, "unload")

    @router.post("/{ep_id}/switch")
    async def switch_model(ep_id: str, request: Request):
        return await _action(ep_id, request, "switch")

    @router.post("/roles")
    async def assign_role(request: Request):
        """{role, endpoint_id, model, fallbacks?}; empty endpoint_id unsets role."""
        require_admin(request)
        body = await json_object(request)
        role = _body_str(body, "role")
        ep_id = _body_str(body, "endpoint_id")
        model = _body_str(body, "model")
        if role not in mh.ROLES:
            raise HTTPException(400, f"role must be one of {', '.join(mh.ROLES)}")
        ep = _row(ep_id) if ep_id else None
        if ep is not None and not ep.is_enabled:
            raise HTTPException(400, "That host is disabled.")
        if role == "embeddings":
            import asyncio
            from src.models.routes.embeddings import apply_embedding_endpoint, clear_embedding_endpoint
            if ep is None:
                await asyncio.to_thread(clear_embedding_endpoint)
            else:
                if not model:
                    raise HTTPException(400, "Pick the embedding model.")
                stored = (ep.api_key or "").strip()
                env = "" if stored else (mh.host_options(ep.id).get("api_key_env") or "")
                await asyncio.to_thread(apply_embedding_endpoint, mh.embeddings_url(ep.base_url or ""),
                                        model, stored, env)
        else:
            if ep is not None and not model:
                raise HTTPException(400, "Pick the model.")
            fallbacks = body.get("fallbacks") if "fallbacks" in body else None
            if fallbacks is not None and not isinstance(fallbacks, list):
                raise HTTPException(400, "fallbacks must be a list of {endpoint_id, model}")
            mh.set_role(role, ep_id, model, fallbacks=fallbacks)
        endpoints = _endpoint_index(_rows())
        return {"ok": True, "roles": _roles(endpoints), "primary": _primary()}

    return router
