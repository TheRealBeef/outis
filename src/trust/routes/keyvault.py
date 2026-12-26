"""/api/keyvault, owner's stored secrets.

Browser sessions only; API credentials refused. Agent loopback list-only.
Sign-in off: writes need same-origin, reveals refused, edits only narrow.
Sign-in on: reveal needs re-auth (unlock), rate limited, notified. Only reveal routes return values.
"""
from __future__ import annotations

import asyncio
from typing import List, Optional, Union

from fastapi import APIRouter, HTTPException, Request
from pydantic import BaseModel

from core.deps import require_user
from src.constants import API_TOKEN_PREFIXES


_FOLLOWERS: set = set()


class EntryBody(BaseModel):
    name: str
    value: str
    kind: str = "key"
    username: str = ""
    url: str = ""
    passphrase: str = ""
    description: str = ""
    tools: Optional[Union[List[str], str]] = None
    hosts: Optional[Union[List[str], str]] = None
    use_without_asking: bool = False
    agent_may_read: bool = False


class RotateBody(BaseModel):
    value: Optional[str] = None
    passphrase: Optional[str] = None


class UpdateBody(BaseModel):
    description: Optional[str] = None
    tools: Optional[Union[List[str], str]] = None
    hosts: Optional[Union[List[str], str]] = None
    use_without_asking: Optional[bool] = None
    agent_may_read: Optional[bool] = None
    username: Optional[str] = None
    url: Optional[str] = None


class UnlockBody(BaseModel):
    password: str = ""


class ProposalEdits(BaseModel):
    kind: Optional[str] = None
    name: Optional[str] = None
    description: Optional[str] = None
    hosts: Optional[Union[List[str], str]] = None
    tools: Optional[Union[List[str], str]] = None
    username: Optional[str] = None
    url: Optional[str] = None
    value: Optional[str] = None
    passphrase: Optional[str] = None
    use_without_asking: Optional[bool] = None
    agent_may_read: Optional[bool] = None


def _single_user_mode(request: Request) -> bool:
    """Sign-in off: AUTH_ENABLED=false, or LOCALHOST_BYPASS direct loopback."""
    import os
    from core.deps import _auth_disabled, is_direct_loopback_request
    if _auth_disabled():
        return True
    return (os.getenv("LOCALHOST_BYPASS", "false").lower() == "true"
            and is_direct_loopback_request(request))


def _person(request: Request) -> str:
    """Signed-in person, or '' with sign-in off. Refuses agent loopback, API tokens."""
    from core.deps import require_human
    require_human(request, message="The key vault is changed and revealed by you in the app, not by tools.")
    owner = _browser_user(request)
    if not owner and not _single_user_mode(request):
        raise HTTPException(403, "The key vault needs a signed-in account; create one first.")
    if not owner and not _auth_off() and not _has_account():
        raise HTTPException(403, "The key vault needs an account first; create one, then use Keys.")
    if not owner and not _from_the_app_page(request):
        raise HTTPException(403, "With sign-in off Keys is changed and revealed only from the app page.")
    return owner


def carries_api_token(request: Request) -> bool:
    """Request carries API credential (Bearer, X-API-Key, ``ody_``); read from headers."""
    auth = str(request.headers.get("authorization") or "").strip()
    key = str(request.headers.get("x-api-key") or "").strip()
    if auth.lower().startswith("device ") and not key:
        return getattr(request.state, "api_token", False) is True
    return (bool(key) or auth.lower().startswith("bearer ")
            or any(p in auth for p in API_TOKEN_PREFIXES) or getattr(request.state, "api_token", False) is True)


def _browser_user(request: Request) -> str:
    if carries_api_token(request):
        raise HTTPException(403, "API tokens can't use this route.")
    return require_user(request)


def _auth_off() -> bool:
    from core.deps import _auth_disabled
    return _auth_disabled()


def _has_account() -> bool:
    from src.trust.keyvault import store as keyvault
    return bool(keyvault.accounts())


def _from_the_app_page(request: Request) -> bool:
    """sign-in off: writes/reveals need same-origin proof (Sec-Fetch-Site or Origin)."""
    if request.method.upper() in ("GET", "HEAD"):
        return True
    site = str(request.headers.get("sec-fetch-site") or "").strip().lower()
    if site == "same-origin":
        return True
    return bool(request.headers.get("origin")) and site not in ("cross-site", "same-site", "none")


def _sign_in_off(request: Request, owner: str) -> bool:
    return not owner and _single_user_mode(request)


