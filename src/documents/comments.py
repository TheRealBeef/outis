"""Document comments and share links."""
from __future__ import annotations

import hashlib
from src.constants import LEGACY_PRODUCT_NAME
from src.constants import FAVICON_LINK_HTML
import html
import re
import secrets
import threading
import time
import uuid
from collections import OrderedDict, defaultdict, deque
from datetime import datetime, timedelta
from typing import Any, Dict, List, Optional, Tuple

from src.constants import (
    DOC_COMMENT_AGENT_MAX_CHARS, DOC_COMMENT_ANCHOR_CACHE_MAX, DOC_COMMENT_CONTEXT_CHARS, DOC_COMMENT_MAX_CHARS,
    DOC_COMMENT_QUOTE_MAX_CHARS, DOC_COMMENTS_GUEST_PER_DOC_MAX, DOC_COMMENTS_PER_DOC_MAX,
    DOC_SHARE_EXPIRED_PURGE_DAYS, DOC_SHARE_GUEST_NAME_MAX_CHARS, DOC_SHARE_LINKS_PER_DOC_MAX,
    DOC_SHARE_MAX_DAYS, DOC_SHARE_PUBLIC_COMMENTS_MAX, DOC_SHARE_RATE_MAX_KEYS, DOC_SHARE_TOKEN_BYTES,
)
from core.lru import LRU, MISSING

SHARE_PATH_PREFIX = "/share/d/"
_RICH_LANGS = {"richtext", "rich-text", "html"}
_SPACE_RE = re.compile(r"\s+")
_CONTROL_RE = re.compile(r"[\x00-\x08\x0b\x0c\x0e-\x1f\x7f]")


class CommentError(ValueError):
    """Refused comment/share request (bad input, not found, limits)."""


def _now() -> datetime:
    return datetime.utcnow()


# ── anchoring ─────────────────────────────────────────────────────────────

def anchor_text(content: Optional[str], language: Optional[str]) -> str:
    """Anchor text: visible text for rich text, raw content otherwise."""
    if (language or "").lower() in _RICH_LANGS:
        from core.document_text import visible_text
        return visible_text(content or "")
    return content or ""


def _normalize(text: str) -> str:
    return _SPACE_RE.sub(" ", text or "").strip()


def _clean_line(value: Any, limit: int) -> str:
    text = _CONTROL_RE.sub("", str(value or ""))
    return _normalize(text)[:limit]


def _common_suffix_len(a: str, b: str) -> int:
    n = 0
    for x, y in zip(reversed(a), reversed(b)):
        if x != y:
            break
        n += 1
    return n


def _common_prefix_len(a: str, b: str) -> int:
    n = 0
    for x, y in zip(a, b):
        if x != y:
            break
        n += 1
    return n


def resolve_anchor(text: str, quote: Optional[str], prefix: Optional[str] = "",
                   suffix: Optional[str] = "", offset: Optional[int] = None,
                   *, normalized: bool = False) -> Optional[Tuple[int, int]]:
    """Find quote in ``text`` (whitespace-normalized). (start, end) or None."""
    q = _normalize(quote or "")
    if not q:
        return None
    hay = text if normalized else _normalize(text)
    pre = _normalize(prefix or "")
    suf = _normalize(suffix or "")
    hits = []
    start = hay.find(q)
    while start != -1 and len(hits) < 500:
        hits.append(start)
        start = hay.find(q, start + 1)
    if not hits:
        return None
    best = None
    best_score = None
    for h in hits:
        before = hay[max(0, h - len(pre) - 1):h].rstrip() if pre else ""
        after = hay[h + len(q):h + len(q) + len(suf) + 1].lstrip() if suf else ""
        context = (_common_suffix_len(before, pre) if pre else 0) + (_common_prefix_len(after, suf) if suf else 0)
        distance = abs(h - offset) if isinstance(offset, int) else 0
        score = (context, -distance)
        if best_score is None or score > best_score:
            best, best_score = h, score
    return best, best + len(q)


def make_anchor(text: str, quote: str, offset: Optional[int]) -> Dict[str, Any]:
    """Stored anchor: quote plus context from server's own text copy."""
    q = _clean_line(quote, DOC_COMMENT_QUOTE_MAX_CHARS)
    if not q:
        return {"quote": None, "prefix": None, "suffix": None, "anchor_offset": None}
    hay = _normalize(text)
    found = resolve_anchor(hay, q, offset=offset, normalized=True)
    if not found:
        raise CommentError("The selected text is not in the saved document; save first and try again.")
    s, e = found
    ctx = DOC_COMMENT_CONTEXT_CHARS
    return {
        "quote": q,
        "prefix": hay[max(0, s - ctx):s],
        "suffix": hay[e:e + ctx],
        "anchor_offset": s,
    }


