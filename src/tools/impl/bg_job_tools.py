"""Agent tool: list/read/kill ``#!bg`` jobs, scoped to launching chat."""

import asyncio
import time
from typing import Any, Dict, List

from src.tools.utils import invalid_args, tool_args, tool_text

_LIST_ACTIONS = {"list", "ls", "jobs"}
_OUTPUT_ACTIONS = {"output", "get", "read", "tail", "status", "show"}
_KILL_ACTIONS = {"kill", "stop", "cancel", "terminate"}


def _age(rec: Dict[str, Any]) -> str:
    start = rec.get("started_at")
    if not start:
        return "?"
    secs = int(time.time() - start)
    if secs < 60:
        return f"{secs}s"
    if secs < 3600:
        return f"{secs // 60}m"
    return f"{secs // 3600}h{(secs % 3600) // 60}m"


def _status_label(rec: Dict[str, Any]) -> str:
    status = rec.get("status", "?")
    if rec.get("killed"):
        return "killed"
    if rec.get("timed_out"):
        return "timed out"
    if rec.get("died"):
        return "died"
    if status in ("done", "failed"):
        return f"{status} (exit {rec.get('exit_code')})"
    return status


def job_lifecycle_facts(rec: Dict[str, Any]) -> Dict[str, Any]:
    """Typed lifecycle facts. Execution evidence only, not effect."""
    code = rec.get("exit_code")
    return {"status": rec.get("status") if rec.get("status") in {"running", "done", "failed"} else "unknown",
            "exit_code": code if type(code) is int else None,
            "timed_out": rec.get("timed_out") is True, "killed": rec.get("killed") is True,
            "died": rec.get("died") is True}


def _wait_seconds(raw: Any) -> int:
    """``wait`` arg as whole seconds in 0..JOB_STATUS_WAIT_MAX_SECONDS (bad value = 0)."""
    from src.constants import JOB_STATUS_WAIT_MAX_SECONDS
    try:
        secs = int(float(raw or 0))
    except (TypeError, ValueError):
        return 0
    return max(0, min(secs, JOB_STATUS_WAIT_MAX_SECONDS))


def _row(rec: Dict[str, Any]) -> str:
    cmd = (rec.get("command") or "").strip().splitlines()[0][:80]
    return f"[{rec.get('id')}] {_status_label(rec)} | {_age(rec)} | {cmd}"


class ManageBgJobsTool:
    async def execute(self, content: str, ctx: dict) -> dict:
        from src.sandbox import bg_jobs

        session_id = ctx.get("session_id")
        raw = tool_text(content)
        try:
            args = tool_args(raw)
        except ValueError:
            args = {}
        action = str(args.get("action", "list")).strip().lower()
        job_id = str(args.get("job_id") or args.get("id") or "").strip()

        if not session_id:
            return {"error": "manage_bg_jobs: no active chat session; background jobs are scoped to a chat.", "exit_code": 1}

        from src.tools.runtime.process_resources import (
            active_process_operation, expected_job, require_process_admission,
        )
        from src.tools.runtime.resources import ResourceIdentityError
        bound = active_process_operation()
        if bound is None or (bound.owner, bound.thread_id) != (str(ctx.get("owner") or "").strip().casefold(), session_id):
            return {"error": "manage_bg_jobs: no exact server resource binding", "exit_code": 1,
                    "blocked": True, "failure_kind": "resource_identity_denied"}
        from src.tools.runtime.authority import ExactOperation
        if bound.operation != ExactOperation.normalize("manage_bg_jobs", raw or "{}"):
            return {"error": "Job operation changed at producer entry", "exit_code": 1, "blocked": True}
        require_process_admission(bound)

        if action in _LIST_ACTIONS:
            bound.validate()
            jobs: List[Dict[str, Any]] = [bg_jobs.peek(j.job_id) for j in bound.jobs]
            if not jobs:
                return {"output": "No background jobs in this chat.", "exit_code": 0}
            jobs.sort(key=lambda r: r.get("started_at") or 0, reverse=True)
            lines = "\n".join(_row(r) for r in jobs)
            return {"output": f"{len(jobs)} background job(s):\n{lines}", "exit_code": 0}

        if action in _OUTPUT_ACTIONS or action in _KILL_ACTIONS:
            if not job_id:
                return invalid_args(f"manage_bg_jobs: action '{action}' requires a job_id (see action='list').")
            try:
                resource = expected_job(job_id, action=action)
                rec = bg_jobs.get(job_id, expected=resource)
            except (ResourceIdentityError, OSError, ValueError) as error:
                return {"error": str(error), "exit_code": 1, "blocked": True, "failure_kind": "resource_identity_denied"}
            if rec is None or rec.get("session_id") != session_id:
                return {"error": f"manage_bg_jobs: no background job '{job_id}' in this chat.", "exit_code": 1}

            if action in _KILL_ACTIONS:
                if rec.get("status") != "running":
                    return {"output": f"Job `{job_id}` already {_status_label(rec)}; nothing to kill.", "exit_code": 0,
                            "job": job_lifecycle_facts(rec)}
                killed = bg_jobs.kill(job_id, expected=resource)
                if not killed or not killed.get("killed"):
                    return {"error": f"Could not verify termination of background job `{job_id}`.",
                            "exit_code": 1, "teardown": (killed or {}).get("teardown")}
                return {"output": f"Killed background job `{job_id}` ({(killed or {}).get('command', '').splitlines()[0][:80]}).", "exit_code": 0,
                        "job": job_lifecycle_facts(killed)}

            waited = ""
            wait = _wait_seconds(args.get("wait"))
            if wait and rec.get("status") == "running":
                from src.constants import JOB_STATUS_WAIT_POLL_SECONDS
                loop = asyncio.get_running_loop()
                t0 = loop.time()
                while rec.get("status") == "running" and loop.time() - t0 < wait:
                    await asyncio.sleep(JOB_STATUS_WAIT_POLL_SECONDS)
                    try:
                        rec = await asyncio.to_thread(bg_jobs.get, job_id, expected=resource) or rec
                    except (ResourceIdentityError, OSError, ValueError):
                        break
                waited = (f"Waited {round(loop.time() - t0)} s "
                          f"({'ended' if rec.get('status') != 'running' else 'still running'}). ")
            out = rec.get("output") or "(no output yet)"
            return {
                "output": f"{waited}Job `{job_id}` [{_status_label(rec)}, {_age(rec)}]\nCommand: {rec.get('command')}\n\nOutput:\n{out}",
                "exit_code": 0,
                "job": job_lifecycle_facts(rec),
            }

        return invalid_args(f"manage_bg_jobs: unknown action '{action}'. Use list, output, or kill.")
