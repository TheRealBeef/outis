"""Page review chat (knowledge.md "Page review chat").

A normal agent chat bound to one wiki page (table ``page_review_chats``, page id wins over the stored path). The
page's current text, its ``{?claim?}`` list, backlinks and linked entities go in a late context block each turn;
the agent interviews the user and proposes a whole rewrite with ``write_wiki propose_rewrite``. These chats live
under the page, not in the Chats lists (``marks`` for ``GET /api/sessions``).
"""
from __future__ import annotations

import logging
import time
from datetime import datetime, timezone
from typing import Any, Callable, Dict, Iterable, List, Optional

from src import constants as C

logger = logging.getLogger(__name__)


class PageReviewError(Exception):
    def __init__(self, message: str, status: int = 400):
        super().__init__(message)
        self.status = status


def _db():
    from core.database import SessionLocal
    return SessionLocal()


def _owner(owner: Any) -> str:
    return str(owner or "")


def _paths(db, owner: str, page_ids: Iterable[str]) -> Dict[str, Any]:
    """page id -> VaultPage row (owner's)."""
    from core.database import VaultPage
    ids = [i for i in dict.fromkeys(page_ids) if i]
    out: Dict[str, Any] = {}
    from core.database import in_chunks
    for part in in_chunks(ids):
        q = db.query(VaultPage).filter(VaultPage.id.in_(part))
        for row in q.all():
            if (row.owner or "") == owner:
                out[row.id] = row
    return out


def _title(path: str, row: Any = None) -> str:
    t = str(getattr(row, "title", "") or "").strip()
    return t or str(path or "").rsplit("/", 1)[-1].removesuffix(".md")


def page_of(owner: Any, *, path: str = "", page_id: str = "") -> Dict[str, Any]:
    """{id, path, title, hash, body, frontmatter} of a live page; PageReviewError 404 when gone."""
    from src.vault import editor as vault_editor, store as vs
    try:
        page = vault_editor.page_view(owner or None, path or None, page_id or None)
    except vs.VaultError:
        raise PageReviewError("Page not found.", 404) from None
    if not page.get("id"):
        raise PageReviewError("This page has no id yet; open and save it once first.", 409)
    return page


# ── binding ───────────────────────────────────────────────────────────────

def binding(session_id: Optional[str]) -> Optional[Dict[str, str]]:
    """{owner, page_id, path, title} of a review chat (path refreshed from the page id), else None."""
    if not session_id:
        return None
    from core.database import PageReviewChat
    db = _db()
    try:
        row = db.get(PageReviewChat, str(session_id))
        if row is None:
            return None
        page = _paths(db, row.owner or "", [row.page_id]).get(row.page_id)
        path = page.path if page is not None else row.page_path
        if page is not None and page.path != row.page_path:
            row.page_path = page.path
            db.commit()
        return {"owner": row.owner or "", "page_id": row.page_id, "path": path, "title": _title(path, page),
                "gone": page is None}
    finally:
        db.close()


def marks(db, session_ids: List[str]) -> Dict[str, Dict[str, str]]:
    """session id -> {page_id, path, title} for review chats among ``session_ids`` (one query per 500 + pages)."""
    from core.database import PageReviewChat
    ids = list(dict.fromkeys(session_ids))
    from core.database import query_in
    rows = query_in(lambda part: db.query(PageReviewChat).filter(PageReviewChat.session_id.in_(part)).all(), ids)
    by_owner: Dict[str, List[str]] = {}
    for r in rows:
        by_owner.setdefault(r.owner or "", []).append(r.page_id)
    pages: Dict[str, Any] = {}
    for owner, pids in by_owner.items():
        pages.update(_paths(db, owner, pids))
    out = {}
    for r in rows:
        page = pages.get(r.page_id)
        path = page.path if page is not None else r.page_path
        out[r.session_id] = {"page_id": r.page_id, "path": path, "title": _title(path, page)}
    return out


def _iso(dt: Any) -> Optional[str]:
    if dt is None:
        return None
    if dt.tzinfo is None:
        dt = dt.replace(tzinfo=timezone.utc)
    return dt.isoformat()