def setup_keyvault_routes() -> APIRouter:
    from src.trust.keyvault import guard as vault_guard, store as keyvault, unlock as vault_unlock

    router = APIRouter(prefix="/api/keyvault", tags=["keyvault"])

    async def _run(fn, *args, **kwargs):
        try:
            return await asyncio.to_thread(fn, *args, **kwargs)
        except keyvault.VaultError as exc:
            raise HTTPException(400, str(exc))

    async def _waiting(owner: str, pid: str) -> None:
        """A proposal decided elsewhere or gone = StaleDecision (the card closes itself)."""
        states = await asyncio.to_thread(keyvault.proposal_states, owner, [pid])
        if (states.get(pid) or {}).get("state") != "pending":
            from core.exceptions import StaleDecision
            raise StaleDecision(ref=f"vault_proposals:vault-{pid}")

    def _gate_reveal(request: Request, owner: str, what: str) -> None:
        """Values shown only signed in, after re-auth, under the rate limit."""
        if _sign_in_off(request, owner):
            raise HTTPException(403, "With sign-in off Keys does not show values (a program on this "
                                     "computer could ask as you). Turn sign-in on to reveal or copy them.")
        try:
            vault_unlock.require_unlocked(request, owner)
            vault_unlock.count_reveal(request, owner, what)
        except vault_unlock.UnlockError as exc:
            raise HTTPException(exc.status, str(exc))

    @router.get("/entries")
    async def list_entries(request: Request):
        owner = _browser_user(request)
        return {"entries": await _run(keyvault.list_entries, owner),
                "scopes": list(keyvault.TOOL_SCOPES), "kinds": list(keyvault.KIND_FIELDS),
                "sign_in_off": _sign_in_off(request, owner),
                "unlock": vault_unlock.status(request, owner)}

    @router.post("/entries")
    async def create_entry(request: Request, body: EntryBody):
        owner = _person(request)
        return {"entry": await _run(keyvault.create_entry, owner, body.name, body.value,
                                    description=body.description, tools=body.tools, hosts=body.hosts,
                                    use_without_asking=body.use_without_asking,
                                    agent_may_read=body.agent_may_read, kind=body.kind,
                                    username=body.username, url=body.url, passphrase=body.passphrase)}

    @router.patch("/entries/{name}")
    async def update_entry(request: Request, name: str, body: UpdateBody):
        owner = _person(request)
        return {"entry": await _run(keyvault.update_entry, owner, name,
                                    allow_widen=not _sign_in_off(request, owner), **body.model_dump())}

    @router.post("/entries/{name}/rotate")
    async def rotate_entry(request: Request, name: str, body: RotateBody):
        owner = _person(request)
        return {"entry": await _run(keyvault.rotate_entry, owner, name, body.value, passphrase=body.passphrase)}

    @router.post("/entries/{name}/reveal")
    async def reveal_entry(request: Request, name: str, field: str = ""):
        owner = _person(request)
        await _run(keyvault.get_entry, owner, name)
        _gate_reveal(request, owner, name)
        return {"entry": name, "field": field or "value",
                "value": await _run(keyvault.reveal, owner, name, by="user", field=field)}

    @router.delete("/entries/{name}")
    async def delete_entry(request: Request, name: str):
        owner = _person(request)
        return await _run(keyvault.delete_entry, owner, name)

    @router.get("/trash")
    async def trash(request: Request):
        owner = _person(request)
        return {"trash": await _run(keyvault.list_trash, owner)}

    @router.post("/trash/{trash_id}/restore")
    async def restore(request: Request, trash_id: str):
        owner = _person(request)
        return {"entry": await _run(keyvault.restore_entry, owner, trash_id)}

    @router.delete("/trash")
    async def empty_trash(request: Request, id: Optional[str] = None):
        owner = _person(request)
        return {"purged": await _run(keyvault.purge_trash, owner, id)}

    @router.get("/audit")
    async def audit(request: Request, limit: int = 100, entry: Optional[str] = None):
        owner = _person(request)
        return {"audit": await _run(keyvault.audit_log, owner, limit, entry)}

    @router.get("/reveal-states")
    async def reveal_states(request: Request, ids: str = ""):
        """Reveal cards after a reload (never values)."""
        owner = _person(request)
        return {"states": await _run(keyvault.reveal_states, owner, ids.split(",")[:100])}

    @router.post("/reveal/{rid}")
    async def claim_reveal(request: Request, rid: str):
        owner = _person(request)
        _gate_reveal(request, owner, "a reveal card")
        return await _run(keyvault.claim_reveal, owner, rid)


    @router.get("/unlock")
    async def unlock_status(request: Request):
        owner = _person(request)
        return vault_unlock.status(request, owner)

    @router.post("/unlock")
    async def unlock(request: Request, body: UnlockBody):
        owner = _person(request)
        try:
            return await asyncio.to_thread(vault_unlock.unlock, request, owner, body.password)
        except vault_unlock.UnlockError as exc:
            raise HTTPException(exc.status, str(exc))

    @router.delete("/unlock")
    async def lock(request: Request):
        owner = _person(request)
        vault_unlock.lock(request, owner)
        return vault_unlock.status(request, owner)


    @router.get("/proposals")
    async def proposals(request: Request, ids: Optional[str] = None):
        owner = _person(request)
        out = {"proposals": await _run(keyvault.list_proposals, owner)}
        if ids:
            out["states"] = await _run(keyvault.proposal_states, owner, ids.split(",")[:100])
        return out

    @router.post("/proposals/{pid}/reveal")
    async def proposal_reveal(request: Request, pid: str, field: str = ""):
        owner = _person(request)
        _gate_reveal(request, owner, "a proposed value")
        return {"value": await _run(keyvault.proposal_value, owner, pid, field)}

    @router.post("/proposals/{pid}/approve")
    async def proposal_approve(request: Request, pid: str, body: ProposalEdits):
        owner = _person(request)
        edits = {k: v for k, v in body.model_dump().items() if v is not None}
        if _sign_in_off(request, owner):
            if any(edits.get(k) for k in ("use_without_asking", "agent_may_read", "hosts", "tools")):
                raise HTTPException(400, "With sign-in off a proposal is stored as proposed (switches off); "
                                         "turn sign-in on to change its hosts, tools or switches.")
            for k in ("use_without_asking", "agent_may_read", "hosts", "tools"):
                edits.pop(k, None)
        await _waiting(owner, pid)
        entry, prop = await _run(keyvault.approve_proposal, owner, pid, edits)
        moved: dict = {}
        src = prop.get("source") or {}
        if src.get("type") in ("page", "memory"):
            try:
                moved = await asyncio.to_thread(vault_guard.apply_move, owner, prop)
            except Exception as exc:
                moved = {"replaced": 0, "error": f"{type(exc).__name__}"}
        prop.pop("value", None)
        return {"entry": entry, "moved": moved}

    @router.post("/proposals/approve-all")
    async def proposal_approve_all(request: Request):
        """Move all: every waiting proposal stored as proposed (page / memory finds moved)."""
        owner = _person(request)
        stored, moved, failed = [], 0, []
        for p in await _run(keyvault.list_proposals, owner):
            try:
                entry, prop = await asyncio.to_thread(keyvault.approve_proposal, owner, p["id"])
            except keyvault.VaultError as exc:
                failed.append({"id": p["id"], "name": p.get("name"), "error": str(exc)})
                continue
            stored.append(entry["name"])
            if (prop.get("source") or {}).get("type") in ("page", "memory"):
                try:
                    moved += int((await asyncio.to_thread(vault_guard.apply_move, owner, prop)).get("replaced") or 0)
                except Exception:
                    failed.append({"id": p["id"], "name": entry["name"], "error": "stored; the text was not replaced"})
            prop.pop("value", None)
        return {"stored": stored, "replaced": moved, "failed": failed}

    @router.post("/proposals/{pid}/deny")
    async def proposal_deny(request: Request, pid: str):
        owner = _person(request)
        await _waiting(owner, pid)
        prop = await _run(keyvault.deny_proposal, owner, pid)
        h = (prop.get("source") or {}).get("hash")
        if h:
            await _run(keyvault.mark_checked, owner, [h])
        return {"denied": prop.get("id")}


    @router.post("/scan")
    async def scan_start(request: Request):
        owner = _person(request)
        was_running = bool((vault_guard._SCANS.get(vault_guard._scan_key(owner)) or {}).get("running"))
        out = vault_guard.start_scan(owner)
        if not was_running and out.get("running"):
            from core.off_loop import spawn
            spawn(_follow_scan(owner), keep=_FOLLOWERS, name="keyvault-scan-status")
        return out

    async def _follow_scan(owner: str) -> None:
        """keys_scan record in Running from the scan's own counters (src/app/status.py in-memory jobs)."""
        from src.app import status
        from src.constants import KEYS_SCAN_FOLLOW_SECONDS, KEYS_SCAN_STATUS_LABEL
        key = status.job_start("keys_scan", vault_guard._scan_key(owner) or "local", owner,
                               title="Keys: find passwords", base=KEYS_SCAN_STATUS_LABEL, href="#open=vault")
        st: dict = {}
        shown = None
        try:
            while True:
                st = dict(vault_guard._SCANS.get(vault_guard._scan_key(owner)) or {})
                if not st.get("running"):
                    break
                now = (st.get("checked", 0), st.get("total", 0))
                if now != shown and now[1]:
                    shown = now
                    status.job_step(key, f"{now[0]} of {now[1]} checked", count=False)
                await asyncio.sleep(KEYS_SCAN_FOLLOW_SECONDS)
        finally:
            if st.get("error"):
                status.job_end(key, "failed", st["error"])
            else:
                status.job_end(key, "done", f"{st.get('checked', 0)} checked, {st.get('found', 0)} found"
                               if st else "")

    @router.get("/scan")
    async def scan_status(request: Request):
        owner = _person(request)
        return vault_guard.scan_status(owner)

    return router
