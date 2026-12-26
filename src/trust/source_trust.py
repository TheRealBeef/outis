"""per-source trust for outside content.

Only first-hand untrusted reads mark chat / writes; second-hand arm turn only.
Never raises; settings read error = defaults.
"""
from __future__ import annotations

import json
import logging
import os
import re
from contextlib import contextmanager
from contextvars import ContextVar
from typing import Any, Dict, List, Optional

from src.constants import (
    TRUST_INTEGRATION_DEFAULT, TRUST_LOCKED_SOURCES, TRUST_MCP_DEFAULT, TRUST_SOURCE_DEFAULTS,
    TRUST_OUTSIDE_ITEM_KINDS, TRUST_OUTSIDE_ITEM_SUFFIX, TRUST_SOURCE_LABEL_PREFIXES,
    TRUST_SOURCE_LABELS, TRUST_SOURCE_TOOLS, TICKTICK_API_INTEGRATION_ID as TICKTICK_API_ID,
    WIKI_TOOLS,
)
from core.jsonutil import loads_or

logger = logging.getLogger(__name__)

SETTING = "source_trust"
TRUSTED, UNTRUSTED = "trusted", "untrusted"
UNKNOWN = "unknown"
MARKED_OUTSIDE = "marked_outside"
STORED_OUTSIDE = "stored_outside"
_UPLOADS_SETTING = "chat_uploads_trusted"

_TOOL_SOURCE = {tool: source for source, tools in TRUST_SOURCE_TOOLS.items() for tool in tools}
_TOOL_ALIASES = {"list_dir": "ls", "find_files": "glob"}

_LABELS = {
    "internet": "Internet (web search, pages, research)",
    "email": "Email",
    "ticktick": "TickTick (task sync and its API calls)",
    "caldav": "Subscribed calendars (CalDAV)",
    "uploads": "My uploads",
    "shell": "Shell and Python output",
    "own": "Own data (memory, wiki, entities, notes, documents, tasks, chats, workspace and local files)",
    "lookout": "Lookout",
    "forge": "Git forge (clones, pulls and API output of your Forgejo)",
}


_SNAPSHOT: ContextVar[Optional[Dict[str, str]]] = ContextVar("source_trust_overrides", default=None)


@contextmanager
def overrides_snapshot():
    """One settings read for a batch of trust checks (a long chat's trails: one per tool result)."""
    token = _SNAPSHOT.set(_read_overrides())
    try:
        yield
    finally:
        _SNAPSHOT.reset(token)


def _overrides() -> Dict[str, str]:
    snap = _SNAPSHOT.get()
    return snap if snap is not None else _read_overrides()


def _read_overrides() -> Dict[str, str]:
    try:
        from src.settings.store import get_setting
        raw = get_setting(SETTING, {}) or {}
    except Exception:
        logger.debug("source trust setting not read", exc_info=True)
        return {}
    if isinstance(raw, str):
        try:
            raw = json.loads(raw)
        except ValueError:
            return {}
    if not isinstance(raw, dict):
        return {}
    return {str(k): v for k, v in raw.items() if v in (TRUSTED, UNTRUSTED)}


def default_for(source: str) -> str:
    if source in TRUST_LOCKED_SOURCES:
        return UNTRUSTED
    if source.startswith("mcp:"):
        return TRUST_MCP_DEFAULT
    if source.startswith("integration:"):
        return TRUST_INTEGRATION_DEFAULT
    return TRUST_SOURCE_DEFAULTS.get(source, UNTRUSTED)


def is_trusted(source: Optional[str], overrides: Optional[Dict[str, str]] = None) -> bool:
    """``source`` trusted now. Locked and unknown never."""
    source = str(source or "").strip()
    if not source or source in TRUST_LOCKED_SOURCES:
        return False
    if source == "uploads":
        try:
            from src.settings.store import get_setting
            return get_setting(_UPLOADS_SETTING, True) is not False
        except Exception:
            return False
    if source == "mcp":
        servers = [row["source"] for row in mcp_rows()]
        return bool(servers) and all(is_trusted(s, overrides) for s in servers)
    if overrides is None:
        overrides = _overrides()
    if source.startswith(("mcp:", "integration:")) or source in TRUST_SOURCE_DEFAULTS:
        return (overrides.get(source) or default_for(source)) == TRUSTED
    return False


