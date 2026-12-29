"""Ctrl+K owner-scoped search over all kinds. Rows of kinds with no palette switch case carry ``href`` (an
``openHref`` link)."""
from __future__ import annotations

import logging
from core.database import contains_words, phrase_first
from src.constants import LEGACY_ENTITY_FM_KEY
from typing import Any, Callable, Dict, List, Optional

logger = logging.getLogger(__name__)

Searcher = Callable[[Optional[str], str, int], List[Dict[str, Any]]]

KIND_ORDER = ("chat", "wiki", "memory", "entity", "todo", "doc", "research", "automation",
              "project", "skill", "email", "image")
SEARCHERS: Dict[str, Searcher] = {}


def register(kind: str, fn: Searcher) -> None:
    SEARCHERS[kind] = fn


def _row(kind: str, rid: Any, title: str, *, snippet: str = "", detail: str = "",
         ref_kind: str = "", path: str = "", href: str = "") -> Dict[str, Any]:
    row = {"kind": kind, "id": str(rid), "title": (title or "").strip()[:200] or "Untitled",
           "snippet": " ".join(str(snippet or "").split())[:240], "detail": str(detail or "")[:80],
           "ref_kind": ref_kind, "path": path}
    if href:
        row["href"] = href
    return row


def _snippet(text: str, q: str, radius: int = 70) -> str:
    text = " ".join(str(text or "").split())
    if not q:
        return text[:radius * 2]
    low = text.lower()
    hit = next((t for t in (q.lower(), *q.lower().split()) if t in low), "")
    if not hit:
        return text[:radius * 2]
    i = low.find(hit)
    start = max(0, i - radius)
    return ("…" if start else "") + text[start:i + len(hit) + radius]


def _has(q: str, *texts: Any) -> bool:
    """Every word of ``q`` is in at least one of ``texts`` (any order)."""
    lows = [str(t or "").lower() for t in texts]
    return all(any(w in t for t in lows) for w in q.lower().split())


def _phrase_rank(q: str, *texts: Any) -> int:
    return 0 if any(q.lower() in str(t or "").lower() for t in texts) else 1


def _tag_detail(raw: Any, q: str) -> str:
    """"#tag" when query names an item tag, so tag-only hit says why."""
    from src.documents import item_tags
    return " ".join("#" + t for t in item_tags.matching(q, raw)[:3])


# ── searchers ─────────────────────────────────────────────────────────────

def _chats(owner, q, limit):
    from core import database
    from src.chat.session_search import search_session_messages, search_session_titles
    with database.SessionLocal() as db:
        kw = dict(owner=owner, include_legacy_owner=False, include_archived=True, db=db)
        hits = list(search_session_titles(q, limit=limit, **kw))
        hits += list(search_session_messages(q, limit=limit * 3, restrict_owner=owner is not None,
                                             context_messages=0, **kw))
        state = {sid: (bool(arch), trashed is not None) for sid, arch, trashed in
                 db.query(database.Session.id, database.Session.archived, database.Session.trashed_at)
                 .filter(database.Session.id.in_({r.session_id for r in hits})).all()} if hits else {}
        project = dict(db.query(database.ProjectChat.session_id, database.Project.name)
                       .join(database.Project, database.Project.id == database.ProjectChat.project_id)
                       .filter(database.ProjectChat.session_id.in_(set(state)),
                               database.Project.status == "active").all()) if state else {}
        from src.data.lifecycle_reads import parked_project_chats
        parked = parked_project_chats(db) if state else set()
        from src.vault import page_review
        review = page_review.marks(db, list(state)) if state else {}
    live, archived, seen = [], [], set()
    for r in hits:
        if r.session_id in seen:
            continue
        seen.add(r.session_id)
        is_archived, trashed = state.get(r.session_id, (False, False))
        if trashed or r.session_id in parked:
            continue
        snippet = r.content_snippet or ""
        who = "You" if r.role == "user" else "AI" if r.role == "assistant" else ""
        (archived if is_archived else live).append(
            _row("chat", r.session_id, r.session_name or "Untitled chat",
                 snippet=(f"{who}: {snippet}" if who and snippet else snippet),
                 detail="archived" if is_archived else " · ".join(
                     x for x in (f"project {project[r.session_id]}" if r.session_id in project else "",
                                 f"review of {review[r.session_id]['title']}" if r.session_id in review else "",
                                 (r.timestamp or "")[:10]) if x),
                 ref_kind="chat"))
    return (live + archived)[:limit]


