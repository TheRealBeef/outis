"""Research project CRUD and generated docs.

Owner-scoped: another owner's project reads as None / False / empty.
"""
from __future__ import annotations

import html
import json
import logging
import re
import uuid
from typing import Any, Dict, Iterable, List, Optional, Tuple

from sqlalchemy import func

from core import private_chats
from core.database import (
    Document, DocumentComment, DocumentFolder, DocumentVersion, ResearchDraft, ResearchEvent,
    ResearchFinding, ResearchProject, ResearchSource, SessionLocal, contains_words, utcnow_naive,
)
from src.constants import (
    DOCUMENT_FOLDER_NAME_MAX_CHARS, RESEARCH_PROJECT_PHASES, RESEARCH_PROJECT_STATUSES,
    RESEARCH_SOURCE_CLASSES, RESEARCH_SOURCES_PER_DOC,
)
from src.research.spec import ResearchSpec
from core.jsonutil import loads_or

logger = logging.getLogger(__name__)

GENERATED_DOC_KINDS = ("brief", "sources", "findings", "outline", "log")
READ_ONLY_KINDS = GENERATED_DOC_KINDS + ("summary",)
DOC_KINDS = GENERATED_DOC_KINDS + ("draft", "final", "summary")
_KIND_ORDER = {k: i for i, k in enumerate(("brief", "final", "summary", "draft", "sources",
                                            "findings", "outline", "log"))}
_CONFIDENCE_WORDS = {"high": 0.9, "medium": 0.6, "low": 0.3}
_ID_RE = re.compile(r"^[A-Za-z0-9_.-]{1,128}$")
_TERMINAL_STATUSES = ("done", "error", "cancelled")


# ── helpers ───────────────────────────────────────────────────────────────
def _new_id(prefix: str) -> str:
    return f"{prefix}-{uuid.uuid4().hex[:16]}"


def _iso(dt) -> Optional[str]:
    from core.database import utc_iso
    return utc_iso(dt, z=True)


def _owner(owner: Optional[str]) -> str:
    return owner or ""


def _dumps(value: Any) -> str:
    return json.dumps(value, ensure_ascii=False)


def _project_row(db, owner: Optional[str], project_id: str) -> Optional[ResearchProject]:
    if not project_id:
        return None
    return (db.query(ResearchProject)
            .filter(ResearchProject.id == project_id, ResearchProject.owner == _owner(owner))
            .first())


def _spec(project: ResearchProject) -> ResearchSpec:
    return ResearchSpec.from_dict(loads_or(project.spec_json, {}))


def _format_label(fmt: str) -> str:
    return (fmt or "full_report").replace("_", " ")


def _project_docs(db, project: ResearchProject, *, include_inactive: bool = False) -> List[Document]:
    if not project.folder_id:
        return []
    q = db.query(Document).filter(Document.folder_id == project.folder_id,
                                  Document.research_kind.isnot(None))
    if not include_inactive:
        q = q.filter(Document.is_active == True)  # noqa: E712
    return q.all()


def _clean_image(url: Any) -> Optional[str]:
    from src.research.synth import clean_image_url
    return clean_image_url(url)


def _clean_images(items: Any) -> Optional[str]:
    """Source page's in-article figures, https only."""
    from webexplorer.figures import clean_caption
    from src.constants import RESEARCH_IMAGE_CAPTION_MAX_CHARS, RESEARCH_SOURCE_IMAGES_MAX
    out, seen = [], set()
    for item in items if isinstance(items, list) else []:
        url = _clean_image(item.get("url")) if isinstance(item, dict) else None
        if url and url not in seen and len(out) < RESEARCH_SOURCE_IMAGES_MAX:
            seen.add(url)
            row = {"url": url, "kind": "inline" if item.get("kind") == "inline" else "figure"}
            for key in ("caption", "alt", "title", "context"):
                text = clean_caption(item.get(key))[:RESEARCH_IMAGE_CAPTION_MAX_CHARS]
                if text:
                    row[key] = text
            row.setdefault("caption", "")
            out.append(row)
    return _dumps(out) if out else None


def _md_to_richtext(markdown_text: str) -> str:
    import markdown as _md
    from src.documents.extras import sanitize_for_pdf
    rendered = _md.markdown(markdown_text or "", extensions=["extra", "sane_lists"])
    return sanitize_for_pdf(rendered)


def _mirror(project: ResearchProject) -> None:
    """re-render project notebook pages."""
    try:
        from src.research import vault as research_vault
        research_vault.mark_dirty(project.owner, project.id)
    except Exception:
        logger.debug("research notebook mirror not scheduled", exc_info=True)


def _write_doc(db, project: ResearchProject, kind: str, title: str, content: str, *,
               language: str = "markdown", match_title: bool = False,
               doc: Optional[Document] = None, new: bool = False, summary: str = "") -> Document:
    """Create or re-render one project doc; changed = new "ai" version."""
    _mirror(project)
    if doc is None and not new:
        q = db.query(Document).filter(Document.folder_id == project.folder_id,
                                      Document.research_kind == kind,
                                      Document.is_active == True)  # noqa: E712
        if match_title:
            q = q.filter(Document.title == title)
        doc = q.order_by(Document.created_at.asc()).first() if project.folder_id else None
    if doc is None:
        doc = Document(id=str(uuid.uuid4()), session_id=None, title=title, language=language,
                       current_content=content, version_count=1, is_active=True,
                       owner=project.owner or None, folder_id=project.folder_id,
                       area="research", research_kind=kind)
        db.add(doc)
        db.add(DocumentVersion(id=str(uuid.uuid4()), document_id=doc.id, version_number=1,
                               content=content, summary=summary or f"Generated {kind}", source="ai"))
        return doc
    if doc.current_content == content and doc.title == title:
        return doc
    new_ver = (doc.version_count or 1) + 1
    doc.current_content = content
    doc.title = title
    doc.language = language
    doc.version_count = new_ver
    db.add(DocumentVersion(id=str(uuid.uuid4()), document_id=doc.id, version_number=new_ver,
                           content=content, summary=summary or f"Re-rendered {kind}", source="ai"))
    return doc


def _source_numbers(db, project_id: str) -> Dict[str, int]:
    """Stable [S#] numbers: insertion order."""
    rows = (db.query(ResearchSource.id).filter(ResearchSource.project_id == project_id)
            .order_by(ResearchSource.created_at.asc(), ResearchSource.id.asc()).all())
    return {sid: i + 1 for i, (sid,) in enumerate(rows)}


def _included(spec: ResearchSpec, source_class: str, score: int, override: Optional[str],
              agent_excluded: bool = False) -> bool:
    if override == "include":
        return True
    if override == "exclude":
        return False
    if agent_excluded:  # User choice wins, policy doesn't
        return False
    return source_class not in spec.source_policy.exclude and score >= spec.source_policy.min_score


# ── serializers ───────────────────────────────────────────────────────────
def _summary_dict(p: ResearchProject) -> Dict[str, Any]:
    return {
        "id": p.id, "title": p.title, "question": p.question, "status": p.status, "phase": p.phase,
        "pinned": bool(p.pinned), "archived": bool(p.archived), "folder_id": p.folder_id,
        "format": loads_or(p.spec_json, {}).get("format") or "full_report",
        "created_at": _iso(p.created_at), "updated_at": _iso(p.updated_at),
        "finished_at": _iso(p.finished_at),
    }


def _draft_format(d: ResearchDraft) -> str:
    """Draft's format.  agent's pick for "auto"."""
    data = loads_or(d.spec_json, {})
    return (data.get("resolved") or {}).get("format") or data.get("format") or "full_report"


def _draft_dict(d: ResearchDraft) -> Dict[str, Any]:
    data = loads_or(d.spec_json, {})
    resolved = data.get("resolved") or {}
    return {
        "id": d.id, "number": d.number, "doc_id": d.doc_id, "status": d.status,
        "format": _draft_format(d),
        "feedback": d.feedback, "parent_draft_id": d.parent_draft_id,
        "check_report": loads_or(d.check_report_json, {}), "created_at": _iso(d.created_at),
        "resolved_format": _draft_format(d), "resolved_style": resolved.get("style") or "",
        "resolved_length": resolved.get("length") or data.get("length") or "",
        "style": data.get("style") or "", "agent_choice": data.get("agent_choice") or {},
    }


