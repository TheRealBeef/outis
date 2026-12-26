"""System Review entry points."""
from __future__ import annotations

import asyncio
import logging
from typing import Any, Callable, Dict, Optional

from src import constants as C

logger = logging.getLogger(__name__)

ACTION = C.SYSTEM_REVIEW_ACTION


class EntryError(Exception):
    pass


def _preset_manager():
    try:
        from src.data.owner_data import _preset_manager as pm
        return pm()
    except Exception:
        logger.debug("system review: no preset manager (user personas not resolved)", exc_info=True)
        return None


async def collect(owner, admin: bool, since) -> Dict[str, Any]:
    """Real collectors, off event loop; no evidence = empty sections."""
    from src.lookout import review_collect
    got = await asyncio.to_thread(review_collect.collect, owner, bool(admin), since)
    if not any(s.get("evidence") for s in got.get("sections") or []
               if isinstance(s, dict) and s.get("name") != "state"):
        got = {**got, "sections": []}
    return got


async def run_action(owner, *, run_id: Optional[str] = None, params: Optional[Dict[str, Any]] = None,
                     progress_cb: Optional[Callable[[str], None]] = None, admin: Optional[bool] = None,
                     model_call=None, synth_call=None, now=None) -> Dict[str, Any]:
    """One ``lookout_system_review`` run; raises EntryError if it cannot run."""
    from src.data import housekeeping_runs
    from src.lookout import review as lookout_review
    from src.organise.perspectives import OrganiseError
    from src.trust import security
    rec = housekeeping_runs.new_record("review")
    if admin is None:
        admin = security.owner_is_admin_or_single_user(owner or None)
    from core import run_steps
    try:
        with run_steps.stage("System review") as counts:
            out = await asyncio.wait_for(
                lookout_review.run(owner or None, is_admin=bool(admin),
                                  run_id=run_id, record=rec, collect=collect, preset_manager=_preset_manager(),
                                  model_call=model_call, synth_call=synth_call, now=now, progress=progress_cb),
                timeout=C.SYSTEM_REVIEW_TIMEOUT_SECONDS)
            w = out.get("written") or {}
            counts.update({"candidates": out.get("candidates"), "memories": w.get("memory"),
                           "entities": w.get("entity"), "wiki pages": w.get("wiki"), "cards": out.get("cards"),
                           "change requests": out.get("changes"), "new": out.get("new"),
                           "resolved": out.get("resolved")})
            for e in (out.get("errors") or [])[:10]:
                run_steps.error(e)
            if out.get("path"):
                run_steps.step("write", "report", ref={"type": "wiki", "id": out["path"]})
        return out
    except (lookout_review.ReviewError, OrganiseError) as exc:
        raise EntryError(str(exc))
    except asyncio.TimeoutError:
        housekeeping_runs.save(run_id, rec)
        raise EntryError("The system review timed out; what it wrote keeps its Undo.")


def outcome(out: Dict[str, Any]):
    """(result text, ok) of finished review, for scheduler."""
    if not out.get("ok"):
        why = "; ".join(str(e) for e in (out.get("errors") or [])[:3]) or "no review"
        return f"System review did not finish: {why}", False
    w = out.get("written") or {}
    text = (f"{out.get('summary') or 'System review done.'} Report: {out.get('path')}. "
            f"Wrote {w.get('memory', 0)} memories, {w.get('entity', 0)} entities, {w.get('wiki', 0)} wiki pages; "
            f"{out.get('cards', 0)} cards in Lookout, {out.get('changes', 0)} change requests; "
            f"{out.get('new', 0)} new, {out.get('still_open', 0)} still open, {out.get('resolved', 0)} resolved "
            "since the last review.")
    top = out.get("top") or []
    if top:
        text += " Top: " + "; ".join(str(t) for t in top[:C.SYSTEM_REVIEW_TOP_POINTS])
    return text[:4000], True


async def start(owner, *, scheduler=None) -> Dict[str, Any]:
    """Manual "Review now" run of owner's System Review."""
    from src.data import housekeeping_runs
    from src.lookout import review as lookout_review
    if lookout_review.running(owner):
        raise EntryError("A system review is already running.")
    try:
        return await housekeeping_runs.start(owner, ACTION, {}, scheduler=scheduler)
    except housekeeping_runs.RunError as exc:
        raise EntryError(str(exc)) from exc


def _run_pending(owner) -> bool:
    """Owner's built-in run queued (waiting for model slot) or running."""
    try:
        from core.database import Automation, SessionLocal, AutomationRun
        with SessionLocal() as db:
            q = db.query(AutomationRun.id).join(Automation, Automation.id == AutomationRun.automation_id).filter(
                Automation.automation_type == "action", Automation.action == ACTION,
                AutomationRun.finished_at.is_(None), AutomationRun.status.in_(("queued", "running")))
            q = q.filter(Automation.owner == owner) if owner else \
                q.filter((Automation.owner.is_(None)) | (Automation.owner == ""))
            return q.first() is not None
    except Exception:
        logger.debug("system review: run state not read", exc_info=True)
        return False


def status(owner) -> Dict[str, Any]:
    """Lookout pane System review state."""
    from src.lookout import pane as lookout_pane, review as lookout_review
    state = lookout_review.load_state(owner)
    last = state["reviews"][-1] if state.get("reviews") else None
    counts = {s: sum(1 for r in state.get("recs") or [] if r.get("status") == s) for s in lookout_review.STATUSES}
    out: Dict[str, Any] = {"ok": True, "running": lookout_review.running(owner) or _run_pending(owner),
                           "recommendations": counts,
                           "last": None, "result": lookout_pane.last_result(owner or "", C.SYSTEM_REVIEW_PANE),
                           "issues": lookout_review.issues(owner), "cleared": lookout_review.issues(owner, cleared=True)}
    if last:
        out["last"] = {k: last.get(k) for k in ("id", "date", "at", "path", "summary", "top", "run_id",
                                                "new", "still_open", "resolved")}
    try:
        from src.lookout import quality
        out["quality"] = quality.card(owner, live=False)
    except Exception:
        logger.debug("system review: quality card not read", exc_info=True)
    return out
