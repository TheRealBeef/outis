"""MCP servers of one chat: which are connected, what the model reads about the others.

Connecting shows a server's tools; it gives no right: executable, authority, approvals and trust are as before.
- ``sessions.mcp_links``: {server id: {"on", "by": "user" | "agent", "told"?}}; NULL = never looked at.
- ``sessions.mcp_catalog``: the MCP part of the TOOL CATALOG as this chat first sent it, with the state of each server
  then. It stays byte for byte (prompt cache) until a /compact; later changes go into a note at the end.
- ``mcp_servers.chat_use``: "needed" (the agent connects it) | "always" | "user" (only the user connects it).
Built-in servers are not part of this.
"""
from __future__ import annotations

import json
import logging
import re
import threading
from collections import Counter
from dataclasses import dataclass, field
from typing import Any, Dict, Iterable, List, Optional

from core.jsonutil import loads_or
from src.constants import (
    MCP_CHAT_USES, MCP_CONNECT_LIST_MAX, MCP_LINE_LIST_MAX, MCP_MODULE_LIST_MAX, MCP_PURPOSE_MAX_CHARS,
    MCP_PURPOSE_WORDS,
)

logger = logging.getLogger(__name__)

NEEDED, ALWAYS, USER_ONLY = MCP_CHAT_USES
CONNECTED, AVAILABLE, OFF, ASK_USER, DOWN = "connected", "available", "off", "user_only", "unreachable"
_LOCK = threading.RLock()

SECTION_HEAD = ("MCP servers (their tools are not listed until connected). Connect one when the task needs it: "
                "request_tools tools=[\"mcp:<server>\"] (or \"mcp:<server>:<module>\") lists its tools; calling one of "
                "its tools you know, mcp__<server>__<tool>, connects it too. It stays connected for this chat.")
NOTE_HEAD = "MCP servers now, where it differs from the TOOL CATALOG:"
NOTE_AGAIN = "MCP servers: as noted before."
MODULES_HINT = "Call one as mcp__{sid}__<tool>; request_tools with a name{modules} shows its schema first."

_VERBS = frozenset(
    "get list search find create update delete add remove set read write send fetch query run make edit change move copy "
    "open close start stop check show view upload download import export count all by for from with and the of to in on "
    "new id ids info details status batch bulk many one item items data tool tools api".split())
_WORD = re.compile(r"[a-z]{3,20}")
_CAMEL = re.compile(r"(?<=[a-z0-9])(?=[A-Z])")


def server_of(name: Any) -> str:
    """Server id of ``mcp__<server>__<tool>``; "" for anything else and for built-in servers."""
    parts = str(name or "").split("__", 2)
    if len(parts) != 3 or parts[0] != "mcp" or not parts[1] or not parts[2]:
        return ""
    from src.mcp_host.manager import _is_builtin_server_id
    return "" if _is_builtin_server_id(parts[1]) else parts[1]


@dataclass
class Server:
    id: str
    name: str
    use: str = NEEDED
    reachable: bool = False
    tools: List[str] = field(default_factory=list)
    count: int = 0
    reads: int = 0  # read-only tools of a trusted server: what works in Ask and Plan
    purpose: str = ""
    on: Optional[bool] = None
    by: str = ""

    @property
    def wanted(self) -> str:
        """What the user, the agent or the setting says, reachable or not."""
        if self.on is False:
            return OFF
        if self.on and (self.by == "user" or self.use != USER_ONLY):
            return CONNECTED
        return {ALWAYS: CONNECTED, USER_ONLY: ASK_USER}.get(self.use, AVAILABLE)

    @property
    def state(self) -> str:
        if self.wanted in (OFF, ASK_USER) or self.reachable:
            return self.wanted
        return DOWN

    @property
    def label(self) -> str:
        return f"{self.name}, " if self.name and self.name != self.id else ""


# ── what is known about a server ──────────────────────────────────────────

