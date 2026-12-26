"""Wiki PDF reader: page images, text layer boxes, highlights per file, "Make a card".

Pages are drawn server-side (pypdfium2, as the reference shelf) with the text runs' boxes beside them, so
the browser lays transparent text over each page image for selection; no PDF script runs in the browser.
Highlights (page, rects as page fractions, text, colour) live per owner in one JSON file per PDF under
``VAULT_PDF_HIGHLIGHTS_DIR`` (keyed by the PDF's wiki path). Make a card writes them as a section of a wiki
page through the vault editor (history job ``pdfcard:<hex>``; Undo restores the page), each quote linking
back ``[[x.pdf#page=N|...]]``.
"""
from __future__ import annotations

import hashlib
import io
import json
import os
import threading
import uuid
from contextlib import contextmanager
from datetime import datetime, timezone
from pathlib import Path
from typing import Any, Dict, List, Optional

from src import constants as C
from src.vault import store as vs
from src.vault.store import VaultError

_LOCK = threading.Lock()
_PDFIUM = threading.Lock()  # pdfium is not thread-safe: one document call at a time in this process


def _pdf(owner, rel: str) -> Path:
    from src.vault import extras as vault_extras
    if not str(rel or "").lower().endswith(".pdf"):
        raise VaultError("Not a PDF file")
    path, _media = vault_extras.file_for(owner, rel)
    with open(path, "rb") as fh:
        if not fh.read(5).startswith(b"%PDF-"):
            raise VaultError("The file is not a PDF")
    return path


def _rel(owner, path: Path) -> str:
    return vs.rel_path(vs.owner_root(owner), path)


@contextmanager
def _open(path: Path):
    """The open document, under the process-wide pdfium lock."""
    try:
        import pypdfium2 as pdfium
    except ImportError:  # pragma: no cover
        raise VaultError("The PDF reader needs the pypdfium2 package")
    with _PDFIUM:
        try:
            doc = pdfium.PdfDocument(str(path))
        except Exception as exc:
            raise VaultError(f"The PDF could not be opened: {exc}")
        try:
            yield doc
        finally:
            doc.close()


# ── pages ─────────────────────────────────────────────────────────────────

def info(owner, rel: str) -> Dict[str, Any]:
    path = _pdf(owner, rel)
    with _open(path) as doc:
        pages = []
        for i in range(len(doc)):
            w, h = doc[i].get_size()
            pages.append({"page": i + 1, "width": round(w, 2), "height": round(h, 2)})
    rel = _rel(owner, path)
    return {"path": rel, "name": path.name, "pages": pages, "highlights": list_highlights(owner, rel)}


def _page(doc, page: int):
    if page < 1 or page > len(doc):
        raise VaultError("Page out of range")
    return doc[page - 1]


def page_png(owner, rel: str, page: int, width: int = 0) -> bytes:
    width = max(200, min(int(width or C.VAULT_PDF_RENDER_WIDTH), C.VAULT_PDF_RENDER_MAX_WIDTH))
    with _open(_pdf(owner, rel)) as doc:
        pg = _page(doc, page)
        w, _h = pg.get_size()
        image = pg.render(scale=width / max(1.0, w)).to_pil()
        buf = io.BytesIO()
        image.save(buf, format="PNG", optimize=False)
    return buf.getvalue()


def page_text(owner, rel: str, page: int) -> Dict[str, Any]:
    """Text runs of one page: ``[{text, x, y, w, h}]`` as fractions of the page, top-left origin."""
    with _open(_pdf(owner, rel)) as doc:
        pg = _page(doc, page)
        w, h = pg.get_size()
        tp = pg.get_textpage()
        runs = []
        try:
            for i in range(tp.count_rects()):
                left, bottom, right, top = tp.get_rect(i)
                text = tp.get_text_bounded(left, bottom, right, top)
                text = " ".join(str(text or "").split())
                if not text:
                    continue
                runs.append({"text": text, "x": round(left / w, 5), "y": round((h - top) / h, 5),
                             "w": round((right - left) / w, 5), "h": round((top - bottom) / h, 5)})
        finally:
            tp.close()
    return {"page": page, "runs": runs}


