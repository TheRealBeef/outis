"""Settings > Integrations > Machines + Claude Code session buttons, online status, Wake-on-LAN, git state and
run actions.

Admin, browser or Outis app only: no agent loopback, no API tokens (``require_human``); unsafe
methods pass the cross-site gate like every /api route. No agent tool calls these.
"""
from __future__ import annotations

import asyncio
from typing import Any

from fastapi import APIRouter, HTTPException, Request

from core.middleware import require_admin
from core.request_body import json_object
from src.machines import gitstate, launcher, online, store


def _guard(request: Request) -> str:
    from core.deps import owner_of, require_human
    require_human(request, message="Machines are managed only by an admin in Settings.")
    require_admin(request)
    return owner_of(request, empty="") or ""


def _http(exc: Exception) -> HTTPException:
    if isinstance(exc, launcher.MachineError):
        detail: Any = {"message": str(exc), **exc.extra} if exc.extra else str(exc)
        return HTTPException(exc.status, detail)
    if isinstance(exc, online.WakeError):
        return HTTPException(exc.status, str(exc))
    return HTTPException(400, str(exc))


def _view(m: dict) -> dict:
    out = dict(m)
    out["host_keys"] = launcher.trusted_keys(m) if m["ssh_target"] else []
    return out


def setup_machines_routes() -> APIRouter:
    router = APIRouter(prefix="/api/machines", tags=["machines"])
    try:
        launcher.clear_key_tmp()
    except Exception:  # noqa: BLE001  # startup must not fail on cleanup
        pass

    @router.get("")
    async def list_machines(request: Request):
        _guard(request)
        rows = await asyncio.to_thread(store.all_machines)
        return {"machines": [_view(m) for m in rows]}

    @router.get("/status")
    async def machine_status(request: Request):
        """Online / offline / unknown per machine (TCP check of the SSH port, cached)."""
        _guard(request)
        return {"machines": await online.statuses()}

    @router.get("/projects/{pid}")
    async def project_machines(pid: str, request: Request, refresh: str = "never"):
        """A project's locations with machine status + git state, and the run actions living in them."""
        owner = _guard(request)
        if refresh not in ("never", "stale", "force"):
            raise HTTPException(400, "refresh is never, stale or force")
        from src.projects.code import CodeError
        from src.projects.store import ProjectError
        try:
            return await gitstate.project_view(owner, pid, refresh=refresh)
        except launcher.MachineError as exc:
            raise _http(exc)
        except (ProjectError, CodeError) as exc:
            raise HTTPException(exc.status, str(exc)) from None

    @router.post("")
    async def save_machine(request: Request):
        """Add or change one machine; body = row (+ ``replace`` = old name for a rename)."""
        _guard(request)
        body = await json_object(request)
        replace = body.pop("replace", None)
        try:
            row = await asyncio.to_thread(store.put, body, replace=replace)
        except ValueError as exc:
            raise _http(exc)
        for n in {row["name"], str(replace or "").lower()} - {""}:
            online.forget(n)
            gitstate.forget(n)
            gitstate.forget_list(n)
        return _view(row)

    @router.delete("/{name}")
    async def delete_machine(name: str, request: Request):
        _guard(request)
        if store.get(name) is None:
            raise HTTPException(404, f"No machine named {name}.")
        await asyncio.to_thread(launcher.forget_host_key, name)
        await asyncio.to_thread(store.remove, name)
        online.forget(name)
        gitstate.forget(name)
        gitstate.forget_list(name)
        return {"ok": True}

    @router.get("/{name}/host-key")
    async def scan_host_key(name: str, request: Request):
        """Scan only; the admin compares the fingerprint before trusting it."""
        _guard(request)
        try:
            return await launcher.scan_host_key(name)
        except launcher.MachineError as exc:
            raise _http(exc)

    @router.post("/{name}/host-key")
    async def trust_host_key(name: str, request: Request):
        _guard(request)
        body = await json_object(request)
        fps = body.get("fingerprints")
        if not isinstance(fps, list):
            raise HTTPException(400, "fingerprints must be a list")
        try:
            return await asyncio.to_thread(launcher.trust_host_key, name, fps)
        except launcher.MachineError as exc:
            raise _http(exc)

    @router.delete("/{name}/host-key")
    async def forget_host_key(name: str, request: Request):
        _guard(request)
        try:
            return await asyncio.to_thread(launcher.forget_host_key, name)
        except launcher.MachineError as exc:
            raise _http(exc)

    @router.get("/{name}/sessions")
    async def list_sessions(name: str, request: Request):
        """Guard ``list``: sessions in the PC file + running; doubles as the connection test."""
        owner = _guard(request)
        try:
            return await launcher.call(owner, name, "list")
        except launcher.MachineError as exc:
            raise _http(exc)

    @router.get("/{name}/sessions/{session}")
    async def session_status(name: str, session: str, request: Request):
        owner = _guard(request)
        try:
            return await launcher.call(owner, name, "status", session)
        except launcher.MachineError as exc:
            raise _http(exc)

    async def _verb(name: str, session: str, request: Request, verb: str):
        owner = _guard(request)
        body = await json_object(request) if verb == "put" else None
        try:
            return await launcher.call(owner, name, verb, session, body)
        except launcher.MachineError as exc:
            raise _http(exc)

    @router.post("/{name}/sessions/{session}/start")
    async def start_session(name: str, session: str, request: Request):
        return await _verb(name, session, request, "start")

    @router.post("/{name}/sessions/{session}/stop")
    async def stop_session(name: str, session: str, request: Request):
        return await _verb(name, session, request, "stop")

    @router.post("/{name}/sessions/{session}/push")
    async def push_session(name: str, session: str, request: Request):
        """Body {cwd, commands}: the location's stored Claude Code commands (guard ``put``)."""
        return await _verb(name, session, request, "put")

    @router.post("/{name}/wake")
    async def wake_machine(name: str, request: Request):
        """Wake-on-LAN magic packet (button only)."""
        _guard(request)
        try:
            return await online.wake(name)
        except online.WakeError as exc:
            raise _http(exc)

    @router.get("/{name}/git")
    async def machine_git(name: str, request: Request, refresh: str = "stale"):
        """Git state of the repos on this machine (guard ``git-state`` or the Run on host SSH)."""
        owner = _guard(request)
        if refresh not in ("never", "stale", "force"):
            raise HTTPException(400, "refresh is never, stale or force")
        try:
            return await gitstate.machine_repos(owner, name, refresh=refresh)
        except launcher.MachineError as exc:
            raise _http(exc)

    @router.get("/{name}/actions")
    async def list_actions(name: str, request: Request):
        """Run actions stored in the PC file (guard ``list``)."""
        owner = _guard(request)
        try:
            reply = await gitstate.guard_list(owner, name, fresh=True)
        except launcher.MachineError as exc:
            raise _http(exc)
        return {"machine": reply.get("machine"), "actions": gitstate.actions_of(reply),
                "allow_push": reply.get("allow_push") is True,
                "allow_action_push": reply.get("allow_action_push") is True,
                "allow_git_state": reply.get("allow_git_state") is True}

    async def _action(name: str, action: str, request: Request, verb: str):
        owner = _guard(request)
        body = await json_object(request) if verb == "put-action" else None
        try:
            out = await launcher.call(owner, name, verb, action, body)
        except launcher.MachineError as exc:
            raise _http(exc)
        finally:
            gitstate.forget_list(name)
        return out

    @router.post("/{name}/actions/{action}/run")
    async def run_action(name: str, action: str, request: Request):
        return await _action(name, action, request, "run")

    @router.post("/{name}/actions/{action}/stop")
    async def stop_action(name: str, action: str, request: Request):
        return await _action(name, action, request, "stop-run")

    @router.post("/{name}/actions/{action}/push")
    async def push_action(name: str, action: str, request: Request):
        """Body {cwd, commands, mode, timeout}: saved as that action on the PC (needs allow_action_push there)."""
        return await _action(name, action, request, "put-action")

    return router