def chats_for(owner: Any, page_id: str) -> List[Dict[str, Any]]:
    """Review chats of a page, newest first: {session_id, name, messages, last_message_at, stale, finished}."""
    from core.database import PageReviewChat, Session as DbSession, WikiRewrite
    owner = _owner(owner)
    db = _db()
    try:
        rows = (db.query(PageReviewChat, DbSession)
                .join(DbSession, DbSession.id == PageReviewChat.session_id)
                .filter(PageReviewChat.owner == owner, PageReviewChat.page_id == page_id,
                        DbSession.trashed_at.is_(None), DbSession.archived.isnot(True)).all())
        sids = [b.session_id for b, _s in rows]
        states: Dict[str, List[str]] = {}
        if sids:
            for sid, st in db.query(WikiRewrite.session_id, WikiRewrite.status).filter(
                    WikiRewrite.session_id.in_(sids)).all():
                states.setdefault(sid, []).append(st)
    finally:
        db.close()
    now = time.time()
    out = []
    for b, s in rows:
        last = s.last_message_at or s.updated_at or s.created_at
        ts = last.replace(tzinfo=timezone.utc).timestamp() if last is not None and last.tzinfo is None else (
            last.timestamp() if last is not None else b.created_at)
        st = states.get(b.session_id, [])
        out.append({"session_id": b.session_id, "name": s.name, "messages": int(s.message_count or 0),
                    "last_message_at": _iso(last), "created_at": b.created_at,
                    "stale": now - ts > C.PAGE_REVIEW_STALE_DAYS * 86400,
                    "finished": bool(st) and "waiting" not in st and any(x in ("applied", "edited") for x in st),
                    "_ts": ts})
    out.sort(key=lambda c: c["_ts"], reverse=True)
    for c in out:
        c.pop("_ts")
    return out


def summary(owner: Any, *, path: str = "", page_id: str = "") -> Dict[str, Any]:
    """The page's review chats for its header line: {page_id, path, title, count, latest}."""
    page = page_of(owner, path=path, page_id=page_id)
    chats = chats_for(owner, page["id"])
    return {"page_id": page["id"], "path": page["path"], "title": _title(page["path"], None) if not page.get("title")
            else page["title"], "count": len(chats), "latest": chats[0] if chats else None, "chats": chats[:10]}


def bind(owner: Any, session_id: str, page: Dict[str, Any]) -> None:
    from core.database import PageReviewChat
    db = _db()
    try:
        row = db.get(PageReviewChat, session_id)
        if row is None:
            db.add(PageReviewChat(session_id=session_id, owner=_owner(owner), page_id=page["id"],
                                  page_path=page["path"], created_at=time.time()))
        else:
            row.page_id, row.page_path = page["id"], page["path"]
        db.commit()
    finally:
        db.close()


def open_chat(owner: Any, *, path: str = "", page_id: str = "", new: bool = False,
              make_chat: Callable[[str, str], str]) -> Dict[str, Any]:
    """Resume the page's review chat, or make one with ``make_chat(owner, name)`` (the chat feature's). An old
    or finished latest chat is offered back (``offer``) unless ``new``; the client then asks."""
    page = page_of(owner, path=path, page_id=page_id)
    if page["path"].split("/", 1)[0] in _internal_top():
        raise PageReviewError("This page is kept by the app; it has no review chat.", 409)
    chats = chats_for(owner, page["id"])
    latest = chats[0] if chats else None
    if latest and not new:
        if latest["stale"] or latest["finished"]:
            return {"offer": latest, "page_id": page["id"], "path": page["path"]}
        return {"session_id": latest["session_id"], "created": False, "page_id": page["id"], "path": page["path"]}
    title = page.get("title") or _title(page["path"])
    from src.vault import formats as vault_formats
    guide = vault_formats.is_format_path(owner, page["path"])
    name = (C.FORMAT_REFINE_CHAT_NAME if guide else C.PAGE_REVIEW_CHAT_NAME).format(title=title)[:80]
    sid = make_chat(_owner(owner), name)
    bind(owner, sid, page)
    out = {"session_id": sid, "created": True, "page_id": page["id"], "path": page["path"]}
    if guide:
        out["kickoff"] = vault_formats.KICKOFF
    return out


def _internal_top() -> frozenset:
    """Folders the app keeps (no review chat): memories, entities, manual, skills, plans, templates."""
    return frozenset((C.VAULT_MEMORY_FOLDER, C.VAULT_ENTITIES_FOLDER, C.VAULT_MANUAL_FOLDER, C.VAULT_SKILLS_FOLDER,
                      C.VAULT_PLANS_FOLDER, C.VAULT_TEMPLATES_FOLDER))


# ── context block ─────────────────────────────────────────────────────────

INSTRUCTIONS = (
    "## Page review chat\n"
    "This chat reviews one wiki page with the user; its current text is below (refreshed every turn, it wins over "
    "older reads). Work like the wiki Review walk for this page: interview the user about what the page infers or "
    "doubts (ask_user question cards, a few at a time), add what the user knows, correct wrong assumptions. Ask "
    "before assuming; an inferred or unconfirmed claim goes in a {?claim?} marker (never invent; unwrap it when the "
    "user confirms, replace it when they correct it). Small changes (properties, exact find -> replace, markers) "
    "apply directly with write_wiki edit / set_props (undoable). A whole-page rewrite only after the user confirmed "
    "the key facts or asked for it, and only as write_wiki propose_rewrite {path, content = the whole new body, "
    "reason}: it shows the user a diff card (auto-review may apply it); never write / rewrite the whole page here. "
    "Keep every fact; an outdated one goes under an 'Earlier' note.")