def _source_dict(s: ResearchSource, finding_count: int = 0) -> Dict[str, Any]:
    return {
        "id": s.id, "kind": s.kind, "url": s.url, "doc_id": s.doc_id, "upload_id": s.upload_id,
        "title": s.title, "source_class": s.source_class,
        "class_reasons": loads_or(s.class_reasons_json, []), "score": int(s.score or 0),
        "included": bool(s.included), "user_override": s.user_override, "topic": s.topic,
        "published": s.published, "finding_count": finding_count,
        "image": s.image_url,
        "images": loads_or(s.images_json, []),
        "agent_excluded": bool(s.agent_excluded), "agent_reason": s.agent_reason, "revision": s.revision,
    }


def _finding_dict(f: ResearchFinding) -> Dict[str, Any]:
    return {
        "id": f.id, "source_id": f.source_id, "claim": f.claim, "quote": f.quote,
        "quote_verified": bool(f.quote_verified), "confidence": f.confidence, "topic": f.topic,
        "round": int(f.round or 1), "focus": f.focus, "group_id": f.group_id,
        "contradicts": loads_or(f.contradicts_json, []), "status": f.status,
        "drop_reason": f.drop_reason, "history": loads_or(f.history_json, []), "revision": f.revision,
    }


def _doc_ref(doc: Document) -> Dict[str, Any]:
    return {"doc_id": doc.id, "kind": doc.research_kind, "title": doc.title or "",
            "read_only": doc.research_kind in READ_ONLY_KINDS, "archived": bool(doc.archived)}


def _pending_proposals(owner: Optional[str], project_id: str) -> int:
    """Follow-up proposals awaiting approval."""
    from core.database import PendingDraft
    with SessionLocal() as db:
        return (db.query(func.count(PendingDraft.draft_id))
                .filter(PendingDraft.owner == _owner(owner), PendingDraft.session_id == project_id,
                        PendingDraft.source == "research", PendingDraft.status == "pending").scalar()) or 0


def _project_out(db, p: ResearchProject) -> Dict[str, Any]:
    out = _summary_dict(p)
    spec = _spec(p)
    docs = sorted(_project_docs(db, p), key=lambda d: (_KIND_ORDER.get(d.research_kind, 99),
                                                        d.title or ""))
    drafts = (db.query(ResearchDraft).filter(ResearchDraft.project_id == p.id)
              .order_by(ResearchDraft.number.asc()).all())
    n_sources = db.query(func.count(ResearchSource.id)).filter(ResearchSource.project_id == p.id).scalar()
    n_included = (db.query(func.count(ResearchSource.id))
                  .filter(ResearchSource.project_id == p.id, ResearchSource.included == True)  # noqa: E712
                  .scalar())
    n_findings = (db.query(func.count(ResearchFinding.id))
                  .filter(ResearchFinding.project_id == p.id, ResearchFinding.status == "active").scalar())
    n_changes = (db.query(func.count(ResearchEvent.id))
                 .filter(ResearchEvent.project_id == p.id, ResearchEvent.change.isnot(None)).scalar())
    doc_ids = [d.id for d in docs]
    open_comments = 0
    if doc_ids:
        open_comments = (db.query(func.count(DocumentComment.id))
                         .filter(DocumentComment.document_id.in_(doc_ids),
                                 DocumentComment.parent_id.is_(None),
                                 DocumentComment.status == "open").scalar())
    out.update({
        "spec": spec.to_dict(), "spec_text": spec.describe(),
        "questions": loads_or(p.questions_json, []), "current_draft_id": p.current_draft_id,
        "docs": [_doc_ref(d) for d in docs],
        "counts": {"sources": int(n_sources or 0), "sources_included": int(n_included or 0),
                   "findings": int(n_findings or 0), "drafts": len(drafts),
                   "open_comments": int(open_comments or 0),
                   "pending_proposals": _pending_proposals(p.owner, p.id),
                   "changes": int(n_changes or 0)},
        "drafts": [_draft_dict(d) for d in drafts],
        "run_id": p.run_id, "error": p.error, "tidied_at": _iso(p.tidied_at),
    })
    try:
        from src.research import vault as research_vault
        out["notebook_path"] = research_vault.index_path(p.owner, p.id)
        out["report_path"] = research_vault.page_path(p.owner, p.id, "report")
    except Exception:
        out["notebook_path"] = out["report_path"] = None
    try:
        from src.automations import notebook_jobs
        filed = notebook_jobs.research_filed(p.owner, p.id)
        out["wiki_filed"] = {"pages": len(filed["page_ids"]), "at": filed["at"]} if filed["runs"] else None
    except Exception:
        out["wiki_filed"] = None
    return out


# ── folders ───────────────────────────────────────────────────────────────
def _folder_name(title: str) -> str:
    return (title or "Untitled research").strip()[:DOCUMENT_FOLDER_NAME_MAX_CHARS] or "Untitled research"


def _research_parent(db, owner: Optional[str], folder_id: Optional[str]) -> Optional[str]:
    if not folder_id:
        return None
    row = (db.query(DocumentFolder)
           .filter(DocumentFolder.id == folder_id, DocumentFolder.owner == _owner(owner),
                   DocumentFolder.area == "research").first())
    return row.id if row else None


# ── projects ──────────────────────────────────────────────────────────────
def create_project(owner: str, question: str, spec: ResearchSpec, *, title: str = "",
                   folder_id: Optional[str] = None, session_id: Optional[str] = None,
                   project_id: Optional[str] = None) -> Dict[str, Any]:
    """New project + Research folder -> ProjectOut.

    Other owner's project_id -> ValueError (ids global).
    """
    if private_chats.private_work(session_id):
        raise ValueError(private_chats.NO_RESEARCH)
    question = (question or "").strip()
    title = (title or "").strip() or (question[:80] + ("…" if len(question) > 80 else "")) or "Untitled research"
    with SessionLocal() as db:
        if project_id:
            if not _ID_RE.match(project_id):
                raise ValueError("invalid project id")
            existing = db.query(ResearchProject).filter(ResearchProject.id == project_id).first()
            if existing is not None:
                if existing.owner != _owner(owner):
                    raise ValueError("project id in use")
                return _project_out(db, existing)
        pid = project_id or _new_id("rp")
        folder = DocumentFolder(id=_new_id("fld"), owner=_owner(owner),
                                parent_id=_research_parent(db, owner, folder_id),
                                name=_folder_name(title), area="research")
        db.add(folder)
        project = ResearchProject(id=pid, owner=_owner(owner), folder_id=folder.id, title=title,
                                  question=question, spec_json=_dumps(spec.to_dict()),
                                  status="draft", session_id=session_id or None)
        db.add(project)
        db.commit()
        return _project_out(db, project)


def get_project(owner: str, project_id: str) -> Optional[Dict[str, Any]]:
    """ProjectOut with docs, counts, drafts."""
    with SessionLocal() as db:
        p = _project_row(db, owner, project_id)
        return _project_out(db, p) if p else None


def list_projects(owner: str, *, search: str = "", archived: bool = False,
                  pinned: Optional[bool] = None, status: Optional[str] = None,
                  limit: int = 50, offset: int = 0) -> Dict[str, Any]:
    limit = max(1, min(200, int(limit or 50)))
    offset = max(0, int(offset or 0))
    with SessionLocal() as db:
        q = db.query(ResearchProject).filter(ResearchProject.owner == _owner(owner),
                                             ResearchProject.archived == bool(archived))
        if pinned is not None:
            q = q.filter(ResearchProject.pinned == bool(pinned))
        if status:
            q = q.filter(ResearchProject.status == status)
        if search:
            q = q.filter(contains_words(search, ResearchProject.title, ResearchProject.question))
        total = q.count()
        rows = (q.order_by(ResearchProject.pinned.desc(), ResearchProject.updated_at.desc())
                .offset(offset).limit(limit).all())
        return {"projects": [_summary_dict(p) for p in rows], "total": total}


_UPDATABLE = {"status", "phase", "questions", "error", "run_id", "current_draft_id", "pinned",
              "archived", "title", "finished_at", "tidied_at", "session_id", "spec", "question"}


def _set_archived(db, p: ResearchProject, archived: bool) -> None:
    p.archived = archived
    if not archived:
        if p.tidied_at is not None:
            p.pinned = True
        p.tidied_at = None
    folder = db.query(DocumentFolder).filter(DocumentFolder.id == p.folder_id).first() if p.folder_id else None
    if folder is not None:
        folder.archived = archived
    for doc in _project_docs(db, p):
        doc.archived = archived


