"""Settings > Set up, first-run chain."""
from __future__ import annotations

import json
import time
from typing import Any, Dict, List

from fastapi import APIRouter, HTTPException, Request
from pydantic import BaseModel

from core.middleware import require_admin
from core.deps import owner_of
from src.constants import SETUP_CHAIN_PREF, SETUP_CHAIN_STEPS


class SetupProgressBody(BaseModel):
    step: str = "host"
    skipped: List[str] = []
    done: bool = False


def load_progress(owner: str) -> Dict[str, Any]:
    """Saved chain position ``{step, skipped, done, updated_at}``."""
    from src.settings.routes.prefs import _load_for_user
    from src.data.owner_data import prefs_user
    raw = (_load_for_user(prefs_user(owner)) or {}).get(SETUP_CHAIN_PREF)
    raw = raw if isinstance(raw, dict) else {}
    step = raw.get("step") if raw.get("step") in SETUP_CHAIN_STEPS else SETUP_CHAIN_STEPS[0]
    skipped = [s for s in raw.get("skipped") or [] if s in SETUP_CHAIN_STEPS]
    return {"step": step, "skipped": skipped, "done": bool(raw.get("done")),
            "started": bool(raw), "updated_at": raw.get("updated_at") or 0}


def save_progress(owner: str, step: str, skipped: List[str], done: bool) -> Dict[str, Any]:
    from src.settings.routes.prefs import PREFS_LOCK, _load_for_user, _save_for_user
    from src.data.owner_data import prefs_user
    if step not in SETUP_CHAIN_STEPS:
        raise ValueError(f"step must be one of {', '.join(SETUP_CHAIN_STEPS)}")
    bad = [s for s in skipped if s not in SETUP_CHAIN_STEPS]
    if bad:
        raise ValueError(f"unknown step {bad[0]}")
    value = {"step": step, "skipped": sorted(set(skipped), key=SETUP_CHAIN_STEPS.index),
             "done": bool(done), "updated_at": int(time.time())}
    user = prefs_user(owner)
    with PREFS_LOCK:
        prefs = _load_for_user(user)
        prefs[SETUP_CHAIN_PREF] = value
        _save_for_user(user, prefs)
    return load_progress(owner)


def _answering(ep: Any, mh: Any) -> bool:
    """Host: last probe up; cloud API: it listed models."""
    if not ep.is_enabled:
        return False
    if mh.is_host_endpoint(ep):
        return mh.cached_state(ep.id) in ("up", "full")
    raw = getattr(ep, "cached_models", None)
    if isinstance(raw, str):
        try:
            raw = json.loads(raw) if raw.strip().startswith("[") else [x for x in raw.split(",") if x.strip()]
        except ValueError:
            return False
    return bool(raw)


def _hosts() -> List[Dict[str, Any]]:
    from core.database import ModelEndpoint, SessionLocal
    from src.models import hosts as mh
    with SessionLocal() as db:
        rows = db.query(ModelEndpoint).order_by(ModelEndpoint.created_at).all()
        return [{"id": r.id, "name": r.name or r.id, "enabled": bool(r.is_enabled),
                 "kind": "server" if mh.is_host_endpoint(r) else "cloud",
                 "up": _answering(r, mh),
                 "serves": getattr(r, "model_type", None) or "llm"} for r in rows]


def _roles() -> List[Dict[str, Any]]:
    from src.models.routes.hosts import _endpoint_index, _roles as role_chains
    from src.models import hosts as mh
    chains = role_chains(_endpoint_index([]))
    out = []
    for role in mh.ROLES:
        chain = chains.get(role) or {}
        configured = chain.get("configured") or {}
        effective = chain.get("effective") or {}
        out.append({"role": role, "label": chain.get("label") or role,
                    "set": bool(configured.get("endpoint_id")),
                    "host": configured.get("endpoint_name") or "",
                    "model": configured.get("model") or "",
                    "effective": (effective.get("endpoint_name") or "") if effective.get("endpoint_id") else ""})
    return out


def _email(owner: str) -> Dict[str, Any]:
    from core.database import EmailAccount, SessionLocal
    from src.mail.route_helpers import _account_visible_to_owner
    with SessionLocal() as db:
        rows = db.query(EmailAccount).all()
        mine = [r for r in rows if not owner or _account_visible_to_owner(r, owner)]
        return {"count": len(mine), "names": [r.name for r in mine][:5]}


def _mcp() -> Dict[str, Any]:
    from core.database import McpServer, SessionLocal
    with SessionLocal() as db:
        rows = db.query(McpServer).all()
        return {"count": len(rows), "names": [r.name for r in rows][:5]}


def setup_status(owner: str) -> Dict[str, Any]:
    from src.integrations.ticktick.sync import has_token
    hosts = _hosts()
    progress = load_progress(owner)
    needs_host = not any(h["enabled"] for h in hosts)
    return {
        "steps": list(SETUP_CHAIN_STEPS),
        "hosts": hosts,
        "needs_host": needs_host,
        "roles": _roles(),
        "email": _email(owner),
        "ticktick": {"connected": bool(has_token(owner))},
        "mcp": _mcp(),
        "progress": progress,
        "open_chain": needs_host and not progress["done"],
    }


def setup_setup_routes() -> APIRouter:
    router = APIRouter(prefix="/api/setup", tags=["setup"])

    @router.get("/status")
    async def status(request: Request):
        require_admin(request)
        return setup_status(owner_of(request, empty=""))

    @router.post("/progress")
    async def progress(body: SetupProgressBody, request: Request):
        require_admin(request)
        try:
            return save_progress(owner_of(request, empty=""), body.step, list(body.skipped), body.done)
        except ValueError as exc:
            raise HTTPException(400, str(exc))

    return router
