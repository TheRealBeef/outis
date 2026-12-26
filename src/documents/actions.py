"""Document actions shared by REST routes and automation scheduler."""

import logging
import re
from datetime import datetime, timezone

logger = logging.getLogger(__name__)

_DOC_LINK = re.compile(r"\[[^\]]*\]\((#?document-[^)\s]+)\)")


def document_ref_id(ref) -> str:
    """``[T](#document-x)`` / ``#document-x`` / ``document-x`` / ``x`` -> ``x``."""
    ref = str(ref or "").strip()
    link = _DOC_LINK.fullmatch(ref)
    if link:
        ref = link[1]
    ref = ref.removeprefix("#")
    return ref[len("document-"):].strip() if ref.startswith("document-") else ref


_JUNK_TITLES = {
    "untitled", "untitled document", "new document", "document",
    "new email", "new mail", "new message", "reply", "fwd", "re:",
    "test", "testing", "asdf", "asd", "foo", "bar", "baz",
    "tmp", "temp", "scratch", "scratchpad", "draft", "delete",
    "remove", "junk", "trash", "xxx", "abc", "qwerty",
}


def _norm_title(t: str) -> str:
    """Grouping key: trimmed, collapsed whitespace, lowercase."""
    from core.text_keys import title_key
    return title_key(t if isinstance(t, str) else "")


def _content_fingerprint(content: str) -> str:
    """Content fingerprint for duplicates; strips per-copy ids."""
    c = content if isinstance(content, str) else ""
    c = re.sub(r'upload_id="[^"]*"', "upload_id", c)
    c = re.sub(r"\bid=ann-[A-Za-z0-9_-]+", "id=ann", c)
    c = re.sub(r"\s+", " ", c).strip().lower()
    return c


def _real_len(content: str) -> int:
    """Content length minus markdown noise; completeness proxy."""
    content = content if isinstance(content, str) else ""
    stripped = re.sub(r"^#{1,6}\s+", "", content, flags=re.MULTILINE)
    stripped = re.sub(r"[*_`>\-=]+", "", stripped)
    stripped = re.sub(r"\s+", " ", stripped).strip()
    return len(stripped)


# Body must be near-empty
DOC_TIDY_FRESH_SECONDS = 900
_EMAIL_HEADER_RE = re.compile(r"^(to|from|cc|bcc|subject|reply-to):\s*(.*)$", re.I)
_EMAIL_PLACEHOLDERS = {"", "empty", "(empty)", "-", "—", "none", "n/a", "na", "tbd"}


def _body_without_title(content: str, title: str) -> str:
    """Content minus leading "# <title>" heading."""
    lines = (content or "").strip().splitlines()
    if lines and re.match(r"^#\s+", lines[0]):
        heading = re.sub(r"^#\s+", "", lines[0]).strip().lower()
        if not heading or heading == (title or "").strip().lower() or heading == "untitled":
            lines = lines[1:]
    return "\n".join(lines)


def _is_email_stub(content: str, title: str, language: str) -> bool:
    if title not in ("new email", "new mail", "new message") and (language or "") != "email":
        return False
    body_lines = [ln.strip() for ln in content.split("\n") if ln.strip() and ln.strip() != "---"]
    if not body_lines:
        return False

    def _filler(ln):
        m = _EMAIL_HEADER_RE.match(ln)
        return bool(m) and (m.group(2) or "").strip().lower() in _EMAIL_PLACEHOLDERS

    return all(_filler(ln) for ln in body_lines)


def is_fresh(doc, now: datetime | None = None) -> bool:
    """Touched within DOC_TIDY_FRESH_SECONDS; likely open in editor."""
    now = now or datetime.now(timezone.utc)
    for stamp in (getattr(doc, "updated_at", None), getattr(doc, "created_at", None)):
        if not stamp:
            continue
        if stamp.tzinfo is None:
            stamp = stamp.replace(tzinfo=timezone.utc)
        if (now - stamp).total_seconds() < DOC_TIDY_FRESH_SECONDS:
            return True
    return False


