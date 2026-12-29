"""Held MCP calls (trust rule R1, src/mcp_host/policy.py).

Two kinds, one store (``MCP_HELD_CALLS_FILE``, {id: entry}):
- ``where == "outis"``: an "ask" call in an unattended run; not made. Needs you (source ``mcp_held``) offers Yes /
  No; Yes runs exactly that call once (``approve``), No drops it.
- ``where == "server"``: the trusted server queued the action for its own approval (A.3). Shown as "waiting for
  approval in <server>" with the server's link when given (Needs you only from unattended runs; Dismiss closes it).
Both also land in Activity (kind ``mcp``). Entries older than ``MCP_HELD_KEEP_DAYS`` drop out.
"""
from __future__ import annotations

import json
import logging
import threading
import time
import uuid
from typing import Any, Dict, List, Optional

from core import private_chats
from core.json_store import read_json, register_owner_store, write_json
from core.lru import FileCache

logger = logging.getLogger(__name__)

_LOCK = threading.Lock()
_CACHE = FileCache()
_PRIVATE: Dict[str, Dict[str, Any]] = {}  # calls of incognito chats: memory only
WAITING, APPROVED, DENIED, DISMISSED, RAN, FAILED = "waiting", "approved", "denied", "dismissed", "ran", "failed"


def _path() -> str:
    from src.constants import MCP_HELD_CALLS_FILE
    return MCP_HELD_CALLS_FILE


def _load() -> Dict[str, Dict[str, Any]]:
    return {**_CACHE.get(_path(), lambda path: read_json(path, dict)), **_PRIVATE}


def _save(data: Dict[str, Any]) -> None:
    private = {k: e for k, e in data.items() if isinstance(e, dict) and private_chats.has(e.get("session_id"))}
    data = {k: e for k, e in data.items() if k not in private}
    _PRIVATE.clear()
    _PRIVATE.update(private)
    try:
        write_json(_path(), data)
    except Exception:
        logger.warning("held MCP calls: cannot write %s", _path(), exc_info=True)


def _prune(data: Dict[str, Any], now: float) -> None:
    from src.constants import MCP_HELD_KEEP_DAYS, MCP_HELD_MAX
    cutoff = now - MCP_HELD_KEEP_DAYS * 86400
    for key in [k for k, e in data.items() if not isinstance(e, dict) or float(e.get("at") or 0) < cutoff]:
        data.pop(key, None)
    if len(data) > MCP_HELD_MAX:
        for key in sorted(data, key=lambda k: float(data[k].get("at") or 0))[:len(data) - MCP_HELD_MAX]:
            data.pop(key, None)


def forget_private(session_id: Any) -> None:
    with _LOCK:
        for key in [k for k, e in _PRIVATE.items() if e.get("session_id") == str(session_id)]:
            _PRIVATE.pop(key, None)


def _run_id() -> str:
    try:
        from src.mcp_host.server_meta import current_run_id
        return current_run_id()
    except Exception:
        return ""


def hold(*, owner: Any, where: str, tool: str, args: Dict[str, Any], content: str = "", server: str = "",
         server_name: str = "", approval_id: str = "", reason: str = "", summary: str = "",
         url: Optional[str] = None, session_id: Any = None, source: str = "",
         needs_you: bool = True) -> Dict[str, Any]:
    """Store one held call; returns the entry (``id`` = Outis approval id for ``where == "outis"``)."""
    now = time.time()
    entry = {"id": uuid.uuid4().hex, "owner": str(owner or ""), "where": where, "tool": str(tool),
             "args": args if isinstance(args, dict) else {}, "content": str(content or ""), "server": server,
             "server_name": server_name or server, "approval_id": approval_id, "reason": reason,
             "summary": summary, "url": url or None, "session_id": str(session_id or "") or None,
             "run_id": _run_id() or None, "source": source, "needs_you": bool(needs_you), "at": now,
             "state": WAITING}
    if where == "outis":
        entry["approval_id"] = entry["id"]
    with _LOCK:
        data = dict(_load())
        _prune(data, now)
        data[entry["id"]] = entry
        _save(data)
    note_activity(entry["owner"], entry["tool"], "held", session_id=entry["session_id"], ref=entry["id"],
                  detail=line(entry))
    return entry


