"""Detached background jobs for agent `bash`.

Restart-safe (exit-code file, not PID); follow-up idempotent; timeout still follows up.
"""

from __future__ import annotations

import json
import os
import sys
import subprocess
import time
import uuid
from pathlib import Path
from typing import Any, Dict, List, Optional

from core import private_chats, private_files
from core.atomic_io import store_transaction
from core.platform_compat import detached_popen_kwargs, pid_alive

from src.sandbox import process_lifecycle, process_ownership
from src.constants import BG_JOBS_DIR, BG_JOBS_FILE, TOOL_OUTPUT_CAPTURE_CHARS

_JOBS_DIR = Path(BG_JOBS_DIR)
_STORE = Path(BG_JOBS_FILE)

DEFAULT_MAX_RUNTIME_S = 3600
_LOG_READ_CHARS = TOOL_OUTPUT_CAPTURE_CHARS
_RETENTION_S = 3600
_LIVE_PROCS: dict[int, subprocess.Popen] = {}
_PRIVATE_COMMANDS: Dict[str, tuple] = {}  # incognito chats' jobs: id -> (chat, command), not in the store


def _status_ping(recs) -> None:
    """Job started / ended -> ``status`` ping for its chat (record ``bg_job``)."""
    from core import hooks
    for sid in {str(r.get("session_id") or "") for r in recs if isinstance(r, dict)} - {""}:
        hooks.run("status.changed", None, session_id=sid, what="bg_job")


def _load() -> Dict[str, Dict[str, Any]]:
    from core.json_store import read_json
    data = read_json(_STORE, dict, on_corrupt="default")
    jobs = {str(job_id): rec for job_id, rec in data.items() if isinstance(rec, dict)}
    for job_id in jobs.keys() & _PRIVATE_COMMANDS.keys():
        jobs[job_id]["command"] = _PRIVATE_COMMANDS[job_id][1]
    return jobs


def _save(jobs: Dict[str, Dict[str, Any]]) -> None:
    from core.json_store import write_json
    out = {}
    for job_id, rec in jobs.items():
        if private_chats.has(rec.get("session_id")) and rec.get("command"):
            _PRIVATE_COMMANDS[job_id] = (str(rec["session_id"]), rec["command"])
            rec = {**rec, "command": ""}
        out[job_id] = rec
    for job_id in _PRIVATE_COMMANDS.keys() - out.keys():
        _PRIVATE_COMMANDS.pop(job_id, None)
    write_json(_STORE, out, indent=2)


def forget_private(session_id: str) -> None:
    for job_id in [j for j, (sid, _c) in list(_PRIVATE_COMMANDS.items()) if sid == str(session_id)]:
        _PRIVATE_COMMANDS.pop(job_id, None)


def _pid_alive(pid: Optional[int]) -> bool:
    return pid_alive(pid)