def _api_call_integration(content: Any) -> str:
    try:
        payload = json.loads(content) if isinstance(content, str) and content.strip().startswith("{") else content
    except ValueError:
        return ""
    if not isinstance(payload, dict):
        return ""
    ident = str(payload.get("integration") or payload.get("integration_id") or payload.get("name") or "").strip()
    if not ident:
        return ""
    try:
        from src.integrations.store import _find_integration
        found = _find_integration(ident)
    except Exception:
        found = None
    if found is None and ident.casefold() == TICKTICK_API_ID:
        return TICKTICK_API_ID
    return str((found or {}).get("id") or "")


_APP_API_EMAIL_PREFIXES = ("/api/email", "/api/mail")


def _app_api_source(content: Any) -> str:
    try:
        payload = json.loads(content) if isinstance(content, str) and content.strip().startswith("{") else content
    except ValueError:
        return UNKNOWN
    if not isinstance(payload, dict):
        return UNKNOWN
    if str(payload.get("action") or "call").strip().lower() == "endpoints":
        return "own"
    path = str(payload.get("path") or "").strip().lower()
    if path.startswith(_APP_API_EMAIL_PREFIXES):
        return "email"
    return "own"


def source_for_tool(tool_name: Any, content: Any = None) -> str:
    """Source of tool's results ("unknown" when unmapped)."""
    if not isinstance(tool_name, str) or not tool_name:
        return UNKNOWN
    if tool_name.startswith("mcp__"):
        parts = tool_name.split("__", 2)
        if len(parts) == 3 and parts[1]:
            if parts[1] == "email":
                from src.trust.security import BUILTIN_EMAIL_TOOLS
                if parts[2] in BUILTIN_EMAIL_TOOLS:
                    return _TOOL_SOURCE.get(parts[2], "email")
            return f"mcp:{parts[1]}"
        return UNKNOWN
    if tool_name == "api_call":
        ident = _api_call_integration(content)
        if ident == TICKTICK_API_ID:
            return "ticktick"
        return f"integration:{ident}" if ident else UNKNOWN
    if tool_name == "app_api":
        return _app_api_source(content)
    tool_name = _TOOL_ALIASES.get(tool_name, tool_name)
    return _TOOL_SOURCE.get(tool_name, UNKNOWN)


def result_source(tool_name: Any, result: Any = None, content: Any = None) -> str:
    """Source of one result: producer ``trust_source``, forge read, else tool's."""
    if isinstance(result, dict):
        named = str(result.get("trust_source") or "").strip()
        if named and (named in TRUST_SOURCE_DEFAULTS or named in TRUST_LOCKED_SOURCES):
            return named
    if process_reads_forge(tool_name, content):
        return FORGE
    return source_for_tool(tool_name, content)


FORGE = "forge"
FORGE_LABEL_SUFFIX = ":forge"
_GIT_URL_RE = re.compile(r"(?im)^\s*(?:push)?url\s*=\s*(\S+)")
_GIT_CONFIG_MAX_BYTES = 65536
_CLONE_WALK_MAX = 40


def forge_host() -> str:
    """Configured forge host ("" when none)."""
    try:
        from src.integrations.forge import endpoint, forge_url
        ep = endpoint(forge_url())
    except Exception:
        return ""
    return ep[0] if ep else ""


def process_reads_forge(tool_name: Any, content: Any) -> bool:
    """Bash / python call whose output comes from forge."""
    if tool_name not in ("bash", "python"):
        return False
    host = forge_host()
    if not host:
        return False
    try:
        from src.trust.keyvault.store import _loopback, forge_form, named_hosts, split_use
        rest = split_use(tool_name, content)[1]
        hosts = {h for h, _p in named_hosts(rest) if not _loopback(h)}
        return hosts == {host} if hosts else forge_form(tool_name, rest)
    except Exception:
        return False


def _remote_host(url: str) -> str:
    from urllib.parse import urlsplit
    if "://" in url:
        try:
            return (urlsplit(url).hostname or "").lower()
        except ValueError:
            return ""
    m = re.match(r"^(?:[^@/\s]+@)?([A-Za-z0-9.-]+):", url)
    return m.group(1).lower() if m else ""


