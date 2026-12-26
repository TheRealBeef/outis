"""Email MCP config: owner scope, accounts, settings, IMAP connect, fixture switch."""

import re
import json
import sqlite3
import os
import os.path
from pathlib import Path
from contextvars import ContextVar
from src.mail.imap_common import account_visible_to_owner as _account_visible_to_owner
from core.lru import LRU
from src.constants import (
    EMAIL_LIST_CACHE_MAX, DATA_DIR as _DATA_DIR, APP_DB, EMAIL_CACHE_DB,
)


EMAIL_SOCKET_TIMEOUT = float(os.environ.get("EMAIL_SOCKET_TIMEOUT", "20"))
DATA_DIR = Path(_DATA_DIR)


def _b(value) -> bytes:
    return str(value).encode()


def _uid_fetch_rows(data) -> list:
    return [d for d in (data or []) if isinstance(d, bytes) and b"UID " in d]


def _uids_from_fetch_rows(data) -> set[str]:
    found: set[str] = set()
    for row in _uid_fetch_rows(data):
        match = re.search(rb"\bUID\s+(\d+)\b", row)
        if match:
            found.add(match.group(1).decode())
    return found


_ACCOUNT_CACHE: dict = {}
_EMAIL_LIST_CACHE_TTL_SECONDS = float(os.environ.get("EMAIL_LIST_CACHE_TTL_SECONDS", "20"))
_EMAIL_LIST_CACHE = LRU(EMAIL_LIST_CACHE_MAX, ttl=_EMAIL_LIST_CACHE_TTL_SECONDS)
_MCP_OWNER_ARG = "_outis_owner"
_MCP_SESSION_ARG = "_outis_session_id"
_CURRENT_OWNER: ContextVar[str | None] = ContextVar("email_mcp_owner", default=None)
_CURRENT_SESSION_ID: ContextVar[str | None] = ContextVar("email_mcp_session_id", default=None)
_SEND_CLEARED: ContextVar[bool] = ContextVar("email_mcp_send_cleared", default=False)
_OWNER_ENV_KEYS = ("OUTIS_MCP_EMAIL_OWNER", "OUTIS_EMAIL_OWNER")
_OWNER_SCOPE_ERROR = (
    "Error: email MCP requires an authenticated owner or OUTIS_MCP_EMAIL_OWNER "
    "when owner-scoped email accounts are configured."
)


def _clean_header_value(value) -> str:
    """EmailMessage rejects CR/LF in headers; unfold."""
    if value is None:
        return ""
    return re.sub(r"[\r\n]+[ \t]*", " ", str(value)).strip()


def _db_path() -> Path:
    return Path(APP_DB)


def _configured_owner() -> str | None:
    for key in _OWNER_ENV_KEYS:
        owner = os.environ.get(key, "").strip()
        if owner:
            return owner
    return None


def _current_owner() -> str:
    owner = _CURRENT_OWNER.get()
    return str(owner or _configured_owner() or "").strip()


def _current_session_id() -> str:
    return str(_CURRENT_SESSION_ID.get() or "").strip()


def _clear_email_list_cache() -> None:
    _EMAIL_LIST_CACHE.clear()


def _account_owner(row: dict) -> str:
    return str(row.get("owner") or "").strip()


def _has_owner_scoped_accounts(rows: list[dict]) -> bool:
    return any(_account_owner(r) for r in rows)


def _filter_accounts_for_owner(rows: list[dict]) -> list[dict]:
    owner = _current_owner()
    if owner:
        return [r for r in rows if _account_visible_to_owner(r, owner)]

    if _has_owner_scoped_accounts(rows):
        return []
    return rows


def _mcp_owner_required(rows: list[dict] | None = None) -> bool:
    if _current_owner():
        return False
    rows = rows if rows is not None else _read_accounts_from_db()
    return _has_owner_scoped_accounts(rows)


def _load_email_writing_style(account: str | None = None) -> str:
    """Writing style: selected account's, else legacy global."""
    try:
        settings_path = DATA_DIR / "settings.json"
        if not settings_path.exists():
            return ""
        settings = json.loads(settings_path.read_text(encoding="utf-8"))
        account_id = ""
        if account:
            try:
                cfg = _load_config(account)
                account_id = str(cfg.get("account_id") or account or "").strip()
            except Exception:
                account_id = str(account or "").strip()
        by_account = settings.get("email_writing_styles_by_account") or {}
        if account_id and isinstance(by_account, dict):
            style = by_account.get(account_id)
            if isinstance(style, str) and style.strip():
                return style.strip()
        return str(settings.get("email_writing_style") or "").strip()
    except Exception:
        return ""