@store_transaction(lambda: _STORE)
def launch(command: str, session_id: str, cwd: Optional[str] = None,
           max_runtime_s: int = DEFAULT_MAX_RUNTIME_S, env: Optional[dict] = None) -> Dict[str, Any]:
    """Launch `command` detached. Returns job record (status='running')."""
    from src.tools.runtime.process_resources import (
        require_launch, active_process_operation, publish_launch, launch_path, validate_launch_spec,
    )
    from src.tools.runtime.authority import active_request_authority, save_background_authority
    from src.tools.runtime.resources import ProcessResource, BackgroundJobResource
    from src.sandbox.process_lifecycle import ProcessIdentity
    cwd = cwd or os.getcwd()
    launch_resource = require_launch("bash", cwd=cwd)
    bound = active_process_operation()
    from src.tools.execution import _split_bg_marker
    marked, proposed = _split_bg_marker(bound.operation.input)
    if command != (proposed if marked else bound.operation.input).strip() or session_id != launch_resource.thread_id:
        raise ValueError("Background launch operation or session changed")
    authority = active_request_authority()
    if authority is None or (authority.owner, authority.request_id) != (launch_resource.owner, launch_resource.request_id):
        raise ValueError("Background launch authority changed")
    _JOBS_DIR.mkdir(parents=True, exist_ok=True)
    job_id = uuid.uuid4().hex[:12]
    text_dir = _JOBS_DIR  # of the script and its output
    if private_chats.private_work(session_id):
        in_memory = private_files.folder(session_id, "jobs")
        if in_memory is None:
            raise ValueError("A Nobody chat runs no background job here: there is no memory file system for its "
                             "output. Run the command in the foreground.")
        text_dir = Path(in_memory)
    log_path = text_dir / f"{job_id}.log"
    exit_path = _JOBS_DIR / f"{job_id}.exit"

    from src.sandbox import containment
    from src.tools.impl.subprocess_tools import _owned_spec, _replace_workspace_alias
    spec = _owned_spec(cwd or os.getcwd(), env, max_runtime_s)
    validate_launch_spec(launch_resource, spec)
    from src.sandbox.remote_shell import remote_target, background_wrapper
    remote = bool(remote_target())
    if remote:
        import dataclasses
        spec = dataclasses.replace(spec, required=frozenset({containment.WALL_CLOCK}))
    grant = containment.acquire(spec, owner=f"bg:{session_id}")
    bounded_command = command
    if containment.FILESYSTEM not in grant.enforced:
        bounded_command = _replace_workspace_alias(command, grant.workspace)
    if remote:
        bounded_command = background_wrapper(command, job_dir=text_dir, job_id=job_id,
                                             timeout=max_runtime_s)
    result_path = _JOBS_DIR / f"{job_id}.result.json"
    payload = {
        "store_path": str(containment._store_path().resolve()),
        "grant": {**grant.to_dict(), "owner": grant.owner},
        "spec": {
            "workspace": spec.workspace, "env": dict(spec.env), "wall_clock_s": spec.wall_clock_s,
            "required": sorted(spec.required), "network": spec.network,
            "readonly_extra": list(spec.readonly_extra), "writable_extra": list(spec.writable_extra),
            "max_output_bytes": spec.max_output_bytes,
        },
        "command": bounded_command, "log_path": str(log_path.resolve()),
        "sandbox_job": remote,
        "result_path": str(result_path.resolve()), "exit_path": str(exit_path.resolve()),
    }
    try:
        with open(log_path, "ab") as bootstrap_log:
            proc = subprocess.Popen(
                [sys.executable, str(Path(containment.__file__).with_name("containment_worker.py"))],
                stdin=subprocess.PIPE, stdout=subprocess.DEVNULL, stderr=bootstrap_log,
                cwd=str(Path(containment.__file__).resolve().parents[2]),
                **detached_popen_kwargs(),
            )
    except BaseException:
        containment.release(grant, grace_s=0)
        raise

    rec = {
        "id": job_id,
        "session_id": session_id,
        "command": command,
        "status": "running",
        "pid": proc.pid,
        "started_at": time.time(),
        "ended_at": None,
        "exit_code": None,
        "max_runtime_s": max_runtime_s,
        "followed_up": False,
        "log_path": str(log_path),
        "exit_path": str(exit_path),
        "result_path": str(result_path),
        "containment_id": grant.id,
        "containment": {**grant.to_dict(), "contained": False, "enforced": [], "pending": True, "executed": False},
        "pgid": None if os.name == "nt" else proc.pid,
        "start_token": process_ownership.capture(proc.pid)["start_token"],
    }
    try:
        supervisor = ProcessResource("native:bg_jobs", launch_resource.owner, launch_resource.request_id,
            launch_resource.thread_id, ProcessIdentity(proc.pid, rec["start_token"], rec["pgid"]),
            "supervisor", job_id, grant.id)
        supervisor.validate()
        resource = BackgroundJobResource("native:bg_jobs", job_id, launch_resource.generation,
            launch_resource.owner, launch_resource.request_id, launch_resource.thread_id, grant.id, (supervisor,))
        rec["resource_identity"] = resource.to_dict()
        rec["launch_resource"] = launch_resource.to_dict()
        containment._update_record(grant.id, lifetime="background", supervisor_pid=proc.pid,
                                   supervisor_token=rec["start_token"], launch_generation=resource.generation)
        jobs = _load()
        jobs[job_id] = rec
        _save(jobs)
        publish_launch(launch_resource, authority, grant.id, job=resource, processes=(supervisor,))
        save_background_authority(job_id, authority, resource=resource)
        payload.update(job_store=str(_STORE.resolve()), job_id=job_id,
                       launch_path=str(launch_path(resource.generation)),
                       authority_path=str(_JOBS_DIR / (job_id + ".authority.json")),
                       resource_identity=resource.to_dict(), launch_resource=launch_resource.to_dict())
        proc.stdin.write(json.dumps(payload).encode("utf-8"))
        proc.stdin.close()
    except BaseException:
        if proc.stdin is not None and not proc.stdin.closed:
            proc.stdin.close()
        process_lifecycle.terminate_tree(proc.pid, start_token=rec["start_token"], pgid=rec["pgid"], require_identity=True)
        proc.wait(timeout=5)
        containment.release(grant, grace_s=0)
        raise
    _LIVE_PROCS[proc.pid] = proc
    try:
        from src.sandbox import bg_monitor
        bg_monitor.kick()
    except Exception:
        pass
    _status_ping([rec])
    return rec