def _git_config(git: str) -> str:
    """Config file of ``.git`` dir or worktree ``.git`` file."""
    if os.path.isdir(git):
        return os.path.join(git, "config")
    with open(git, encoding="utf-8", errors="replace") as fh:
        line = fh.read(4096).strip()
    if not line.startswith("gitdir:"):
        return ""
    gitdir = line[len("gitdir:"):].strip()
    gitdir = gitdir if os.path.isabs(gitdir) else os.path.join(os.path.dirname(git), gitdir)
    common = os.path.join(gitdir, "commondir")
    if os.path.isfile(common):
        with open(common, encoding="utf-8", errors="replace") as fh:
            rel = fh.read(4096).strip()
        gitdir = rel if os.path.isabs(rel) else os.path.join(gitdir, rel)
    return os.path.join(gitdir, "config")


def path_in_forge_clone(path: Any) -> bool:
    """``path`` inside clone whose remotes all on forge. Never raises."""
    host = forge_host()
    if not host or not path:
        return False
    try:
        d = os.path.realpath(str(path))
        if not os.path.isdir(d):
            d = os.path.dirname(d)
        for _ in range(_CLONE_WALK_MAX):
            git = os.path.join(d, ".git")
            if os.path.lexists(git):
                config = _git_config(git)
                if not config or not os.path.isfile(config):
                    return False
                with open(config, encoding="utf-8", errors="replace") as fh:
                    text = fh.read(_GIT_CONFIG_MAX_BYTES)
                hosts = {_remote_host(u) for u in _GIT_URL_RE.findall(text)}
                return bool(hosts) and hosts == {host}
            parent = os.path.dirname(d)
            if parent == d:
                return False
            d = parent
    except Exception:
        logger.debug("forge clone check failed", exc_info=True)
    return False


_WIKI_TEXT_READS = frozenset({"read", "search", "daily"})


def outside_label(kind: str) -> str:
    """Chat / turn label of stored outside item."""
    return f"{kind} {TRUST_OUTSIDE_ITEM_SUFFIX}"


def outside_item(tool_name: Any, result: Any = None, content: Any = None) -> Optional[str]:
    """Label when own-data result shows item found outside; else None."""
    if not isinstance(tool_name, str) or not isinstance(result, dict):
        return None
    kind = TRUST_OUTSIDE_ITEM_KINDS.get(tool_name)
    if not kind or result.get("blocked") or result.get("approval_required"):
        return None
    outside = result.get("untrusted_content") is True or result.get("trust_source") == STORED_OUTSIDE
    if not outside and not result.get("error"):
        if tool_name == "manage_memory":
            outside = result.get("memory_trusted_result") is False
        elif tool_name == "manage_skills":
            outside = result.get("skill_trusted_result") is False
        elif tool_name in WIKI_TOOLS and result.get("vault_trusted_result") is False:
            try:
                from src.trust.capabilities import _action_from_content
                outside = _action_from_content(tool_name, content) in _WIKI_TEXT_READS
            except Exception:
                outside = True
    return outside_label(kind) if outside else None


_ITEM_CHECKED_SOURCES = frozenset({"own", "uploads"})


def _producer_says_outside(result: Any) -> bool:
    """Producer marked result ``untrusted_content``. No flag (unknown) doesn't count."""
    return (isinstance(result, dict) and result.get("untrusted_content") is True
            and not result.get("blocked") and not result.get("approval_required"))


def result_trusted(tool_name: Any, result: Any = None, content: Any = None) -> bool:
    source = result_source(tool_name, result, content)
    if not is_trusted(source):
        return False
    if source in _ITEM_CHECKED_SOURCES:
        return not (outside_item(tool_name, result, content) or _producer_says_outside(result))
    return True


def source_for_label(label: Any) -> Optional[str]:
    """Source of context label; None for wrapper labels (producer decides)."""
    text = " ".join(str(label or "").split()).strip().casefold()
    if not text:
        return None
    if text.startswith("tool result: "):
        tool = text[len("tool result: "):].split(" (", 1)[0].strip()
        return source_for_tool(tool)
    if text.endswith(":network") and text.split(":", 1)[0] in ("bash", "python"):
        return "shell"
    if text.endswith(FORGE_LABEL_SUFFIX):
        return FORGE
    if text.endswith(" " + TRUST_OUTSIDE_ITEM_SUFFIX):
        return STORED_OUTSIDE
    if text in TRUST_SOURCE_LABELS:
        return TRUST_SOURCE_LABELS[text]
    for prefix, source in TRUST_SOURCE_LABEL_PREFIXES:
        if text.startswith(prefix):
            return source
    if text in _TOOL_SOURCE or text.startswith("mcp__"):
        return source_for_tool(text)
    return None


