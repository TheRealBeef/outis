"""Derived Timeline entries, computed on read from structured data only (never stored, read-only,
``origin="derived"``, ``link`` = their home). ``basis`` names the source so a view can filter (History
rows)."""
from __future__ import annotations

import hashlib
import json
import logging
from datetime import date, datetime, timezone
from typing import Any, Dict, List, Optional

from src.timeline import dates

logger = logging.getLogger(__name__)

_HUMAN = ("user", "contacts", "you", "")


def _today() -> date:
    try:
        from core import timefmt
        return timefmt.user_today()
    except Exception:
        return datetime.now(timezone.utc).date()


def _user_day(value: Any) -> str:
    """ISO day of a UTC moment (epoch seconds or ISO with a time) in the user's zone; a bare date stays."""
    if isinstance(value, (int, float)):
        moment = datetime.fromtimestamp(value, timezone.utc)
    else:
        text = str(value or "").strip()
        try:
            moment = datetime.fromisoformat(text.replace("Z", "+00:00")) if len(text) > 10 else None
        except ValueError:
            moment = None
        if moment is None:
            return text[:10]
    try:
        from core import timefmt
        return timefmt.to_user(moment).date().isoformat()
    except Exception:
        return moment.date().isoformat()


def entry(kind: str, when: Any, text: str, *, basis: str, link: Optional[Dict[str, Any]] = None,
          end: Any = None, approx: bool = False, rel: str = "at", status: Optional[str] = None,
          confirmed: bool = True, source: str = "", trusted: bool = True) -> Optional[Dict[str, Any]]:
    """Derived entry, or None when ``when`` isn't a date."""
    from src.constants import TIMELINE_STATUS_KINDS
    norm = dates.normalise(when)
    if not norm or not str(text or "").strip():
        return None
    end = dates.normalise(end) if end else None
    if kind in TIMELINE_STATUS_KINDS and not status:
        status = "open"
    key = f"{basis}|{kind}|{norm}|{end}|{text}|{json.dumps(link, sort_keys=True, default=str)}"
    return {"id": "d-" + hashlib.sha1(key.encode("utf-8")).hexdigest()[:12], "kind": kind, "when": norm,
            "end": end, "approx": bool(approx), "rel": rel, "status": status if kind in TIMELINE_STATUS_KINDS else None,
            "text": " ".join(str(text).split()), "source": source, "confirmed": bool(confirmed),
            "trusted": bool(trusted), "origin": "derived", "editable": False, "basis": basis, "link": link}


def _due(kind_word: str, value: Any, basis: str, link: Dict[str, Any]) -> Optional[Dict[str, Any]]:
    """Date field: a deadline while ahead, an event once past."""
    norm = dates.normalise(str(value or "").strip()[:10]) or dates.normalise(value)
    if not norm:
        return None
    last = dates.parse(norm)[1]
    ahead = last >= _today().isoformat()
    return entry("deadline" if ahead else "event", norm, kind_word, basis=basis, link=link)


def _next_birthday(month: int, day: int) -> Optional[str]:
    today = _today()
    for year in (today.year, today.year + 1, today.year + 2):
        try:
            d = date(year, month, day)
        except ValueError:
            continue
        if d >= today:
            return d.isoformat()
    return None


def _birthday(value: Any, link: Dict[str, Any]) -> List[Dict[str, Any]]:
    text = str(value or "").strip()
    out: List[Dict[str, Any]] = []
    full = dates.normalise(text[:10]) if len(text) >= 10 else None
    if full and len(full) == 10:
        month, day = int(full[5:7]), int(full[8:10])
        out.append(entry("event", full, "Born", basis="field", link=link))
    else:
        md = text[2:] if text.startswith("--") else text
        try:
            month, day = int(md[:2]), int(md[3:5])
            if len(md) != 5 or md[2] != "-":
                return out
        except ValueError:
            return out
    nxt = _next_birthday(month, day)
    if nxt:
        out.append(entry("event", nxt, "Birthday", basis="field", link=link))
    return [e for e in out if e]


# ── entity ────────────────────────────────────────────────────────────────

def _entity_names(ent: Dict[str, Any]) -> set:
    path = str(ent.get("page_path") or ent.get("path") or "")
    stem = path.rsplit("/", 1)[-1]
    stem = stem[:-3] if stem.lower().endswith(".md") else stem
    names = {str(ent.get("name") or ""), stem, *[str(a) for a in ent.get("aliases") or []]}
    return {n.strip().casefold() for n in names if n and n.strip()}


