"""An unset role follows the model loaded on the primary host.

Primary host: setting ``primary_model_host`` (endpoint id); empty = the first enabled NInfer host;
none = no loaded entry (the older chain). Loaded model: the host's cached status (no network): loaded >
asleep > swap in progress (the model being loaded) > nothing loaded (the host's startup model).
Background work on an unset role so never asks the router for another model.

A role that needs something (``ROLE_NEEDS``: tools, vision, long context) skips a loaded model
lacking it; callers then go on to the role's fallbacks / older chain, with ``note`` saying why.
"""

from __future__ import annotations

import json
import logging
import time
from typing import Any, Dict, Iterable, List, Optional, Tuple

from src.constants import (
    ROLE_LOADED_MAX_AGE_SECONDS, ROLE_LOADED_ROLES, ROLE_LOADED_STATES, ROLE_LONG_CONTEXT_MIN_TOKENS, ROLE_NEEDS,
)

logger = logging.getLogger(__name__)

PRIMARY_HOST_SETTING = "primary_model_host"
PREFIX_ROLE = {"default": "main", "utility": "utility", "lookout": "lookout", "reviewer": "reviewer",
               "task": "task", "vision": "vision", "research": "research"}
STATE_WORDS = {"loaded": "Loaded", "sleeping": "Loaded (asleep)", "loading": "Loading",
               "startup": "Startup model"}
NEED_WORDS = {"tools": "cannot use tools", "vision": "cannot see images",
              "long_context": "has a short context window"}
_WARNED: set = set()


def follows_loaded(role: str) -> bool:
    return role in ROLE_LOADED_ROLES


def _settings(settings: Optional[Dict[str, Any]]) -> Dict[str, Any]:
    if settings is not None:
        return settings
    try:
        from src.settings.store import load_settings
        return load_settings()
    except Exception:
        return {}


def _host_rows(rows: Optional[Iterable[Any]] = None) -> List[Any]:
    """Enabled local hosts, oldest first."""
    from src.models import hosts as mh
    if rows is None:
        try:
            rows = mh._endpoint_rows()
        except Exception:
            return []
    out = [r for r in rows if getattr(r, "is_enabled", True) and mh.is_host_endpoint(r)]
    out.sort(key=lambda r: (str(getattr(r, "created_at", "") or ""), str(getattr(r, "id", ""))))
    return out


def _is_ninfer(ep: Any) -> bool:
    from src.models import hosts as mh
    ep_id = str(getattr(ep, "id", "") or "")
    return mh.host_options(ep_id).get("runtime") == "ninfer" or \
        (mh.cached_status(ep_id) or {}).get("runtime") == "ninfer"


def _auto_host(hosts: List[Any]) -> Any:
    """NInfer host first, else the oldest host with a known loaded model, else the oldest host."""
    for ep in hosts:
        if _is_ninfer(ep):
            return ep
    return next((ep for ep in hosts if loaded_on_host(str(ep.id))), hosts[0] if hosts else None)


def primary_host(settings: Optional[Dict[str, Any]] = None,
                 rows: Optional[Iterable[Any]] = None) -> Tuple[Any, bool]:
    """(endpoint row or None, picked by the user)."""
    hosts = _host_rows(rows)
    chosen = str(_settings(settings).get(PRIMARY_HOST_SETTING) or "").strip()
    if chosen:
        for ep in hosts:
            if str(ep.id) == chosen:
                return ep, True
    return _auto_host(hosts), False


def _startup_model(ep_id: str, status: Dict[str, Any]) -> str:
    """Model the host starts with: the next start's pick (last used / pinned), the running start's model,
    the profile's model, else a one-model host's model."""
    from src.models import hosts as mh
    seen = mh._PROFILE_SEEN.get(ep_id) or {}
    nxt = (seen.get("startup") or {}).get("next")
    if nxt:
        return str(nxt)
    router = seen.get("router") or {}
    if router.get("default"):
        return str(router["default"])
    model = (seen.get("model") or {}).get("id")
    if model:
        return str(model)
    ids = [str(m.get("id")) for m in status.get("models") or [] if isinstance(m, dict) and m.get("id")]
    return ids[0] if len(ids) == 1 else ""