# ── comments ──────────────────────────────────────────────────────────────

def _comment_dict(c) -> Dict[str, Any]:
    return {
        "id": c.id,
        "parent_id": c.parent_id,
        "author": c.author or "",
        "author_kind": c.author_kind or "user",
        "body": c.body or "",
        "quote": c.quote,
        "status": c.status or "open",
        "created_at": c.created_at.isoformat() + "Z" if c.created_at else None,
        "updated_at": c.updated_at.isoformat() + "Z" if c.updated_at else None,
    }


_ANCHOR_CACHE = LRU(DOC_COMMENT_ANCHOR_CACHE_MAX)


def _cached_anchor(text_key: str, hay: str, c) -> Optional[Tuple[int, int]]:
    """Resolved anchor per comment + text version (small LRU)."""
    key = (text_key, c.id, c.quote, c.prefix, c.suffix, c.anchor_offset)
    hit = _ANCHOR_CACHE.get(key, MISSING)
    if hit is not MISSING:
        return hit
    return _ANCHOR_CACHE.put(key, resolve_anchor(hay, c.quote, c.prefix, c.suffix, c.anchor_offset,
                                                 normalized=True))


def list_threads(db, doc, *, include_resolved: bool = True,
                 limit: Optional[int] = None) -> List[Dict[str, Any]]:
    """Threads (root + replies), anchors resolved on current text."""
    from core.database import DocumentComment
    rows = (db.query(DocumentComment)
            .filter(DocumentComment.document_id == doc.id)
            .order_by(DocumentComment.created_at.asc())
            .all())
    text = _normalize(anchor_text(doc.current_content, doc.language))
    text_key = f"{doc.id}:{len(text)}:{hashlib.blake2b(text.encode('utf-8', 'surrogatepass'), digest_size=16).hexdigest()}"
    roots: Dict[str, Dict[str, Any]] = {}
    replies: Dict[str, List[Dict[str, Any]]] = defaultdict(list)
    for c in rows:
        if c.parent_id:
            replies[c.parent_id].append(_comment_dict(c))
            continue
        if not include_resolved and (c.status or "open") != "open":
            continue
        item = _comment_dict(c)
        if c.quote:
            found = _cached_anchor(text_key, text, c)
            item["orphaned"] = found is None
            item["anchor_start"] = found[0] if found else None
        else:
            item["orphaned"] = False
            item["anchor_start"] = None
        roots[c.id] = item
    out = []
    for cid, item in roots.items():
        item["replies"] = replies.get(cid, [])
        out.append(item)
    out.sort(key=lambda t: (t["orphaned"], t["anchor_start"] if t["anchor_start"] is not None else 10**12,
                            t["created_at"] or ""))
    if limit is not None:
        out = out[:max(0, int(limit))]
    return out


def add_comment(db, doc, *, author: str, author_kind: str, body: str, quote: str = "",
                offset: Optional[int] = None, parent_id: Optional[str] = None,
                share_link_id: Optional[str] = None) -> Dict[str, Any]:
    from core.database import DocumentComment
    text = _CONTROL_RE.sub("", str(body or "")).strip()
    if not text:
        raise CommentError("Comment text is empty.")
    limit = DOC_COMMENT_AGENT_MAX_CHARS if author_kind == "agent" else DOC_COMMENT_MAX_CHARS
    if len(text) > limit:
        raise CommentError(f"Comment is longer than {limit} characters.")
    count = db.query(DocumentComment).filter(DocumentComment.document_id == doc.id).count()
    if count >= DOC_COMMENTS_PER_DOC_MAX:
        raise CommentError("This document has too many comments.")
    if author_kind == "guest":
        # guests' smaller cap: can't lock out owner
        guests = (db.query(DocumentComment)
                  .filter(DocumentComment.document_id == doc.id, DocumentComment.author_kind == "guest")
                  .count())
        if guests >= DOC_COMMENTS_GUEST_PER_DOC_MAX:
            raise CommentError("This document takes no more guest comments.")
    anchor = {"quote": None, "prefix": None, "suffix": None, "anchor_offset": None}
    if parent_id:
        root = (db.query(DocumentComment)
                .filter(DocumentComment.id == parent_id, DocumentComment.document_id == doc.id)
                .first())
        if root is None or root.parent_id:
            raise CommentError("Comment thread not found.")
    elif quote:
        try:
            off = int(offset) if offset is not None else None
        except (TypeError, ValueError):
            off = None
        anchor = make_anchor(anchor_text(doc.current_content, doc.language), quote, off)
    row = DocumentComment(
        id=str(uuid.uuid4()), document_id=doc.id, parent_id=parent_id or None,
        author=_clean_line(author, DOC_SHARE_GUEST_NAME_MAX_CHARS * 2) or "", author_kind=author_kind,
        body=text, share_link_id=share_link_id, status="open", **anchor,
    )
    db.add(row)
    if parent_id and root is not None and (root.status or "open") != "open":
        root.status = "open"
    db.commit()
    return _comment_dict(row)