def for_entity(owner, ent: Dict[str, Any]) -> List[Dict[str, Any]]:
    """Relation dates, date fields, dated facts, History changes of real-world fields."""
    from core.database import EntityIndex, EntityProvenance, EntityRelIndex
    from src.constants import ENTITY_RELATION_LABELS, ENTITY_TIMELINE_HISTORY_FIELDS
    from src.entities import store as es
    eid = ent["id"]
    out: List[Optional[Dict[str, Any]]] = []
    with es._session() as db:
        rels = db.query(EntityRelIndex).filter((EntityRelIndex.from_id == eid) | (EntityRelIndex.to_id == eid)).filter(
            (EntityRelIndex.since.isnot(None)) | (EntityRelIndex.until.isnot(None))).all()
        ids = {r.from_id for r in rels} | {r.to_id for r in rels if r.to_id}
        names = {i: n for i, n in es._visible_read(db.query(EntityIndex.id, EntityIndex.name), EntityIndex,
                                                    es.norm_owner(owner)).filter(EntityIndex.id.in_(ids)).all()} \
            if ids else {}
        for r in rels:
            if r.from_id != eid and r.from_id not in names:
                continue
            words = ENTITY_RELATION_LABELS.get(r.type, (r.type.replace("_", " "),))[0]
            a = names.get(r.from_id) or (ent.get("name") if r.from_id == eid else "?")
            b = names.get(r.to_id or "") or (ent.get("name") if r.to_id == eid else (r.to_stem or "?"))
            since, until = r.since or None, r.until or None
            when, end, rel = (since, until, "at") if since and until else ((since, None, "from") if since
                                                                          else (until, None, "until"))
            other = r.to_id if r.from_id == eid else r.from_id
            out.append(entry("change", when, f"{a} {words} {b}", basis="relation", end=end, rel=rel,
                             link={"type": "entity", "id": other} if other else None,
                             confirmed=(r.source or "") in _HUMAN, source=r.source or ""))
        prov = db.query(EntityProvenance).filter(
            EntityProvenance.entity_id == eid,
            EntityProvenance.key.in_([f"field:{f}" for f in ENTITY_TIMELINE_HISTORY_FIELDS] + ["field:name"]),
            EntityProvenance.action.in_(("set", "cleared"))).order_by(EntityProvenance.id).all()
    link = {"type": "entity", "id": eid}
    fields = ent.get("fields") or {}
    if ent.get("birthday"):
        out.extend(_birthday(ent["birthday"], link))
    for key, word in (("renewal", "Renewal"), ("expires", "Expires")):
        if fields.get(key):
            out.append(_due(word, fields[key], "field", link))
    for fact in ent.get("facts") or []:
        if not isinstance(fact, dict) or not fact.get("at"):
            continue
        src = str(fact.get("source") or "")
        out.append(entry("change", _user_day(fact["at"]), str(fact.get("text") or ""), basis="fact", approx=True,
                         link=link, confirmed=src in _HUMAN, source=src))
    out.extend(_history_rows(prov))
    out.extend(memories_about(owner, ent))
    out.extend(_meter_services(eid, link))
    return [e for e in out if e]


def _meter_services(eid: str, link: Dict[str, Any]) -> List[Optional[Dict[str, Any]]]:
    from src.entities import meters
    out = []
    for s in meters.services(eid):
        unit = f" {s['unit']}" if s["unit"] else ""
        when = _user_day(float(s["at"]))
        out.append(entry("event", when, f"{s['meter']} serviced at {meters.fmt(s['value'])}{unit}", basis="meter",
                         link=link))
    return out


def _history_rows(rows: List[Any]) -> List[Optional[Dict[str, Any]]]:
    """History changes of real-world fields, dated when Outis recorded them (approximate, unconfirmed). Values set
    when the entity was made are its start, not changes."""
    from src.entities import provenance
    born = next((r.at for r in rows if r.key == "field:name"), None)
    out: List[Optional[Dict[str, Any]]] = []
    for r in rows:
        if r.key == "field:name" or r.at == born:
            continue
        f = r.key.split(":", 1)[1]
        label = provenance.FIELD_LABELS.get(f, f)
        text = f"{label}: {r.value}" if r.action == "set" else f"{label} cleared"
        day = _user_day(r.at)
        out.append(entry("change", day, text, basis="history", approx=True, confirmed=False, source=r.source or "",
                         link={"type": "history", "id": r.id, "entity": r.entity_id}))
    return out


