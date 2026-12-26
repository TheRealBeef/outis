"""What one automation run changed."""
from __future__ import annotations

import json
import logging
import re
import threading
from datetime import datetime, timezone
from typing import Any, Dict, List, Optional
from urllib.parse import quote

from src.constants import RUN_CHANGE_LINKS, RUN_CHANGE_TEXT_CHARS, RUN_CHANGES_MAX

from src.constants import WIKI_TOOLS

logger = logging.getLogger(__name__)

_IN_APP_HREF = re.compile(
    r"^#(?:(?:session|note|email|event|document|automation|todo|memory|skill|research|entity|image|audio|project)"
    r"-[A-Za-z0-9_.:@%-]{1,200}"
    r"|open=(?:library|notes)&[A-Za-z0-9_.:@%=&+~-]{1,400}"
    r"|open=[a-z]{1,40})$")
_WIKI_TOOLS = {*WIKI_TOOLS, "manage_memory", "change_entity", "entity_facts", "link_entities",
               "manage_timeline"}
_HELPER_TOOLS = {"delegate_task"}
_TEXT = 200
_LOCK = threading.Lock()


def _clip(text: Any, limit: int = _TEXT) -> str:
    from core.text_clip import clip
    return clip(text, limit, flat=True)


def _base(tool: Any) -> str:
    from src.tools.describe import base_tool
    return base_tool(tool)


def _links(raw) -> List[Dict[str, str]]:
    links, seen = [], set()
    for link in raw or []:
        href = str((link or {}).get("href") or "") if isinstance(link, dict) else ""
        if href and href not in seen and _IN_APP_HREF.match(href):
            seen.add(href)
            links.append({"label": _clip(link.get("label") or href, 80), "href": href})
    return links[:RUN_CHANGE_LINKS]


def record(event: Dict[str, Any]) -> Dict[str, Any]:
    """Compact record from a changing ``tool_output`` event."""
    tool = str(event.get("tool") or "?")
    d = event.get("describe") if isinstance(event.get("describe"), dict) else {}
    res = d.get("result") if isinstance(d.get("result"), dict) else {}
    out: Dict[str, Any] = {"tool": tool, "title": _clip(d.get("asked") or d.get("title") or tool)}
    if res.get("headline"):
        out["headline"] = _clip(res["headline"])
    links = _links(list(d.get("links") or []) + list(res.get("links") or []))
    if links:
        out["links"] = links
    if event.get("doc_id"):
        try:
            version = int(event.get("document_version") or 0)
        except (TypeError, ValueError):
            version = 0
        out["doc"] = {"id": str(event["doc_id"]), "version": version,
                      "action": str(event.get("document_action") or ""), "title": _clip(event.get("document_title"), 120)}
    if isinstance(event.get("settings_changed"), list):
        out["settings"] = [str(k)[:80] for k in event["settings_changed"][:10]]
    undo = res.get("undo") if isinstance(res.get("undo"), dict) else {}
    if undo.get("run"):
        out["bulk_run"] = str(undo["run"])[:40]
    call = event.get("undo_call")
    if isinstance(call, dict) and isinstance(call.get("args"), dict):
        out["undo_call"] = {"tool": str(call.get("tool") or ""), "args": call["args"]}
    for key in ("undo_trash", "undo_cols", "undo_settings", "undo_file"):
        if isinstance(event.get(key), dict):
            out[key] = event[key]
    return out


def _finish_record(rec: Dict[str, Any]) -> Dict[str, Any]:
    if rec.get("undo_call"):
        try:
            from src.automations.run_undo import fingerprint
            fp = fingerprint(rec["undo_call"])
        except Exception:
            logger.debug("run change fingerprint failed", exc_info=True)
            fp = None
        if fp:
            rec["fp"] = fp
        else:
            rec.pop("undo_call", None)
    return rec


def _add(run_info: Dict[str, Any], rec: Dict[str, Any]) -> None:
    """Into live run info, or run row once records stored (late helper)."""
    late = None
    with _LOCK:
        if run_info.get("changes_stored") and run_info.get("run_id"):
            late = str(run_info["run_id"])
        else:
            changes = run_info.setdefault("changes", [])
            if len(changes) < RUN_CHANGES_MAX:
                changes.append(rec)
            else:
                run_info["changes_more"] = int(run_info.get("changes_more") or 0) + 1
    if late:
        append_late(late, [rec])