def _get_comment(db, doc, comment_id: str):
    from core.database import DocumentComment
    row = (db.query(DocumentComment)
           .filter(DocumentComment.id == comment_id, DocumentComment.document_id == doc.id)
           .first())
    if row is None:
        raise CommentError("Comment not found.")
    return row


def set_status(db, doc, comment_id: str, status: str) -> Dict[str, Any]:
    if status not in ("open", "resolved"):
        raise CommentError("Status must be open or resolved.")
    row = _get_comment(db, doc, comment_id)
    if row.parent_id:
        row = _get_comment(db, doc, row.parent_id)
    row.status = status
    db.commit()
    return _comment_dict(row)


def delete_comment(db, doc, comment_id: str, *, user: Optional[str], is_owner: bool) -> None:
    """Author deletes own comment; doc owner also guest / assistant ones."""
    from core.database import DocumentComment
    row = _get_comment(db, doc, comment_id)
    own = (row.author_kind == "user" and (row.author or "") == (user or ""))
    if not own and not (is_owner and row.author_kind in ("guest", "agent")):
        raise CommentError("You can only delete your own comments.")
    if not row.parent_id:
        db.query(DocumentComment).filter(DocumentComment.parent_id == row.id).delete()
    db.delete(row)
    db.commit()


def undo_agent_reply(owner, *, document_id: str, comment_id: str) -> None:
    """Undo of one agent comment_reply (src/data/bulk_tidy._INTERNAL_UNDO); agent replies only."""
    from core.database import Document, DocumentComment, SessionLocal
    with SessionLocal() as db:
        doc = db.query(Document).filter(Document.id == document_id).first()
        if doc is None or (doc.owner or "") != (owner or ""):
            raise CommentError("document not found")
        row = db.query(DocumentComment).filter(DocumentComment.id == comment_id,
                                               DocumentComment.document_id == doc.id).first()
        if row is None or row.author_kind != "agent" or not row.parent_id:
            raise CommentError("not an agent reply")
        delete_comment(db, doc, comment_id, user=None, is_owner=True)


def _agent_cut(text: Any, limit: int) -> str:
    """``text`` within ``limit``, marked when cut."""
    from src.constants import AUTOMATION_TEXT_CUT_MARKER
    text = str(text or "")
    return text if len(text) <= limit else text[:limit].rstrip() + AUTOMATION_TEXT_CUT_MARKER


def open_comments_for_agent(db, doc, limit: int) -> List[Dict[str, Any]]:
    """Open threads, compact, for agent; text untrusted."""
    from src.constants import (DOC_COMMENT_AGENT_BODY_CHARS, DOC_COMMENT_AGENT_QUOTE_CHARS,
                               DOC_COMMENT_AGENT_REPLY_CHARS)
    out = []
    for t in list_threads(db, doc, include_resolved=False)[:limit]:
        out.append({
            "id": t["id"],
            "author": t["author"],
            "author_kind": t["author_kind"],
            "quote": _agent_cut(t["quote"], DOC_COMMENT_AGENT_QUOTE_CHARS) or None,
            "orphaned": t["orphaned"],
            "body": _agent_cut(t["body"], DOC_COMMENT_AGENT_BODY_CHARS),
            "replies": [{"id": r["id"], "author": r["author"], "author_kind": r["author_kind"],
                         "body": _agent_cut(r["body"], DOC_COMMENT_AGENT_REPLY_CHARS)} for r in t["replies"][-5:]],
        })
    return out