def set_project(owner: str, project_id: str, **fields: Any) -> bool:
    """``update_project`` without building the project view (the pipeline's phase updates: ~11 queries each, 30+
    per run, result unused). False when no such project."""
    return update_project(owner, project_id, _view=False, **fields) is not None


def update_project(owner: str, project_id: str, _view: bool = True, **fields: Any) -> Optional[Dict[str, Any]]:
    """Update project fields. Unknown field / bad status -> ValueError."""
    unknown = set(fields) - _UPDATABLE
    if unknown:
        raise ValueError(f"unknown project fields: {', '.join(sorted(unknown))}")
    with SessionLocal() as db:
        p = _project_row(db, owner, project_id)
        if p is None:
            return None
        if "status" in fields:
            if fields["status"] not in RESEARCH_PROJECT_STATUSES:
                raise ValueError(f"invalid status {fields['status']!r}")
            p.status = fields["status"]
            if p.status in _TERMINAL_STATUSES and p.finished_at is None and "finished_at" not in fields:
                p.finished_at = utcnow_naive()
        if "phase" in fields:
            if fields["phase"] is not None and fields["phase"] not in RESEARCH_PROJECT_PHASES:
                raise ValueError(f"invalid phase {fields['phase']!r}")
            p.phase = fields["phase"]
        if "questions" in fields:
            p.questions_json = _dumps(fields["questions"] or [])
        if "spec" in fields:
            spec = fields["spec"]
            p.spec_json = _dumps(spec.to_dict() if isinstance(spec, ResearchSpec) else dict(spec or {}))
        for key in ("error", "run_id", "current_draft_id", "session_id", "finished_at", "tidied_at", "question"):
            if key in fields:
                setattr(p, key, fields[key])
        if "pinned" in fields:
            p.pinned = bool(fields["pinned"])
        if "archived" in fields:
            _set_archived(db, p, bool(fields["archived"]))
        if "title" in fields:
            p.title = (str(fields["title"] or "").strip() or p.title)[:300]
            folder = db.query(DocumentFolder).filter(DocumentFolder.id == p.folder_id).first() if p.folder_id else None
            if folder is not None:
                folder.name = _folder_name(p.title)
        p.updated_at = utcnow_naive()
        db.commit()
        _mirror(p)
        return _project_out(db, p) if _view else {}


def _purge_project_rows(db, project_id: str) -> None:
    for model in (ResearchEvent, ResearchFinding, ResearchDraft, ResearchSource):
        db.query(model).filter(model.project_id == project_id).delete(synchronize_session=False)


def _trash_doc(doc: Document) -> None:
    """Soft delete to Trash; restored doc is ordinary Library doc."""
    doc.is_active = False
    doc.folder_id = None
    doc.area = "library"
    doc.research_kind = None
    doc.archived = False


def delete_project(owner: str, project_id: str) -> Optional[int]:
    """Delete project, rows and docs (docs to Trash); returns docs deleted."""
    with SessionLocal() as db:
        p = _project_row(db, owner, project_id)
        if p is None:
            return None
        docs = _project_docs(db, p)
        for doc in docs:
            _trash_doc(doc)
        _purge_project_rows(db, p.id)
        folder_id = p.folder_id
        db.delete(p)
        db.flush()
        if folder_id:
            db.query(DocumentFolder).filter(DocumentFolder.id == folder_id).delete(synchronize_session=False)
        db.commit()
        try:
            from src.research import images as research_images
            research_images.release_topic(owner, project_id)
        except Exception:
            logger.warning("Research images of %s not removed", project_id, exc_info=True)
        try:
            from src.research import vault as research_vault
            research_vault.remove_project(owner, project_id)
        except Exception:
            logger.warning("Research notebook pages of %s not removed", project_id, exc_info=True)
        return len(docs)


# ── structured rows ───────────────────────────────────────────────────────
def add_sources(owner: str, project_id: str, sources: List[Dict[str, Any]]) -> List[str]:
    """Insert sources; existing URL / doc returns existing id.

    Ids in input order; [] for another owner's project.
    """
    with SessionLocal() as db:
        p = _project_row(db, owner, project_id)
        if p is None:
            return []
        spec = _spec(p)
        existing = db.query(ResearchSource).filter(ResearchSource.project_id == p.id).all()
        by_key = {}
        for s in existing:
            by_key[("url", s.url)] = s.id if s.url else None
            if s.doc_id:
                by_key[("doc", s.doc_id)] = s.id
            if s.upload_id:
                by_key[("upload", s.upload_id)] = s.id
        by_key.pop(("url", None), None)
        ids: List[str] = []
        now = utcnow_naive()
        for raw in sources or []:
            if not isinstance(raw, dict):
                continue
            url = (raw.get("url") or None)
            keys = [k for k in (("url", url), ("doc", raw.get("doc_id")), ("upload", raw.get("upload_id")))
                    if k[1]]
            hit = next((by_key[k] for k in keys if by_key.get(k)), None)
            if hit:
                ids.append(hit)
                continue
            cls_name = raw.get("source_class") or raw.get("class") or "unknown"
            if cls_name not in RESEARCH_SOURCE_CLASSES:
                cls_name = "unknown"
            try:
                score = int(raw.get("score")) if raw.get("score") is not None else spec.source_policy.weight(cls_name)
            except (TypeError, ValueError):
                score = spec.source_policy.weight(cls_name)
            override = raw.get("user_override") if raw.get("user_override") in ("include", "exclude") else None
            kind = raw.get("kind") if raw.get("kind") in ("web", "library", "upload") else "web"
            included = raw["included"] if isinstance(raw.get("included"), bool) else _included(spec, cls_name, score, override)
            row = ResearchSource(
                id=_new_id("rs"),
                project_id=p.id, kind=kind, url=url, doc_id=raw.get("doc_id"), upload_id=raw.get("upload_id"),
                title=(raw.get("title") or None), source_class=cls_name,
                class_reasons_json=_dumps([str(r) for r in (raw.get("class_reasons") or [])]),
                score=score, included=bool(included), user_override=override, topic=raw.get("topic") or None,
                retrieval=raw.get("retrieval"), published=raw.get("published"),
                image_url=_clean_image(raw.get("image")),
                images_json=_clean_images(raw.get("images")),
                fetched_at=raw.get("fetched_at") or now, revision=_revision_of(raw),
            )
            db.add(row)
            db.flush()
            for k in keys:
                by_key[k] = row.id
            ids.append(row.id)
        p.updated_at = now
        db.commit()
        return ids


def _finding_counts(db, project_id: str) -> Dict[str, int]:
    rows = (db.query(ResearchFinding.source_id, func.count(ResearchFinding.id))
            .filter(ResearchFinding.project_id == project_id, ResearchFinding.status == "active")
            .group_by(ResearchFinding.source_id).all())
    return {sid: n for sid, n in rows if sid}


def list_sources(owner: str, project_id: str) -> List[Dict[str, Any]]:
    with SessionLocal() as db:
        p = _project_row(db, owner, project_id)
        if p is None:
            return []
        counts = _finding_counts(db, p.id)
        rows = (db.query(ResearchSource).filter(ResearchSource.project_id == p.id)
                .order_by(ResearchSource.created_at.asc(), ResearchSource.id.asc()).all())
        return [_source_dict(s, counts.get(s.id, 0)) for s in rows]


_KEEP = object()


def set_source_override(owner: str, project_id: str, source_id: str, *,
                        override: Optional[str] = _KEEP,  # type: ignore[assignment]
                        source_class: Optional[str] = None) -> Optional[Dict[str, Any]]:
    """User include/exclude (None = classifier) and/or reclassification."""
    if override is not _KEEP and override not in (None, "include", "exclude"):
        raise ValueError("override must be include, exclude or null")
    if source_class is not None and source_class not in RESEARCH_SOURCE_CLASSES:
        raise ValueError("unknown source class")
    with SessionLocal() as db:
        p = _project_row(db, owner, project_id)
        if p is None:
            return None
        s = (db.query(ResearchSource)
             .filter(ResearchSource.id == source_id, ResearchSource.project_id == p.id).first())
        if s is None:
            return None
        spec = _spec(p)
        if source_class is not None and source_class != s.source_class:
            s.source_class = source_class
            s.score = spec.source_policy.weight(source_class)
            reasons = loads_or(s.class_reasons_json, [])
            reasons.append(f"reclassified by user as {source_class}")
            s.class_reasons_json = _dumps(reasons)
        if override is not _KEEP:
            s.user_override = override
        s.included = _included(spec, s.source_class, int(s.score or 0), s.user_override, bool(s.agent_excluded))
        p.updated_at = utcnow_naive()
        db.commit()
        return _source_dict(s, _finding_counts(db, p.id).get(s.id, 0))


