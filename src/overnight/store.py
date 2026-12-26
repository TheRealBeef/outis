"""Overnight queue store. One JSON file (``OVERNIGHT_QUEUE_FILE``), survives restarts.

Shape: {"jobs": [job], "owners": {owner key: {"paused": bool, "podcast_token": enc, "items": [podcast item],
"morning": {"date": "YYYY-MM-DD", "since": iso}, "second_pass_since": iso}}}.

Job: id, kind, title, payload, owner, created_by, priority, position (queue order; lower first), state,
progress {done, total, note}, cursor (checkpoint a resumed job continues from), needs {role, model},
results [{label, url}], error, note (why it waits), attempts, created_at, started_at, finished_at, updated_at.
Order: a new job goes before the first queued job of lower priority; reorder moves positions only.
"""
from __future__ import annotations

import copy
import json
import os
import threading
import uuid
from datetime import datetime, timezone
from typing import Any, Callable, Dict, List, Optional

from src import constants as C

_LOCK = threading.RLock()


def _now() -> str:
    return datetime.now(timezone.utc).replace(microsecond=0).isoformat().replace("+00:00", "Z")


def owner_key(owner: Optional[str]) -> str:
    return str(owner or "")


def _empty() -> Dict[str, Any]:
    return {"jobs": [], "owners": {}}


def _read() -> Dict[str, Any]:
    try:
        with open(C.OVERNIGHT_QUEUE_FILE, "r", encoding="utf-8") as f:
            data = json.load(f)
    except (OSError, ValueError):
        return _empty()
    if not isinstance(data, dict):
        return _empty()
    data.setdefault("jobs", [])
    data.setdefault("owners", {})
    return data


def _write(data: Dict[str, Any]) -> None:
    from core.atomic_io import atomic_write_json
    atomic_write_json(C.OVERNIGHT_QUEUE_FILE, data, mode=0o600)


def update(fn: Callable[[Dict[str, Any]], Any]) -> Any:
    """Run ``fn(data)`` under the lock and save; returns its result (a deep copy)."""
    with _LOCK:
        data = _read()
        out = fn(data)
        _write(data)
        return copy.deepcopy(out)


def read(fn: Callable[[Dict[str, Any]], Any]) -> Any:
    with _LOCK:
        return copy.deepcopy(fn(_read()))


def owner_state(data: Dict[str, Any], owner: Optional[str]) -> Dict[str, Any]:
    return data["owners"].setdefault(owner_key(owner), {})


def _find(data: Dict[str, Any], job_id: str, owner: Optional[str] = None, *, any_owner: bool = False):
    for job in data["jobs"]:
        if job.get("id") == job_id and (any_owner or owner_key(job.get("owner")) == owner_key(owner)):
            return job
    return None


def _open(data: Dict[str, Any], owner: Optional[str]) -> List[Dict[str, Any]]:
    return sorted((j for j in data["jobs"] if j.get("state") in C.OVERNIGHT_OPEN_STATES
                   and owner_key(j.get("owner")) == owner_key(owner)), key=lambda j: j.get("position", 0))


def _clean_priority(value: Any) -> int:
    if value is None or value == "":
        return C.OVERNIGHT_PRIORITY_DEFAULT
    if isinstance(value, bool) or not isinstance(value, (int, float)) or int(value) != value:
        raise ValueError(f"priority must be a whole number from {C.OVERNIGHT_PRIORITY_MIN} "
                         f"to {C.OVERNIGHT_PRIORITY_MAX}")
    if not C.OVERNIGHT_PRIORITY_MIN <= int(value) <= C.OVERNIGHT_PRIORITY_MAX:
        raise ValueError(f"priority must be from {C.OVERNIGHT_PRIORITY_MIN} to {C.OVERNIGHT_PRIORITY_MAX}")
    return int(value)