def count_open(db, doc) -> int:
    from core.database import DocumentComment
    return (db.query(DocumentComment)
            .filter(DocumentComment.document_id == doc.id, DocumentComment.parent_id.is_(None),
                    DocumentComment.status == "open")
            .count())


# ── share links ───────────────────────────────────────────────────────────

def hash_token(token: str) -> str:
    return hashlib.sha256((token or "").encode("utf-8")).hexdigest()


def _link_dict(link) -> Dict[str, Any]:
    return {
        "id": link.id,
        "mode": link.mode,
        "created_at": link.created_at.isoformat() + "Z" if link.created_at else None,
        "expires_at": link.expires_at.isoformat() + "Z" if link.expires_at else None,
        "revoked": bool(link.revoked_at),
        "expired": bool(link.expires_at and link.expires_at <= _now()),
        "last_used_at": link.last_used_at.isoformat() + "Z" if link.last_used_at else None,
    }


def create_link(db, doc, *, mode: str, expires_days: Optional[int], created_by: Optional[str]) -> Tuple[Dict[str, Any], str]:
    from core.database import DocumentShareLink
    if mode not in ("view", "comment"):
        raise CommentError("Mode must be view or comment.")
    purge_old_links(db, doc)
    now = _now()
    active = (db.query(DocumentShareLink)
              .filter(DocumentShareLink.document_id == doc.id, DocumentShareLink.revoked_at.is_(None),
                      (DocumentShareLink.expires_at.is_(None)) | (DocumentShareLink.expires_at > now))
              .count())
    if active >= DOC_SHARE_LINKS_PER_DOC_MAX:
        raise CommentError("Too many active links for this document; revoke one first.")
    expires_at = None
    if expires_days not in (None, "", 0):
        try:
            days = int(expires_days)
        except (TypeError, ValueError):
            raise CommentError("Expiry must be a number of days.")
        if days < 1 or days > DOC_SHARE_MAX_DAYS:
            raise CommentError(f"Expiry must be 1-{DOC_SHARE_MAX_DAYS} days.")
        expires_at = _now() + timedelta(days=days)
    token = secrets.token_urlsafe(DOC_SHARE_TOKEN_BYTES)
    link = DocumentShareLink(
        id=str(uuid.uuid4()), document_id=doc.id, token_hash=hash_token(token), mode=mode,
        created_by=created_by or "", expires_at=expires_at,
    )
    db.add(link)
    db.commit()
    return _link_dict(link), token


def shared_publicly(document_id: Any = None, comment_id: Any = None) -> bool:
    """Has the document (by id, or the comment's document) a live share link? Unknown -> True (fail safe):
    an agent reply then counts as published outside the app."""
    from core.database import DocumentComment, DocumentShareLink, SessionLocal
    try:
        with SessionLocal() as db:
            doc_id = str(document_id or "").strip()
            if not doc_id and comment_id:
                row = db.get(DocumentComment, str(comment_id).strip())
                doc_id = row.document_id if row else ""
            if not doc_id:
                return True
            now = _now()
            return db.query(DocumentShareLink).filter(
                DocumentShareLink.document_id == doc_id, DocumentShareLink.revoked_at.is_(None),
                (DocumentShareLink.expires_at.is_(None)) | (DocumentShareLink.expires_at > now)).first() is not None
    except Exception:
        return True


def purge_old_links(db, doc) -> int:
    """Purge long-expired / revoked links. Returns count."""
    from core.database import DocumentShareLink
    cutoff = _now() - timedelta(days=DOC_SHARE_EXPIRED_PURGE_DAYS)
    rows = (db.query(DocumentShareLink)
            .filter(DocumentShareLink.document_id == doc.id,
                    ((DocumentShareLink.expires_at.isnot(None)) & (DocumentShareLink.expires_at <= cutoff))
                    | ((DocumentShareLink.revoked_at.isnot(None)) & (DocumentShareLink.revoked_at <= cutoff)))
            .all())
    for r in rows:
        db.delete(r)
    if rows:
        db.commit()
    return len(rows)


def list_links(db, doc) -> List[Dict[str, Any]]:
    from core.database import DocumentShareLink
    rows = (db.query(DocumentShareLink)
            .filter(DocumentShareLink.document_id == doc.id)
            .order_by(DocumentShareLink.created_at.desc())
            .all())
    return [_link_dict(r) for r in rows]


