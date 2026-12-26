"""per-chat tool grants and approvals, stored in ``sessions.tool_grants``.

Grant = offer only; each call keeps own review. Never raises (DB error = no grants).
"""
from __future__ import annotations

import json
import logging
import threading
import uuid
from typing import Any, Dict, Iterable, List, Optional
from core.jsonutil import loads_or
from src.settings.read import setting, setting_bool

logger = logging.getLogger(__name__)

SETTING_KEY = "chat_tool_grants"
_WRITE_LOCK = threading.RLock()
_UNDO_MAX = 20
OUTSIDE_APPROVAL_PREFIX = "outside:"


def enabled() -> bool:
    return setting_bool(SETTING_KEY)


def groups_on_use() -> bool:
    """``chat_grant_groups`` = "on_use": expansion grants only after one tool is called."""
    return setting("chat_grant_groups") == "on_use"


def _meta(msg: Any) -> Dict[str, Any]:
    meta = msg.get("metadata") if isinstance(msg, dict) else getattr(msg, "metadata", None)
    return meta if isinstance(meta, dict) else {}


def _role(msg: Any) -> str:
    return str((msg.get("role") if isinstance(msg, dict) else getattr(msg, "role", "")) or "")


def turn_anchor(history: Iterable[Any]) -> str:
    """Running turn's anchor: last user message's stamp."""
    for msg in reversed(list(history or ())):
        if _role(msg) == "user":
            return str(_meta(msg).get("timestamp") or "")
    return ""


def _items(raw: Any) -> list:
    if not raw:
        return []
    try:
        data = json.loads(raw) if isinstance(raw, str) else raw
    except (TypeError, ValueError):
        return []
    return [item for item in data if isinstance(item, dict)] if isinstance(data, list) else []


def _parse(raw: Any) -> List[Dict[str, Any]]:
    out: List[Dict[str, Any]] = []
    seen = set()
    for item in _items(raw):
        if item.get("undo") or item.get("approved"):
            continue
        name = str(item.get("name") or "").strip()
        if not name or name in seen:
            continue
        seen.add(name)
        entry = {"name": name, "anchor": str(item.get("anchor") or "")}
        if item.get("folded") is True:
            entry["folded"] = True
        out.append(entry)
    return out


def _parse_removed(raw: Any) -> List[Dict[str, Any]]:
    """Undoable removed grants ``{"undo", "at", "name", "anchor"}``, oldest first."""
    out = []
    for item in _items(raw):
        token, name = str(item.get("undo") or ""), str(item.get("name") or "").strip()
        if token and name:
            at = item.get("at")
            out.append({"undo": token, "at": at if isinstance(at, int) and at >= 0 else 0, "name": name,
                        "anchor": str(item.get("anchor") or "")})
    return out


def _read(session_id: str) -> Any:
    try:
        from core.database import SessionLocal, Session as DBSession
        with SessionLocal() as db:
            row = db.query(DBSession.tool_grants).filter(DBSession.id == session_id).first()
    except Exception:
        logger.warning("chat tool grants not read for %s", session_id, exc_info=True)
        return None
    return row[0] if row is not None else None


def _load(session_id: str) -> List[Dict[str, Any]]:
    return _parse(_read(session_id))


def _parse_held(raw: Any) -> List[Dict[str, Any]]:
    """Held expansions ``{"held": [names], "anchor"}``, oldest first."""
    out = []
    for item in _items(raw):
        names = item.get("held")
        if isinstance(names, list):
            names = [str(n) for n in names if isinstance(n, str) and n.strip()]
            if names and item.get("anchor"):
                out.append({"held": names, "anchor": str(item["anchor"])})
    return out


def _parse_approved(raw: Any) -> List[Dict[str, Any]]:
    """Approved tools ``{"approved", "effects", "anchor"}``, oldest first."""
    out = []
    for item in _items(raw):
        tool = str(item.get("approved") or "").strip() if isinstance(item.get("approved"), str) else ""
        effects = item.get("effects")
        if tool and isinstance(effects, list) and item.get("anchor"):
            out.append({"approved": tool, "effects": sorted({str(e) for e in effects if isinstance(e, str)}),
                        "anchor": str(item["anchor"])})
    return out


def _save(session_id: str, entries: List[Dict[str, Any]],
          removed: Optional[List[Dict[str, Any]]] = None,
          held: Optional[List[Dict[str, Any]]] = None,
          approved: Optional[List[Dict[str, Any]]] = None) -> bool:
    """Store grants; ``removed`` / ``held`` / ``approved`` None keeps stored ones."""
    try:
        from core.database import SessionLocal, Session as DBSession
        with SessionLocal() as db:
            row = db.query(DBSession).filter(DBSession.id == session_id).first()
            if row is None:
                return False
            if removed is None:
                removed = _parse_removed(row.tool_grants)
            if held is None:
                held = _parse_held(row.tool_grants)
            if approved is None:
                approved = _parse_approved(row.tool_grants)
            from src.constants import CHAT_TOOL_GRANTS_MAX
            stored = (list(entries) + list(removed[-_UNDO_MAX:]) + list(held[-_UNDO_MAX:])
                      + list(approved[-CHAT_TOOL_GRANTS_MAX:]))
            row.tool_grants = json.dumps(stored) if stored else None
            db.commit()
            return True
    except Exception:
        logger.warning("chat tool grants not saved for %s", session_id, exc_info=True)
        return False