def source_override_state(owner: str, project_id: str, source_id: str) -> Optional[Dict[str, Any]]:
    """A source's user override and class (set_source Undo), None if not found."""
    with SessionLocal() as db:
        p = _project_row(db, owner, project_id)
        s = None if p is None else (db.query(ResearchSource)
                                    .filter(ResearchSource.id == source_id, ResearchSource.project_id == p.id).first())
        return None if s is None else {"override": s.user_override, "source_class": s.source_class}


def undo_source_override(owner: str, *, project_id: str, source_id: str, override: Optional[str],
                         source_class: Optional[str]) -> None:
    """Undo of one set_source (src/data/bulk_tidy._INTERNAL_UNDO): old override and class."""
    if set_source_override(owner, project_id, source_id, override=override, source_class=source_class) is None:
        raise ValueError("source not found")


def _confidence(value: Any) -> Optional[float]:
    if value is None or value == "":
        return None
    if isinstance(value, str) and value.lower() in _CONFIDENCE_WORDS:
        return _CONFIDENCE_WORDS[value.lower()]
    try:
        return max(0.0, min(1.0, float(value)))
    except (TypeError, ValueError):
        return None


def add_findings(owner: str, project_id: str, findings: List[Dict[str, Any]]) -> List[str]:
    """Insert findings; returns new ids."""
    with SessionLocal() as db:
        p = _project_row(db, owner, project_id)
        if p is None:
            return []
        source_ids = {sid for (sid,) in db.query(ResearchSource.id).filter(ResearchSource.project_id == p.id)}
        ids: List[str] = []
        for raw in findings or []:
            if not isinstance(raw, dict) or not str(raw.get("claim") or "").strip():
                continue
            status = raw.get("status") if raw.get("status") in ("active", "merged", "dropped") else "active"
            try:
                rnd = max(1, int(raw.get("round") or 1))
            except (TypeError, ValueError):
                rnd = 1
            row = ResearchFinding(
                id=_new_id("rf"), project_id=p.id,
                source_id=raw.get("source_id") if raw.get("source_id") in source_ids else None,
                claim=str(raw["claim"]).strip(), quote=raw.get("quote") or None,
                quote_verified=bool(raw.get("quote_verified")), confidence=_confidence(raw.get("confidence")),
                topic=raw.get("topic") or None, round=rnd, focus=raw.get("focus") or None,
                group_id=raw.get("group_id") or None,
                contradicts_json=_dumps([str(x) for x in (raw.get("contradicts") or [])]),
                status=status, revision=_revision_of(raw),
            )
            db.add(row)
            ids.append(row.id)
        p.updated_at = utcnow_naive()
        db.commit()
        return ids


def update_findings(owner: str, project_id: str, updates: Dict[str, Dict[str, Any]]) -> int:
    """Consolidation updates per finding id. Returns rows changed."""
    with SessionLocal() as db:
        p = _project_row(db, owner, project_id)
        if p is None or not updates:
            return 0
        rows = (db.query(ResearchFinding)
                .filter(ResearchFinding.project_id == p.id, ResearchFinding.id.in_(list(updates))).all())
        for f in rows:
            u = updates.get(f.id) or {}
            if u.get("status") in ("active", "merged", "dropped"):
                f.status = u["status"]
            for key in ("group_id", "topic"):
                if key in u:
                    setattr(f, key, u[key] or None)
            if "contradicts" in u:
                f.contradicts_json = _dumps([str(x) for x in (u["contradicts"] or [])])
            if "quote_verified" in u:
                f.quote_verified = bool(u["quote_verified"])
            if "confidence" in u:
                f.confidence = _confidence(u["confidence"])
        db.commit()
        return len(rows)


def list_findings(owner: str, project_id: str, *, include_dropped: bool = False) -> List[Dict[str, Any]]:
    with SessionLocal() as db:
        p = _project_row(db, owner, project_id)
        if p is None:
            return []
        q = db.query(ResearchFinding).filter(ResearchFinding.project_id == p.id)
        if not include_dropped:
            q = q.filter(ResearchFinding.status == "active")
        return [_finding_dict(f) for f in q.order_by(ResearchFinding.created_at.asc(), ResearchFinding.id.asc())]


def add_draft(owner: str, project_id: str, spec: ResearchSpec, *, feedback: str = "",
              parent_draft_id: Optional[str] = None) -> Dict[str, Any]:
    """New draft row (status writing), next number. {} for another owner's project."""
    with SessionLocal() as db:
        p = _project_row(db, owner, project_id)
        if p is None:
            return {}
        last = db.query(func.max(ResearchDraft.number)).filter(ResearchDraft.project_id == p.id).scalar()
        if parent_draft_id and not (db.query(ResearchDraft.id)
                                    .filter(ResearchDraft.id == parent_draft_id,
                                            ResearchDraft.project_id == p.id).first()):
            parent_draft_id = None
        d = ResearchDraft(id=_new_id("rd"), project_id=p.id, number=int(last or 0) + 1,
                          spec_json=_dumps(spec.to_dict()), feedback=feedback or None,
                          parent_draft_id=parent_draft_id, status="writing")
        db.add(d)
        p.updated_at = utcnow_naive()
        db.commit()
        return _draft_dict(d)


def _draft_row(db, owner: Optional[str], draft_id: str) -> Tuple[Optional[ResearchDraft], Optional[ResearchProject]]:
    d = db.query(ResearchDraft).filter(ResearchDraft.id == draft_id).first() if draft_id else None
    if d is None:
        return None, None
    p = _project_row(db, owner, d.project_id)
    return (d, p) if p else (None, None)


def update_draft(owner: str, draft_id: str, **fields: Any) -> Optional[Dict[str, Any]]:
    """Update draft fields. Resolved / agent_choice in spec snapshot."""
    allowed = {"markdown", "outline", "finding_ids", "check_report", "status", "doc_id", "feedback",
               "resolved", "agent_choice"}
    unknown = set(fields) - allowed
    if unknown:
        raise ValueError(f"unknown draft fields: {', '.join(sorted(unknown))}")
    if "status" in fields and fields["status"] not in ("writing", "done", "error"):
        raise ValueError(f"invalid draft status {fields['status']!r}")
    with SessionLocal() as db:
        d, p = _draft_row(db, owner, draft_id)
        if d is None:
            return None
        for key in ("markdown", "status", "doc_id", "feedback"):
            if key in fields:
                setattr(d, key, fields[key])
        if "outline" in fields:
            d.outline_json = _dumps(fields["outline"])
        if "finding_ids" in fields:
            d.finding_ids_json = _dumps(list(fields["finding_ids"] or []))
        if "check_report" in fields:
            d.check_report_json = _dumps(fields["check_report"] or {})
        if "resolved" in fields or "agent_choice" in fields:
            snap = loads_or(d.spec_json, {})
            for key in ("resolved", "agent_choice"):
                if key in fields:
                    snap[key] = fields[key] or {}
            d.spec_json = _dumps(snap)
        p.updated_at = utcnow_naive()
        db.commit()
        return _draft_dict(d)


def log_event(project_id: str, phase: str, *, message: str = "", elapsed_ms: Optional[int] = None,
              counts: Optional[Dict[str, Any]] = None, error: Optional[str] = None) -> None:
    with SessionLocal() as db:
        if not db.query(ResearchProject.id).filter(ResearchProject.id == project_id).first():
            return
        db.add(ResearchEvent(project_id=project_id, phase=str(phase or "")[:60], message=message or None,
                             elapsed_ms=elapsed_ms, counts_json=_dumps(counts) if counts else None,
                             error=error or None))
        db.commit()