def _pages(owner, q, limit):
    from src.vault import search as vault_search
    res = vault_search.search_pages(owner, q, limit=limit * 3, plans=True)
    def _is_entity(fm):
        return (fm or {}).get(LEGACY_ENTITY_FM_KEY) == "entity" or str((fm or {}).get("type") or "").lower() in ("entity", "memory")
    hits = [h for h in res.get("hits", []) if not _is_entity(h.get("frontmatter"))]
    return [_row("wiki", h["id"], h["title"], snippet=h.get("snippet") or "",
                 detail=h["path"].rsplit("/", 1)[0] if "/" in h["path"] else "",
                 ref_kind="note", path=h["path"]) for h in hits]


def _memories(owner, q, limit):
    """Saved memories (list items on Memory/ pages)."""
    from src.vault import memories as vault_memories
    rows = [m for m in vault_memories.load(owner if owner else vault_memories.ANY)
            if not m.get("archived") and _has(q, m.get("text"))]
    rows.reverse()
    rows.sort(key=lambda m: _phrase_rank(q, m.get("text")))
    out = []
    for m in rows[:limit]:
        page = vault_memories.page_of(m["id"]) or {}
        out.append(_row("memory", m["id"], (m.get("text") or "").split("\n", 1)[0][:120],
                        snippet=_snippet(m.get("text") or "", q), detail=m.get("category") or "",
                        ref_kind="memory", path=page.get("path") or ""))
    return out


def _entities(owner, q, limit):
    from src.entities import store as entity_store
    from src.constants import ENTITY_KIND_SPEC, LEGACY_ENTITY_KIND_SPEC
    labels = {k["id"]: k["one"] for k in ENTITY_KIND_SPEC + LEGACY_ENTITY_KIND_SPEC}
    rows = entity_store.list_entities(owner, q=q)[:limit]
    return [_row("entity", e["id"], e["name"], snippet=e.get("summary") or "",
                 detail=labels.get(e.get("kind") or "", e.get("kind") or "")) for e in rows]


def _todos(owner, q, limit):
    from core.database import SessionLocal, TaskItem
    from src.agent.context.refs import _owner_filter
    low = q.lower()
    cols = (TaskItem.title, TaskItem.content)
    with SessionLocal() as db:
        rows = _owner_filter(db.query(TaskItem), TaskItem, owner).filter(
            TaskItem.deleted_at.is_(None), TaskItem.draft_at.is_(None))
        rows = rows.filter(contains_words(low, *cols))
        rows = rows.order_by(TaskItem.status.asc(), phrase_first(low, *cols),
                             TaskItem.updated_at.desc()).limit(limit).all()
        return [_row("todo", t.id, t.title or "Untitled",
                     snippet=_snippet(t.content or "", q) if t.content else "",
                     detail="done" if t.status else "", ref_kind="todo") for t in rows]


def _docs(owner, q, limit):
    from core.database import Document, SessionLocal
    from src.agent.context.refs import _owner_filter
    with SessionLocal() as db:
        rows = _owner_filter(db.query(Document), Document, owner).filter(Document.is_active.isnot(False))
        from src.documents import item_tags
        tag_like = item_tags.like_pattern(q)
        cols = (Document.title, Document.current_content)
        cond = contains_words(q, *cols)
        if tag_like:
            cond = cond | Document.tags.ilike(tag_like, escape="\\")
        rows = rows.filter(cond)
        rows = rows.order_by(phrase_first(q, *cols), Document.updated_at.desc()).limit(limit).all()
        return [_row("doc", d.id, d.title or "Untitled",
                     snippet="" if _has(q, d.title) else _snippet(d.current_content or "", q),
                     detail=_tag_detail(d.tags, q) or d.language or "", ref_kind="doc") for d in rows]


def _research(owner, q, limit):
    from src.research import store as research_store
    rows = research_store.list_projects(owner or "", search=q, limit=limit).get("projects", [])
    return [_row("research", p["id"], p.get("title") or "Untitled research",
                 snippet=_snippet(p.get("question") or "", q), detail=p.get("status") or "") for p in rows]