# ── highlights store ──────────────────────────────────────────────────────

def _store_file(owner, rel: str) -> Path:
    key = hashlib.sha1(rel.encode("utf-8")).hexdigest()
    return Path(C.VAULT_PDF_HIGHLIGHTS_DIR) / vs.owner_dir_name(owner) / f"{key}.json"


def _load(owner, rel: str) -> List[Dict[str, Any]]:
    try:
        data = json.loads(_store_file(owner, rel).read_text(encoding="utf-8"))
    except (OSError, ValueError):
        return []
    if not isinstance(data, dict) or data.get("path") != rel:
        return []
    items = data.get("highlights")
    return [h for h in items if isinstance(h, dict)] if isinstance(items, list) else []


def _save(owner, rel: str, items: List[Dict[str, Any]]) -> None:
    path = _store_file(owner, rel)
    path.parent.mkdir(parents=True, exist_ok=True)
    tmp = path.with_name(f".{path.name}.{uuid.uuid4().hex[:8]}.tmp")
    tmp.write_text(json.dumps({"path": rel, "highlights": items}, ensure_ascii=False), encoding="utf-8")
    os.replace(tmp, path)


def move(owner, old_rel: str, new_rel: str) -> None:
    """The PDF moved / renamed: its highlights follow (src/vault/file_moves.py)."""
    items = _load(owner, old_rel)
    if not items:
        return
    _save(owner, new_rel, _load(owner, new_rel) + items)
    try:
        _store_file(owner, old_rel).unlink()
    except OSError:
        pass


def list_highlights(owner, rel: str) -> List[Dict[str, Any]]:
    return sorted(_load(owner, rel), key=lambda h: (h.get("page", 0), (h.get("rects") or [[0, 0]])[0][1]))


def _rects(value: Any) -> List[List[float]]:
    if not isinstance(value, list) or not value:
        raise VaultError("A highlight needs at least one box")
    out = []
    for r in value[: C.VAULT_PDF_HIGHLIGHT_MAX_RECTS]:
        if not isinstance(r, (list, tuple)) or len(r) != 4:
            raise VaultError("A box is [x, y, width, height]")
        try:
            x, y, w, h = (min(1.0, max(0.0, float(v))) for v in r)
        except (TypeError, ValueError):
            raise VaultError("A box is four numbers")
        if w > 0 and h > 0:
            out.append([round(x, 5), round(y, 5), round(w, 5), round(h, 5)])
    if not out:
        raise VaultError("A highlight needs at least one box")
    return out


def add_highlight(owner, rel: str, *, page: int, rects: Any, text: str, colour: str = "") -> Dict[str, Any]:
    path = _pdf(owner, rel)
    rel = _rel(owner, path)
    with _open(path) as doc:
        count = len(doc)
    page = int(page or 0)
    if page < 1 or page > count:
        raise VaultError("Page out of range")
    text = " ".join(str(text or "").split())[: C.VAULT_PDF_HIGHLIGHT_MAX_CHARS]
    colour = colour if colour in C.VAULT_PDF_HIGHLIGHT_COLOURS else C.VAULT_PDF_HIGHLIGHT_COLOURS[0]
    item = {"id": uuid.uuid4().hex[:12], "page": page, "rects": _rects(rects), "text": text, "colour": colour,
            "created": datetime.now(timezone.utc).strftime("%Y-%m-%dT%H:%M:%SZ")}
    with _LOCK:
        items = _load(owner, rel)
        if len(items) >= C.VAULT_PDF_MAX_HIGHLIGHTS:
            raise VaultError(f"This PDF already has {C.VAULT_PDF_MAX_HIGHLIGHTS} highlights")
        items.append(item)
        _save(owner, rel, items)
    return item