def _claims(body: str) -> List[str]:
    from src.vault import unconfirmed
    try:
        return unconfirmed.claims(body)[:C.PAGE_REVIEW_CLAIMS_MAX]
    except Exception:
        return []


def _backlink_lines(owner: Any, page_id: str) -> List[str]:
    from src.vault import editor as vault_editor
    try:
        items = vault_editor.backlinks(owner or None, page_id)
    except Exception:
        return []
    out = []
    for it in items[:C.PAGE_REVIEW_BACKLINKS_MAX]:
        line = " ".join(str(it.get("line") or it.get("context") or "").split())[:160]
        out.append(f"- {it.get('path')}" + (f": {line}" if line else ""))
    if len(items) > C.PAGE_REVIEW_BACKLINKS_MAX:
        out.append(f"- (+{len(items) - C.PAGE_REVIEW_BACKLINKS_MAX} more)")
    return out


def _entity_lines(owner: Any, page_id: str) -> List[str]:
    """Entities the page links ([[Name]] resolving into Entities/)."""
    from core.database import VaultLink, VaultPage
    db = _db()
    try:
        q = db.query(VaultPage.title, VaultPage.path).join(VaultLink, VaultLink.target_id == VaultPage.id).filter(
            VaultLink.src_id == page_id, VaultPage.path.like(C.VAULT_ENTITIES_FOLDER + "/%"))
        q = q.filter(VaultPage.owner == owner) if owner else q.filter(VaultPage.owner.is_(None))
        rows = q.distinct().limit(C.PAGE_REVIEW_ENTITIES_MAX).all()
    except Exception:
        rows = []
    finally:
        db.close()
    return [f"- {t or p.rsplit('/', 1)[-1][:-3]}" for t, p in rows]


def context_messages(owner: Any, session_id: Optional[str]) -> List[Dict[str, Any]]:
    """Late messages of a turn: the bound page (review chats) + rewrite outcomes (any chat with proposals)."""
    from src.vault import rewrites
    out: List[Dict[str, Any]] = []
    b = binding(session_id)
    if b is not None and b["owner"] == _owner(owner):
        out += _page_messages(owner, b)
    lines = rewrites.outcome_lines(owner, session_id)
    if lines:
        out.append({"role": "system", "content": "## Your page rewrite proposals\n" + "\n".join(lines),
                    "_placement": "late"})
    return out


def _page_messages(owner: Any, b: Dict[str, str]) -> List[Dict[str, Any]]:
    from src.vault import trust as vault_trust
    from src.vault import formats as vault_formats
    head = [vault_formats.REFINE_INSTRUCTIONS if vault_formats.is_format_path(owner, b["path"]) else INSTRUCTIONS, ""]
    if b.get("gone"):
        head.append(f"The page ({b['path']}) is gone (deleted or in the Trash); say so if the user asks.")
        return [{"role": "system", "content": "\n".join(head), "_placement": "late"}]
    try:
        page = page_of(owner, page_id=b["page_id"])
    except PageReviewError:
        head.append(f"The page ({b['path']}) could not be read.")
        return [{"role": "system", "content": "\n".join(head), "_placement": "late"}]
    body = str(page.get("body") or "")
    clipped = len(body) > C.PAGE_REVIEW_PAGE_CHARS
    claims = _claims(body)
    data = [f"Page: [[{page.get('title') or b['title']}]] at {page['path']} (version {str(page.get('hash') or '')[:8]})",
            "### Unconfirmed claims ({?claim?})", *([f"- {c}" for c in claims] or ["- none"]),
            "### Pages linking here", *(_backlink_lines(owner, page["id"]) or ["- none"]),
            "### Entities it links", *(_entity_lines(owner, page["id"]) or ["- none"]),
            "### Current text" + (f" (first {C.PAGE_REVIEW_PAGE_CHARS} characters; read the rest with find_wiki "
                                  "read)" if clipped else ""),
            body[:C.PAGE_REVIEW_PAGE_CHARS]]
    level = ""
    try:
        level = vault_trust.level_of_path(owner or None, page["path"])
        trusted = vault_trust.is_trusted(level)
    except Exception:
        trusted = False
    msgs = [{"role": "system", "content": "\n".join(head).rstrip(), "_placement": "late"}]
    if trusted:
        msgs.append({"role": "system", "content": "\n".join(data), "_placement": "late"})
    else:
        from src.trust.prompt_security import untrusted_context_message
        m = untrusted_context_message(f"wiki page under review ({level or 'untrusted'})", "\n".join(data))
        m["_placement"] = "late"
        msgs.append(m)
    return msgs