def _automations(owner, q, limit):
    from core.database import Automation, SessionLocal
    with SessionLocal() as db:
        rows = db.query(Automation)
        if owner:
            rows = rows.filter(Automation.owner == owner)
        cols = (Automation.name, Automation.prompt)
        rows = rows.filter(contains_words(q, *cols))
        from src.automations.scheduler import listed
        rows = listed(rows.order_by(phrase_first(q, *cols), Automation.updated_at.desc()).all())[:limit]
        return [_row("automation", t.id, t.name or "Untitled",
                     snippet="" if _has(q, t.name) else _snippet(t.prompt or "", q),
                     detail=t.status or "") for t in rows]


def _projects(owner, q, limit):
    """Name (rows) or ``## Goals`` of the project page (vault index, no page reads); trashed left out."""
    from urllib.parse import quote
    from core.database import Project, SessionLocal
    from src.constants import SEARCH_ALL_PROJECT_PAGE_HITS, VAULT_GOALS_HEADING
    goals_head = VAULT_GOALS_HEADING.strip().lower()
    goal_hit: Dict[str, str] = {}
    try:
        from src.vault import library, search as vault_search
        pages = {p.lower() for p in library.project_pages(owner).values()}
        res = vault_search.search_pages(
            owner, q, limit=SEARCH_ALL_PROJECT_PAGE_HITS,
            skip_section=lambda path, heads: str(path or "").lower() not in pages or not any(
                str(h).strip().lower() == goals_head for h in heads or []))
        for h in res.get("hits", []):
            pid = str((h.get("frontmatter") or {}).get("project") or "") \
                if str(h.get("path") or "").lower() in pages else ""
            if pid and "terms" in (h.get("via") or []) and pid not in goal_hit:
                goal_hit[pid] = h.get("section") or h.get("snippet") or ""
    except Exception as exc:
        logger.debug("search_all project goals skipped: %s", exc)
    with SessionLocal() as db:
        rows = db.query(Project).filter(Project.status.in_(("active", "archived")))
        if owner:
            rows = rows.filter(Project.owner == owner)
        cond = contains_words(q, Project.name)
        if goal_hit:
            cond = cond | Project.id.in_(list(goal_hit))
        rows = rows.filter(cond).order_by(Project.status.asc(), phrase_first(q, Project.name),
                                           Project.last_activity.desc()).limit(limit).all()
        return [_row("project", p.id, p.name or "Untitled project",
                     snippet="" if _has(q, p.name) else _snippet(goal_hit.get(p.id, ""), q),
                     detail="archived" if p.status == "archived" else "",
                     href=f"#open=projects&id={quote(str(p.id), safe='')}") for p in rows]


def _skills(owner, q, limit):
    """Name or description; the owner's skills plus built-ins; binned ones left out."""
    from urllib.parse import quote
    from src.constants import DATA_DIR
    from src.skills.store import SkillsManager
    rows = [s for s in SkillsManager(DATA_DIR).load(owner or None)
            if s.get("status") != "binned"
            and _has(q, s.get("name"), s.get("description"))]
    rows.sort(key=lambda s: (not _has(q, s.get("name")), _phrase_rank(q, s.get("name"), s.get("description")),
                             str(s.get("name") or "").lower()))
    return [_row("skill", s["name"], s["name"],
                 snippet="" if _has(q, s["name"]) else _snippet(s.get("description") or "", q),
                 detail=s.get("category") or "", href="#skill-" + quote(str(s["name"]), safe=""))
            for s in rows[:limit]]