def _read_log(path: str) -> str:
    """Log text; beyond _LOG_READ_CHARS bytes head + tail, middle not loaded."""
    with open(path, "rb") as fh:
        size = os.fstat(fh.fileno()).st_size
        if size <= _LOG_READ_CHARS:
            return fh.read().decode("utf-8", errors="replace")
        half = _LOG_READ_CHARS // 2
        head = fh.read(half).decode("utf-8", errors="replace")
        fh.seek(size - half)
        tail = fh.read(half).decode("utf-8", errors="replace")
    return head + f"\n…[{size - 2 * half} bytes of the log not read]…\n" + tail


def _owner_of(rec: Dict[str, Any]) -> Optional[str]:
    launch = rec.get("launch_resource")
    return launch.get("owner") if isinstance(launch, dict) else None


def _read_output(rec: Dict[str, Any]) -> str:
    """Whole scrubbed output; callers bound it."""
    try:
        txt = _read_log(rec["log_path"])
    except Exception:
        return ""
    from src.trust.keyvault.store import scrub_job_output
    return scrub_job_output(_owner_of(rec), rec.get("session_id"), txt)


_SPILLED: Dict[tuple, str] = {}
_SPILLED_MAX = 64


def model_output(rec: Dict[str, Any], text: Optional[str] = None) -> str:
    """Job output as model sees it; over budget, spilled (head + tail + path)."""
    out = _read_output(rec) if text is None else text
    try:
        from src.tools import budget as tool_budget
        limit = tool_budget.current().result_limit("manage_bg_jobs")
    except Exception:
        return out
    if len(out) <= limit:
        return out
    import hashlib
    key = (rec.get("id"), len(out), hashlib.sha256(out.encode("utf-8", errors="replace")).hexdigest())
    cached = _SPILLED.get(key)
    if cached is not None:
        return cached
    try:
        from src.tools.output_spill import spill_text
        preview = spill_text(out, owner=_owner_of(rec), session_id=rec.get("session_id") or None)
    except Exception:
        preview = None
    if preview is None:
        half = max(0, limit // 2 - 40)
        return out[:half] + "\n…[truncated]…\n" + out[-half:]
    if len(_SPILLED) >= _SPILLED_MAX:
        _SPILLED.clear()
    _SPILLED[key] = preview
    return preview


def _prune(jobs: Dict[str, Dict[str, Any]], now: float) -> bool:
    """Drop followed-up finished jobs past retention (with files). Mutates `jobs`."""
    stale = [jid for jid, rec in jobs.items()
             if rec.get("status") in {"done", "failed"}
             and (rec.get("followed_up") or rec.get("followup_state") == "terminal_unfollowable")
             and rec.get("ended_at")
             and (rec.get("teardown") or {}).get("dead") is not False
             and (now - rec["ended_at"]) > _RETENTION_S]
    for jid in stale:
        rec = jobs.pop(jid)
        from src.tools.runtime.process_resources import job_from_record, retire_launch
        from src.tools.runtime.resources import ProcessLaunchResource
        try:
            resource = job_from_record(rec)
            retire_launch(ProcessLaunchResource.from_dict(rec["launch_resource"]),
                          resource.containment_id, job=resource)
        except (ValueError, TypeError, OSError):
            # Malformed publications never authorize deletion.
            pass
        for p in (*_JOBS_DIR.glob(f"{jid}.*"), *Path(rec.get("log_path") or _JOBS_DIR).parent.glob(f"{jid}.*")):
            try:
                p.unlink()
            except Exception:
                pass
    return bool(stale)


@store_transaction(lambda: _STORE)
def refresh(job_id=None) -> Dict[str, Dict[str, Any]]:
    """Reconcile running jobs against disk. Idempotent. Returns store."""
    jobs = _load()
    for pid, proc in list(_LIVE_PROCS.items()):
        if job_id is not None:
            selected = jobs.get(job_id, {})
            if (selected.get("status") != "running"
                    or pid != selected.get("pid")
                    or process_ownership.verify(pid, selected.get("start_token"))
                    != process_ownership.OWNED):
                continue
        if proc.poll() is not None:
            _LIVE_PROCS.pop(pid, None)
    changed = False
    ended = []
    now = time.time()
    for jid, rec in jobs.items():
        if job_id is not None and jid != job_id:
            continue
        if rec.get("status") != "running":
            continue
        ended.append(rec)
        exit_path = Path(rec.get("exit_path", ""))
        if exit_path.exists():
            try:
                code = int(exit_path.read_text(encoding="utf-8", errors="replace").strip() or "1")
            except Exception:
                code = 1
            rec["exit_code"] = code
            rec["status"] = "done" if code == 0 else "failed"
            rec["ended_at"] = now
            if rec.get("result_path"):
                try:
                    report = json.loads(Path(rec["result_path"]).read_text(encoding="utf-8"))
                    # Result report can't overwrite identity.
                    if rec.get("resource_identity") and report.get("resource_identity") != rec["resource_identity"]:
                        raise ValueError("Result/job linkage mismatch")
                    if report.get("containment", {}).get("id") != rec.get("containment_id"):
                        raise ValueError("Result/receipt linkage mismatch")
                    for key in ("containment", "teardown", "output_truncated", "timed_out", "error", "failure_kind"):
                        if key in report:
                            rec[key] = report[key]
                except (OSError, ValueError):
                    rec["status"], rec["exit_code"] = "failed", 1
                    rec["result_unavailable"] = True
            changed = True
        elif (now - rec.get("started_at", now)) > rec.get("max_runtime_s", DEFAULT_MAX_RUNTIME_S):
            outcome = _kill_record(rec)
            rec["teardown"] = outcome.to_dict()
            if outcome.dead:
                rec["status"] = "failed"
                rec["exit_code"] = -1
                rec["ended_at"] = now
            else:
                rec["kill_failed"] = True
            rec["timed_out"] = True
            changed = True
        elif not _pid_alive(rec.get("pid")) and not exit_path.exists():
            rec["status"] = "failed"
            rec["exit_code"] = -1
            rec["ended_at"] = now
            rec["died"] = True
            changed = True
    if job_id is None and _prune(jobs, now):
        changed = True
    if changed:
        _save(jobs)
        _status_ping([r for r in ended if r.get("status") != "running"])
    return jobs


def _kill(pid: Optional[int], **kwargs):
    return process_lifecycle.terminate_tree(pid, **kwargs)


def _kill_record(rec):
    from src.sandbox import containment
    verdict = process_ownership.verify(rec.get("pid"), rec.get("start_token"))
    if verdict in (process_ownership.FOREIGN, process_ownership.UNVERIFIABLE):
        return containment.ReleaseOutcome(dead=False, escalated=False, ownership=verdict)
    if rec.get("containment_id"):
        record = containment._load_records().get(rec["containment_id"])
        if record and record.get("pid"):
            outcome = containment.reap_record(record)
            if not outcome.dead:
                return outcome
    outcome = _kill(rec.get("pid"), start_token=rec.get("start_token"),
                    pgid=rec.get("pgid"), require_identity=True)
    proc = _LIVE_PROCS.get(rec.get("pid"))
    if proc and outcome.dead:
        proc.wait(timeout=5)
        _LIVE_PROCS.pop(proc.pid, None)
    if outcome.dead and rec.get("containment_id"):
        record = containment._load_records().get(rec["containment_id"])
        if record and not record.get("pid"):
            containment.reap_record(record)
    return outcome


def pending_followups() -> List[Dict[str, Any]]:
    """Finished jobs not yet followed up."""
    return followup_scan()[0]


def followup_scan() -> tuple:
    """(finished jobs not yet followed up, any job still running) from one refresh."""
    jobs = refresh()
    pending = [r for r in jobs.values()
               if r.get("status") in ("done", "failed") and not r.get("followed_up")
               and r.get("followup_state") != "terminal_unfollowable"]
    return pending, any(r.get("status") == "running" for r in jobs.values())


@store_transaction(lambda: _STORE)
def mark_unfollowable(job_id: str, *, expected_record) -> bool:
    """Suppress only exact completed snapshot monitor inspected. Grants no authority."""
    jobs = _load()
    record = jobs.get(job_id)
    if (record is None or record != expected_record or record.get("id") != job_id
            or record.get("status") not in {"done", "failed"}):
        return False
    record["followup_state"] = "terminal_unfollowable"
    _save(jobs)
    return True


@store_transaction(lambda: _STORE)
def mark_followed_up(job_id: str, *, expected) -> None:
    jobs = _load()
    if job_id in jobs:
        from src.tools.runtime.process_resources import validate_job
        if expected.job_id != job_id:
            raise ValueError("Acknowledgement job resource changed")
        validate_job(expected, mutation=True)
        jobs[job_id]["followed_up"] = True
        _save(jobs)


def list_for_chat(session_id: str, owner: Any = None, *, recent_s: int = 600) -> List[Dict[str, Any]]:
    """chat's jobs for the Background tab (running + ended < ``recent_s``). Read-only."""
    who = str(owner or "").strip().casefold()
    now = time.time()
    out = []
    for jid, rec in _load().items():
        if rec.get("session_id") != session_id:
            continue
        if who and str(_owner_of(rec) or "").strip().casefold() not in ("", who):
            continue
        status = rec.get("status") or "running"
        code = rec.get("exit_code")
        if status == "running":
            try:
                code = int(Path(rec.get("exit_path") or "").read_text(encoding="utf-8").strip() or "1")
                status = "done" if code == 0 else "failed"
            except (OSError, ValueError):
                pass
        ended = rec.get("ended_at")
        if status != "running" and (now - float(ended or now)) > recent_s:
            continue
        out.append({"id": jid, "command": " ".join(str(rec.get("command") or "").split())[:160],
                    "status": status, "exit_code": code, "started_at": rec.get("started_at"),
                    "elapsed_s": int((float(ended) if ended else now) - float(rec.get("started_at") or now))})
    out.sort(key=lambda j: (j["status"] != "running", -(j["started_at"] or 0)))
    return out[:20]


def peek(job_id: str) -> Optional[Dict[str, Any]]:
    """Resolve one record; no reaping or changes."""
    return _load().get(job_id)


def get(job_id: str, *, expected) -> Optional[Dict[str, Any]]:
    from src.tools.runtime.process_resources import validate_job
    if expected.job_id != job_id:
        raise ValueError("Output job selector changed")
    validate_job(expected)
    refresh(job_id)
    validate_job(expected)
    rec = _load().get(job_id)
    if rec:
        from src.tools.runtime.process_resources import job_from_record
        if job_from_record(rec) != expected:
            raise ValueError("Output job resource changed")
        rec = dict(rec)
        rec["output"] = _read_output(rec)
    return rec


@store_transaction(lambda: _STORE)
def kill(job_id: str, *, expected) -> Optional[Dict[str, Any]]:
    """Kill job process tree. Returns record, None if unknown. Sets followed_up."""
    jobs = _load()
    rec = jobs.get(job_id)
    if rec is None:
        return None
    from src.tools.runtime.process_resources import validate_job
    if expected.job_id != job_id:
        raise ValueError("Job selector changed")
    validate_job(expected, mutation=True)
    if rec.get("status") == "running":
        outcome = _kill_record(rec)
        rec["teardown"] = outcome.to_dict()
        if outcome.dead:
            rec["status"] = "failed"
            rec["exit_code"] = -1
            rec["ended_at"] = time.time()
            rec["killed"] = True
            rec["followed_up"] = True
        else:
            rec["kill_failed"] = True
        _save(jobs)
        _status_ping([rec])
    return rec


@store_transaction(lambda: _STORE)
def disown_unverified() -> Dict[str, Any]:
    """Startup: retire running jobs not provably ours. Signals nothing.

    Fail closed: unverifiable pid never signalled.
    """
    jobs = _load()
    report = {"seen": 0, "retired": 0, "kept": 0}
    changed = False
    now = time.time()
    for rec in jobs.values():
        if rec.get("status") != "running":
            continue
        report["seen"] += 1
        verdict = process_ownership.verify(rec.get("pid"), rec.get("start_token"))
        if verdict in (process_ownership.OWNED, process_ownership.GONE):
            report["kept"] += 1
            continue
        rec["status"] = "failed"
        rec["exit_code"] = -1
        rec["ended_at"] = now
        rec["ownership_lost"] = verdict
        report["retired"] += 1
        changed = True
    if changed:
        _save(jobs)
    return report


def result_text(rec: Dict[str, Any]) -> str:
    """Readable summary of finished job for follow-up."""
    out = model_output(rec)
    if rec.get("ownership_lost"):
        head = (
            "Background job was abandoned across a server restart: its process "
            f"could not be identified as ours ({rec.get('ownership_lost')}), so it was "
            "neither waited on nor signalled. Any output below is what it had "
            "written by then; if the work matters, re-run it."
        )
    elif rec.get("killed"):
        head = "Background job was killed."
    elif rec.get("timed_out"):
        head = f"Background job timed out after {rec.get('max_runtime_s')}s."
    elif rec.get("died"):
        head = "Background job process died unexpectedly (no exit code)."
    else:
        head = f"Background job finished with exit code {rec.get('exit_code')}."
    from src.trust.keyvault.store import scrub_job_output
    launch = rec.get("launch_resource")
    command = scrub_job_output(launch.get("owner") if isinstance(launch, dict) else None,
                               rec.get("session_id"), str(rec.get("command") or ""))
    return f"{head}\nCommand: {command}\n\nOutput:\n{out or '(no output)'}"