def line(entry: Dict[str, Any]) -> str:
    from src.mcp_host.policy import held_text
    parts = [held_text(entry)]
    for key in ("summary", "reason"):
        if entry.get(key):
            parts.append(str(entry[key]))
    return ": ".join(parts[:1]) + (" (" + "; ".join(parts[1:]) + ")" if len(parts) > 1 else "")


def model_entry(entry: Dict[str, Any]) -> Dict[str, Any]:
    """What the model sees for an Outis-side hold."""
    return {"status": "held", "where": entry.get("where"), "approval_id": entry.get("approval_id"),
            "tool": entry.get("tool"), "summary": entry.get("summary") or "",
            "reason": entry.get("reason") or "", "note": "Not run: it waits for the owner's approval."}


def public(entry: Optional[Dict[str, Any]]) -> Optional[Dict[str, Any]]:
    """Entry as cards / the run API show it (no raw call text)."""
    if not isinstance(entry, dict):
        return None
    from src.mcp_host.policy import held_text
    out = {k: entry.get(k) for k in ("id", "tool", "args", "where", "approval_id", "reason", "summary", "server",
                                     "server_name", "state", "at", "session_id", "run_id")}
    if entry.get("url"):
        out["url"] = entry["url"]
    out["text"] = held_text(entry)
    return out


def get(entry_id: Any) -> Optional[Dict[str, Any]]:
    entry = _load().get(str(entry_id or ""))
    return dict(entry) if isinstance(entry, dict) else None


def entries_for_run(run_id: Any) -> List[Dict[str, Any]]:
    rid = str(run_id or "")
    if not rid:
        return []
    return [public(e) for e in sorted(_load().values(), key=lambda e: float(e.get("at") or 0))
            if isinstance(e, dict) and e.get("run_id") == rid]


def waiting(owner: Any) -> List[Dict[str, Any]]:
    """Owner's entries for Needs you, newest first."""
    key = str(owner or "")
    return sorted((dict(e) for e in _load().values()
                   if isinstance(e, dict) and e.get("owner", "") == key and e.get("state") == WAITING
                   and e.get("needs_you")), key=lambda e: -float(e.get("at") or 0))


def _set_state(entry_id: Any, owner: Any, state: str, *, expect: str = WAITING, **extra: Any) -> Optional[Dict]:
    with _LOCK:
        data = dict(_load())
        entry = data.get(str(entry_id or ""))
        if not isinstance(entry, dict) or entry.get("owner", "") != str(owner or "") or entry.get("state") != expect:
            return None
        entry = {**entry, "state": state, "decided_at": time.time(), **extra}
        data[entry["id"]] = entry
        _save(data)
    return entry


def deny(entry_id: Any, owner: Any) -> bool:
    entry = get(entry_id)
    if not entry or entry.get("where") != "outis":
        return False
    return _set_state(entry_id, owner, DENIED) is not None


def dismiss(owner: Any, entry_id: Any) -> bool:
    """Needs you Dismiss: a server-held entry closes; an Outis hold is denied."""
    entry = get(entry_id)
    if not entry:
        return False
    if entry.get("where") == "outis":
        return deny(entry_id, owner)
    return _set_state(entry_id, owner, DISMISSED) is not None