def list_events(owner: str, project_id: str) -> List[Dict[str, Any]]:
    with SessionLocal() as db:
        p = _project_row(db, owner, project_id)
        if p is None:
            return []
        rows = (db.query(ResearchEvent).filter(ResearchEvent.project_id == p.id)
                .order_by(ResearchEvent.id.asc()).all())
        return [{"id": e.id, "phase": e.phase, "message": e.message, "elapsed_ms": e.elapsed_ms,
                 "counts": loads_or(e.counts_json, {}), "error": e.error, "created_at": _iso(e.created_at),
                 "change": e.change, "revision": e.revision}
                for e in rows]


# ── revision rounds ───────────────────────────────────────────────────────
# each change = revertible ResearchEvent; user_override wins
REVISION_CHANGES = ("exclude_source", "drop_finding", "revise_finding")
_REASON_MAX = 500


def _revision_of(raw: Dict[str, Any]) -> Optional[int]:
    try:
        value = int(raw.get("revision")) if raw.get("revision") is not None else None
    except (TypeError, ValueError):
        return None
    return value if value and value > 0 else None


def _reason(text: Any) -> str:
    return " ".join(str(text or "").split())[:_REASON_MAX]


def _change_event(db, p: ResearchProject, change: str, target_id: str, reason: str, revision: Optional[int],
                  data: Dict[str, Any]) -> ResearchEvent:
    event = ResearchEvent(project_id=p.id, phase="review", message=reason or None, change=change,
                          target_id=target_id, data_json=_dumps(data), revision=revision)
    db.add(event)
    p.updated_at = utcnow_naive()
    return event


def _change_dict(e: ResearchEvent, label: str = "") -> Dict[str, Any]:
    return {"id": e.id, "change": e.change, "target_id": e.target_id, "reason": e.message or "",
            "revision": e.revision, "data": loads_or(e.data_json, {}), "label": label,
            "reverted": e.reverted_at is not None, "reverted_at": _iso(e.reverted_at),
            "created_at": _iso(e.created_at)}


def next_revision(owner: str, project_id: str) -> int:
    """1 + highest revision number in project (0 for another owner's)."""
    with SessionLocal() as db:
        p = _project_row(db, owner, project_id)
        if p is None:
            return 0
        last = [db.query(func.max(m.revision)).filter(m.project_id == p.id).scalar()
                for m in (ResearchEvent, ResearchSource, ResearchFinding)]
        return max([int(x or 0) for x in last] + [0]) + 1


def agent_exclude_source(owner: str, project_id: str, source_id: str, reason: str, *,
                         revision: Optional[int] = None) -> Optional[Dict[str, Any]]:
    """Exclude source on review's word; None if user-overridden or n/a."""
    with SessionLocal() as db:
        p = _project_row(db, owner, project_id)
        if p is None:
            return None
        s = (db.query(ResearchSource)
             .filter(ResearchSource.id == source_id, ResearchSource.project_id == p.id).first())
        if s is None or s.user_override or s.agent_excluded:
            return None
        reason = _reason(reason) or "excluded by a revision"
        before = bool(s.included)
        s.agent_excluded = True
        s.agent_reason = reason
        s.included = _included(_spec(p), s.source_class, int(s.score or 0), s.user_override, True)
        event = _change_event(db, p, "exclude_source", s.id, reason, revision,
                              {"title": s.title or s.url or "", "included_before": before})
        db.commit()
        return _change_dict(event, s.title or s.url or "")


def drop_finding(owner: str, project_id: str, finding_id: str, reason: str, *,
                 revision: Optional[int] = None) -> Optional[Dict[str, Any]]:
    """Soft drop, prior status kept; None if n/a."""
    with SessionLocal() as db:
        p = _project_row(db, owner, project_id)
        if p is None:
            return None
        f = (db.query(ResearchFinding)
             .filter(ResearchFinding.id == finding_id, ResearchFinding.project_id == p.id).first())
        if f is None or f.status == "dropped":
            return None
        reason = _reason(reason) or "dropped by a revision"
        f.prev_status = f.status
        f.status = "dropped"
        f.drop_reason = reason
        data: Dict[str, Any] = {"claim": f.claim, "status_before": f.prev_status}
        promoted = _promote_duplicate(db, p, f)
        if promoted is not None:
            data["promoted"] = promoted["id"]
            data["regrouped"] = promoted["members"]
        event = _change_event(db, p, "drop_finding", f.id, reason, revision, data)
        if promoted is not None:
            db.add(ResearchEvent(project_id=p.id, phase="review", revision=revision,
                                 message=f"Kept a duplicate in place of the dropped finding: {promoted['claim'][:200]}"))
        db.commit()
        return _change_dict(event, f.claim)


def _duplicate_rank(f: ResearchFinding) -> Tuple[bool, float, Any, str]:
    return (not f.quote_verified, -(f.confidence or 0), f.created_at or utcnow_naive(), f.id)


def _promote_duplicate(db, p: ResearchProject, kept: ResearchFinding) -> Optional[Dict[str, Any]]:
    """Dropped kept finding -> best duplicate takes over.

    None when no usable duplicate.
    """
    if kept.prev_status != "active":
        return None
    members = (db.query(ResearchFinding)
               .filter(ResearchFinding.project_id == p.id, ResearchFinding.group_id == kept.id,
                       ResearchFinding.id != kept.id, ResearchFinding.status == "merged").all())
    if not members:
        return None
    removed = {s.id for s in db.query(ResearchSource).filter(
        ResearchSource.project_id == p.id, ResearchSource.agent_excluded == True,  # noqa: E712
        ResearchSource.user_override.is_(None))}
    usable = sorted((m for m in members if m.source_id not in removed), key=_duplicate_rank)
    if not usable:
        return None
    best = usable[0]
    best.status = "active"
    for m in members:
        m.group_id = best.id
    return {"id": best.id, "claim": best.claim, "members": [m.id for m in members]}


def _restore_grouping(db, p: ResearchProject, f: ResearchFinding, data: Dict[str, Any]) -> None:
    """Undo _promote_duplicate."""
    if f.status != "active":
        return
    ids = [str(x) for x in (data.get("regrouped") or []) if x]
    if not ids:
        return
    for m in (db.query(ResearchFinding)
              .filter(ResearchFinding.project_id == p.id, ResearchFinding.id.in_(ids)).all()):
        m.group_id = f.id
        if m.status == "active":
            m.status = "merged"
        elif m.status == "dropped" and m.prev_status == "active":
            m.prev_status = "merged"
    f.group_id = f.id


def revise_finding(owner: str, project_id: str, finding_id: str, *, claim: Optional[str] = None,
                   confidence: Any = None, reason: str = "", revision: Optional[int] = None) -> Optional[Dict[str, Any]]:
    """Reword claim / confidence; prior version to history. None if unchanged."""
    with SessionLocal() as db:
        p = _project_row(db, owner, project_id)
        if p is None:
            return None
        f = (db.query(ResearchFinding)
             .filter(ResearchFinding.id == finding_id, ResearchFinding.project_id == p.id).first())
        if f is None or f.status == "dropped":
            return None
        new_claim = " ".join(str(claim or "").split())[:2000] or None
        new_conf = _confidence(confidence)
        if new_claim == f.claim:
            new_claim = None
        if new_conf is not None and f.confidence is not None and abs(new_conf - f.confidence) < 1e-9:
            new_conf = None
        if new_claim is None and new_conf is None:
            return None
        reason = _reason(reason) or "revised by a revision"
        before = {"claim": f.claim, "confidence": f.confidence}
        history = loads_or(f.history_json, [])
        history.append({**before, "reason": reason, "revision": revision, "at": _iso(utcnow_naive())})
        f.history_json = _dumps(history[-20:])
        if new_claim is not None:
            f.claim = new_claim
        if new_conf is not None:
            f.confidence = new_conf
        event = _change_event(db, p, "revise_finding", f.id, reason, revision,
                              {"before": before, "after": {"claim": f.claim, "confidence": f.confidence}})
        db.commit()
        return _change_dict(event, f.claim)


def _open_change(db, p: ResearchProject, change: str, target_id: str) -> Optional[ResearchEvent]:
    return (db.query(ResearchEvent)
            .filter(ResearchEvent.project_id == p.id, ResearchEvent.change == change,
                    ResearchEvent.target_id == target_id, ResearchEvent.reverted_at.is_(None))
            .order_by(ResearchEvent.id.desc()).first())


