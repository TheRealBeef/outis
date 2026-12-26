"""Tidy old research projects. Never hard-deletes."""
from __future__ import annotations

import html
import logging
from datetime import datetime, timedelta
from typing import Any, Dict, List, Optional

from core.database import (
    Document, ResearchDraft, ResearchEvent, ResearchFinding, ResearchProject,
    ResearchSource, SessionLocal, utcnow_naive,
)
from core.jsonutil import loads_or

logger = logging.getLogger(__name__)

_BUSY = {"running": "running", "writing": "writing", "awaiting_answers": "waiting for answers"}
_CONDENSED_KINDS = ("sources", "findings", "outline", "log", "draft")
_NO_OUTPUT_PHASE = "tidy_archived"


def _settings() -> Dict[str, Any]:
    from src.settings.read import setting_int
    return {"after_days": setting_int("research_tidy_after_days", 0),
            "grace_days": setting_int("research_tidy_grace_days", 0)}


def _reference_time(db, p: ResearchProject) -> datetime:
    """Age clock: latest of created / finished / migrated."""
    times = [t for t in (p.created_at, p.finished_at) if t]
    migrated = (db.query(ResearchEvent.created_at)
                .filter(ResearchEvent.project_id == p.id, ResearchEvent.phase == "migrated")
                .order_by(ResearchEvent.id.desc()).first())
    if migrated and migrated[0]:
        times.append(migrated[0])
    return max(times) if times else utcnow_naive()


def _esc(value: Any) -> str:
    return html.escape(str(value or ""))


def _day(owner: Optional[str], value: datetime) -> str:
    """``17 Nov 2026``: the owner's day of a stored UTC time."""
    from core.timefmt import label_date_short
    from src.settings.user_time import owner_zone_scope
    with owner_zone_scope(owner):
        return label_date_short(value, year=True)


def _summary_html(db, p: ResearchProject, final: Optional[Document], outcomes: List[Dict[str, Any]]) -> str:
    from src.research import store

    spec = store._spec(p)
    by_class: Dict[str, int] = {}
    n_included = 0
    for cls_name, included in db.query(ResearchSource.source_class, ResearchSource.included).filter(
            ResearchSource.project_id == p.id):
        by_class[cls_name] = by_class.get(cls_name, 0) + 1
        n_included += 1 if included else 0
    n_findings = (db.query(ResearchFinding.id)
                  .filter(ResearchFinding.project_id == p.id, ResearchFinding.status == "active").count())
    n_drafts = db.query(ResearchDraft.id).filter(ResearchDraft.project_id == p.id).count()
    parts = [f"<h1>Summary — {_esc(p.title)}</h1>",
             "<h2>What was asked</h2>", f"<p>{_esc(p.question)}</p>"]
    answers = []
    for rnd in loads_or(p.questions_json, []):
        if not isinstance(rnd, dict):
            continue
        given = rnd.get("answers") if isinstance(rnd.get("answers"), dict) else {}
        for q in rnd.get("questions") or []:
            if isinstance(q, dict):
                answers.append((q.get("text"), given.get(q.get("id")) or q.get("default") or "skipped"))
    if answers:
        parts.append("<h2>Answers and decisions</h2><ul>"
                     + "".join(f"<li><strong>{_esc(q)}</strong> — {_esc(a)}</li>" for q, a in answers) + "</ul>")
    parts += ["<h2>What was done</h2>",
              f"<p>{_esc(spec.describe())}.</p>",
              f"<p>{sum(by_class.values())} sources ({n_included} used), {n_findings} findings, "
              f"{n_drafts} draft{'s' if n_drafts != 1 else ''}. Finished "
              f"{_esc(_day(p.owner, p.finished_at or p.updated_at or p.created_at))}.</p>"]
    if by_class:
        parts.append("<ul>" + "".join(f"<li>{_esc(k.replace('_', ' '))}: {v}</li>"
                                      for k, v in sorted(by_class.items(), key=lambda kv: -kv[1])) + "</ul>")
    parts.append("<h2>What came out</h2>")
    if final is not None:
        parts.append(f"<p>Output: <a href=\"#document-{_esc(final.id)}\">{_esc(final.title)}</a></p>")
    else:
        parts.append("<p>No draft was written.</p>")
    if outcomes:
        parts.append("<ul>" + "".join(
            f"<li>{_esc(o.get('kind'))}: {_esc(o.get('title'))} — {_esc(o.get('status'))}</li>" for o in outcomes)
            + "</ul>")
    parts.append(f"<p>Tidied {_esc(_day(p.owner, utcnow_naive()))}: the working documents were "
                 "archived; they move to the Trash when the grace period ends.</p>")
    return "".join(parts)


