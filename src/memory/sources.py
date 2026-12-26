"""Where each memory came from (knowledge.md "Memory sources").

Stored per atom: ``session_id`` (page comment ``session:``), ``source_ref`` (``ref:``) and ``origin``
(index row only: ``{kind, id?, title?}``; title = snapshot at capture, refreshed when the chat is deleted for good
(:func:`keep_chat_title`, hook ``session.deleting``), recovered at startup for chats already gone
(:func:`backfill_titles`)). Read side:
one group key per atom (``chat:<sid>``, ``research:<id>``, ``skill:<name>``, ``manual``, ``import``, ...,
``unknown``), resolved in batch to a live title, kind (an automation's chat reads as the automation) and
project. Clean-out: :func:`forget` drops every atom of one source for good (folded lines, history, Trash).
"""
from __future__ import annotations

import logging
from typing import Any, Dict, Iterable, List, Optional

from src.constants import (
    MEMORY_ORIGIN_DELETED_CHAT, MEMORY_ORIGIN_ID_CHARS, MEMORY_ORIGIN_LABELS, MEMORY_ORIGIN_TITLE_CHARS,
    MEMORY_ORIGIN_UNKNOWN,
)

logger = logging.getLogger(__name__)

ORIGIN_KEY = "origin"
_CHAT_KINDS = ("chat", "automation")


def _title(value: Any) -> str:
    return " ".join(str(value or "").split())[:MEMORY_ORIGIN_TITLE_CHARS]


def _db():
    from core import database
    return database.SessionLocal()


def _chat_rows(sids: Iterable[str]) -> Dict[str, Dict[str, Any]]:
    """``{sid: {name, owner, trashed, automation, automation_name, project, project_name}}`` (one query each)."""
    sids = sorted({str(s) for s in sids if s})
    if not sids:
        return {}
    out: Dict[str, Dict[str, Any]] = {}
    try:
        from core.database import Automation, Project, ProjectChat, Session
        db = _db()
        try:
            for i in range(0, len(sids), 500):
                part = sids[i:i + 500]
                for sid, name, owner, trashed in db.query(Session.id, Session.name, Session.owner,
                                                          Session.trashed_at).filter(Session.id.in_(part)):
                    out[sid] = {"name": name or "", "owner": owner or None, "trashed": trashed is not None}
                for sid, aid, aname in db.query(Automation.session_id, Automation.id, Automation.name).filter(
                        Automation.session_id.in_(part)):
                    if sid in out:
                        out[sid].update(automation=aid, automation_name=aname or "")
                for sid, pid, pname in (db.query(ProjectChat.session_id, Project.id, Project.name)
                                        .join(Project, Project.id == ProjectChat.project_id)
                                        .filter(ProjectChat.session_id.in_(part))):
                    if sid in out:
                        out[sid].update(project=pid, project_name=pname or "")
        finally:
            db.close()
    except Exception as exc:
        logger.debug("memory sources: chat lookup failed: %s", exc)
    return out


def origin_for(*, session_id: Optional[str] = None, ref: Optional[str] = None, kind: Optional[str] = None,
               title: Optional[str] = None, origin_id: Optional[str] = None,
               owner: Any = None) -> Optional[Dict[str, Any]]:
    """The ``origin`` stamp for a new atom: its chat (title snapshot, only of ``owner``'s chat; an automation's
    chat = that automation), else ``kind`` (manual / import / answer / lookout / note / ...), else what ``ref``
    names; None = nothing."""
    from src.memory.context import LOOKOUT_REF, SKILL_CHECK_REF
    sid = str(session_id or "").strip()
    ref = str(ref or "").strip()
    if not sid and ref.startswith(LOOKOUT_REF):
        sid = ref[len(LOOKOUT_REF):]
    if sid:
        row = _chat_rows([sid]).get(sid) or {}
        if owner and row and (row.get("owner") or None) != owner:
            row, title = {}, None
        if row.get("automation"):
            return {"kind": "automation", "id": sid, "title": _title(row.get("automation_name") or row.get("name"))}
        return {"kind": "chat", "id": sid, "title": _title(row.get("name") or title)}
    if kind in MEMORY_ORIGIN_LABELS and kind != MEMORY_ORIGIN_UNKNOWN:
        out = {"kind": kind}
        if origin_id:
            out["id"] = str(origin_id)[:200]
        if _title(title):
            out["title"] = _title(title)
        return out
    if ref.startswith("research:"):
        return {"kind": "research", "id": ref[9:]}
    if ref.startswith(SKILL_CHECK_REF):
        name = ref[len(SKILL_CHECK_REF):]
        return {"kind": "skill", "id": name, "title": _title(name)}
    return None


