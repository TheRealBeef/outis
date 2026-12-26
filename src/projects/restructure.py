"""Restructure = a project lead run over the wiki.

One "Wiki structure" project per owner, found by its kind (``projects.kind``), never by name. Library > Wiki
"Restructure" makes it and hands off with a fixed goal, opens it while its lead works, continues an ended run
(limit / stopped) and hands off again after a finished one. The lead scopes with ``find_wiki overview``,
writes the proposal as its brief and waits for the user's Start (``lead.AWAITING``).
"""
from __future__ import annotations

import asyncio
import logging
from typing import Any, Dict, Optional

from src import constants as C

logger = logging.getLogger(__name__)


def find(owner: Any) -> Optional[Dict[str, Any]]:
    """The owner's Wiki structure project (active or archived), or None."""
    from core.database import Project
    from src.projects import store as projects
    db = projects._db()
    try:
        q = projects._query(db, projects._owner(owner)).filter(Project.kind == C.PROJECT_KIND_WIKI_STRUCTURE,
                                                               Project.status != projects.TRASHED)
        row = q.order_by(Project.created_at.desc()).first()
        return {"id": row.id, "status": row.status} if row is not None else None
    finally:
        db.close()


def _create(owner: Any) -> str:
    from src.projects import store as projects
    goals = C.WIKI_STRUCTURE_GOAL + "\n\nDone when: " + C.WIKI_STRUCTURE_DONE_WHEN
    return projects.create(owner or None, C.WIKI_STRUCTURE_PROJECT_NAME, goals=goals,
                           kind=C.PROJECT_KIND_WIKI_STRUCTURE)["id"]


def _drop(owner: Any, pid: str) -> None:
    from src.projects import store as projects
    try:
        projects.trash_project(owner or None, pid)
        projects.trash_purge(owner or None, pid)
    except Exception:
        logger.warning("Wiki structure project %s not removed after a failed hand-off", pid, exc_info=True)


async def start(owner: Any) -> Dict[str, Any]:
    """Make or reopen the Wiki structure project. -> ``{project_id, action: started | opened | resumed}``."""
    from src.agent import lead
    from src.projects import store as projects
    found = await asyncio.to_thread(find, owner)
    made = False
    if found is None:
        pid = await asyncio.to_thread(_create, owner)
        made = True
    else:
        pid = found["id"]
        if found["status"] == projects.ARCHIVED:
            await asyncio.to_thread(projects.restore, owner or None, pid)
    run = await asyncio.to_thread(lead.latest_for_project, owner, pid)
    try:
        if run is not None and run["status"] == "active" and (run.get("control") or {}).get("state") == "paused":
            await asyncio.to_thread(lead.resume, owner, run["id"])
            action = "resumed"
        elif run is not None and run["status"] == "active":
            action = "opened"
        else:
            await lead.hand_off(owner, pid, goal=C.WIKI_STRUCTURE_GOAL, done_when=C.WIKI_STRUCTURE_DONE_WHEN)
            action = "started"
    except BaseException:
        if made:
            await asyncio.to_thread(_drop, owner, pid)
        raise
    return {"project_id": pid, "action": action}