def junk_reason(doc, now: datetime | None = None, *, strict: bool = False) -> str | None:
    """Junk reason for ``doc``, or None to keep. ``strict``: contentless only."""
    from src.constants import DOC_JUNK_TITLE_MAX_CHARS
    now = now or datetime.now(timezone.utc)
    if is_fresh(doc, now):
        return None
    content = (doc.current_content or "").strip()
    title = (doc.title or "").strip().lower()
    if not content or content in ("# Untitled",):
        return "empty"
    if _is_email_stub(content, title, (doc.language or "").lower()):
        return "empty email draft"
    body_len = _real_len(_body_without_title(content, title))
    if title in _JUNK_TITLES and body_len <= (0 if strict else DOC_JUNK_TITLE_MAX_CHARS):
        return f"placeholder title '{title}' and no content"
    if strict:
        return None
    stripped = re.sub(r"[*_`>\-=#]+", "", content)
    stripped = re.sub(r"\s+", " ", stripped).strip()
    if stripped.lower() in _JUNK_TITLES:
        return "throwaway content"
    lines = [ln for ln in content.split("\n") if ln.strip()]
    quoted = [ln for ln in lines if ln.lstrip().startswith(">")]
    from src.documents.email_draft import WROTE_LINE_RE
    headers = [ln for ln in lines if WROTE_LINE_RE.match(ln.strip())]
    own = "\n".join(
        ln for ln in lines
        if not ln.lstrip().startswith(">") and not WROTE_LINE_RE.match(ln.strip())
    ).strip()
    if (quoted or headers) and len(own) < 50 and len(quoted) / max(len(lines), 1) > 0.4:
        return "email quote-chain only"
    return None


def duplicate_groups(docs) -> list[tuple[object, list]]:
    """(keeper, duplicates) per title + fingerprint; most complete, newest kept."""
    groups: dict = {}
    for doc in docs:
        key = (_norm_title(doc.title), _content_fingerprint(doc.current_content))
        groups.setdefault(key, []).append(doc)
    out = []
    for members in groups.values():
        if len(members) < 2:
            continue

        def _updated(d):
            return d.updated_at or d.created_at

        # "has timestamp" first: never compare None with datetime
        members.sort(
            key=lambda d: (
                _real_len(d.current_content),
                _updated(d) is not None,
                _updated(d) or datetime.min,
            ),
            reverse=True,
        )
        out.append((members[0], members[1:]))
    return out


def tidy_candidates(db, scope=None):
    """Active, unarchived Library docs; research docs excluded."""
    from core.database import Document
    q = (
        db.query(Document)
        .filter(Document.is_active == True)  # noqa: E712
        .filter((Document.archived == False) | (Document.archived.is_(None)))  # noqa: E712
        .filter(Document.area != "research")
    )
    if scope is not None:
        q = scope(q)
    return q.all()


def plan_document_tidy(docs, *, strict: bool = False, derive_title=None,
                       now: datetime | None = None) -> dict:
    """What tidy would do: ``{"junk": [(doc, reason)], "titles": [(doc, new_title)]}``."""
    now = now or datetime.now(timezone.utc)
    junk: list = []
    survivors = []
    for doc in docs:
        reason = junk_reason(doc, now, strict=strict)
        if reason:
            junk.append((doc, reason))
        else:
            survivors.append(doc)
    for keeper, dupes in duplicate_groups(survivors):
        for d in dupes:
            junk.append((d, f"duplicate of '{(keeper.title or 'Untitled')[:40]}'"))
    titles: list = []
    if derive_title is not None:
        junk_ids = {d.id for d, _ in junk}
        for doc in docs:
            if doc.id in junk_ids or is_fresh(doc, now):
                continue
            title_raw = (doc.title or "").strip()
            if not title_raw or title_raw == "Untitled":
                new_title = derive_title(doc.current_content or "")
                if new_title and new_title != "Untitled":
                    titles.append((doc, new_title))
    return {"junk": junk, "titles": titles}


def trash_documents(docs) -> int:
    """Soft delete (restorable from Trash); caller commits."""
    moved = 0
    for doc in docs:
        doc.is_active = False
        moved += 1
    return moved