def _first_sentence(text: str) -> str:
    line = next((ln.strip(" #*-\t") for ln in str(text or "").splitlines() if ln.strip(" #*-\t")), "")
    line = re.split(r"(?<=[.!?])\s", line, maxsplit=1)[0]
    from core.text_clip import clip
    return clip(line.rstrip("."), MCP_PURPOSE_MAX_CHARS, flat=True)


def _purpose(mgr, sid: str, name: str, tools: Iterable[str]) -> str:
    """A trusted server's own words, else the words its tool names share: never text of an untrusted server."""
    from src.mcp_host.server_meta import clean_instructions, server_trusted
    if server_trusted(sid, name):
        about = getattr(mgr, "server_description", lambda _sid: "")(sid) or mgr.server_instructions(sid)
        text = _first_sentence(clean_instructions(about))
        if text:
            return text
    modules = list(mgr.server_modules(sid)) if hasattr(mgr, "server_modules") else []
    seen: Counter = Counter()
    for tool in modules or tools:
        words = {w for w in _WORD.findall(_CAMEL.sub(" ", str(tool)).lower().replace("_", " ")) if w not in _VERBS}
        seen.update({w[:-1] if w.endswith("s") and not w.endswith("ss") else w for w in words})
    top = [w for w, _n in sorted(seen.items(), key=lambda kv: (-kv[1], kv[0]))[:MCP_PURPOSE_WORDS]]
    return ", ".join(top)


def servers(mgr=None) -> Dict[str, Server]:
    """Every switched-on server of the settings, sorted by name. What a connected one offers is kept on its row, so it
    is still known while the server is away."""
    from core.database import McpServer, SessionLocal
    from src.mcp_host import policy
    if mgr is None:
        from src.tools.utils import get_mcp_manager
        mgr = get_mcp_manager()
    out: Dict[str, Server] = {}
    live = getattr(mgr, "_tools", None) or {}
    try:
        with SessionLocal() as db:
            changed = False
            for row in db.query(McpServer).filter(McpServer.is_enabled.is_(True)).all():
                sid = str(row.id)
                if server_of(f"mcp__{sid}__x") != sid:
                    continue
                off = loads_or(row.disabled_tools, []) or []
                known = loads_or(row.chat_info, {}) or {}
                srv = Server(sid, str(row.name or sid), row.chat_use if row.chat_use in MCP_CHAT_USES else NEEDED)
                if mgr is not None and sid in live and mgr.get_server_status(sid).get("status") == "connected":
                    srv.reachable = True
                    srv.tools = sorted(t["name"] for t in live[sid] if t.get("name") and t["name"] not in off)
                    srv.count = len(srv.tools)
                    srv.reads = sum(policy.reads(sid, t, mgr) for t in srv.tools)
                    srv.purpose = _purpose(mgr, sid, srv.name, srv.tools)
                    info = {"tools": srv.count, "purpose": srv.purpose}
                    if info != known:
                        row.chat_info, changed = json.dumps(info), True
                else:
                    srv.count, srv.purpose = int(known.get("tools") or 0), str(known.get("purpose") or "")
                out[sid] = srv
            if changed:
                db.commit()
    except Exception:
        logger.warning("MCP servers not read", exc_info=True)
    return dict(sorted(out.items(), key=lambda kv: (kv[1].name.casefold(), kv[0])))


# ── the chat's row ────────────────────────────────────────────────────────

def _read(session_id: str) -> Optional[tuple]:
    from core.database import Session, SessionLocal
    try:
        with SessionLocal() as db:
            return db.query(Session.mcp_links, Session.mcp_catalog, Session.tool_grants).filter(
                Session.id == str(session_id or "")).first()
    except Exception:
        logger.warning("MCP servers of chat %s not read", session_id, exc_info=True)
        return None


def _write(session_id: str, **values) -> bool:
    from core.database import Session, SessionLocal
    try:
        with SessionLocal() as db:
            row = db.query(Session).filter(Session.id == str(session_id or "")).first()
            if row is None:
                return False
            for key, value in values.items():
                setattr(row, key, json.dumps(value) if value is not None else None)
            db.commit()
            return True
    except Exception:
        logger.warning("MCP servers of chat %s not saved", session_id, exc_info=True)
        return False


