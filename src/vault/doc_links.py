"""``[label](doc:<id>)`` / ``[label](doc:<id>#page=N)`` links from wiki pages to Library documents.

Indexed per page in ``vault_doc_links`` (``store._store_links``): a page's "Links to documents", a document's
"Linked from" wiki pages, the delete warning.
"""
from __future__ import annotations

import re
from typing import Any, Dict, List, Optional

DOC_LINK = re.compile(r"(?<!!)\[([^\]\n]*)\]\(<?doc:([A-Za-z0-9][A-Za-z0-9-]{3,63})(?:#page=(\d{1,5}))?>?\)")


def href(doc_id: str, page: Optional[int] = None) -> str:
    return f"doc:{doc_id}" + (f"#page={int(page)}" if page else "")


def link(label: str, doc_id: str, page: Optional[int] = None) -> str:
    text = re.sub(r"[\[\]\n]", " ", str(label or "")).strip() or "document"
    return f"[{text}]({href(doc_id, page)})"


def parse(body: str) -> List[Dict[str, Any]]:
    """[{label, doc_id, page}] outside code."""
    from src.vault import store as vs
    out = []
    for line in vs._without_code(body or ""):
        if "doc:" not in line:
            continue
        for m in DOC_LINK.finditer(line):
            out.append({"label": m.group(1).strip(), "doc_id": m.group(2),
                        "page": int(m.group(3)) if m.group(3) else None})
    return out


def store(sess, owner, page_id: str, body: str) -> None:
    """Rows changed only when the page's doc links did (an unchanged save pings no documents)."""
    from core.database import VaultDocLink
    want = {}
    for item in parse(body):
        key = (item["doc_id"], item["page"])
        if key not in want:
            want[key] = item["label"][:200]
    have = sess.query(VaultDocLink).filter(VaultDocLink.src_id == page_id).all()
    keep = set()
    for row in have:
        key = (row.doc_id, row.page)
        if key in want and key not in keep and row.label == want[key] and row.owner == owner:
            keep.add(key)
        else:
            sess.delete(row)
    for (doc_id, page), label in want.items():
        if (doc_id, page) not in keep:
            sess.add(VaultDocLink(owner=owner, src_id=page_id, doc_id=doc_id, page=page, label=label))


def _docs(owner, ids) -> Dict[str, Any]:
    from core.database import Document, SessionLocal
    ids = [i for i in dict.fromkeys(ids) if i]
    if not ids:
        return {}
    with SessionLocal() as db:
        q = db.query(Document).filter(Document.id.in_(ids))
        rows = q.all()
        return {d.id: {"id": d.id, "title": d.title or "Document", "active": bool(d.is_active),
                       "pages": _page_total(d.current_content)}
                for d in rows if (d.owner or None) == (owner or None) or not owner}


def _page_total(content: str) -> int:
    from src.documents import reference
    return reference.page_count(content or "")


def describe(owner, body: str) -> List[Dict[str, Any]]:
    """Doc links in ``body`` with their documents: [{doc_id, page, label, title, pages, exists}]."""
    links = parse(body)
    docs = _docs(owner, [l["doc_id"] for l in links])
    out = []
    for l in links:
        d = docs.get(l["doc_id"])
        out.append({**l, "title": d["title"] if d else "", "pages": d["pages"] if d else 0,
                    "exists": bool(d and d["active"])})
    return out


def read_note(owner, body: str) -> str:
    """One line for ``find_wiki read``: what each doc: link opens."""
    seen, bits = set(), []
    for l in describe(owner, body):
        if l["doc_id"] in seen:
            continue
        seen.add(l["doc_id"])
        if not l["exists"]:
            bits.append(f"doc:{l['doc_id']} (no such document)")
            continue
        size = f", {l['pages']} pages" if l["pages"] else ""
        bits.append(f"doc:{l['doc_id']} = \"{l['title']}\"{size}")
    if not bits:
        return ""
    return ("Document links (read pages with manage_documents read document_id pages; look at one with "
            "inspect_media path=doc:<id> pages): " + "; ".join(bits))


def linked_from(owner, doc_id: str) -> List[Dict[str, Any]]:
    """Live wiki pages linking document ``doc_id``: [{id, path, title, pages}]."""
    from core.database import VaultDocLink, VaultPage
    from src.constants import VAULT_TRASH_FOLDER
    from src.vault import store as vs
    sess = vs._default_session()
    try:
        rows = vs._owner_filter(sess.query(VaultDocLink), VaultDocLink.owner, owner or None).filter(
            VaultDocLink.doc_id == doc_id).all()
        out: Dict[str, Dict[str, Any]] = {}
        for r in rows:
            page = sess.get(VaultPage, r.src_id)
            if page is None or str(page.path or "").startswith((".", VAULT_TRASH_FOLDER + "/")):
                continue
            item = out.setdefault(page.id, {"id": page.id, "path": page.path, "title": page.title or "",
                                            "pages": []})
            if r.page and r.page not in item["pages"]:
                item["pages"].append(r.page)
        for item in out.values():
            item["pages"].sort()
        return sorted(out.values(), key=lambda i: i["path"].lower())
    finally:
        sess.close()


def forget_owner(sess, owner) -> None:
    from core.database import VaultDocLink
    sess.query(VaultDocLink).filter(VaultDocLink.owner == owner).delete(synchronize_session=False)