async def run_document_tidy(owner: str, *, params: dict | None = None, record: dict | None = None) -> str:
    """Scheduled / agent tidy of ``owner``; soft delete only.

    ``params``: confirmed preview ids, each re-checked.
    """
    from core.database import SessionLocal, Document
    from src.data.housekeeping_runs import item as _item

    items = record.setdefault("items", []) if record is not None else []
    undo = record.setdefault("undo", []) if record is not None else []
    with SessionLocal() as db:
        docs = tidy_candidates(db, (lambda q: q.filter(Document.owner == owner)) if owner else None)
        if params is not None:
            wanted = {str(i) for i in params.get("ids") or []}
            ai_wanted = {str(i) for i in params.get("ai_ids") or []}
            plan = plan_document_tidy(docs)
            junk = [(d, r) for d, r in plan["junk"] if d.id in wanted]
            seen = {d.id for d, _ in junk}
            junk += [(d, "AI: junk") for d in docs
                     if d.id in ai_wanted and d.id not in seen and d.tidy_verdict == "junk"]
            titles = []
            by_id = {d.id: d for d in docs}
            junk_ids = {d.id for d, _ in junk}
            for fix in params.get("titles") or []:
                doc = by_id.get(str((fix or {}).get("id") or ""))
                new_title = str((fix or {}).get("title") or "").strip()[:200]
                if doc is None or doc.id in junk_ids or not new_title:
                    continue
                if (doc.title or "").strip() in ("", "Untitled") and not is_fresh(doc):
                    titles.append((doc, new_title))
        else:
            junk = plan_document_tidy(docs, strict=True)["junk"]
            titles = []
        removed = trash_documents(d for d, _ in junk)
        for doc, reason in junk:
            items.append(_item("removed", doc.title or "(no title)", before=reason, after="Trash", kind="document"))
            undo.append({"op": "trash_restore", "source": "documents", "id": doc.id})
        for doc, new_title in titles:
            items.append(_item("retitled", new_title, before=doc.title or "Untitled", after=new_title, kind="document"))
            undo.append({"op": "doc_title", "id": doc.id, "title": doc.title, "now": new_title})
            doc.title = new_title
        if removed or titles:
            db.commit()
        if removed == 0 and not titles:
            from src.automations.builtin_actions import AutomationNoop
            raise AutomationNoop(f"scanned {len(docs)} document(s), no junk")
        examples = [f"{(d.title or '(no title)')[:40]} ({r})" for d, r in junk[:5]]
        extra = f" (+{removed - len(examples)} more)" if removed > len(examples) else ""
        fixed = f" · {len(titles)} title{'' if len(titles) == 1 else 's'} fixed" if titles else ""
        return (f"Moved {removed} of {len(docs)} to the Trash: {'; '.join(examples)}{extra}"
                f" · {len(docs) - removed} kept{fixed}")


def _register_tidy_verdict_reset() -> None:
    try:
        from sqlalchemy import event
        from core.database import Document
    except Exception:  # pragma: no cover
        return
    if getattr(Document, "_outis_tidy_reset", False) or not hasattr(Document, "__mapper__"):
        return

    @event.listens_for(Document.current_content, "set")
    def _clear_verdict(target, value, oldvalue, initiator):
        if value != oldvalue and getattr(target, "tidy_verdict", None) == "junk":
            target.tidy_verdict = None

    Document._outis_tidy_reset = True


_register_tidy_verdict_reset()


def restore_version(db, doc, old_ver):
    """Restore ``old_ver``'s text as new version; history kept. Caller commits."""
    import uuid
    from core.database import DocumentVersion
    from src.documents.wiki import restore_version_source
    new_ver_num = int(doc.version_count or 0) + 1
    ver = DocumentVersion(
        id=str(uuid.uuid4()),
        document_id=doc.id,
        version_number=new_ver_num,
        content=old_ver.content,
        summary=f"Restored from v{old_ver.version_number}",
        source=restore_version_source(doc, old_ver.source, old_ver.version_number),
    )
    doc.current_content = old_ver.content
    doc.version_count = new_ver_num
    db.add(ver)
    return ver