def _links(raw: Any) -> Dict[str, dict]:
    data = loads_or(raw, None)
    return {str(k): v for k, v in data.items() if isinstance(v, dict)} if isinstance(data, dict) else {}


def _used(grants: Any, history: Iterable[Any]) -> Dict[str, dict]:
    """A chat from before this: the servers whose tools it was granted or has called count as connected."""
    names = [g.get("name") for g in loads_or(grants, []) or [] if isinstance(g, dict)]
    for msg in history or ():
        meta = msg.get("metadata") if isinstance(msg, dict) else getattr(msg, "metadata", None)
        for event in (meta or {}).get("tool_events") or () if isinstance(meta, dict) else ():
            if isinstance(event, dict):
                names.append(event.get("tool"))
    return {sid: {"on": True, "by": "agent"} for sid in sorted({server_of(n) for n in names if n} - {""})}


def links(session_id: Any, history: Iterable[Any] = ()) -> Dict[str, dict]:
    row = _read(str(session_id or "")) if session_id else None
    if row is None:
        return {}
    return _links(row[0]) if row[0] is not None else _used(row[2], history)


def _apply(known: Dict[str, Server], chat_links: Dict[str, dict]) -> Dict[str, Server]:
    for sid, link in chat_links.items():
        if sid in known:
            known[sid].on, known[sid].by = bool(link.get("on")), str(link.get("by") or "")
    return known


def set_link(session_id: str, server_id: str, on: bool, *, by: str, history: Iterable[Any] = ()) -> bool:
    """The agent never changes what the user set."""
    with _LOCK:
        row = _read(session_id)
        if row is None:
            return False
        have = _links(row[0]) if row[0] is not None else _used(row[2], history)
        old = have.get(server_id) or {}
        if by != "user" and old.get("by") == "user":
            return bool(old.get("on")) == bool(on)
        if old.get("on") == bool(on) and old.get("by") == by:
            return True
        have[server_id] = {"on": bool(on), "by": by}
        return _write(session_id, mcp_links=have)


def set_links(session_id: str, choices: Any, server_ids: Iterable[str]) -> None:
    """A new chat's choices made before its first message: {server id: on}."""
    known = set(server_ids)
    for sid, on in (choices or {}).items() if isinstance(choices, dict) else ():
        if str(sid) in known and isinstance(on, bool):
            set_link(session_id, str(sid), on, by="user")


def inherit(source_id: Any, new_id: Any) -> None:
    """A branch starts with its source's servers and the same catalog text."""
    from core.database import Session, SessionLocal
    try:
        with SessionLocal() as db:
            src = db.query(Session).filter(Session.id == str(source_id)).first()
            new = db.query(Session).filter(Session.id == str(new_id)).first()
            if src is not None and new is not None:
                new.mcp_links, new.mcp_catalog = src.mcp_links, src.mcp_catalog
                db.commit()
    except Exception:
        logger.warning("MCP servers not copied to the branch %s", new_id, exc_info=True)


def forget_catalog(session_id: Any) -> None:
    """/compact or a recap: what follows the catalog is read again anyway, so it may show today's servers. Not after an
    automatic one: that turn goes on with the old text, a new one would be read twice."""
    if session_id:
        _write(str(session_id), mcp_catalog=None)


# ── what the model reads ──────────────────────────────────────────────────

def tool_lists(srv: Server, *, limit: int = MCP_LINE_LIST_MAX) -> List[str]:
    """One line per module, one for the tools without a module."""
    from src.tools.utils import get_mcp_manager
    mgr = get_mcp_manager()
    present, lines, grouped = set(srv.tools), [], set()
    modules = mgr.server_modules(srv.id) if mgr is not None and hasattr(mgr, "server_modules") else {}
    for module, names in modules.items():
        names = [n for n in names if n in present]
        if names:
            grouped.update(names)
            lines.append(_line(f"mcp:{srv.id}:{module}", f"{srv.label}MCP server module", names, MCP_MODULE_LIST_MAX))
    rest = [n for n in srv.tools if n not in grouped]
    if rest:
        lines.append(_line(f"mcp:{srv.id}", f"{srv.label}MCP server", rest, limit))
    return lines