def stamp(entry: Dict[str, Any], *, origin: Optional[Dict[str, Any]] = None, force: bool = False) -> Dict[str, Any]:
    """Set ``entry[origin]`` (kept when already there unless ``force``) from ``origin`` or the entry's own
    ``session_id`` / ``source_ref``."""
    if entry.get(ORIGIN_KEY) and not force:
        return entry
    o = origin if isinstance(origin, dict) else {}
    got = origin_for(session_id=entry.get("session_id"), ref=entry.get("source_ref"), kind=o.get("kind"),
                     title=o.get("title"), origin_id=o.get("id"), owner=entry.get("owner"))
    if got:
        entry[ORIGIN_KEY] = got
    return entry


def key_of(entry: Dict[str, Any]) -> str:
    """Group key: ``chat:<sid>`` when it has a chat, else ``<kind>[:<id>]`` from ``origin`` or ``source_ref``,
    else ``unknown``."""
    sid = str(entry.get("session_id") or "").strip()
    if sid:
        return f"chat:{sid}"
    o = entry.get(ORIGIN_KEY)
    if isinstance(o, dict) and o.get("kind") in MEMORY_ORIGIN_LABELS:
        if o["kind"] in _CHAT_KINDS and o.get("id"):
            return f"chat:{o['id']}"
        return f"{o['kind']}:{o['id']}" if o.get("id") else str(o["kind"])
    got = origin_for(ref=entry.get("source_ref"))
    if got:
        if got["kind"] in _CHAT_KINDS:
            return f"chat:{got['id']}"
        return f"{got['kind']}:{got['id']}" if got.get("id") else got["kind"]
    return MEMORY_ORIGIN_UNKNOWN


def describe(owner: Any, entries: Iterable[Dict[str, Any]]) -> Dict[str, Dict[str, Any]]:
    """``{key: {key, kind, label, title, chat?, automation?, project?, project_name?, gone?, trashed?}}`` for
    the entries' sources (live chat titles; a chat of another owner reads as gone)."""
    entries = list(entries)
    keys: Dict[str, Dict[str, Any]] = {}
    for e in entries:
        k = key_of(e)
        o = e.get(ORIGIN_KEY) if isinstance(e.get(ORIGIN_KEY), dict) else {}
        seed = keys.setdefault(k, {"origin": o, "first": 0})
        if o and not seed["origin"].get("title"):
            seed["origin"] = o
        ts = int(e.get("timestamp") or e.get("folded_at") or 0)
        if ts and (not seed["first"] or ts < seed["first"]):
            seed["first"] = ts
    chats = _chat_rows(k[5:] for k in keys if k.startswith("chat:"))
    vo = owner or None
    out: Dict[str, Dict[str, Any]] = {}
    for k, seed in keys.items():
        o = seed["origin"] or {}
        kind, _, oid = k.partition(":")
        d: Dict[str, Any] = {"key": k, "kind": kind}
        if kind == "chat":
            row = chats.get(oid)
            if row is not None and vo is not None and (row.get("owner") or None) != vo:
                row = None
            d["chat"] = oid
            if row is None:
                d["kind"] = o.get("kind") if o.get("kind") in _CHAT_KINDS else "chat"
                d["title"] = o.get("title") or gone_label(oid, seed["first"])
                d["gone"] = True
            else:
                if row.get("automation"):
                    d.update(kind="automation", automation=row["automation"],
                             title=row.get("automation_name") or row.get("name") or o.get("title") or "")
                else:
                    d["title"] = row.get("name") or o.get("title") or ""
                if row.get("trashed"):
                    d["trashed"] = True
                if row.get("project"):
                    d.update(project=row["project"], project_name=row.get("project_name") or "")
        else:
            d["title"] = o.get("title") or (oid if kind == "skill" else "") or MEMORY_ORIGIN_LABELS.get(kind, "")
            if oid:
                d["id"] = oid
        d["label"] = MEMORY_ORIGIN_LABELS.get(d["kind"], MEMORY_ORIGIN_LABELS[MEMORY_ORIGIN_UNKNOWN])
        if not d.get("title"):
            d["title"] = d["label"]
        out[k] = d
    return out


