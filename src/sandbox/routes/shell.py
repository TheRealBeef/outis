"""Sandboxed code-run endpoint, admin only."""

import logging
import os
import secrets
import shlex
import sys
from typing import Dict, Any
from core.deps import _auth_disabled

from fastapi import APIRouter, Request, HTTPException
from pydantic import BaseModel


def _require_admin(request: Request):
    """Admin only; else RCE after signup."""
    # tool auth never admin; auth off = loopback only
    from core.deps import require_human
    require_human(request, message="Internal shell execution requires a dedicated resource-bound producer")
    if _auth_disabled():
        from core.deps import is_direct_loopback_request
        if is_direct_loopback_request(request):
            return
        raise HTTPException(403, "Anonymous native process control has no resource authority")
    auth_manager = getattr(request.app.state, "auth_manager", None)
    if not auth_manager:
        raise HTTPException(403, "Native process control requires authenticated administration")
    user = getattr(request.state, "current_user", None)
    if not user or user == "api":
        raise HTTPException(403, "Admin only")
    if not auth_manager.is_admin(user):
        raise HTTPException(403, "Admin only")


def _reject_cross_site(request: Request):
    """Block cross-site browser navigations."""
    if request.headers.get("sec-fetch-site") == "cross-site":
        raise HTTPException(403, "Cross-site request rejected")


logger = logging.getLogger(__name__)

EXEC_TIMEOUT = 30
MAX_OUTPUT = 200_000


class ShellExecRequest(BaseModel):
    command: str = ""
    timeout: int | None = None
    code: str | None = None
    language: str | None = None
    cwd: str | None = None
    track_cwd: bool = False


def _wrap_cwd(code: str, cwd: str | None, track: bool) -> tuple[str, str]:
    """Bash ``code`` run in ``cwd``; with ``track`` a trailer prints a nonce + final $PWD. (code, nonce)."""
    nonce = secrets.token_hex(8) if track else ""
    head = f"cd -- {shlex.quote(cwd)} || exit 1\n" if cwd else ""
    tail = f"\nody_rc=$?; printf '\\n%s%s' {nonce} \"$PWD\"; exit $ody_rc\n" if track else ""
    return head + code + tail, nonce


def _take_cwd(result: Dict[str, Any], nonce: str) -> Dict[str, Any]:
    """Strip the trailer from stdout into ``cwd`` (None when the run never reached it)."""
    out = result.get("stdout") or ""
    mark = "\n" + nonce
    at = out.rfind(mark)
    result["cwd"] = None
    if at >= 0:
        result["cwd"] = out[at + len(mark):].split("\n", 1)[0] or None
        result["stdout"] = out[:at]
    return result


# Agent shell sandbox (SSH container or bwrap), else refuse.
RUN_LANGUAGES = {
    "python": "python", "py": "python",
    "bash": "bash", "sh": "bash", "shell": "bash", "zsh": "bash",
}
NO_SANDBOX_ERROR = (
    "Run is unavailable: no sandbox. Set OUTIS_SHELL_SSH_TARGET to the sandbox "
    "container, or install bubblewrap (bwrap) with unprivileged user namespaces. "
    "Code is never run unsandboxed in the app."
)


def _run_result(stdout: str, stderr: str, exit_code: int, sandbox: str) -> Dict[str, Any]:
    return {"stdout": (stdout or "")[:MAX_OUTPUT], "stderr": (stderr or "")[:MAX_OUTPUT],
            "exit_code": exit_code, "sandbox": sandbox}


async def _run_code_sandboxed(code: str, tool: str, timeout: int, owner: str) -> Dict[str, Any]:
    """Run ``code`` with ``tool`` (bash/python) in agent sandbox."""
    from src.sandbox import containment
    from src.tools.impl.subprocess_tools import SUDO_PATTERN, _owned_spec
    from src.sandbox.remote_shell import remote_target, run_remote

    from src.trust.approvals.reviewer import blocked_match

    hit = blocked_match(tool, code)
    if hit:
        return _run_result("", f"Blocked by a hard-block rule (Settings > Agent Tools > Approval rules): {hit}", 1, "")
    if tool == "bash" and SUDO_PATTERN.search(code):
        return _run_result("", "sudo/privilege escalation is unavailable in the sandbox", 1, "")
    if remote_target():
        result = await run_remote(code, tool=tool, timeout=timeout)
        output = result.get("output") or ""
        if output == "(no output)":
            output = ""
        return _run_result(output, result.get("error") or "", int(result.get("exit_code") or 0),
                           remote_target())

    from src.constants import AGENT_WORKSPACE_DIR
    workspace = os.path.realpath(AGENT_WORKSPACE_DIR)
    try:
        os.makedirs(workspace, exist_ok=True)
    except OSError as exc:
        return _run_result("", f"Run is unavailable: workspace not writable: {exc}", 1, "")
    spec = _owned_spec(workspace, None, timeout)
    if not containment.probe(spec).contained:
        return _run_result("", NO_SANDBOX_ERROR, 1, "")
    if tool == "python":
        command = [sys.executable or "python3", "-I", "-c", code]
    else:
        command = ["bash", "--noprofile", "--norc", "-c", code]
    try:
        grant = containment.acquire(spec, owner=f"code-runner:{owner}")
        if not grant.contained:
            containment.release(grant, grace_s=0)
            return _run_result("", NO_SANDBOX_ERROR, 1, "")
        result = await containment.run(grant, command, argv=True)
    except containment.ContainmentUnavailable:
        return _run_result("", NO_SANDBOX_ERROR, 1, "")
    except (OSError, RuntimeError, ValueError) as exc:
        return _run_result("", f"Run failed: {exc}", 1, "")
    if result.timed_out:
        return _run_result(result.stdout, (result.stderr + "\n" if result.stderr else "")
                           + f"Command timed out after {timeout}s", -1, grant.mechanism)
    stdout = result.stdout + ("\n[output truncated]" if result.output_truncated else "")
    return _run_result(stdout, result.stderr,
                       result.exit_code if result.exit_code is not None else 1, grant.mechanism)


def setup_shell_routes() -> APIRouter:
    router = APIRouter(tags=["shell"])

    @router.post("/api/shell/exec")
    async def shell_exec(request: Request, req: ShellExecRequest) -> Dict[str, Any]:
        """Run code in agent sandbox, never app container. Admin only."""
        _require_admin(request)
        if req.code is not None or req.language is not None:
            code = req.code or ""
            tool = RUN_LANGUAGES.get((req.language or "").strip().lower())
            if tool is None:
                return {"stdout": "", "stderr": f"Unsupported language: {req.language}", "exit_code": 1}
        else:
            code, tool = req.command, "bash"
        if not code.strip():
            return {"stdout": "", "stderr": "No command provided", "exit_code": 1}
        timeout = req.timeout if req.timeout and 0 < req.timeout < EXEC_TIMEOUT else EXEC_TIMEOUT
        logger.info("User code run requested: tool=%s length=%d", tool, len(code))
        user = getattr(request.state, "current_user", None) or "local"
        cwd = (req.cwd or "").strip() or None
        if tool != "bash" or not (cwd or req.track_cwd):
            return await _run_code_sandboxed(code, tool, timeout, str(user))
        wrapped, nonce = _wrap_cwd(code, cwd, req.track_cwd)
        result = await _run_code_sandboxed(wrapped, tool, timeout, str(user))
        return _take_cwd(result, nonce) if req.track_cwd else result

    return router