def update_highlight(owner, rel: str, hid: str, *, colour: Optional[str] = None,
                     note: Optional[str] = None) -> Dict[str, Any]:
    rel = _rel(owner, _pdf(owner, rel))
    with _LOCK:
        items = _load(owner, rel)
        hit = next((h for h in items if h.get("id") == hid), None)
        if hit is None:
            raise VaultError("Highlight not found")
        if colour is not None:
            if colour not in C.VAULT_PDF_HIGHLIGHT_COLOURS:
                raise VaultError("Unknown highlight colour")
            hit["colour"] = colour
        if note is not None:
            hit["note"] = str(note)[: C.VAULT_PDF_HIGHLIGHT_MAX_CHARS]
        _save(owner, rel, items)
    return hit


def remove_highlight(owner, rel: str, hid: str) -> bool:
    rel = _rel(owner, _pdf(owner, rel))
    with _LOCK:
        items = _load(owner, rel)
        kept = [h for h in items if h.get("id") != hid]
        if len(kept) == len(items):
            raise VaultError("Highlight not found")
        _save(owner, rel, kept)
    return True


# ── Make a card ───────────────────────────────────────────────────────────

def default_card_page(rel: str) -> str:
    folder, _, name = rel.rpartition("/")
    stem = name[:-4] if name.lower().endswith(".pdf") else name
    return (folder + "/" if folder else "") + f"{stem} notes.md"


def card_text(rel: str, items: List[Dict[str, Any]]) -> str:
    name = rel.rsplit("/", 1)[-1]
    blocks = []
    for h in items:
        quote = " ".join(str(h.get("text") or "").split()) or "(no text)"
        link = f"[[{rel}#page={int(h.get('page') or 1)}|{name}, p. {int(h.get('page') or 1)}]]"
        block = f"> {quote}\n> {link}"
        if str(h.get("note") or "").strip():
            block += "\n\n" + str(h["note"]).strip()
        blocks.append(block)
    return "\n\n".join(blocks)


def make_card(owner, rel: str, *, page_path: str = "", heading: str = "",
              ids: Optional[List[str]] = None) -> Dict[str, Any]:
    """Highlights (all, or ``ids``) as section ``heading`` of ``page_path`` (made when missing; the section
    replaced when there). One history job; its Undo puts the page back."""
    from src.vault import editor as vault_editor
    from src.vault import history as vault_history
    from src.vault import knowledge as vault_knowledge
    rel = _rel(owner, _pdf(owner, rel))
    items = list_highlights(owner, rel)
    if ids:
        want = set(ids)
        items = [h for h in items if h.get("id") in want]
    if not items:
        raise VaultError("No highlights to put on a card")
    heading = str(heading or "").strip().lstrip("#").strip() or C.VAULT_PDF_CARD_HEADING
    target = str(page_path or "").strip().strip("/") or default_card_page(rel)
    if not target.lower().endswith(".md"):
        target += ".md"
    text = card_text(rel, items)
    root = vs.owner_root(owner, create=True)
    job = f"pdfcard:{uuid.uuid4().hex[:12]}"
    cur = vault_history.current()
    author = cur.get("author") if cur.get("author") in vault_history.AUTHORS else "user"
    with vault_history.actor(author, session=cur.get("session"), job=job, reason="highlights card"):
        try:
            existing = vs.find_existing(root, target)
        except VaultError:
            existing = None
        if existing is not None and existing.is_file():
            page = vault_editor.page_view(owner, vs.rel_path(root, existing))
            body, _note = vault_knowledge.replace_section(page["body"], "## " + heading, text, create=True)
            out = vault_editor.save_page(owner, page["path"], body=body, base_hash=page["hash"])
            created = False
        else:
            folder, _, name = target.rpartition("/")
            body = f"Highlights from [[{rel}|{rel.rsplit('/', 1)[-1]}]].\n\n## {heading}\n\n{text}\n"
            out = vault_editor.create_page(owner, folder, name[:-3], body)
            created = True
    return {"job": job, "path": out["path"], "created": created, "count": len(items)}