def gone_label(sid: str, first_ts: int) -> str:
    """Stable name of a deleted chat no title survived for: short id + first capture date."""
    from datetime import datetime, timezone
    from core.timefmt import label_date_short
    when = (label_date_short(datetime.fromtimestamp(first_ts, tz=timezone.utc), year=True) if first_ts
            else "date unknown")
    return MEMORY_ORIGIN_DELETED_CHAT.format(id=str(sid)[:MEMORY_ORIGIN_ID_CHARS], date=when)


def annotate(owner: Any, entries: List[Dict[str, Any]]) -> List[Dict[str, Any]]:
    """Each entry gains ``from`` (its source, :func:`describe`); returns ``entries``."""
    info = describe(owner, entries)
    for e in entries:
        e["from"] = info.get(key_of(e)) or {"key": MEMORY_ORIGIN_UNKNOWN, "kind": MEMORY_ORIGIN_UNKNOWN,
                                            "title": MEMORY_ORIGIN_LABELS[MEMORY_ORIGIN_UNKNOWN]}
    return entries


def annotate_lines(owner: Any, lines: List[Dict[str, Any]]) -> None:
    """Rules / preferences lines gain ``from`` via the atom they were placed from (``memory``); hand-written
    lines read as unknown."""
    if not lines:
        return
    by_id = {f["id"]: f for f in folded(owner)} if any(ln.get("memory") for ln in lines) else {}
    stand = [dict(by_id.get(ln.get("memory")) or {}) for ln in lines]
    annotate(owner, stand)
    for ln, s in zip(lines, stand):
        ln["from"] = s["from"]


def matches(entry: Dict[str, Any], *, source: str = "", project: str = "") -> bool:
    """``source`` = a group key; ``project`` = pj-id: its chat is in that project or its scope is."""
    if source and key_of(entry) != source:
        return False
    if project:
        f = entry.get("from") or {}
        if f.get("project") != project and str(entry.get("scope") or "") != f"project:{project}":
            return False
    return True


def folded(owner: Any) -> List[Dict[str, Any]]:
    """Owner's folded atoms (and placed rules / preferences) as entries with ``session_id`` / ``origin``."""
    from src.organise import fold as organise_fold
    return organise_fold.folded_rows(owner, limit=10_000)


def groups(owner: Any, entries: List[Dict[str, Any]], *, sort: str = "count") -> List[Dict[str, Any]]:
    """Sources of ``entries`` with ``count`` and ``latest`` (newest saved time), most first (``sort=count``)
    or newest first (``recent``); unknown last either way."""
    info = describe(owner, entries)
    agg: Dict[str, Dict[str, Any]] = {}
    for e in entries:
        k = key_of(e)
        g = agg.setdefault(k, {**info[k], "count": 0, "latest": 0})
        g["count"] += 1
        g["latest"] = max(g["latest"], int(e.get("timestamp") or e.get("folded_at") or 0))
    rows = list(agg.values())
    if sort == "recent":
        rows.sort(key=lambda g: (g["key"] == MEMORY_ORIGIN_UNKNOWN, -g["latest"], -g["count"]))
    else:
        rows.sort(key=lambda g: (g["key"] == MEMORY_ORIGIN_UNKNOWN, -g["count"], -g["latest"]))
    return rows


def all_entries(manager, owner: Any) -> List[Dict[str, Any]]:
    """Live unarchived atoms plus folded atoms (``_folded``), annotated."""
    live = [e for e in manager.load(owner=owner) if not e.get("archived")]
    for f in folded(owner):
        f["_folded"] = True
        live.append(f)
    return annotate(owner, live)


def forget(manager, owner: Any, key: str, vector=None) -> Dict[str, Any]:
    from src.memory import dedupe as memory_dedupe, trash as memory_trash
    from src.memory.store import MEMORY_STORE_LOCK
    from src.organise import fold as organise_fold
    from src.vault import history as vault_history
    key = str(key or "").strip()
    if not key:
        raise ValueError("source is required")
    with MEMORY_STORE_LOCK:
        entries = manager.load_all_for_update()
        live = {e["id"] for e in entries if e.get("id") and (not owner or e.get("owner") == owner)
                and key_of(e) == key}
        if live:
            with vault_history.actor("user", reason="forget memories from one source"):
                manager.save([e for e in entries if e.get("id") not in live])
    for mid in live:
        memory_dedupe._vector_put(vector, mid, None)
    ids = set(live) | {f["id"] for f in folded(owner) if key_of(f) == key}
    ids |= {(r.get("entry") or {}).get("id") for r in memory_trash.list_trashed(owner)
            if key_of(r.get("entry") or {}) == key}
    ids.discard(None)
    left: List[Dict[str, Any]] = []
    gone = 0
    for mid in sorted(ids):
        try:
            got = organise_fold.forget(owner, mid)
        except Exception:
            logger.warning("memory sources: %s not forgotten", mid, exc_info=True)
            continue
        gone += 1
        left.extend(got.get("leftovers") or [])
    return {"forgotten": gone, "leftovers": left}