def _line(key: str, what: str, names: List[str], limit: int) -> str:
    more = f" +{len(names) - limit} more" if len(names) > limit else ""
    return f"- {key} ({what}, {len(names)} tools): {', '.join(names[:limit])}{more}"


def _one_line(srv: Server, state: str) -> str:
    about = f"{srv.purpose}, " if srv.purpose else ""
    text = f"- mcp:{srv.id} ({srv.label}{about}{srv.count if srv.count or srv.reachable else 'unknown'} tools)"
    return text + {OFF: ": switched off in this chat by the user", ASK_USER: ": only the user can connect it",
                   DOWN: ": not reachable (manage_mcp action=reconnect tries again)"}.get(state, "")


def instructions(srv: Server) -> str:
    """A trusted server's own instructions ("" = untrusted or none)."""
    from src.mcp_host.server_meta import instructions_block
    from src.tools.utils import get_mcp_manager
    return instructions_block(get_mcp_manager(), [srv.id])


@dataclass
class View:
    """The servers as one run sees them (``TurnContract.mcp``)."""
    session_id: str
    servers: Dict[str, Server]
    section: str = ""
    shown: Dict[str, str] = field(default_factory=dict)
    keep: bool = False  # connects are saved for the chat (not a helper's)
    mode: str = ""  # "Ask" / "Plan": only a trusted server's reads run this turn
    news: List[str] = field(default_factory=list)
    noted: bool = False  # an earlier turn noted a difference: say so when it is over

    def find(self, key: Any) -> Optional[Server]:
        """By id or display name; ``mcp:`` and a module may be part of ``key``."""
        key = str(key or "").strip()
        key = key[4:] if key.lower().startswith("mcp:") else key
        for ref in (key, key.rsplit(":", 1)[0]):
            if ref in self.servers:
                return self.servers[ref]
            hits = [s for s in self.servers.values() if ref.casefold() in (s.name.casefold(), s.id.casefold())]
            if len(hits) == 1:
                return hits[0]
        return None

    def refusal(self, sid: str) -> str:
        srv = self.servers.get(sid)
        if srv is None:
            return ""
        if refused(self.session_id, f"mcp__{sid}__x"):  # switched off meanwhile
            srv.on, srv.by = (False, "user") if srv.wanted != ASK_USER else (srv.on, srv.by)
        return refusal_text(srv.name, srv.state)

    def connect(self, sid: str) -> Optional[Server]:
        """The agent uses it: connected from now on. Returns the server when it was not before."""
        srv = self.servers.get(sid)
        if srv is None or srv.state != AVAILABLE:
            return None
        srv.on, srv.by = True, "agent"
        if self.keep:
            set_link(self.session_id, sid, True, by="agent")
        return srv

    def note(self) -> str:
        """What changed since the catalog text ("" = nothing)."""
        mode = ""
        if self.mode and self.servers:
            able = [f"mcp:{s.id}" for s in self.servers.values() if s.reads and s.state in (CONNECTED, AVAILABLE)]
            mode = (f"this chat is set to {self.mode}: only read-only tools of a trusted server run"
                    f" ({', '.join(able) if able else 'none of these servers has one'})")
        groups: Dict[str, List[str]] = {}
        new = []
        for sid, srv in self.servers.items():
            if sid not in self.shown:
                new.append(_one_line(srv, srv.state) + (" (connected)" if srv.state == CONNECTED else ""))
            elif self.shown[sid] != srv.state:
                groups.setdefault(srv.state, []).append(f"mcp:{sid}")
        gone = [f"mcp:{sid}" for sid in self.shown if sid not in self.servers]
        parts = [f"{head}: {', '.join(groups[state])}" for state, head in (
            (CONNECTED, "connected (request_tools mcp:<server> lists the tools again)"), (AVAILABLE, "can be connected"),
            (OFF, "switched off in this chat by the user, only they can connect it"),
            (ASK_USER, "only the user can connect it"), (DOWN, "not reachable")) if groups.get(state)]
        parts += [f"removed: {', '.join(gone)}"] if gone else []
        parts = [mode, *parts] if mode else parts
        text = "; ".join(parts) + ("." if parts else "")
        if new:
            text = "\n".join(filter(None, [text, "New:", *new]))
        return f"{NOTE_HEAD} {text or 'nothing, all as listed there.'}" if text or self.noted else ""


