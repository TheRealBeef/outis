"""Goals of a project's chats: the board card, the page's plan line and the Log read them here."""
from __future__ import annotations

import logging
from datetime import datetime
from typing import Any, Dict, Iterable, List, Optional

logger = logging.getLogger(__name__)

ACTIVE = "active"


def of_projects(owner: Optional[str], pids: Iterable[str]) -> Dict[str, List[Dict[str, Any]]]:
    """pid -> goals of its live chats (an archived one's only once ended), active first, then newest: ``{session_id, text, status, started_at}``."""
    from sqlalchemy import or_
    from core.database import ChatGoal, ProjectChat, Session as DbSession, SessionLocal, in_chunks
    out: Dict[str, List[Any]] = {}
    with SessionLocal() as db:
        for part in in_chunks(list(pids)):
            q = (db.query(ProjectChat.project_id, ChatGoal).join(ChatGoal, ChatGoal.session_id == ProjectChat.session_id)
                 .join(DbSession, DbSession.id == ProjectChat.session_id)
                 .filter(ProjectChat.project_id.in_(part), DbSession.trashed_at.is_(None),
                         or_(ChatGoal.status != ACTIVE, DbSession.archived.isnot(True))))
            if owner:
                q = q.filter(ChatGoal.owner == owner)
            for pid, g in q.all():
                out.setdefault(pid, []).append(g)
        return {pid: [{"session_id": g.session_id, "text": g.text or "", "status": g.status, "started_at": g.started_at}
                      for g in sorted(rows, key=lambda g: (g.status == ACTIVE, g.started_at or datetime.min), reverse=True)]
                for pid, rows in out.items()}


def cards(owner: Optional[str], pids: List[str]) -> Dict[str, Dict[str, Any]]:
    """pid -> its foremost goal for a board card: ``{status, look, paused, session_id}``."""
    from src.agent import autonomy
    from src.plans import store as plans
    from src.questions import store as questions
    goals = of_projects(owner, pids)
    if not goals:
        return {}
    waiting = {p["session_id"] for p in plans.proposed(owner or "")}
    waiting |= {c.get("session_id") for c in questions.waiting(owner) if c.get("blocking") or c.get("source") == "walk"}
    out = {}
    for pid, rows in goals.items():
        g = rows[0]
        active = g["status"] == ACTIVE
        paused = active and bool(autonomy.state(g["session_id"])["paused"])
        status = ACTIVE if active else "done" if g["status"] == "met" else "stopped"
        look = status if not active else "needs_you" if g["session_id"] in waiting else "paused" if paused else "running"
        out[pid] = {"status": status, "look": look, "paused": paused, "session_id": g["session_id"]}
    return out


def plan_line(owner: Optional[str], pid: str) -> str:
    """"Recipe site · 1/4 done; now step 2: Build the site" of each chat with an active goal; ''."""
    try:
        from src.plans import store as plans
        lines = []
        for g in of_projects(owner, [pid]).get(pid, []):
            if g["status"] != ACTIVE:
                break
            plan = plans.current(owner or None, g["session_id"])
            steps = (plan or {}).get("steps") or []
            if not steps:
                continue
            cur = plan.get("current")
            now = f"; now step {cur + 1}: {' '.join(str(steps[cur]['text']).split())[:120]}" \
                if isinstance(cur, int) and 0 <= cur < len(steps) else ""
            lines.append(f"{plan.get('title') or 'Plan'} · {sum(1 for x in steps if x.get('done'))}/{len(steps)} "
                         f"done{now}")
        return " | ".join(lines)
    except Exception:
        logger.debug("project plan line not read", exc_info=True)
        return ""
