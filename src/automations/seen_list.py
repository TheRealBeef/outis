"""Views of automations (seen list ``automations``, views only; core/seen.py "Views").

Opening an automation's result (web detail / run, Android detail) records a view; ``at`` = its newest finished
run, snap = status and the result's first line, so "since you last looked" names automations (watches too) with
newer results.
"""
from __future__ import annotations

from typing import Any, Dict, List

from core import seen

SEEN_LIST = "automations"


def _provider(owner: str, since: float) -> List[Dict[str, Any]]:
    return []  # views only: never "New" (Activity covers runs)


def _lookup(owner: Any, ids: List[str]) -> List[Dict[str, Any]]:
    from sqlalchemy import func, or_
    from core.database import Automation, AutomationRun, SessionLocal
    from src.automations.today_runs import status_label, summary
    owner = str(owner or "")
    wanted = [str(i) for i in ids if i]
    if not wanted:
        return []
    mine = Automation.owner == owner if owner else or_(Automation.owner.is_(None), Automation.owner == "")
    out = []
    with SessionLocal() as db:
        autos = {a.id: a for a in db.query(Automation).filter(Automation.id.in_(wanted), mine).all()}
        if not autos:
            return []
        newest = dict(db.query(AutomationRun.automation_id, func.max(AutomationRun.finished_at)).filter(
            AutomationRun.automation_id.in_(list(autos)), AutomationRun.finished_at.isnot(None)).group_by(
            AutomationRun.automation_id).all())
        runs = {}
        for aid, at in newest.items():
            runs[aid] = db.query(AutomationRun).filter(AutomationRun.automation_id == aid,
                                                        AutomationRun.finished_at == at).first()
        for aid, auto in autos.items():
            run = runs.get(aid)
            snap = {"name": auto.name or "", "status": status_label(run) if run else "",
                    "result": summary(run) if run else ""}
            out.append({"id": aid, "at": run.finished_at if run else None, "snap": snap,
                        "title": auto.name or aid})
    return out


def register() -> None:
    seen.register_list(SEEN_LIST, _provider, area="automations", lookup=_lookup, counted=False)


register()