def _refresh(ep_id: str) -> None:
    from src.models import hosts as mh
    try:
        mh.schedule_refresh(mh._endpoint_rows([ep_id]))
    except Exception:
        pass


def _last_requested(key: str, since: float) -> str:
    """Model this process last got an answer from on host ``key`` after ``since``; "" = none.
    A router serves the model asked for, so this beats an older status."""
    from src.models import hosts as mh
    try:
        from src.models import llm_core
        activity = dict(getattr(llm_core, "_model_activity", {}) or {})
    except Exception:
        return ""
    best, best_ts = "", since
    for k, ts in activity.items():
        url, _sep, model = str(k).partition("|")
        if model and float(ts) > best_ts and mh.host_key(url) == key:
            best, best_ts = model, float(ts)
    return best


def loaded_on_host(ep_id: str) -> Optional[Dict[str, Any]]:
    """{"model", "state" (ROLE_LOADED_STATES), "entry"} from the cached status (no network; a stale
    one asks for a background re-read); None when unknown."""
    from src.models import hosts as mh
    status = mh.cached_status(ep_id)
    if not status or status.get("stale"):
        _refresh(ep_id)
    if not status:
        return None
    if time.time() - float(status.get("checked_at") or 0) > ROLE_LOADED_MAX_AGE_SECONDS:
        return None
    if status.get("state") in ("down", "error"):
        return None
    models = [m for m in status.get("models") or [] if isinstance(m, dict) and m.get("id")]
    recent = _last_requested(str(status.get("key") or ""), float(status.get("checked_at") or 0))
    if recent:
        entry = next((m for m in models if m["id"] == recent), {})
        return {"model": recent, "state": "loaded", "entry": entry}
    states = status.get("model_states") or {}
    suspended = status.get("residency") == "suspended"

    def state_of(m: Dict[str, Any]) -> str:
        st = states.get(m["id"]) or m.get("state") or ("loaded" if m.get("loaded") else "")
        if st == "loaded" and suspended:
            return "sleeping"
        return st

    for want in ROLE_LOADED_STATES[:3]:
        for m in models:
            if state_of(m) == want:
                return {"model": str(m["id"]), "state": want, "entry": m}
    start = _startup_model(ep_id, status)
    if start:
        entry = next((m for m in models if m["id"] == start), {})
        return {"model": start, "state": "startup", "entry": entry}
    return None


def _tool_mode(ep: Any, model: str) -> str:
    raw = getattr(ep, "model_tool_modes", None)
    try:
        data = json.loads(raw) if isinstance(raw, str) else (raw or {})
    except ValueError:
        return ""
    return str(data.get(model) or "").strip().lower() if isinstance(data, dict) else ""


def _sees(url: str, model: str, entry: Dict[str, Any]) -> bool:
    if isinstance(entry.get("vision"), bool):
        return entry["vision"]
    from src.models.image_guard import ninfer_sees
    return bool(ninfer_sees(url, model))


def _window(url: str, entry: Dict[str, Any]) -> int:
    for key in ("context_length", "max_context_length"):
        v = entry.get(key)
        if isinstance(v, int) and not isinstance(v, bool) and v > 0:
            return v
    return 0


def missing_need(role: str, ep: Any, model: str, entry: Dict[str, Any]) -> str:
    """First ``ROLE_NEEDS`` item the model lacks; "" = fits."""
    url = getattr(ep, "base_url", "") or ""
    for need in ROLE_NEEDS.get(role, ()):
        if need == "tools" and _tool_mode(ep, model) == "none":
            return need
        if need == "vision" and not _sees(url, model, entry):
            return need
        if need == "long_context":
            window = _window(url, entry)
            if window and window < ROLE_LONG_CONTEXT_MIN_TOKENS:
                return need
    return ""