def enqueue(kind: str, payload: Optional[Dict[str, Any]], owner: Optional[str], priority: Any = None, *,
            created_by: str = "system", title: str = "") -> Dict[str, Any]:
    """Add one job (see ``src/overnight/__init__.py``). The kind's own check cleans ``payload``."""
    if kind not in C.OVERNIGHT_JOB_KINDS:
        raise ValueError(f"Unknown job kind {kind!r}; one of {', '.join(C.OVERNIGHT_JOB_KINDS)}")
    if created_by not in C.OVERNIGHT_CREATORS:
        raise ValueError(f"created_by must be one of {', '.join(C.OVERNIGHT_CREATORS)}")
    prio = _clean_priority(priority)
    from src.overnight import kinds
    clean = kinds.clean_payload(kind, payload or {}, owner)
    if len(json.dumps(clean)) > C.OVERNIGHT_PAYLOAD_MAX_CHARS:
        raise ValueError(f"The job's details are too long (over {C.OVERNIGHT_PAYLOAD_MAX_CHARS} characters).")
    label, role = C.OVERNIGHT_JOB_KINDS[kind]
    name = str(title or "").strip()[:C.OVERNIGHT_PODCAST_TITLE_CHARS] or kinds.default_title(kind, clean)

    def add(data):
        open_jobs = _open(data, owner)
        for job in open_jobs:
            if job["kind"] == kind and job.get("payload") == clean:
                return job
        if len(open_jobs) >= C.OVERNIGHT_MAX_OPEN_JOBS:
            raise ValueError(f"The overnight queue is full ({C.OVERNIGHT_MAX_OPEN_JOBS} open jobs).")
        positions = [j.get("position", 0) for j in data["jobs"]]
        before = next((j for j in open_jobs if j.get("state") == "queued" and j.get("priority", 0) < prio), None)
        if before is None:
            position = (max(positions) + 1.0) if positions else 1.0
        else:
            earlier = [j.get("position", 0) for j in open_jobs if j.get("position", 0) < before["position"]]
            position = ((max(earlier) if earlier else before["position"] - 1.0) + before["position"]) / 2.0
        now = _now()
        job = {"id": uuid.uuid4().hex[:12], "kind": kind, "title": name, "payload": clean,
               "owner": owner or None, "created_by": created_by, "priority": prio, "position": position,
               "state": "queued", "progress": {"done": 0, "total": None, "note": ""}, "cursor": None,
               "needs": {"role": role}, "results": [], "error": "", "note": "", "attempts": 0,
               "created_at": now, "started_at": None, "finished_at": None, "updated_at": now}
        data["jobs"].append(job)
        return job

    job = update(add)
    _ping(owner)
    return job


def listing(owner: Optional[str]) -> Dict[str, Any]:
    """{"jobs": open jobs in order, "finished": newest first, "paused": bool}."""
    def view(data):
        mine = [j for j in data["jobs"] if owner_key(j.get("owner")) == owner_key(owner)]
        finished = sorted((j for j in mine if j.get("state") not in C.OVERNIGHT_OPEN_STATES),
                          key=lambda j: j.get("finished_at") or "", reverse=True)
        return {"jobs": _open(data, owner), "finished": finished,
                "paused": bool(owner_state(data, owner).get("paused"))}
    out = read(view)
    for job in out["jobs"] + out["finished"]:
        job.pop("cursor", None)
    return out


def get(job_id: str, owner: Optional[str] = None, *, any_owner: bool = False) -> Optional[Dict[str, Any]]:
    return read(lambda data: _find(data, job_id, owner, any_owner=any_owner))


def set_paused_all(owner: Optional[str], paused: bool) -> bool:
    update(lambda data: owner_state(data, owner).__setitem__("paused", bool(paused)))
    _ping(owner)
    return bool(paused)