def revoke_link(db, doc, link_id: str) -> None:
    from core.database import DocumentShareLink
    row = (db.query(DocumentShareLink)
           .filter(DocumentShareLink.id == link_id, DocumentShareLink.document_id == doc.id)
           .first())
    if row is None:
        raise CommentError("Link not found.")
    if row.revoked_at is None:
        row.revoked_at = _now()
        db.commit()


_RESERVED_GUEST_NAMES = {"owner", "assistant", "admin", "administrator", "system", "outis", LEGACY_PRODUCT_NAME}


def check_guest_name(name: str, owner: Optional[str]) -> str:
    """Cleaned guest name; CommentError when empty or reserved."""
    guest = _clean_line(name, DOC_SHARE_GUEST_NAME_MAX_CHARS)
    if not guest:
        raise CommentError("Please enter your name.")
    folded = guest.casefold()
    if folded in _RESERVED_GUEST_NAMES or (owner and folded == str(owner).casefold()):
        raise CommentError("Please use a different name.")
    return guest


def resolve_token(db, token: str):
    """(link, doc) for live token, else None (all failures look alike)."""
    from core.database import Document, DocumentShareLink
    if not token or len(token) > 200:
        return None
    link = db.query(DocumentShareLink).filter(DocumentShareLink.token_hash == hash_token(token)).first()
    if link is None or link.revoked_at is not None:
        return None
    if link.expires_at is not None and link.expires_at <= _now():
        return None
    doc = db.query(Document).filter(Document.id == link.document_id).first()
    if doc is None or not doc.is_active or getattr(doc, "archived", False):
        return None
    return link, doc


# ── rate limit ────────────────────────────────────────────────────────────

class RateLimiter:
    """Sliding-window counter per key; bounded LRU, in memory."""

    def __init__(self, max_keys: int = DOC_SHARE_RATE_MAX_KEYS):
        self._hits: "OrderedDict[str, Tuple[float, deque]]" = OrderedDict()
        self._max = max(1, int(max_keys))
        self._lock = threading.Lock()

    def __len__(self) -> int:
        return len(self._hits)

    def allow(self, key: str, limit: int, window_seconds: float) -> bool:
        now = time.monotonic()
        with self._lock:
            for _ in range(2):
                if not self._hits:
                    break
                old_key, (old_win, old_q) = next(iter(self._hits.items()))
                if old_key == key or (old_q and now - old_q[-1] <= old_win):
                    break
                self._hits.popitem(last=False)
            entry = self._hits.get(key)
            if entry is None:
                q = deque()
                self._hits[key] = (window_seconds, q)
            else:
                q = entry[1]
                self._hits[key] = (window_seconds, q)
                self._hits.move_to_end(key)
            while q and now - q[0] > window_seconds:
                q.popleft()
            if len(q) >= limit:
                return False
            q.append(now)
            while len(self._hits) > self._max:
                self._hits.popitem(last=False)
            return True


SHARE_RATE = RateLimiter()


# ── public render ─────────────────────────────────────────────────────────

def _render_body(doc, images=None) -> str:
    """``images`` inlines images before sanitising."""
    from src.documents.extras import sanitize_for_pdf
    lang = (doc.language or "").lower()
    content = doc.current_content or ""
    if images is None:
        from src.research.images import embed_local_images
        owner = getattr(doc, "owner", None)
        images = lambda h: embed_local_images(owner, h)  # noqa: E731
    if lang in _RICH_LANGS:
        return sanitize_for_pdf(images(content))
    if lang in ("markdown", "text", "", "email"):
        if lang == "markdown":
            import markdown as _md
            from src.documents.latex.mathsrc import protect_markdown
            md_text, restore = protect_markdown(content)
            rendered = restore(_md.markdown(md_text, extensions=["extra", "sane_lists"]))
            return sanitize_for_pdf(images(rendered))
        return f'<pre class="plain">{html.escape(content)}</pre>'
    return f'<pre class="code">{html.escape(content)}</pre>'


