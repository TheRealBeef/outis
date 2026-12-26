""""Improve this automation" and Compare.

Improve: the Utility model rewrites an automation's instructions into a clear spec (goal, inputs, output
format, what counts as nothing to report). The text comes back as a proposal only: the client shows the diff
and the user applies it through the normal update (``version_source`` improve, ``base_version``) or drops it.
Nothing here writes the automation.

Compare: the current and a candidate instructions as two dry runs ("Test (no changes)": read-only tools,
nothing delivered, health untouched) on the same input (a past run's stored trigger data, or none), one after
the other (one run per automation at a time). The candidate run gets the text as a prompt override; the
automation itself is never changed.
"""
from __future__ import annotations

import asyncio
import json
import logging
import secrets
import time
import uuid
from typing import Any, Awaitable, Callable, Dict, List, Optional

logger = logging.getLogger(__name__)

model_call_factory: Optional[Callable[[Optional[str]], Callable[..., Awaitable[str]]]] = None

SPEC_PARTS = ("Goal", "Inputs", "Output format", "Nothing to report")


class ImproveError(Exception):
    def __init__(self, message: str, status: int = 400):
        super().__init__(message)
        self.status = status


def _model_call(owner: Optional[str]):
    if model_call_factory is not None:
        return model_call_factory(owner)
    from src.constants import AUTOMATION_QUALITY_CALL_TIMEOUT_SECONDS
    from src.models.side_call import role_call
    return role_call("utility", owner, background=False, timeout=AUTOMATION_QUALITY_CALL_TIMEOUT_SECONDS,
                     json_reply=True)


def _messages(automation) -> List[Dict[str, str]]:
    from src.automations import lessons
    system = (
        "Rewrite the instructions of a user's unattended automation into a clear spec for the model that runs "
        "it, in the instructions' language, with these short sections: Goal (what to find or do), Inputs "
        "(sources, accounts, lists, ids it uses), Output format (shape and length of the message sent with "
        "send_user), Nothing to report (what counts as nothing; then call set_delivery quiet). Keep every "
        "detail of the original (names, URLs, ids, numbers, times, conditions); add nothing the user did not "
        "ask for; no tool names except send_user and set_delivery. Accepted lessons are listed separately and "
        "stay separate: do not copy them in. If the instructions are already a clear spec, return them "
        'unchanged. JSON only: {"prompt": "...", "notes": ["what you changed, one short line each"]}.')
    parts = [f"Automation name: {automation.name}", f"Instructions:\n{automation.prompt or ''}"]
    extra = lessons.prompt_text(automation)
    if extra:
        parts.append(extra)
    return [{"role": "system", "content": system}, {"role": "user", "content": "\n\n".join(parts)}]


def _load(owner: Optional[str], automation_id: str):
    from core.database import Automation, SessionLocal
    with SessionLocal() as db:
        automation = db.query(Automation).filter(Automation.id == automation_id).first()
        if automation is None:
            raise ImproveError("Automation not found", 404)
        if owner and automation.owner != owner:
            raise ImproveError("Access denied", 403)
        if (automation.automation_type or "llm") != "llm":
            raise ImproveError("Improve works for prompt automations")
        if not str(automation.prompt or "").strip():
            raise ImproveError("This automation has no instructions to improve")
        db.expunge(automation)
        return automation


async def propose(owner: Optional[str], automation_id: str) -> Dict[str, Any]:
    """{before, after, notes, lost, unchanged, base_version}: a proposal, never applied."""
    from src.constants import AUTOMATION_IMPROVE_ANSWER_TOKENS
    from src.models.reply_json import reply_json
    from src.automations.review_updates import lost_details
    automation = await asyncio.to_thread(_load, owner, automation_id)
    try:
        raw = await _model_call(automation.owner)(_messages(automation), AUTOMATION_IMPROVE_ANSWER_TOKENS)
    except asyncio.CancelledError:
        raise
    except Exception as exc:
        logger.warning("improve call failed: %s", exc)
        raise ImproveError("The model call failed; try again.", 502)
    value = reply_json(raw)
    text = value.get("prompt") if isinstance(value, dict) else None
    if not isinstance(text, str) or not text.strip():
        raise ImproveError("The model gave no usable rewrite; try again.", 502)
    before = str(automation.prompt or "")
    after = text.strip()
    notes = [str(n)[:200] for n in (value.get("notes") or []) if str(n).strip()][:8] \
        if isinstance(value.get("notes"), list) else []
    return {"before": before, "after": after, "notes": notes, "lost": lost_details(before, after, []),
            "unchanged": after == before.strip(), "base_version": getattr(automation, "version", None)}