def label_secondhand(label: Any) -> bool:
    """Wrapper label: may arm turn, never marks chat / writes."""
    from src.constants import TRUST_SECONDHAND_LABEL_PREFIXES, TRUST_SECONDHAND_LABELS
    text = " ".join(str(label or "").split()).strip().casefold()
    return bool(text) and (text in TRUST_SECONDHAND_LABELS or text.startswith(TRUST_SECONDHAND_LABEL_PREFIXES)
                           or text.endswith(" " + TRUST_OUTSIDE_ITEM_SUFFIX))


def label_firsthand(label: Any) -> bool:
    """label = first-hand read of untrusted source (not stored outside item)."""
    if label_secondhand(label):
        return False
    source = source_for_label(label)
    return source is not None and source != STORED_OUTSIDE and not is_trusted(source)


def result_firsthand(tool_name: Any, result: Any = None, content: Any = None) -> bool:
    """Result is first-hand read of untrusted source."""
    try:
        from src.trust.capabilities import tool_result_should_arm_gate
        if not tool_result_should_arm_gate(tool_name, result, content):
            return False
    except Exception:
        return False
    if isinstance(result, dict) and result.get("outside_secondhand") is True:
        return False
    source = result_source(tool_name, result, content)
    return source != STORED_OUTSIDE and not is_trusted(source)


def label_trusted(label: Any) -> bool:
    """Known trusted source label (doesn't arm)."""
    source = source_for_label(label)
    return source is not None and is_trusted(source)


# ── Settings rows ─────────────────────────────────────────────────────────

def mcp_rows() -> List[Dict[str, str]]:
    """Each configured MCP server (built-in email = "Email")."""
    try:
        from core.database import McpServer, SessionLocal
        with SessionLocal() as db:
            rows = db.query(McpServer.id, McpServer.name).all()
    except Exception:
        logger.debug("MCP servers not read for source trust", exc_info=True)
        return []
    return [{"source": f"mcp:{sid}", "label": f"MCP: {name or sid}"}
            for sid, name in rows if sid and sid != "email"]


def integration_rows() -> List[Dict[str, str]]:
    try:
        from src.integrations.store import load_integrations
        items = load_integrations()
    except Exception:
        logger.debug("integrations not read for source trust", exc_info=True)
        return []
    return [{"source": f"integration:{i['id']}", "label": f"Integration: {i.get('name') or i['id']}"}
            for i in items if isinstance(i, dict) and i.get("id")]


def rows() -> List[Dict[str, Any]]:
    """Settings > Security > Sources rows with state."""
    overrides = _overrides()
    out = []
    fixed = [{"source": s, "label": _LABELS.get(s, s)} for s in
             ("internet", "email", "ticktick", "caldav", "uploads", "shell", "forge", "own", "lookout")]
    for row in fixed + mcp_rows() + integration_rows():
        source = row["source"]
        out.append({**row, "state": TRUSTED if is_trusted(source, overrides) else UNTRUSTED,
                    "default": TRUSTED if source == "uploads" else default_for(source),
                    "locked": source in TRUST_LOCKED_SOURCES})
    return out


def validate(value: Any) -> Dict[str, str]:
    """Clean ``source_trust``: known names only. Raises ValueError on bad shape."""
    if isinstance(value, str):
        value = loads_or(value, {})
    if not isinstance(value, dict):
        raise ValueError("source_trust must be an object of source -> trusted | untrusted")
    out: Dict[str, str] = {}
    for key, state in value.items():
        key = str(key or "").strip()
        if state not in (TRUSTED, UNTRUSTED):
            raise ValueError(f"source_trust: {key} must be trusted or untrusted")
        if key in TRUST_LOCKED_SOURCES or key == "uploads":
            continue
        if key in TRUST_SOURCE_DEFAULTS or (key.startswith(("mcp:", "integration:")) and len(key.split(":", 1)[1]) > 0):
            out[key[:160]] = state
        else:
            raise ValueError(f"source_trust: unknown source {key}")
    return out


def clean_setting(_key: str, value: Any) -> Dict[str, str]:
    """settings_schema check for ``source_trust``."""
    return validate(value)