def journal_file(entry: Dict[str, Any], *, tool: str = "file_action", title: str = "") -> Dict[str, Any]:
    """Journaled file action (src/workspace/file_journal.py) on the current run; returns the record."""
    from src.workspace.file_journal import change_record
    rec = change_record(entry, tool=tool, title=title)
    if not entry.get("noop"):
        add_live(rec)
    return rec


def add_live(rec: Dict[str, Any]) -> bool:
    """app-made change record (file action, task run, page job) onto the current run; False outside a run or in a
    dry run."""
    try:
        from src.automations import scheduler as ts
        info = ts._RUN_INFO.get()
    except Exception:
        return False
    if not isinstance(info, dict) or not info.get("run_id") or info.get("dry_run") or not isinstance(rec, dict):
        return False
    info["changed"] = True
    _add(info, rec)
    return True


def note(run_info: Any, event: Dict[str, Any], *, via: Optional[str] = None) -> None:
    """Add ``event``'s record (bounded; overflow counted)."""
    if not isinstance(run_info, dict):
        return
    if _base(event.get("tool")) in _HELPER_TOOLS:
        return
    try:
        rec = _finish_record(record(event))
    except Exception:
        logger.debug("run change record failed", exc_info=True)
        return
    if via:
        rec["via"] = str(via)[:40]
    _add(run_info, rec)


def note_uncertain(run_info: Any, tool: Any, *, via: Optional[str] = None) -> None:
    """maybe-applied failure kept as ``uncertain`` (shown, counted, no undo)."""
    if not isinstance(run_info, dict) or not tool:
        return
    tool = str(tool)
    if _base(tool) in _HELPER_TOOLS:
        return
    rec = {"tool": tool, "title": _clip(f"{tool} (may have gone through)"), "uncertain": True}
    if via:
        rec["via"] = str(via)[:40]
    with _LOCK:
        for r in run_info.get("changes") or []:
            if r.get("uncertain") and r.get("tool") == tool and r.get("via") == rec.get("via"):
                return
    _add(run_info, rec)


def note_helper(event: Dict[str, Any], helper: Optional[str] = None) -> None:
    """Helper call counts for the run it works for."""
    try:
        from src.automations import scheduler as ts
        info = ts._RUN_INFO.get()
    except Exception:
        return
    if not isinstance(info, dict) or not info.get("run_id") or not isinstance(event, dict):
        return
    observe(info, event, via=f"helper {helper}" if helper else "helper")


def observe(run_info: Any, event: Any, *, via: Optional[str] = None) -> bool:
    """Record ``event`` when it changed (or may have changed) something; True when recorded."""
    if not isinstance(run_info, dict) or not isinstance(event, dict):
        return False
    try:
        from src.automations import scheduler as ts
        if ts._tool_changed_something(event):
            run_info["changed"] = True
            note(run_info, event, via=via)
            return True
        if ts._tool_write_uncertain(event):
            run_info["changed"] = True
            run_info.setdefault("uncertain_write", str(event.get("tool") or "?"))
            note_uncertain(run_info, event.get("tool"), via=via)
            return True
    except Exception:
        logger.debug("change record failed", exc_info=True)
    return False


def delivery(kind: str, title: str, *, links=None, doc: Optional[Dict[str, Any]] = None,
             vault: bool = False, undo: str = "") -> Dict[str, Any]:
    """Record of run's delivery changes."""
    rec: Dict[str, Any] = {"tool": "delivery", "delivery": kind, "title": _clip(title)}
    ls = _links(links)
    if ls:
        rec["links"] = ls
    if doc:
        rec["doc"] = {"id": str(doc.get("id") or ""), "version": int(doc.get("version") or 0),
                      "action": str(doc.get("action") or ""), "title": _clip(doc.get("title"), 120)}
    if vault:
        rec["vault"] = True
    if undo:
        rec["no_undo"] = _clip(undo)
    return rec


