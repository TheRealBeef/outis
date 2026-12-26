"""Wiki review slice = a project lead run.

"Review this..." on a folder, tag, MOC, entity page, project, search, picked pages or the due pages of an
area makes a "Review: <slice>" project (kind ``wiki_review``, the slice saved on the row) and hands off to a
lead with the fixed goal template. One project per slice; several slices may run at once. The same slice
again opens its project while the run works, continues an ended one, or starts a new run after a done one.
The lead scopes (slice pack, read-only research workers), writes the slice brief and waits for Start.
List reviews (``review_lists``: memories, entities, rules, skills) use the same path with their own kind.
A list the user walks alone (projects) starts at its first item: no run, no model; ``review_ahead`` makes the run
once there is something to ask.
"""
from __future__ import annotations

import asyncio
import json
import logging
from typing import Any, Dict, Optional

from src import constants as C

logger = logging.getLogger(__name__)


def _key(sl: Dict[str, Any]) -> str:
    key = {"kind": sl.get("kind"), "value": sl.get("value")}
    if sl.get("list") and sl.get("list") != "wiki":
        key["list"] = sl["list"]
    return json.dumps(key, sort_keys=True)


def find(owner: Any, sl: Dict[str, Any]) -> Optional[Dict[str, Any]]:
    """The owner's not-trashed review project for this slice, or None."""
    from core.database import Project
    from src.projects import store as projects
    want = _key(sl)
    db = projects._db()
    try:
        rows = projects._query(db, projects._owner(owner)).filter(
            Project.kind.in_(tuple(C.REVIEW_PROJECT_KIND_SET)), Project.status != projects.TRASHED
        ).order_by(Project.created_at.desc()).all()
        for row in rows:
            try:
                have = json.loads(row.slice or "null")
            except (TypeError, ValueError):
                continue
            if isinstance(have, dict) and _key(have) == want:
                return {"id": row.id, "status": row.status}
        return None
    finally:
        db.close()


def active_paths(owner: Any) -> set:
    """Pages of every slice a lead is reviewing now: other askers (item questions) leave them to the walk."""
    from core.database import LeadRun, Project
    from src.projects import store as projects
    from src.vault import review as vault_review
    db = projects._db()
    try:
        rows = (projects._query(db, projects._owner(owner))
                .join(LeadRun, LeadRun.project_id == Project.id)
                .filter(Project.kind == C.PROJECT_KIND_WIKI_REVIEW, LeadRun.status == "active").all())
        slices = []
        for row in rows:
            try:
                sl = json.loads(row.slice or "null")
            except (TypeError, ValueError):
                continue
            if isinstance(sl, dict):
                slices.append(sl)
    finally:
        db.close()
    out: set = set()
    if not slices:
        return out
    pages = vault_review._rows(owner or None)
    for sl in slices:
        try:
            out.update(vault_review.slice_paths(owner or None, sl, rows=pages))
        except Exception:
            logger.debug("slice pages not read", exc_info=True)
    return out


def goal(sl: Dict[str, Any]) -> str:
    from src.projects import review_lists
    return review_lists.goal(sl)


def _create(owner: Any, sl: Dict[str, Any]) -> str:
    from src.projects import review_lists, store as projects
    name = (C.WIKI_REVIEW_PROJECT_PREFIX + str(sl.get("name") or ""))[:120]
    goals = goal(sl) + "\n\nDone when: " + review_lists.done_when(sl)
    return projects.create(owner or None, name, goals=goals, kind=review_lists.project_kind(review_lists.list_of(sl)),
                           slice=sl)["id"]


def _drop(owner: Any, pid: str) -> None:
    from src.projects import store as projects
    try:
        projects.trash_project(owner or None, pid)
        projects.trash_purge(owner or None, pid)
    except Exception:
        logger.warning("Review project %s not removed after a failed hand-off", pid, exc_info=True)


def slice_for_project(owner: Any, pid: Optional[str]) -> Optional[Dict[str, Any]]:
    """Slice of a wiki_review project, or None."""
    if not pid:
        return None
    from core.database import Project
    from src.projects import store as projects
    db = projects._db()
    try:
        row = db.get(Project, pid)
        if row is None or (row.owner or "") != projects._owner(owner) or row.kind not in C.REVIEW_PROJECT_KIND_SET:
            return None
        try:
            value = json.loads(row.slice or "null")
        except (TypeError, ValueError):
            return None
        return value if isinstance(value, dict) else None
    finally:
        db.close()


def slice_for_chat(owner: Any, session_id: Optional[str]) -> Optional[Dict[str, Any]]:
    """Slice of the review project this chat belongs to (lead or worker), or None."""
    from src.projects import store as projects
    if not session_id:
        return None
    info = projects.project_of_session(session_id, projects._owner(owner) or None)
    if not info or info.get("kind") not in C.REVIEW_PROJECT_KIND_SET:
        return None
    return slice_for_project(owner, info["id"])


async def _walk_alone(owner: Any, pid: str, sl: Dict[str, Any], run: Optional[Dict[str, Any]]) -> str:
    from src.agent import lead
    from src.projects import review_ahead, review_walk
    was = await asyncio.to_thread(review_walk.load, owner, pid)
    if run is not None and run["status"] == "active" and (run.get("control") or {}).get("state") == "paused":
        await asyncio.to_thread(lead.resume, owner, run["id"])
    await asyncio.to_thread(review_walk.new_pass, owner, pid)
    await asyncio.to_thread(review_walk.start, owner, pid, sl)
    review_ahead.kick(owner, pid, retry=True)
    return "opened" if was["active"] else "started"


async def start(owner: Any, raw: Any) -> Dict[str, Any]:
    """Make or reopen the slice's review project. -> ``{project_id, action, slice}``."""
    from src.agent import lead
    from src.projects import store as projects
    from src.projects import review_lists, review_walk
    from src.vault import review as vault_review
    sl = review_lists.clean_slice(raw)
    pages = await asyncio.to_thread(review_lists.refs, owner or None, sl)
    if not pages:
        raise vault_review.VaultError(f"Nothing in {sl['name']} to review.")
    found = await asyncio.to_thread(find, owner, sl)
    made = False
    if found is None:
        pid = await asyncio.to_thread(_create, owner, sl)
        made = True
    else:
        pid = found["id"]
        if found["status"] == projects.ARCHIVED:
            await asyncio.to_thread(projects.restore, owner or None, pid)
    run = await asyncio.to_thread(lead.latest_for_project, owner, pid)
    if review_lists.self_walk(review_lists.list_of(sl)):
        return {"project_id": pid, "action": await _walk_alone(owner, pid, sl, run), "slice": sl, "pages": len(pages),
                "tab": "review"}
    try:
        if run is not None and run["status"] == "active" and (run.get("control") or {}).get("state") == "paused":
            await asyncio.to_thread(lead.resume, owner, run["id"])
            action = "resumed"
        elif run is not None and run["status"] == "active":
            action = "opened"
        else:
            if run is not None:
                await asyncio.to_thread(review_walk.new_pass, owner, pid)
            await lead.hand_off(owner, pid, goal=goal(sl), done_when=review_lists.done_when(sl))
            action = "started"
    except BaseException:
        if made:
            await asyncio.to_thread(_drop, owner, pid)
        raise
    return {"project_id": pid, "action": action, "slice": sl, "pages": len(pages)}