def _placeholder(title: Any) -> bool:
    """A name the app replaces with an auto-title (not worth keeping)."""
    from src.workspace.files import _placeholder_name
    return _placeholder_name(str(title or ""))


def _write_origins(sid_titles: Dict[str, Dict[str, Any]], *, only_missing: bool) -> int:
    """Set ``origin`` on every index row (live, folded, placed) and Trash copy of the chats in ``sid_titles``
    (``{sid: origin}``); ``only_missing`` keeps a real title already there. -> rows changed."""
    import json
    from core.database import MemoryIndex
    from src.memory import trash as memory_trash
    from src.vault import memories as vault_memories, store as vs

    def keep(old: Any) -> bool:
        return only_missing and isinstance(old, dict) and old.get("title") and not _placeholder(old.get("title"))

    changed = 0
    sids = list(sid_titles)
    with vs._LOCK:
        sess = vault_memories._session()
        try:
            for i in range(0, len(sids), 500):
                for row in sess.query(MemoryIndex).filter(MemoryIndex.root == vault_memories._root_key(),
                                                          MemoryIndex.session_id.in_(sids[i:i + 500])):
                    try:
                        extra = json.loads(row.extra or "{}")
                    except ValueError:
                        extra = {}
                    extra = extra if isinstance(extra, dict) else {}
                    if keep(extra.get(ORIGIN_KEY)):
                        continue
                    want = sid_titles[row.session_id]
                    if extra.get(ORIGIN_KEY) == want:
                        continue
                    extra[ORIGIN_KEY] = want
                    row.extra = json.dumps(extra, ensure_ascii=False, default=str, sort_keys=True)
                    changed += 1
            sess.commit()
        finally:
            sess.close()
    with memory_trash._LOCK:
        rows = memory_trash._read()
        dirty = False
        for r in rows:
            e = r.get("entry") or {}
            sid = str(e.get("session_id") or "")
            if sid in sid_titles and not keep(e.get(ORIGIN_KEY)) and e.get(ORIGIN_KEY) != sid_titles[sid]:
                e[ORIGIN_KEY] = sid_titles[sid]
                dirty = True
                changed += 1
        if dirty:
            memory_trash._write(rows)
    return changed


def keep_chat_title(sid: str) -> int:
    """Hook ``session.deleting`` (row still there): the chat's current title (an automation's chat: the
    automation's name) becomes the snapshot of every memory from it, so it outlives the chat. -> rows changed."""
    sid = str(sid or "").strip()
    row = _chat_rows([sid]).get(sid) if sid else None
    if not row:
        return 0
    if row.get("automation"):
        origin = {"kind": "automation", "id": sid, "title": _title(row.get("automation_name") or row.get("name"))}
    else:
        origin = {"kind": "chat", "id": sid, "title": _title(row.get("name"))}
    if not origin["title"] or _placeholder(origin["title"]):
        return 0
    return _write_origins({sid: origin}, only_missing=False)