def store(details: Dict[str, Any], run_info: Any) -> bool:
    """Records + vault job into run details; True when any."""
    if not isinstance(run_info, dict):
        return False
    with _LOCK:
        run_info["changes_stored"] = True
        changes = list(run_info.get("changes") or [])
        more = int(run_info.get("changes_more") or 0)
    put = False
    if changes:
        details["changes"] = changes
        put = True
    if more:
        details["changes_more"] = more
        put = True
    if run_info.get("changes_session"):
        details["changes_session"] = str(run_info["changes_session"])
        put = put or bool(changes)
    if run_info.get("changes_job"):
        details["changes_job"] = str(run_info["changes_job"])
        put = True
    return put


def add_records(details: Dict[str, Any], recs: List[Dict[str, Any]]) -> bool:
    """Append ``recs`` to run details (bounded); True when any."""
    recs = [r for r in recs or [] if isinstance(r, dict)]
    if not recs:
        return False
    changes = details.setdefault("changes", [])
    for r in recs:
        if len(changes) < RUN_CHANGES_MAX:
            changes.append(r)
        else:
            details["changes_more"] = int(details.get("changes_more") or 0) + 1
    return True


def append_late(run_id: str, recs: List[Dict[str, Any]]) -> None:
    """Records after run stored its own (late helper) go onto run row."""
    try:
        from core.database import SessionLocal, AutomationRun
        with SessionLocal() as db:
            row = db.query(AutomationRun).filter(AutomationRun.id == str(run_id)).first()
            if row is None:
                return
            data = _details(row)
            if add_records(data, recs):
                row.details = json.dumps(data, ensure_ascii=False)
                db.commit()
    except Exception:
        logger.debug("late run change not saved", exc_info=True)


def _details(run: Any) -> Dict[str, Any]:
    raw = run.get("details") if isinstance(run, dict) else getattr(run, "details", None)
    if isinstance(raw, dict):
        return raw
    try:
        value = json.loads(raw) if raw else {}
    except (TypeError, ValueError):
        return {}
    return value if isinstance(value, dict) else {}


def count(details: Dict[str, Any]) -> int:
    """Changes in run details; undone = 0, overflow still counts."""
    if not isinstance(details, dict):
        return 0
    more = int(details.get("changes_more") or 0)
    n = len(details.get("changes") or []) + more
    undo = details.get("undo")
    if isinstance(undo, dict) and isinstance(undo.get("items"), list) and details.get("changes"):
        n = sum(1 for i in undo["items"] if isinstance(i, dict) and i.get("status") != "undone") + more
    rec = details.get("record")
    if isinstance(rec, dict) and not rec.get("undone"):
        n += len(rec.get("items") or []) + int(rec.get("more") or 0)
    nb = details.get("notebook")
    if isinstance(nb, dict) and not nb.get("undo"):
        n += len(((nb.get("report") or {}).get("pages")) or [])
    return n


def changed(details: Dict[str, Any]) -> bool:
    return count(details) > 0


# ── resolve (run view) ────────────────────────────────────────────────────

def _bounded(text: Optional[str]) -> Dict[str, Any]:
    s = "" if text is None else str(text)
    return {"text": s[:RUN_CHANGE_TEXT_CHARS], "cut": len(s) > RUN_CHANGE_TEXT_CHARS}


def _diff(before: Optional[str], after: Optional[str]) -> Dict[str, Any]:
    b, a = _bounded(before), _bounded(after)
    return {"before": b["text"], "after": a["text"], "truncated": b["cut"] or a["cut"]}


def _epoch(dt: Optional[datetime]) -> float:
    if dt is None:
        return 0.0
    if dt.tzinfo is None:
        dt = dt.replace(tzinfo=timezone.utc)
    return dt.timestamp()


def _owner_match(value: Any, owner: str) -> bool:
    return (value or "") == (owner or "")


def session_of(automation: Any, details: Dict[str, Any]) -> Optional[str]:
    """Chat agent wrote from, else automation's."""
    return details.get("changes_session") or getattr(automation, "session_id", None) or None


def window(run: Any) -> Optional[tuple]:
    """Older run's own window."""
    started, finished = getattr(run, "started_at", None), getattr(run, "finished_at", None)
    if started is None:
        return None
    return _epoch(started), (_epoch(finished) if finished else 9e12)