def _note_restore(db, p: ResearchProject, message: str) -> None:
    db.add(ResearchEvent(project_id=p.id, phase="review", message=message))
    p.updated_at = utcnow_naive()


def restore_source(owner: str, project_id: str, source_id: str) -> Optional[Dict[str, Any]]:
    """Undo agent exclusion (user overrides untouched)."""
    with SessionLocal() as db:
        p = _project_row(db, owner, project_id)
        if p is None:
            return None
        s = (db.query(ResearchSource)
             .filter(ResearchSource.id == source_id, ResearchSource.project_id == p.id).first())
        if s is None:
            return None
        if s.agent_excluded:
            s.agent_excluded = False
            s.agent_reason = None
            s.included = _included(_spec(p), s.source_class, int(s.score or 0), s.user_override)
            event = _open_change(db, p, "exclude_source", s.id)
            if event is not None:
                event.reverted_at = utcnow_naive()
            _note_restore(db, p, f"Restored source {(s.title or s.url or s.id)[:200]}")
            db.commit()
        return _source_dict(s, _finding_counts(db, p.id).get(s.id, 0))


def restore_finding(owner: str, project_id: str, finding_id: str) -> Optional[Dict[str, Any]]:
    """Undo revision drop (back to prior status)."""
    with SessionLocal() as db:
        p = _project_row(db, owner, project_id)
        if p is None:
            return None
        f = (db.query(ResearchFinding)
             .filter(ResearchFinding.id == finding_id, ResearchFinding.project_id == p.id).first())
        if f is None:
            return None
        if f.status == "dropped":
            f.status = f.prev_status if f.prev_status in ("active", "merged") else "active"
            f.prev_status = None
            f.drop_reason = None
            event = _open_change(db, p, "drop_finding", f.id)
            if event is not None:
                event.reverted_at = utcnow_naive()
                _restore_grouping(db, p, f, loads_or(event.data_json, {}))
            _note_restore(db, p, f"Restored finding: {f.claim[:200]}")
            db.commit()
        return _finding_dict(f)


def revert_change(owner: str, project_id: str, event_id: int) -> Optional[Dict[str, Any]]:
    """Revert one revision change by event id.

    None when not this project's; already reverted returned as is.
    """
    with SessionLocal() as db:
        p = _project_row(db, owner, project_id)
        if p is None:
            return None
        e = (db.query(ResearchEvent)
             .filter(ResearchEvent.id == int(event_id), ResearchEvent.project_id == p.id,
                     ResearchEvent.change.in_(REVISION_CHANGES)).first())
        if e is None:
            return None
        if e.reverted_at is not None:
            return _change_dict(e)
        change, target = e.change, e.target_id
    if change == "exclude_source":
        restore_source(owner, project_id, target)
    elif change == "drop_finding":
        restore_finding(owner, project_id, target)
    else:
        _revert_revision(owner, project_id, int(event_id))
    with SessionLocal() as db:
        e = db.query(ResearchEvent).filter(ResearchEvent.id == int(event_id)).first()
        if e is not None and e.reverted_at is None:
            e.reverted_at = utcnow_naive()
            db.commit()
        return _change_dict(e) if e is not None else None


def _revert_revision(owner: str, project_id: str, event_id: int) -> None:
    with SessionLocal() as db:
        p = _project_row(db, owner, project_id)
        e = db.query(ResearchEvent).filter(ResearchEvent.id == event_id).first()
        if p is None or e is None:
            return
        data = loads_or(e.data_json, {})
        before, after = data.get("before") or {}, data.get("after") or {}
        f = (db.query(ResearchFinding)
             .filter(ResearchFinding.id == e.target_id, ResearchFinding.project_id == p.id).first())
        if f is not None and f.claim == after.get("claim"):
            history = loads_or(f.history_json, [])
            history.append({"claim": f.claim, "confidence": f.confidence, "reason": "reverted",
                            "revision": e.revision, "at": _iso(utcnow_naive())})
            f.history_json = _dumps(history[-20:])
            f.claim = before.get("claim") or f.claim
            f.confidence = before.get("confidence")
        e.reverted_at = utcnow_naive()
        _note_restore(db, p, f"Reverted a revised finding: {str(before.get('claim') or '')[:200]}")
        db.commit()


def list_changes(owner: str, project_id: str) -> List[Dict[str, Any]]:
    """Revision changes, newest first, current title/claim as label."""
    with SessionLocal() as db:
        p = _project_row(db, owner, project_id)
        if p is None:
            return []
        rows = (db.query(ResearchEvent)
                .filter(ResearchEvent.project_id == p.id, ResearchEvent.change.in_(REVISION_CHANGES))
                .order_by(ResearchEvent.id.desc()).limit(500).all())
        sources = {s.id: s for s in db.query(ResearchSource).filter(ResearchSource.project_id == p.id)}
        findings = {f.id: f for f in db.query(ResearchFinding).filter(ResearchFinding.project_id == p.id)}
        out = []
        for e in rows:
            if e.change == "exclude_source":
                s = sources.get(e.target_id)
                label = (s.title or s.url or "") if s is not None else ""
            else:
                f = findings.get(e.target_id)
                label = f.claim if f is not None else ""
            out.append(_change_dict(e, label))
        return out


# ── generated documents ───────────────────────────────────────────────────
def _md_escape(text: Any) -> str:
    """Untrusted web text in generated markdown: no raw HTML, no table breaks."""
    value = html.escape(str(text or ""), quote=False)
    return value.replace("|", "\\|").replace("\n", " ").strip()


def _link(title: Optional[str], url: Optional[str]) -> str:
    label = _md_escape(title or url or "untitled")
    if url and re.match(r"^https?://", url):
        return f"[{label}](<{url.replace('>', '%3E').replace(' ', '%20')}>)"
    return label


def render_brief(owner: str, project_id: str) -> str:
    """Returns doc id ("" for another owner's project)."""
    with SessionLocal() as db:
        p = _project_row(db, owner, project_id)
        if p is None:
            return ""
        spec = _spec(p)
        lines = [f"# Brief — {_md_escape(p.title)}", "", "## Question", "", _md_escape(p.question) or "(none)", ""]
        rounds = loads_or(p.questions_json, [])
        for rnd in rounds:
            if not isinstance(rnd, dict):
                continue
            lines += [f"## Clarifying questions, round {rnd.get('round', 1)}", ""]
            answers = rnd.get("answers") or {}
            for q in rnd.get("questions") or []:
                if not isinstance(q, dict):
                    continue
                answer = answers.get(q.get("id")) if isinstance(answers, dict) else None
                if not answer:
                    answer = f"(default) {q.get('default')}" if q.get("default") else "(skipped)"
                lines.append(f"- **{_md_escape(q.get('text'))}** — {_md_escape(answer)}")
            if rnd.get("skipped"):
                lines.append("- Skipped: the defaults were used.")
            lines.append("")
        lines += ["## Specification", "", _md_escape(spec.describe()), ""]
        if spec.sections:
            lines += ["Sections:", ""] + [f"- {_md_escape(s)}" for s in spec.sections] + [""]
        if spec.category:
            lines += [f"Category: {_md_escape(spec.category)}", ""]
        doc = _write_doc(db, p, "brief", f"Brief — {p.title}", "\n".join(lines).rstrip() + "\n")
        db.commit()
        return doc.id


def _source_line(n: int, s: ResearchSource, findings: int) -> str:
    state = "included" if s.included else "excluded"
    if s.user_override:
        state += " (by you)"
    where = _link(s.title, s.url) if s.kind == "web" else f"{_md_escape(s.title or s.doc_id or s.upload_id)} ({s.kind})"
    reasons = "; ".join(_md_escape(r) for r in loads_or(s.class_reasons_json, []))
    return (f"| S{n} | {where} | {s.source_class.replace('_', ' ')} | {int(s.score or 0)} | {state} | "
            f"{findings} | {reasons} |")


_SOURCE_HEAD = ["| # | Source | Class | Score | Status | Findings | Why |",
                "| --- | --- | --- | --- | --- | --- | --- |"]