def _proposal_outcomes(owner: str, project_id: str) -> List[Dict[str, Any]]:
    """Resolved follow-up proposals for the Summary."""
    from core.database import PendingDraft

    with SessionLocal() as db:
        rows = (db.query(PendingDraft)
                .filter(PendingDraft.owner == (owner or ""), PendingDraft.session_id == project_id,
                        PendingDraft.source == "research", PendingDraft.status != "pending")
                .order_by(PendingDraft.created_at.asc()).all())
        return [{"kind": r.object_type or r.tool, "status": r.status,
                 "title": (loads_or(r.preview_json, {}).get("title") or r.tool)} for r in rows]


def _condense(db, p: ResearchProject) -> None:
    from src.research import store

    docs = store._project_docs(db, p)
    current = None
    if p.current_draft_id:
        d = db.query(ResearchDraft).filter(ResearchDraft.id == p.current_draft_id,
                                           ResearchDraft.project_id == p.id).first()
        current = d.doc_id if d else None
    if not current:
        d = (db.query(ResearchDraft)
             .filter(ResearchDraft.project_id == p.id, ResearchDraft.doc_id.isnot(None))
             .order_by(ResearchDraft.number.desc()).first())
        current = d.doc_id if d else None
    final = next((doc for doc in docs if doc.research_kind == "final"), None)
    if final is None:
        final = next((doc for doc in docs if doc.id == current and doc.research_kind == "draft"), None)
        if final is not None:
            final.research_kind = "final"
            final.title = f"Final — {p.title}"
    summary = store._write_doc(db, p, "summary", f"Summary — {p.title}",
                               _summary_html(db, p, final, _proposal_outcomes(p.owner, p.id)),
                               language="richtext", summary="Tidy summary")
    for doc in docs:
        if doc.id in (summary.id, getattr(final, "id", None)) or doc.research_kind not in _CONDENSED_KINDS:
            continue
        doc.archived = True
    p.tidied_at = utcnow_naive()


def _has_output(db, p: ResearchProject) -> bool:
    """Project ever wrote draft or Final?"""
    from src.research import store

    if any(doc.research_kind in ("draft", "final") for doc in store._project_docs(db, p)):
        return True
    return db.query(ResearchDraft.id).filter(ResearchDraft.project_id == p.id,
                                             ResearchDraft.doc_id.isnot(None)).first() is not None


def _archive_unproduced(db, p: ResearchProject, grace_days: int) -> None:
    """No draft -> archive whole project, Trash after grace."""
    from src.research import store

    store._set_archived(db, p, True)
    message = (f"Tidy: no draft was written, so the research was archived instead of condensed. "
               f"Restorable for {grace_days} days, then its documents move to the Trash.")
    db.add(ResearchEvent(project_id=p.id, phase=_NO_OUTPUT_PHASE, message=message))
    p.tidied_at = utcnow_naive()


def _purge(db, p: ResearchProject) -> bool:
    """Grace over: archived docs to Trash, structured rows purged."""
    from src.research import store

    gone = False
    for doc in store._project_docs(db, p):
        if doc.archived and doc.research_kind in _CONDENSED_KINDS:
            store._trash_doc(doc)
            gone = True
    for model in (ResearchFinding, ResearchSource, ResearchEvent):
        if db.query(model.id).filter(model.project_id == p.id).first():
            gone = True
    store._purge_project_rows(db, p.id)
    return gone