def _writing_style_guidance(account: str | None = None) -> str:
    style = _load_email_writing_style(account)
    if not style:
        return (
            "No saved writing style is configured in Settings > Email > Writing Style. "
            "Use a concise, natural tone and do not invent facts."
        )
    return (
        "Use this saved writing style from Settings > Email > Writing Style when "
        "drafting the body. It overrides generic tone guidance:\n"
        f"{style}"
    )


def _default_document_owner() -> str | None:
    """Owner for MCP-created docs: default admin (no request user)."""
    owner = os.environ.get("OUTIS_DOCUMENT_OWNER", "").strip()
    if owner:
        return owner
    from core.owner_identity import first_admin
    return first_admin()


def _read_accounts_from_db() -> list:
    """Enabled email account rows. Empty if missing; never raises."""
    path = _db_path()
    if not path.exists():
        return []
    try:
        conn = sqlite3.connect(str(path))
        conn.row_factory = sqlite3.Row
        columns = {r[1] for r in conn.execute("PRAGMA table_info(email_accounts)").fetchall()}
        owner_select = "owner" if "owner" in columns else "NULL AS owner"
        smtp_security_select = "smtp_security" if "smtp_security" in columns else "'' AS smtp_security"
        oauth_select = ", ".join(c if c in columns else f"NULL AS {c}"
                                 for c in ("oauth_provider", "oauth_access_token", "oauth_token_expiry"))
        rows = conn.execute(f"""
            SELECT id, {owner_select}, name, is_default, enabled, {oauth_select},
                   imap_host, imap_port, imap_user, imap_password, imap_starttls,
                   smtp_host, smtp_port, {smtp_security_select}, smtp_user, smtp_password, from_address
            FROM email_accounts WHERE enabled = 1
            ORDER BY is_default DESC, created_at ASC
        """).fetchall()
        conn.close()
        return [dict(r) for r in rows]
    except sqlite3.OperationalError:
        return []
    except Exception:
        return []


NO_MAIL_ACCOUNT_TEXT = (
    "No mail account is set up yet (Settings > Integrations > Email). Nothing was "
    "read or sent; tell the user to add an account first."
)


def _no_mail_account(raw_rows: list) -> bool:
    """No visible account and no fixture mailbox."""
    if _fixture_email_enabled() or _filter_accounts_for_owner(raw_rows):
        return False
    if _current_owner() and raw_rows:
        return False
    return True


def _list_accounts_raw() -> list:
    """Owner-visible account rows for active MCP call."""
    return _filter_accounts_for_owner(_read_accounts_from_db())


def _resolve_account_from_rows(rows: list[dict], selector: str | None) -> dict | None:
    """Row by selector (None = default): substring on name/user/address, or id."""
    if not rows:
        return None
    if not selector:
        for r in rows:
            if r.get("is_default"):
                return r
        return rows[0]
    sel = selector.strip().lower()
    sel_key = re.sub(r"[^a-z0-9]+", "", sel)
    for r in rows:
        if r["id"] == selector:
            return r
    for r in rows:
        fields = [r.get("name") or "", r.get("imap_user") or "", r.get("from_address") or ""]
        if any(sel in (f or "").lower() for f in fields):
            return r
        if sel_key and any(sel_key == re.sub(r"[^a-z0-9]+", "", (f or "").lower()) for f in fields):
            return r
    try:
        from difflib import get_close_matches
        candidates = []
        by_candidate = {}
        for r in rows:
            for field in (r.get("name"), r.get("imap_user"), r.get("from_address")):
                if field:
                    val = str(field).lower()
                    candidates.append(val)
                    by_candidate[val] = r
        close = get_close_matches(sel, candidates, n=1, cutoff=0.72)
        if close:
            return by_candidate.get(close[0])
    except Exception:
        pass
    return None


def _resolve_account(selector: str | None) -> dict | None:
    return _resolve_account_from_rows(_list_accounts_raw(), selector)