def render_sources(owner: str, project_id: str) -> List[str]:
    """"Sources" doc(s), split by topic above RESEARCH_SOURCES_PER_DOC."""
    with SessionLocal() as db:
        p = _project_row(db, owner, project_id)
        if p is None:
            return []
        rows = (db.query(ResearchSource).filter(ResearchSource.project_id == p.id)
                .order_by(ResearchSource.created_at.asc(), ResearchSource.id.asc()).all())
        counts = _finding_counts(db, p.id)
        removed = [(i + 1, s) for i, s in enumerate(rows) if s.agent_excluded and not s.user_override]
        removed_ids = {s.id for _n, s in removed}
        numbered = [(i + 1, s) for i, s in enumerate(rows) if s.id not in removed_ids]
        groups: List[Tuple[str, List[Tuple[int, ResearchSource]]]] = []
        if len(numbered) <= RESEARCH_SOURCES_PER_DOC:
            groups.append(("Sources", numbered))
        else:
            by_topic: Dict[str, List[Tuple[int, ResearchSource]]] = {}
            for n, s in numbered:
                by_topic.setdefault((s.topic or "General").strip() or "General", []).append((n, s))
            for topic in sorted(by_topic, key=str.lower):
                items = by_topic[topic]
                chunks = [items[i:i + RESEARCH_SOURCES_PER_DOC] for i in range(0, len(items), RESEARCH_SOURCES_PER_DOC)]
                for ci, chunk in enumerate(chunks):
                    suffix = f" ({ci + 1})" if len(chunks) > 1 else ""
                    groups.append((f"Sources — {topic}{suffix}", chunk))
        ids: List[str] = []
        titles = set()
        n_inc = sum(1 for s in rows if s.included)
        for title, items in groups:
            lines = [f"# {_md_escape(title)}", "",
                     f"{len(rows)} sources, {n_inc} included. Research: {_md_escape(p.title)}.", ""]
            if items:
                lines += _SOURCE_HEAD + [_source_line(n, s, counts.get(s.id, 0)) for n, s in items]
            else:
                lines.append("No sources yet.")
            if removed and title == groups[0][0]:
                lines += ["", "## Removed by revisions", ""]
                lines += [f"- S{n} {_md_escape(s.title or s.url or s.kind)}: "
                          f"{_md_escape(s.agent_reason) or 'removed'} (restorable from the research page)"
                          for n, s in removed]
            doc = _write_doc(db, p, "sources", title, "\n".join(lines) + "\n", match_title=True)
            ids.append(doc.id)
            titles.add(title)
        for doc in _project_docs(db, p):
            if doc.research_kind == "sources" and doc.title not in titles:
                _trash_doc(doc)
        db.commit()
        return ids


def render_findings(owner: str, project_id: str) -> str:
    with SessionLocal() as db:
        p = _project_row(db, owner, project_id)
        if p is None:
            return ""
        numbers = _source_numbers(db, p.id)
        sources = {s.id: s for s in db.query(ResearchSource).filter(ResearchSource.project_id == p.id)}
        rows = (db.query(ResearchFinding)
                .filter(ResearchFinding.project_id == p.id, ResearchFinding.status == "active")
                .order_by(ResearchFinding.created_at.asc(), ResearchFinding.id.asc()).all())
        removed = {sid for sid, src in sources.items() if src.agent_excluded and not src.user_override}
        hidden = sum(1 for f in rows if f.source_id in removed)
        rows = [f for f in rows if f.source_id not in removed]
        dropped = (db.query(func.count(ResearchFinding.id))
                   .filter(ResearchFinding.project_id == p.id, ResearchFinding.status == "dropped").scalar()) or 0
        by_id = {f.id: f for f in rows}
        by_topic: Dict[str, List[ResearchFinding]] = {}
        for f in rows:
            by_topic.setdefault((f.topic or "General").strip() or "General", []).append(f)
        lines = [f"# Findings — {_md_escape(p.title)}", "", f"{len(rows)} findings.", ""]
        for topic in sorted(by_topic, key=str.lower):
            lines += [f"## {_md_escape(topic)}", ""]
            for f in by_topic[topic]:
                conf = ""
                if f.confidence is not None:
                    conf = " (confidence " + ("high" if f.confidence >= 0.75 else "medium" if f.confidence >= 0.45 else "low") + ")"
                revised = " *(revised)*" if loads_or(f.history_json, []) else ""
                lines.append(f"- **{_md_escape(f.claim)}**{conf}{revised}")
                if f.quote:
                    mark = "verified quote" if f.quote_verified else "unverified quote"
                    lines.append(f"  > {_md_escape(f.quote)} *({mark})*")
                src = sources.get(f.source_id) if f.source_id else None
                if src is not None:
                    lines.append(f"  Source: S{numbers.get(src.id, '?')} {_link(src.title, src.url)}")
                against = [by_id[c] for c in loads_or(f.contradicts_json, []) if c in by_id]
                if against:
                    lines.append("")
                    lines.append("  > **Contradicts:** " + " / ".join(_md_escape(c.claim) for c in against))
                lines.append("")
        if not rows:
            lines.append("No findings yet.")
        if dropped or hidden:
            lines += ["", f"Not shown: {dropped} finding(s) dropped and {hidden} from sources removed by "
                          "revisions (restorable from the research page)."]
        doc = _write_doc(db, p, "findings", f"Findings — {p.title}", "\n".join(lines).rstrip() + "\n")
        db.commit()
        return doc.id


def _outline_lines(outline: Any, depth: int = 0) -> List[str]:
    pad = "  " * depth
    out: List[str] = []
    if isinstance(outline, dict):
        items = outline.get("sections") or outline.get("outline") or []
        if not isinstance(items, list):
            items = [outline]
        return _outline_lines(items, depth)
    if not isinstance(outline, list):
        return [f"{pad}- {_md_escape(outline)}"] if outline else []
    for item in outline:
        if isinstance(item, dict):
            heading = item.get("heading") or item.get("title") or item.get("name") or "Section"
            out.append(f"{pad}- **{_md_escape(heading)}**")
            for key in ("points", "bullets", "notes"):
                for point in item.get(key) or []:
                    out.append(f"{pad}  - {_md_escape(point)}")
            if item.get("finding_ids"):
                out.append(f"{pad}  - findings: {len(item['finding_ids'])}")
            if item.get("sections") or item.get("children"):
                out += _outline_lines(item.get("sections") or item.get("children"), depth + 1)
        else:
            out.append(f"{pad}- {_md_escape(item)}")
    return out


def render_outline(owner: str, project_id: str, draft_id: str) -> str:
    with SessionLocal() as db:
        p = _project_row(db, owner, project_id)
        if p is None:
            return ""
        d = (db.query(ResearchDraft)
             .filter(ResearchDraft.id == draft_id, ResearchDraft.project_id == p.id).first())
        if d is None:
            return ""
        raw = d.outline_json
        try:
            outline = json.loads(raw) if raw else []
        except (TypeError, ValueError):
            outline = []
        lines = [f"# Outline — {_md_escape(p.title)}", "", f"For draft v{d.number}.", ""]
        lines += _outline_lines(outline) or ["No outline."]
        doc = _write_doc(db, p, "outline", f"Outline — {p.title}", "\n".join(lines) + "\n")
        db.commit()
        return doc.id


def _run_artifact(p: ResearchProject) -> Dict[str, Any]:
    """Research handler JSON (traces, stats) for project, if any."""
    import os
    from src.constants import DEEP_RESEARCH_DIR
    for rid in (p.legacy_id, p.run_id, p.id):
        if not rid or not _ID_RE.match(rid):
            continue
        path = os.path.join(DEEP_RESEARCH_DIR, f"{rid}.json")
        try:
            with open(path, "r", encoding="utf-8") as fh:
                data = json.load(fh)
        except (OSError, ValueError):
            continue
        if isinstance(data, dict) and (data.get("owner") or "") == (p.owner or ""):
            return data
    return {}