def refusal_text(name: str, state: str) -> str:
    if state == OFF:
        return (f"the user switched {name} off in this chat; only they can connect it again (Connections, in the menu "
                "of the message box). Carry on without it, or say what you need it for")
    if state == ASK_USER:
        return (f"only the user can connect {name} to a chat (Connections, in the menu of the message box). Carry on "
                "without it, or ask them to connect it")
    if state == DOWN:
        return f"{name} is not reachable now; manage_mcp action=reconnect tries it again"
    return ""


def refused(session_id: Any, tool: Any) -> str:
    """Why this MCP tool must not run in the chat now ("" = it may). Read at each call, so a switch by the user holds
    in a running turn, its helpers and scripts. An automation's own run uses the servers it names."""
    sid = server_of(tool)
    if not sid or not session_id:
        return ""
    from core.database import McpServer, Session, SessionLocal
    try:
        with SessionLocal() as db:
            row = db.query(McpServer.name, McpServer.chat_use).filter(McpServer.id == sid).first()
            raw = db.query(Session.mcp_links).filter(Session.id == str(session_id)).first()
    except Exception:
        logger.warning("MCP switch of chat %s not read", session_id, exc_info=True)
        return f"{tool} was not run: the chat's switch for its server could not be read. Try again."
    if row is None or raw is None:
        return ""
    link = _links(raw[0]).get(sid) or {}
    srv = Server(sid, str(row[0] or sid), row[1] or NEEDED, True, on=link.get("on"), by=str(link.get("by") or ""))
    if srv.state not in (OFF, ASK_USER) or _automation_run():
        return ""
    return f"{tool} was not run: {refusal_text(srv.name, srv.state)}."


def _automation_run() -> bool:
    try:
        from src.automations.scheduler import current_automation_run
        return bool(current_automation_run())
    except Exception:
        return False


def connected_text(srv: Server, only: Iterable[str] = ()) -> str:
    """What a connect tells the agent; ``only``: the tools that run in this turn (Ask / Plan)."""
    lists = tool_lists(srv, limit=MCP_CONNECT_LIST_MAX)
    hint = MODULES_HINT.format(sid=srv.id, modules=" or module" if any(f":{srv.id}:" in ln for ln in lists) else "")
    only = sorted(only)
    more = f" +{len(only) - MCP_CONNECT_LIST_MAX} more" if len(only) > MCP_CONNECT_LIST_MAX else ""
    now = f"Only the read-only ones run in this turn: {', '.join(only[:MCP_CONNECT_LIST_MAX])}{more}" if only else ""
    return "\n".join(filter(None, [*lists, hint, now, instructions(srv)]))


def build_section(known: Dict[str, Server]) -> str:
    if not known:
        return ""
    lines = [SECTION_HEAD]
    for srv in known.values():
        lines += tool_lists(srv) if srv.state == CONNECTED else [_one_line(srv, srv.state)]
    lines += filter(None, (instructions(s) for s in known.values() if s.state == CONNECTED))
    return "\n".join(lines)