def tidy_owner(owner: Optional[str], *, now: Optional[datetime] = None) -> Dict[str, Any]:
    cfg = _settings()
    now = now or utcnow_naive()
    out: Dict[str, Any] = {"condensed": [], "archived": [], "skipped": [], "purged": []}
    with SessionLocal() as db:
        rows = (db.query(ResearchProject)
                .filter(ResearchProject.owner == (owner or ""), ResearchProject.pinned == False)  # noqa: E712
                .order_by(ResearchProject.created_at.asc()).all())
        from src.research.store import _pending_proposals
        for p in rows:
            if p.tidied_at is not None:
                if now - p.tidied_at >= timedelta(days=cfg["grace_days"]):
                    if _purge(db, p):
                        out["purged"].append(p.id)
                        db.commit()
                continue
            if cfg["after_days"] <= 0 or now - _reference_time(db, p) < timedelta(days=cfg["after_days"]):
                continue
            if p.status in _BUSY:
                out["skipped"].append({"id": p.id, "reason": _BUSY[p.status]})
                continue
            if _pending_proposals(p.owner, p.id):
                out["skipped"].append({"id": p.id, "reason": "pending proposals"})
                continue
            try:
                if _has_output(db, p):
                    _condense(db, p)
                    db.commit()
                    out["condensed"].append(p.id)
                else:
                    _archive_unproduced(db, p, cfg["grace_days"])
                    db.commit()
                    out["archived"].append(p.id)
            except Exception as exc:
                db.rollback()
                logger.warning("research tidy of %s failed: %s", p.id, exc, exc_info=True)
                out["skipped"].append({"id": p.id, "reason": "error"})
        return out


def restore_project(owner: Optional[str], project_id: str) -> bool:
    """Undo tidy within grace; pins project so it isn't re-tidied."""
    from src.research import store

    with SessionLocal() as db:
        p = store._project_row(db, owner, project_id)
        if p is None or p.tidied_at is None:
            return False
        if db.query(ResearchEvent.id).filter(ResearchEvent.project_id == p.id,
                                             ResearchEvent.phase == _NO_OUTPUT_PHASE).first():
            store._set_archived(db, p, False)
        for doc in store._project_docs(db, p):
            if doc.research_kind in _CONDENSED_KINDS:
                doc.archived = bool(p.archived)
        p.tidied_at = None
        p.pinned = True
        db.commit()
        return True


def record_for(owner: Optional[str], out: Dict[str, Any]) -> Dict[str, Any]:
    """tidy_owner result as housekeeping run record."""
    from src.data import housekeeping_runs as hr
    ids = [*out.get("condensed", []), *out.get("archived", []), *out.get("purged", [])]
    with SessionLocal() as db:
        titles = {p.id: p.title for p in db.query(ResearchProject).filter(ResearchProject.id.in_(ids)).all()} if ids else {}
    items, undo = [], []
    for pid in out.get("condensed", []):
        items.append(hr.item("condensed", titles.get(pid) or pid, after="Final + Summary; working docs archived",
                             kind="research"))
        undo.append({"op": "research_restore", "id": pid})
    for pid in out.get("archived", []):
        items.append(hr.item("archived", titles.get(pid) or pid, before="no draft written", kind="research"))
        undo.append({"op": "research_restore", "id": pid})
    for pid in out.get("purged", []):
        items.append(hr.item("removed", titles.get(pid) or pid, after="archived docs to the Trash", kind="research"))
    skipped = [f"{titles.get(s.get('id')) or s.get('id')}: {s.get('reason')}" for s in out.get("skipped", [])
               if isinstance(s, dict)]
    return hr.new_record("research", items, undo, skipped=skipped[:50])


def tidy_all() -> Dict[str, Dict[str, Any]]:
    with SessionLocal() as db:
        owners = [o for (o,) in db.query(ResearchProject.owner).distinct().all()]
    report = {}
    for owner in owners:
        result = tidy_owner(owner)
        if any(result.values()):
            report[owner] = result
    if report:
        logger.info("research tidy: %s", {o: {k: len(v) for k, v in r.items()} for o, r in report.items()})
    return report