def render_log(owner: str, project_id: str) -> str:
    with SessionLocal() as db:
        p = _project_row(db, owner, project_id)
        if p is None:
            return ""
        lines = [f"# Log — {_md_escape(p.title)}", "",
                 f"Status: {p.status}" + (f", phase {p.phase}" if p.phase else ""),
                 f"Started: {_iso(p.created_at) or '?'}" + (f"; finished: {_iso(p.finished_at)}" if p.finished_at else ""),
                 ""]
        if p.error:
            lines += [f"Error: {_md_escape(p.error)}", ""]
        events = (db.query(ResearchEvent).filter(ResearchEvent.project_id == p.id)
                  .order_by(ResearchEvent.id.asc()).all())
        if events:
            lines += ["## Phases", "", "| Time | Phase | Message | Took | Counts | Error |",
                      "| --- | --- | --- | --- | --- | --- |"]
            for e in events:
                if e.change:
                    continue
                took = f"{e.elapsed_ms / 1000:.1f} s" if e.elapsed_ms is not None else ""
                counts = ", ".join(f"{k} {v}" for k, v in loads_or(e.counts_json, {}).items())
                lines.append(f"| {_iso(e.created_at) or ''} | {_md_escape(e.phase)} | {_md_escape(e.message)} | "
                             f"{took} | {_md_escape(counts)} | {_md_escape(e.error)} |")
            lines.append("")
        changes = [e for e in events if e.change in REVISION_CHANGES]
        if changes:
            labels = {"exclude_source": "Removed source", "drop_finding": "Dropped finding",
                      "revise_finding": "Revised finding"}
            lines += ["## Revisions", "", "| Revision | Change | What | Why | Undone |",
                      "| --- | --- | --- | --- | --- |"]
            for e in changes:
                data = loads_or(e.data_json, {})
                what = data.get("title") or data.get("claim") or (data.get("before") or {}).get("claim") or e.target_id
                lines.append(f"| {e.revision or ''} | {labels.get(e.change, e.change)} | {_md_escape(str(what)[:200])} | "
                             f"{_md_escape(e.message)} | {'yes' if e.reverted_at else ''} |")
            lines.append("")
        artifact = _run_artifact(p)
        stats = artifact.get("stats") if isinstance(artifact.get("stats"), dict) else {}
        if stats:
            lines += ["## Run statistics", ""]
            for k, v in stats.items():
                if isinstance(v, (str, int, float, bool)):
                    lines.append(f"- {_md_escape(k)}: {_md_escape(v)}")
            lines.append("")
        traces = artifact.get("traces") if isinstance(artifact.get("traces"), list) else []
        if traces:
            lines += ["## Traces", ""]
            for t in traces[:200]:
                if isinstance(t, dict):
                    label = t.get("query") or t.get("action") or t.get("step") or t.get("type") or ""
                    detail = t.get("provider") or t.get("url") or t.get("status") or ""
                    lines.append(f"- {_md_escape(label)}" + (f" — {_md_escape(detail)}" if detail else ""))
                else:
                    lines.append(f"- {_md_escape(t)}")
            if len(traces) > 200:
                lines.append(f"- … {len(traces) - 200} more")
            lines.append("")
        drafts = (db.query(ResearchDraft).filter(ResearchDraft.project_id == p.id)
                  .order_by(ResearchDraft.number.asc()).all())
        checks = [(d, loads_or(d.check_report_json, {})) for d in drafts]
        checks = [(d, c) for d, c in checks if c]
        if checks:
            lines += ["## Check pass", ""]
            for d, c in checks:
                from src.research.synth import check_summary
                parts = check_summary(c)
                lines.append(f"- Draft v{d.number} ({d.status}): {_md_escape(parts) or 'no open issues'}")
            lines.append("")
        doc = _write_doc(db, p, "log", f"Log — {p.title}", "\n".join(lines).rstrip() + "\n")
        db.commit()
        return doc.id


def render_draft(owner: str, draft_id: str) -> str:
    """Draft markdown -> editable rich-text doc "Draft vN — <format>"."""
    with SessionLocal() as db:
        d, p = _draft_row(db, owner, draft_id)
        if d is None:
            return ""
        fmt = _draft_format(d)
        title = f"Draft v{d.number} — {_format_label(fmt)}"
        existing = None
        if d.doc_id:
            existing = (db.query(Document)
                        .filter(Document.id == d.doc_id, Document.is_active == True)  # noqa: E712
                        .first())
        from src.research.synth import draft_html
        html = draft_html(d.markdown or "", fmt, loads_or(d.outline_json, []))
        doc = _write_doc(db, p, "draft", title, html, language="richtext",
                         doc=existing, new=existing is None, summary=f"Draft v{d.number}")
        d.doc_id = doc.id
        db.commit()
        return doc.id


# ── documents of projects ─────────────────────────────────────────────────
def is_read_only(doc: Any) -> bool:
    """Generated project docs refuse content edits."""
    return getattr(doc, "research_kind", None) in READ_ONLY_KINDS


def write_project_doc(owner: str, project_id: str, kind: str, title: str, content: str, *,
                      language: str = "richtext") -> str:
    """Create or re-render "final" / "summary" doc (tidy)."""
    if kind not in ("final", "summary"):
        raise ValueError("kind must be final or summary")
    with SessionLocal() as db:
        p = _project_row(db, owner, project_id)
        if p is None:
            return ""
        doc = _write_doc(db, p, kind, title, content, language=language)
        db.commit()
        return doc.id


def read_only_message(doc: Any, *, agent: bool = False) -> str:
    """Why generated doc refuses edits; where editable text is."""
    path = None
    try:
        pid = project_id_for_doc(getattr(doc, "owner", None), getattr(doc, "id", ""))
        if pid:
            from src.research import vault as research_vault
            path = research_vault.page_path(getattr(doc, "owner", None), pid, "report")
    except Exception:
        logger.debug("research report page not found", exc_info=True)
    where = path or "Research/<Title>/Report.md"
    if agent:
        return (f"Document '{getattr(doc, 'title', '')}' is a generated research document and read-only. "
                f"Comment on it, or edit the research's report page in the wiki ({where}) with write_wiki.")
    return f"This research document is read-only; edit the report in the wiki instead: {where}"


def visual_report_source(owner: Optional[str], doc_id: str) -> Optional[Dict[str, Any]]:
    """Visual report inputs; None unless owner's draft."""
    with SessionLocal() as db:
        doc = db.query(Document).filter(Document.id == doc_id).first()
        if doc is None or doc.research_kind != "draft" or (doc.owner or "") != _owner(owner):
            return None
        d = db.query(ResearchDraft).filter(ResearchDraft.doc_id == doc.id).first()
        p = _project_row(db, owner, d.project_id) if d is not None else None
        if p is None:
            return None
        data = loads_or(d.spec_json, {})
        resolved = data.get("resolved") or {}
        return {"project_id": p.id, "draft_id": d.id, "draft_number": d.number,
                "topic": p.title or "", "question": p.question or p.title or "", "date": _iso(d.created_at),
                "format": _draft_format(d), "style": resolved.get("style") or data.get("style") or "",
                "length": resolved.get("length") or data.get("length") or "",
                "agent_choice": data.get("agent_choice") or {},
                "busy": p.status in ("running", "writing", "awaiting_answers")}


def project_id_for_doc(owner: Optional[str], doc_id: str) -> Optional[str]:
    with SessionLocal() as db:
        doc = db.query(Document).filter(Document.id == doc_id).first()
        if doc is None or not doc.folder_id or (doc.owner or "") != _owner(owner):
            return None
        p = (db.query(ResearchProject.id)
             .filter(ResearchProject.folder_id == doc.folder_id, ResearchProject.owner == _owner(owner)).first())
        return p[0] if p else None


def open_comments(owner: str, project_id: str, limit: int = 50) -> List[Dict[str, Any]]:
    """Open comment threads on project docs.

    Bodies may come from guests: treat as data.
    """
    with SessionLocal() as db:
        p = _project_row(db, owner, project_id)
        if p is None:
            return []
        docs = {d.id: d for d in _project_docs(db, p)}
        if not docs:
            return []
        rows = (db.query(DocumentComment)
                .filter(DocumentComment.document_id.in_(list(docs)), DocumentComment.parent_id.is_(None),
                        DocumentComment.status == "open")
                .order_by(DocumentComment.created_at.asc()).limit(max(1, int(limit))).all())
        return [{"doc_id": c.document_id, "doc_title": docs[c.document_id].title, "kind": docs[c.document_id].research_kind,
                 "quote": c.quote, "body": c.body, "author_kind": c.author_kind} for c in rows]


def project_doc_ids(owner: str, project_id: str, kinds: Optional[Iterable[str]] = None) -> List[str]:
    with SessionLocal() as db:
        p = _project_row(db, owner, project_id)
        if p is None:
            return []
        wanted = set(kinds) if kinds else None
        return [d.id for d in _project_docs(db, p) if wanted is None or d.research_kind in wanted]