def is_vault_record(rec: Dict[str, Any]) -> bool:
    return _base(rec.get("tool")) in _WIKI_TOOLS or bool(rec.get("vault"))


def vault_pages(owner: str, automation: Any, run: Any, details: Dict[str, Any]) -> List[Dict[str, Any]]:
    """Pages run's agent / delivery changed: by vault job, else chat + window."""
    from src.vault import history as vault_history
    job = details.get("changes_job")
    if job:
        return vault_history.window_changes(owner or None, None, 0, 0, job=str(job))
    span = window(run)
    if span is None:
        return []
    return vault_history.window_changes(owner or None, session_of(automation, details), *span)


def _documents(db, owner: str, recs: List[Dict[str, Any]]) -> Dict[str, Dict[str, Any]]:
    """Item per touched document (version before run -> last written)."""
    from core.database import Document, DocumentVersion
    span: Dict[str, Dict[str, Any]] = {}
    for r in recs:
        doc = r.get("doc") or {}
        did = doc.get("id")
        if not did:
            continue
        s = span.setdefault(did, {"lo": None, "hi": 0, "actions": [], "title": doc.get("title") or ""})
        v = int(doc.get("version") or 0)
        if v:
            s["lo"] = v if s["lo"] is None else min(s["lo"], v)
            s["hi"] = max(s["hi"], v)
        if doc.get("action") and doc["action"] not in s["actions"]:
            s["actions"].append(doc["action"])
    out = {}
    for did, s in span.items():
        row = db.query(Document).filter(Document.id == did).first()
        if row is not None and not _owner_match(row.owner, owner):
            continue  # never another owner's text
        created = "create" in s["actions"] or s["lo"] == 1
        gone = row is None or row.is_active is False

        def _text(v):
            if not v or row is None:
                return None
            hit = (db.query(DocumentVersion.content)
                   .filter(DocumentVersion.document_id == did, DocumentVersion.version_number == v).first())
            return hit[0] if hit else None
        before = None if created else _text((s["lo"] or 1) - 1)
        after = _text(s["hi"]) if s["hi"] else None
        if after is None and row is not None:
            after = row.current_content or ""
        item = {"kind": "document", "label": (row.title if row is not None else s["title"]) or "Document",
                "href": f"#document-{did}", "deleted": gone,
                "change": "created" if created else "edited", "actions": s["actions"]}
        if row is not None and (before is not None or after is not None):
            item["diff"] = _diff(before or "", after or "")
        out[did] = item
    return out


_LINK_ID = re.compile(r"^#(todo|automation|session|event|entity)-([A-Za-z0-9_.:@%-]+)$")


def _link_ids(recs: List[Dict[str, Any]]) -> Dict[str, set]:
    ids: Dict[str, set] = {}
    for r in recs:
        for link in r.get("links") or []:
            m = _LINK_ID.match(link.get("href") or "")
            if m:
                ids.setdefault(m.group(1), set()).add(m.group(2))
    return ids


def _live(db, owner: str, kind: str, ids: set) -> set:
    """Ids among ``ids`` that still exist (owner's); failed lookup counts live."""
    if not ids:
        return set()
    ids = list(ids)
    try:
        if kind == "todo":
            from core.database import TaskItem
            from src.tasks.store import task_owner
            key = task_owner(owner)
            rows = (db.query(TaskItem.id, TaskItem.owner).filter(TaskItem.id.in_(ids),
                                                                 TaskItem.deleted_at.is_(None)).all())
            return {tid for tid, o in rows if _owner_match(o, key)}
        if kind == "automation":
            from core.database import Automation
            rows = db.query(Automation.id, Automation.owner).filter(Automation.id.in_(ids)).all()
            return {tid for tid, o in rows if _owner_match(o, owner)}
        if kind == "session":
            from core.database import Session as ChatSession
            rows = (db.query(ChatSession.id, ChatSession.owner)
                    .filter(ChatSession.id.in_(ids), ChatSession.trashed_at.is_(None)).all())
            return {sid for sid, o in rows if _owner_match(o, owner)}
        if kind == "event":
            from core.database import CalendarEvent
            return {u for (u,) in db.query(CalendarEvent.uid).filter(CalendarEvent.uid.in_(ids)).all()}
        if kind == "entity":
            from core.database import EntityIndex
            rows = db.query(EntityIndex.id, EntityIndex.owner).filter(EntityIndex.id.in_(ids)).all()
            return {eid for eid, o in rows if (o or "") in ("", owner or "")}
    except Exception:
        logger.debug("run changes: %s lookup failed", kind, exc_info=True)
    return set(ids)


