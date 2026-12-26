"""Lookout card links: ``open {kind, id}`` checked against the owner's items; one-tap actions."""
from __future__ import annotations

import logging
import re
from typing import Any, Dict, Optional, Tuple

from src.constants import LOOKOUT_OPEN_ID_MAX, LOOKOUT_OPEN_KINDS

logger = logging.getLogger(__name__)

_ALIASES = {"page": "wiki", "todo": "task", "doc": "document", "session": "chat", "contact": "entity",
            "settings": "setting"}
_ID_RE = re.compile(r"^[^\x00-\x1f\x7f]{1,%d}$" % LOOKOUT_OPEN_ID_MAX)
OPEN_ACTIONS: Dict[str, Tuple[str, str, str, str, str]] = {
    "automation": ("automations", "control_automation", "run_now", "automation_id", "Run now"),
    "task": ("tasks", "change_task", "complete", "id", "Mark done"),
}


def _db():
    from core.database import SessionLocal
    return SessionLocal()


def _owned(row_owner, owner) -> bool:
    from core.owner_identity import owns
    return owns(row_owner, owner, empty="ownerless")


def _wiki(owner, ident: str) -> Optional[Dict[str, Any]]:
    from src.vault import editor as vault_editor, store as vs
    if not vs.enabled():
        return None
    name = ident[2:-2] if ident.startswith("[[") and ident.endswith("]]") else ident
    name = name.split("|", 1)[0].strip()
    target = name.split("#", 1)[0].strip()
    if not target:
        return None
    sess = vault_editor._session()
    try:
        rel = target if target.lower().endswith(".md") else target + ".md"
        row = vault_editor._page_at(sess, owner, rel)
        path = row.path if row is not None else ""
    finally:
        sess.close()
    if not path:
        hit = vault_editor.resolve_many(owner, [target]).get(target)
        if not hit or (hit.get("matches") and len(hit["matches"]) > 1):
            return None
        path = hit.get("path") or ""
    if not path:
        return None
    return {"id": path, "label": path.rsplit("/", 1)[-1][:-3] if path.endswith(".md") else path}


def _document(owner, ident: str) -> Optional[Dict[str, Any]]:
    from core.database import Document, Session as ChatSession
    db = _db()
    try:
        doc = db.query(Document).filter(Document.id == ident).first()
        if doc is None:
            return None
        ok = _owned(doc.owner, owner)
        if not ok and doc.owner is None and doc.session_id:
            row = db.query(ChatSession.owner).filter(ChatSession.id == doc.session_id).first()
            ok = row is not None and row[0] == owner
        return {"id": doc.id, "label": doc.title or "Document"} if ok else None
    finally:
        db.close()


def _automation(owner, ident: str) -> Optional[Dict[str, Any]]:
    from core.database import Automation
    db = _db()
    try:
        row = db.query(Automation).filter(Automation.id == ident).first()
        return {"id": row.id, "label": row.name or "Automation"} if row is not None and _owned(row.owner, owner) \
            else None
    finally:
        db.close()


def _task(owner, ident: str) -> Optional[Dict[str, Any]]:
    from core.database import TaskItem
    from src.tasks.store import task_owner
    db = _db()
    try:
        row = db.query(TaskItem).filter(TaskItem.owner == task_owner(owner), TaskItem.id == ident,
                                        TaskItem.deleted_at.is_(None)).first()
        return {"id": row.id, "label": row.title or "Task", "open_item": int(row.status or 0) == 0} \
            if row is not None else None
    finally:
        db.close()


def _entity(owner, ident: str) -> Optional[Dict[str, Any]]:
    from src.entities.store import get_entity
    try:
        ent = get_entity(owner, ident)
    except Exception:
        return None
    return {"id": str(ent.get("id") or ident), "label": str(ent.get("name") or "Entity")}


def _memory(owner, ident: str) -> Optional[Dict[str, Any]]:
    from src.lookout.core import _MANAGERS
    manager = _MANAGERS.get("memory")
    if manager is None:
        return None
    for m in manager.load(owner=owner) or []:
        if isinstance(m, dict) and str(m.get("id") or "") == ident:
            return {"id": ident, "label": str(m.get("text") or "Memory")[:60]}
    return None