def view(session_id: Any, history: Iterable[Any] = (), *, anchor: str = "", mode: str = "", mgr=None) -> View:
    """The chat's servers for a new turn; the first one writes the catalog text down. Servers the user connected since
    then are listed once, in ``news``."""
    sid, history = str(session_id or ""), list(history or ())
    row = _read(sid) if sid else None
    if row is None:
        known = servers(mgr)
        return View(sid, known, build_section(known), {k: s.state for k, s in known.items()}, mode=mode)
    with _LOCK:
        row = _read(sid) or row
        have = _links(row[0]) if row[0] is not None else _used(row[2], history)
        known = _apply(servers(mgr), have)
        saved = loads_or(row[1], None)
        out = View(sid, known, keep=True, mode=mode)
        values: Dict[str, Any] = {}
        if isinstance(saved, dict) and isinstance(saved.get("section"), str):
            out.section, out.shown = saved["section"], dict(saved.get("shown") or {})
            out.noted = bool(saved.get("noted"))
            if not out.noted and out.note():
                out.noted, values["mcp_catalog"] = True, {**saved, "noted": True}
        elif known:
            out.section, out.shown = build_section(known), {k: s.state for k, s in known.items()}
            values["mcp_catalog"] = {"section": out.section, "shown": out.shown, "noted": bool(mode)}
        stamps = {str(((m.get("metadata") if isinstance(m, dict) else getattr(m, "metadata", None)) or {})
                      .get("timestamp") or "") for m in history}
        told = False
        for key, srv in known.items():
            if srv.state != CONNECTED or srv.by != "user" or out.shown.get(key) == CONNECTED or mode and not srv.reads:
                continue
            if have[key].get("told") and have[key]["told"] in stamps:
                continue
            out.news.append(f"The user connected mcp:{key} to this chat.\n{connected_text(srv)}")
            if anchor:
                have[key], told = {**have[key], "told": anchor}, True
        if row[0] is None or told:
            values["mcp_links"] = have
        if values:
            _write(sid, **values)
    return out


def child_view(parent: Optional[View], tools: Iterable[str]) -> Optional[View]:
    """A helper's servers: its chat's, plus those it was given tools of. What it connects is its own."""
    from dataclasses import replace
    if parent is None:
        return None
    known = {k: replace(s) for k, s in parent.servers.items()}
    for sid in {server_of(t) for t in tools or ()} - {""}:
        if sid in known and known[sid].state == AVAILABLE:
            known[sid].on, known[sid].by = True, "agent"
    return View(parent.session_id, known, build_section(known), {k: s.state for k, s in known.items()},
                mode=parent.mode)


def resumed_view(session_id: Any, tools: Iterable[str]) -> View:
    """Of a helper that goes on: its catalog text is already in its messages."""
    return child_view(View(str(session_id or ""), _apply(servers(), links(session_id))), tools)


def user_only_tools(named: Iterable[str] = ()) -> set:
    """Tools of servers only the user connects, for a run without a chat of the user's; ``named``: servers it names."""
    named = set(named)
    return {f"mcp__{s.id}__{t}" for s in servers().values() if s.use == USER_ONLY and s.id not in named
            for t in s.tools}


def withheld(chat: View, names: Iterable[str]) -> set:
    """MCP tools of servers this chat may not use."""
    return {n for n in names if chat.servers.get(server_of(n)) and chat.servers[server_of(n)].state in (OFF, ASK_USER)}


def fixed_tools(session_id: Any) -> set:
    """MCP tools that are part of the chat's fixed tools[]: they stay listed while their server is off or away (prompt
    cache); a call is refused."""
    row = _read(str(session_id or "")) if session_id else None
    return {str(g.get("name")) for g in loads_or(row[2], []) or [] if isinstance(g, dict) and g.get("folded") is True
            and server_of(g.get("name"))} if row is not None else set()


# ── for the menu ──────────────────────────────────────────────────────────

def public(session_id: Any = "", history: Iterable[Any] = ()) -> dict:
    known = _apply(servers(), links(session_id, history) if session_id else {})
    rows = [{"id": s.id, "name": s.name, "purpose": s.purpose, "tools": s.count, "state": s.state,
             "connected": s.wanted == CONNECTED, "by": ("setting" if s.on is None else s.by)
             if s.wanted == CONNECTED else "", "reachable": s.reachable, "reads": s.reads, "chat_use": s.use} for s in known.values()]
    return {"servers": rows, "connected": sum(1 for r in rows if r["state"] == CONNECTED)}
