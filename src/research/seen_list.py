"""Views of research reports (seen list ``research``, views only; core/seen.py "Views").

``at`` = when the newest finished draft was written (else the project's update), snap = title, status and the
report's first lines, so "since you last looked" names reports with a newer draft.
"""
from __future__ import annotations

from typing import Any, Dict, List

from core import seen

SEEN_LIST = "research"


def _provider(owner: str, since: float) -> List[Dict[str, Any]]:
    return []


def _lookup(owner: Any, ids: List[str]) -> List[Dict[str, Any]]:
    from core.database import ResearchDraft, ResearchProject, SessionLocal
    from src.vault.seen_list import body_snap
    owner = str(owner or "")
    wanted = [str(i) for i in ids if i]
    if not wanted:
        return []
    out = []
    with SessionLocal() as db:
        for p in db.query(ResearchProject).filter(ResearchProject.id.in_(wanted),
                                                  ResearchProject.owner == owner).all():
            draft = db.query(ResearchDraft).filter(ResearchDraft.project_id == p.id,
                                                   ResearchDraft.status == "done").order_by(
                ResearchDraft.number.desc()).first()
            snap = {"title": p.title or "", "status": p.status or ""}
            if draft is not None:
                snap.update(body_snap(draft.markdown or ""))
            at = draft.created_at if draft is not None else (p.finished_at or p.updated_at)
            out.append({"id": p.id, "at": at, "snap": snap, "title": p.title or p.id})
    return out


def register() -> None:
    seen.register_list(SEEN_LIST, _provider, area="research", lookup=_lookup, counted=False)


register()