def _load_config(account: str | None = None) -> dict:
    """Config dict for account (or default): its row over empty defaults (no row = not set up)."""
    cache_key = (_current_owner(), (account or "").strip().lower() or "__default__")
    if cache_key in _ACCOUNT_CACHE:
        return _ACCOUNT_CACHE[cache_key]

    cfg = {
        "imap_host": "",
        "imap_port": 993,
        "imap_user": "",
        "imap_password": "",
        "imap_ssl": False,
        "imap_starttls": True,
        "smtp_host": "",
        "smtp_port": 465,
        "smtp_security": "",
        "smtp_user": "",
        "smtp_password": "",
        "smtp_starttls": False,
        "smtp_ssl": True,
        "from_address": "",
        "archive_folder": os.environ.get("ARCHIVE_FOLDER", "Archive"),
        "trash_folder": os.environ.get("TRASH_FOLDER", "Trash"),
        "cache_db": os.environ.get(
            "EMAIL_CACHE_DB",
            EMAIL_CACHE_DB,
        ),
        "account_id": None,
        "account_name": None,
    }

    raw_rows = _read_accounts_from_db()
    if _mcp_owner_required(raw_rows):
        raise ValueError(_OWNER_SCOPE_ERROR)
    rows = _filter_accounts_for_owner(raw_rows)
    row = _resolve_account_from_rows(rows, account)
    if _current_owner() and raw_rows and not rows:
        raise ValueError("No email account is configured for the authenticated owner")
    if account and rows and not row:
        available = ", ".join(
            f"{r.get('name') or r.get('imap_user')} <{r.get('imap_user') or r.get('from_address') or '?'}>"
            for r in rows
        )
        raise ValueError(f"Email account not found for selector {account!r}. Available accounts: {available}")
    if row:
        cfg["account_id"] = row["id"]
        cfg["account_name"] = row["name"]
        cfg["imap_host"] = row["imap_host"] or cfg["imap_host"]
        cfg["imap_port"] = int(row["imap_port"] or cfg["imap_port"])
        cfg["imap_user"] = row["imap_user"] or cfg["imap_user"]
        try:
            from core.secret_storage import decrypt as _decrypt
        except Exception:
            _decrypt = lambda v: v  # noqa: E731
        cfg["imap_password"] = _decrypt(row["imap_password"]) if row["imap_password"] else cfg["imap_password"]
        cfg["imap_starttls"] = bool(row["imap_starttls"])
        cfg["oauth_provider"] = row.get("oauth_provider") or ""
        cfg["oauth_access_token"] = row.get("oauth_access_token") or ""
        cfg["oauth_token_expiry"] = row.get("oauth_token_expiry") or ""
        cfg["imap_ssl"] = int(cfg["imap_port"]) == 993 and not cfg["imap_starttls"]
        cfg["smtp_host"] = row["smtp_host"] or cfg["smtp_host"]
        cfg["smtp_port"] = int(row["smtp_port"] or cfg["smtp_port"])
        cfg["smtp_security"] = row["smtp_security"] or cfg["smtp_security"] or ("starttls" if int(cfg["smtp_port"]) == 587 else "ssl")
        cfg["smtp_user"] = row["smtp_user"] or cfg["smtp_user"]
        cfg["smtp_password"] = _decrypt(row["smtp_password"]) if row["smtp_password"] else cfg["smtp_password"]
        cfg["from_address"] = row["from_address"] or row["imap_user"] or cfg["from_address"]

    if not cfg["from_address"]:
        cfg["from_address"] = cfg["imap_user"]

    _ACCOUNT_CACHE[cache_key] = cfg
    return cfg


def _imap_connect(account: str | None = None):
    """Logged-in IMAP connection (account None = default), the web's connection policy and health record."""
    from src.mail.imap_common import imap_connect
    return imap_connect({**_load_config(account), "owner": _current_owner()}, timeout=EMAIL_SOCKET_TIMEOUT)


def _uid_from_fetch_meta(meta_b: bytes) -> str:
    m = re.search(rb"UID\s+(\d+)", meta_b or b"")
    return m.group(1).decode("ascii", errors="ignore") if m else ""


def _fixture_email_file() -> Path:
    return DATA_DIR / "fixture_email_messages.json"


def _fixture_email_enabled() -> bool:
    return os.environ.get("OUTIS_EMAIL_FIXTURE") == "1" and _fixture_email_file().exists()


def _normalize_fixture_account_selector(account=None) -> str:
    selector = str(account or "").strip().lower()
    match = re.search(r"<([^>]+)>", selector)
    if match:
        return match.group(1).strip().lower()
    match = re.search(r"\(([^)]+@[^)]+)\)", selector)
    if match:
        return match.group(1).strip().lower()
    if selector in {"primary", "default"}:
        return "primary-inbox"
    return selector