async def approve(entry_id: Any, owner: Any) -> Dict[str, Any]:
    """Owner's Yes on an Outis hold: run exactly that call once."""
    entry = get(entry_id)
    if not entry or entry.get("where") != "outis" or entry.get("owner", "") != str(owner or ""):
        return {"ok": False, "error": "No such held call."}
    if entry.get("state") != WAITING:
        return {"ok": False, "error": f"Already {entry.get('state')}."}
    from src.mcp_host import policy
    if policy.qualified_policy(entry["tool"]) in (None, policy.OFF):
        return {"ok": False, "error": "This tool is no longer on a trusted server or is switched off."}
    claimed = _set_state(entry_id, owner, APPROVED)
    if claimed is None:
        return {"ok": False, "error": "Already decided."}
    mgr = policy._manager()
    if mgr is None:
        _set_state(entry_id, owner, FAILED, expect=APPROVED, result="MCP manager not available")
        return {"ok": False, "error": "MCP manager not available."}
    from contextlib import nullcontext
    try:
        from src.mcp_host.server_meta import bind_run_id
        ctx = bind_run_id(entry.get("run_id") or "")
    except Exception:
        ctx = nullcontext()
    try:
        with ctx:
            result = await mgr.call_tool(entry["tool"], dict(entry.get("args") or {}))
    except Exception as exc:
        result = {"error": str(exc) or type(exc).__name__, "exit_code": 1}
    failed = not isinstance(result, dict) or bool(result.get("error")) or result.get("exit_code") not in (0, None)
    text = _result_text(result)
    _set_state(entry_id, owner, FAILED if failed else RAN, expect=APPROVED, result=text)
    note_activity(owner, entry["tool"], "failed" if failed else "done", session_id=entry.get("session_id"),
                  ref=entry["id"], detail=("Approved; failed: " if failed else "Approved and ran: ") + text)
    server_held = policy.held_entry(entry["tool"], entry.get("args"), result) if not failed else None
    if server_held:
        hold(owner=owner, where="server", tool=entry["tool"], args=server_held["args"], server=server_held["server"],
             server_name=server_held["server_name"], approval_id=server_held["approval_id"],
             reason=server_held["reason"], summary=server_held["summary"], url=server_held.get("url"),
             session_id=entry.get("session_id"), source=entry.get("source") or "")
    return {"ok": not failed, "result": text, **({"held": server_held} if server_held else {})}


def _result_text(result: Any) -> str:
    from src.constants import MCP_HELD_TEXT_CHARS
    if not isinstance(result, dict):
        return str(result)[:MCP_HELD_TEXT_CHARS]
    text = result.get("error") or result.get("stdout") or result.get("stderr") or ""
    if not isinstance(text, str):
        text = json.dumps(text, ensure_ascii=False, default=str)
    return " ".join(text.split())[:MCP_HELD_TEXT_CHARS]


def note_activity(owner: Any, tool: str, state: str, *, session_id: Any = None, ref: str = "",
                  detail: str = "") -> None:
    try:
        from core import activity_log
        from src.mcp_host.policy import split_qualified
        split = split_qualified(tool) or ("", tool)
        activity_log.record(owner, "mcp", state, ref=ref or tool, session_id=session_id or None,
                            title=f"{split[1]} ({split[0]})" if split[0] else split[1], detail=detail,
                            href=f"#open=chat:{session_id}" if session_id else "")
    except Exception:
        logger.debug("MCP activity not recorded", exc_info=True)


def needs_you_items(owner: str):
    items = []
    for e in waiting(owner):
        outis = e.get("where") == "outis"
        item = {"id": e["id"], "title": (f"Allow {e['tool']}?" if outis else line(e)),
                "detail": (e.get("reason") or e.get("summary") or e.get("server_name") or "") if outis
                else (e.get("server_name") or ""), "at": e.get("at"), "mcp_held": public(e)}
        if e.get("url") and not outis:
            item["link"] = {"kind": "url", "url": e["url"]}
        elif e.get("session_id"):
            item["link"] = {"kind": "chat", "session_id": e["session_id"]}
        items.append(item)
    return len(items), items


def restore(owner: str, entry_id: str) -> bool:
    """Needs you Undo of a Dismiss."""
    return any(_set_state(entry_id, owner, WAITING, expect=was) is not None for was in (DISMISSED, DENIED))


def move_owner(old: Any, new: Any) -> int:
    okey = str(old or "")
    with _LOCK:
        data = dict(_load())
        ids = [k for k, e in data.items() if isinstance(e, dict) and e.get("owner", "") == okey]
        for k in ids:
            if new is None:
                data.pop(k)
            else:
                data[k] = {**data[k], "owner": str(new)}
        if ids:
            _save(data)
        return len(ids)


register_owner_store("mcp_held_calls", move_owner)