def _emails(owner, q, limit):
    """Subject or sender in the mail index of the owner's own accounts; snippet from the stored
    preview (summary, else body), never fetched."""
    import sqlite3
    from pathlib import Path
    from urllib.parse import quote
    from core.database import EmailAccount, SessionLocal, like_escape
    from core.jsonutil import loads_or
    from src import constants
    with SessionLocal() as db:
        accts = db.query(EmailAccount.id, EmailAccount.name)
        accts = accts.filter(EmailAccount.owner == owner) if owner else accts.filter(
            (EmailAccount.owner.is_(None)) | (EmailAccount.owner == ""))
        names = {str(i): n or "" for i, n in accts.all()}
    db_path = Path(constants.SCHEDULED_EMAILS_DB)
    if not names or not db_path.is_file():
        return []
    keys = list(names) + ["default"]
    fields = ("subject", "from_name", "from_address")
    any_field = "(" + " OR ".join(f"{f} LIKE ? ESCAPE '\\'" for f in fields) + ")"
    likes = ["%" + like_escape(t) + "%" for t in (*q.split(), q)]
    marks = ",".join("?" * len(keys))
    conn = sqlite3.connect(db_path.resolve().as_uri() + "?mode=ro", uri=True)
    try:
        rows = conn.execute(
            f"""SELECT account_key, folder, uid, subject, from_name, from_address, date_iso
                FROM email_message_index
                WHERE owner=? AND account_key IN ({marks})
                  AND {" AND ".join([any_field] * (len(likes) - 1))}
                ORDER BY {any_field} DESC, date_epoch DESC LIMIT ?""",
            [owner or "", *keys, *(p for p in likes for _ in fields), limit]).fetchall()
        previews = {}
        if rows:
            for key, folder, uid, payload in conn.execute(
                    f"""SELECT account_key, folder, uid, payload_json FROM email_body_preview_cache
                        WHERE owner=? AND account_key IN ({marks}) AND uid IN ({",".join("?" * len(rows))})""",
                    [owner or "", *keys, *[r[2] for r in rows]]).fetchall():
                data = loads_or(payload, {})
                if isinstance(data, dict):
                    previews[(key, folder, str(uid))] = str(data.get("cached_summary") or data.get("body") or "")
    finally:
        conn.close()
    out = []
    for key, folder, uid, subject, from_name, from_address, date_iso in rows:
        account = "" if key == "default" else key
        sender = from_name or from_address or ""
        out.append(_row("email", f"{account}::{folder}:{uid}" if account else f"{folder}:{uid}", subject or "(no subject)",
                   snippet=_snippet(previews.get((key, folder, str(uid)), ""), q),
                   detail=" · ".join(x for x in (sender, names.get(key, ""), (date_iso or "")[:10]) if x),
                   href="#email-" + quote(f"{folder}:{uid}" + (f":{account}" if account else ""), safe=":")))
    return out


def _images(owner, q, limit):
    """Gallery images by caption or tags (user and AI)."""
    from urllib.parse import quote
    from core.database import GalleryImage, SessionLocal
    words = q.lower().split()
    with SessionLocal() as db:
        rows = db.query(GalleryImage).filter(GalleryImage.is_active.isnot(False))
        if owner:
            rows = rows.filter(GalleryImage.owner == owner)
        cols = (GalleryImage.caption, GalleryImage.tags, GalleryImage.ai_tags)
        rows = rows.filter(contains_words(q, *cols))
        rows = rows.order_by(phrase_first(q, *cols), GalleryImage.created_at.desc()).limit(limit).all()
        out = []
        for g in rows:
            caption = " ".join(str(g.caption or "").split())
            tags = [t.strip() for t in f"{g.tags or ''},{g.ai_tags or ''}".split(",") if t.strip()]
            hit_tags = [t for t in dict.fromkeys(tags) if any(w in t.lower() for w in words)][:3]
            out.append(_row("image", g.id, caption[:120] or g.filename,
                            snippet=_snippet(caption, q) if len(caption) > 120 else "",
                            detail=" ".join("#" + t for t in hit_tags) or (g.created_at.date().isoformat()
                                                                          if g.created_at else ""),
                            href="#image-" + quote(str(g.id), safe="")))
        return out


for _kind, _fn in (("chat", _chats), ("wiki", _pages), ("memory", _memories), ("entity", _entities), ("todo", _todos),
                   ("doc", _docs), ("research", _research), ("automation", _automations),
                   ("project", _projects), ("skill", _skills), ("email", _emails), ("image", _images)):
    register(_kind, _fn)


def search_all(owner: Optional[str], q: str, *, limit: int = 5,
               kinds: Optional[List[str]] = None, chat_owner: Optional[str] = None) -> Dict[str, Any]:
    """``{"groups": [{"kind", "items"}]}`` in ``KIND_ORDER``, empty dropped."""
    q = " ".join(str(q or "").split())[:200]
    if not q:
        return {"groups": []}
    from src.constants import SEARCH_ALL_LIMIT_MAX
    limit = max(1, min(int(limit or 5), SEARCH_ALL_LIMIT_MAX))
    wanted = [k for k in KIND_ORDER if k in SEARCHERS
              and (not kinds or k in kinds)]
    groups = []
    for kind in wanted:
        try:
            items = SEARCHERS[kind](chat_owner if kind == "chat" else owner, q, limit)
        except Exception as exc:  # one broken store never empties palette
            logger.warning("search_all %s failed: %s", kind, exc)
            continue
        if items:
            groups.append({"kind": kind, "items": items[:limit]})
    return {"groups": groups}
