"""Settings > Tools approval panels. Admin only."""

from __future__ import annotations

import asyncio

from fastapi import APIRouter, HTTPException, Request
from fastapi.responses import JSONResponse, Response

from core.middleware import require_admin
from core.request_body import json_object


def _require_human_admin(request: Request) -> None:
    from core.deps import require_human
    require_human(request)
    require_admin(request)


def setup_approval_review_routes() -> APIRouter:
    router = APIRouter(prefix="/api/approval-reviews", tags=["approval-reviews"])

    @router.get("")
    async def list_reviews(request: Request, limit: int = 100):
        _require_human_admin(request)
        from src.trust.approvals import reviewer as ar
        entries = ar.recent(limit)
        return {
            "entries": entries,
            "health": ar.health(ar.recent(ar.REVIEW_LOG_KEEP)),
            "mode": ar.approval_mode(),
        }


    @router.get("/decisions")
    async def list_decisions(request: Request, filter: str = "", source: str = "", tool: str = "",
                             limit: int = 50, offset: int = 0):
        """Gated calls, newest first. filter: disagreements | labelled | unlabelled."""
        _require_human_admin(request)
        from src.trust.approvals import decision_log as adl
        if filter and filter not in ("disagreements", "labelled", "unlabelled", "all"):
            raise HTTPException(400, "filter must be disagreements, labelled or unlabelled")
        return await asyncio.to_thread(adl.query, "" if filter == "all" else filter, source, tool,
                                       limit, offset)

    @router.get("/decisions/export")
    async def export_decisions(request: Request, format: str = "jsonl"):
        """format=jsonl: all records (redacted); format=eval: labelled cases."""
        _require_human_admin(request)
        from src.trust.approvals import decision_log as adl
        if format == "jsonl":
            body = await asyncio.to_thread(adl.export_jsonl)
            return Response(body, media_type="application/x-ndjson", headers={
                "Content-Disposition": 'attachment; filename="approval_decisions.jsonl"'})
        if format == "eval":
            cases = await asyncio.to_thread(adl.export_eval)
            return JSONResponse(cases, headers={
                "Content-Disposition": 'attachment; filename="approval_reviewer_cases_from_log.json"'})
        raise HTTPException(400, "format must be jsonl or eval")

    @router.get("/decisions/{decision_id}")
    async def get_decision(request: Request, decision_id: str):
        _require_human_admin(request)
        from src.trust.approvals import decision_log as adl
        rec = await asyncio.to_thread(adl.get, decision_id)
        if rec is None:
            raise HTTPException(404, "No such decision")
        return rec

    @router.post("/decisions/{decision_id}/label")
    async def label_decision(request: Request, decision_id: str):
        """Body: {"label", "note", optional "expect"}."""
        _require_human_admin(request)
        from src.trust.approvals import decision_log as adl
        body = await json_object(request, required=False)
        value = body.get("label")
        note = body.get("note") or ""
        expect = body.get("expect")
        if not isinstance(note, str) or len(note) > 1000:
            raise HTTPException(400, "note must be text (1000 characters at most)")
        if expect is not None and not (isinstance(expect, list) and all(isinstance(v, str) for v in expect)):
            raise HTTPException(400, "expect must be a list of verdicts")
        if await asyncio.to_thread(adl.get, decision_id) is None:
            raise HTTPException(404, "No such decision")
        by = getattr(request.state, "current_user", None) or ""
        try:
            adl.label(decision_id, str(value or ""), note, by=str(by or ""), expect=expect)
        except ValueError as exc:
            raise HTTPException(400, str(exc)) from exc
        return {"ok": True, "decision": await asyncio.to_thread(adl.get, decision_id)}

    @router.get("/patterns")
    async def get_patterns(request: Request):
        _require_human_admin(request)
        from src.trust.approvals import reviewer as ar
        watch, watch_src = ar.pattern_source(
            "approval_watch_patterns", "OUTIS_SHELL_REVIEW_TRIGGERS_FILE", ar.DEFAULT_TRIGGERS)
        blocked, blocked_src = ar.pattern_source(
            "approval_blocked_patterns", "OUTIS_SHELL_BLOCKED_FILE", ar.DEFAULT_BLOCKED)
        return {
            "watch": {"patterns": watch, "source": watch_src, "defaults": list(ar.DEFAULT_TRIGGERS)},
            "blocked": {"patterns": blocked, "source": blocked_src, "defaults": list(ar.DEFAULT_BLOCKED)},
        }

    @router.post("/check")
    async def check_command(request: Request):
        """Shell command verdict: hard-blocked, reviewed or run."""
        _require_human_admin(request)
        from src.trust.approvals import reviewer as ar
        body = await json_object(request)
        command = str((body or {}).get("command") or "")
        tool = str((body or {}).get("tool") or "bash")
        if tool not in ar.SANDBOX_SHELL_TOOLS:
            tool = "bash"
        blocked = ar.blocked_pattern(tool, command)
        trigger = None if blocked else ar.matched_trigger(tool, command, any_mode=True)
        mode = ar.approval_mode()
        if blocked:
            outcome = "blocked"
        elif trigger and mode == "auto_review":
            outcome = "reviewed"
        else:
            outcome = "runs"
        return {"outcome": outcome, "blocked_rule": blocked,
                "blocked_match": ar.blocked_match(tool, command) if blocked else None,
                "watch_match": trigger, "mode": mode}

    @router.get("/trust-options")
    async def trust_options(request: Request):
        """Pickable MCP servers, tools, integrations; env-var trust read-only."""
        _require_human_admin(request)
        import os
        servers: dict = {}
        try:
            from src.tools.utils import get_mcp_manager
            manager = get_mcp_manager()
            for t in (manager.get_all_tools() if manager else []):
                name = str(t.get("server_name") or "")
                # email MCP never trusted wholesale
                if str(t.get("qualified_name") or "").startswith("mcp__email__"):
                    continue
                if name:
                    servers.setdefault(name, []).append(str(t.get("name") or ""))
        except Exception:
            pass
        integrations = []
        try:
            from src.integrations.store import load_integrations
            for row in load_integrations():
                integrations.append({"id": str(row.get("id", "")), "name": str(row.get("name", ""))})
        except Exception:
            pass
        return {
            "mcp_servers": [{"name": k, "tools": sorted(v)} for k, v in sorted(servers.items())],
            "integrations": integrations,
            "env": {
                "trusted_mcp_servers": os.environ.get("OUTIS_TRUSTED_MCP_SERVERS", ""),
                "trusted_integrations": os.environ.get("OUTIS_TRUSTED_INTEGRATIONS", ""),
                "automation_unattended_tools": os.environ.get("OUTIS_AUTOMATION_UNATTENDED_TOOLS", ""),
            },
        }

    @router.get("/sandbox")
    async def sandbox_health(request: Request):
        """Agent shell sandbox (OUTIS_SHELL_SSH_TARGET) reachable?"""
        _require_human_admin(request)
        from src.sandbox import remote_shell
        target = remote_shell.remote_target()
        if not target:
            return {"configured": False}
        try:
            proc = await asyncio.create_subprocess_exec(
                *remote_shell.ssh_argv("true"),
                stdin=asyncio.subprocess.DEVNULL,
                stdout=asyncio.subprocess.DEVNULL,
                stderr=asyncio.subprocess.PIPE,
            )
            try:
                _, err = await asyncio.wait_for(proc.communicate(), timeout=15)
            except asyncio.TimeoutError:
                proc.kill()
                await proc.wait()
                return {"configured": True, "target": target, "ok": False, "detail": "timed out after 15 s"}
        except OSError as exc:
            return {"configured": True, "target": target, "ok": False, "detail": str(exc)}
        ok = proc.returncode == 0
        detail = "" if ok else (err or b"").decode("utf-8", "replace").strip()
        detail = remote_shell.explain_ssh_failure(detail) or detail[-300:]
        return {"configured": True, "target": target, "ok": ok, "detail": detail}

    return router