def _stamps(session_id: str, history: Iterable[Any], anchors: set) -> set:
    """Anchors in chat: messages, else live compaction summary's archived turns."""
    history = list(history or ())
    stamps = {str(_meta(m).get("timestamp") or "") for m in history} - {""}
    missing = anchors - stamps
    summaries = {str(_meta(m).get("summary_id")) for m in history if _meta(m).get("summary_id")}
    if not missing or not summaries:
        return stamps
    try:
        from core.database import SessionLocal, ChatMessageArchive as DbArchive
        with SessionLocal() as db:
            rows = (db.query(DbArchive.meta_data)
                    .filter(DbArchive.session_id == session_id, DbArchive.summary_id.in_(summaries)).all())
    except Exception:
        logger.debug("chat tool grants: archive not read", exc_info=True)
        return stamps
    for (raw,) in rows:
        try:
            stamp = str((loads_or(raw, {}) or {}).get("timestamp") or "")
        except (TypeError, ValueError, AttributeError):
            continue
        if stamp in missing:
            stamps.add(stamp)
    return stamps


def _valid(session_id: str, entries: List[Dict[str, Any]], history: Iterable[Any]) -> List[Dict[str, Any]]:
    history = list(history or ())
    if not entries or not history:
        return []
    stamps = _stamps(session_id, history, {e["anchor"] for e in entries if e["anchor"]})
    return [e for e in entries if e["anchor"] and e["anchor"] in stamps]


def _history_of(session_id: str) -> Optional[List[Any]]:
    """Chat's current history (None when no session manager has it)."""
    try:
        from core.models import get_session_manager_instance
        manager = get_session_manager_instance()
        if manager is None:
            return None
        return list(manager.get_session(session_id).history or [])
    except Exception:
        return None


def effective(session_id: Any, history: Iterable[Any]) -> List[Dict[str, Any]]:
    """Chat's grants still in force, grant order."""
    sid = str(session_id or "").strip()
    if not sid:
        return []
    return _valid(sid, _load(sid), history)


def record(session_id: Any, names: Iterable[str], *, anchor: str = "",
           history: Iterable[Any] = ()) -> List[str]:
    """Append newly granted tools; returns names added. No anchor = nothing kept."""
    sid = str(session_id or "").strip()
    names = list(dict.fromkeys(str(n) for n in names or () if str(n or "").strip()))
    anchor = str(anchor or "")
    if not sid or not names or not anchor:
        return []
    from src.constants import CHAT_TOOL_GRANTS_MAX
    history = list(history or ()) or _history_of(sid)
    with _WRITE_LOCK:
        entries = _load(sid)
        if history:
            entries = _valid(sid, entries, history)
        entries = [e for e in entries if e["name"] not in names]
        for name in names:
            entries.append({"name": name, "anchor": anchor})
        if not _save(sid, entries[-CHAT_TOOL_GRANTS_MAX:]):
            return []
    return names


def fold(session_id: Any) -> List[str]:
    """Compaction: the chat's grants join its fixed tools[]. Returns names folded."""
    sid = str(session_id or "").strip()
    if not sid:
        return []
    with _WRITE_LOCK:
        entries = _load(sid)
        folded = [e["name"] for e in entries if not e.get("folded")]
        if not folded:
            return []
        if not _save(sid, [{**e, "folded": True} for e in entries]):
            return []
    return folded


def hold(session_id: Any, names: Iterable[str], *, anchor: str = "") -> bool:
    """"on_use": hold expansion until approved call (``release``)."""
    sid = str(session_id or "").strip()
    names = list(dict.fromkeys(str(n) for n in names or () if str(n or "").strip()))
    anchor = str(anchor or "")
    if not sid or not names or not anchor:
        return False
    with _WRITE_LOCK:
        raw = _read(sid)
        held = [h for h in _parse_held(raw) if h["held"] != names]
        held.append({"held": names, "anchor": anchor})
        return _save(sid, _parse(raw), None, held)


def release(session_id: Any, tool: str) -> List[str]:
    """Approved ``tool`` call ran: held expansions become grants. Returns names added."""
    sid, tool = str(session_id or "").strip(), str(tool or "")
    if not sid or not tool:
        return []
    added: List[str] = []
    with _WRITE_LOCK:
        raw = _read(sid)
        held = _parse_held(raw)
        hit = [h for h in held if tool in h["held"]]
        if not hit:
            return []
        if not _save(sid, _parse(raw), None, [h for h in held if tool not in h["held"]]):
            return []
        for entry in hit:
            stored = {e["name"] for e in _load(sid)}
            names = [n for n in entry["held"] if n not in stored]
            added += record(sid, names, anchor=entry["anchor"])
    return added