_JOBS: Dict[str, Dict[str, Any]] = {}
_TASKS: set = set()


def _trim() -> None:
    from src.constants import AUTOMATION_COMPARE_JOBS_KEPT
    for key in sorted(_JOBS, key=lambda k: _JOBS[k]["created"])[:-AUTOMATION_COMPARE_JOBS_KEPT]:
        if _JOBS[key]["status"] != "running":
            _JOBS.pop(key, None)


def start_compare(scheduler, owner: Optional[str], automation_id: str, prompt: str,
                  replay: Optional[Dict[str, Any]] = None) -> Dict[str, Any]:
    """Two dry runs (current, candidate) in the background. Caller checked the automation."""
    import contextvars
    from core.off_loop import spawn
    if not str(prompt or "").strip():
        raise ImproveError("The new instructions are empty")
    for job in _JOBS.values():
        if job["automation_id"] == automation_id and job["status"] == "running":
            raise ImproveError("A compare of this automation is already running", 409)
    job = {"id": "cmp_" + secrets.token_hex(6), "owner": owner or "", "automation_id": automation_id,
           "status": "running", "created": time.time(), "replay_of": (replay or {}).get("run_id"),
           "runs": {"current": str(uuid.uuid4()), "candidate": str(uuid.uuid4())}, "error": ""}
    _JOBS[job["id"]] = job
    _trim()
    spawn(_run(scheduler, job, str(prompt), replay), keep=_TASKS, context=contextvars.Context())
    return public(job)


async def _start_side(scheduler, job: Dict[str, Any], side: str, prompt: Optional[str],
                      replay: Optional[Dict[str, Any]]) -> bool:
    from src.constants import AUTOMATION_COMPARE_START_WAIT_SECONDS
    deadline = time.monotonic() + AUTOMATION_COMPARE_START_WAIT_SECONDS
    while True:
        started = await scheduler.run_automation_now(
            job["automation_id"], source="manual", dry_run=True, replay=replay, run_id=job["runs"][side],
            prompt=prompt, compare={"id": job["id"], "side": side})
        if started:
            return True
        if time.monotonic() > deadline:
            return False
        await asyncio.sleep(2)


async def _wait_done(job: Dict[str, Any], run_id: str) -> None:
    from core.database import AutomationRun, SessionLocal

    def _done() -> bool:
        with SessionLocal() as db:
            row = db.query(AutomationRun.status, AutomationRun.finished_at).filter(AutomationRun.id == run_id).first()
            return row is not None and row[1] is not None and row[0] not in ("running", "queued")
    while not await asyncio.to_thread(_done):
        if job["status"] == "cancelled":
            return
        await asyncio.sleep(1.5)


async def _run(scheduler, job: Dict[str, Any], prompt: str, replay: Optional[Dict[str, Any]]) -> None:
    try:
        for side, text in (("current", None), ("candidate", prompt)):
            if not await _start_side(scheduler, job, side, text, replay):
                job["status"], job["error"] = "failed", "The automation stayed busy; try the compare again."
                return
            await _wait_done(job, job["runs"][side])
        job["status"] = "done"
    except asyncio.CancelledError:
        job["status"] = "cancelled"
        raise
    except Exception:
        logger.warning("compare failed", exc_info=True)
        job["status"], job["error"] = "failed", "The compare stopped on an error."


def _run_view(run) -> Optional[Dict[str, Any]]:
    if run is None:
        return None
    try:
        details = json.loads(run.details) if run.details else {}
    except (TypeError, ValueError):
        details = {}
    return {"id": run.id, "status": run.status, "result": run.result or "", "error": run.error or "",
            "messages": details.get("messages") or [], "finished": run.finished_at is not None,
            "delivery_status": run.delivery_status or ""}


def get_compare(owner: Optional[str], job_id: str) -> Optional[Dict[str, Any]]:
    job = _JOBS.get(str(job_id or ""))
    if job is None or job["owner"] != (owner or ""):
        return None
    from core.database import AutomationRun, SessionLocal
    with SessionLocal() as db:
        rows = {r.id: r for r in db.query(AutomationRun).filter(AutomationRun.id.in_(list(job["runs"].values())))}
        out = public(job)
        out["current"] = _run_view(rows.get(job["runs"]["current"]))
        out["candidate"] = _run_view(rows.get(job["runs"]["candidate"]))
    return out


def public(job: Dict[str, Any]) -> Dict[str, Any]:
    return {"compare_id": job["id"], "automation_id": job["automation_id"], "status": job["status"],
            "runs": dict(job["runs"]), "replay_of": job.get("replay_of"), "error": job.get("error") or ""}