def cancel(job_id: str, owner: Optional[str]) -> Dict[str, Any]:
    """Cancel an open job (a running one stops at its next checkpoint). KeyError when unknown / finished."""
    def go(data):
        job = _find(data, job_id, owner)
        if not job or job.get("state") not in C.OVERNIGHT_OPEN_STATES:
            raise KeyError(job_id)
        job.update(state="cancelled", finished_at=_now(), updated_at=_now(), note="")
        return job
    job = update(go)
    _ping(owner)
    try:
        from src.overnight import worker
        worker.cancel_running(job_id)
    except Exception:
        pass
    return job


def hold(job_id: str, owner: Optional[str], held: bool) -> Dict[str, Any]:
    """User pause (``held``) / resume of one job. A paused job never starts until resumed."""
    def go(data):
        job = _find(data, job_id, owner)
        if not job or job.get("state") not in C.OVERNIGHT_OPEN_STATES:
            raise KeyError(job_id)
        if held:
            job.update(state="paused", note="Paused by you", updated_at=_now())
        elif job.get("state") == "paused":
            job.update(state="queued", note="", updated_at=_now())
        return job
    job = update(go)
    _ping(owner)
    if held:
        try:
            from src.overnight import worker
            worker.cancel_running(job_id, pause=True)
        except Exception:
            pass
    return job


def reorder(owner: Optional[str], ids: List[str]) -> List[Dict[str, Any]]:
    """``ids`` = the open jobs in their new order (unknown ids ignored, missing ones keep their place after)."""
    def go(data):
        open_jobs = _open(data, owner)
        by_id = {j["id"]: j for j in open_jobs}
        ordered = [by_id[i] for i in ids if i in by_id]
        ordered += [j for j in open_jobs if j not in ordered]
        base = min((j.get("position", 0) for j in open_jobs), default=1.0)
        for n, job in enumerate(ordered):
            job["position"] = base + n
        return ordered
    out = update(go)
    _ping(owner)
    return out


def move(job_id: str, owner: Optional[str], delta: int) -> List[Dict[str, Any]]:
    ids = [j["id"] for j in listing(owner)["jobs"]]
    if job_id not in ids:
        raise KeyError(job_id)
    i = ids.index(job_id)
    j = max(0, min(len(ids) - 1, i + (1 if delta > 0 else -1)))
    ids[i], ids[j] = ids[j], ids[i]
    return reorder(owner, ids)


def prune(data: Dict[str, Any]) -> None:
    """Keep the newest ``OVERNIGHT_KEEP_FINISHED`` finished jobs per owner."""
    by_owner: Dict[str, List[Dict[str, Any]]] = {}
    for job in data["jobs"]:
        if job.get("state") not in C.OVERNIGHT_OPEN_STATES:
            by_owner.setdefault(owner_key(job.get("owner")), []).append(job)
    drop = set()
    for rows in by_owner.values():
        rows.sort(key=lambda j: j.get("finished_at") or "", reverse=True)
        drop.update(id(j) for j in rows[C.OVERNIGHT_KEEP_FINISHED:])
    data["jobs"] = [j for j in data["jobs"] if id(j) not in drop]


def recover() -> int:
    """At start: a job left ``running`` by a restart goes back to queued (it resumes from its cursor)."""
    def go(data):
        n = 0
        for job in data["jobs"]:
            if job.get("state") == "running":
                job.update(state="queued", note="Resumes after a restart", updated_at=_now())
                n += 1
        prune(data)
        return n
    return update(go)


def _ping(owner: Optional[str]) -> None:
    """Live-feed nudge so open Queue tabs reload. Never raises."""
    try:
        from src.app import live_events
        live_events.publish(owner, "overnight")
    except Exception:
        pass


def data_dir_for(owner: Optional[str]) -> str:
    """Podcast files of ``owner``: a hash of the owner name, never the name itself."""
    import hashlib
    key = hashlib.sha256(owner_key(owner).encode()).hexdigest()[:16]
    return os.path.join(C.OVERNIGHT_PODCAST_DIR, key)