def remove(session_id: Any, name: str) -> Optional[str]:
    """Drop one grant from next turn; returns Undo token or None."""
    sid = str(session_id or "").strip()
    if not sid:
        return None
    with _WRITE_LOCK:
        raw = _read(sid)
        entries, removed = _parse(raw), _parse_removed(raw)
        for index, entry in enumerate(entries):
            if entry["name"] == str(name or ""):
                del entries[index]
                token = uuid.uuid4().hex
                removed.append({"undo": token, "at": index, **entry})
                return token if _save(sid, entries, removed) else None
    return None


def restore(session_id: Any, token: str) -> bool:
    """Undo ``remove``: grant back at its place (once)."""
    sid, token = str(session_id or "").strip(), str(token or "")
    if not sid or not token:
        return False
    with _WRITE_LOCK:
        raw = _read(sid)
        entries, removed = _parse(raw), _parse_removed(raw)
        held = next((r for r in removed if r["undo"] == token), None)
        if held is None:
            return False
        removed = [r for r in removed if r["undo"] != token]
        if not any(e["name"] == held["name"] for e in entries):
            entries.insert(min(held["at"], len(entries)),
                           {"name": held["name"], "anchor": held["anchor"]})
        return _save(sid, entries, removed)


def inherit(source_id: Any, new_id: Any, kept_history: Iterable[Any]) -> int:
    """Branch / fork keeps source's grants and approvals up to its point."""
    src, new = str(source_id or "").strip(), str(new_id or "").strip()
    if not src or not new:
        return 0
    raw = _read(src)
    entries = _valid(src, _parse(raw), kept_history)
    from src.constants import CROSS_FOLDER_APPROVAL_PREFIX
    approved = [a for a in _valid(src, _parse_approved(raw), kept_history)
                if not str(a.get("approved") or "").startswith((OUTSIDE_APPROVAL_PREFIX,
                                                                CROSS_FOLDER_APPROVAL_PREFIX))]
    with _WRITE_LOCK:
        if (entries or approved) and _save(new, entries, [], [], approved):
            return len(entries)
    return 0


_READ_EFFECTS = frozenset({"read_public", "read_workspace", "read_private", "brokered_network_read",
                           "user_interaction"})


def change_effects(effects: Iterable[Any]) -> List[str]:
    """Effects an approval covers: all but plain reads."""
    out = set()
    for effect in effects or ():
        value = str(getattr(effect, "value", effect) or "")
        if value and value not in _READ_EFFECTS:
            out.add(value)
    return sorted(out)


def record_approval(session_id: Any, tool: str, effects: Iterable[Any], *, anchor: str = "",
                    history: Iterable[Any] = ()) -> bool:
    """Record user approval of ``tool``: later calls within effects not held."""
    sid, tool = str(session_id or "").strip(), str(tool or "").strip()
    if not enabled():
        return False
    history = list(history or ()) or (_history_of(sid) or [])
    anchor = str(anchor or "") or turn_anchor(history)
    if not sid or not tool or not anchor:
        return False
    effects = change_effects(effects)
    with _WRITE_LOCK:
        raw = _read(sid)
        approved = _parse_approved(raw)
        if history:
            approved = _valid(sid, approved, history)
        merged = set(effects)
        for item in approved:
            if item["approved"] == tool:
                merged.update(item["effects"])
        approved = [a for a in approved if a["approved"] != tool]
        approved.append({"approved": tool, "effects": sorted(merged), "anchor": anchor})
        return _save(sid, _parse(raw), None, None, approved)


def approvals(session_id: Any, history: Optional[Iterable[Any]] = None) -> Dict[str, frozenset]:
    """Tool -> approved change effects still in force (no history = all kept)."""
    sid = str(session_id or "").strip()
    if not sid or not enabled():
        return {}
    items = _parse_approved(_read(sid))
    hist = list(history) if history is not None else _history_of(sid)
    if hist:
        items = _valid(sid, items, hist)
    out: Dict[str, set] = {}
    for item in items:
        out.setdefault(item["approved"], set()).update(item["effects"])
    return {tool: frozenset(effects) for tool, effects in out.items()}


def label(name: str) -> str:
    """UI name: MCP tool reads "<tool> (<server>)"."""
    parts = str(name or "").split("__", 2)
    if len(parts) == 3 and parts[0] == "mcp":
        return f"{parts[2]} ({parts[1]})"
    from src.tools.categories import display_name
    return display_name(name)


def _denied(owner: Optional[str]) -> set:
    """Request-independent denials; grants they cover not offered."""
    try:
        from src.trust.security import run_denied_tools
        return set(run_denied_tools(owner))
    except Exception:
        logger.debug("chat tool grants: denials not read", exc_info=True)
        return set()


def public(session_id: Any, history: Iterable[Any], owner: Optional[str] = None) -> Dict[str, Any]:
    """Composer strip data. ``active`` False = granted but switched off."""
    entries = effective(session_id, history) if enabled() else []
    denied = _denied(owner) if entries else set()
    tools = [{"name": e["name"], "label": label(e["name"]), "active": e["name"] not in denied}
             for e in entries]
    return {"enabled": enabled(), "tools": tools}