def memories_about(owner, ent: Dict[str, Any]) -> List[Dict[str, Any]]:
    """Dated memories whose ``subject:`` is this entity (editable on the memory)."""
    from core.database import MemoryIndex, TimelineIndex
    from src.timeline import index as tl_index
    names = _entity_names(ent)
    if not names:
        return []
    out = []
    try:
        from src.vault import store as vs
        sess = vs._default_session()
        try:
            tl_index._ensure(sess)
            rows = tl_index.live_rows(sess, sess.query(TimelineIndex).filter(
                TimelineIndex.subject_type == "memory")).all()
            if not rows:
                return []
            mems = {m.id: m for m in sess.query(MemoryIndex).filter(
                MemoryIndex.id.in_([r.subject_id for r in rows]), MemoryIndex.removed.is_(False)).all()}
            for r in rows:
                m = mems.get(r.subject_id)
                if m is None or not _same_owner(m.owner, owner):
                    continue
                try:
                    subject = str((json.loads(m.extra or "{}") or {}).get("subject") or "")
                except ValueError:
                    subject = ""
                if subject.strip().casefold() in names:
                    out.append(memory_entry(r, m))
        finally:
            sess.close()
    except Exception:
        logger.debug("memories about %s not read", ent.get("id"), exc_info=True)
    return out


def _same_owner(row_owner: Any, owner: Any) -> bool:
    return str(row_owner or "") == str(owner or "")


def memory_entry(row, mem) -> Dict[str, Any]:
    """Public entry of a memory's from / until row (trust from the memory's source)."""
    from src.memory.context import USER_ONLY_SOURCES, memory_is_untrusted
    source = getattr(mem, "source", None) or ""
    out = row_entry(row)
    out.update(origin="memory", basis="memory", confirmed=source in USER_ONLY_SOURCES,
               trusted=not memory_is_untrusted({"source": source}), link={"type": "memory", "id": row.subject_id})
    return out


def row_entry(row) -> Dict[str, Any]:
    """Public entry of a stored ``timeline_index`` row."""
    return {"id": row.tl, "kind": row.kind, "when": row.when, "end": row.end, "approx": bool(row.approx),
            "rel": row.rel or "at", "status": row.status, "text": row.text, "source": row.source or "",
            "confirmed": bool(row.confirmed), "trusted": bool(row.trusted), "origin": "stored", "editable": True,
            "basis": "page", "link": None}


# ── project / page ────────────────────────────────────────────────────────

def for_project(owner, pid: str) -> List[Dict[str, Any]]:
    """Project made / archived; its chats' goals started / ended; its Log's marked entries (progress, decision, tried, ...)."""
    from core.database import ChatGoal, Project, ProjectChat, SessionLocal
    from src.projects import log_book, store as projects
    out: List[Optional[Dict[str, Any]]] = []
    link = {"type": "project", "id": pid}
    with SessionLocal() as db:
        row = db.get(Project, pid)
        if row is None:
            return []
        out.append(entry("event", dates.from_date(row.created_at), "Project created", basis="project", link=link))
        if row.archived_at:
            out.append(entry("event", dates.from_date(row.archived_at), "Project archived", basis="project",
                             link=link))
        for g in (db.query(ChatGoal).join(ProjectChat, ProjectChat.session_id == ChatGoal.session_id)
                  .filter(ProjectChat.project_id == pid).order_by(ChatGoal.started_at).all()):
            text = " ".join(str(g.text or "").split())[:120]
            to = {"type": "chat", "id": g.session_id}
            out.append(entry("event", dates.from_date(g.started_at), f"Goal started: {text}", basis="goal", link=to))
            if g.ended_at:
                out.append(entry("event", dates.from_date(g.ended_at), "Goal met" if g.status == "met" else "Goal ended",
                                 basis="goal", link=to))
    for e in log_book.entries_of(owner, [projects.get(owner, pid, detail=False)])[pid]:
        if e["look"] not in ("note", "idea"):
            out.append(entry("event", e["day"], f"{e['kind']}: {e['text']}", basis="log", link=link))
    return [e for e in out if e]


def for_page(page: Dict[str, Any]) -> List[Dict[str, Any]]:
    """Frontmatter date keys; open items with a due date (as deadlines)."""
    from src.constants import TIMELINE_FRONTMATTER_KEYS
    out: List[Optional[Dict[str, Any]]] = []
    fm = page.get("frontmatter") or {}
    link = {"type": "page", "id": page.get("id"), "path": page.get("path")}
    for key in TIMELINE_FRONTMATTER_KEYS:
        value = fm.get(key)
        if value in (None, "") or isinstance(value, (list, dict)):
            continue
        word = key.capitalize()
        if key in ("deadline", "due"):
            out.append(_due(word, value, "frontmatter", link))
        else:
            out.append(entry("event", dates.from_date(value) or value, word, basis="frontmatter", link=link))
    status_map = {"open": "open", "done": "met", "cancelled": "dropped"}
    for it in page.get("open_items") or []:
        if not isinstance(it, dict) or it.get("type") != "task" or not it.get("due"):
            continue
        out.append(entry("deadline", str(it["due"])[:10], str(it.get("text") or ""), basis="open_item",
                         status=status_map.get(str(it.get("status") or "open"), "open"),
                         link={**link, "line": it.get("line"), "block": it.get("block")}))
    return [e for e in out if e]
