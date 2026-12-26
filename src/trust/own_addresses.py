"""Agent mail to the user's own addresses sends directly; mail to others needs an OK.

The OK is the reviewer's run verdict (Auto-review) or the user's card; without either the send is
staged (``agent_email_confirm``). Shared by app (gate hold, cleared flag) and email MCP (staging).
"""
from __future__ import annotations

import email.utils
import json
import sqlite3
from typing import Any, Iterable, List, Optional, Set
from src.settings.read import setting_bool

# Execution -> email MCP: this exact send was cleared (reviewer or user). Never from the model.
SEND_CLEARED_ARG = "_outis_send_cleared"
SEND_TOOLS = frozenset({"send_email", "reply_to_email", "unsubscribe_email"})


def bare_tool(tool: Any) -> str:
    name = str(tool or "")
    return name[len("mcp__email__"):] if name.startswith("mcp__email__") else name


def recipients(*values: Any) -> List[str]:
    """Lowercased addresses from str / list header values."""
    found: List[str] = []
    for value in values:
        if not value:
            continue
        items = [value] if isinstance(value, str) else [str(v) for v in value if v]
        for _name, addr in email.utils.getaddresses(items):
            addr = addr.strip().lower()
            if addr and addr not in found:
                found.append(addr)
    return found


def addresses_of(rows: Iterable[dict]) -> Set[str]:
    """Own addresses of already owner-filtered account rows."""
    own: Set[str] = set()
    for row in rows or ():
        for key in ("from_address", "imap_user"):
            addr = str((row or {}).get(key) or "").strip().lower()
            if "@" in addr:
                own.add(addr)
    return own


def all_self(addrs: Iterable[str], own: Set[str]) -> bool:
    addrs = list(addrs)
    return bool(addrs) and bool(own) and all(a in own for a in addrs)


def _visible(row: dict, owner: str) -> bool:
    row_owner = str(row.get("owner") or "").strip()
    if row_owner == owner:
        return True
    if row_owner:
        return False
    return owner.lower() in {str(row.get("imap_user") or "").strip().lower(),
                             str(row.get("from_address") or "").strip().lower()}


def own_addresses(owner: Any) -> Set[str]:
    """Enabled accounts' addresses visible to ``owner`` (empty on any error)."""
    from src.constants import APP_DB
    try:
        conn = sqlite3.connect(APP_DB)
        try:
            conn.row_factory = sqlite3.Row
            cols = {r[1] for r in conn.execute("PRAGMA table_info(email_accounts)").fetchall()}
            owner_col = "owner" if "owner" in cols else "NULL AS owner"
            rows = [dict(r) for r in conn.execute(
                f"SELECT {owner_col}, imap_user, from_address FROM email_accounts WHERE enabled = 1").fetchall()]
        finally:
            conn.close()
    except Exception:
        return set()
    owner = str(owner or "").strip()
    if owner:
        rows = [r for r in rows if _visible(r, owner)]
    elif any(str(r.get("owner") or "").strip() for r in rows):
        rows = []
    return addresses_of(rows)


def _confirm_on() -> bool:
    return setting_bool("agent_email_confirm")


def _args(content: Any) -> dict:
    try:
        parsed = json.loads(content) if isinstance(content, str) and content.strip() else content
    except (TypeError, ValueError):
        return {}
    return parsed if isinstance(parsed, dict) else {}


def hold_reason(tool: Any, content: Any, owner: Any) -> Optional[str]:
    """Reviewer hold for agent mail to others (None = runs as is). Auto-review only."""
    name = bare_tool(tool)
    if name not in SEND_TOOLS or not _confirm_on():
        return None
    try:
        from src.trust.approvals.reviewer import review_enabled
        if not review_enabled():
            return None
    except Exception:
        return None
    args = _args(content)
    if name == "send_email":
        to = recipients(args.get("to"), args.get("cc"), args.get("bcc"))
        if all_self(to, own_addresses(owner)):
            return None
        who = ", ".join(to[:4]) + (f" (+{len(to) - 4} more)" if len(to) > 4 else "") or "?"
        what = f"Sends email to {who}"
    elif name == "reply_to_email":
        what = f"Replies by email to the sender of message {args.get('uid') or args.get('message_id') or '?'}"
    else:
        what = "Unsubscribes by email or web request"
    return (f"{what} (not only the user's own address). Your run verdict sends it; otherwise the user "
            "decides on a card.")