_PUBLIC_CSS = """
:root{color-scheme:dark}
body{margin:0;background:#111;color:#ddd;font:15px/1.6 'Fira Code',ui-monospace,monospace}
main{max-width:820px;margin:0 auto;padding:24px 16px 64px}
h1.doc-title{font-size:1.4em;margin:0 0 4px}
.meta{opacity:.6;font-size:.8em;margin-bottom:20px}
article{background:#1a1a1a;border:1px solid #333;border-radius:8px;padding:20px;overflow-wrap:anywhere}
article img{max-width:100%;height:auto}
article table{border-collapse:collapse}article td,article th{border:1px solid #333;padding:4px 8px}
pre{white-space:pre-wrap;overflow-wrap:anywhere}
a{color:#e06c75}
section#comments{margin-top:28px}
.c{border:1px solid #333;border-radius:6px;padding:8px 10px;margin:8px 0;background:#161616}
.c .who{font-size:.8em;opacity:.7}.c blockquote{margin:4px 0;padding-left:8px;border-left:2px solid #555;opacity:.8}
.c .r{margin-left:16px}.c .g{opacity:.6}
form{display:flex;flex-direction:column;gap:8px;margin-top:12px}
input,textarea,button{font:inherit;background:#1a1a1a;color:#ddd;border:1px solid #444;border-radius:6px;padding:6px 8px}
button{cursor:pointer;align-self:flex-start}
.note{padding:8px 10px;border:1px solid #555;border-radius:6px;margin:8px 0}
"""


def public_author(item: Dict[str, Any]) -> str:
    """Escaped author label for public page; owner login never shown."""
    kind = item.get("author_kind") or "user"
    if kind == "user":
        return "Owner"
    if kind == "agent":
        return "Assistant"
    return f"{html.escape(item.get('author') or 'Someone')} <span class=\"g\">(guest)</span>"


def render_public_page(doc, link, threads: List[Dict[str, Any]], *, form_action: str, notice: str = "") -> str:
    """Self-contained read-only page: no scripts, app chrome or other docs."""
    esc = html.escape
    css, article = _PUBLIC_CSS, "<article>"
    if getattr(doc, "research_kind", None):
        from src.research import doc_look as research_doc_look
        css += research_doc_look.research_css(research_doc_look.DARK, ".research-doc ")
        css += "article.research-doc{padding:24px clamp(16px,5vw,44px)}"
        article = "<article class=\"research-doc\">"
    parts = [
        "<!doctype html><html lang=\"en\"><head><meta charset=\"utf-8\">",
        "<meta name=\"viewport\" content=\"width=device-width, initial-scale=1\">",
        "<meta name=\"robots\" content=\"noindex, nofollow\">",
        "<meta name=\"referrer\" content=\"no-referrer\">",
        FAVICON_LINK_HTML,
        f"<title>{esc(doc.title or 'Document')}</title><style>{css}</style></head><body><main>",
        f"<h1 class=\"doc-title\">{esc(doc.title or 'Document')}</h1>",
        f"<div class=\"meta\">Shared read-only{' · comments open' if link.mode == 'comment' else ''}</div>",
        f"{article}{_render_body(doc)}</article>",
    ]
    if link.mode == "comment":
        parts.append("<section id=\"comments\"><h2>Comments</h2>")
        if notice:
            parts.append(f"<div class=\"note\">{esc(notice)}</div>")
        shown = 0
        for t in threads:
            if t["status"] != "open":
                continue
            if shown >= DOC_SHARE_PUBLIC_COMMENTS_MAX:
                parts.append("<div class=\"note\">More comments are not shown here.</div>")
                break
            shown += 1
            parts.append("<div class=\"c\">")
            parts.append(f"<div class=\"who\">{public_author(t)}</div>")
            if t.get("quote"):
                parts.append(f"<blockquote>{esc(t['quote'])}</blockquote>")
            parts.append(f"<div>{esc(t['body'])}</div>")
            for r in t.get("replies") or []:
                parts.append(f"<div class=\"r\"><div class=\"who\">{public_author(r)}</div>"
                             f"<div>{esc(r['body'])}</div></div>")
            parts.append("</div>")
        parts.append(
            f"<form method=\"post\" action=\"{esc(form_action)}\">"
            f"<input name=\"name\" maxlength=\"{DOC_SHARE_GUEST_NAME_MAX_CHARS}\" placeholder=\"Your name\" required>"
            f"<input name=\"quote\" maxlength=\"{DOC_COMMENT_QUOTE_MAX_CHARS}\" placeholder=\"Text you are commenting on (optional, copy it from above)\">"
            f"<textarea name=\"body\" rows=\"4\" maxlength=\"{DOC_COMMENT_MAX_CHARS}\" placeholder=\"Comment\" required></textarea>"
            "<button type=\"submit\">Add comment</button></form></section>"
        )
    parts.append("</main></body></html>")
    return "".join(parts)