def _short(model: str) -> str:
    return str(model or "").split("/")[-1]


def loaded_target(role: str, settings: Optional[Dict[str, Any]] = None,
                  rows: Optional[Iterable[Any]] = None) -> Optional[Dict[str, Any]]:
    """Role-chain entry for the loaded model on the primary host; None without a primary host.

    ``usable`` False (with ``note``) when nothing is known loaded or the model lacks a need.
    """
    if not follows_loaded(role):
        return None
    ep, _picked = primary_host(settings, rows)
    if ep is None:
        return None
    from src.models import hosts as mh
    ep_id = str(ep.id)
    name = getattr(ep, "name", "") or ep_id
    out = {"source": "loaded", "endpoint_id": ep_id, "endpoint_name": name, "model": "",
           "state": mh.cached_state(ep_id) or "unknown", "usable": False, "loaded_state": "", "note": ""}
    found = loaded_on_host(ep_id)
    if not found:
        out["note"] = f"Nothing known loaded on {name}"
        return out
    model, state = found["model"], found["state"]
    out.update(model=model, loaded_state=state)
    need = missing_need(role, ep, model, found.get("entry") or {})
    if need:
        out["note"] = f"Loaded {_short(model)} {NEED_WORDS[need]}; using the next choice"
        out["missing"] = need
        key = (role, model, need)
        if key not in _WARNED:
            _WARNED.add(key)
            logger.info("%s role: loaded model %s %s; skipped", role, model, NEED_WORDS[need])
        return out
    out["usable"] = True
    if state == "sleeping":
        out["note"] = "Asleep; wakes on first use"
    elif state == "loading":
        out["note"] = "Swap in progress; waits for it"
    elif state == "startup":
        out["note"] = f"Nothing loaded; {name} starts it on first use"
    return out


def loaded_route(role: str, owner: Optional[str] = None,
                 settings: Optional[Dict[str, Any]] = None) -> Optional[Tuple[str, str, Dict]]:
    """(chat_url, model, headers) of the usable loaded model for ``role``; None = go on down the chain."""
    target = loaded_target(role, settings)
    if not target or not target["usable"]:
        return None
    from core.database import ModelEndpoint, SessionLocal
    from src.models.endpoints import build_chat_url, build_headers, resolve_endpoint_runtime
    with SessionLocal() as db:
        try:
            q = db.query(ModelEndpoint).filter(ModelEndpoint.id == target["endpoint_id"],
                                               ModelEndpoint.is_enabled == True)  # noqa: E712
            if owner:
                from core.deps import owner_filter
                q = owner_filter(q, ModelEndpoint, owner)
            ep = q.first()
            if not ep:
                return None
            base, api_key = resolve_endpoint_runtime(ep, owner=owner)
            return build_chat_url(base), target["model"], build_headers(api_key, base)
        except Exception as exc:
            logger.debug("loaded model route for %s not built: %s", role, type(exc).__name__)
            return None


def primary_view(settings: Optional[Dict[str, Any]] = None,
                 rows: Optional[Iterable[Any]] = None) -> Dict[str, Any]:
    """Primary host for the Roles page: {id, name, picked, loaded: {model, state} | None, choices}."""
    hosts = _host_rows(rows)
    ep, picked = primary_host(settings, hosts)
    auto = _auto_host(hosts)
    loaded = None
    if ep is not None:
        found = loaded_on_host(str(ep.id))
        if found:
            loaded = {"model": found["model"], "state": found["state"]}
    return {"id": str(ep.id) if ep is not None else "", "name": (getattr(ep, "name", "") or "") if ep else "",
            "picked": picked, "loaded": loaded,
            "choices": [{"id": str(r.id), "name": getattr(r, "name", "") or str(r.id),
                         "auto": r is auto} for r in hosts]}