def _page_href(path: str, page_id: str) -> str:
    """Memory / entity -> own window, else wiki."""
    from src.constants import VAULT_ENTITIES_FOLDER, VAULT_MEMORY_FOLDER
    top = (path or "").split("/", 1)[0]
    if top == VAULT_MEMORY_FOLDER:
        return "#open=memory"
    if top == VAULT_ENTITIES_FOLDER:
        return "#open=entities"
    return "#open=library&tab=wiki&page=" + quote(path, safe="")


def resolve(db, owner: str, automation: Any, run: Any) -> Dict[str, Any]:
    """Run view Changes: {"items": [...], "more": n, "record": bool}."""
    details = _details(run)
    recs = [r for r in details.get("changes") or [] if isinstance(r, dict)]
    owner = owner or ""
    items: List[Dict[str, Any]] = []
    docs = _documents(db, owner, recs)
    wiki: List[Dict[str, Any]] = []
    if recs and any(is_vault_record(r) for r in recs):
        try:
            wiki = vault_pages(owner, automation, run, details)
        except Exception:
            logger.debug("run changes: vault history unavailable", exc_info=True)
    ids = _link_ids(recs)
    live = {kind: _live(db, owner, kind, v) for kind, v in ids.items()}
    shown_docs = set()
    pos = {id(r): i for i, r in enumerate(recs)}
    for r in recs:
        did = (r.get("doc") or {}).get("id")
        if did:
            if did in docs and did not in shown_docs:
                shown_docs.add(did)
                items.append(dict(docs[did], detail=r.get("title") or ""))
            continue
        if wiki and is_vault_record(r):
            continue
        links = []
        for link in r.get("links") or []:
            m = _LINK_ID.match(link.get("href") or "")
            gone = bool(m) and m.group(2) not in live.get(m.group(1), set())
            links.append(dict(link, deleted=True) if gone else dict(link))
        kind = "delivery" if r.get("delivery") else ("file" if isinstance(r.get("undo_file"), dict) else "call")
        item = {"kind": kind, "label": r.get("title") or r.get("tool") or "Change", "tool": r.get("tool") or "",
                "detail": r.get("headline") or "", "deleted": False}
        if kind == "file":
            item["undo_key"] = f"file:{pos[id(r)]}"
        if r.get("delivery"):
            item["delivery"] = r["delivery"]
        if r.get("uncertain"):
            item["uncertain"] = True
            item["detail"] = item["detail"] or "This call failed in a way that may still have gone through; check it."
        if r.get("via"):
            item["via"] = r["via"]
        if links:
            item["links"] = links
            item["href"] = links[0]["href"]
            item["deleted"] = bool(links[0].get("deleted"))
        if r.get("settings"):
            item["settings"] = r["settings"]
        items.append(item)
    for p in wiki:
        path = p.get("path") or ""
        change = "deleted" if p.get("after") is None else ("created" if p.get("before") is None else "edited")
        item = {"kind": "wiki", "label": path or "Wiki page", "change": change, "deleted": bool(p.get("deleted")),
                "detail": ", ".join(dict.fromkeys(p.get("ops") or []))}
        if path and not p.get("deleted"):
            item["href"] = _page_href(path, p.get("id") or "")
        if p.get("before") is not None or p.get("after") is not None:
            item["diff"] = _diff(p.get("before") or "", p.get("after") or "")
        items.append(item)
    rec = details.get("record")
    nb = details.get("notebook")
    out = {"items": items, "more": int(details.get("changes_more") or 0),
           "record": bool((isinstance(rec, dict) and rec.get("items"))
                          or (isinstance(nb, dict) and ((nb.get("report") or {}).get("pages"))))}
    if recs:
        from src.automations import run_undo
        done = details.get(run_undo.UNDO_KEY)
        out["undo"] = {"can": run_undo.can_undo(owner, automation, run), "done": done if isinstance(done, dict) else None}
    return out