def _titles_from_runs(sids: set) -> Dict[str, str]:
    """Chat names Activity runs still hold: Organise rename steps (``chat_name``: the new name) and the item
    label of chat steps (archive, move, tag), newest run last wins."""
    from core.database import AutomationRun, SessionLocal
    from core.jsonutil import loads_or
    out: Dict[str, str] = {}
    try:
        with SessionLocal() as db:
            rows = db.query(AutomationRun.details).filter(AutomationRun.details.like('%"op": "chat_%')) \
                .order_by(AutomationRun.started_at.asc()).yield_per(200)
            for (details,) in rows:
                d = loads_or(details, {}) if isinstance(details, str) else (details or {})
                rec = d.get("record") if isinstance(d, dict) else None
                if not isinstance(rec, dict):
                    continue
                undo = rec.get("undo") or []
                for step in undo:
                    if isinstance(step, dict) and step.get("op") == "chat_name" and str(step.get("id") or "") in sids:
                        name = _title(step.get("now") or step.get("name"))
                        if name and not _placeholder(name):
                            out[str(step["id"])] = name
                for it in rec.get("items") or []:
                    if not isinstance(it, dict) or not isinstance(it.get("step"), int):
                        continue
                    k = it["step"]
                    step = undo[k] if 0 <= k < len(undo) else None
                    if isinstance(step, dict) and str(step.get("op") or "") in ("chat_archived", "chat_folder", "chat_tags") \
                            and str(step.get("id") or "") in sids:
                        name = _title(it.get("label"))
                        if name and name != "(untitled)" and not _placeholder(name):
                            out.setdefault(str(step["id"]), name)
    except Exception as exc:
        logger.debug("memory sources: run titles not read: %s", exc)
    return out


def _titles_from_folders(sids: set) -> Dict[str, str]:
    """Chat names kept in workspace folder names ``<title> (<id8>)`` (Chats/, Chats/Archived/; marker file
    holds the full id)."""
    out: Dict[str, str] = {}
    try:
        from src.workspace import files as ws
        root = ws.default_root()
        if root is None:
            return out
        for rel, sid in ws._chat_folders(root):
            if sid not in sids:
                continue
            name = rel.rsplit("/", 1)[-1]
            tail = f" ({sid[:MEMORY_ORIGIN_ID_CHARS]})"
            name = name[:-len(tail)] if name.endswith(tail) else ""
            if name and not _placeholder(name):
                out[sid] = _title(name)
    except Exception as exc:
        logger.debug("memory sources: folder titles not read: %s", exc)
    return out


def backfill_titles() -> int:
    """:func:`_backfill_titles`, never raises (startup task)."""
    try:
        return _backfill_titles()
    except Exception:
        logger.warning("memory sources: chat title backfill failed", exc_info=True)
        return 0


def _backfill_titles() -> int:
    """Startup, idempotent: memories whose chat is already gone and kept no real title get one from what is
    left (another memory of that chat, Activity runs, workspace folder names). Nothing found = the read side's
    stable "Deleted chat <id8> (<first capture date>)". -> rows changed."""
    import json
    from core.database import MemoryIndex, Session
    from src.memory import trash as memory_trash
    from src.vault import memories as vault_memories
    sess = vault_memories._session()
    try:
        rows = sess.query(MemoryIndex.session_id, MemoryIndex.extra).filter(
            MemoryIndex.root == vault_memories._root_key(), MemoryIndex.session_id.isnot(None)).all()
        known: Dict[str, Optional[Dict[str, Any]]] = {}
        for sid, extra in rows:
            try:
                o = (json.loads(extra or "{}") or {}).get(ORIGIN_KEY)
            except (ValueError, AttributeError):
                o = None
            good = isinstance(o, dict) and o.get("title") and not _placeholder(o.get("title"))
            if good or sid not in known:
                known[sid] = o if good else known.get(sid)
        for r in memory_trash._read():
            e = r.get("entry") or {}
            sid, o = str(e.get("session_id") or ""), e.get(ORIGIN_KEY)
            if sid and isinstance(o, dict) and o.get("title") and not _placeholder(o.get("title")):
                known[sid] = known.get(sid) or o
            elif sid:
                known.setdefault(sid, None)
        alive = set()
        ids = list(known)
        for i in range(0, len(ids), 500):
            alive |= {sid for (sid,) in sess.query(Session.id).filter(Session.id.in_(ids[i:i + 500]))}
    finally:
        sess.close()
    gone = {sid for sid in known if sid not in alive}
    if not gone:
        return 0
    found: Dict[str, Dict[str, Any]] = {}
    for sid in gone:
        o = known[sid]
        if o:
            found[sid] = {"kind": o.get("kind") if o.get("kind") in _CHAT_KINDS else "chat", "id": sid,
                          "title": _title(o["title"])}
    rest = gone - set(found)
    for getter in (_titles_from_runs, _titles_from_folders):
        if not rest:
            break
        for sid, title in getter(rest).items():
            found[sid] = {"kind": "chat", "id": sid, "title": title}
        rest = gone - set(found)
    return _write_origins(found, only_missing=True) if found else 0