def _chat(owner, ident: str) -> Optional[Dict[str, Any]]:
    from core.database import Session as ChatSession
    db = _db()
    try:
        row = db.query(ChatSession).filter(ChatSession.id == ident).first()
        return {"id": row.id, "label": row.name or "Chat"} if row is not None and _owned(row.owner, owner) else None
    finally:
        db.close()


def _project(owner, ident: str) -> Optional[Dict[str, Any]]:
    from src.projects import store as projects
    try:
        proj = projects.get(owner, ident, detail=False)
    except Exception:
        return None
    return {"id": str(proj.get("id") or ident), "label": str(proj.get("name") or "Project")}


def _setting(owner, ident: str) -> Optional[Dict[str, Any]]:
    from src.settings.store import DEFAULT_SETTINGS
    from src.tools.settings import settings_link
    link = settings_link(ident) if ident in DEFAULT_SETTINGS else None
    if not link:
        return None
    return {"id": ident, "label": link.get("label") or ident, "tab": link.get("tab") or ""}


def _note(owner, ident: str) -> Optional[Dict[str, Any]]:
    from src.vault.notes import get_note
    note = get_note(ident, owner)
    return {"id": ident, "label": str(getattr(note, "title", "") or "Note")} if note is not None else None


_CHECKS = {"wiki": _wiki, "document": _document, "automation": _automation, "task": _task, "entity": _entity,
           "memory": _memory, "chat": _chat, "project": _project, "setting": _setting, "note": _note}


def check_open(owner, raw: Any, *, where: str = "chat") -> Optional[Dict[str, Any]]:
    """``{kind, id, label}`` when ``raw`` names an existing item of ``owner``; else None (logged)."""
    if not raw:
        return None
    if not isinstance(raw, dict):
        logger.info("Lookout %s card: open dropped (not an object)", where)
        return None
    kind = str(raw.get("kind") or "").strip().lower()
    kind = _ALIASES.get(kind, kind)
    ident = str(raw.get("id") or raw.get("path") or raw.get("key") or "").strip()
    if kind not in LOOKOUT_OPEN_KINDS or not _ID_RE.match(ident):
        logger.info("Lookout %s card: open dropped (kind %r)", where, kind[:40])
        return None
    try:
        found = _CHECKS[kind](owner, ident)
    except Exception as exc:
        logger.info("Lookout %s card: open %s check failed: %s", where, kind, exc)
        found = None
    if not found:
        logger.info("Lookout %s card: open dropped (%s %r not found for the user)", where, kind, ident[:80])
        return None
    out = {"kind": kind, "id": found["id"], "label": str(found.get("label") or "")[:80]}
    if found.get("tab"):
        out["tab"] = found["tab"]
    if kind == "task" and not found.get("open_item"):
        out["closed"] = True
    return out


def open_action(owner, target: Dict[str, Any], *, session_id: str = "") -> Optional[Dict[str, Any]]:
    """Stored pane action for ``target`` -> ``{"id", "label"}``; runs only after Confirm (pane run route)."""
    from src.lookout import pane as lookout_pane
    spec = OPEN_ACTIONS.get(str(target.get("kind") or ""))
    if not spec or target.get("closed"):
        return None
    area, tool, action, arg, label = spec
    return lookout_pane.add_link_action(owner, area, {"tool": tool, "args": {"action": action, arg: target["id"]}},
                                        text=f"{label}: {target.get('label') or target['id']}",
                                        session_id=session_id)


def attach(owner, card: Dict[str, Any], raw: Any, *, where: str = "chat", session_id: str = "") -> None:
    """Checked ``open`` (+ one-tap action id) onto ``card``; nothing on a bad link."""
    target = check_open(owner, raw, where=where)
    if not target:
        return
    act = open_action(owner, target, session_id=session_id)
    if act:
        target["action"] = act
    card["open"] = target
